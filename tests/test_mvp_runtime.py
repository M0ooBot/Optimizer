"""Compute limits must apply to independent jobs and loaded native math pools."""

import os
from threading import Barrier
from time import perf_counter, sleep
from types import SimpleNamespace

import aerosandbox as asb
import numpy as np
import pytest
from threadpoolctl import threadpool_info

from planeopt.mvp_runtime import (
    BACKGROUND, ComputeSettings, EvaluationRuntime, map_cases, map_process_cases, run_concurrently, stage,
)
from planeopt import aero


@pytest.mark.parametrize("compute", [{"cpu_limit": 2}, {"mode": "custom", "cpu_limit": 0},
                                     {"mode": "all", "use_accelerators": False}])
def test_invalid_compute_settings(compute):
    with pytest.raises(ValueError):
        ComputeSettings(**compute)


@pytest.mark.parametrize("limit", [1, 2])
def test_native_threads_share_the_case_worker_budget(limit, monkeypatch):
    monkeypatch.setattr("planeopt.mvp_runtime.psutil.virtual_memory",
                        lambda: SimpleNamespace(available=1 << 32, total=1 << 33))
    np.linalg.solve(np.eye(2), np.ones(2))
    before = {pool["filepath"]: pool["num_threads"] for pool in threadpool_info()}
    variables = {name: os.environ.get(name) for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS")}
    runtime = EvaluationRuntime(ComputeSettings("custom", limit, False))
    barrier = Barrier(runtime.cpu_limit)

    def case(number):
        with stage("test_solver", case=number):
            assert os.environ["OMP_NUM_THREADS"] == os.environ["OPENBLAS_NUM_THREADS"] == "1"
            assert all(pool["num_threads"] == 1 for pool in threadpool_info())
            barrier.wait(timeout=10)
            return float(np.linalg.solve(np.eye(2), np.full(2, number)).sum())

    with runtime.scope(), stage("test_scan", day="cold"):
        assert map_cases(case, range(runtime.cpu_limit)) == [2. * n for n in range(runtime.cpu_limit)]

    report = runtime.report()
    assert report["peak_concurrent_workers"] == runtime.cpu_limit <= limit
    assert report["accelerated_stages"] == []
    assert sum(row["calls"] for row in report["stages"] if row["stage"] == "test_solver") == runtime.cpu_limit
    assert all(row["labels"]["day"] == "cold" for row in report["stages"])
    assert all(os.environ.get(name) == value for name, value in variables.items())
    assert before == {pool["filepath"]: pool["num_threads"] for pool in threadpool_info()}


def test_runtime_uses_the_stock_lifting_line_with_identical_coefficients():
    wing = asb.Wing(symmetric=True, xsecs=[
        asb.WingXSec(xyz_le=[0, 0, 0], chord=.2, airfoil=asb.Airfoil("naca2412")),
        asb.WingXSec(xyz_le=[.1, .4, .04], chord=.12, airfoil=asb.Airfoil("naca0012")),
    ])
    plane = asb.Airplane(wings=[wing])

    def solve(alpha):
        model = aero._lifting_line_model(plane, 14., alpha, spanwise_resolution=4)
        assert type(model) is asb.LiftingLine
        assert model.airplane is plane
        result = model.run()
        return np.array([result[key] for key in ("CL", "CD", "Cm")])
    expected = [solve(3.), solve(5.)]
    runtime = EvaluationRuntime(ComputeSettings("custom", 1))
    with runtime.scope():
        assert np.array([solve(3.), solve(5.)]) == pytest.approx(np.array(expected), abs=1e-12)


def test_public_section_polar_vectors_preserve_geometry_controls_and_strip_order():
    foils = [asb.Airfoil(name) for name in ("naca0012", "naca2412", "naca0012", "naca0012")]
    controls = [[], [], [], [asb.ControlSurface(deflection=3., hinge_point=.77)]]
    angles = np.array([[-4., 1., 10., 22.], [-1., 4., 13., 21.], [-6., 2., 9., 20.], [-2., 3., 12., 23.]])
    reynolds = np.array([75e3, 105e3, 90e3, 80e3])
    mach = np.array([.03, .05, .04, .02])
    polars = aero._SectionFoilPolars(foils, controls)
    assert [len(indices) for _, _, indices in polars.groups] == [2, 1, 1]
    for vector in (angles[0], angles):
        rows = np.broadcast_to(vector, angles.shape)
        expected = np.array([
            foil.get_aero_from_neuralfoil(alpha=row, Re=re, mach=m, control_surfaces=flaps,
                                         model_size=aero.NEURALFOIL_MODEL_SIZE)["CL"]
            for foil, row, re, m, flaps in zip(foils, rows, reynolds, mach, controls, strict=True)
        ])
        assert polars.lift(vector, reynolds, mach) == pytest.approx(expected, abs=1e-12, rel=0.)


def _spawned_case(value):
    with stage("spawned_native_solver"):
        assert all(pool["num_threads"] == 1 for pool in threadpool_info())
        return os.getpid(), np.linalg.norm([value, 0.])


@pytest.mark.parametrize("limit", [1, 2])
def test_spawned_case_processes_inherit_the_cpu_budget(monkeypatch, limit):
    monkeypatch.setattr("planeopt.mvp_runtime.psutil.virtual_memory",
                        lambda: SimpleNamespace(available=5 << 30, total=1 << 33))
    runtime = EvaluationRuntime(ComputeSettings("custom", limit))
    with runtime.scope():
        outcomes = map_process_cases(_spawned_case, [1., 2., 3., 4., 5.], worker_memory_bytes=3 << 29)
    assert [value for _, value in outcomes] == [1., 2., 3., 4., 5.]
    if runtime.cpu_limit == 2:
        assert all(pid != os.getpid() for pid, _ in outcomes)
    else:
        assert all(pid == os.getpid() for pid, _ in outcomes)
    assert runtime.report()["peak_concurrent_workers"] <= runtime.cpu_limit
    assert runtime.report()["stages"][0]["calls"] == 5


def _shared_case(shared, value):
    with stage("spawned_shared_case"):
        if value in shared["unavailable"]:
            raise ValueError(f"case {value} unavailable")
        return os.getpid(), shared["scale"] * value


@pytest.mark.parametrize("limit", [1, 3])
def test_spawned_cases_receive_shared_state_and_raise_the_earliest_failure(monkeypatch, limit):
    monkeypatch.setattr("planeopt.mvp_runtime.psutil.virtual_memory",
                        lambda: SimpleNamespace(available=5 << 30, total=1 << 33))
    runtime = EvaluationRuntime(ComputeSettings("custom", limit))
    with runtime.scope():
        outcomes = map_process_cases(_shared_case, [1., 2., 3., 4., 5.], worker_memory_bytes=1 << 29,
                                     shared={"scale": 3., "unavailable": ()})
        assert [value for _, value in outcomes] == [3., 6., 9., 12., 15.]
        assert all((pid != os.getpid()) is (runtime.cpu_limit > 1) for pid, _ in outcomes)
        with pytest.raises(ValueError, match="^case 2.0 unavailable$"):
            map_process_cases(_shared_case, [1., 2., 3., 4., 5.], worker_memory_bytes=1 << 29,
                              shared={"scale": 3., "unavailable": (4., 2.)})
    assert runtime.report()["peak_concurrent_workers"] <= runtime.cpu_limit
    assert sum(row["calls"] for row in runtime.report()["stages"] if row["stage"] == "spawned_shared_case") >= 7
    assert map_process_cases(_shared_case, [2.], worker_memory_bytes=1, shared={"scale": 2., "unavailable": ()}) \
        == [(os.getpid(), 4.)]


def _ordered_case(value):
    with stage("ordered_case", value=value):
        if value in (2., 4.):
            raise ValueError(f"case {value} unavailable")
        return value


@pytest.mark.parametrize("limit", [1, 3])
def test_spawned_cases_report_the_input_order_failure_and_keep_failed_timings(monkeypatch, limit):
    monkeypatch.setattr("planeopt.mvp_runtime.psutil.virtual_memory",
                        lambda: SimpleNamespace(available=5 << 30, total=1 << 33))
    runtime = EvaluationRuntime(ComputeSettings("custom", limit))
    with runtime.scope():
        assert map_process_cases(_ordered_case, [1., 3., 5.], worker_memory_bytes=1 << 29,
                                 order=[2, 0, 1]) == [1., 3., 5.]
        # Submitted last first, the failures are still reported in input order.
        with pytest.raises(ValueError, match="^case 2.0 unavailable$"):
            map_process_cases(_ordered_case, [1., 2., 3., 4., 5.], worker_memory_bytes=1 << 29,
                              order=[4, 3, 2, 1, 0])
        with pytest.raises(ValueError, match="submission order"):
            map_process_cases(_ordered_case, [1., 3.], worker_memory_bytes=1 << 29, order=[0, 0])
    rows = [row for row in runtime.report()["stages"] if row["stage"] == "ordered_case"]
    failed = {row["labels"]["value"] for row in rows if row["labels"].get("case_outcome") == "failed"}
    assert {row["labels"]["value"] for row in rows} >= {1., 2., 3., 5.}
    # A failed case worker's timings stay in the report, marked failed.
    assert failed == (set() if runtime.cpu_limit == 1 else {2., 4.})


def _timed_case(value):
    kind, seconds = value
    start = perf_counter()
    sleep(seconds)
    return kind, start, os.getpid()


def test_background_batches_take_only_the_slots_foreground_work_leaves(monkeypatch):
    monkeypatch.setattr("planeopt.mvp_runtime.psutil.virtual_memory",
                        lambda: SimpleNamespace(available=5 << 30, total=1 << 33))
    runtime = EvaluationRuntime(ComputeSettings("custom", 2, False))
    with runtime.scope():
        background = run_concurrently(map_process_cases, _timed_case, [("background", .4)] * 6,
                                      worker_memory_bytes=1 << 29, priority=BACKGROUND)
        sleep(.2)
        foreground = map_process_cases(_timed_case, [("foreground", .1)] * 3, worker_memory_bytes=1 << 29)
        background = background.result()
    assert [kind for kind, *_ in foreground] == ["foreground"] * 3
    assert [kind for kind, *_ in background] == ["background"] * 6
    later = sorted(start for _, start, _ in background)[2:]
    # Two background tasks held both slots. Every later one waited for the foreground batch.
    assert min(later) >= max(start for _, start, _ in foreground)
    assert len({pid for *_, pid in foreground + background} - {os.getpid()}) <= 2
    assert runtime.report()["peak_concurrent_workers"] == 2


def test_case_tasks_start_only_within_the_memory_budget(monkeypatch):
    # 3.5 GiB available less the 1.2 GiB system reserve leaves two 1 GiB tasks.
    monkeypatch.setattr("planeopt.mvp_runtime.psutil.virtual_memory",
                        lambda: SimpleNamespace(available=7 << 29, total=1 << 33))
    runtime = EvaluationRuntime(ComputeSettings("custom", 4, False))
    with runtime.scope():
        outcomes = map_process_cases(_timed_case, [("case", .3)] * 6, worker_memory_bytes=1 << 30)
    assert len(outcomes) == 6
    assert runtime.report()["peak_concurrent_workers"] == 2


def test_concurrent_stages_run_in_place_without_spare_cpus():
    order = []
    with EvaluationRuntime(ComputeSettings("custom", 1, False)).scope():
        first = run_concurrently(order.append, "first")
        order.append("second")
        failed = run_concurrently(int, "not a number")
    assert first.done() and order == ["first", "second"]
    with pytest.raises(ValueError):
        failed.result()
    assert run_concurrently(sum, [1, 2]).result() == 3


def test_leaving_the_evaluation_stops_queued_case_tasks(monkeypatch):
    monkeypatch.setattr("planeopt.mvp_runtime.psutil.virtual_memory",
                        lambda: SimpleNamespace(available=5 << 30, total=1 << 33))
    runtime = EvaluationRuntime(ComputeSettings("custom", 2, False))
    with pytest.raises(KeyError, match="evaluation failed"), runtime.scope():
        background = run_concurrently(map_process_cases, _timed_case, [("background", .3)] * 40,
                                      worker_memory_bytes=1 << 29, priority=BACKGROUND)
        sleep(.5)
        raise KeyError("evaluation failed")
    # The scope waited for the running tasks and the stage thread.
    with pytest.raises(RuntimeError, match="shut down"):
        background.result(timeout=0)


@pytest.mark.parametrize(("settings", "ceiling"), [
    (ComputeSettings(), 5), (ComputeSettings("custom", 8), 5), (ComputeSettings("custom", 1), 1),
])
def test_worker_budget_reserves_memory_for_archived_a(settings, ceiling, monkeypatch):
    monkeypatch.setattr("planeopt.mvp_runtime.psutil.virtual_memory",
                        lambda: SimpleNamespace(available=12 << 30, total=24 << 30))
    representative = SimpleNamespace(wings=[SimpleNamespace(xsecs=[None] * 62, symmetric=True)])
    worker_bytes = aero.lifting_line_worker_memory(representative, 16)  # Archived A has 1,952 panels.
    assert worker_bytes > 1.29 * (1 << 30)
    runtime = EvaluationRuntime(settings)
    assert runtime._workers(worker_bytes) == min(runtime.cpu_limit, ceiling)


def test_ll_reports_an_unaffordable_serial_mesh_before_allocating(monkeypatch):
    monkeypatch.setattr("planeopt.mvp_runtime.psutil.virtual_memory",
                        lambda: SimpleNamespace(available=3 << 30, total=24 << 30))
    refined = SimpleNamespace(wings=[SimpleNamespace(xsecs=[None] * 128, symmetric=True)])
    runtime = EvaluationRuntime(ComputeSettings("custom", 1))
    with runtime.scope(), pytest.raises(ValueError, match="Lifting-line mesh of 4064 panels needs about"):
        aero._lifting_line_model(refined, 12., 3., spanwise_resolution=16)
