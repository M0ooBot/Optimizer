"""Finite, solver-free work planning for the experimental flying-wing study."""

from dataclasses import asdict, dataclass, fields
from math import isfinite

from .fw_successor_vsm_work import ACTIVE_VSM_WORK


@dataclass(frozen=True)
class Work:
    task_dispatches: int = 0
    native_invocations: int = 0
    native_operating_points: int = 0
    retries: int = 0
    profile_passes: int = 0
    propulsion_calculations: int = 0
    local_trim_iterations: int = 0
    direct_cg_checks: int = 0
    roll_commands: int = 0
    roll_corrections: int = 0
    powered_corrections: int = 0
    vsm_samples: int = 0
    flow5_points_selected: int = 0

    def __add__(self, other):
        return Work(*(getattr(self, f.name) + getattr(other, f.name) for f in fields(self)))


def _valid_number(value, low=0):
    return type(value) in (int, float) and isfinite(value) and value > low


def _freeze(value):
    if isinstance(value, dict):
        return tuple((key, _freeze(item)) for key, item in sorted(value.items()))
    if isinstance(value, (list, tuple)):
        return tuple(map(_freeze, value))
    return value


def _named(rows, label):
    names = [row["id"] for row in rows]
    if any(not isinstance(name, str) or not name or "." in name for name in names):
        raise ValueError(f"invalid {label} id")
    if len(set(names)) != len(names):
        raise ValueError(f"duplicate {label} id")
    return dict(zip(names, rows))


OPERATIONS = {
    "geometry": ("internal", "bound export, workbook and installation", "dimensions, uncut geometry, motor and disc interference, required cutout, W9 open"),
    "mass": ("internal", "installed workbook and mass tracks", "mass, battery placement, CG XYZ and inertia"),
    "static": ("propulsion", "installed axis, propeller and electrical model", "thrust, thrust/weight and electrical limits"),
    "off": ("AVL", "attached trim, compatible mesh and signed derivatives", "strip loads, trim, stability and pitch demand"),
    "powered": ("AVL + NeuralFoil + propulsion", "attached trim, complete profile coverage and installed thrust", "loads, thrust, equilibrium residuals, signed travel, electrical demand and endurance where applicable"),
    "cg-estimate": ("local derivatives", "compatible endpoints and uncertainty", "station margins, support and direct-check decision"),
    "roll-estimate": ("local derivatives", "signed derivatives, installed travel and current trim roster", "signed commands and margins at each pitch setting, gaps and selection"),
    "control-travel": ("internal", "all applicable pitch outcomes and signed installed stops", "common provisional travel, governing surface, sign and case; W4 coverage"),
    "roll-direct": ("AVL", "supported limiting trim and signed installed travel", "verified rolling-moment residual, differential demand, travel margin, untested cases"),
    "vsm": ("VSM", "bare neutral geometry, sections and ordered support", "lift curve and local/global peak brackets or explicit gaps"),
    "flow5": ("flow5 thick panels", "selected supported steady state, matched lift and identical direct worker mesh evidence", "induced drag sensitivity, native trailing vectors, wake reconstruction, force closure and pitch discrepancy"),
    "variations": ("compatible evidence and local calculations", "bound atmosphere, installed mass/CG and compatible aerodynamic support", "recomputed mass, inertia, Reynolds effects, trim and margins or explicit gaps"),
    "assessment": ("internal", "all required branch outcomes including support gaps", "requirement coverage, accepted evidence, open checks and final status"),
    "unresolved": ("none", "missing declaration", "reason for unresolved requirement"),
}

REQUIRED_LIMITS = {
    "avl_off_points", "powered_direct_checks", "powered_local_iterations_per_check",
    "roll_direct_corrections", "roll_reselection_per_speed", "max_cg_stations",
    "vsm_refinements", "flow5_bracket_samples", "recoveries_per_native_invocation",
    "request_recoveries",
}


