"""Bound roster and direct state evidence for the M3 integration reference."""

from collections import Counter
from hashlib import sha256
import json
from math import isclose
from time import perf_counter

from .fw_results_observation import observation_summary
from . import fw_successor_derivatives as lateral
from .fw_successor_mission_roll import ROLL_CALL_LIMIT, coefficients, solve_roll
from .fw_successor_roster import _finite, build_roster
from .fw_successor_stability import summarize_cruise_stability
from .mvp_fw_checks import full_roll_travel, mixing_travel_check, pitch_trim_check, static_margin_check
from .mvp_fw_lateral import lateral_directional, lateral_modes
from .mvp_fw_screen import _normalized_margin


LEVELS = ("low", "expected", "high")


def fingerprint(data):
    return sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _observation_hashes(state):
    return dict(full=fingerprint(state), summary=fingerprint(observation_summary(state)))


def _bound_observation(record):
    actual = _observation_hashes(record["state"])
    expected = record.get("observation_hashes")
    if expected is None or actual["summary"] != expected["summary"]:
        return None
    if actual["full"] != actual["summary"] and actual["full"] != expected["full"]:
        return None
    return expected["full"]


def full_day_guard(contexts, samples, run_id):
    """Assess same-run supported W7 prerequisites independently of fixed-speed work."""
    guards = {}
    for context in contexts:
        day = context["atmosphere"]["day"]
        days = guards.setdefault(day, {})
        level = context["mass_case"]
        if level in days:
            raise ValueError("Duplicate stall context for day and mass case")
        sample = samples.get(context["id"], {})
        valid = (run_id is not None and sample.get("run_id") == run_id
                 and sample.get("context") == context["id"] and sample.get("status") == "supported"
                 and _finite(sample.get("stall_speed_m_s"), positive=True))
        days[level] = dict(status="supported" if valid else "unresolved",
                           sample=sample or None, context=context["id"])
    return {day: dict(status="supported" if all(
        levels.get(level, {}).get("status") == "supported" for level in LEVELS) else "unresolved",
                      levels=levels, required_levels=list(LEVELS)) for day, levels in guards.items()}


def _check(check):
    if not check.get("evidence_resolved"):
        return dict(check, assessment="unresolved")
    return dict(check, assessment={"pass": "pass", "open": "marginal", "fail": "fail"}[check["status"]])


def _unknown(reason):
    return dict(assessment="unresolved", reason=reason, evidence_resolved=False)


def _assess(row, state, quantities, travel, evaluator, inertia, derivatives=None):
    phase = row["phase"]
    mode = row["mode"]
    if phase == "static":
        floor = quantities.get("hand_launch_screen", {}).get("thrust_to_weight_min")
        ratio = state.get("thrust_to_weight")
        return {"static": _margin(ratio, floor, state.get("status"), "ratio")}
    pitch = {"deflection_deg": state.get("elevator_deg")}
    pitch_limits = quantities.get("pitch_trim_throw", {})
    aero_supported = state.get("aero_status", state.get("status")) == "supported"
    output = {}
    if not aero_supported:
        output["W3"] = _unknown("Direct normal force and pitch equilibrium unavailable")
    elif not travel or not {"pitch_trim_band", "trim_throw_max"} <= pitch_limits.keys():
        output["W3"] = _unknown("Signed stops or declared pitch limits unavailable")
    else:
        output["W3"] = _check(pitch_trim_check(pitch, pitch_limits, travel, avl_authoritative=True))
        output["W3"]["conditional"] = state.get("status") != "supported"
    if phase in ("cruise", "grid"):
        values = coefficients(state)
        cla = values.get("CLa")
        cma = values.get("Cma")
        limits = quantities.get("static_margin_window", {})
        if not aero_supported or not _finite(cla, positive=True) or not _finite(cma):
            output["W2"] = _unknown("Held-trim lift and pitching derivative evidence unavailable")
        elif not {"static_margin_min", "static_margin_max", "static_margin_band"} <= limits.keys():
            output["W2"] = _unknown("Declared static margin limits unavailable")
        else:
            output["W2"] = _check(static_margin_check({"static_margin": -cma/cla}, limits, avl_authoritative=True))
            output["W2"]["conditional"] = state.get("status") != "supported"
    if phase == "cruise":
        output.update(_cruise_stability(row, state, quantities, evaluator, inertia, derivatives))
        if mode == "level":
            energy = getattr(getattr(evaluator, "power", None), "reserve_energy_wh", None)
            watts = (state.get("power") or {}).get("chemical_power_w")
            duration = 3600*energy/watts if _finite(energy, positive=True) and _finite(watts, positive=True) else None
            floor = quantities.get("cruise_endurance", {}).get("cruise_duration_min")
            output["W11"] = _margin(duration, floor, state.get("status"), "s") | {
                "reserve_energy_wh": energy, "chemical_power_w": watts,
            }
    if phase == "launch" and mode == "steady":
        output["climb"] = _margin(state.get("climb_rate_m_s"), row["condition"]["climb_target_m_s"],
                                  state.get("status"), "m/s")
    return output


def _margin(value, floor, support, units):
    if support != "supported" or not _finite(value) or not _finite(floor):
        return _unknown("Supported value or mission threshold unavailable")
    margin = value-floor
    return dict(assessment="pass" if margin >= 0 else "fail", value=value,
                threshold=floor, margin=margin, units=units, evidence_resolved=True)


