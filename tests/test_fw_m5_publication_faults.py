"""Solver-free fault injection for frozen M5 request and publication boundaries."""

from argparse import Namespace
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import ExitStack, nullcontext
import csv
from errno import ENOSPC
from hashlib import sha256
import os
from threading import Barrier
from time import perf_counter

import pytest

from planeopt.fw_m5_schedule import run_ready_queue
from planeopt.fw_successor_mission import run_mission
from test_fw_m5_schedule import BINDING, Trim, mission  # noqa: F401
from tools import fw_m4_benchmark as m4, fw_m5_benchmark as m5, fw_m5_runtime as runtime
from tools.fw_m3_benchmark_evidence import encoded


def make_runtime(folder, *, limit=None):
    folder.mkdir()
    inputs = folder / "inputs"
    inputs.mkdir()
    fixture = inputs / "fixture.dat"
    fixture.write_bytes(b"original")
    mission_path, avl, flow = (folder / name for name in ("mission.json", "avl", "flow5"))
    for path in (mission_path, avl, flow):
        path.write_bytes(path.name.encode())
    stamp = dict(inputs_sha256={fixture.name: digest(fixture)}, mission_sha256=digest(mission_path),
                 avl_sha256=digest(avl), flow5_sha256=digest(flow))
    (folder / "provenance.json").write_bytes(encoded(stamp))
    args = Namespace(scheduler={"mode": "queue", "time_limit_s": limit}, inputs=inputs,
                     mission=mission_path, avl=avl, flow5_worker=flow, output=folder)
    return runtime.Runtime(args), fixture


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def test_m5_two_requests_stage_concurrently_publish_independently(tmp_path, monkeypatch):
    requests = [make_runtime(tmp_path / tag)[0] for tag in ("one", "two")]
    barrier = Barrier(len(requests))
    atomic = runtime.atomic

    def stage(path, payload):
        atomic(path, payload)
        assert not (path.parent / "result.json.gz").exists()
        assert path.read_bytes() == payload
        barrier.wait(timeout=5)

    monkeypatch.setattr(runtime, "atomic", stage)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(request.publish, request.args.output / "result.json.gz",
                               request.args.output.name.encode()) for request in requests]
        for future in futures:
            future.result(timeout=5)
    for request in requests:
        folder = request.args.output
        assert (folder / "result.json.gz").read_bytes() == folder.name.encode()
        assert not list(folder.glob("*.pending"))


@pytest.mark.parametrize("failure", ["disk", "stale_input", "stale_binary", "stale_mission", "stale_flow", "deadline"])
def test_m5_rejects_staged_commit_and_removes_pending_payload(tmp_path, monkeypatch, failure):
    folder = tmp_path / "request"
    now = [100.0]
    monkeypatch.setattr(runtime, "perf_counter", lambda: now[0])
    request, fixture = make_runtime(folder, limit=5)
    original = runtime.atomic
    stale_bindings = dict(stale_binary=request.args.avl, stale_mission=request.args.mission,
                          stale_flow=request.args.flow5_worker)

    def stage(path, payload):
        original(path, payload)
        if failure == "disk":
            # The staging file already exists, so exercise the finally cleanup
            # even if a later filesystem write operation fails.
            raise OSError(ENOSPC, "injected staging disk exhaustion")
        if failure == "stale_input":
            fixture.write_bytes(b"changed after staging")
        elif failure in stale_bindings:
            stale_bindings[failure].write_bytes(b"changed after staging")
        else:
            now[0] += 5.0

    monkeypatch.setattr(runtime, "atomic", stage)
    expected = {"disk": (OSError, "disk exhaustion"), "stale_input": (ValueError, "input bindings changed"),
                "deadline": (TimeoutError, "deadline expired")}
    expected.update(dict.fromkeys(stale_bindings, (ValueError, "differs from request provenance")))
    kind, message = expected[failure]
    result = folder / "result.json.gz"
    with pytest.raises(kind, match=message):
        request.publish(result, b"validated data")
    assert not result.exists()
    assert not list(folder.glob("*.pending"))
    assert not (folder / "client.json").exists()


