from contextlib import nullcontext
import os
from pathlib import Path
import signal
import subprocess
import sys
from threading import Thread, current_thread
from time import perf_counter, sleep
from types import SimpleNamespace

import psutil
import pytest

from planeopt.mvp_runtime import (
    ComputeSettings, EvaluationCancelled, EvaluationRuntime, InfrastructureFailure, WorkDeadline, WorkDeadlineExceeded,
    map_process_cases, record_solver_call, solver_timeout, submit_cases,
)


@pytest.fixture(autouse=True)
def ample_worker_memory(monkeypatch):
    monkeypatch.setattr("planeopt.mvp_runtime.psutil.virtual_memory",
                        lambda: SimpleNamespace(available=6 << 30, total=8 << 30))


def _task(value):
    delay, result = value
    sleep(delay)
    return result


def _crash(_):
    os._exit(4)


def _leave_solver_running(task):
    marker, crash = task
    child = subprocess.Popen([sys.executable, "-c", "from time import sleep; sleep(60)"])
    started = psutil.Process(child.pid).create_time()
    Path(marker).write_text(f"{child.pid} {started}", encoding="ascii")
    if crash:
        os._exit(4)
    return child.pid


def _crash_on_marker(markers):
    ready, trigger = markers
    ready.touch()
    while not trigger.exists():
        sleep(.001)
    os._exit(4)


def _pause_worker_startup(directory, deadline):
    Path(directory, "initializer-entered").touch()
    sleep(60)


def _noncooperative(marker):
    record_solver_call("test_native")
    child = subprocess.Popen([sys.executable, "-c", "from time import sleep; sleep(60)"])
    Path(marker).write_text(f"{os.getpid()} {child.pid}", encoding="ascii")
    sleep(60)


def _collect(runtime, ids):
    results = {}
    while len(results) < len(ids):
        results.update(runtime.wait_tasks(task_id for task_id in ids if task_id not in results))
    return results


def test_deadline_validation_and_cleanup_allowance(monkeypatch):
    monkeypatch.setattr("planeopt.mvp_runtime.perf_counter", lambda: 101.)
    for invalid in (True, False, "2", 0, -1, float("inf"), float("nan"), 10**500):
        with pytest.raises(ValueError, match="time_limit_s"):
            WorkDeadline.from_time_limit(invalid)
    assert WorkDeadline.from_time_limit(None) is None
    deadline = WorkDeadline.from_time_limit(5., started_at=100.)
    assert deadline.deadline == 105.
    assert deadline.cutoff == 104.
    assert deadline.cleanup_allowance_s == 1.
    assert deadline.remaining_work() == 3.
    with EvaluationRuntime(ComputeSettings("custom", 1), deadline=deadline).scope():
        assert solver_timeout(2.) == (2., False)
        assert solver_timeout(4.) == (3., True)
        monkeypatch.setattr("planeopt.mvp_runtime.perf_counter", lambda: 104.)
        with pytest.raises(WorkDeadlineExceeded):
            solver_timeout(4.)


def test_skips_only_queued_ids_without_affecting_other_cases():
    runtime = EvaluationRuntime(ComputeSettings("custom", 1), screening=True)
    executed = []
    with runtime.scope():
        ids = runtime.submit_tasks(executed.append, [(1, "discard"), (2, "keep")], worker_memory_bytes=1)
        assert runtime.skip_tasks([1], reason="invalid guard") == (1,)
        rows = _collect(runtime, ids)
    assert rows[1].status == "skipped"
    assert rows[1].reason == "invalid guard"
    assert rows[2].status == "completed"
    assert executed == ["keep"]


def test_screening_runtime_rejects_legacy_ordered_case_batches():
    runtime = EvaluationRuntime(ComputeSettings("custom", 1), screening=True,
                                deadline=WorkDeadline.from_time_limit(5.))

    def unconsumed_values():
        pytest.fail("A screening runtime consumed a legacy case batch")
        yield

    with runtime.scope():
        for submit in (runtime.submit, runtime.map_processes, submit_cases, map_process_cases):
            with pytest.raises(RuntimeError, match="Screening runtimes require submit_tasks"):
                submit(_task, unconsumed_values(), worker_memory_bytes=256 << 20)
    assert runtime.report()["worker_memory"] is None