def _cruise_stability(row, state, quantities, evaluator, inertia, derivatives=None, *, raw_diagnostic=False):
    """Read the fixed-trim evidence without evaluating any further aerodynamic states."""
    if derivatives is None and not raw_diagnostic:
        derivatives = row.get("profile_derivatives")
    corrected = not raw_diagnostic and (
        derivatives is not None or "profile_derivatives" in getattr(evaluator, "mission_bindings", {})
        or (state.get("profile") or {}).get("schema") == "fw-successor-profile-v2")
    values = (derivatives or {}).get("combined", {}) if corrected else coefficients(state)
    results = {}
    direction = quantities.get("lateral_directional", {})
    dynamics = quantities.get("lateral_modes", {})
    condition = row["condition"]
    dimensions = state.get("avl", {}).get("reference", {}).get("dimensions", {})
    tensor = None
    if inertia is not None:
        tensor = inertia(condition)
    elif hasattr(evaluator, "mass_at"):
        try:
            mass = evaluator.mass_at(condition["placement"], level=condition["mass_case"])
        except ValueError:
            mass = None
        if (mass and not mass.missing and mass.cg_xyz_m is not None and mass.mass_kg is not None
                and isclose(mass.mass_kg, condition["mass_kg"], rel_tol=1e-8, abs_tol=1e-9)
                and all(isclose(actual, bound, rel_tol=1e-8, abs_tol=1e-9)
                        for actual, bound in zip(mass.cg_xyz_m, condition["cg_xyz_m"], strict=True))):
            tensor = mass.inertia_kg_m2
    if state.get("aero_status", state.get("status")) != "supported":
        return {name: _unknown("Supported direct cruise state unavailable") for name in ("W6", "W12")}
    if corrected and not derivatives:
        return {name: _unknown("Supported corrected trim and profile derivative evidence required")
                for name in ("W6", "W12")}

    def verdict(result):
        passed, reason, values = result
        if corrected:
            values = dict(values, solver=lateral.METHOD)
            if reason.startswith("AVL "):
                reason = lateral.METHOD + reason[3:]
        assessment = ("pass" if passed is True else "fail" if passed is False else
                      "marginal" if values.get("expected_status") or values.get("expected") else "unresolved")
        return dict(assessment=assessment, reason=reason, evidence=values,
                    conditional=state.get("status") != "supported")

    if corrected and not {"Clb", "Cnb"} <= values.keys():
        results["W6"] = _unknown("CG-referenced ST and both profile sideslip observations required")
    elif {"cn_beta_min", "avl_band"} <= direction.keys():
        results["W6"] = verdict(lateral_directional(values, cnb_min=direction["cn_beta_min"],
                                                   band=direction["avl_band"]))
    else:
        results["W6"] = _unknown("Directional stability limits unavailable")
    if corrected and (not derivatives or derivatives["missing"]):
        results["W12"] = _unknown("CG-referenced ST and complete profile sideslip and rate pairs required")
    elif tensor is not None and {"dutch_roll_damping_min", "spiral_time_to_double_min", "avl_band"} <= dynamics.keys():
        results["W12"] = verdict(lateral_modes(
            dict(values, alpha=state.get("alpha_deg")), speed=condition["speed_m_s"],
            density=condition["atmosphere"]["density_kg_m3"], mass=condition["mass_kg"], inertia=tensor,
            area=dimensions.get("area_m2"), chord=dimensions.get("chord_m"), span=dimensions.get("span_m"),
            dutch_damping_min=dynamics["dutch_roll_damping_min"],
            spiral_time_to_double_min=dynamics["spiral_time_to_double_min"], band=dynamics["avl_band"],
            frequency_reference=dynamics.get("dutch_roll_frequency_reference", .4),
            damping_rate_reference=dynamics.get("dutch_roll_damped_frequency_reference", .15),
            roll_time_reference=dynamics.get("roll_time_constant_reference", 1.4)))
    else:
        results["W12"] = _unknown("Matched workbook inertia or lateral dynamics limits unavailable")
    if derivatives is not None:
        for check in results.values():
            check.update(method=lateral.METHOD, profile_derivatives_sha256=fingerprint(derivatives))
    return results


def _travel(mission):
    stops = mission.get("signed_control_stops_deg", {})
    if any(not isinstance(stops.get(side), (list, tuple)) or len(stops[side]) != 2
           or not all(map(_finite, stops[side])) or stops[side][0] > stops[side][1]
           for side in ("left", "right")):
        return None
    return {f"elevon_{side}": dict(zip(("min", "max"), stops[side], strict=True))
            for side in ("left", "right")}


def _stall_eligibility(condition, day_guards):
    entry = day_guards.get(condition["day"], {}).get("levels", {}).get(condition["mass_case"], {})
    speed = condition["speed_m_s"]
    if entry.get("status") != "supported" or not _finite(speed, positive=True):
        return {"status": "unresolved"}
    stall = entry["sample"]["stall_speed_m_s"]
    return dict(status="eligible" if speed > stall else "below_or_at_stall",
                margin_m_s=speed-stall, stall_speed_m_s=stall)


