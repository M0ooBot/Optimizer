"""Successor request integration and process fault coverage."""

import asyncio
from copy import deepcopy
import errno
import os
from pathlib import Path
import shutil
import sys
from threading import Event
from time import perf_counter, sleep

import anyio
import pytest

from planeopt import fw_successor_service as service


def test_assemble_retains_out_of_order_complete_cases_and_checks_duplicates():
    pending = {"early": dict(status="interrupted", omission="deadline")}
    later = dict(value=3)
    rows = service._assemble_cases(("early", "late", "late"), (("late", later), ("late", later)), pending)
    assert [(row["case_id"], row["status"]) for row in rows] == [
        ("early", "interrupted"), ("late", "completed")
    ]
    with pytest.raises(ValueError, match="Conflicting duplicate"):
        service._assemble_cases(("late",), (("late", later), ("late", {"value": 2})), {})


@pytest.fixture
def case(tmp_path):
    if sys.platform != "linux":
        pytest.skip("The successor uses Linux process supervision")
    root = os.environ.get("FW_SUCCESSOR_TEST_INPUTS")
    if not root:
        pytest.skip("Set FW_SUCCESSOR_TEST_INPUTS to authenticated B19 inputs")
    root = Path(root)
    design = tmp_path / "flying-wing-1"
    shutil.copytree(root / "designs" / "flying-wing-1", design, ignore=shutil.ignore_patterns("runs"))
    return design, root / "catalog"


def run(case, **options):
    async def run_one():
        return await service.run_successor_request(case[0], "b19", case[1], anyio.Lock(), **options)

    return anyio.run(run_one)


def assert_nothing_published(case):
    runs = case[0] / "runs"
    assert not runs.exists() or not any(runs.iterdir())


