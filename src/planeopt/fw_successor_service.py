"""Opt-in, single-case lifecycle for the experimental flying-wing solver."""

from collections import defaultdict
from contextlib import suppress
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
from time import perf_counter
from uuid import uuid4

import psutil

from . import fingerprint
from .fw_successor_native import ENGINE, POLICY, TIMEOUT_S
from .fw_successor_worker import read_message, write_message
from .mvp_candidate import has_candidate
from .mvp_power import catalog_parts
from .mvp_runtime import EvaluationCancelled, WorkDeadline
from .mvp_screen_service import _snapshot_hashes
from .mvp_server import child, input_snapshot, run_in_thread, snapshot_inputs


KIND = "fw_successor"
SCHEMA_VERSION = 1
CG_POLICY = "no-cg-grid-v1"
CASE_ID = "warm-forward-expected-cruise-off"
POLL_S = .01
STOP_GRACE_S = 1.
WORKER_HANG_S = TIMEOUT_S + 10.
PEAK_SAMPLE_S = .1
THREAD_OPTIONS = ("OMP_NUM_THREADS", "OMP_THREAD_LIMIT", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
                  "BLIS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS")


def _timing(started, deadline, phases):
    now = perf_counter()
    return dict(phases, elapsed_s=now - started,
                work_cutoff_s=deadline.cutoff - started if deadline else None,
                cleanup_publication_allowance_s=deadline.cleanup_allowance_s if deadline else None,
                deadline_overrun_s=max(0., now - deadline.deadline) if deadline else None)


def _not_started(revision, started, deadline, phases, phase):
    reason = "deadline_before_snapshot"
    return dict(kind=KIND, schema_version=SCHEMA_VERSION, engine=ENGINE, revision=revision,
                status="inconclusive", reason_code=reason, phase=phase, run_id=None, result=None, result_path=None,
                solver_counts=_counts(), solver_call_count=0, timing=_timing(started, deadline, phases))


def _counts(dispatched=False, invocation=False):
    return dict(requested_cases=1, scheduled_tasks=int(dispatched), native_invocations=int(invocation),
                operating_points=0, retries=0, lifting_line_attempts=0)


def _parent_matches(parent, bindings):
    if parent is None:
        return
    old = parent.get("bindings", {})
    differences = [name for name in ("engine", "policy", "cg_policy", "design_folder", "revision", "input_hashes",
                                     "snapshot_hashes", "model_sha256", "solver", "fins")
                   if old.get(name) != bindings[name]]
    if parent.get("kind") != KIND or parent.get("schema_version") != SCHEMA_VERSION:
        differences.insert(0, "record kind or evidence schema")
    if differences:
        raise ValueError(f"Successor parent {parent.get('run_id')} is incompatible ({', '.join(differences)})")


def _assemble_cases(planned, returned, omissions):
    """Match by ID, retaining later completions and ignoring identical duplicate responses."""
    by_id = {}
    for case_id, payload in returned:
        if case_id not in planned:
            raise ValueError(f"Unexpected successor case {case_id}")
        if case_id in by_id and by_id[case_id] != payload:
            raise ValueError(f"Conflicting duplicate successor case {case_id}")
        by_id[case_id] = payload
    return [dict(case_id=case_id, status="completed", loads=by_id[case_id], omission=None)
            if case_id in by_id else dict(case_id=case_id, loads=None, **omissions[case_id])
            for case_id in dict.fromkeys(planned)]