def _common(roster, records, quantities, travel, day_guards):
    band = quantities.get("pitch_trim_throw", {}).get("pitch_trim_band")
    nominal = [row for row in roster if row["w4_nominal"]]
    launch_refs = [row for row in roster if row["phase"] == "launch" and row["primary"]]
    usable = {}
    governing = {}
    for row in [*nominal, *launch_refs]:
        state = records.get(row["id"], {}).get("state", {})
        pitch = state.get("elevator_deg")
        if (_finite(pitch) and travel and _finite(band)
                and state.get("aero_status", state.get("status")) == "supported"):
            usable[row["id"]] = full_roll_travel({"deflection_deg": pitch}, travel, band)
            governing[row["id"]] = min(
                ((surface, edge, pitch-band-limits["min"] if edge == "low" else limits["max"]-pitch-band)
                 for surface, limits in travel.items() for edge in ("low", "high")), key=lambda entry: entry[2])
    missing = [row["id"] for row in nominal if row["id"] not in usable
               or records[row["id"]]["state"].get("status") != "supported"]
    blocked_days = sorted({row["condition"]["day"] for row in nominal
                           if day_guards.get(row["condition"]["day"], {}).get("status") != "supported"})
    ineligible = {row["id"]: eligibility for row in nominal
                  if (eligibility := _stall_eligibility(row["condition"], day_guards))["status"] != "eligible"}
    resolved = bool(nominal) and not (missing or blocked_days or ineligible)
    nominal_travel = {key: usable[key] for key in (row["id"] for row in nominal) if key in usable}
    candidate = nominal_travel if resolved else usable
    key = min(candidate, key=candidate.get) if candidate else None
    cap = max(0., candidate[key]) if key else None
    mixing = {}
    for row in nominal:
        case_id = row["id"]
        if case_id in usable and cap is not None:
            pitch = records[case_id]["state"]["elevator_deg"]
            mixing[case_id] = _check(mixing_travel_check({"deflection_deg": pitch}, travel, band, cap,
                                                       avl_authoritative=True)) | {"conditional": not resolved}
    assessment = "unresolved"
    if resolved:
        labels = {row["assessment"] for row in mixing.values()}
        assessment = next(label for label in ("fail", "unresolved", "marginal", "pass") if label in labels)
    return dict(assessment=assessment, common_roll_deg=cap if resolved else None,
                diagnostic_roll_deg=cap, governing_case=key,
                governing_surface=governing[key][0] if key else None,
                governing_edge=governing[key][1] if key else None, missing_cases=missing,
                blocked_days=blocked_days, stall_ineligible_cases=ineligible, local_travel_deg=usable, mixing=mixing,
                scope="expected installed nominal roster" if resolved else "direct aerodynamic diagnostic")


def _grid(roster, records, day_guards):
    rows = [row for row in roster if row["phase"] == "grid"]
    if not rows:
        return dict(status="inapplicable", cases=[])
    cases = {}
    for row in rows:
        checks = records.get(row["id"], {}).get("checks", {})
        labels = {checks.get(key, {}).get("assessment") for key in ("W2", "W3")}
        cases[row["id"]] = ("fail" if "fail" in labels else
                            "unresolved" if labels & {None, "unresolved"} else
                            "pass" if labels == {"pass"} else "marginal")
    sample = day_guards.get(rows[0]["condition"]["day"], {}).get("levels", {}).get("expected", {})
    stall = (sample.get("sample") or {}).get("stall_speed_m_s")
    cruise = rows[0]["condition"]["speed_m_s"]
    guard = "unavailable"
    if sample.get("status") == "supported" and _finite(cruise, positive=True):
        guard = "valid" if cruise > stall else "invalid"
    complete = all(row["id"] in records for row in rows)
    survivors = [row for row in rows if cases[row["id"]] == "pass"]
    def headroom(row):
        checks = records[row["id"]]["checks"]
        scores = [_normalized_margin(checks[key]) for key in ("W2", "W3")]
        finite_scores = [value for value in scores if value is not None]
        return min(finite_scores) if finite_scores else 0.

    ranked = sorted(survivors, key=lambda row: (-headroom(row), row["condition"]["cg_xyz_m"][0]))
    choice = ranked[0]["condition"]["cg_xyz_m"][0] if ranked and complete else None
    status = "inconclusive"
    if guard == "valid" and complete:
        if choice is not None:
            status = "candidate"
        elif all(value == "fail" for value in cases.values()):
            status = "grid_blocked"
    return dict(status=status, complete=complete, guard=guard, cases=cases,
                counts=dict(Counter(cases.values())), conditional_station_m=choice if guard == "unavailable" else None,
                proposed_station_m=choice if status == "candidate" else None)