def test_cutoff_freezes_out_of_order_rows_and_refuses_new_submissions():
    deadline = WorkDeadline.from_time_limit(5.)
    runtime = EvaluationRuntime(ComputeSettings("custom", 2), deadline=deadline)
    if runtime.cpu_limit < 2:
        pytest.skip("Two worker CPUs are required")
    with runtime.scope():
        ids = runtime.submit_tasks(_task, [("first", (60., -1)), ("second", (.02, 2)), ("third", (.02, 3))],
                                   worker_memory_bytes=256 << 20)
        rows = _collect(runtime, ids)
        late = runtime.submit_tasks(_task, [("late", (0., 4))], worker_memory_bytes=256 << 20)
        assert _collect(runtime, late)["late"].status == "unstarted"
    assert [rows[key].status for key in ids] == ["interrupted", "completed", "completed"]
    assert [rows[key].value for key in ids] == [None, 2, 3]
    assert runtime.report()["peak_concurrent_workers"] == 2


def test_one_cpu_cutoff_kills_noncooperative_worker_and_descendant(tmp_path):
    marker = tmp_path / "worker-and-solver"
    deadline = WorkDeadline.from_time_limit(3.5)
    runtime = EvaluationRuntime(ComputeSettings("custom", 1), deadline=deadline)
    start = perf_counter()
    with runtime.scope():
        ids = runtime.submit_tasks(_noncooperative, [("blocked", marker), ("queued", marker)],
                                   worker_memory_bytes=256 << 20)
        rows = _collect(runtime, ids)
    assert [rows[key].status for key in ids] == ["interrupted", "unstarted"]
    assert perf_counter() - start < 6.
    assert runtime.report()["solver_calls"] == {"test_native": 1}
    worker, solver = map(int, marker.read_text(encoding="ascii").split())
    assert worker != os.getpid()
    for pid in (worker, solver):
        try:
            assert psutil.Process(pid).status() == psutil.STATUS_ZOMBIE
        except psutil.NoSuchProcess:
            pass


def test_worker_startup_at_cutoff_leaves_the_case_unstarted(monkeypatch):
    monkeypatch.setattr("planeopt.mvp_runtime._initialize_screen_process", _pause_worker_startup)
    deadline = WorkDeadline.from_time_limit(3.5)
    runtime = EvaluationRuntime(ComputeSettings("custom", 1), deadline=deadline)
    with runtime.scope():
        ids = runtime.submit_tasks(_task, [("case", (0., 3))], worker_memory_bytes=256 << 20)
        marker = Path(runtime._scheduler.directory.name, "initializer-entered")
        while not marker.is_file() and not deadline.expired():
            sleep(.01)
        assert marker.is_file()
        assert _collect(runtime, ids)["case"].status == "unstarted"


def test_cancel_kills_workers_and_prevents_completed_results(tmp_path):
    marker = tmp_path / "worker-and-solver"
    deadline = WorkDeadline.from_time_limit(10.)
    runtime = EvaluationRuntime(ComputeSettings("custom", 1), deadline=deadline)

    def cancel_when_running():
        while not marker.exists() and not deadline.expired():
            sleep(.01)
        runtime.cancel()

    cancel = Thread(target=cancel_when_running)
    try:
        with pytest.raises(EvaluationCancelled), runtime.scope():
            ids = runtime.submit_tasks(_noncooperative, [("blocked", marker)], worker_memory_bytes=256 << 20)
            cancel.start()
            _collect(runtime, ids)
    finally:
        if cancel.ident is not None:
            cancel.join(timeout=10.)
    assert not cancel.is_alive()
    assert runtime.report()["solver_calls"] == {"test_native": 1}
    for pid in map(int, marker.read_text(encoding="ascii").split()):
        try:
            assert psutil.Process(pid).status() == psutil.STATUS_ZOMBIE
        except psutil.NoSuchProcess:
            pass


