"""Opt-in, single-case lifecycle for the experimental flying-wing solver."""

from collections import defaultdict
from contextlib import suppress
from copy import deepcopy
from hashlib import sha256
from math import isfinite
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
from .fw_successor_m2 import M2_ENGINE, M2_POLICY, MISSION_FILE, REFERENCES, VSM_CASE, valid_vsm_dispatch
from .fw_successor_native import ENGINE, POLICY, TIMEOUT_S
from .fw_successor_store import STRIP_CURVE, read_successor_run
from .fw_successor_worker import read_message, write_message
from .mvp_candidate import has_candidate
from .mvp_fw_development_catalog import validate_selections
from .mvp_power import catalog_parts
from .mvp_runtime import EvaluationCancelled, WorkDeadline
from .mvp_screen_service import _snapshot_hashes
from .mvp_server import child, input_snapshot, snapshot_inputs


KIND = "fw_successor"
SCHEMA_VERSION = 1
CG_POLICY = "no-cg-grid-v1"
CASE_ID = "warm-forward-expected-cruise-off"
DIRECT_CRUISE = "direct_cruise"
POLL_S = .01
STOP_GRACE_S = 1.
WORKER_HANG_S = TIMEOUT_S + 10.
PEAK_SAMPLE_S = .1
OWNER_ENV = "PLANEOPT_SUCCESSOR_REQUEST_OWNER"
THREAD_OPTIONS = ("OMP_NUM_THREADS", "OMP_THREAD_LIMIT", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
                  "BLIS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS", "NUMBA_NUM_THREADS")


def _timing(started, deadline, phases):
    now = perf_counter()
    return dict(phases, elapsed_s=now - started,
                work_cutoff_s=deadline.cutoff - started if deadline else None,
                cleanup_publication_allowance_s=deadline.cleanup_allowance_s if deadline else None,
                deadline_overrun_s=max(0., now - deadline.deadline) if deadline else None)


def _precommit_timing(started, deadline, phases):
    timing = _timing(started, deadline, phases)
    return dict(timing, basis="before_evidence_staging", precommit_elapsed_s=timing["elapsed_s"],
                elapsed_s=None, deadline_overrun_s=None)


