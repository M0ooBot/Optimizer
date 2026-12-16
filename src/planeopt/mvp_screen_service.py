"""Request lifecycle for the flying-wing screen and development MCP tools."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from . import fingerprint
from .fw_results_adapters import owned_path, run_directory
from .fw_successor_native import ENGINE as SUCCESSOR_ENGINE
from .fw_successor_routine_bindings import ENGINE as ROUTINE_ENGINE
from .fw_successor_routine_report import public_record
from .fw_successor_routine_store import RUN_PREFIX, read_routine_run
from .fw_successor_store import KIND as SUCCESSOR_KIND, read_successor_run
from .mvp_candidate import has_candidate
from .mvp_evaluate import _bound_avl, prepare_flying_wing_screen
from .mvp_fw_avl import avl_execution
from .mvp_fw_development import investigation_catalog, run_development, validate_selections
from .mvp_fw_screen import CG_SCREEN_POLICY, run_cg_screen
from .mvp_runtime import ComputeSettings, EvaluationRuntime, WorkDeadline, stage
from .mvp_server import child, input_snapshot, run_in_thread, save_run, snapshot_inputs, timing_summary


DEVELOPMENT_KINDS = {"development_screen", "development_investigation"}
DEVELOPMENT_ENGINE = "legacy"
DEVELOPMENT_POLICY = "flying-wing-development-v1"
SOFT_GOAL_S = 60.
_SOLVER_BINDINGS = ("model_sha256", "solver_versions", "avl_executable_sha256", "model_settings", "avl_execution")


def development_record(design, run_id):
    """Read a saved development run scoped to its owning design."""
    design = Path(design)
    path = owned_path(run_directory(design, run_id) / "result.json")
    if not path.is_file():
        raise ValueError(f"Missing development run {run_id}")
    record = json.loads(path.read_text(encoding="utf-8"))
    if (record.get("kind") not in DEVELOPMENT_KINDS or record.get("run_id") != run_id
            or record.get("design_folder") != design.name):
        raise ValueError(f"Expected a development screen or investigation from {design.name} at {run_id}")
    return dict(record, result=str(path))


def screen_record(design, run_id):
    """Read the screen or child selected by its owning design and saved run ID."""
    run_directory(design, run_id)
    if run_id.startswith(RUN_PREFIX):
        return public_record(read_routine_run(design, run_id))
    if run_id.startswith(f"{SUCCESSOR_KIND}-"):
        from .fw_successor_service import successor_investigations

        record = read_successor_run(design, run_id)
        return dict(record, result=record["result_path"], investigations=successor_investigations(record))
    record = development_record(design, run_id)
    return dict(record, engine=record.get("engine", DEVELOPMENT_ENGINE))


def _require_engine(engine, record=None):
    if engine not in (DEVELOPMENT_ENGINE, SUCCESSOR_ENGINE, ROUTINE_ENGINE):
        raise ValueError(f"Unknown development engine {engine!r}")
    if record is not None and engine != record["engine"]:
        raise ValueError(f"Saved run {record['run_id']} has incompatible engine {record['engine']!r} "
                         f"for the requested engine {engine!r}")


async def screen_design_request(design, revision, catalog_dir, evaluating, compute=None, *,
                                engine=DEVELOPMENT_ENGINE, time_limit_s=None, compare_to=None, started=None,
                                configuration=None, preview=False, mission_declaration=None,
                                routine_settings=None, server_compute=None, event=None):
    """Screen a candidate with the default legacy engine or the explicit finned M1 experiment."""
    started = perf_counter() if started is None else started
    design = Path(design)
    _require_engine(engine)
    if engine == ROUTINE_ENGINE:
        from .fw_successor_routine_service import run_routine_request

        comparison = screen_record(design, compare_to) if compare_to is not None else None
        return await run_routine_request(
            design, revision, catalog_dir, evaluating, compute, configuration=configuration, preview=preview,
            declaration=mission_declaration, time_limit_s=time_limit_s, comparison=comparison, started=started,
            server_settings=routine_settings, server_compute=server_compute, event=event,
        )
    if configuration is not None or preview or mission_declaration is not None:
        raise ValueError("Configuration, preview and mission declaration require the routine engine")
    comparison = screen_record(design, compare_to) if compare_to is not None else None
    _require_engine(engine, comparison)
    if engine == SUCCESSOR_ENGINE:
        from .fw_successor_service import run_successor_request, successor_investigations

        if comparison is not None:
            raise ValueError("For successor comparisons, retrieve both saved cases through get_spanwise_data")
        result = await run_successor_request(
            design, revision, catalog_dir, evaluating, time_limit_s=time_limit_s, started=started,
        )
        return dict(result, investigations=successor_investigations(result))
    return await run_screen_request(
        design, revision, catalog_dir, evaluating, compute or ComputeSettings(), kind="development_screen",
        time_limit_s=time_limit_s, started=started, comparison=comparison,
    )


async def investigate_request(design, run_id, requests, catalog_dir, evaluating, compute=None, *,
                              engine=DEVELOPMENT_ENGINE, time_limit_s=None, started=None,
                              configuration=None, routine_settings=None, server_compute=None, event=None):
    """Run only validated child selections from a saved parent of the specified engine."""
    started = perf_counter() if started is None else started
    design = Path(design)
    parent = screen_record(design, run_id)
    _require_engine(engine, parent)
    if engine == ROUTINE_ENGINE:
        from .fw_successor_routine_service import run_routine_request

        return await run_routine_request(
            design, None, catalog_dir, evaluating, compute, configuration=configuration,
            time_limit_s=time_limit_s, started=started, parent_run_id=run_id, requests=requests,
            server_settings=routine_settings, server_compute=server_compute, event=event,
        )
    if configuration is not None:
        raise ValueError("Configuration requires the routine engine")
    if engine == SUCCESSOR_ENGINE:
        from .fw_successor_service import run_successor_request, successor_investigations

        result = await run_successor_request(
            design, parent["revision"], catalog_dir, evaluating, time_limit_s=time_limit_s, started=started,
            parent_run_id=run_id, requests=requests,
        )
        return dict(result, investigations=successor_investigations(result))
    requests = deepcopy(requests)
    selected = validate_selections(parent["investigations"], requests)
    return await run_screen_request(
        design, parent["revision"], catalog_dir, evaluating, compute or ComputeSettings(),
        kind="development_investigation", time_limit_s=time_limit_s, started=started,
        parent=parent, requests=selected, requested=requests,
    )


def _snapshot_hashes(snapshot):
    return {path.relative_to(snapshot).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in sorted(snapshot.rglob("*")) if path.is_file()}


def _solver_bindings(provenance):
    return {key: provenance[key] for key in _SOLVER_BINDINGS}


def _check_parent(parent, prepared, snapshot_hashes):
    differences = []
    if parent.get("engine", DEVELOPMENT_ENGINE) != DEVELOPMENT_ENGINE:
        raise ValueError(f"Development run {parent['run_id']} has an incompatible engine")
    if parent["policy_version"] != DEVELOPMENT_POLICY or parent["cg_policy_version"] != CG_SCREEN_POLICY:
        differences.append("development policy")
    if parent["input_hashes"] != prepared.input_hashes or parent["snapshot_hashes"] != snapshot_hashes:
        differences.append("input hashes")
    if (json.dumps(_solver_bindings(parent["provenance"]), sort_keys=True)
            != json.dumps(_solver_bindings(prepared.provenance), sort_keys=True)):
        differences.append("solver or model identity")
    if differences:
        raise ValueError(f"Development run {parent['run_id']} is stale ({', '.join(differences)}). Run screen_design again")


def _budget(deadline, started):
    elapsed = perf_counter() - started
    return dict(elapsed_s=elapsed, soft_goal_s=SOFT_GOAL_S,
                work_cutoff_s=deadline.cutoff - started if deadline else None,
                cleanup_publication_allowance_s=deadline.cleanup_allowance_s if deadline else None,
                deadline_overrun_s=max(0., started + elapsed - deadline.deadline) if deadline else None)


def _before_snapshot(kind, revision, deadline, started, phase, **stages):
    return dict(kind=kind, revision=revision, status="inconclusive", reason_code="deadline_before_snapshot",
                reason="The work cutoff passed before the input snapshot and its bindings were valid",
                phase=phase, run_id=None, result=None, solver_calls={}, solver_call_count=0,
                timing={**stages, **_budget(deadline, started), "soft_goal_met": False})


async def run_screen_request(design, revision, catalog_dir, evaluating, compute, *, kind, time_limit_s=None,
                             started=None, check_stall=False, parent=None, requests=None, requested=None,
                             comparison=None):
    """Run one screen through the server's evaluation lock and atomic publication path."""
    import anyio

    started = perf_counter() if started is None else started
    deadline = WorkDeadline.from_time_limit(time_limit_s, started_at=started)
    if not has_candidate(child(child(design, "geometry"), revision)):
        raise ValueError("Flying-wing screens require a complete light export. Use evaluate_candidate for this revision")
    if type(check_stall) is not bool:
        raise ValueError("check_stall must be a boolean")
    queued = perf_counter()
    phases = dict(validation_s=queued - started, time_limit_s=time_limit_s)
    if deadline and deadline.expired():
        return _before_snapshot(kind, revision, deadline, started, "validation", **phases)
    with anyio.move_on_after(deadline.remaining_work() if deadline else None) as lock_attempt:
        await evaluating.acquire()
    phases["queue_s"] = perf_counter() - queued
    if lock_attempt.cancelled_caught:
        return _before_snapshot(kind, revision, deadline, started, "queue", **phases)

    try:
        if deadline and deadline.expired():
            return _before_snapshot(kind, revision, deadline, started, "queue", **phases)

        runtime = EvaluationRuntime(compute, screening=True, deadline=deadline)

        def check_saved_records():
            for record in (parent, comparison):
                if record is not None and screen_record(design, record["run_id"]) != record:
                    raise ValueError(f"Saved development run {record['run_id']} changed during the request")

        def work():
            if deadline and deadline.expired():
                return _before_snapshot(kind, revision, deadline, started, "snapshot", **phases)
            with input_snapshot() as snapshot:
                recheck = []
                capture_start = perf_counter()
                with runtime.scope():
                    with stage("input_snapshot"):
                        fingerprint.require_unchanged_package()
                        local, parts = snapshot_inputs(design, revision, catalog_dir, snapshot, recheck=recheck.append)
                        snapshot_hashes = _snapshot_hashes(snapshot)
                    before_bindings = deadline and deadline.expired()
                    if before_bindings:
                        phases["snapshot_s"] = perf_counter() - capture_start
                    else:
                        with stage("input_bindings"):
                            try:
                                prepared = prepare_flying_wing_screen(local, revision, parts)
                            except ValueError as error:
                                if parent is not None:
                                    raise ValueError(f"Cannot use development run {parent['run_id']}. "
                                                     f"Refresh the inputs and run screen_design again. {error}") from error
                                raise
                            if parent is not None:
                                _check_parent(parent, prepared, snapshot_hashes)
                                validate_selections(investigation_catalog(prepared), requests)
                            check_saved_records()
                        work_started = perf_counter()
                        phases["snapshot_s"] = work_started - capture_start
                        # A valid request still needs a plan for any unstarted checks at cutoff.
                        if kind == "cg_screen":
                            evidence = run_cg_screen(prepared, check_stall=check_stall)
                        else:
                            evidence = run_development(prepared, requests=requests)
                        work_ended = perf_counter()
                # scope() must finish reaping workers and solver descendants before staging a run.
                runtime.check()
                if before_bindings:
                    return _before_snapshot(kind, revision, deadline, started, "snapshot", **phases)
                cleaned = perf_counter()
                phases.update(work_s=work_ended - work_started, cleanup_s=cleaned - work_ended)
                run_id = f"{kind}-{uuid4().hex}"
                record = dict(evidence, kind=kind, design_folder=design.name, revision=revision,
                              result=str(design / "runs" / run_id / "result.json"),
                              input_hashes=prepared.input_hashes, snapshot_hashes=snapshot_hashes,
                              provenance=prepared.provenance, runtime=runtime.report())
                if kind == "cg_screen":
                    record["requested"] = dict(check_stall=check_stall)
                    record["stall_guard"]["source_run_id"] = run_id
                    record["remaining_checks"] = [{key: row[key] for key in ("task_id", "work", "omission")}
                                                  for row in record["grid"] if row["work"] in {"interrupted", "unstarted"}]
                    if record["stall_guard"]["state"] == "unavailable" and check_stall:
                        guard = record["stall_guard"]
                        guard_work = {"stall_unstarted": "unstarted", "stall_interrupted": "interrupted"}.get(
                            guard["reason_code"], "unavailable")
                        record["remaining_checks"].append(dict(task_id=guard["source_task"], work=guard_work,
                                                               omission=guard["reason_code"]))
                else:
                    _development_metadata(record, run_id, parent, requested, comparison)

                def publish_check():
                    runtime.check()
                    fingerprint.require_unchanged_package()
                    recheck[0]()
                    if _snapshot_hashes(snapshot) != snapshot_hashes:
                        raise ValueError("Frozen input bytes changed before publication")
                    command, digest = _bound_avl()
                    if command != prepared.avl_command or digest != prepared.provenance["avl_executable_sha256"]:
                        raise ValueError("The AVL executable changed before publication")
                    if avl_execution() != prepared.provenance["avl_execution"]:
                        raise ValueError("The AVL execution settings changed before publication")
                    check_saved_records()
                    runtime.check()

                publication_started = perf_counter()
                phases["record_assembly_s"] = publication_started - cleaned
                record["timing"] = {**phases, **_budget(deadline, started),
                                    "basis": "Elapsed request time before final publication"}
                saved = save_run(design, record, kind, inputs=snapshot, check=publish_check, run_id=run_id)
            response = screen_summary(saved)
            if kind in DEVELOPMENT_KINDS:
                from .fw_results import compact_evidence

                response["evidence"] = compact_evidence(design, saved["run_id"], saved=saved)
            response["timing"] = {**phases, **_budget(deadline, started),
                                  "publication_s": perf_counter() - publication_started}
            response["timing"]["soft_goal_met"] = (
                work_complete(saved) and response["timing"]["elapsed_s"] <= SOFT_GOAL_S)
            return response

        return await run_in_thread(work, runtime.cancel, mark_cancelled=runtime.mark_cancelled)
    finally:
        evaluating.release()