@pytest.mark.parametrize("duration", [None, 6.])
def test_worker_reservation_can_refuse_a_case_even_on_one_cpu(monkeypatch, duration):
    monkeypatch.setattr("planeopt.mvp_runtime.psutil.virtual_memory",
                        lambda: SimpleNamespace(available=3 << 30, total=16 << 30))
    deadline = WorkDeadline.from_time_limit(duration)
    runtime = EvaluationRuntime(ComputeSettings("custom", 1), screening=True, deadline=deadline)
    with runtime.scope():
        ids = runtime.submit_tasks(_task, [("work", (0., 8))], worker_memory_bytes=1 << 30)
        assert _collect(runtime, ids)["work"].status == "unstarted"
    assert runtime.report()["worker_memory"]["peak_reserved_bytes"] == 0


def test_session_retry_cannot_start_at_cutoff(monkeypatch):
    from planeopt import mvp_fw_avl

    clock = [100.]
    monkeypatch.setattr("planeopt.mvp_runtime.perf_counter", lambda: clock[0])
    deadline = WorkDeadline.from_time_limit(5., started_at=100.)

    def session_result(*args, **kwargs):
        clock[0] = deadline.cutoff
        return None

    def fresh(*args):
        pytest.fail("Fresh retry started at cutoff")

    monkeypatch.setattr(mvp_fw_avl._CardAVL, "run", fresh)
    monkeypatch.setattr(mvp_fw_avl._ElevonAVL, "_default_keystroke_file_contents",
                        lambda self: [*mvp_fw_avl._SESSION_PREFIX, "m"])
    avl = mvp_fw_avl._ElevonAVL.__new__(mvp_fw_avl._ElevonAVL)
    avl.lattice_writer = lambda *args: "lattice"
    avl.avl_command = "avl"
    avl.xyz_ref = (0., 0., 0.)
    avl.timeout = 45.
    with EvaluationRuntime(ComputeSettings("custom", 1), deadline=deadline).scope():
        token = mvp_fw_avl._SESSIONS.set(SimpleNamespace(run=session_result))
        try:
            with pytest.raises(WorkDeadlineExceeded):
                avl.run()
        finally:
            mvp_fw_avl._SESSIONS.reset(token)


def test_fresh_avl_wait_distinguishes_solver_hang_from_request_cutoff(monkeypatch, tmp_path):
    from planeopt import mvp_controls

    timeouts = []

    def timeout(*args, **kwargs):
        timeouts.append(kwargs["timeout"])
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])

    monkeypatch.setattr("planeopt.mvp_runtime.perf_counter", lambda: 100.)
    monkeypatch.setattr(mvp_controls.subprocess, "run", timeout)
    deadline = WorkDeadline.from_time_limit(5., started_at=100.)
    with EvaluationRuntime(ComputeSettings("custom", 1), deadline=deadline).scope():
        with pytest.raises(WorkDeadlineExceeded):
            mvp_controls.run_avl("avl", tmp_path, ["quit"], 45.)
        with pytest.raises(InfrastructureFailure, match="1 s"):
            mvp_controls.run_avl("avl", tmp_path, ["quit"], 1.)
    assert timeouts == [4., 1.]


def test_worker_crash_raises_infrastructure_failure_even_with_deadline():
    deadline = WorkDeadline.from_time_limit(5.)
    runtime = EvaluationRuntime(ComputeSettings("custom", 1), deadline=deadline)
    with pytest.raises(InfrastructureFailure, match="ended abruptly"), runtime.scope():
        ids = runtime.submit_tasks(_crash, [("crash", None)], worker_memory_bytes=256 << 20)
        _collect(runtime, ids)