class _Worker:
    def __init__(self, directory):
        self.directory = directory
        self.peak_rss = 0
        self.cpu_by_process = defaultdict(float)
        self.sampled_at = 0.
        environment = dict(os.environ, **dict.fromkeys(THREAD_OPTIONS, "1"))
        with (directory / "worker.log").open("wb") as log:
            self.process = subprocess.Popen(
                [sys.executable, "-m", "planeopt.fw_successor_worker", "supervise", str(directory), str(os.getpid())],
                start_new_session=True, stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=environment,
            )

    def read(self, name):
        return read_message(self.directory, name + ".json")

    def dispatch(self):
        write_message(self.directory, "dispatch.json", {"run": True})

    def sample(self):
        now = perf_counter()
        if now - self.sampled_at < PEAK_SAMPLE_S:
            return
        self.sampled_at = now
        with suppress(psutil.NoSuchProcess, psutil.AccessDenied):
            root = psutil.Process(self.process.pid)
            rss = 0
            for process in (root, *root.children(recursive=True)):
                with suppress(psutil.NoSuchProcess, psutil.AccessDenied):
                    rss += process.memory_info().rss
                    cpu = process.cpu_times()
                    self.cpu_by_process[process.pid] = cpu.user + cpu.system
            self.peak_rss = max(self.peak_rss, rss)

    def finish(self, interrupt):
        if interrupt and self.process.poll() is None:
            # The marker also handles a stop during interpreter startup before a handler exists.
            (self.directory / "stop").touch()
        try:
            status = self.process.wait(timeout=STOP_GRACE_S)
        except subprocess.TimeoutExpired as error:
            with suppress(ProcessLookupError):
                os.killpg(self.process.pid, signal.SIGKILL)
            self.process.wait(timeout=STOP_GRACE_S)
            raise RuntimeError("Successor worker cleanup failed") from error
        if status:
            with suppress(ProcessLookupError):
                os.killpg(self.process.pid, signal.SIGKILL)
            return status
        try:
            os.killpg(self.process.pid, 0)
        except ProcessLookupError:
            return status
        with suppress(ProcessLookupError):
            os.killpg(self.process.pid, signal.SIGKILL)
        raise RuntimeError("Successor worker cleanup left a surviving process")

    def report(self):
        return dict(peak_sampled_process_tree_rss_bytes=self.peak_rss, sampled_cpu_s=sum(self.cpu_by_process.values()),
                    resource_sample_interval_s=PEAK_SAMPLE_S, numerical_workers=1, math_threads_per_worker=1)


def _validate_bindings(frozen, revision, snapshot_hashes, design_name, catalog):
    bindings = dict(frozen, snapshot_hashes=snapshot_hashes, cg_policy=CG_POLICY, design_folder=design_name)
    if (bindings.get("revision") != revision or bindings.get("engine") != ENGINE or bindings.get("policy") != POLICY
            or bindings.get("model_sha256") != fingerprint._package_digest().hex()
            or not isinstance(bindings.get("input_hashes"), dict)
            or not bindings["input_hashes"]):
        raise ValueError("Invalid successor worker revision, engine, policy or input bindings")
    inputs = bindings["input_hashes"]
    design = f"designs/{design_name}"
    expected = {f"{design}/{name}": inputs.get(name) for name in ("intent.yaml", "workbook.xlsx")}
    expected.update({f"{design}/geometry/{revision}/{name}": digest for name, digest in inputs.items()
                     if name not in ("intent.yaml", "workbook.xlsx", "catalog")})
    expected_catalog = sha256(json.dumps(catalog_parts(catalog), sort_keys=True).encode()).hexdigest()
    if (not all(name in snapshot_hashes and snapshot_hashes[name] == digest for name, digest in expected.items())
            or inputs.get("catalog") != expected_catalog
            or f"{design}/geometry/{revision}/candidate.json" not in expected):
        raise ValueError("Successor worker input hashes differ from the frozen snapshot")
    _check_solver(bindings)
    return bindings


def _check_solver(bindings):
    solver = bindings["solver"]
    if sha256(Path(solver["executable"]).read_bytes()).hexdigest() != solver["executable_sha256"]:
        raise ValueError("The bound AVL executable changed")


def _capture_snapshot(design, revision, catalog_dir, snapshot):
    checks = []
    local, catalog = snapshot_inputs(design, revision, catalog_dir, snapshot, recheck=checks.append)
    return local, catalog, _snapshot_hashes(snapshot), checks[0]