def work_complete(record):
    if record["kind"] == "cg_screen":
        return record["reason_code"] != "invalid_mass_tracks" and not any(
            record["grid_counts"][state] for state in ("interrupted", "unstarted")) and (
            record["stall_guard"]["state"] != "unavailable" or not record["requested"]["check_stall"])
    return record["coverage_complete"]


def _development_metadata(record, run_id, parent, requested, comparison):
    from .mvp_screen_history import cumulative_development, development_comparison

    record.update(engine=DEVELOPMENT_ENGINE, policy_version=DEVELOPMENT_POLICY, cg_policy_version=CG_SCREEN_POLICY,
                  parent_id=parent["run_id"] if parent else None, requested=requested)
    record["cumulative"] = cumulative_development(record, run_id, parent)
    if comparison is not None:
        record["comparison"] = development_comparison(record, comparison)


def screen_summary(record):
    """Return actionable counts and scoped evidence, with complete rows in the saved record."""
    common = ("kind", "engine", "design_folder", "revision", "run_id", "result", "status", "reason", "reason_code",
              "policy_version")
    response = {key: record[key] for key in common if key in record}
    response["runtime"] = timing_summary(record["runtime"])
    response["runtime"]["solver_calls"] = record["runtime"]["solver_calls"]
    response["runtime"]["cache_hits"] = record["runtime"]["cache_hits"]
    if record["kind"] == "cg_screen":
        response.update(_cg_summary(record))
    else:
        from .mvp_screen_history import development_summary

        response.update(development_summary(record, _cg_summary))
    return response


