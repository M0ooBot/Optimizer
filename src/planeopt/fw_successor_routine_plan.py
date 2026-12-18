"""Solver-free preview of the stock routine's direct work and evidence coverage."""

from collections import Counter
from dataclasses import dataclass
from types import SimpleNamespace

from .fw_m5_schedule import MEMORY_MIB, routine_producer_order
from .fw_successor_direct import MAX_TRIM_STATES
from .fw_successor_flow import ComparisonGap, PHASES, qualified_contour
from .fw_successor_mission import fingerprint
from .fw_successor_mission_roll import ROLL_CALL_LIMIT
from .fw_successor_roster import _finite, build_roster, ready_off_signature
from .fw_successor_routine_declaration import mission_from_revision
from .fw_successor_vsm_work import ACTIVE_VSM_WORK


ENGINE = "fw-successor-routine-v1"
CONFIGURATION = "stock-direct-v1"
PREVIEW_SCHEMA = "fw-routine-preview-v1"
VSM_CASE_ID = "low-speed.vsm"
_OPERATIONS = {
    "static": "installed propulsion",
    "off": "stock AVL direct trim",
    "level": "stock AVL direct trim + NeuralFoil + installed propulsion",
    "full": "stock AVL direct trim + NeuralFoil + installed propulsion",
    "steady": "stock AVL direct trim + NeuralFoil + installed propulsion",
    "roll": "stock AVL direct signed roll",
}
_COVERAGE_PHASES = {
    "static_margin_window": ("cruise", "grid"),
    "pitch_trim_throw": ("cruise", "grid", "launch", "fast"),
    "throttle_trim_change": ("launch",),
    "control_mixing_travel": ("cruise", "grid", "launch", "fast", "roll"),
    "helix_angle": ("roll",),
    "lateral_directional": ("cruise",),
    "lateral_modes": ("cruise",),
    "hand_launch_screen": ("static", "launch"),
    "cruise_endurance": ("cruise",),
}
_OPEN_CHECKS = {
    "print_fit": "Final print fit and segment layout require a geometry investigation",
    "spar": "WingBuilder must check the actual installed spar and sockets",
    "envelope_fit": "Final CAD must check the actual motor and propeller installation after cutting",
    "stall_speed": "Qualified physical stall speed remains open",
    "stall_location": "Bare neutral VSM does not qualify installed first stall or elevon margin",
    "stall_speed_measure": "Ranking requires qualified W7 and full eligibility",
    "hand_launch_screen": "Physical release, transition and designer approval remain open",
    "helix_angle": "Direct roll covers the primary launch context only",
}


@dataclass(frozen=True)
class RoutinePlan:
    mission: dict
    roster: list[dict]
    preview: dict


def _flow5_geometry_qualified(bound):
    shim = SimpleNamespace(bindings=dict(fins=True, input_hashes=bound.hashes),
                           full_airplane=bound.candidate.airplane, vsm_geometry=bound.candidate.fw_geometry)
    try:
        qualified_contour(shim)
    except ComparisonGap:
        return False
    return True


def _opening(roster, mission, vsm_ready):
    """Prioritize breadth across independent primary work before grid interiors."""
    ready = [row for row in roster if row["primary"] and not row["dispatch_gap"]]
    primary = {(row["phase"], row["mode"], row["condition"]["placement"]): row["id"]
               for row in ready if row["phase"] in ("cruise", "grid")}
    cruise_order = dict.fromkeys((mission["forward"], mission["aft"]))
    opening = [primary[key] for place in cruise_order if (key := ("cruise", "off", place)) in primary]
    opening.extend(row["id"] for row in ready if row["phase"] == "launch" and row["mode"] == "full")
    if vsm_ready:
        opening.append(VSM_CASE_ID)
    grid = mission["grid"]
    if grid:
        opening.extend(primary[key] for place in dict.fromkeys((grid[-1], grid[0]))
                       if (key := ("grid", "off", place)) in primary)
    opening.extend(row["id"] for row in ready if row["phase"] == "launch" and row["mode"] == "off")
    return opening


