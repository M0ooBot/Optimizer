"""The development categories and their revision-bound investigation selections."""

from urllib.parse import quote

from .mvp_fw_study import _LEVELS, _pitch_cases


CATEGORIES = {
    "geometry_mass": ("print_fit", "installed_geometry_mass", "tip_reynolds"),
    "static_margin": ("static_margin_window",),
    "pitch_trim": ("pitch_trim_throw", "throttle_trim_change"),
    "control_mixing": ("control_mixing_travel",),
    "roll_authority": ("helix_angle",),
    "lateral_directional": ("lateral_directional",),
    "stall": ("stall_speed", "stall_location", "stall_speed_measure"),
    "spar": ("spar",),
    "envelope": ("envelope_fit",),
    "hand_launch": ("hand_launch_screen",),
    "endurance": ("cruise_endurance",),
    "cruise_lift_margin": ("cruise_lift_margin",),
    "lateral_modes": ("lateral_modes",),
    "cg": ("cg_grid",),
}
LIBRARY_CRITERIA = {"installed_geometry_mass", "tip_reynolds", "cruise_lift_margin", "cg_grid"}
DAYS = ("warm", "cold")


def summarize_category(category, evidence):
    """Summarize scoped assessments while retaining their constituent observations."""
    relevant = [row for row in evidence if row["state"] != "unrequested"]
    aggregates = [row for row in relevant if row.get("evidence_role") == "aggregate"]
    counted = [row for row in relevant if row.get("evidence_role") != "aggregate"] or relevant
    screened = sum(row["coverage"] == "screened" for row in counted)
    direct = sum(row["state"] == "direct" for row in counted)
    observed = any(row["state"] in {"direct", "conditional", "calculated"} or row["coverage"] == "partial"
                   for row in relevant)
    complete = screened == len(counted) and all(row["coverage"] == "screened" for row in aggregates)
    coverage = "unassessed" if not observed else "screened" if complete else "partial"

    # A complete-day W7 assessment governs its day and criterion, even if a
    # later request measures a constituent mass case on its own.
    stall_day_scopes = {(row["criterion"], row["condition"].get("day")) for row in aggregates if category == "stall"}
    outcomes = {row["outcome"] for row in relevant if row.get("evidence_role") != "observation" and (
        row.get("evidence_role") == "aggregate" or
        (row["criterion"], row["condition"].get("day")) not in stall_day_scopes
    )}
    outcome = "open" if category == "hand_launch" else (
        "fail" if "fail" in outcomes else "pass" if outcomes == {"pass"} else "open")
    return dict(coverage=coverage, outcome=outcome,
                coverage_counts=dict(screened=screened, direct=direct, planned=len(counted)))


def _identifier(*parts):
    return "/".join(quote(part, safe="") for part in parts)


def condition_case(day, phase, case, mode, study):
    if phase == "launch":
        basis = "expected first-section stall speed times the declared launch multiplier"
    else:
        basis = f"declared {phase} speed"
    return dict(id=_identifier(day, phase, case, mode), day=day, mass_level="expected",
                workbook_case=case, phase=phase, speed_basis=basis, declared_speed_basis=study.get("speed_basis"),
                power_mode=mode, station_mm=None)


def _investigation(identifier, cases, inputs, dependencies, work, gaps=()):
    return dict(id=identifier, cases=cases, required_inputs=list(inputs),
                dependencies=list(dependencies), missing_dependencies=list(gaps), expected_work=work,
                time_estimate_s=None, time_estimate_basis="unknown")


