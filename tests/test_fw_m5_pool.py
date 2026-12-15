import os
from pathlib import Path
import subprocess
from time import perf_counter

import pytest

from planeopt.fw_m5_pool import RequestPool, ReservationError, WorkerFailure


pytestmark = pytest.mark.skipif(not hasattr(os, "pidfd_open"), reason="Linux request workers")


def hang(marker):
    child = subprocess.Popen(["sleep", "30"])
    marker.write_text(str(child.pid))
    child.wait()


@pytest.mark.parametrize("retained", [True, False])
def test_worker_lifetimes_and_reservations(tmp_path, retained):
    with RequestPool({"pid": os.getpid}, bool, (), workers=1, cpu_slots=1, memory_mib=128,
                     retained=retained, work_dir=tmp_path) as pool:
        with pytest.raises(ReservationError, match="cannot fit alone"):
            pool.submit("oversized", "pid", memory_mib=129)
        one = pool.submit("one", "pid", memory_mib=128)
        assert pool.submit("one", "pid", memory_mib=128) is one
        two = pool.submit("two", "pid", memory_mib=128)
        assert (one.result(timeout=5) == two.result(timeout=5)) is retained
    assert all(event["reserved_memory_mib"] == 128 for event in pool.events if event["event"] == "pool_start")
    assert not pool.events[-1]["forced"]


@pytest.mark.parametrize("retained", [True, False])
def test_deadline_reaps_real_native_descendant(tmp_path, retained):
    marker = tmp_path / "native-pid"
    start = perf_counter()
    with pytest.raises(TimeoutError, match="deadline expired"):
        with RequestPool({"hang": hang}, bool, (), workers=1, cpu_slots=1, memory_mib=128,
                         retained=retained, cutoff=start+1, work_dir=tmp_path) as pool:
            pool.submit("native", "hang", marker, memory_mib=128).result(timeout=5)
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
