import os
from pathlib import Path
import subprocess
from time import perf_counter, sleep

import pytest

from planeopt.fw_m5_pool import RequestPool, ReservationError, WorkerFailure


pytestmark = pytest.mark.skipif(not hasattr(os, "pidfd_open"), reason="Linux request workers")


def hang(marker):
    child = subprocess.Popen(["sleep", "30"])
    marker.write_text(str(child.pid))
    child.wait()


@pytest.mark.parametrize("retained", [True, False])
def test_worker_lifetimes_and_reservations(tmp_path, retained):
    with RequestPool({"pid": os.getpid}, bool, (), workers=1, cpu_slots=1, memory_mib=1024,
                     retained=retained, work_dir=tmp_path) as pool:
        with pytest.raises(ReservationError, match="cannot fit alone"):
            pool.submit("oversized", "pid", memory_mib=1025)
        one = pool.submit("one", "pid", memory_mib=1024)
        assert pool.submit("one", "pid", memory_mib=1024) is one
        two = pool.submit("two", "pid", memory_mib=1024)
        assert (one.result(timeout=5) == two.result(timeout=5)) is retained
    assert all(event["reserved_memory_mib"] == 1024 for event in pool.events if event["event"] == "pool_start")
    assert not pool.events[-1]["forced"]


@pytest.mark.parametrize("retained", [True, False])
def test_deadline_reaps_real_native_descendant(tmp_path, retained):
    marker = tmp_path / "native-pid"
    start = perf_counter()
    with pytest.raises(TimeoutError, match="deadline expired"):
        with RequestPool({"hang": hang}, bool, (), workers=1, cpu_slots=1, memory_mib=128,
                         retained=retained, cutoff=start+1, work_dir=tmp_path) as pool:
            active = pool.submit("native", "hang", marker, memory_mib=128)
            queued = pool.submit("queued", "hang", tmp_path / "queued-pid", memory_mib=128)
            active.result(timeout=5)
    with pytest.raises(TimeoutError, match="deadline expired"):
        queued.result()
    assert not any(event["event"] == "pool_start" and event.get("job") == "queued" for event in pool.events)
    assert not (tmp_path / "queued-pid").exists()
    assert not Path(f"/proc/{int(marker.read_text())}").exists()
    assert perf_counter() - start < 5
    assert pool.events[-1]["interrupted"]


def test_worker_crash_invalidates_pending_work(tmp_path):
    with pytest.raises((WorkerFailure, EOFError)):
        with RequestPool({"exit": os._exit, "pid": os.getpid}, bool, (), workers=1, cpu_slots=1,
                         memory_mib=128, work_dir=tmp_path) as pool:
            one = pool.submit("crash", "exit", 37, memory_mib=128)
            two = pool.submit("queued", "pid", memory_mib=128)
            one.result(timeout=5)
    assert two.done()
    assert not any(event.get("job") == "queued" and event["event"] == "pool_start" for event in pool.events)


def block_until(path):
    while not path.exists():
        sleep(.01)
    return os.getpid()


@pytest.mark.parametrize(("budget", "concurrent"), [(128, False), (256, True)])
def test_parallel_admission_distinguishes_memory_contention(tmp_path, budget, concurrent):
    if len(os.sched_getaffinity(0)) < 2:
        pytest.skip("requires two available CPUs")
    latch = tmp_path / "latch"
    with RequestPool({"block": block_until, "pid": os.getpid}, bool, (), workers=2, cpu_slots=2,
                     memory_mib=budget, work_dir=tmp_path) as pool:
        first = pool.submit("blocked", "block", latch, memory_mib=128)
        second = pool.submit("independent", "pid", memory_mib=128)
        try:
            if concurrent:
                assert second.result(timeout=3) > 0
            else:
                assert not second.done()
        finally:
            latch.touch()
        assert first.result(timeout=3) > 0
        assert second.result(timeout=3) > 0
    starts = [event for event in pool.events if event["event"] == "pool_start"]
    assert max(event["reserved_cpus"] for event in starts) == (2 if concurrent else 1)
    assert max(event["reserved_memory_mib"] for event in starts) == budget


def test_cancel_reaps_native_process_before_return(tmp_path):
    marker = tmp_path / "native-pid"
    pool = RequestPool({"hang": hang}, bool, (), workers=1, cpu_slots=1, memory_mib=128,
                       work_dir=tmp_path)
    pool.submit("native", "hang", marker, memory_mib=128)
    try:
        until = perf_counter() + 3.
        while not marker.exists() and perf_counter() < until:
            sleep(.01)
        pid = int(marker.read_text())
    finally:
        pool.shutdown(cancel=True)
    assert not Path(f"/proc/{pid}").exists()
    assert pool.events[-1]["interrupted"]