def _aliases(roster, opening):
    producers = {}
    aliases = {}
    for row in routine_producer_order(roster, opening):
        if row["mode"] != "off" or row["dispatch_gap"]:
            continue
        key = row["id"]
        signature = ready_off_signature(row)
        source = producers.setdefault(signature, key)
        if source != key:
            aliases[key] = source
    return aliases


def avl_case_limits(row, *, alias=False, trim_limit=MAX_TRIM_STATES):
    """Separate ordinary direct checks from CG verification and the three signed pairs."""
    eligible = not (alias or row["dispatch_gap"] or row["phase"] == "static")
    cruise = eligible and row["phase"] == "cruise"
    condition = row.get("condition", {})
    reference = condition.get("native_reference_xyz_m")
    off_cg = reference is not None and tuple(reference) != tuple(condition["cg_xyz_m"])
    if row["phase"] == "roll":
        trim_limit = ROLL_CALL_LIMIT
    return dict(direct_points=trim_limit if eligible else 0,
                profile_baseline_points=int(cruise and off_cg),
                profile_signed_points=6 if cruise else 0)


def _direct_cases(roster, aliases):
    common_travel = [row["id"] for row in roster if row["w4_nominal"]
                     or row["primary"] and row["phase"] == "launch"]
    cases = []
    for row in roster:
        key = row["id"]
        parent = row.get("parent") or row["seed"]
        seed = parent if row["mode"] == "full" else None
        dependencies = [parent] if parent and parent != seed and not row["dispatch_gap"] else []
        alias = aliases.get(key)
        if row["phase"] == "roll" and not row["dispatch_gap"]:
            dependencies = list(dict.fromkeys([*dependencies, *common_travel]))
        if alias and alias not in dependencies:
            dependencies.append(alias)
        operation = _OPERATIONS[row["mode"]]
        limits = avl_case_limits(row, alias=bool(alias))
        cap = sum(limits.values())
        memory = MEMORY_MIB.get(row["mode"], MEMORY_MIB["powered"])
        cases.append(dict(
            case_id=key, category=row["phase"], mode=row["mode"], operation=operation,
            condition=row["condition"], depends_on=dependencies, comparison_seed=seed,
            alias_of=alias, gap=row["dispatch_gap"],
            memory_mib=0 if alias or row["dispatch_gap"] else memory,
            max_native_invocations=cap, max_native_operating_points=cap,
            avl_limits=limits, direct_recheck_avl_limits=avl_case_limits(row),
            **({"reason_code": "declared_case_gap"} if row["dispatch_gap"] else {}),
        ))
    return cases


def _diagnostics(mission, roster, vsm_available):
    vsm = mission["low_speed"]
    diagnostics = []
    if vsm is not None:
        gap = code = None
        if not _finite(vsm["speed_m_s"], positive=True) or not vsm["source"]:
            gap, code = "Required low-speed airspeed or declaration source is missing", "vsm_condition_missing"
        elif not vsm_available:
            gap, code = "Qualified VSM is unavailable", "vsm_method_unavailable"
        forward = next(row for row in mission["primary"]["placements"] if row["id"] == mission["forward"])
        diagnostics.append(dict(
            case_id=VSM_CASE_ID, category="vsm", operation="bare neutral VSM", depends_on=[], gap=gap,
            condition={**vsm, "atmosphere": mission["primary"]["atmosphere"], "pitch_setting_deg": 0.,
                       "mass_case": mission["primary"]["mass_case"], "mass_kg": forward["mass_kg"],
                       "geometry": "bare wing without tip fins", "angles_deg": list(ACTIVE_VSM_WORK.angles_deg)},
            limits=ACTIVE_VSM_WORK.limits(), conditional=False, memory_mib=0 if gap else MEMORY_MIB["vsm"],
            max_native_invocations=0 if gap else ACTIVE_VSM_WORK.native_limit,
            max_native_operating_points=0 if gap else ACTIVE_VSM_WORK.angle_limit,
            **({"reason_code": code} if gap else {}),
        ))
    for phase, category, mode, metric, direction in PHASES:
        candidates = [row for row in roster if row["primary"] and row["phase"] == category and row["mode"] == mode]
        if candidates:
            gap = code = None
            if all(row["dispatch_gap"] for row in candidates):
                gap, code = "No eligible direct prerequisite was declared", "flow5_prerequisites_missing"
            elif not mission["flow5_geometry_qualified"]:
                gap, code = "No qualified flow5 contour translation matches the bound geometry", "flow5_geometry_unqualified"
            elif not mission["flow5_worker_available"]:
                gap, code = "The qualified flow5 worker is unavailable", "flow5_worker_unavailable"
            diagnostics.append(dict(
                case_id=f"flow5.{phase}", category="flow5", operation="flow5 thick panel comparison",
                depends_on=[row["id"] for row in candidates], gap=gap, conditional=True,
                condition=dict(selection_metric=metric, selection="minimum" if direction > 0 else "maximum",
                               tie_break="declared candidate order", scope="supported primary direct observations"),
                memory_mib=0 if gap else MEMORY_MIB["flow5"], max_native_invocations=0 if gap else 2,
                max_native_operating_points=0 if gap else 6,
                **({"reason_code": code} if gap else {}),
            ))
    return diagnostics