def _report(mission, roster, records, quantities, guards, *, routine=False):
    common = _common(roster, records, quantities, _travel(mission), guards)
    roll = [row for row in roster if row["phase"] == "roll"]
    roll_results = [records.get(row["id"], {}).get("state", {}) for row in roll]
    roll_labels = {state.get("assessment", "unresolved") for state in roll_results}
    reported_roll = [(row["id"], sample["travel_margin_deg"]) for row, sample in zip(roll, roll_results, strict=True)
                     if _finite(sample.get("travel_margin_deg"))]
    governing_roll = min(reported_roll, key=lambda item: item[1]) if reported_roll else None
    signed_governors = _signed_roll_governors(roll, records) if routine else None
    roll_ok = common["assessment"] in ("pass", "marginal", "fail") and "unresolved" not in roll_labels
    # The M3 matrix covers the primary launch set only. A scoped local verdict
    # never closes the aircraft's complete W5 authority requirement.
    local_roll = ("fail" if "fail" in roll_labels else "pass") if roll and roll_ok else "unresolved"
    if routine and "fail" in roll_labels:
        local_roll = "fail"
    launch_changes = {}
    launch_speed = {}
    if mission["launch"]:
        maximum = quantities.get("hand_launch_screen", {}).get("launch_speed_max")
        for day, guard in guards.items():
            for level, evidence in guard["levels"].items():
                row = _unknown("Qualified same-run W7 or launch-speed ceiling unavailable")
                if evidence["status"] == "supported" and _finite(maximum, positive=True):
                    stall = evidence["sample"]["stall_speed_m_s"]
                    derived = 1.2 * stall
                    margin = maximum-derived
                    observation = "pass" if margin >= 0 else "fail"
                    day_supported = guard["status"] == "supported"
                    row = dict(assessment=observation if day_supported else "unresolved",
                               evidence_resolved=day_supported, conditional=not day_supported,
                               conditional_assessment=None if day_supported else observation,
                               stall_speed_m_s=stall, launch_speed_m_s=derived,
                               maximum_m_s=maximum, margin_m_s=margin)
                    if not day_supported:
                        row["reason"] = "Same-day low, expected and high W7 evidence is required"
                launch_speed[evidence["context"]] = dict(row, day=day, mass_case=level)
    for row in roster:
        if row["phase"] == "launch" and row["mode"] == "full":
            full = records.get(row["id"], {}).get("state", {}).get("elevator_deg")
            off = records.get(row["seed"], {}).get("state", {}).get("elevator_deg")
            launch_changes[row["id"]] = full-off if _finite(full) and _finite(off) else None
    def required_checks(check, cases):
        assessments = {}
        losses = []
        for row in cases:
            case_id = row["id"]
            view = records.get(case_id, {}).get("checks", {}).get(check, {})
            assessments[case_id] = ("unresolved" if view.get("conditional")
                                    else view.get("assessment", "unresolved"))
            if _finite(view.get("worst_margin")):
                losses.append((case_id, view["worst_margin"]))
        if not assessments:
            return dict(assessment="inapplicable", cases={})
        tags = set(assessments.values())
        verdict = next(label for label in ("unresolved", "fail", "marginal", "pass") if label in tags)
        return dict(assessment=verdict, cases=assessments,
                    governing_case=min(losses, key=lambda item: item[1])[0] if losses else None)

    w3 = required_checks("W3", [row for row in roster if row["w4_nominal"]])
    w2 = required_checks("W2", [row for row in roster if row["w4_nominal"] and row["phase"] == "cruise"])
    cruise_stability = summarize_cruise_stability(
        dict(row, checks=records.get(row["id"], {}).get("checks", {})) for row in roster
    )
    return dict(
        evidence_level="direct development reference", cruise_stability=cruise_stability,
        installation=mission.get("installation"), requirements={
            "W2": w2, "W3": w3, "W4": common, "W5": dict(assessment="unresolved" if roll else "inapplicable",
                                      primary_matrix_assessment=local_roll, tested_settings=len([
                                          state for state in roll_results if state.get("attempts")]),
                                      requested_settings=len(roll), governing_direct_setting=governing_roll,
                                      coverage="Primary launch roster only" if roll else "Airborne launch omitted",
                                      **({"signed_governors": signed_governors} if signed_governors is not None else {})),
            "W7": _unknown("Physical stall and minimum controllable speed remain open"),
            "P1": _unknown("W7 and eligibility remain open"),
            "W9": _unknown("Final CAD installation and disc clearance remain open"),
            "W10": (_unknown("Hand launch release and designer approval remain open")
                    if mission["static"] or mission["launch"] else {"assessment": "inapplicable"}),
        },
        day_guards=guards, grid=_grid(roster, records, guards), launch_throttle_pitch_change_deg=launch_changes,
        launch_speed_criterion=launch_speed,
        throttle_change_gaps=[row["id"] for row in roster if row["w4_nominal"]
                              and row["phase"] in ("cruise", "fast") and row["mode"] == "off"],
        model_limits=[
            "Full section profile coverage is required for total drag and powered equilibrium.",
            "The M2 clean MH45 replay met the 15% drag target at six of ten cruise conditions. "
            "All four misses underpredicted matched section drag. Their error is specific to those conditions.",
            "Bare neutral VSM local and global support does not establish installed stall or dynamic release.",
        ],
    )


def _signed_roll_governors(rows, records):
    groups = {}
    for row in rows:
        condition = row["condition"]
        key = condition["speed_m_s"], row["sign"]
        groups.setdefault(key, []).append(row)
    output = []
    for (speed, sign), candidates in groups.items():
        direct = []
        unavailable = []
        for row in candidates:
            case = records.get(row["id"], {})
            state = case.get("state", {})
            margin = state.get("travel_margin_deg")
            if (case.get("execution") == "dispatched" and state.get("assessment") in ("pass", "marginal", "fail")
                    and _finite(margin)):
                direct.append(dict(case_id=row["id"], parent=row["parent"], pitch_setting=row["edge"],
                                   margin_deg=margin, assessment=state["assessment"]))
            else:
                unavailable.append(row["id"])
        direct.sort(key=lambda case: (case["margin_deg"], case["case_id"]))
        minimum = direct[0]["margin_deg"] if direct else None
        output.append(dict(speed_m_s=speed, sign=sign, scope="all declared primary launch roles and pitch settings",
                           coverage="complete" if not unavailable else "partial" if direct else "unresolved",
                           governing=direct[0] if direct else None,
                           ties=[case for case in direct if case["margin_deg"] == minimum],
                           unavailable_case_ids=unavailable))
    return output