async def run_successor_request(design, revision, catalog_dir, evaluating, *, time_limit_s=None,
                                started=None, fins=True, avl_command=None, parent=None, event=None,
                                stop_and_save=None, capture=True):
    """Run one real cruise case through the shared evaluation lock and isolated Linux worker.

    The optional event callback runs in the lifecycle thread. Ordinary cancellation
    cancels the async request. A threading.Event requests a distinct stop-and-save.
    """
    import anyio

    started = perf_counter() if started is None else started
    deadline = WorkDeadline.from_time_limit(time_limit_s, started_at=started)
    design, catalog_dir = Path(design), Path(catalog_dir)
    if sys.platform != "linux":
        raise ValueError("The experimental successor needs Linux process supervision. Use Linux or WSL.")
    if type(fins) is not bool or type(capture) is not bool:
        raise ValueError("fins and capture must be booleans")
    if not has_candidate(child(child(design, "geometry"), revision)):
        raise ValueError("The experimental successor requires an exported candidate revision")
    if parent is not None and (parent.get("kind") != KIND or parent.get("schema_version") != SCHEMA_VERSION):
        raise ValueError("The parent record's engine or evidence schema is incompatible with the experimental successor")
    if parent is not None and (parent.get("design_folder"), parent.get("revision")) != (design.name, revision):
        raise ValueError("The parent record belongs to a different design or revision")
    queued = perf_counter()
    phases = dict(validation_s=queued - started, time_limit_s=time_limit_s)
    if deadline and deadline.expired():
        return _not_started(revision, started, deadline, phases, "validation")
    with anyio.move_on_after(deadline.remaining_work() if deadline else None) as waiting:
        await evaluating.acquire()
    phases["queue_s"] = perf_counter() - queued
    if waiting.cancelled_caught:
        return _not_started(revision, started, deadline, phases, "queue")
    cancelled = Event()
    stopping = stop_and_save or Event()
    try:
        if deadline and deadline.expired():
            return _not_started(revision, started, deadline, phases, "queue")
        return await run_in_thread(
            lambda: _request(design, revision, catalog_dir, started, deadline, phases, cancelled,
                             stopping, fins, avl_command, parent, event, capture),
            mark_cancelled=cancelled.set,
        )
    finally:
        evaluating.release()