def build_plan(mission, protocol, *, workers=8, memory_mib=8192, archived_stall_estimate=None,
               vsm_work=ACTIVE_VSM_WORK):
    """Produce an auditable case DAG and finite costs without importing a solver.

    Historical stall estimates are accepted as inert comparison metadata.
    Pass vsm_work=None to replay an archived M0 ledger.
    """
    if type(workers) is not int or not 1 <= workers <= 8:
        raise ValueError("workers must be an integer in [1, 8]")
    if type(memory_mib) is not int or memory_mib < 1:
        raise ValueError("memory_mib must be a positive integer")
    if mission["schema"] != "fw-mission-v1" or protocol["schema"] != "fw-plan-protocol-v1":
        raise ValueError("unsupported mission or protocol schema")

    limits = protocol["limits"]
    if set(limits) != REQUIRED_LIMITS or any(type(x) is not int or x < 0 for x in limits.values()):
        raise ValueError("limits must be a complete set of nonnegative integers")
    for key in ("avl_off_points", "powered_local_iterations_per_check", "max_cg_stations"):
        if not limits[key]:
            raise ValueError(f"{key} must be positive")
    if limits["powered_direct_checks"] != 3 or limits["flow5_bracket_samples"] != 5:
        raise ValueError("protocol requires one powered check and two corrections, and five flow5 bracket samples")
    if limits["recoveries_per_native_invocation"] > 1:
        raise ValueError("at most one recovery per eligible native invocation")
    angles = protocol["vsm_angles_deg"]
    if len(angles) < 3 or any(not _valid_number(a, -91) or a > 90 for a in angles):
        raise ValueError("VSM requires at least three finite angles in [-90, 90]")
    if list(sorted(set(angles))) != angles:
        raise ValueError("VSM angles must be strictly increasing")
    if vsm_work is not None and (tuple(angles) != vsm_work.angles_deg
                                 or limits["vsm_refinements"] != vsm_work.refinements):
        raise ValueError("planner and native VSM protocols disagree")
    resources = protocol["memory_mib_per_task"]
    if set(resources) != set(OPERATIONS) - {"unresolved"} or any(type(x) is not int or x < 1 for x in resources.values()):
        raise ValueError("every executable operation requires a positive memory reservation")

    station_rows = mission["primary"]["placements"]
    placements = _named(station_rows, "placement")
    grid = mission["grid"]
    if not grid or len(grid) != len(set(grid)) or len(grid) > limits["max_cg_stations"]:
        raise ValueError("CG grid must be nonempty, unique and within the station limit")
    cruise_placements = mission["cruise_placements"]
    if not cruise_placements or len(set(cruise_placements)) != len(cruise_placements):
        raise ValueError("cruise placements must be nonempty and unique")
    forward, aft = mission["forward"], mission["aft"]
    _named(mission["variations"], "variation")
    contexts = [mission["primary"], *mission["variations"]]
    for context in contexts:
        context_places = _named(context["placements"], "placement")
        if context_places.keys() != placements.keys():
            raise ValueError("mass and atmosphere contexts must account for every placement")
        atmosphere = context["atmosphere"]
        for key in ("density_kg_m3", "temperature_k", "pressure_pa", "dynamic_viscosity_pa_s"):
            if not _valid_number(atmosphere[key]):
                raise ValueError(f"invalid atmosphere {key}")
        for place in context_places.values():
            if not _valid_number(place["mass_kg"]):
                raise ValueError("invalid placement mass")
            xyz = place["cg_xyz_m"]
            if len(xyz) != 3 or not all(type(x) in (float, int) and isfinite(x) for x in xyz):
                raise ValueError("invalid CG vector")
            if not _valid_number(place["battery_x_m"], float("-inf")):
                raise ValueError("invalid battery station")
    if set([*grid, *cruise_placements, forward, aft]) - placements.keys():
        raise ValueError("unknown placement in mission roster")
    battery_stations = [placements[key]["battery_x_m"] for key in grid]
    if sorted(set(battery_stations)) != battery_stations:
        raise ValueError("grid battery stations must be increasing")
    if type(mission["static"]) is not bool or not isinstance(mission["launch"], list):
        raise ValueError("declare static applicability and supply a launch list")
    launch = _named(mission["launch"], "launch condition")
    cruise, fast, low_speed = (mission[key] for key in ("cruise", "fast", "low_speed"))
    if launch:
        if not _valid_number(mission["climb_path_limit_deg"]) or mission["climb_path_limit_deg"] > 90:
            raise ValueError("invalid climb path limit")
        if not _valid_number(mission["climb_target_m_s"]):
            raise ValueError("invalid climb target")
    pitch = protocol["pitch_settings_deg"]
    if len(pitch) != 3 or not (pitch[0] < pitch[1] == 0 < pitch[2]) or any(not isfinite(x) for x in pitch):
        raise ValueError("roll requires both band edges and nominal pitch")
    helix = protocol["helix_target"]
    if not _valid_number(helix):
        raise ValueError("invalid helix target")

    rows = {}
    shares = []
    reusable = {}
    recovery_candidates = 0

    def condition(point, placement, *, power=None, path=None, extra=None):
        speed = point.get("speed_m_s")
        result = {"speed_m_s": speed if _valid_number(speed, -1) else None, "speed_source": point.get("source"),
                  "power": power, "path_deg": path, "placement": placements[placement],
                  "purpose": point.get("rationale"), "revision": mission["revision"],
                  "atmosphere": mission["primary"]["atmosphere"],
                  "mass_case": mission["primary"]["mass_case"]}
        result.update(extra or {})
        return result

    def add(case_id, op, requirements, dependencies=(), *, physical=None, priority=40,
            schedule="required", eligibility=None, **details):
        nonlocal recovery_candidates
        if case_id in rows or set(dependencies) - rows.keys():
            raise ValueError(f"duplicate case or undeclared parent: {case_id}")
        method, support, outputs = OPERATIONS[op]
        nominal = Work(task_dispatches=1)
        maximum = nominal
        # Each bracket angles batch is one invocation. Each AVL operating
        # point below reserves one invocation, including all internal states.
        # Numerical adapters must expose these states and enforce the caps.
        if op == "off":
            nominal = Work(1, 1, 1)
            cap = limits["avl_off_points"]
            maximum = Work(1, cap, cap)
        elif op == "powered":
            nominal = Work(1, 1, 1, profile_passes=1, propulsion_calculations=1,
                           local_trim_iterations=1)
            cap = limits["powered_direct_checks"]
            maximum = Work(1, cap, cap, profile_passes=cap,
                           propulsion_calculations=cap,
                           powered_corrections=cap - 1,
                           local_trim_iterations=cap * limits["powered_local_iterations_per_check"])
        elif op == "static":
            nominal = maximum = Work(1, propulsion_calculations=1)
        elif op == "roll-direct":
            nominal = Work(1, 1, 1, roll_commands=1)
            cap = 1 + limits["roll_direct_corrections"]
            maximum = Work(1, cap, cap, roll_commands=1, roll_corrections=cap - 1)
        elif op == "vsm":
            nominal = Work(1, len(angles), len(angles), vsm_samples=len(angles))
            cap = len(angles) + limits["vsm_refinements"]
            maximum = Work(1, cap, cap, vsm_samples=cap)
            if vsm_work is not None:
                maximum = Work(1, vsm_work.native_limit, vsm_work.angle_limit,
                               retries=vsm_work.angle_limit * vsm_work.retries_per_angle,
                               vsm_samples=vsm_work.angle_limit)
                details["vsm_dispatch_limits"] = vsm_work.limits()
        elif op == "flow5":
            count = limits["flow5_bracket_samples"] + 1
            nominal = maximum = Work(1, 2, count, flow5_points_selected=1)
        elif op == "variations":
            nominal = maximum = Work(1, profile_passes=1, propulsion_calculations=1)
        if details.get("direct_cg_check"):
            nominal += Work(direct_cg_checks=1)
            maximum += Work(direct_cg_checks=1)
        if op == "unresolved":
            nominal = maximum = Work()
        if schedule == "refinement":
            nominal = Work()
        # This comparator reserves fresh AVL retry attempts only. Retried
        # invocations never create new physical states or repeat coupled work.
        recoverable = (maximum.native_invocations if op in ("off", "powered", "roll-direct") else 0)
        recovery_candidates += recoverable
        retry_cap = min(recoverable * limits["recoveries_per_native_invocation"],
                        limits["request_recoveries"])
        rows[case_id] = {
            "id": case_id, "operation": op, "requirement": requirements,
            "physical_condition": physical or {"revision": mission["revision"]},
            "dependencies": list(dict.fromkeys(dependencies)), "method": method,
            "support_needed": support, "expected_outputs": outputs, "priority": priority,
            "schedule": schedule, "eligibility": eligibility,
            "memory_mib": resources.get(op, 0), "math_threads": int(op != "unresolved"),
            "nominal": asdict(nominal), "maximum_without_recoveries": asdict(maximum),
            "per_case_recovery_max": retry_cap, **details,
        }
        return case_id

    def share(case_id, producer, op, requirements, physical, *, schedule=None):
        shares.append({
            "requested_case_id": case_id, "satisfied_by": producer,
            "placement": physical["placement"]["id"], "physical_condition": physical,
            "operation": op, "requirement": requirements, "schedule": schedule or rows[producer]["schedule"],
        })
        rows[producer]["requirement"] = list(dict.fromkeys([*rows[producer]["requirement"], *requirements]))
        return producer

    def state_key(physical):
        data = {key: value for key, value in physical.items() if key not in ("purpose", "speed_source")}
        data["placement"] = {key: value for key, value in data["placement"].items() if key != "id"}
        return _freeze(data)

    def ready(case_id, point, placement, op, requirements, dependencies, **kwargs):
        if not _valid_number(point.get("speed_m_s")) or not point.get("source"):
            return add(case_id, "unresolved", requirements, dependencies, schedule="gap",
                       physical=condition(point, placement),
                       eligibility="required speed or declaration source missing or invalid")
        physical = condition(point, placement, power=kwargs.pop("power", None),
                             path=kwargs.pop("path", None), extra=kwargs.pop("extra", None))
        if op in ("off", "powered", "roll-estimate", "roll-direct"):
            key = (op, tuple(dict.fromkeys(dependencies)), kwargs.get("schedule", "required"), state_key(physical))
            if producer := reusable.get(key):
                rows[producer]["priority"] = min(rows[producer]["priority"], kwargs.get("priority", 40))
                return share(case_id, producer, op, requirements, physical)
            reusable[key] = case_id
        return add(case_id, op, requirements, dependencies, physical=physical, **kwargs)

    geometry = add("geometry", "geometry", ["W1", "W8", "W9", "W10"], priority=0,
                   physical={"revision": mission["revision"], "installation": mission.get("installation")})
    mass = add("mass", "mass", ["mass and balance"], (geometry,), priority=0)
    base = (geometry, mass)
    if mission["static"]:
        static_point = {"speed_m_s": 0, "source": "static test"}
        add("static", "static", ["W10"], base, priority=5,
            physical=condition(static_point, forward, power="full"))

    cruise_powered = []
    cruise_direct = {}
    if cruise is not None:
        cruise_signatures = {}
        cruise_roster = dict.fromkeys([*cruise_placements, grid[0], grid[-1]])
        signatures = {
            place: _freeze({key: value for key, value in placements[place].items() if key != "id"})
            for place in dict.fromkeys([*cruise_roster, *grid])
        }
        grid_signatures = {signatures[place] for place in grid}
        for index, place in enumerate(cruise_roster):
            signature = signatures[place]
            producer = ready(
                f"cruise.{place}.off", cruise, place, "off", ["W2", "W3", "W4", "W6", "W12"],
                base, priority=10 + index, power="off", path=0,
                direct_cg_check=signature in grid_signatures)
            cruise_direct[place] = producer
            if rows[producer]["schedule"] == "required":
                cruise_signatures[signature] = producer
        for place in cruise_placements:
            cruise_powered.append(ready(
                f"cruise.{place}.powered", cruise, place, "powered", ["W2", "W3", "W4", "endurance"],
                (cruise_direct[place],), priority=23, power="trim", path=0))
        endpoints = (cruise_direct[grid[0]], cruise_direct[grid[-1]])
        for place in grid:
            estimate = ready(f"cg.{place}.estimate", cruise, place, "cg-estimate", ["W2", "W3"],
                             endpoints, power="off", path=0)
            if place in cruise_direct:
                continue
            if producer := cruise_signatures.get(signatures[place]):
                share(f"cg.{place}.direct", producer, "off", ["W2", "W3"],
                      condition(cruise, place, power="off", path=0), schedule="refinement")
            else:
                ready(f"cg.{place}.direct", cruise, place, "off", ["W2", "W3"], (estimate,),
                      power="off", path=0, schedule="refinement", direct_cg_check=True,
                      eligibility="distinct proposal, decision-critical ambiguity or invalidated estimate")

    climb_cases = []
    launch_groups = []
    for index, (name, point) in enumerate(launch.items()):
        prefix = f"launch.{name}"
        off = ready(f"{prefix}.off", point, forward, "off", ["W3", "W4", "W10"], base,
                    priority=16 + index, power="off", path=0)
        level = ready(f"{prefix}.level", point, forward, "powered", ["W3", "W4", "W10"],
                      (off,), priority=24, power="trim", path=0)
        full = ready(f"{prefix}.full-path", point, forward, "powered", ["W3", "W4", "W10"],
                     base, priority=12 + index, power="full", path=mission["climb_path_limit_deg"],
                     extra={"axial_mode": "excess at held path"})
        climb = ready(f"{prefix}.steady", point, forward, "powered", ["W3", "W4", "W10"],
                      (full,), priority=25, power="trim or full", path=None,
                      extra={"path_limit_deg": mission["climb_path_limit_deg"],
                             "climb_target_m_s": mission["climb_target_m_s"]},
                      eligibility="use full-path response where supported, preserve separate axial gap")
        climb_cases.append(climb)
        trims = (off, level, full, climb)
        launch_groups.append((prefix, point, trims))

    fast_cases = []
    if fast is not None:
        off = ready("fast.off", fast, aft, "off", ["W3", "W4"], base, priority=20, power="off", path=0)
        powered = ready("fast.powered", fast, aft, "powered", ["W3", "W4"], (off,), priority=26,
                        power="trim", path=0)
        fast_cases = [off, powered]
    control_sources = [*cruise_direct.values(), *cruise_powered, *fast_cases]
    for _, _, trims in launch_groups:
        control_sources.extend(trims)
    refinements = [row["id"] for row in rows.values()
                   if row.get("direct_cg_check") and row["schedule"] == "refinement"]
    if control_sources:
        common = add("controls.common-travel", "control-travel", ["W3", "W4"], [*control_sources, *refinements],
                     physical={"signed_stops_deg": mission.get("signed_control_stops_deg"),
                               "pitch_offsets_deg": pitch}, priority=35,
                     eligibility="update provisional travel as trims or gaps arrive; final coverage waits for each dependency's terminal outcome",
                     skippable_dependencies=refinements,
                     skipped_dependency_outcome="settled without dispatch when refinement is ineligible")
    for prefix, point, trims in launch_groups:
        estimates = [
            ready(f"{prefix}.{mode}.roll-estimate", point, forward, "roll-estimate", ["W4", "W5"],
                  (trim,), extra={"pitch_offsets_deg": pitch, "helix_targets": [-helix, helix]})
            for mode, trim in zip(("off", "level", "full-path", "steady"), trims, strict=True)
        ]
        initial_rolls = []
        for selection in range(1 + limits["roll_reselection_per_speed"]):
            for setting, offset in enumerate(pitch):
                for sign in (-1, 1):
                    parents = [*estimates, common, *initial_rolls] if selection else estimates
                    case = ready(f"{prefix}.roll.{selection}.{setting}.{sign:+d}", point, forward,
                                 "roll-direct", ["W4", "W5"], parents,
                                 schedule="refinement" if selection else "conditional",
                                 extra={"pitch_offset_deg": offset, "helix": sign * helix,
                                        "trim_candidates": trims, "selection": selection},
                                 eligibility="supported limiting trim; reselect only if a later travel limit displaces it")
                    if not selection:
                        initial_rolls.append(case)

    if low_speed is not None:
        ready("low-speed.vsm", low_speed, forward, "vsm", ["low-speed diagnostic"], base,
              priority=19, power="off", extra={"angles_deg": angles, "controls_deg": "neutral",
                                               "geometry": "bare", "start": "fresh increasing sweep"})
        ready("low-speed.controllability", low_speed, forward, "variations", ["low-speed controllability"],
              [trim for _, point, trims in launch_groups
               if point.get("speed_m_s") == low_speed.get("speed_m_s") for trim in trims] or base,
              priority=35,
              extra={"rule": "report supported compatible trims at declared speed or explicit gap"})

    for phase, candidates, selection in (
        ("cruise", cruise_powered, "highest electrical demand in W"),
        ("climb", climb_cases, "smallest signed climb-rate margin in m/s"),
    ):
        if candidates:
            if all(rows[key]["schedule"] == "gap" for key in candidates):
                add(f"flow5.{phase}", "unresolved", ["induced drag diagnostic"], candidates,
                    priority=50, schedule="gap", eligibility="phase declared with no valid speed")
                continue
            add(f"flow5.{phase}", "flow5", ["induced drag diagnostic"], candidates,
                physical={"bind_to_selected_case": list(dict.fromkeys(candidates)), "selection_metric": selection,
                          "tie_break": "declared candidate order"},
                priority=50, schedule="conditional",
                eligibility="phase settled, select supported directly verified state; no replacement work",
                bracket_samples=limits["flow5_bracket_samples"], direct_matches=1)

    variation_operations = {"off", "powered", "static", "cg-estimate"}
    logical_variation_sources = [
        (row["id"], row["id"], row["physical_condition"], row["requirement"])
        for row in rows.values()
        if row["operation"] in variation_operations and row["schedule"] != "refinement"
    ]
    logical_variation_sources.extend(
        (alias["requested_case_id"], alias["satisfied_by"], alias["physical_condition"], alias["requirement"])
        for alias in shares
        if alias["operation"] in variation_operations and alias["schedule"] != "refinement"
    )
    for variation in mission["variations"]:
        variant_placements = {row["id"]: row for row in variation["placements"]}
        variant_states = {}
        for requested, producer, original, requirements in logical_variation_sources:
            physical = dict(original)
            physical["placement"] = variant_placements[original["placement"]["id"]]
            physical["mass_case"] = variation["mass_case"]
            physical["atmosphere"] = variation["atmosphere"]
            case_id = f"variation.{variation['id']}.{requested}"
            key = (producer, state_key(physical))
            if alias_producer := variant_states.get(key):
                share(case_id, alias_producer, "variations", requirements, physical)
                continue
            variant_states[key] = add(
                case_id, "variations", requirements, (producer,), physical=physical, priority=45,
                eligibility="assess compatibility and recompute; missing direct evidence remains open")

    for requirement, reason in (
        ("W7", "qualified physical stall evidence remains open"),
        ("P1", "depends on W7 and full eligibility"),
        ("W9", "actual motor and disc installation requires final CAD with 15 mm post-cut disc clearance"),
        ("W10", "actual release and transition remain open"),
    ):
        add(f"open.{requirement}", "unresolved", [requirement], schedule="gap", eligibility=reason)
    add("assessment", "assessment", ["routine coverage"], tuple(rows), priority=60)

    mandatory = Work()
    nominal = Work()
    maximum = Work()
    by_operation = {}
    for row in rows.values():
        row_nominal = Work(**row["nominal"])
        nominal += row_nominal
        if row["schedule"] == "required":
            mandatory += row_nominal
        maximum += Work(**row["maximum_without_recoveries"])
        group = by_operation.setdefault(row["operation"], {"requested_cases": 0, "refinement_slots": 0})
        group["requested_cases" if row["schedule"] != "refinement" else "refinement_slots"] += 1
    recovery_max = min(recovery_candidates * limits["recoveries_per_native_invocation"],
                       limits["request_recoveries"])
    maximum += Work(native_invocations=recovery_max, native_operating_points=recovery_max,
                    retries=recovery_max)
    if any(getattr(maximum, field.name) < getattr(nominal, field.name) for field in fields(Work)):
        raise ValueError("required workload exceeds request allowance")
    if maximum.direct_cg_checks > len(grid) or maximum.flow5_points_selected > 2:
        raise ValueError("CG or flow5 reservation exceeds the declared roster")
    jobs = sorted((row["memory_mib"] for row in rows.values()), reverse=True)
    cannot_fit = [row["id"] for row in rows.values() if row["memory_mib"] > memory_mib]
    if cannot_fit:
        raise ValueError(f"required reservation cannot fit alone: {', '.join(cannot_fit)}")
    result = {
        "schema": "fw-dry-run-v2" if vsm_work is not None else "fw-dry-run-v1",
        "mission_id": mission["id"], "revision": mission["revision"],
        "protocol_id": protocol["id"], "limits": limits, "rows": list(rows.values()),
        "tolerances": protocol["tolerances"],
        "shared_cases": shares,
        "required_cases": sum(alias["schedule"] != "refinement" for alias in shares)
                          + sum(group["requested_cases"] for group in by_operation.values()),
        "by_operation": by_operation, "mandatory_work": asdict(mandatory), "nominal_work": asdict(nominal),
        "request_maximum": asdict(maximum),
        "resources": {"workers": workers, "memory_budget_mib": memory_mib,
                      "maximum_concurrent_memory_mib": min(sum(jobs[:workers]), memory_mib),
                      "math_threads_per_task": 1},
    }
    if vsm_work is not None:
        result["request_vsm_limits"] = rows.get("low-speed.vsm", {}).get("vsm_dispatch_limits")
    return result