def _cg_summary(record):
    fields = ("status", "reason", "reason_code", "grid_counts", "proposed_station_mm", "proposed_station",
              "tested_scope", "uncovered_checks", "remaining_checks", "grid_elapsed_s", "numerical_elapsed_s")
    summary = {key: record[key] for key in fields if key in record}
    summary["stall_guard"] = {key: value for key, value in record["stall_guard"].items()
                              if key not in {"input_hashes", "model_settings", "request_binding"}}
    if "input_hashes" in record["stall_guard"]:
        summary["stall_guard"]["input_sha256"] = sha256(
            json.dumps(record["stall_guard"]["input_hashes"], sort_keys=True).encode()).hexdigest()
    conditional = record["conditional"]
    if conditional is not None:
        summary["conditional"] = {key: conditional[key] for key in
                                  ("blocked", "survivor", "unresolved", "conditional_station_mm") if key in conditional}
        summary["conditional"]["failures"] = _close_failures(conditional["failures"])
    else:
        summary["conditional"] = None
    summary["limiting_evidence"] = _close_failures(record["limiting_evidence"])
    return summary


def _close_failures(rows):
    """Show the closest approach to passing for each tested criterion."""
    closest = {}
    for row in rows:
        check, margin = row["check"], row.get("best_margin")
        found = closest.get(check)
        if found is None or (margin is not None and (found.get("best_margin") is None or margin > found["best_margin"])):
            closest[check] = row
    return list(closest.values())