def _phase_totals(records):
    phases = {}
    for row in records.values():
        phase = phases.setdefault(row["phase"], dict(cases=0, dispatched=0, reused=0,
                                                     unresolved=0, elapsed_case_s=0., counts={}))
        phase["cases"] += 1
        phase["dispatched"] += row["execution"] == "dispatched"
        phase["reused"] += row["execution"] == "reused"
        phase["unresolved"] += row["state"].get("status") != "supported"
        phase["elapsed_case_s"] += row["elapsed_s"]
        for key, value in row["counts"].items():
            phase["counts"][key] = phase["counts"].get(key, 0) + value
    return phases


def _native_counts(state):
    return dict(state.get("counts", {}))


def _state_key(row, *, routine=False):
    if routine:
        from .fw_successor_roster import ready_off_signature

        return ready_off_signature(row) if not row["dispatch_gap"] and row["mode"] == "off" else (row["id"],)
    condition = row["condition"]
    fields = ("atmosphere", "mass_kg", "mass_case", "speed_m_s", "cg_xyz_m", "climb_path_limit_deg")
    extra = ("native_reference_xyz_m", "auxiliary_power_w", "segment_duration_s", "open_circuit_v")
    return fingerprint(dict(mode=row["mode"], condition={key: condition[key] for key in fields},
                            overrides={key: condition[key] for key in extra if key in condition}))


def _needs_derivatives(row, state, policy):
    # A normal/pitch equilibrium verified at maximum available thrust can
    # support conditional diagnostics only. Never use a failed trim iterate.
    return (policy is not None and row["phase"] == "cruise"
            and (state.get("status") == "supported" or state.get("insufficient_thrust"))
            and (state.get("profile") or {}).get("status") == "complete"
            and state.get("aero_status", state.get("status")) == "supported")


def _derivative_cache(records, identity, policy, *, merging=False):
    """Validate separate evidence without changing the shared trim's observation hash."""
    cache = {}
    for key, row in records.items():
        evidence = row.get("profile_derivatives")
        if not _needs_derivatives(row, row["state"], policy):
            if evidence is not None:
                raise ValueError(f"Unexpected profile derivative evidence: {key}")
            continue
        bound = lateral.binding(identity, row["observation_hashes"]["full"], row["condition"], policy)
        if not evidence or evidence.get("binding") != bound:
            raise ValueError(f"Profile derivative evidence has absent or stale bindings: {key}")
        digest = fingerprint(evidence)
        if any(row["checks"].get(name, {}).get("profile_derivatives_sha256") != digest
               for name in ("W6", "W12")):
            raise ValueError(f"Profile derivative evidence does not match its digest: {key}")
        lateral.validate_tables(evidence, row["state"])
        if merging and records.get(evidence["producer"], {}).get("profile_derivatives") != evidence:
            raise ValueError(f"Profile derivative evidence has a different or absent source: {key}")
        cache[fingerprint(bound)] = evidence
    return cache


def _validate_case_declarations(cases, records, evidence):
    if records.keys() - cases.keys():
        raise ValueError(f"{evidence} contains undeclared cases")
    for key, record in records.items():
        if any(name not in record or record[name] != value for name, value in cases[key].items()):
            raise ValueError(f"{evidence} case declarations differ for {key}")