def test_m5_comparison_lock_remains_exclusive_under_contention(tmp_path, monkeypatch):
    fcntl = pytest.importorskip("fcntl")
    # The contender must stop before constructing a binding or starting a service.
    monkeypatch.setattr(m4, "configure", lambda _: None)
    monkeypatch.setattr(m5, "binding", lambda _: pytest.fail("contender advanced past the lock"))
    contender = Namespace(output=tmp_path, resume=True, dry_run=False)
    with (tmp_path / "comparison.lock").open("ab") as owner:
        fcntl.flock(owner, fcntl.LOCK_EX)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(m5.compare, contender)
            with pytest.raises(BlockingIOError):
                future.result(timeout=5)
        assert not (tmp_path / "comparison.json").exists()


def test_m5_resume_preserves_uncommitted_work_and_conditions_warm_service(tmp_path, monkeypatch):
    folder = tmp_path / "warm-2-queue-direct"
    folder.mkdir()
    (folder / "result.json.gz").write_bytes(b"server result without client receipt")
    args = Namespace(output=tmp_path, memory_mib=4096, retained=True, avl=tmp_path / "stock-avl")
    monkeypatch.setattr(m5.os, "sched_getaffinity", lambda _: {0}, raising=False)
    monkeypatch.setattr(m5, "service", lambda _: nullcontext(("fake service", 0.0)))
    monkeypatch.setattr(m5, "validate_sample", lambda path, **_: path.name)
    requests = []

    def submit(options, child, startup):
        requests.append(options.label)
        options.output.mkdir()

    monkeypatch.setattr(m4, "request", submit)
    with ExitStack() as stack:
        result = m5.sample(args, folder, "queue-direct", "warm-2", {}, stack)
    assert result == folder.name
    assert requests == [f"recovery-{folder.name}-0", folder.name]
    preserved = tmp_path / f"interrupted-{folder.name}-0" / "result.json.gz"
    assert preserved.read_bytes() == b"server result without client receipt"


def test_m5_queue_rejects_duplicate_case_result_substituted_for_another_job(mission):
    previous = None
    submitted = []

    def submit_case(scope, prior, evidence, *, memory_mib):
        nonlocal previous
        submitted.extend(scope)
        if previous is None:
            completed = run_mission(mission, Trim(), scope=scope, prior=prior, bindings=BINDING)
            now = perf_counter()
            previous = completed, {scope[0]: {}}, {"started": now, "finished": now}
        future = Future()
        future.set_result(previous)
        return future

    def sweep():
        done = Future()
        done.set_result(None)
        return done

    with pytest.raises(ValueError, match="Unexpected or duplicate ready queue case result"):
        run_ready_queue(mission, submit_case=submit_case, submit_sweep=sweep,
                        submit_flow=lambda *_: pytest.fail("flow5 should not dispatch"),
                        workers=1, memory_mib=12288, switches=(), emit=lambda **_: None,
                        drain=lambda: None, flow_enabled=False)
    assert len(submitted) == 2 and submitted[0] != submitted[1]


