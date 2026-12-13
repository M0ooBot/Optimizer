"""Compute limits must apply to independent jobs and loaded native math pools."""

from collections import Counter
from contextvars import copy_context
import os
import threading
from time import perf_counter, sleep
from types import SimpleNamespace

import aerosandbox as asb
import numpy as np
import psutil
import pytest
from threadpoolctl import threadpool_info

from planeopt.mvp_runtime import (
    BACKGROUND, ComputeSettings, EvaluationRuntime, _Job, _load_malloc_trim, _ProcessScheduler, map_process_cases,
    stage, submit_cases,
)
from planeopt import aero


@pytest.mark.parametrize("compute", [{"cpu_limit": 2}, {"mode": "custom", "cpu_limit": 0},
                                     {"mode": "all", "use_accelerators": False}])
def test_invalid_compute_settings(compute):
    with pytest.raises(ValueError):
        ComputeSettings(**compute)


def _native_case(number):
    with stage("test_solver", case=number):
        assert os.environ["OMP_NUM_THREADS"] == os.environ["OPENBLAS_NUM_THREADS"] == "1"
        assert all(pool["num_threads"] == 1 for pool in threadpool_info())
        sleep(.2)
        return float(np.linalg.solve(np.eye(2), np.full(2, number)).sum())


@pytest.mark.parametrize("limit", [1, 2])
def test_native_threads_share_the_case_worker_budget(limit, monkeypatch):
    monkeypatch.setattr("planeopt.mvp_runtime.psutil.virtual_memory",
                        lambda: SimpleNamespace(available=1 << 32, total=1 << 33))
    np.linalg.solve(np.eye(2), np.ones(2))
    before = {pool["filepath"]: pool["num_threads"] for pool in threadpool_info()}
    variables = {name: os.environ.get(name) for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS")}
    runtime = EvaluationRuntime(ComputeSettings("custom", limit, False))

    with runtime.scope(), stage("test_scan", day="cold"):
        assert map_process_cases(_native_case, range(4), worker_memory_bytes=1 << 28) == [2. * n for n in range(4)]

    report = runtime.report()
    assert report["peak_concurrent_workers"] == runtime.cpu_limit <= limit
    assert report["accelerated_stages"] == []
    assert sum(row["calls"] for row in report["stages"] if row["stage"] == "test_solver") == 4
    # Case workers carry the labels of the stage that submitted their batch.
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


def _solver_sized_case(value):
    """Free many blocks below a live one, so that glibc keeps their memory unless it is told to return it."""
    global _live_block
    blocks = [bytearray(64 << 10) for _ in range(4096)]
    for block in blocks:
        block[::4096] = b"x" * 16
    held = psutil.Process().memory_info().rss
    _live_block = blocks.pop()
    return os.getpid(), held


def _worker_memory(_):
    return os.getpid(), psutil.Process().memory_info().rss


@pytest.mark.skipif(_load_malloc_trim() is None, reason="Only glibc keeps freed memory that it can be told to return")
def test_an_idle_worker_returns_the_memory_its_task_freed(monkeypatch):
    monkeypatch.setattr("planeopt.mvp_runtime.psutil.virtual_memory",
                        lambda: SimpleNamespace(available=20 << 30, total=24 << 30))
    with EvaluationRuntime(ComputeSettings("custom", 2, False)).scope():
        (worker, held), = map_process_cases(_solver_sized_case, [1.], worker_memory_bytes=1)
        (idle_worker, idle), = map_process_cases(_worker_memory, [1.], worker_memory_bytes=1)
    assert idle_worker == worker
    assert held - idle > 200 << 20
    assert idle < 256 << 20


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
        background = submit_cases(_timed_case, [("background", .4)] * 6, worker_memory_bytes=1 << 29,
                                  priority=BACKGROUND)
        sleep(.2)
        foreground = map_process_cases(_timed_case, [("foreground", .1)] * 3, worker_memory_bytes=1 << 29)
        background = background.values()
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
        assert runtime.case_worker_capacity(1 << 30) == 2
        outcomes = map_process_cases(_timed_case, [("case", .3)] * 6, worker_memory_bytes=1 << 30)
    assert len(outcomes) == 6
    report = runtime.report()
    assert report["peak_concurrent_workers"] == 2
    # The record shows why only two tasks ran at once.
    memory = report["worker_memory"]
    assert memory["budget_bytes"] == (7 << 29) - (1 << 33) * 15 // 100
    assert memory["task_reservation_bytes"] == {"min": 1 << 30, "max": 1 << 30}
    assert memory["peak_reserved_bytes"] == 2 << 30
    assert memory["idle_worker_bytes"] == 256 << 20


def test_case_capacity_includes_idle_worker_memory():
    scheduler = _ProcessScheduler.__new__(_ProcessScheduler)
    scheduler.condition = threading.Condition()
    scheduler.slots = scheduler.started = 4
    scheduler.budget = 2 << 30
    assert scheduler.capacity(1 << 30) == 1
    assert scheduler.capacity(512 << 20) == 4


def test_smaller_task_can_use_memory_blocked_slot_without_delaying_the_head():
    scheduler = _ProcessScheduler.__new__(_ProcessScheduler)
    scheduler.running = scheduler.started = 2
    scheduler.slots = 4
    scheduler.reservations = Counter({3 << 30: 2})
    scheduler.reserved = 6 << 30
    scheduler.budget = 8 << 30
    head = _Job((0, 0, 0), 4 << 30, None)
    delays_head = _Job((1, 0, 1), 2 << 30, None)
    spare = _Job((1, 1, 2), 1 << 30, None)
    scheduler.pending = [head, delays_head, spare]

    assert scheduler._fits(delays_head)
    assert scheduler._next_job() is spare
    assert scheduler.pending == [head, delays_head]
    assert scheduler._next_job() is None
    # The spare task was admitted. An original task finished before it.
    scheduler.started = 3
    scheduler.reserved = 4 << 30
    scheduler.reservations = Counter({3 << 30: 1, 1 << 30: 1})
    assert scheduler._next_job() is head


def test_batches_run_in_place_without_spare_cpus():
    order = []
    with EvaluationRuntime(ComputeSettings("custom", 1, False)).scope():
        first = submit_cases(order.append, ["first", "second"], worker_memory_bytes=1, priority=BACKGROUND)
        order.append("third")
        # A plain batch stops at its first failure, as a loop would.
        failed = submit_cases(int, ["1", "not a number", "3"], worker_memory_bytes=1)
        # A speculative batch runs a task only when it is read.
        lazy = submit_cases(order.append, ["read", "unread"], worker_memory_bytes=1, speculative=True)
        assert lazy.take(0) is None
        lazy.close()
    assert first.values() == [None, None] and order == ["first", "second", "third", "read"]
    assert failed.prefix()[0] == [1]
    with pytest.raises(ValueError):
        failed.values()
    with pytest.raises(ValueError):
        failed.take(2)
    assert submit_cases(sum, [[1, 2]], worker_memory_bytes=1).values() == [3]
    assert EvaluationRuntime(ComputeSettings("custom", 1, False)).report()["worker_memory"] is None


def test_leaving_the_evaluation_stops_queued_case_tasks(monkeypatch):
    monkeypatch.setattr("planeopt.mvp_runtime.psutil.virtual_memory",
                        lambda: SimpleNamespace(available=5 << 30, total=1 << 33))
    runtime = EvaluationRuntime(ComputeSettings("custom", 2, False))
    with pytest.raises(KeyError, match="evaluation failed"), runtime.scope():
        background = submit_cases(_timed_case, [("background", .3)] * 40, worker_memory_bytes=1 << 29,
                                  priority=BACKGROUND)
        sleep(.5)
        raise KeyError("evaluation failed")
    # The scope cancelled the queued tasks and waited for the running ones.
    completed, failure = background.prefix()
    assert 0 < len(completed) < 40
    assert isinstance(failure, RuntimeError) and "shut down" in str(failure)


def _own_processes():
    return [child for child in psutil.Process().children(recursive=True) if child.is_running()]


def test_no_case_workers_start_after_the_evaluation_shuts_down(monkeypatch):
    monkeypatch.setattr("planeopt.mvp_runtime.psutil.virtual_memory",
                        lambda: SimpleNamespace(available=5 << 30, total=1 << 33))
    before = {child.pid for child in _own_processes()}
    runtime = EvaluationRuntime(ComputeSettings("custom", 2, False))
    late = []

    def stage_thread():
        # A thread that had not reached the scheduler when the evaluation failed.
        sleep(.4)
        try:
            map_process_cases(_timed_case, [("late", .1)] * 4, worker_memory_bytes=1 << 28)
        except RuntimeError as error:
            late.append(error)

    with pytest.raises(KeyError, match="evaluation failed"), runtime.scope():
        assert len(map_process_cases(_timed_case, [("early", .1)] * 2, worker_memory_bytes=1 << 28)) == 2
        thread = threading.Thread(target=copy_context().run, args=(stage_thread,))
        thread.start()
        raise KeyError("evaluation failed")
    thread.join(timeout=30)
    assert [str(error) for error in late] == ["The evaluation's case workers have shut down"]
    assert runtime._scheduler is None
    with pytest.raises(RuntimeError, match="shut down"):
        runtime._process_scheduler()
    sleep(.2)
    assert {child.pid for child in _own_processes()} <= before
    assert not any(thread.name == "case-dispatch" for thread in threading.enumerate())


def _read_shared(shared, value):
    return shared["scale"] * value, shared["note"]


def test_batches_encode_their_inputs_when_submitted(monkeypatch):
    monkeypatch.setattr("planeopt.mvp_runtime.psutil.virtual_memory",
                        lambda: SimpleNamespace(available=5 << 30, total=1 << 33))
    shared = {"scale": 2., "note": "submitted"}
    values = [1., 2., 3.]
    with EvaluationRuntime(ComputeSettings("custom", 2, False)).scope():
        batch = submit_cases(_read_shared, values, worker_memory_bytes=1 << 28, shared=shared,
                             priority=BACKGROUND)
        # Changes after submission, such as a later stage filling a cache, do not
        # reach the batch, and nothing encodes the objects while they change.
        shared.update(scale=5., note="changed", extra=1)
        values[0] = 10.
        assert batch.values() == [(2., "submitted"), (4., "submitted"), (6., "submitted")]


def _counted_case(value):
    with stage("counted_case", value=value):
        sleep(.05)
        return value


@pytest.mark.parametrize("limit", [1, 3])
def test_speculative_work_nobody_reads_is_counted_apart(monkeypatch, limit):
    monkeypatch.setattr("planeopt.mvp_runtime.psutil.virtual_memory",
                        lambda: SimpleNamespace(available=5 << 30, total=1 << 33))
    runtime = EvaluationRuntime(ComputeSettings("custom", limit, False))
    with runtime.scope():
        batch = submit_cases(_counted_case, range(6), worker_memory_bytes=1 << 28, speculative=True,
                             name="speculative_cases")
        assert [batch.take(index) for index in (0, 2)] == [0, 2]
        batch.close()
    calls = {}
    for (name, labels), (count, *_) in runtime.counts.items():
        if name == "counted_case":
            labels = dict(labels)
            calls[labels["value"], labels.get("case_outcome")] = count
    assert {key: count for key, count in calls.items() if key[1] is None} == {(0, None): 1, (2, None): 1}
    assert all(outcome == "unused" for _, outcome in calls if outcome) and calls
    assert (limit == 1) is (len(calls) == 2)
    assert sum(count for (name, _), (count, *_) in runtime.counts.items() if name == "speculative_cases") == (
        2 if limit == 1 else 1)


def test_overlapping_children_leave_the_parent_its_own_time():
    runtime = EvaluationRuntime(ComputeSettings("custom", 1, False))

    def child():
        with stage("child"):
            sleep(.2)

    with runtime.scope(), stage("parent"):
        threads = [threading.Thread(target=copy_context().run, args=(child,)) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        sleep(.2)
    (_, inclusive, exclusive), = [counts for (name, _), counts in runtime.counts.items() if name == "parent"]
    # Two concurrent 0.2 s children cover 0.2 s of the parent, not 0.4 s.
    assert inclusive == pytest.approx(.4, abs=.08)
    assert exclusive == pytest.approx(.2, abs=.08)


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
    scheduler = _ProcessScheduler(runtime)
    try:
        job = _Job((0, 0, 0), worker_bytes, None)
        admitted = 0
        while admitted < 64 and scheduler._fits(job):
            # Admit a task on a fresh worker, as the dispatcher does.
            scheduler.running += 1
            scheduler.started = max(scheduler.started, scheduler.running)
            scheduler.reserved += worker_bytes
            admitted += 1
    finally:
        scheduler.running = scheduler.reserved = 0
        scheduler.close()
    assert admitted == min(runtime.cpu_limit, ceiling)


def test_small_serial_ll_mesh_runs_below_the_system_reserve(monkeypatch):
    memory = SimpleNamespace(available=3584 << 20, total=24 << 30)  # 3.5 GiB, less than the 3.6 GiB reserve.
    monkeypatch.setattr("planeopt.mvp_runtime.psutil.virtual_memory", lambda: memory)
    wing = asb.Airplane(wings=[asb.Wing(symmetric=True, xsecs=[
        asb.WingXSec(xyz_le=[0., y, 0.], chord=.2, airfoil=asb.Airfoil("naca2412")) for y in (0., .5)])])
    runtime = EvaluationRuntime(ComputeSettings("custom", 1))
    assert runtime.available_worker_memory() == 0
    with runtime.scope():
        assert aero._lifting_line_model(wing, 12., 3., spanwise_resolution=8).run()["CL"] > 0
        # The mesh still has to fit in the memory that is free.
        memory.available = 64 << 20
        with pytest.raises(ValueError, match="16 panels needs about 128 MiB .* 64 MiB is available. Free memory"):
            aero._lifting_line_model(wing, 12., 3., spanwise_resolution=8)
        # A mesh with large arrays still leaves the reserve free.
        memory.available = 3584 << 20
        refined = SimpleNamespace(wings=[SimpleNamespace(xsecs=[None] * 62, symmetric=True)])
        with pytest.raises(ValueError, match="1952 panels .* 0 MiB is available after the system reserve"):
            aero._lifting_line_model(refined, 12., 3., spanwise_resolution=16)


def test_ll_reports_an_unaffordable_serial_mesh_before_allocating(monkeypatch):
    monkeypatch.setattr("planeopt.mvp_runtime.psutil.virtual_memory",
                        lambda: SimpleNamespace(available=3 << 30, total=24 << 30))
    refined = SimpleNamespace(wings=[SimpleNamespace(xsecs=[None] * 128, symmetric=True)])
    runtime = EvaluationRuntime(ComputeSettings("custom", 1))
    with runtime.scope(), pytest.raises(ValueError, match="Lifting-line mesh of 4064 panels needs about"):
        aero._lifting_line_model(refined, 12., 3., spanwise_resolution=16)