def run_mission(mission, evaluator, *, scope=None, prior=None, quantities=None, inertia=None,
                day_stall=None, run_id=None, bindings=None, observe=None, reduction=None, roster=None,
                routine=False, force_direct=False):
    """Run the direct roster or an explicitly scoped batch with earlier parent evidence."""
    start = perf_counter()
    roster = build_roster(mission) if roster is None else roster
    cases = {row["id"]: row for row in roster}
    selected = cases.keys() if scope is None else set(scope)
    if unknown := selected - cases.keys():
        raise ValueError(f"Unknown mission case IDs: {sorted(unknown)}")
    quantities = quantities if quantities is not None else getattr(evaluator, "quantities", {})
    day_stall = day_stall or {}
    prepared = getattr(evaluator, "prepared", None)
    evaluator_bindings = getattr(evaluator, "mission_bindings", None)
    if evaluator_bindings is None and prepared is not None:
        evaluator_bindings = {
            "prepared": prepared.bindings,
            "mesh_chords": getattr(evaluator.session, "chords", None),
            "profile_window": getattr(evaluator, "profile_window", None),
            "legacy_hinge": getattr(evaluator, "legacy_hinge", None),
        }
    if evaluator_bindings is not None:
        if bindings is not None and fingerprint(bindings) != fingerprint(evaluator_bindings):
            raise ValueError("Explicit mission bindings disagree with the evaluator's bindings")
        bindings = evaluator_bindings
    if bindings is None:
        bindings = {"evaluator": f"{type(evaluator).__module__}.{type(evaluator).__qualname__}"}
    if prepared is not None:
        inputs = prepared.bindings["input_hashes"]
        for declaration, bound in (("workbook", "workbook.xlsx"), ("candidate_manifest", "candidate.json")):
            source = mission.get("source_hashes", {}).get(declaration)
            if source is not None and source != inputs.get(bound):
                raise ValueError(f"Direct mission {declaration} disagrees with bound input")
        if prepared.bindings["revision"] != mission["revision"]:
            raise ValueError("Direct mission and bound geometry revisions disagree")
    identity_data = dict(mission=fingerprint(mission), solver=bindings, quantities=quantities,
                         day_stall=day_stall, run_id=run_id)
    switches = reduction.switches if reduction is not None else frozenset()
    if reduction is not None and (
        reduction.mission_sha256 != identity_data["mission"]
        or reduction.prior_identity != (prior["identity"] if prior is not None else None)
    ):
        raise ValueError("Mission reduction and its prior bindings disagree with this request")
    if switches:
        identity_data["reduction"] = {"switches": sorted(switches)}
        if reduction.previous_roll_common_deg is not None:
            identity_data["reduction"]["previous_roll_common_deg"] = reduction.previous_roll_common_deg
    identity = fingerprint(identity_data)
    if prior is not None and (prior.get("identity") != identity
                              or fingerprint(prior.get("identity_data")) != identity):
        raise ValueError("Prior mission evidence has incompatible bindings")
    previous = {} if prior is None else prior["records"]
    _validate_case_declarations(cases, previous, "Prior mission evidence")
    for key, record in previous.items():
        if _bound_observation(record) is None:
            raise ValueError(f"Prior mission observation evidence does not match its digest: {key}")
    if selected & previous.keys():
        raise ValueError("Scoped mission dispatch duplicates prior results")
    policy = bindings.get("profile_derivatives")
    derivative_cache = _derivative_cache(previous, identity, policy)
    contexts = [mission["primary"], *mission.get("variations", ())]
    guards = full_day_guard(contexts, day_stall, run_id)
    travel = _travel(mission)
    band = quantities.get("pitch_trim_throw", {}).get("pitch_trim_band")
    helix = quantities.get("helix_angle", {}).get("wingtip_helix_min")
    records = {}
    all_records = dict(previous)
    cache = {_state_key(row, routine=routine): key for key, row in previous.items()
             if row["phase"] != "roll" and row["execution"] == "dispatched"}
    common = None
    roll_estimates, roll_direct = {}, {}
    experiment = bindings.get("optional_policy") or {}
    delivered_thrust = False
    if experiment:
        from .fw_successor_optional import DELIVERED_THRUST_METHOD

        delivered_thrust = experiment.get("direct_powered_method") == DELIVERED_THRUST_METHOD

    def dispatch_rows():
        pending = [row for row in roster if row["id"] in selected and row["phase"] == "grid"]
        for row in roster:
            if row["id"] not in selected:
                continue
            if row["phase"] != "grid" or "grid" not in switches:
                yield row
                continue
            from .fw_successor_reduction_grid import select_grid_row

            while pending:
                next_row = select_grid_row(pending, roster, all_records, evaluator, quantities, travel, guards)
                pending.remove(next_row)
                yield next_row

    def with_derivatives(record, before, evidence):
        checks = _assess(record, record["state"], quantities, travel, evaluator, inertia, evidence)
        if record["stall_eligibility"]["status"] == "below_or_at_stall":
            checks = {check: dict(value, conditional=True) for check, value in checks.items()}
        counts = record["counts"].copy()
        if evidence["producer"] == record["id"]:
            counts.update(evidence["counts"])
            counts["direct_evaluations"] = (counts.get("direct_evaluations", counts.get("operating_points", 0))
                                            + sum(evidence["counts"].values()))
            counts.update({name: current - before.get(name, 0) for name, current in evaluator.counts.items()})
        now = perf_counter() - start
        return dict(record, checks=checks, profile_derivatives=evidence, counts=counts,
                    completed_s=now, elapsed_s=now-record["started_s"])

    def cruise_record(record, before):
        key = record["id"]
        trim_hash = record["observation_hashes"]["full"]
        bound = fingerprint(lateral.binding(identity, trim_hash, record["condition"], policy))
        if force_direct or bound not in derivative_cache:
            save = getattr(evaluator, "checkpoint_derivatives", None)

            def checkpoint(evidence, *, pending_sign=None):
                partial = {key: with_derivatives(record, before, evidence)}
                save(dict(schema="fw-direct-mission-m3-v1", identity=identity, identity_data=identity_data,
                          records=partial, phases=_phase_totals(partial),
                          omitted=[name for name in cases if name != key and name not in all_records],
                          elapsed_s=perf_counter()-start, reduction_s=0.), pending_sign=pending_sign)

            derivative_cache[bound] = lateral.linearize(
                evaluator, record["condition"], record["state"], policy=policy, identity=identity,
                trim_sha256=trim_hash, producer=key, checkpoint=checkpoint if save else None)
        return with_derivatives(record, before, derivative_cache[bound])

    for row in dispatch_rows():
        key = row["id"]
        begin = perf_counter()
        before = getattr(evaluator, "counts", {})
        state = {}
        checks = {}
        shared = None
        counts = {}
        estimate = None
        candidate_seed = None
        if "variations" in switches and not row["primary"]:
            from .fw_successor_reduction_variations import variation_estimate

            estimate, candidate_seed = variation_estimate(
                row, roster, all_records, evaluator, quantities, travel, guards, inertia, reduction.read_case)
            if candidate_seed is not None and "powered" in switches and row["mode"] in ("level", "full", "steady"):
                estimate = dict(estimate, seed_role="unused",
                                direct_reason="Local powered prediction uses the bound same-condition trim")
                candidate_seed = None
        if "grid" in switches and row["phase"] == "grid":
            from .fw_successor_reduction_grid import estimate_grid

            estimate = estimate_grid(row, roster, all_records, evaluator, quantities, travel, guards)
            if estimate is None:
                estimate = dict(status="unsupported", direct=True, reason="Local CG estimate unavailable")
        if row["dispatch_gap"]:
            state = dict(status="unresolved", gap=row["dispatch_gap"])
            execution = "declared-gap"
        elif row["phase"] == "roll":
            if common is None:
                common = _common(roster, all_records, quantities, travel, guards)
                if "roll" in switches:
                    from .fw_successor_reduction import ROLL_RECOVERY_METHOD, roll_schedule

                    recover = routine and (experiment.get("roll") or {}).get("method") == ROLL_RECOVERY_METHOD
                    roll_estimates, roll_direct = roll_schedule(
                        roster, all_records, travel, band, helix, common["diagnostic_roll_deg"],
                        previous_common=reduction.previous_roll_common_deg, signed=routine,
                        recover=recover, authority=common["scope"])
            estimate = roll_estimates.get(key)
            parent_record = all_records.get(row["parent"])
            parent = parent_record["state"] if parent_record else None
            if parent is None:
                execution = "missing-dependency"
                state = dict(status="unresolved", gap="Required launch parent has yet to dispatch")
            elif not _finite(band):
                execution = "declared-gap"
                state = dict(status="unresolved", gap="Declared pitch model band unavailable")
            elif estimate is not None and key not in roll_direct and not force_direct:
                execution = "estimate-only"
                state = dict(status="estimate-only", assessment="unresolved", attempts=[],
                             diagnostic_common_roll_deg=common["diagnostic_roll_deg"],
                             authority_basis=common["scope"],
                             parent_state_sha256=parent_record["observation_hashes"]["full"],
                             direct_evaluation_allowance=0)
                counts = dict(direct_evaluations=0)
            else:
                if estimate is not None:
                    estimate = dict(estimate, direct_reason=roll_direct.get(key, "Requested direct recheck"))
                execution = "dispatched"
                offset = {"low": -band, "nominal": 0., "high": band}[row["edge"]]
                state = solve_roll(evaluator, row["condition"], parent, offset, row["sign"],
                                   travel, band, helix, common["diagnostic_roll_deg"])
                state["diagnostic_common_roll_deg"] = common["diagnostic_roll_deg"]
                state["authority_basis"] = common["scope"]
                state["parent_state_sha256"] = parent_record["observation_hashes"]["full"]
                state["parent_observation"] = {key: parent.get(key) for key in
                                               ("state_id", "status", "alpha_deg", "elevator_deg", "thrust_n",
                                                "gamma_deg", "normal_residual_n", "pitch_residual_nm", "axial_excess_n")}
                counts = dict(Counter({key: sum(_native_counts(attempt).get(key, 0)
                                                  for attempt in state["attempts"])
                                       for key in {name for attempt in state["attempts"]
                                                   for name in _native_counts(attempt)}}))
                counts["direct_evaluations"] = len(state["attempts"])
                state["direct_evaluation_allowance"] = ROLL_CALL_LIMIT
        elif row["phase"] == "grid" and estimate is not None and estimate.get("direct") is False:
            execution = "estimate-only"
            state = dict(status="estimate-only", assessment="unresolved", attempts=[])
            checks = _assess(row, state, quantities, travel, evaluator, inertia)
            counts = dict(direct_evaluations=0)
        else:
            signature = _state_key(row, routine=routine)
            shared = cache.get(signature) if not force_direct else None
            if shared is None:
                execution = "dispatched"
                if "powered" in switches and row["mode"] in ("level", "full", "steady") and not force_direct:
                    from .fw_successor_optional import POWERED_RECOVERY_METHOD
                    from .fw_successor_reduction_powered import trim_powered

                    parent = all_records.get(row["seed"], {})
                    ancestor = all_records.get(parent.get("seed"), {})
                    recover_powered = (experiment.get("powered") or {}).get("method") == POWERED_RECOVERY_METHOD
                    recovery_options = {"recover_seedless": True} if recover_powered else {}
                    state = trim_powered(evaluator, row, parent.get("state"), fallback=ancestor.get("state"),
                                         travel=travel, **recovery_options)
                else:
                    seed = (None if routine and row["mode"] == "full" else
                            candidate_seed or all_records.get(row["seed"], {}).get("state"))
                    if candidate_seed is not None:
                        estimate = dict(estimate, seed_role="direct initial angles")
                    direct_options = {}
                    if delivered_thrust and row["mode"] in ("full", "level", "steady"):
                        direct_options["delivered_thrust"] = True
                    state = evaluator.trim(row["condition"], mode=row["mode"], initial=seed, **direct_options)
                cache[signature] = key
                counts = _native_counts(state)
                if "direct_evaluations" in state:
                    counts["direct_evaluations"] = state["direct_evaluations"]
            else:
                execution = "reused"
                if candidate_seed is not None:
                    estimate = dict(estimate, seed_role="unused",
                                    direct_reason="Reused a bound equivalent direct observation")
                state = all_records[shared]["state"]
            if not _needs_derivatives(row, state, policy):
                checks = _assess(row, state, quantities, travel, evaluator, inertia)
        if estimate is not None and shared is None:
            state = dict(state, reduction_estimate=estimate)
        if routine and shared is None and hasattr(evaluator, "describe_state"):
            state = evaluator.describe_state(row, state)
        if execution == "dispatched" and before:
            counts.update({name: current - before.get(name, 0)
                           for name, current in evaluator.counts.items()})
        if estimate is not None and "variations" in switches and not row["primary"]:
            for name, value in estimate.get("section_support", {}).get("counts", {}).items():
                counts[f"estimate_{name}"] = value
        if row["phase"] not in ("static", "grid"):
            eligibility = _stall_eligibility(row["condition"], guards)
            if eligibility["status"] == "below_or_at_stall":
                checks = {check: dict(value, conditional=True) for check, value in checks.items()}
        else:
            eligibility = None
        end = perf_counter()
        record = dict(row, state=state, checks=checks, execution=execution, counts=counts, shared_from=shared,
                      observation_hashes=(all_records[shared]["observation_hashes"] if shared
                                          else _observation_hashes(state)),
                      stall_eligibility=eligibility, started_s=begin-start, completed_s=end-start, elapsed_s=end-begin)
        if estimate is not None and shared is not None:
            record["reduction_estimate"] = estimate
        if _needs_derivatives(row, state, policy):
            record = cruise_record(record, before)
        records[key] = all_records[key] = record
        if observe:
            observe(record)
    reduction_begin = perf_counter()
    report = _report(mission, roster, all_records, quantities, guards, routine=routine)
    return dict(schema="fw-direct-mission-m3-v1", identity=identity, identity_data=identity_data,
                records={key: records[key] for key in cases if key in records},
                omitted=[row["id"] for row in roster if row["id"] not in all_records],
                elapsed_s=perf_counter()-start, reduction_s=perf_counter()-reduction_begin,
                phases=_phase_totals(records), report=report)


