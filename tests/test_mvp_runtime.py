"""Compute limits must apply to independent jobs and loaded native math pools."""

import os
from threading import Barrier
from types import SimpleNamespace

import aerosandbox as asb
import numpy as np
import pytest
from threadpoolctl import threadpool_info

from planeopt.mvp_runtime import ComputeSettings, EvaluationRuntime, map_cases, map_process_cases, stage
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


def test_vector_stall_polars_match_original_heterogeneous_foils():
    foils = [asb.Airfoil("naca0012"), asb.Airfoil("naca2412"), asb.Airfoil("naca0012")]
    controls = [[], [asb.ControlSurface(deflection=3., hinge_point=.77)], []]
    angles = np.array([[-4., 1., 10., 22.], [-1., 4., 13., 21.], [-4., 1., 10., 22.]])
    reynolds = np.array([75e3, 105e3, 75e3])
    mach = np.array([.03, .05, .03])
    expected = np.array([
        foil.get_aero_from_neuralfoil(alpha=row, Re=re, mach=m, control_surfaces=flaps,
                                      model_size=aero.NEURALFOIL_MODEL_SIZE)["CL"]
        for foil, row, re, m, flaps in zip(foils, angles, reynolds, mach, controls, strict=True)
    ])
    assert aero._StallSectionPolars(foils, controls, {}).lift(angles, reynolds, mach) == pytest.approx(expected)


def test_reusing_lifting_line_polars_preserves_coefficients():
    wing = asb.Wing(symmetric=True, xsecs=[
        asb.WingXSec(xyz_le=[0, 0, 0], chord=.2, airfoil=asb.Airfoil("naca2412")),
        asb.WingXSec(xyz_le=[.1, .4, .04], chord=.12, airfoil=asb.Airfoil("naca0012")),
    ])
    plane = asb.Airplane(wings=[wing])
    def solve(alpha):
        result = aero._lifting_line_model(plane, 14., alpha, spanwise_resolution=4).run()
        return np.array([result[key] for key in ("CL", "CD", "Cm")])
    expected = [solve(3.), solve(5.)]
    runtime = EvaluationRuntime(ComputeSettings("custom", 1))
    with runtime.scope():
        assert np.array([solve(3.), solve(5.)]) == pytest.approx(np.array(expected), abs=1e-12)
    assert runtime.report()["cache_hits"]["ll_kulfan_fit"] > 0
    assert runtime.report()["cache_hits"]["ll_center_horseshoe"] > 0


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