@pytest.mark.parametrize("duration", [None, 5.])
@pytest.mark.parametrize("crash", [False, True])
def test_worker_exit_stops_the_solvers_it_left_running(monkeypatch, tmp_path, duration, crash):
    marker = tmp_path / "solver-pid"
    runtime = EvaluationRuntime(ComputeSettings("custom", 2), screening=True,
                                deadline=WorkDeadline.from_time_limit(duration))
    if duration is None and runtime.cpu_limit == 1:
        pytest.skip("Without a deadline, one-CPU screen work runs in place")
    signals = []
    if os.name == "posix":
        from planeopt.mvp_worker_scope import _worker_exited

        killpg = os.killpg

        def stop_owned_group(group, sig):
            assert _worker_exited(group)
            signals.append(group)
            killpg(group, sig)

        monkeypatch.setattr(os, "killpg", stop_owned_group)

    def original_solver():
        pid, started = marker.read_text(encoding="ascii").split()
        try:
            child = psutil.Process(int(pid))
            return child if child.create_time() == float(started) else None
        except psutil.NoSuchProcess:
            return None

    try:
        expected = pytest.raises(InfrastructureFailure, match="ended abruptly") if crash else nullcontext()
        with expected, runtime.scope():
            ids = runtime.submit_tasks(_leave_solver_running, [("case", (marker, crash))], worker_memory_bytes=256 << 20)
            assert _collect(runtime, ids)["case"].value > 0
        try:
            child = original_solver()
            assert child is None or child.status() == psutil.STATUS_ZOMBIE
        except psutil.NoSuchProcess:
            pass
        if os.name == "posix":
            assert signals
    finally:
        if marker.is_file():
            try:
                child = original_solver()
                if child is not None and child.status() != psutil.STATUS_ZOMBIE:
                    child.kill()
            except psutil.NoSuchProcess:
                pass


@pytest.mark.parametrize("external_kill", [False, pytest.param(True, marks=pytest.mark.skipif(
    os.name != "posix", reason="Uses an external SIGKILL"))])
def test_worker_crash_during_cutoff_is_not_a_budget_stop(monkeypatch, tmp_path, external_kill):
    ready, trigger = tmp_path / "ready", tmp_path / "crash"
    deadline = WorkDeadline.from_time_limit(3.5)
    runtime = EvaluationRuntime(ComputeSettings("custom", 1), deadline=deadline)
    children = psutil.Process.children

    def crash_before_signal(process):
        if current_thread().name == "case-cutoff" and ready.exists():
            if external_kill:
                os.kill(process.pid, signal.SIGKILL)
            trigger.touch()
            until = perf_counter() + 1.
            while perf_counter() < until:
                try:
                    if process.status() in (psutil.STATUS_ZOMBIE, psutil.STATUS_DEAD):
                        break
                except psutil.NoSuchProcess:
                    break
                sleep(.001)
    if os.name == "posix":
        from planeopt.mvp_worker_scope import _ScreenWorkerProcess

        stop_worker = _ScreenWorkerProcess.stop_if_running

        def stop_after_crash(worker, requested):
            crash_before_signal(psutil.Process(worker.pid))
            return stop_worker(worker, requested)

        monkeypatch.setattr(_ScreenWorkerProcess, "stop_if_running", stop_after_crash)
    else:
        def children_after_crash(process, *args, **kwargs):
            crash_before_signal(process)
            return children(process, *args, **kwargs)

        monkeypatch.setattr(psutil.Process, "children", children_after_crash)
    with pytest.raises(InfrastructureFailure, match="ended abruptly"), runtime.scope():
        ids = runtime.submit_tasks(_crash_on_marker, [("crash", (ready, trigger))], worker_memory_bytes=256 << 20)
        while not trigger.exists() and perf_counter() < deadline.cutoff + .5:
            sleep(.005)
        _collect(runtime, ids)
    assert trigger.exists()


def test_inline_avl_directory_cleanup_failure_fails_the_request(monkeypatch, tmp_path):
    from planeopt import mvp_controls

    def fail_cleanup():
        raise OSError("simulated AVL cleanup failure")

    monkeypatch.setattr(mvp_controls.tempfile, "TemporaryDirectory",
                        lambda **_: SimpleNamespace(name=tmp_path, cleanup=fail_cleanup))

    def avl_case(_):
        with mvp_controls.avl_work_directory(ignore_cleanup_errors=True):
            return "otherwise usable evidence"

    runtime = EvaluationRuntime(ComputeSettings("custom", 1), screening=True)
    with pytest.raises(InfrastructureFailure, match="simulated AVL cleanup failure"), runtime.scope():
        ids = runtime.submit_tasks(avl_case, [("case", None)], worker_memory_bytes=256 << 20)
        _collect(runtime, ids)