def merge_mission_batches(mission, batches, *, require_complete=True, roster=None, routine=False):
    """Deterministically combine separately timed batches without running a solver."""
    start = perf_counter()
    batches = list(batches)
    if not batches:
        raise ValueError("No direct mission batches supplied")
    roster = build_roster(mission) if roster is None else roster
    first = batches[0]
    identity_data = first["identity_data"]
    if identity_data["mission"] != fingerprint(mission):
        raise ValueError("Mission batches disagree with the declared mission")
    identity = fingerprint(identity_data)
    records = {}
    for batch in batches:
        if batch["identity"] != identity or fingerprint(batch["identity_data"]) != identity:
            raise ValueError("Incompatible solver or mission batch bindings")
        if duplicates := records.keys() & batch["records"].keys():
            raise ValueError(f"Duplicate mission dispatches: {sorted(duplicates)}")
        records.update(batch["records"])
    cases = {row["id"]: row for row in roster}
    _validate_case_declarations(cases, records, "Mission batch")
    omitted = [row["id"] for row in roster if row["id"] not in records
               or records[row["id"]]["execution"] == "missing-dependency"]
    if require_complete and omitted:
        raise ValueError(f"Required mission dispatches absent: {omitted}")
    ordered = {key: records[key] for key in cases if key in records}
    quantities = identity_data["quantities"]
    guards = full_day_guard([mission["primary"], *mission.get("variations", ())],
                            identity_data["day_stall"], identity_data["run_id"])
    common = _common(roster, ordered, quantities, _travel(mission), guards)
    state_hashes = {}

    def state_hash(record):
        key = record["id"]
        if key not in state_hashes:
            state_hashes[key] = _bound_observation(record)
        return state_hashes[key]

    for record in ordered.values():
        if record["execution"] == "reused":
            producer = ordered.get(record["shared_from"])
            if (producer is None or producer["execution"] != "dispatched"
                    or _state_key(record, routine=routine) != _state_key(producer, routine=routine)
                    or state_hash(record) is None or state_hash(record) != state_hash(producer)):
                raise ValueError(f"Reused observation has a different or absent source: {record['id']}")
        if record["phase"] != "roll" or record["execution"] not in ("dispatched", "estimate-only"):
            continue
        roll_state = record["state"]
        parent = ordered.get(record["parent"])
        if (not parent or state_hash(parent) is None
                or roll_state.get("parent_state_sha256") != state_hash(parent)):
            raise ValueError(f"Roll setting used a different or absent parent observation: {record['id']}")
        if (roll_state["diagnostic_common_roll_deg"] != common["diagnostic_roll_deg"]
                or roll_state["authority_basis"] != common["scope"]):
            raise ValueError(f"Roll setting used a different common-travel basis: {record['id']}")
    if any(state_hash(record) is None for record in ordered.values()):
        raise ValueError("Mission batch observation evidence does not match its digest")
    _derivative_cache(ordered, identity, identity_data["solver"].get("profile_derivatives"), merging=True)
    report = _report(mission, roster, ordered, quantities, guards, routine=routine)
    return dict(schema=first["schema"], identity=identity, identity_data=identity_data, records=ordered,
                omitted=omitted, worker_elapsed_s=[batch.get("elapsed_s") for batch in batches],
                phases=_phase_totals(ordered), report=report, reduction_s=perf_counter()-start)
