"""Screen the original installed CG grid at one direct cruise condition."""

from dataclasses import dataclass
from math import isfinite
from time import perf_counter
from uuid import uuid4

from .mvp_fw_avl import avl_process_memory, avl_session_scope
from .mvp_fw_checks import open_row
from .mvp_fw_flight import MESH_CHECK_STRIPS
from .mvp_fw_study import InstalledCG, _ERRORS, _Study, _case_worker_memory, _stall_estimate, installed_cg_at
from .mvp_runtime import FOREGROUND, active_runtime, stage


CG_SCREEN_POLICY = 1
WARM_STALL_ID = "cg.stall.warm.expected"
_CHECKS = ("static_margin_window", "pitch_trim_throw")
_UNCOVERED = (
    "W2 and W3 at other days, mass levels, phases or power modes",
    "W4 common roll command and W5 direct launch roll",
    "W7 day and mass coverage and the P1 uncertainty band",
    "Other flight, installation, and CAD requirements",
    "CG boundary refinement and verification of the reported interval",
)


@dataclass(frozen=True)
class CGStation:
    index: int
    cg_x_m: float
    cg_xyz_m: tuple
    mass_kg: float

    @property
    def id(self):
        return f"cg.station.{self.index}"


@dataclass(frozen=True)
class CGScreenPlan:
    day: str
    atmosphere: object
    cruise_speed_ms: float
    installed: InstalledCG | None
    stations: tuple[CGStation, ...]
    stall_task: tuple | None
    stall_error: str | None
    domain_error: str | None
    criterion_ids: dict
    travel: dict | None
    request_binding: str


def plan_cg_screen(study):
    day = "warm"
    atmosphere = study.atmospheres()[day]
    installed, domain_error = None, None
    stations = ()
    try:
        installed = study.installed_cg()
        stations = tuple(CGStation(index, x, cg, mass) for index, x in enumerate(installed.grid())
                         for mass, cg in (installed_cg_at(x, installed.tracks["expected"]),))
    except _ERRORS as error:
        domain_error = str(error)
    stall_task, stall_error = None, None
    try:
        stall_task = study.expected_stall_task(day, atmosphere)
    except _ERRORS as error:
        stall_error = str(error)
    return CGScreenPlan(day, atmosphere, study.setup.study["cruise_speed_ms"], installed, stations,
                        stall_task, stall_error, domain_error,
                        {key: study.setup.requirement_ids.get(key) for key in _CHECKS}, study.travel,
                        uuid4().hex)


def _stall_binding(plan, prepared):
    task = plan.stall_task
    return {
        "request_binding": plan.request_binding,
        "source_task": WARM_STALL_ID,
        "day": plan.day,
        "mass_level": "expected",
        "mass_kg": task[3] if task else None,
        "section_factor": task[-1] if task else None,
        "atmosphere": plan.atmosphere.provenance(),
        "control_state": "neutral elevons",
        "stall_method": "bare main-wing lifting-line first section",
        "spanwise_resolution": MESH_CHECK_STRIPS,
        "model_settings": prepared.provenance["model_settings"]["stall"],
        "input_hashes": prepared.input_hashes,
        "model_sha256": prepared.provenance["model_sha256"],
        "avl_executable_sha256": prepared.provenance["avl_executable_sha256"],
        "solver_versions": prepared.provenance["solver_versions"],
    }


def _screen_stall_task(value):
    task, binding = value
    return {"sample": _stall_estimate(task)[1], "binding": binding}


def submit_warm_stall(study, plan, prepared):
    if plan.stall_task is None:
        return ()
    memory = _case_worker_memory(study.setup.candidate.bare_airplane, MESH_CHECK_STRIPS)
    return active_runtime().submit_tasks(
        _screen_stall_task, [(WARM_STALL_ID, (plan.stall_task, _stall_binding(plan, prepared)))],
        worker_memory_bytes=memory,
    )