def _evidence(check, cases):
    phases = _COVERAGE_PHASES.get(check, ())
    for case in cases:
        category, mode = case["category"], case.get("mode")
        if category not in phases:
            continue
        if check == "throttle_trim_change" and mode not in ("off", "full"):
            continue
        if check == "cruise_endurance" and mode != "level":
            continue
        if check == "hand_launch_screen" and mode not in ("static", "full", "steady"):
            continue
        yield case


def _coverage(mission, cases):
    coverage = []
    for identifier, checks in mission["requirements"].items():
        check_coverage = {}
        for check in checks:
            evidence = list(_evidence(check, cases))
            reasons = [reason for reason in [_OPEN_CHECKS.get(check)] if reason]
            if not mission["launch"] and check in {
                "pitch_trim_throw", "throttle_trim_change", "control_mixing_travel", "helix_angle", "hand_launch_screen",
            }:
                reasons.append("No required airborne launch test point was declared")
            if not mission["static"] and check == "hand_launch_screen":
                reasons.append("No required static thrust assessment was declared")
            if mission["grid_gap"] and check in {"static_margin_window", "pitch_trim_throw"}:
                reasons.append(mission["grid_gap"])
            if check == "envelope_fit" and (clearance := mission["installation"]["cutout"]["required_disc_clearance_mm"]):
                reasons.append(f"Verify {clearance:g} mm disc clearance after cutting")
            if not evidence and not reasons:
                reasons.append("No routine case supplies the required evidence")
            planned = [case["case_id"] for case in evidence if not case["gap"]]
            missing = {case["case_id"]: case["gap"] for case in evidence if case["gap"]}
            readback = {"envelope_fit": "installation", "print_fit": "reference"}.get(check)
            check_coverage[check] = dict(status=("partial" if reasons or missing else "planned") if planned else "open",
                                         case_ids=planned, case_gaps=missing, reasons=reasons)
            if readback:
                check_coverage[check]["preview_evidence"] = readback
        coverage.append(dict(
            requirement=identifier, checks=check_coverage,
            source_ids=list(dict.fromkeys(case_id for data in check_coverage.values() for case_id in data["case_ids"])),
        ))
    return coverage