def _not_started(revision, started, deadline, phases, phase, *, engine=ENGINE):
    reason = "deadline_before_snapshot"
    return dict(kind=KIND, schema_version=SCHEMA_VERSION, engine=engine, revision=revision,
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
    policy = M2_POLICY if parent.get("engine") == M2_ENGINE else POLICY
    if (parent.get("policy_version"), parent.get("cg_policy_version")) != (policy, CG_POLICY):
        differences.insert(0, "record policy")
    if differences:
        raise ValueError(f"Successor parent {parent.get('run_id')} is incompatible ({', '.join(differences)})")


def successor_investigations(record):
    """Offer the single direct case supported by a saved finned M1 screen."""
    if (record.get("engine") != ENGINE or record.get("schema_version") != SCHEMA_VERSION
            or record.get("policy_version") != POLICY or record.get("cg_policy_version") != CG_POLICY
            or record.get("bindings", {}).get("fins") is not True):
        return []
    condition = record.get("geometry", {}).get("condition", {})
    speed = condition.get("speed_ms")
    if (any(condition.get(key) != value for key, value in
            dict(fins=True, day="warm", mass_level="expected", phase="cruise", power_mode="off").items())
            or type(speed) not in (float, int) or not isfinite(speed) or speed <= 0
            or not condition.get("workbook_case")
            or [case["case_id"] for case in record.get("cases", [])] != [CASE_ID]):
        return []
    case = dict(condition, id=CASE_ID, speed_basis="declared cruise speed", station_mm=None)
    return [dict(
        id=DIRECT_CRUISE, cases=[case], required_inputs=["finned wing", "installed expected mass and CG",
                                                         "declared cruise speed", "bound atmosphere", "AVL"],
        dependencies=[
            dict(id="input_bindings", reason="Rebind the installed mass, CG, atmosphere, speed, model and solver"),
        ],
        missing_dependencies=[], expected_work="One direct power-off AVL trim and indexed native strip loads",
        time_estimate_s=None, time_estimate_basis="unknown",
    )]


def _investigation_metadata(parent, requested, selected, run_id, case, full_capture):
    previous, = parent["cases"]
    evidence_id = f"{CASE_ID}:{STRIP_CURVE}"

    def reference(source_run_id, row, available):
        return dict(run_id=source_run_id, case_id=CASE_ID, status=row["status"], omission=row["omission"],
                    state=row["loads"].get("state") if row.get("loads") else None,
                    evidence_id=evidence_id if available else None)

    before = reference(parent["run_id"], previous,
                       any(curve["curve_id"] == STRIP_CURVE for curve in previous.get("curves", [])))
    if before["evidence_id"] is None and parent.get("evidence_capture") is False and before["status"] == "completed":
        before["omission"] = before["omission"] or "capture_disabled"
    after = reference(run_id, case, full_capture)
    return dict(
        requested=requested, selections=selected,
        selected_outcomes=[dict(id=DIRECT_CRUISE, cases=[after])],
        dependencies=successor_investigations(parent)[0]["dependencies"],
        comparison=dict(
            before=before, after=after, load_read_tool="get_spanwise_data", point_read_tool="get_operating_point",
            basis="Same direct finned cruise case with matching input, model, policy and solver bindings",
        ),
        cumulative=dict(
            evidence=[dict(after, previous=before)],
            lineage=[*parent.get("cumulative", {}).get("lineage", [parent["run_id"]]), run_id],
        ),
    )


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
        self.owner = uuid4().hex
        environment = dict(os.environ, **dict.fromkeys(THREAD_OPTIONS, "1"), **{OWNER_ENV: self.owner})
        with (directory / "worker.log").open("wb") as log:
            self.process = subprocess.Popen(
                [sys.executable, "-m", "planeopt.fw_successor_worker", "guardian", str(directory), str(os.getpid())],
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

    def _emergency_stop(self):
        # The guardian normally reaps the whole tree. If it crashes, the request's
        # environment tag also finds live descendants that created their own session.
        with suppress(ProcessLookupError):
            os.killpg(self.process.pid, signal.SIGKILL)
        descendants = []
        for process in psutil.process_iter():
            with suppress(psutil.NoSuchProcess, psutil.AccessDenied):
                if process.environ().get(OWNER_ENV) == self.owner:
                    descendants.append(process)
                    process.kill()
        _, live = psutil.wait_procs(descendants, timeout=STOP_GRACE_S)
        for process in live:
            with suppress(psutil.NoSuchProcess):
                if process.status() != psutil.STATUS_ZOMBIE:
                    raise RuntimeError("Successor emergency cleanup left a surviving process")

    def finish(self, interrupt):
        if interrupt and self.process.poll() is None:
            # The marker also handles a stop during interpreter startup before a handler exists.
            (self.directory / "stop").touch()
        try:
            status = self.process.wait(timeout=STOP_GRACE_S)
        except subprocess.TimeoutExpired as error:
            self._emergency_stop()
            self.process.wait(timeout=STOP_GRACE_S)
            raise RuntimeError("Successor worker cleanup failed") from error
        if status:
            self._emergency_stop()
            return status
        try:
            os.killpg(self.process.pid, 0)
        except ProcessLookupError:
            return status
        self._emergency_stop()
        raise RuntimeError("Successor worker cleanup left a surviving process")

    def report(self, *, numerical_workers=1):
        return dict(peak_sampled_process_tree_rss_bytes=self.peak_rss, sampled_cpu_s=sum(self.cpu_by_process.values()),
                    resource_sample_interval_s=PEAK_SAMPLE_S, numerical_workers=numerical_workers, math_threads_per_worker=1,
                    allowed_cpus=sorted(os.sched_getaffinity(0)))


def _completed_loads(worker, cutoff):
    completion = worker.read("completion")
    if completion is None or completion["available_at"] >= cutoff:
        return None
    payload = worker.read("loads")
    if payload is None:
        raise RuntimeError("Successor worker marked a missing loads payload complete")
    return payload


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


class _CommitHandoff:
    """Keep cancellation and publication ordered at the final commit handoff."""

    def __init__(self):
        self.cancelled = Event()
        self.committed = False

    def cancel(self):
        self.cancelled.set()

    def commit(self, rename):
        # Only the lifecycle thread can call commit. This check hands ownership
        # of the final atomic rename and reply to that thread.
        if self.cancelled.is_set():
            raise EvaluationCancelled
        rename()
        self.committed = True


async def _run_to_commit(work, handoff):
    """Wait for cleanup on cancellation, returning a successful commit through cancellation."""
    import anyio

    await anyio.lowlevel.checkpoint_if_cancelled()
    done = anyio.Event()
    value = None
    error = None

    async def perform():
        nonlocal value, error
        with anyio.CancelScope(shield=True):
            try:
                value = await anyio.to_thread.run_sync(work)
            except BaseException as failure:
                error = failure
            finally:
                done.set()

    cancellation = anyio.get_cancelled_exc_class()
    interrupted = None
    try:
        with anyio.CancelScope() as delivery:
            async with anyio.create_task_group() as tasks:
                tasks.start_soon(perform)
                try:
                    await done.wait()
                except cancellation as failure:
                    interrupted = failure
                    delivery.shield = True
                    handoff.cancel()
                    # Shielding stops level cancellation from an AnyIO scope,
                    # but direct asyncio Task.cancel() can still arrive repeatedly.
                    while not done.is_set():
                        try:
                            await done.wait()
                        except cancellation:
                            continue
                finally:
                    delivery.shield = True
    except cancellation as failure:
        # A direct cancellation can also land on the task group's exit checkpoint.
        interrupted = failure
        handoff.cancel()
    if interrupted is not None and not handoff.committed:
        raise interrupted
    if error is not None:
        raise error
    return value


async def run_successor_request(design, revision, catalog_dir, evaluating, *, time_limit_s=None,
                                started=None, fins=True, avl_command=None, parent=None, event=None,
                                stop_and_save=None, capture=True, mission=None, vsm_enabled=True,
                                parent_run_id=None, requests=None):
    """Run M1 cruise or opt into M2 direct references with a declared mission file.

    The optional event callback runs in the lifecycle thread. Ordinary cancellation
    cancels the async request. A threading.Event requests a distinct stop-and-save.
    Supply parent_run_id and requests together for a scoped finned M1 investigation.
    """
    import anyio

    started = perf_counter() if started is None else started
    deadline = WorkDeadline.from_time_limit(time_limit_s, started_at=started)
    design, catalog_dir = Path(design), Path(catalog_dir)
    mission = Path(mission) if mission is not None else None
    engine = M2_ENGINE if mission else ENGINE
    investigation = None
    if parent_run_id is not None or requests is not None:
        if parent_run_id is None or parent is not None or mission is not None or fins is not True or capture is not True:
            raise ValueError("A scoped successor investigation requires a saved M1 parent and finned cruise with capture")
        parent = read_successor_run(design, parent_run_id)
        if parent.get("engine") != ENGINE:
            raise ValueError("The saved parent has an incompatible engine for a finned M1 investigation")
        requests = deepcopy(requests)
        investigation = (requests, validate_selections(successor_investigations(parent), requests))
    elif parent is not None:
        parent = deepcopy(parent)
    if type(vsm_enabled) is not bool or (mission is None and not vsm_enabled):
        raise ValueError("vsm_enabled is a boolean timing control for M2")
    if mission is not None and not fins:
        raise ValueError("M2 uses finned cruise and an independent bare low-speed sweep")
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
    if parent is not None and parent.get("engine") != engine:
        raise ValueError("The parent record belongs to a different successor engine")
    queued = perf_counter()
    phases = dict(validation_s=queued - started, time_limit_s=time_limit_s)
    if deadline and deadline.expired():
        return _not_started(revision, started, deadline, phases, "validation", engine=engine)
    with anyio.move_on_after(deadline.remaining_work() if deadline else None) as waiting:
        await evaluating.acquire()
    phases["queue_s"] = perf_counter() - queued
    if waiting.cancelled_caught:
        return _not_started(revision, started, deadline, phases, "queue", engine=engine)
    handoff = _CommitHandoff()
    stopping = stop_and_save or Event()
    try:
        if deadline and deadline.expired():
            return _not_started(revision, started, deadline, phases, "queue", engine=engine)
        return await _run_to_commit(
            lambda: _request(design, revision, catalog_dir, started, deadline, phases, handoff,
                             stopping, fins, avl_command, parent, event, capture, mission, vsm_enabled,
                             investigation),
            handoff,
        )
    finally:
        evaluating.release()


def _request(design, revision, catalog_dir, started, deadline, phases, handoff, stopping, fins,
             avl_command, parent, event, capture, mission_path=None, vsm_enabled=True, investigation=None):
    from .fw_successor_m2 import check_mission_bindings, read_mission, reference_identities, validate_reference
    from .fw_successor_store import save_successor_run

    engine = M2_ENGINE if mission_path else ENGINE
    policy = M2_POLICY if mission_path else POLICY

    cancelled = handoff.cancelled

    run_id = f"{KIND}-{uuid4().hex}"
    bindings = None

    def emit(event_type, *, case_id=CASE_ID, **payload):
        phases[f"{event_type}_ready_s"] = perf_counter() - started
        if event and capture:
            event(deepcopy(dict(event=event_type, provisional=True, run_id=run_id, case_id=case_id,
                                engine=engine, revision=revision, schema_version=SCHEMA_VERSION,
                                elapsed_s=perf_counter() - started, bindings=bindings, **payload)))

    def check_cancelled():
        if cancelled.is_set():
            raise EvaluationCancelled

    def check_bindings():
        check_cancelled()
        fingerprint.require_unchanged_package()
        check_source()
        if mission_path and sha256(mission_path.read_bytes()).hexdigest() != mission["sha256"]:
            raise ValueError("The declared mission changed after snapshot")
        if _snapshot_hashes(snapshot) != hashes:
            raise ValueError("Frozen input bytes changed before successor publication")
        _check_solver(bindings)
        if parent is not None:
            saved_parent = read_successor_run(design, parent.get("run_id"))
            if investigation is not None and saved_parent != parent:
                raise ValueError("The saved successor parent changed during the investigation")
            if (saved_parent.get("engine"), saved_parent.get("revision")) != (engine, revision):
                raise ValueError("The saved successor parent has an incompatible engine or revision")
            _parent_matches(saved_parent, bindings)
            if mission and saved_parent.get("bindings", {}).get("m2") != bindings["m2"]:
                raise ValueError("The saved successor parent has different M2 mission or method bindings")
        if mission and reference_identities(mission, vsm_enabled) != bindings["m2"]["methods"]:
            raise ValueError("M2 reference solver or model identity changed")
        check_cancelled()

    capture_started = perf_counter()
    with input_snapshot() as snapshot, TemporaryDirectory(prefix="planeopt-fw-successor-") as private:
        fingerprint.require_unchanged_package()
        local, catalog, hashes, check_source = _capture_snapshot(design, revision, catalog_dir, snapshot)
        mission = None
        if mission_path:
            mission_bytes = mission_path.read_bytes()
            mission = read_mission(mission_bytes, revision)
            (snapshot / MISSION_FILE).write_bytes(mission_bytes)
            hashes = _snapshot_hashes(snapshot)
        phases["snapshot_s"] = perf_counter() - capture_started
        check_cancelled()
        if deadline and deadline.expired():
            return _not_started(revision, started, deadline, phases, "snapshot", engine=engine)
        directory = Path(private)
        write_message(directory, "request.json", dict(
            design=str(local), revision=revision, catalog=str(catalog), fins=fins,
            avl_command=str(avl_command) if avl_command is not None else None,
            cutoff=deadline.cutoff if deadline else None, capture=capture,
            m2=dict(mission=mission, vsm_enabled=vsm_enabled) if mission else None,
        ))
        worker_started = perf_counter()
        worker = _Worker(directory)
        geometry = None
        dispatched = False
        outcome = None
        references = {}
        methods = REFERENCES if vsm_enabled else REFERENCES[:-1]

        def check_branch_error():
            if failure := worker.read("branch-error"):
                raise RuntimeError(
                    f"Successor {failure['method']} branch {failure['type']}. {failure['message']}"
                )

        def observe_references(cutoff):
            for method in methods:
                if method in references or (method != "vsm" and outcome is None):
                    continue
                completion = worker.read(f"reference-{method}-completion")
                if completion is not None and completion["available_at"] < cutoff:
                    evidence = worker.read(f"reference-{method}")
                    if not isinstance(evidence, dict) or not evidence.get("status"):
                        raise RuntimeError(f"Successor worker omitted completed {method} evidence")
                    validate_reference(method, evidence, mission, bindings["m2"]["methods"],
                                       outcome["loads"] if outcome else None,
                                       source_hashes=outcome["source_sha256"] if outcome else None,
                                       bare_tip_y_m=geometry["bare_tip_y_m"])
                    if method == "avl" and evidence["counts"] != outcome["counts"]:
                        raise ValueError("M2 AVL reference counts differ from the bound attempt")
                    references[method] = evidence
                    emit(method, case_id=VSM_CASE if method == "vsm" else CASE_ID,
                         status=evidence["status"], counts=evidence.get("counts"),
                         timing_s=evidence.get("timing_s"))
        stop_reason = None
        dispatch_started = None
        completion_cutoff = deadline.cutoff if deadline else float("inf")
        try:
            while True:
                check_cancelled()
                worker.sample()
                if mission:
                    check_branch_error()
                if bindings is None and (prepared := worker.read("geometry")) is not None:
                    if prepared["finished_at"] < completion_cutoff:
                        bindings = _validate_bindings(prepared["bindings"], revision, hashes, design.name, catalog)
                        if bindings["fins"] != fins:
                            raise ValueError("The successor worker changed the requested fin configuration")
                        if mission:
                            check_mission_bindings(mission, bindings, prepared["geometry"])
                            bindings["m2"] = dict(mission=mission, vsm_enabled=vsm_enabled,
                                                  methods=bindings.pop("m2_methods"))
                            if parent is not None and parent.get("bindings", {}).get("m2") != bindings["m2"]:
                                raise ValueError("The successor parent has different M2 mission or method bindings")
                        _parent_matches(parent, bindings)
                        if investigation is not None and prepared["geometry"] != parent["geometry"]:
                            raise ValueError("The saved successor parent has incompatible case geometry or conditions")
                        check_bindings()
                        if perf_counter() < completion_cutoff:
                            geometry = prepared["geometry"]
                            phases["bindings_s"] = perf_counter() - worker_started
                            emit("geometry", geometry=geometry)
                if outcome is None and (candidate := _completed_loads(worker, completion_cutoff)) is not None:
                    outcome = candidate
                    emit("loads", loads=outcome["loads"], solver_counts=outcome["counts"])
                    if not mission:
                        break
                if mission and geometry is not None:
                    observe_references(completion_cutoff)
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
                    if event and capture:
                        # The geometry callback can change the saved parent or the original inputs.
                        check_bindings()
                    check_cancelled()
                    if deadline and deadline.expired():
                        stop_reason = "deadline"
                        break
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

        if mission:
            check_branch_error()
        invocation = worker.read("invocation")
        if error := worker.read("error"):
            if error["type"] == "NativeCutoff" and deadline and status == 0:
                stop_reason = stop_reason or "deadline"
            else:
                raise RuntimeError(f"Successor worker {error['type']}. {error['message']}")
        elif status:
            raise RuntimeError(f"Successor worker or cleanup exited unsuccessfully ({status})")
        if geometry is None:
            if stop_reason == "deadline":
                return _not_started(revision, started, deadline, phases, "bindings", engine=engine)
            raise RuntimeError("Successor worker omitted geometry or bindings")
        if outcome is None:
            outcome = _completed_loads(worker, completion_cutoff)
            if outcome is not None:
                emit("loads", loads=outcome["loads"], solver_counts=outcome["counts"])
        if mission:
            observe_references(completion_cutoff)
            missing = [method for method in methods if method not in references]
            if missing and stop_reason is None:
                late = [worker.read(f"reference-{method}-completion") for method in missing]
                if deadline and all(item is not None and item["available_at"] >= deadline.cutoff for item in late):
                    stop_reason = "deadline"
                else:
                    raise RuntimeError(f"Successor worker omitted reference evidence for {', '.join(missing)}")
            for method in missing:
                references[method] = dict(status="interrupted" if dispatched else "unstarted", reason=stop_reason)
            if "vsm" in missing and (progress := worker.read("vsm-dispatch")) is not None:
                if not valid_vsm_dispatch(progress):
                    raise ValueError("Inconsistent M2 interrupted VSM dispatch")
                references["vsm"]["dispatch"] = progress
            if not vsm_enabled:
                references["vsm"] = dict(status="disabled", reason="timing_control")
        if outcome is None and stop_reason is None:
            completion = worker.read("completion")
            if deadline and completion is not None and completion["available_at"] >= deadline.cutoff:
                stop_reason = "deadline"
            else:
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
            if mission:
                for method in ("avl", "profile"):
                    digests = references[method].get("source_sha256", {})
                    if any(name not in artifacts or sha256(artifacts[name]).hexdigest() != digest
                           for name, digest in digests.items()):
                        raise ValueError(f"M2 {method} source differs from captured native artifact")
        reason = None if full_capture else stop_reason if outcome is None else "capture_disabled"
        cases = _assemble_cases((CASE_ID,), [(CASE_ID, outcome["loads"])] if outcome else [],
                                {CASE_ID: dict(status="interrupted" if dispatched else "unstarted", omission=reason)})
        if mission:
            vsm = references["vsm"]
            cases.append(dict(case_id=VSM_CASE, status=vsm["status"], loads=None, omission=vsm.get("reason")))
            if vsm_dispatch := vsm.get("dispatch"):
                cases[-1]["solver_dispatch"] = vsm_dispatch
            reason = reason or stop_reason
            if reason is None:
                if any(row["status"] not in {"complete", "disabled"} for row in references.values()):
                    reason = "reference_support_gap"
                elif not vsm_enabled:
                    reason = "vsm_timing_control"
        publication_started = perf_counter()
        record = dict(kind=KIND, schema_version=SCHEMA_VERSION, engine=engine, policy_version=policy,
                      cg_policy_version=CG_POLICY, design_folder=design.name, revision=revision,
                      run_id=run_id, parent_run_id=parent.get("run_id") if parent else None,
                      status="completed" if full_capture and reason is None else "inconclusive",
                      reason_code=reason, bindings=bindings, geometry=geometry, cases=cases,
                      remaining_checks=[] if outcome else cases, solver_counts=counts,
                      solver_call_count=counts["native_invocations"], evidence_capture=capture,
                      scope="one experimental power-off cruise case", verification="open",
                      timing=_precommit_timing(started, deadline, phases), runtime=worker.report())
        if investigation is not None:
            record.update(_investigation_metadata(parent, *investigation, run_id, cases[0], full_capture))
        if mission:
            record.update(scope="finned power-off cruise and bare neutral low-speed direct references",
                          remaining_checks=[{"method": method, "status": row["status"]}
                                            for method, row in references.items() if row["status"] != "complete"],
                          references=references)
            if vsm_dispatch:
                request_counts = dict(counts)
                request_counts["requested_cases"] += 1
                request_counts["scheduled_tasks"] += 1
                request_counts["native_invocations"] += vsm_dispatch["native_invocations"]
                request_counts["operating_points"] += (vsm_dispatch["requested_angle_dispatches"]
                                                       + vsm_dispatch["refinement_dispatches"])
                request_counts["retries"] += vsm_dispatch["retries"]
                record["solver_counts"] = request_counts
                record["solver_call_count"] = request_counts["native_invocations"]
                record["solver_dispatch"] = dict(
                    vsm=vsm_dispatch,
                    native_invocations=request_counts["native_invocations"],
                    retries=request_counts["retries"],
                )
            record["runtime"] = worker.report(
                numerical_workers=2 if (bindings["m2"]["methods"]["vsm"]["status"] == "available"
                                        and len(os.sched_getaffinity(0)) >= 2) else 1
            )
        saved = save_successor_run(design, record, inputs=snapshot, artifacts=artifacts,
                                   check=check_bindings, run_id=run_id, commit=handoff.commit)
    phases["publication_s"] = perf_counter() - publication_started
    return dict(saved, result=saved["result_path"],
                timing=dict(saved["timing"], **_timing(started, deadline, phases), basis="committed_reply"))