def make_stall_guard(plan, prepared, outcome, *, requested=True):
    """Resolve the cruise speed prerequisite using only the bound result from this plan."""
    binding = _stall_binding(plan, prepared)
    result = dict(binding, cruise_speed_ms=plan.cruise_speed_ms, stall_speed_ms=None,
                  state="unchecked", reason_code="stall_not_requested", reason="Warm expected stall was not requested")
    if not requested:
        return result
    if outcome is None:
        if plan.stall_error:
            return dict(result, state="unavailable", reason_code="stall_setup_unavailable", reason=plan.stall_error)
        return dict(result, reason_code="stall_pending", reason="Same-request warm expected stall is pending")
    if outcome.status != "completed" or outcome.error is not None:
        code = "stall_solve_unavailable" if outcome.status == "completed" else f"stall_{outcome.status}"
        reason = str(outcome.error) if outcome.error is not None else f"Warm expected stall work was {outcome.status}"
        return dict(result, state="unavailable", reason_code=code, reason=reason)
    value = outcome.value
    if not isinstance(value, dict) or value.get("binding") != binding:
        return dict(result, state="unavailable", reason_code="stall_binding_mismatch",
                    reason="Warm expected stall result does not match this request and condition")
    sample = value.get("sample")
    speed = sample.get("v_stall_ms") if isinstance(sample, dict) else None
    if (not isinstance(speed, (float, int)) or isinstance(speed, bool) or not isfinite(speed) or speed <= 0):
        return dict(result, state="unavailable", reason_code="stall_speed_unavailable",
                    reason="Warm expected first-section stall speed is unavailable or invalid")
    if plan.cruise_speed_ms <= speed:
        return dict(result, state="invalid", stall_speed_ms=speed, reason_code="cruise_at_or_below_stall",
                    reason="Declared cruise is at or below the warm expected first-section stall speed")
    return dict(result, state="valid", stall_speed_ms=speed, reason_code="cruise_above_stall",
                reason="Declared cruise is above the warm expected first-section stall speed")


def _cg_station_task(shared, key):
    study, model, forward_case, root_le = shared
    _, _, _, _, cg, _ = key
    with stage("cg_screen_station", cg_mm=1000 * (cg[0] - root_le)), avl_session_scope():
        try:
            sample, rows = study._trim_station_state(key, model, forward_case, "expected")
            return {"sample": sample, "rows": rows, "error": None}
        except _ERRORS as error:
            return {"sample": None, "rows": {}, "error": str(error)}


def submit_cg_stations(study, plan, *, exclude=(), priority=FOREGROUND):
    """Submit the direct power-off trims; callers may supply identical request-local results."""
    if not plan.stations:
        return ()
    model = study.trim_model(plan.atmosphere)
    shared = (study._station_worker(geometry=False), model, plan.installed.cases[0], plan.installed.root_le)
    excluded = set(exclude)
    tasks = [(station.id, (plan.day, "cruise", plan.cruise_speed_ms, station.mass_kg, station.cg_xyz_m, "off"))
             for station in plan.stations if station.id not in excluded]
    return active_runtime().submit_tasks(_cg_station_task, tasks, shared=shared,
                                         worker_memory_bytes=avl_process_memory(study.avl.airplane), priority=priority)


def _direct_evidence(raw, gap=None):
    if not isinstance(raw, dict):
        return open_row(gap or "Case evidence is missing"), "missing_evidence"
    if not raw.get("evidence_resolved"):
        return raw, "unresolved_evidence"
    margins = [raw.get(key) for key in ("expected_margin", "worst_margin", "best_margin")]
    if not all(isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) for value in margins):
        return open_row("Direct check margins are missing or non-finite"), "nonfinite_margins"
    _, worst, best = margins
    expected_status = "fail" if best < 0 else "open" if worst < 0 else "pass"
    if raw.get("status") != expected_status:
        return open_row("Direct check status is invalid"), "invalid_status"
    return raw, None


def _normalized_margin(row):
    if row["units"] == "MAC":
        limits, band = row["required_range"], row["model_band"]
    else:
        limits, band = row["required_range_deg"], row["model_band_deg"]
    scale = (limits[1] - limits[0]) / 2 - band
    return row["worst_margin"] / scale if scale > 0 else None


