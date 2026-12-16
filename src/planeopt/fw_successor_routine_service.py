"""Bound lifecycle for an opt-in flying-wing routine request."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import perf_counter, sleep
from uuid import uuid4

from . import fingerprint
from .fw_successor_mission import fingerprint as identity
from .fw_successor_routine_bindings import (
    ENGINE, POLICY, RoutineServerSettings, RoutineUnavailable, check_binaries, model_bindings,
    native_bindings, require_configuration, resource_limits,
)
from .fw_successor_routine_events import RoutineEvents
from .fw_successor_routine_report import (
    READ_TOOLS, comparison_view, investigations, margins_for, public_record, routine_cases, warnings_for,
)
from .fw_successor_routine_store import RUN_PREFIX, materialize_prior, read_parent, save_routine_run
from .fw_successor_service import _CommitHandoff, _Worker, _capture_snapshot, _run_to_commit
from .fw_successor_worker import write_message
from .mvp_fw_development_catalog import validate_selections
from .mvp_runtime import ComputeSettings, EvaluationCancelled, WorkDeadline
from .mvp_screen_service import _snapshot_hashes
from .mvp_server import input_snapshot


def _elapsed(started, phases, deadline):
    elapsed = perf_counter() - started
    return {
        **phases, "elapsed_s": elapsed, "complete_cg_target_s": 90., "final_receipt_target_s": 300.,
        "work_cutoff_s": deadline.cutoff - started if deadline else None,
        "cleanup_publication_allowance_s": deadline.cleanup_allowance_s if deadline else None,
        "deadline_overrun_s": max(0., started + elapsed - deadline.deadline) if deadline else None,
    }


def _not_started(events, revision, configuration, phases, deadline, code, message):
    events.emit("not_started", reason_code=code)
    return dict(
        engine=ENGINE, configuration=configuration, revision=revision, status="not_started",
        reason_code=code, reason=message, run_id=None, result=None,
        work={"actual": events.counters.copy()}, timing=_elapsed(events.started, phases, deadline),
    )


def _configuration(config_id, operator, native, models):
    flow = native.get("flow5")
    binding = {
        "policy": POLICY, "stock_avl_sha256": operator.avl_sha256, "profile": models["profile"],
        "flow5": {
            "worker_sha256": flow["worker"]["sha256"],
            "libraries": {name: library["sha256"] for name, library in flow["libraries"].items()},
        } if flow else None,
    }
    return {"id": config_id, "fingerprint": identity(binding)}


def _parent_request(design, parent_run_id, configuration, requests):
    parent, route, digest = read_parent(design, parent_run_id)
    if parent.get("engine") != ENGINE or parent["configuration"]["id"] != configuration:
        raise ValueError("The investigation requires the parent engine and configuration")
    chosen = validate_selections(parent["investigations"], requests)
    selected = list(dict.fromkeys(case for row in chosen for case in row["cases"]))
    return parent, route, digest, selected


def _investigation_scope(plan, selected, previous):
    """Include only the selected cases and prerequisites without supported parent evidence."""
    by_id = {row["case_id"]: row for row in plan["cases"]}
    scope = dict.fromkeys(selected)
    for case_id in selected:
        if case_id not in by_id:
            raise ValueError(f"Routine case {case_id!r} is outside the rebound mission")
    pending = list(selected)
    for key in pending:
        case = by_id[key]
        if case.get("gap"):
            raise ValueError(f"Routine case {key!r} cannot run: {case['gap']}")
        for dependency in case["depends_on"]:
            if dependency in scope or previous.get(dependency, {}).get("state", {}).get("status") == "supported":
                continue
            if dependency not in by_id:
                raise ValueError(f"Routine case {key!r} has an unbound prerequisite {dependency!r}")
            scope[dependency] = None
            pending.append(dependency)
    rows = [row for row in plan["cases"] if row["case_id"] in scope]
    limits = plan["work_bounds"]
    attempt_bound = sum(row["max_native_invocations"] or
                        (limits["trim_states_per_case"] if row.get("alias_of") else 0) for row in rows)
    return list(scope), {
        "logical_cases": len(rows), "task_dispatches": len(rows),
        "native_processes_started": attempt_bound, "max_native_operating_points": attempt_bound,
        "native_retries_started": 0, "trim_states_per_case": limits["trim_states_per_case"],
    }


async def run_routine_request(design, revision, catalog_dir, evaluating, compute=None, *,
                              configuration, preview=False, declaration=None, time_limit_s=None,
                              comparison=None, started=None, parent_run_id=None, requests=None,
                              server_settings=None, server_compute=None, event=None, stop_and_save=None):
    """Preview or execute one authenticated, explicitly selected routine."""
    import anyio

    started = perf_counter() if started is None else started
    events = RoutineEvents(started, event)
    phases = {}
    deadline = WorkDeadline.from_time_limit(time_limit_s, started_at=started)
    require_configuration(configuration)
    if type(preview) is not bool:
        raise ValueError("Routine preview must be a boolean")
    if preview and (comparison is not None or parent_run_id is not None):
        raise ValueError("A routine preview takes a revision and no saved run argument")
    if (parent_run_id is None) != (requests is None):
        raise ValueError("Routine investigation requires both a parent run and selected cases")
    if parent_run_id and (revision is not None or declaration is not None):
        raise ValueError("Routine investigation inherits the parent's revision and declaration")
    if not parent_run_id and not isinstance(revision, str):
        raise ValueError("Routine screen requires an authenticated candidate revision ID")
    design, catalog_dir = Path(design).resolve(), Path(catalog_dir).resolve()
    server_settings = server_settings or RoutineServerSettings()
    server_compute = server_compute or ComputeSettings()
    compute = compute or server_compute
    declaration = deepcopy(declaration)
    requests = deepcopy(requests)
    if declaration is not None and len(json.dumps(declaration, allow_nan=False).encode()) > 32768:
        raise ValueError("Routine mission declaration exceeds the supported size")
    events.emit("submitted", engine=ENGINE, configuration=configuration)
    handoff = _CommitHandoff()
    stopping = stop_and_save or Event()
    acquired = False
    try:
        queued = perf_counter()
        with anyio.move_on_after(deadline.remaining_work() if deadline else None) as waiting:
            await evaluating.acquire()
            acquired = True
        phases["queue_s"] = perf_counter() - queued
        if waiting.cancelled_caught or (deadline and deadline.expired()):
            return _not_started(events, revision, configuration, phases, deadline,
                                "deadline_before_snapshot", "The request deadline passed in the evaluation queue")
        return await _run_to_commit(
            lambda: _run_bound(
                design, revision, catalog_dir, compute, server_settings, server_compute, configuration,
                deadline, phases, handoff, stopping, events, preview, declaration, comparison,
                parent_run_id, requests,
            ), handoff,
        )
    except anyio.get_cancelled_exc_class():
        if not handoff.committed:
            events.emit("cancelled", reason_code="request_cancelled")
        raise
    except RoutineUnavailable as error:
        if events.work_started:
            events.emit("failed", reason_code=error.code, reason=str(error))
            raise
        return _not_started(events, revision, configuration, phases, deadline, error.code, str(error))
    except Exception as error:
        events.emit("failed", reason_code="routine_request_failed", reason=str(error))
        raise
    finally:
        if acquired:
            evaluating.release()


def _check_cancellation(handoff):
    if handoff.cancelled.is_set():
        raise EvaluationCancelled


def _run_bound(design, revision, catalog_dir, compute, operator, server_compute, configuration,
               deadline, phases, handoff, stopping, events, preview_only, declaration, comparison,
               parent_run_id, requests):
    from .fw_successor_routine_plan import plan_routine
    from .mvp_evaluate import _read_bound_inputs

    native = native_bindings(operator, preview=preview_only)
    resources = resource_limits(compute, server_compute)
    parent, parent_route, parent_digest, selected = None, None, None, None
    if parent_run_id is not None:
        parent, parent_route, parent_digest, selected = _parent_request(
            design, parent_run_id, configuration, requests,
        )
        revision, declaration = parent["revision"], parent["mission_declaration"]

    def not_started(phase):
        return _not_started(events, revision, configuration, phases, deadline,
                            "deadline_before_work", f"The request deadline passed during {phase}")

    started = events.started
    capture_started = perf_counter()
    with input_snapshot() as snapshot, TemporaryDirectory(prefix="planeopt-fw-routine-") as private:
        fingerprint.require_unchanged_package()
        local, catalog, hashes, check_source = _capture_snapshot(design, revision, catalog_dir, snapshot)
        bound = _read_bound_inputs(local, revision, None, None, catalog, "auto")
        models = model_bindings()
        method = _configuration(configuration, operator, native, models)
        plan = plan_routine(
            bound, revision, declaration=declaration, workers=resources["workers"],
            memory_mib=resources["worker_memory_mib"], flow5_available=native["flow5"] is not None,
            vsm_available=models["vsm"]["status"] == "available",
        )
        public_plan = {
            **plan.preview, "configuration": method, "resources": {**plan.preview["resources"], **resources},
            "plan_fingerprint": identity(dict(plan=plan.preview["plan_fingerprint"], configuration=method,
                                             resource_policy=resources)),
            "native_host": native["host"], "native_availability": native.get("gaps", []),
        }
        phases["snapshot_and_plan_s"] = perf_counter() - capture_started
        if deadline and deadline.expired():
            return not_started("snapshot and planning")
        check_source()
        _check_cancellation(handoff)
        if preview_only:
            events.emit("plan_ready", increments={"logical_cases_planned": public_plan["work_bounds"]["logical_cases"]},
                        plan_fingerprint=public_plan["plan_fingerprint"], work_bounds=public_plan["work_bounds"])
            return public_plan

        bindings = {
            "engine": ENGINE, "configuration": method, "revision": revision, "input_hashes": bound.hashes,
            "snapshot_hashes": hashes, "model_sha256": fingerprint._package_digest().hex(),
            "mission_declaration_sha256": identity(declaration), "mission_sha256": identity(plan.mission),
            "methods": models,
            "solver": {"method": "stock AVL direct", "executable_sha256": native["avl"]["sha256"],
                       "versions": models["versions"]},
        }
        if parent and (parent["bindings"] != bindings or parent["configuration"] != method
                       or parent["solver_deployment"] != native):
            raise ValueError("Routine parent bindings are stale. Screen the authenticated revision again")

        def recheck():
            _check_cancellation(handoff)
            fingerprint.require_unchanged_package()
            check_source()
            if _snapshot_hashes(snapshot) != hashes or model_bindings() != models:
                raise ValueError("Frozen routine inputs or model bindings changed")
            check_binaries(native)
            if parent and read_parent(design, parent_run_id)[2] != parent_digest:
                raise ValueError("The routine parent index changed during its investigation")

        directory = Path(private).resolve()
        scratch = directory / "scratch"
        scratch.mkdir()
        (scratch / "objects").mkdir()
        prior = materialize_prior(parent, parent_route, scratch) if parent else None
        if prior is not None:
            write_message(directory, "prior.json", prior)
        planned = public_plan["cases"]
        scope, bounds = (None, public_plan["work_bounds"]) if parent is None else _investigation_scope(
            public_plan, selected, parent["mission_result"]["records"],
        )
        run_id = RUN_PREFIX + uuid4().hex
        events.emit("plan_ready", increments={"logical_cases_planned": bounds["logical_cases"]},
                    plan_fingerprint=public_plan["plan_fingerprint"], work_bounds=bounds)
        event_id = f"{run_id}:geometry"
        events.observe(observation_id=event_id, milestone="geometry", source_ids=["geometry"],
                       provisional=False, data={"installation": plan.mission["installation"]})
        if deadline and deadline.expired():
            return not_started("preparation")
        recheck()
        write_message(directory, "request.json", {"routine": {
            "design": str(local), "catalog": str(catalog), "run_id": run_id, "native": native,
            "mission": plan.mission, "roster": plan.roster, "opening": public_plan["opening"],
            "resources": resources, "cutoff": deadline.cutoff if deadline else None, "selected": scope,
        }})
        runtime, process_metrics = _execute(directory, events, handoff, stopping, deadline, phases)
        status = "partial" if runtime["status"] in ("partial", "stopped") else "completed"
        if runtime["status"] not in ("complete", "completed", "partial", "stopped"):
            raise RuntimeError(f"Routine supervisor returned an invalid outcome {runtime['status']!r}")
        cases = routine_cases(planned, runtime, partial=status == "partial")
        for case in cases:
            if scope is None or case["case_id"] in scope:
                events.account(case["case_id"], case["support"], reason=case["reason"])
        report = runtime["mission"]["report"]
        current = runtime["mission"]["records"]
        parent_info = None if not parent else dict(
            requested=requests, selected=selected,
            dependencies=[key for key in scope if key not in selected],
            invalidated=runtime.get("invalidated", {}),
            previous_governors=_governors(parent["mission_result"]["report"], plan.mission),
            current_governors=_governors(report, plan.mission),
        )
        result_path = str(design / "runs" / run_id / "result.json")
        record = {
            "engine": ENGINE, "configuration": method, "revision": revision, "run_id": run_id,
            "parent_run_id": parent_run_id, "status": status,
            "plan_fingerprint": public_plan["plan_fingerprint"], "cases": cases,
            "coverage": _result_coverage(public_plan["coverage"], cases), "gaps": [
                *public_plan["gaps"],
                *(dict(case_id=case["case_id"], reason_code=f"case_{case['support']}", reason=case["reason"])
                  for case in cases if case["support"] in ("missing", "unresolved")),
            ],
            "warnings": warnings_for(plan.mission, report, cases), "margins": margins_for(current, plan.mission),
            "investigations": investigations(cases, current),
            "evidence": {"result": result_path, "read_tools": list(READ_TOOLS)},
            "timing": _elapsed(started, {**phases, **events.milestones}, deadline),
            "work": {"bounds": bounds, "actual": events.counters.copy(),
                     "method_counts": runtime.get("counts", {}), "resources": process_metrics},
            "counts": runtime.get("counts", {}), "bindings": bindings,
            "solver_deployment": native, "input_hashes": {
                **bound.hashes, **({"parent_result_sha256": parent_digest} if parent else {}),
            },
            "mission": plan.mission, "mission_declaration": declaration,
            "geometry": {"installation": plan.mission["installation"]},
            "omissions": runtime.get("omissions", []), "investigation": parent_info,
            "comparison": comparison_view(comparison, method, public_plan), "result": result_path,
        }
        published = save_routine_run(
            design, record, snapshot=snapshot, scratch=scratch, runtime=runtime, check=recheck,
            commit=handoff.commit, parent=parent, parent_route=parent_route,
        )
    events.emit("committed", run_id=run_id, status=status, result=published["result"])
    return public_record(published) | {
        "timing": {**published["timing"], "committed_receipt_s": events.elapsed},
    }


def _result_coverage(planned, cases):
    statuses = {row["case_id"]: row["support"] for row in cases}
    return [{**row, "case_support": {key: statuses[key] for key in row["source_ids"]}
             } for row in planned]


def _governors(report, mission):
    from .fw_successor_routine_report import declared_requirement

    return {declared_requirement(mission, key): {field: value for field, value in row.items() if field.startswith("governing") or field == "signed_governors"}
            for key, row in report.get("requirements", {}).items() if declared_requirement(mission, key)}


def _execute(directory, events, handoff, stopping, deadline, phases):
    started = perf_counter()
    worker = _Worker(directory)
    offset = 0
    journal = directory / "events.jsonl"

    def drain():
        nonlocal offset
        if not journal.exists():
            return
        with journal.open("rb") as stream:
            stream.seek(offset)
            while line := stream.readline():
                if not line.endswith(b"\n"):
                    break
                events.runtime(json.loads(line))
                offset = stream.tell()

    interrupted = True
    try:
        _check_cancellation(handoff)
        worker.dispatch()
        events.work_started = True
        while worker.process.poll() is None:
            _check_cancellation(handoff)
            drain()
            worker.sample()
            if stopping.is_set():
                (directory / "stop-save").touch()
            if deadline and perf_counter() >= deadline.deadline + 2.:
                raise RuntimeError("Routine supervision did not settle its deadline cleanup")
            sleep(.01)
        interrupted = False
    finally:
        status = worker.finish(interrupted)
    drain()
    phases["work_and_cleanup_s"] = perf_counter() - started
    if error := worker.read("error"):
        raise RuntimeError(f"Routine worker {error['type']}. {error['message']}")
    runtime = worker.read("routine-result")
    if status or not isinstance(runtime, dict):
        raise RuntimeError("Routine worker exited without a complete saved result")
    if events.started_attempts.keys() != events.reaped_attempts:
        raise RuntimeError("Routine native start and cleanup ledger differs")
    for attempt in events.started_attempts.values():
        if type(pid := attempt.get("pid")) is int:
            try:
                stat = (Path("/proc") / str(pid) / "stat").read_text().rsplit(")", 1)[1].split()
            except FileNotFoundError:
                continue
            if "start_ticks" not in attempt or attempt["start_ticks"] == int(stat[19]):
                raise RuntimeError(f"Routine supervisor has an unreaped native process {pid}")
    return runtime, worker.report(numerical_workers=runtime.get("allowances", {}).get("workers", 1))