def test_cleanup_failure_raises_after_completed_work(monkeypatch):
    from planeopt.mvp_runtime import _ScreenScheduler

    close_pool = _ScreenScheduler._close_pool

    def close_then_fail(self):
        close_pool(self)
        raise OSError("simulated shutdown failure")

    monkeypatch.setattr(_ScreenScheduler, "_close_pool", close_then_fail)
    deadline = WorkDeadline.from_time_limit(6.)
    runtime = EvaluationRuntime(ComputeSettings("custom", 1), deadline=deadline)
    with pytest.raises(InfrastructureFailure, match="simulated shutdown failure"), runtime.scope():
        ids = runtime.submit_tasks(_task, [("work", (0., 8))], worker_memory_bytes=256 << 20)
        assert _collect(runtime, ids)["work"].value == 8


@pytest.mark.skipif(os.name != "posix", reason="Uses POSIX process groups")
@pytest.mark.parametrize("idle_swap", [False, True])
def test_worker_group_is_signaled_before_reaping(monkeypatch, idle_swap):
    from planeopt.mvp_runtime import _IDLE_WORKER_BYTES
    from planeopt.mvp_worker_scope import _worker_exited

    # A signal to an already reaped worker's ID could reach a new group.
    # Record the syscall without delivering it, even if the ID exists.
    signals = []

    def record_signal(group, sig):
        try:
            owned = _worker_exited(group)
        except ChildProcessError:
            owned = False
        signals.append((group, sig, owned))

    monkeypatch.setattr(os, "killpg", record_signal)
    runtime = EvaluationRuntime(ComputeSettings("custom", 2 if idle_swap else 1),
                                deadline=WorkDeadline.from_time_limit(10.))
    if idle_swap and runtime.cpu_limit < 2:
        pytest.skip("Two worker CPUs are required")

    with runtime.scope():
        ids = runtime.submit_tasks(_task, [("one", (.25, 1)), ("two", (.25, 2))], worker_memory_bytes=1)
        results = _collect(runtime, ids)
        assert [results[key].value for key in ids] == [1, 2]
        scheduler = runtime._scheduler
        old_pool = scheduler.pool
        expected_groups = set(old_pool._processes)
        if idle_swap:
            assert scheduler.started == 2
            ids = runtime.submit_tasks(_task, [("large", (0., 3))],
                                       worker_memory_bytes=scheduler.budget - _IDLE_WORKER_BYTES + 1)
            assert _collect(runtime, ids)["large"].value == 3
            assert scheduler.pool is not old_pool
            expected_groups.update(scheduler.pool._processes)

    assert set(signals) == {(group, signal.SIGKILL, True) for group in expected_groups}


@pytest.mark.skipif(os.name != "posix", reason="Uses POSIX waitid")
def test_interrupt_cannot_signal_a_worker_whose_pid_was_released(monkeypatch):
    from threading import Lock

    from planeopt.mvp_worker_scope import _ScreenWorkerHandle

    def reaped(pid):
        raise ChildProcessError(pid)

    monkeypatch.setattr("planeopt.mvp_worker_scope._worker_exited", reaped)
    signals = []
    monkeypatch.setattr(os, "kill", lambda pid, sig: signals.append((pid, sig)))
    monkeypatch.setattr(os, "killpg", lambda pid, sig: signals.append((pid, sig)))
    worker = object.__new__(_ScreenWorkerHandle)
    worker.pid = 12345
    worker.returncode = None
    worker._reap_lock = Lock()
    requested = set()

    assert not worker._send_signal(signal.SIGKILL, requested)
    assert worker.poll() != 0
    assert not requested
    assert signals == []