def investigation_catalog(prepared, study=None):
    """Advertise concrete cases without starting any flight calculation."""
    setup = prepared.setup
    installed = _pitch_cases(setup.inputs.cases)
    forward, = installed["launch"]
    trim = [condition_case(day, phase, case, mode, setup.study)
            for day in DAYS for phase, cases in installed.items() for case in cases
            for mode in (("off", "on", "full") if "throttle_trim_change" in setup.quantities else ("off", "on"))]
    stall = [dict(id=_identifier(day, level), day=day, mass_level=level, workbook_case=None,
                  workbook_cases=list(setup.mass_cases), phase="first_section_stall",
                  speed_basis="stock full-wing section search", power_mode="off", station_mm=None)
             for day in DAYS for level in _LEVELS]
    cruise = [condition_case(day, "cruise", case, "on", setup.study)
              for day in DAYS for case in installed["cruise"]]
    roll = [case for case in trim if case["phase"] == "launch" and case["power_mode"] != "full"]
    launch = [{**condition_case(day, "launch", forward, "full", setup.study), "id": day} for day in DAYS]
    grid = [dict(id="all", day="warm", mass_level="expected", workbook_case=None,
                 phase="cruise", speed_basis="declared cruise speed", power_mode="off", station_mm=None)]
    power_gap = study.power_gap if study is not None and study.power is None else setup.power_gap
    travel_gap = study.travel_gap if study is not None else None
    no_helix = "The helix criterion is undeclared" if "helix_angle" not in setup.quantities else None
    no_launch = "The hand-launch criterion is undeclared" if "hand_launch_screen" not in setup.quantities else None
    return [
        _investigation("stall", stall, ("bare wing", "all workbook installations", "bound atmosphere"),
                       (), "One stock first-section stall calculation per selected day and mass level."),
        _investigation("trim", trim, ("finned wing", "installed mass and CG", "AVL", "installed control travel"),
                       ("Matching expected W7 for speed validity", "Matching OFF seed for ON and full-throttle change"),
                       "One direct nominal condition per selection with its speed and seed prerequisites.",
                       (gap for gap in (travel_gap, power_gap) if gap)),
        _investigation("roll", roll, ("declared signed helix target", "both signed elevon stops", "AVL"),
                       ("Complete nominal W4 roster", "Expected W7 for each roster day"),
                       "The complete OFF and ON W4 roster, then six direct settings per requested launch case.",
                       (gap for gap in (no_helix, travel_gap, power_gap) if gap)),
        _investigation("cruise", cruise, ("declared speed", "installed power and pack energy", "AVL", "inertia"),
                       ("Matching OFF seed and level throttled ON trim", "Matching expected W7",
                        "Explicit low and high W7 selections on the same day for the full lift band"),
                       "Lateral derivatives and modes, endurance and cruise lift for each selected installation.",
                       (gap for gap in (power_gap,) if gap)),
        _investigation("launch", launch, ("declared launch limits", "installed power", "AVL", "elevon stops"),
                       ("Static power independently of stall", "Matching expected W7 for speed and climb"),
                       "Static thrust-to-weight, launch speed and direct climb or a verified lower bound.",
                       (gap for gap in (no_launch, travel_gap, power_gap) if gap)),
        _investigation("cg_grid", grid, ("both battery-track endpoints for every mass level", "AVL",
                                         "declared pitch and static-margin limits"),
                       ("Matching warm expected W7",),
                       "All original stations from the shared warm expected power-off grid planner.",
                       (gap for gap in (travel_gap,) if gap)),
    ]


def validate_selections(catalog, requests):
    """Return the ordered union, with every invalid selection reported together."""
    if not isinstance(requests, list) or not requests:
        raise ValueError("Investigation requests must be a nonempty list of selections")
    allowed = {item["id"]: {case["id"] for case in item["cases"]} for item in catalog}
    selected = {}
    problems = []
    for index, request in enumerate(requests):
        label = f"selection {index + 1}"
        if not isinstance(request, dict) or set(request) != {"id", "cases"}:
            problems.append(f"{label} must contain exactly id and cases")
            continue
        identifier, cases = request["id"], request["cases"]
        valid_id = isinstance(identifier, str) and identifier in allowed
        if not valid_id:
            problems.append(f"{label} has unknown investigation {identifier!r}")
        if not isinstance(cases, list) or not cases:
            problems.append(f"{label} cases must be a nonempty list")
            continue
        for case_index, case in enumerate(cases):
            if not isinstance(case, str) or not case:
                problems.append(f"{label} case {case_index + 1} must be a nonempty case ID")
            elif valid_id and case not in allowed[identifier]:
                problems.append(f"{label} {identifier!r} has stale or out-of-scope case {case!r}")
            elif valid_id:
                selected.setdefault(identifier, {}).setdefault(case, None)
    if problems:
        raise ValueError("Invalid investigation selections. " + ". ".join(problems))
    return [{"id": identifier, "cases": list(cases)} for identifier, cases in selected.items()]