def _finite_diagnostics(value):
    if isinstance(value, dict):
        return {key: _finite_diagnostics(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_finite_diagnostics(item) for item in value]
    return None if isinstance(value, float) and not isfinite(value) else value


def _station_evidence(plan, station, guard, outcome, omitted):
    work = outcome.status if outcome is not None else ("skipped" if omitted else "unstarted")
    data = outcome.value if outcome is not None and work == "completed" else None
    error = str(outcome.error) if outcome is not None and outcome.error is not None else None
    if isinstance(data, dict):
        error = data.get("error") or error
    reason = getattr(outcome, "reason", None)
    if work == "skipped":
        omission = reason or omitted
    elif work in {"interrupted", "unstarted"}:
        omission = reason or error or "deadline"
    else:
        omission = None
    row = {
        "grid_index": station.index,
        "task_id": station.id,
        "station_mm": 1000 * (station.cg_x_m - plan.installed.root_le),
        "cg_xyz_m": station.cg_xyz_m,
        "mass_kg": station.mass_kg,
        "mass_level": "expected",
        "day": plan.day,
        "phase": "cruise",
        "power": "off",
        "speed_ms": plan.cruise_speed_ms,
        "workbook_aliases": plan.installed.cases,
        "work": work,
        "omission": omission,
        "error": error,
        "sample": _finite_diagnostics(data.get("sample")) if isinstance(data, dict) else None,
        "admissible": guard["state"] == "valid" and work == "completed",
        "guard_reason_code": guard["reason_code"],
        "checks": {},
        "raw_checks": {},
        "raw_outcome": None,
        "score": None,
        "skipped_later_checks": list(_UNCOVERED),
        "skipped_later_reason": "outside_one_condition_scope",
    }
    if work != "completed":
        return row
    raw = data.get("rows", {}) if isinstance(data, dict) else {}
    row["raw_checks"] = _finite_diagnostics({check: raw[check] for check in _CHECKS if check in raw})
    for check in _CHECKS:
        verdict, reason = _direct_evidence(raw.get(check), error)
        row["checks"][check] = dict(_finite_diagnostics(verdict), reason_code=reason,
                                    criterion_id=plan.criterion_ids[check])
    checks = row["checks"].values()
    if any(check["reason_code"] is None and check["status"] == "fail" for check in checks):
        row["raw_outcome"] = "blocked"
        if row["admissible"]:
            row["skipped_later_reason"] = "direct_required_check_failed"
    elif all(check["reason_code"] is None and check["status"] == "pass" for check in checks):
        row["raw_outcome"] = "survivor"
        scores = [score for check in checks if (score := _normalized_margin(check)) is not None]
        row["score"] = min(scores) if scores and guard["state"] != "invalid" else None
    else:
        row["raw_outcome"] = "unresolved"
    return row


def _ranking(rows):
    survivors = [row for row in rows if row["raw_outcome"] == "survivor"]
    # Rows cover the complete uniform grid, so index distance preserves exact
    # midpoint ties without depending on floating-point coordinate subtraction.
    final_index = len(rows) - 1
    survivors.sort(key=lambda row: (-(row["score"] or 0), abs(2 * row["grid_index"] - final_index), row["grid_index"]))
    return [{key: row[key] for key in ("grid_index", "station_mm", "score", "cg_xyz_m", "mass_kg")}
            for row in survivors]


def finish_cg_screen(plan, guard, outcomes):
    """Reduce direct rows in grid order after resolving the same-request prerequisite."""
    invalid = guard["state"] == "invalid"
    valid = guard["state"] == "valid"
    rows = [_station_evidence(plan, station, guard, outcomes.get(station.id),
                             "cruise_at_or_below_stall" if invalid else None) for station in plan.stations]
    completed = sum(row["work"] == "completed" for row in rows)
    complete_grid = completed == len(rows)
    domain = None
    if installed := plan.installed:
        low, high = max(installed.pack_low, installed.root_le), min(installed.pack_high, installed.root_te)
        domain = {
            "coordinate": "mm aft of root leading edge",
            "root_le_x_m": installed.root_le,
            "root_chord_mm": 1000 * (installed.root_te - installed.root_le),
            "common_pack_mm": [1000 * (x - installed.root_le) for x in (installed.pack_low, installed.pack_high)],
            "installed_overlap_mm": [1000 * (x - installed.root_le) for x in (low, high)] if low < high else None,
            "mass_tracks": {level: [dict(case=case, mass_kg=mass.mass_kg, cg_xyz_m=mass.cg_xyz_m)
                                    for case, mass in zip(installed.cases, track, strict=True)]
                            for level, track in installed.tracks.items()},
        }

    indices = {name: [row["grid_index"] for row in rows if row["raw_outcome"] == name]
               for name in ("blocked", "survivor", "unresolved")}
    failures = [dict(grid_index=row["grid_index"], station_mm=row["station_mm"], check=check,
                     day=row["day"], mass_level=row["mass_level"], phase=row["phase"], power=row["power"],
                     speed_ms=row["speed_ms"], workbook_aliases=row["workbook_aliases"], **verdict)
                for row in rows for check, verdict in row["checks"].items()
                if verdict["reason_code"] is None and verdict["status"] == "fail"]
    ranking = _ranking(rows) if complete_grid and not invalid and rows else []
    conditional = None
    if guard["state"] in {"unchecked", "unavailable"}:
        conditional = dict(failures=failures, **indices)
        if complete_grid:
            conditional.update(ranking=ranking, conditional_station_mm=ranking[0]["station_mm"] if ranking else None)

    status, reason_code, reason = "inconclusive", "unresolved_points", "No passing point and some points remain open"
    proposed = None
    if plan.domain_error:
        reason_code, reason = "invalid_mass_tracks", plan.domain_error
    elif not rows:
        status, reason_code = "no_common_domain", "empty_installed_overlap"
        reason = "The installed mass tracks have no positive-width common range inside the root chord"
    elif invalid:
        reason_code, reason = guard["reason_code"], guard["reason"]
    elif not complete_grid:
        reason_code, reason = "grid_incomplete", "Some planned CG station tasks did not finish"
    elif not valid:
        reason_code, reason = guard["reason_code"], guard["reason"]
    elif ranking:
        status, reason_code = "candidate", "guarded_survivor"
        reason = "At least one sampled station passed both checks in the tested cruise condition"
        proposed = ranking[0]
    elif len(indices["blocked"]) == len(rows):
        status, reason_code = "grid_blocked", "all_sampled_points_blocked"
        reason = "A direct resolved failure blocks each sampled point. A narrower interval may lie between samples"

    limiting = failures if valid else []
    if proposed:
        winner = rows[proposed["grid_index"]]
        scored = [(check, verdict, _normalized_margin(verdict)) for check, verdict in winner["checks"].items()]
        limiting = [dict(grid_index=winner["grid_index"], station_mm=winner["station_mm"], check=check,
                         normalized_margin=score, **verdict)
                    for check, verdict, score in scored if score == proposed["score"]]

    return {
        "status": status, "reason": reason, "reason_code": reason_code,
        "policy_version": CG_SCREEN_POLICY, "stall_guard": guard, "installed_domain": domain,
        "tested_scope": dict(day=plan.day, atmosphere=plan.atmosphere.provenance(), mass_level="expected",
                             phase="cruise", speed_ms=plan.cruise_speed_ms, power="off",
                             control_travel_deg=plan.travel, criteria=plan.criterion_ids),
        "grid_counts": dict(planned=len(rows), completed=completed,
                            **{state: sum(row["work"] == state for row in rows)
                               for state in ("interrupted", "unstarted", "skipped")},
                            **{name: len(found) if valid else 0 for name, found in indices.items()}),
        "grid": rows, "conditional": conditional,
        "proposed_station_mm": proposed["station_mm"] if proposed else None,
        "proposed_station": proposed, "ranking": ranking if valid else [],
        "limiting_evidence": limiting,
        "blockers": failures if valid else [],
        "affected_grid_indices": [row["grid_index"] for row in rows] if invalid else [],
        "uncovered_checks": list(_UNCOVERED),
    }


def _gather(task_ids):
    outcomes = {}
    while pending := [task_id for task_id in task_ids if task_id not in outcomes]:
        outcomes.update(active_runtime().wait_tasks(pending))
    return outcomes


def run_cg_screen(prepared, *, check_stall=False):
    """Run the standalone screen inside the caller's screening runtime scope."""
    started = perf_counter()
    with stage("cg_screen_plan"):
        study = _Study(prepared.setup, avl_command=prepared.avl_command)
        plan = plan_cg_screen(study)
    guard = make_stall_guard(plan, prepared, None, requested=check_stall and bool(plan.stations))
    station_ids = ()
    grid_started = None
    if check_stall and not plan.stations:
        guard.update(reason_code="grid_has_no_planned_points", reason="The grid has no planned stations to guard")
    if check_stall and plan.stations and plan.stall_task is not None:
        runtime = active_runtime()
        with stage("cg_screen_stall_guard"):
            stall_id = submit_warm_stall(study, plan, prepared)
            if runtime.cpu_limit > 1:
                grid_started = perf_counter()
                station_ids = submit_cg_stations(study, plan)
            outcome = _gather(stall_id)[WARM_STALL_ID]
            guard = make_stall_guard(plan, prepared, outcome)
            if guard["state"] == "invalid" and station_ids:
                runtime.skip_tasks(station_ids, reason="cruise_at_or_below_stall")
    with stage("cg_screen_grid"):
        if not station_ids and guard["state"] != "invalid":
            grid_started = perf_counter() if plan.stations else None
            station_ids = submit_cg_stations(study, plan)
        outcomes = _gather(station_ids)
    grid_elapsed = perf_counter() - grid_started if grid_started is not None else 0.
    result = finish_cg_screen(plan, guard, outcomes)
    return dict(result, grid_elapsed_s=grid_elapsed, numerical_elapsed_s=perf_counter() - started)