def _request(design, revision, catalog_dir, started, deadline, phases, cancelled, stopping, fins,
             avl_command, parent, event, capture):
    from .fw_successor_store import save_successor_run

    run_id = f"{KIND}-{uuid4().hex}"
    bindings = None

    def emit(event_type, **payload):
        phases[f"{event_type}_ready_s"] = perf_counter() - started
        if event and capture:
            event(deepcopy(dict(event=event_type, provisional=True, run_id=run_id, case_id=CASE_ID,
                                engine=ENGINE, revision=revision, schema_version=SCHEMA_VERSION,
                                elapsed_s=perf_counter() - started, bindings=bindings, **payload)))

    def check_cancelled():
        if cancelled.is_set():
            raise EvaluationCancelled

    def check_bindings():
        check_cancelled()
        fingerprint.require_unchanged_package()
        check_source()
        if _snapshot_hashes(snapshot) != hashes:
            raise ValueError("Frozen input bytes changed before successor publication")
        _check_solver(bindings)
        check_cancelled()

    capture_started = perf_counter()
    with input_snapshot() as snapshot, TemporaryDirectory(prefix="planeopt-fw-successor-") as private:
        fingerprint.require_unchanged_package()
        local, catalog, hashes, check_source = _capture_snapshot(design, revision, catalog_dir, snapshot)
        phases["snapshot_s"] = perf_counter() - capture_started
        check_cancelled()
        if deadline and deadline.expired():
            return _not_started(revision, started, deadline, phases, "snapshot")
        directory = Path(private)
        write_message(directory, "request.json", dict(
            design=str(local), revision=revision, catalog=str(catalog), fins=fins,
            avl_command=str(avl_command) if avl_command is not None else None,
            cutoff=deadline.cutoff if deadline else None, capture=capture,
        ))
        worker_started = perf_counter()
        worker = _Worker(directory)
        geometry = None
        dispatched = False
        outcome = None
        stop_reason = None
        dispatch_started = None
        completion_cutoff = deadline.cutoff if deadline else float("inf")
        try:
            while True:
                check_cancelled()
                worker.sample()
                if bindings is None and (prepared := worker.read("geometry")) is not None:
                    if prepared["finished_at"] < completion_cutoff:
                        bindings = _validate_bindings(prepared["bindings"], revision, hashes, design.name, catalog)
                        if bindings["fins"] != fins:
                            raise ValueError("The successor worker changed the requested fin configuration")
                        _parent_matches(parent, bindings)
                        check_bindings()
                        if perf_counter() < completion_cutoff:
                            geometry = prepared["geometry"]
                            phases["bindings_s"] = perf_counter() - worker_started
                            emit("geometry", geometry=geometry)
                if (candidate := worker.read("loads")) is not None and candidate["finished_at"] < completion_cutoff:
                    outcome = candidate
                    emit("loads", loads=outcome["loads"], solver_counts=outcome["counts"])
                    break
                status = worker.process.poll()
                if status is not None:
                    break
                if deadline and deadline.expired():
                    stop_reason = "deadline"
                    break
                if geometry is not None and stopping.is_set():
                    stop_reason = "stop_and_save"
                    completion_cutoff = min(completion_cutoff, perf_counter())
                    break
                if geometry is not None and not dispatched:
                    check_cancelled()
                    worker.dispatch()
                    dispatched = True
                    dispatch_started = perf_counter()
                if perf_counter() - (dispatch_started or worker_started) > WORKER_HANG_S:
                    raise TimeoutError("The successor worker exceeded its normal hang limit")
                cancelled.wait(min(POLL_S, deadline.remaining_work()) if deadline else POLL_S)
        except BaseException:
            worker.finish(interrupt=True)
            raise
        cleanup_started = perf_counter()
        status = worker.finish(interrupt=stop_reason is not None)
        phases.update(work_s=cleanup_started - worker_started, cleanup_s=perf_counter() - cleanup_started)
        check_cancelled()

        invocation = worker.read("invocation")
        if error := worker.read("error"):
            # Only the caller work limit may turn a numerical timeout into a clean partial result.
            timeout_at_cutoff = (error["timeout"] and deadline and error["at"] >= deadline.cutoff
                                 and dispatched and (invocation is None
                                 or deadline.cutoff - invocation["at"] < TIMEOUT_S))
            if timeout_at_cutoff:
                stop_reason = "deadline"
            else:
                raise RuntimeError(f"Successor worker {error['type']}. {error['message']}")
        elif status:
            raise RuntimeError(f"Successor worker or cleanup exited unsuccessfully ({status})")
        if geometry is None:
            if stop_reason == "deadline":
                return _not_started(revision, started, deadline, phases, "bindings")
            raise RuntimeError("Successor worker omitted geometry or bindings")
        if outcome is None and (candidate := worker.read("loads")) is not None:
            if candidate["finished_at"] < completion_cutoff:
                outcome = candidate
                emit("loads", loads=outcome["loads"], solver_counts=outcome["counts"])
        if outcome is None and stop_reason is None:
            raise RuntimeError("Successor worker omitted its completed case")
        counts = outcome["counts"] if outcome else _counts(dispatched, invocation is not None)
        if counts.get("lifting_line_attempts") != 0:
            raise RuntimeError("The experimental successor permits zero lifting-line attempts")
        if outcome:
            loads = outcome["loads"]
            if (counts.get("native_invocations") != 1 or counts.get("operating_points") != 1
                    or not all(loads.get(key) for key in ("axes", "totals", "closure", "solver", "strips"))):
                raise ValueError("Successor worker omitted required completed loads evidence")
            solver = loads["solver"]
            if any(solver.get(key) != value for key, value in bindings["solver"].items()):
                raise ValueError("Successor worker loads do not match the bound solver identity")
        full_capture = outcome is not None and capture
        artifacts = {}
        if full_capture:
            artifacts = {path.name: path.read_bytes() for path in sorted((directory / "artifacts").iterdir())}
            required = {"totals.txt", "body.txt", "stability.txt", "strips.txt", "cpoml.dat"}
            if not required <= artifacts.keys():
                raise ValueError(f"Missing required native artifacts {sorted(required - artifacts.keys())}")
        reason = None if full_capture else stop_reason if outcome is None else "capture_disabled"
        cases = _assemble_cases((CASE_ID,), [(CASE_ID, outcome["loads"])] if outcome else [],
                                {CASE_ID: dict(status="interrupted" if dispatched else "unstarted", omission=reason)})
        publication_started = perf_counter()
        record = dict(kind=KIND, schema_version=SCHEMA_VERSION, engine=ENGINE, policy_version=POLICY,
                      cg_policy_version=CG_POLICY, design_folder=design.name, revision=revision,
                      run_id=run_id, parent_run_id=parent.get("run_id") if parent else None,
                      status="completed" if full_capture else "inconclusive",
                      reason_code=reason, bindings=bindings, geometry=geometry, cases=cases,
                      remaining_checks=[] if outcome else cases, solver_counts=counts,
                      solver_call_count=counts["native_invocations"], evidence_capture=capture,
                      scope="one experimental power-off cruise case", verification="open",
                      timing=_timing(started, deadline, phases), runtime=worker.report())
        saved = save_successor_run(design, record, inputs=snapshot, artifacts=artifacts,
                                   check=check_bindings, run_id=run_id)
    phases["publication_s"] = perf_counter() - publication_started
    return dict(saved, result=saved["result_path"], timing=dict(saved["timing"], **_timing(started, deadline, phases)))