def _counts(roster, direct, diagnostics, workers, memory_mib):
    grouped = {}
    for case in [*direct, *diagnostics]:
        group = grouped.setdefault(case["category"], Counter())
        group["logical_cases"] += 1
        kind = "gaps" if case["gap"] else "aliases" if case.get("alias_of") else "work_candidates"
        group[kind] += 1
        group["max_native_invocations"] += case["max_native_invocations"]
    jobs = [case["memory_mib"] for case in [*direct, *diagnostics] if case["memory_mib"]]
    if any(value > memory_mib for value in jobs):
        raise ValueError("A declared routine operation cannot fit the memory budget")
    resources = dict(workers=workers, cpu_slots=workers, memory_mib=memory_mib, math_threads_per_worker=1,
                     max_concurrent_reserved_mib=min(sum(sorted(jobs, reverse=True)[:workers]), memory_mib))
    scheduled_vsm = any(case["category"] == "vsm" and not case["gap"] for case in diagnostics)
    work_bounds = dict(
        logical_cases=len(direct) + len(diagnostics), task_dispatches=len(jobs),
        native_processes_started=sum(case["max_native_invocations"] for case in [*direct, *diagnostics]
                                     if case["category"] != "vsm"),
        native_retries_started=0, vsm_native_invocations=ACTIVE_VSM_WORK.native_limit if scheduled_vsm else 0,
        vsm_method_retries=(ACTIVE_VSM_WORK.angle_limit * ACTIVE_VSM_WORK.retries_per_angle
                            if scheduled_vsm else 0),
        max_native_operating_points=sum(case["max_native_operating_points"] for case in [*direct, *diagnostics]),
        trim_states_per_case=MAX_TRIM_STATES, direct_evaluations_per_roll=ROLL_CALL_LIMIT,
        avl_limits={name: sum(case["avl_limits"][name] for case in direct)
                    for name in ("direct_points", "profile_baseline_points", "profile_signed_points")},
        flow5_selections=sum(case["category"] == "flow5" and not case["gap"] for case in diagnostics),
    )
    totals = dict(
        logical_cases=len(roster), diagnostics=len(diagnostics), estimate_only=0,
        declared_gaps=sum(bool(case["gap"]) for case in [*direct, *diagnostics]),
        aliases=sum(bool(case["alias_of"]) for case in direct),
        by_category={category: dict(counts) for category, counts in grouped.items()},
    )
    return totals, work_bounds, resources


def plan_routine(bound, revision, *, declaration=None, workers, memory_mib, flow5_available=False,
                 vsm_available=True):
    """Build one validated direct roster and its solver-free public preview."""
    if type(workers) is not int or not 1 <= workers <= 8:
        raise ValueError("Routine workers must be an integer from 1 through 8")
    if type(memory_mib) is not int or memory_mib < 1:
        raise ValueError("Routine memory budget must be a positive integer in MiB")
    if type(flow5_available) is not bool or type(vsm_available) is not bool:
        raise ValueError("Diagnostic method availability must be boolean")
    mission = mission_from_revision(bound, revision, declaration)
    mission.update(flow5_geometry_qualified=_flow5_geometry_qualified(bound), flow5_worker_available=flow5_available)
    roster = build_roster(mission)
    diagnostics = _diagnostics(mission, roster, vsm_available)
    mission["diagnostic_gaps"] = {case["case_id"]: case["gap"] for case in diagnostics if case["gap"]}
    opening = _opening(roster, mission, any(
        row["case_id"] == VSM_CASE_ID and not row["gap"] for row in diagnostics
    ))
    aliases = _aliases(roster, opening)
    direct = _direct_cases(roster, aliases)
    cases = [*direct, *diagnostics]
    coverage = _coverage(mission, direct)
    counts, bounds, resources = _counts(roster, direct, diagnostics, workers, memory_mib)
    gaps = [dict(case_id=case["case_id"], reason_code=case["reason_code"], reason=case["gap"])
            for case in cases if case["gap"]]
    gaps.extend(dict(requirement=row["requirement"], check=check, reason_code="open_requirement", reason=reason)
                for row in coverage for check, data in row["checks"].items() for reason in data["reasons"])
    preview = dict(
        schema=PREVIEW_SCHEMA, engine=ENGINE, configuration=CONFIGURATION, revision=revision,
        resources=resources, installation=mission["installation"], reference=mission["reference"],
        thresholds=mission["quantities"],
        opening=[case for case in opening if case not in aliases], aliases=aliases,
        cases=cases, coverage=coverage, gaps=gaps, counts=counts, work_bounds=bounds,
        methods=dict(avl="stock direct", methods_used=sorted({case["operation"] for case in cases if not case["gap"]}),
                     lifting_line=False, process_reuse=False, approximation_switches=[]),
    )
    preview["plan_fingerprint"] = fingerprint(dict(mission=mission, preview=preview))
    return RoutinePlan(mission, roster, preview)