def test_idle_context_is_shed_without_double_charging_active_worker(tmp_path):
    if len(os.sched_getaffinity(0)) < 2:
        pytest.skip("requires two available CPUs")
    latch = tmp_path / "latch"
    with RequestPool({"block": block_until, "pid": os.getpid}, bool, (), workers=2, cpu_slots=2,
                     memory_mib=512, work_dir=tmp_path) as pool:
        first = pool.submit("first", "block", latch, memory_mib=128)
        second = pool.submit("second", "block", latch, memory_mib=128)
        until = perf_counter() + 3
        while sum(event["event"] == "pool_start" for event in pool.events) < 2 and perf_counter() < until:
            sleep(.01)
        latch.touch()
        initial = {first.result(timeout=3), second.result(timeout=3)}
        assert len(initial) == 2
        final = pool.submit("exclusive", "pid", memory_mib=512).result(timeout=3)
        assert final in initial
    resets = [event for event in pool.events if event["event"] == "pool_reset"]
    assert len(resets) == 1
    exclusive, = [event for event in pool.events
                  if event["event"] == "pool_start" and event["job"] == "exclusive"]
    assert exclusive["idle_memory_mib"] == 0
    assert exclusive["total_accounted_memory_mib"] == 512


def test_physical_headroom_waits_then_admits(monkeypatch, tmp_path):
    from planeopt import fw_m5_pool

    memory = {"available": 96}
    monkeypatch.setattr(fw_m5_pool, "memory_capacity_mib", lambda: (1024, memory["available"]))
    with RequestPool({"pid": os.getpid}, bool, (), workers=1, cpu_slots=1, memory_mib=4096,
                     work_dir=tmp_path) as pool:
        with pytest.raises(ReservationError, match="cannot fit alone"):
            pool.submit("too-large", "pid", memory_mib=1025)
        result = pool.submit("waiting", "pid", memory_mib=128)
        until = perf_counter() + 3.
        while not any(event["event"] == "pool_wait_host_memory" for event in pool.events):
            assert perf_counter() < until
            sleep(.01)
        assert not result.done()
        memory["available"] = 512
        assert result.result(timeout=3) > 0
    started, = [event for event in pool.events if event["event"] == "pool_start"]
    assert started["outstanding_host_memory_mib"] <= started["available_host_memory_mib"]


@pytest.mark.parametrize("deadline", [False, True])
def test_overlapping_requests_reap_independently(tmp_path, deadline):
    from planeopt.fw_m5_pool import _get_subreaper

    previous = _get_subreaper()
    operations = {"hang": hang, "pid": os.getpid}
    marker = tmp_path / "native-pid"
    with RequestPool(operations, bool, (), workers=1, cpu_slots=1, memory_mib=128,
                     work_dir=tmp_path) as earlier:
        with RequestPool(operations, bool, (), workers=1, cpu_slots=1, memory_mib=128,
                         work_dir=tmp_path) as later:
            active = later.submit("blocked", "hang", marker, memory_mib=128)
            pending = later.submit("pending", "pid", memory_mib=128)
            until = perf_counter() + 5
            while not marker.exists() or not marker.read_text():
                assert perf_counter() < until
                sleep(.01)
            pid = int(marker.read_text())

            assert earlier.submit("successful", "pid", memory_mib=128).result(timeout=5) > 0
            earlier.shutdown()
            assert _get_subreaper() == 1
            assert Path(f"/proc/{pid}").exists()

            if deadline:
                later.cutoff = perf_counter()
                with pytest.raises(TimeoutError, match="deadline expired"):
                    active.result(timeout=5)
            later.shutdown(cancel=True)
            error, message = (TimeoutError, "deadline expired") if deadline else (WorkerFailure, "cancelled")
            for future in (active, pending):
                with pytest.raises(error, match=message):
                    future.result(timeout=5)
            assert not any(event["event"] == "pool_finish" for event in later.events)

    assert _get_subreaper() == previous
    assert not Path(f"/proc/{pid}").exists()
    assert not list(tmp_path.glob("fw-m5-pool-*"))


def lose_after_spawn(marker):
    child = subprocess.Popen(["sleep", "30"])
    marker.write_text(str(child.pid))
    os._exit(37)


@pytest.mark.parametrize("retained", [False, True])
def test_worker_loss_reaps_orphan_and_blocked_job(tmp_path, retained):
    marker = tmp_path / "orphan-pid"
    operations = {"lose": lose_after_spawn, "pid": os.getpid}
    with pytest.raises((WorkerFailure, EOFError, ConnectionResetError)):
        with RequestPool(operations, bool, (), workers=1, cpu_slots=1, memory_mib=128,
                         retained=retained, work_dir=tmp_path) as pool:
            lost = pool.submit("lost", "lose", marker, memory_mib=128)
            pending = pool.submit("pending", "pid", memory_mib=128)
            lost.result(timeout=5)
    assert type(pending.exception(timeout=5)) is type(lost.exception(timeout=5))
    assert not Path(f"/proc/{int(marker.read_text())}").exists()
    assert not list(tmp_path.glob("fw-m5-pool-*"))
    assert not any(event["event"] == "pool_finish" for event in pool.events)
