"""Exercise available-power single flight across distinct Linux processes."""

import os
from time import perf_counter, sleep

import pytest
import sys

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="M5 runs on Linux")
if sys.platform == "linux":
    from planeopt.fw_m5_pool import RequestPool
    from planeopt.fw_m5_power_cache import AvailablePowerCache


def run_lookup(directory, key, gap=False):
    events = []
    cache = AvailablePowerCache(directory, None, lambda event, **details: events.append((event, details)))

    def solve():
        sleep(.06)
        if gap:
            raise ValueError("outside installed power envelope")
        return {"input": key, "thrust_n": 5.}

    try:
        output = cache.lookup(key, solve)
    except ValueError as error:
        output = str(error)
    return output, events


@pytest.mark.parametrize("gap", [False, True])
@pytest.mark.parametrize("workers", [1, 2])
def test_shared_power_owner_is_counted_once(tmp_path, workers, gap):
    if len(os.sched_getaffinity(0)) < workers:
        pytest.skip("requires requested CPUs")
    with RequestPool({"lookup": run_lookup}, bool, (), workers=workers, cpu_slots=workers,
                     retained=False, memory_mib=2048, work_dir=tmp_path) as pool:
        key = 12., 101325., 299.15, 2., None, None
        other = 12., 101325., 299.15, 2., None, 24.
        jobs = [pool.submit(index, "lookup", tmp_path, operand, gap, memory_mib=512)
                for index, operand in enumerate((key, key, other, key))]
        observations = [future.result(timeout=5) for future in jobs]
    assert observations[0][0] == observations[1][0] == observations[3][0]
    events = [event for _, trace in observations for event, _ in trace]
    assert events.count("power_call") == events.count("power_cache_hit") == 2
    assert len(list(tmp_path.glob("*.value"))) == 2


def test_cache_wait_respects_request_deadline_without_call(tmp_path):
    from planeopt.fw_successor_native import NativeCutoff
    from threading import Thread
    import fcntl

    cache = AvailablePowerCache(tmp_path, perf_counter() + .05, lambda *_args, **_kwargs: None)
    key = (12.,)
    path = tmp_path / f"{cache._identity(key)}.lock"
    errors = []

    def wait():
        try:
            cache.lookup(key, lambda: pytest.fail("contending worker should not call power"))
        except NativeCutoff as error:
            errors.append(error)

    with path.open("ab") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        worker = Thread(target=wait)
        worker.start()
        worker.join(1)
        assert not worker.is_alive()
    assert len(errors) == 1
    assert not list(tmp_path.glob("*.value"))