def executable(case, commands):
    path = case[0].parent / "fault-avl"
    path.write_text("#!/bin/sh\n" + commands + "\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def test_expired_lock_waiter_never_wakes_up_later(case):
    async def queue():
        lock = anyio.Lock()
        observed = []
        async with lock:
            async with anyio.create_task_group() as tasks:
                async def request():
                    observed.append(await service.run_successor_request(
                        case[0], "b19", case[1], lock, time_limit_s=.05
                    ))
                tasks.start_soon(request)
            assert lock.statistics().tasks_waiting == 0
        assert len(observed) == 1
        record, = observed
        assert record["phase"] == "queue" and record["reason_code"] == "deadline_before_snapshot"
        assert record["run_id"] is record["result"] is None
        assert record["solver_call_count"] == 0

    anyio.run(queue)
    assert_nothing_published(case)


@pytest.mark.parametrize(("commands", "message"), [
    ("kill -SEGV $$", "AVL exited with code"),
    ("exit 0", "omitted required outputs"),
])
def test_worker_rejects_native_crash_and_missing_outputs(case, commands, message):
    with pytest.raises(RuntimeError, match=message):
        run(case, avl_command=executable(case, commands))
    assert_nothing_published(case)


def hanging_solver(case):
    pid_file = case[0].parent / "child-pids"
    affinity_file = case[0].parent / "solver-affinity"
    return executable(case, f"""
        awk '/^Cpus_allowed_list:/ {{print $2}}' /proc/$$/status > '{affinity_file}'
        sleep 120 &
        printf '%s\\n' "$$" "$!" > '{pid_file}'
        wait
    """), pid_file


def assert_reaped(pid_file):
    for pid in pid_file.read_text().splitlines():
        assert not Path("/proc", pid).exists()


def test_single_worker_deadline_interrupts_real_descendants(case):
    avl, pid_file = hanging_solver(case)
    affinity = os.sched_getaffinity(0)
    cpu = min(affinity)
    start = perf_counter()
    try:
        os.sched_setaffinity(0, {cpu})
        record = run(case, avl_command=avl, time_limit_s=12)
    finally:
        os.sched_setaffinity(0, affinity)
    assert record["runtime"]["allowed_cpus"] == [cpu]
    assert (case[0].parent / "solver-affinity").read_text().strip() == str(cpu)
    assert perf_counter() - start < 14
    assert record["status"] == "inconclusive" and record["reason_code"] == "deadline"
    assert record["cases"][0]["status"] == "interrupted"
    assert record["solver_counts"]["native_invocations"] == 1
    assert record["solver_counts"]["operating_points"] == 0
    assert Path(record["result"]).is_file()
    assert_reaped(pid_file)


def test_cancellation_interrupts_real_descendants_and_publishes_nothing(case):
    avl, pid_file = hanging_solver(case)

    async def cancel_running():
        async with anyio.create_task_group() as tasks:
            async def request():
                await service.run_successor_request(case[0], "b19", case[1], anyio.Lock(), avl_command=avl)
            tasks.start_soon(request)
            with anyio.fail_after(20):
                while not pid_file.exists() or len(pid_file.read_text().splitlines()) != 2:
                    await anyio.sleep(.01)
            tasks.cancel_scope.cancel()

    anyio.run(cancel_running)
    assert_nothing_published(case)
    assert_reaped(pid_file)


def test_stop_and_save_before_dispatch_retains_bound_geometry(case):
    stop = Event()

    def event(item):
        assert item["event"] == "geometry"
        stop.set()

    record = run(case, event=event, stop_and_save=stop)
    assert record["reason_code"] == "stop_and_save"
    assert record["cases"][0]["status"] == "unstarted"
    assert record["solver_call_count"] == 0
    assert record["geometry"]["surfaces"]
    assert Path(record["result"]).is_file()


def test_stale_source_after_native_completion_prevents_publication(case):
    def mutate(item):
        if item["event"] == "loads":
            intent = case[0] / "intent.yaml"
            intent.write_bytes(intent.read_bytes() + b"\n# changed after binding\n")

    with pytest.raises(ValueError, match="input changed after snapshot"):
        run(case, event=mutate)
    assert_nothing_published(case)


def test_bad_parent_binding_refused_before_avl_dispatch(case):
    stop = Event()
    stop.set()
    parent = run(case, stop_and_save=stop)
    changed = deepcopy(parent)
    changed["bindings"]["snapshot_hashes"] = {}
    # Both requests can bind inputs and published geometry remains readable.
    with pytest.raises(ValueError, match="snapshot_hashes"):
        run(case, parent=changed)
    assert Path(parent["result"]).is_file()
    assert len(list((case[0] / "runs").iterdir())) == 1


def test_cleanup_failure_prevents_publication(case, monkeypatch):
    finish = service._Worker.finish

    def refused(worker, interrupt):
        finish(worker, interrupt)
        raise RuntimeError("injected cleanup failure")

    monkeypatch.setattr(service._Worker, "finish", refused)
    stop = Event()
    stop.set()
    with pytest.raises(RuntimeError, match="cleanup failure"):
        run(case, stop_and_save=stop)
    assert_nothing_published(case)


def test_disk_failure_prevents_publication(case, monkeypatch):
    write_bytes = Path.write_bytes

    def no_space(path, data):
        if path.name == "result.json" and any(part.startswith(".fw-stage-") for part in path.parts):
            raise OSError(errno.ENOSPC, "injected full disk")
        return write_bytes(path, data)

    monkeypatch.setattr(Path, "write_bytes", no_space)
    stop = Event()
    stop.set()
    with pytest.raises(OSError) as error:
        run(case, stop_and_save=stop)
    assert error.value.errno == errno.ENOSPC
    assert_nothing_published(case)


@pytest.mark.parametrize("fins", [True, False])
def test_real_publication_has_no_lifting_line_attempt(case, fins):
    observed = []
    record = run(case, fins=fins, event=observed.append)
    assert [event["event"] for event in observed] == ["geometry", "loads"]
    assert all(event["provisional"] and event["run_id"] == record["run_id"] for event in observed)
    assert record["bindings"]["fins"] is fins
    assert record["status"] == "completed"
    assert record["solver_counts"]["lifting_line_attempts"] == 0
    assert record["solver_counts"]["native_invocations"] == 1
    assert Path(record["result"]).is_file()


def test_actual_worker_crash_is_not_saved_as_partial(case):
    avl = executable(case, "kill -KILL $PPID")
    with pytest.raises(RuntimeError, match="worker or cleanup exited unsuccessfully"):
        run(case, avl_command=avl)
    assert_nothing_published(case)


def test_normal_hang_fails_and_reaps_real_descendants(case, monkeypatch):
    avl, pid_file = hanging_solver(case)
    monkeypatch.setattr(service, "WORKER_HANG_S", 4.)
    with pytest.raises(TimeoutError, match="normal hang limit"):
        run(case, avl_command=avl)
    assert_reaped(pid_file)
    assert_nothing_published(case)


def test_duplicate_requests_each_get_an_independent_record(case):
    records = []
    stop = Event()
    stop.set()

    async def submit():
        lock = anyio.Lock()

        async def request():
            records.append(await service.run_successor_request(
                case[0], "b19", case[1], lock, stop_and_save=stop
            ))

        async with anyio.create_task_group() as group:
            group.start_soon(request)
            group.start_soon(request)

    anyio.run(submit)
    assert len(records) == 2 and records[0]["run_id"] != records[1]["run_id"]
    assert records[0]["bindings"] == records[1]["bindings"]
    assert all(record["reason_code"] == "stop_and_save" for record in records)
    assert sum(record["solver_call_count"] for record in records) == 0


@pytest.mark.parametrize("commit_first", [False, True])
@pytest.mark.parametrize("direct_task_cancel", [False, True])
def test_cancel_on_either_side_of_commit(case, monkeypatch, commit_first, direct_task_cancel):
    from planeopt import fw_successor_store

    original = fw_successor_store.save_successor_run
    waiting, cancelled, release = Event(), Event(), Event()
    stop = Event()
    stop.set()
    records = []
    request_cancel = service._CommitHandoff.cancel

    def cancel(handoff):
        request_cancel(handoff)
        cancelled.set()

    def save(*args, commit, **kwargs):
        if commit_first:
            record = original(*args, commit=commit, **kwargs)
            waiting.set()
            assert cancelled.wait(5)
            assert release.wait(5)
            return record

        def before_commit(rename):
            waiting.set()
            assert cancelled.wait(5)
            assert release.wait(5)
            commit(rename)

        return original(*args, commit=before_commit, **kwargs)

    monkeypatch.setattr(service._CommitHandoff, "cancel", cancel)
    monkeypatch.setattr(fw_successor_store, "save_successor_run", save)

    async def request():
        records.append(await service.run_successor_request(
            case[0], "b19", case[1], anyio.Lock(), stop_and_save=stop
        ))

    async def await_gate():
        with anyio.fail_after(10):
            while not waiting.is_set():
                await anyio.sleep(.005)

    async def execute():
        if direct_task_cancel:
            task = asyncio.create_task(request())
            await await_gate()
            task.cancel()
            with anyio.fail_after(5):
                while not cancelled.is_set():
                    await anyio.sleep(.005)
            task.cancel()
            await anyio.sleep(.01)
            release.set()
            if commit_first:
                await task
            else:
                with pytest.raises(asyncio.CancelledError):
                    await task
            return
        async with anyio.create_task_group() as tasks:
            tasks.start_soon(request)
            await await_gate()
            tasks.cancel_scope.cancel()
            release.set()

    anyio.run(execute)
    if commit_first:
        record, = records
        assert Path(record["result_path"]).is_file()
        assert record["timing"]["basis"] == "committed_reply"
    else:
        assert not records
        assert_nothing_published(case)


def test_saved_precommit_timing_does_not_claim_on_time(case, monkeypatch):
    from planeopt import fw_successor_store

    original = fw_successor_store.save_successor_run
    stop = Event()
    stop.set()

    def delayed(*args, commit, **kwargs):
        def commit_after_limit(rename):
            sleep(4)
            commit(rename)
        return original(*args, commit=commit_after_limit, **kwargs)

    monkeypatch.setattr(fw_successor_store, "save_successor_run", delayed)
    reply = run(case, stop_and_save=stop, time_limit_s=4)
    saved = fw_successor_store.read_successor_run(case[0], reply["run_id"])
    assert saved["timing"]["basis"] == "before_evidence_staging"
    assert saved["timing"]["precommit_elapsed_s"] > 0
    assert saved["timing"]["elapsed_s"] is saved["timing"]["deadline_overrun_s"] is None
    assert reply["timing"]["deadline_overrun_s"] > 0


def test_crashed_supervisor_guardian_reaps_detached_solver_descendant(case):
    pid_file = case[0].parent / "detached-pids"
    script = executable(case, f"""
        setsid sleep 120 &
        detached=$!
        supervisor=$(ps -o ppid= -p "$PPID")
        printf '%s\n' "$$" "$detached" "$supervisor" > '{pid_file}'
        while [ "$(ps -o sid= -p "$detached" | tr -d ' ')" != "$detached" ]; do sleep .005; done
        kill -KILL $supervisor
        wait
    """)
    with pytest.raises(RuntimeError, match="worker or cleanup exited unsuccessfully"):
        run(case, avl_command=script)
    assert_reaped(pid_file)
    assert_nothing_published(case)


def test_loads_become_complete_only_after_atomic_payload_publication(tmp_path, monkeypatch):
    from planeopt import fw_successor_worker as protocol

    now = [1.]
    write = protocol.write_message

    def delay_payload(directory, name, value):
        if name == "loads.json":
            now[0] += 2.
        write(directory, name, value)

    class Reader:
        def read(self, name):
            return protocol.read_message(tmp_path, name + ".json")

    monkeypatch.setattr(protocol, "perf_counter", lambda: now[0])
    monkeypatch.setattr(protocol, "write_message", delay_payload)
    payload = {"loads": {"value": 4}, "counts": {"native_invocations": 1}}
    write(tmp_path, "loads.json", payload)
    assert service._completed_loads(Reader(), cutoff=2.) is None
    protocol.publish_loads(tmp_path, payload)
    assert service._completed_loads(Reader(), cutoff=2.) is None
    assert service._completed_loads(Reader(), cutoff=3.1) == payload


@pytest.mark.parametrize("has_completion", [False, True])
def test_clean_worker_exit_with_late_marker_saves_deadline_but_missing_marker_fails(
    case, monkeypatch, has_completion
):
    from planeopt import fw_successor_native as native

    class FinishedWorker:
        def __init__(self, directory):
            self.directory = directory
            self.process = self
            self.dispatched = False
            self.request = self.read("request")
            prepared = native.prepare_native(
                self.request["design"], self.request["revision"], catalog_dir=self.request["catalog"],
            )
            service.write_message(directory, "geometry.json", dict(
                geometry=prepared.geometry, bindings=prepared.bindings, finished_at=perf_counter()
            ))

        def read(self, name):
            return service.read_message(self.directory, name + ".json")

        def sample(self):
            pass

        def dispatch(self):
            self.dispatched = True
            if has_completion:
                service.write_message(self.directory, "loads.json", dict(loads={"value": 1}, counts={}))
                service.write_message(self.directory, "completion.json", dict(available_at=self.request["cutoff"]))

        def poll(self):
            return 0 if self.dispatched else None

        def finish(self, interrupt):
            assert not interrupt
            return 0

        def report(self):
            return {}

    monkeypatch.setattr(service, "_Worker", FinishedWorker)
    if has_completion:
        record = run(case, time_limit_s=12)
        assert record["reason_code"] == "deadline"
        assert record["cases"][0]["status"] == "interrupted"
        assert record["cases"][0]["loads"] is None
    else:
        with pytest.raises(RuntimeError, match="omitted its completed case"):
            run(case, time_limit_s=12)
        assert_nothing_published(case)


@pytest.mark.skipif(sys.platform != "linux", reason="Linux subreaper cleanup")
def test_draining_worker_does_not_classify_worker_itself_as_solver_descendant(monkeypatch):
    import psutil

    from planeopt import fw_successor_worker as protocol

    class SelfProcess:
        pid = 123
        returncode = None

        def poll(self):
            return self.returncode

        def kill(self):
            # The worker exits independently while the supervisor is draining.
            self.returncode = 0

    class Parent:
        def children(self, recursive):
            assert recursive
            return [worker] if worker.returncode is None else []

    worker = SelfProcess()
    monkeypatch.setattr(psutil, "Process", lambda: Parent())
    assert protocol._drain(worker) is False
    assert worker.returncode == 0