@pytest.mark.parametrize("overrun", ["avl", "avl_process", "vsm_states", "vsm_native", "vsm_refinement", "flow5"])
def test_m5_rate_or_count_overrun_is_rejected_after_exact_limit_passes(tmp_path, overrun):
    with m4.LEDGER.open(encoding="utf8", newline="") as stream:
        records = {row["id"]: {"execution": "declared-gap", "phase": row["phase"], "counts": {}}
                   for row in csv.DictReader(stream) if row["execution"] == "declared-gap"}
    avl = {"operating_points": 12, "process_starts": 12}
    records["verified.cruise.off"] = {"execution": "dispatched", "phase": "cruise", "counts": avl}
    vsm = {"requested_states": 13, "native_calls": 104, "refinements": 4, "refinement_allowance": 4}
    flow = dict(counts=dict(cases=2, native_invocations=4), enabled=True,
                selection={phase: {"selected": {"case_id": phase}} for phase in ("cruise", "climb")},
                comparisons={phase: {"case_id": phase, "artifacts": {}} for phase in ("cruise", "climb")})
    m4.verify_limits({"records": records}, {"counts": vsm})
    m4.verify_flow5(flow, tmp_path)
    if overrun == "flow5":
        flow["counts"]["native_invocations"] += 1
        with pytest.raises(ValueError, match="Flow5 exceeded"):
            m4.verify_flow5(flow, tmp_path)
        return
    counter, key = {"avl": (avl, "operating_points"), "avl_process": (avl, "process_starts"),
                    "vsm_states": (vsm, "requested_states"), "vsm_native": (vsm, "native_calls"),
                    "vsm_refinement": (vsm, "refinements")}[overrun]
    counter[key] += 1
    with pytest.raises(ValueError, match="AVL allowance|VSM exceeded"):
        m4.verify_limits({"records": records}, {"counts": vsm})


def test_m5_concurrent_rename_failure_cleans_only_failed_request(tmp_path, monkeypatch):
    bad, good = [make_runtime(tmp_path / tag)[0] for tag in ("failed", "current")]
    barrier = Barrier(2)
    real_replace = type(tmp_path).replace

    def replace(path, destination):
        if path.suffix == ".pending":
            barrier.wait(timeout=5)
            if path.parent == bad.args.output:
                raise PermissionError("injected rename failure")
        return real_replace(path, destination)

    monkeypatch.setattr(type(tmp_path), "replace", replace)
    failed = bad.args.output / "result.json.gz"
    committed = good.args.output / "result.json.gz"
    with ThreadPoolExecutor(max_workers=2) as pool:
        one = pool.submit(bad.publish, failed, b"bad")
        two = pool.submit(good.publish, committed, b"good")
        with pytest.raises(PermissionError, match="rename failure"):
            one.result(timeout=8)
        two.result(timeout=8)
    assert not failed.exists()
    assert not (bad.args.output / "client.json").exists()
    assert committed.read_bytes() == b"good"
    assert not list(tmp_path.glob("*/*.pending"))


@pytest.mark.skipif(not hasattr(os, "pidfd_open"), reason="Linux request workers")
@pytest.mark.parametrize("trace_fails", [False, True])
def test_m5_failed_request_drains_partial_trace_and_removes_power_cache(tmp_path, monkeypatch, trace_fails):
    from planeopt.fw_m5_power_cache import POLICY

    request, _ = make_runtime(tmp_path / "request")
    folder = request.args.output
    request.config.update(retained=True, memory_mib=128, cpu_slots=1, available_power_cache=POLICY)
    request.args.workers = 1
    monkeypatch.setattr(request, "freeze_allowances", lambda _rows: None)
    atomic = runtime.atomic

    def write(path, payload):
        if trace_fails and path.name == "worker-trace.json":
            raise OSError(ENOSPC, "injected trace disk exhaustion")
        atomic(path, payload)

    monkeypatch.setattr(runtime, "atomic", write)
    error, message = (OSError, "trace disk exhaustion") if trace_fails else (InterruptedError, "cancelled")
    with pytest.raises(error, match=message):
        with request.pool({}, []):
            request.events.put(dict(event="avl_start", at=perf_counter(), pid=42))
            raise InterruptedError("cancelled")
    assert request.attempts[0]["pid"] == 42
    assert (folder / "worker-trace.json").is_file() is (not trace_fails)
    assert not (folder / "available-power-cache").exists()
    assert not list(folder.glob("fw-m5-pool-*"))
    assert not (folder / "result.json.gz").exists()
    assert not (folder / "client.json").exists()
