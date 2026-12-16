"""Independent control decisions from authenticated, exact B19 saved index bodies."""
from collections import Counter, defaultdict
from functools import cache
from hashlib import sha256
import json
from math import fsum

import identity
from identity import candidate
from handoff import ATTRIBUTION, ATTRIBUTION_SHA
from tools.fw_m3_balance_audit import Checks, audit_roll, run_roll_basis
from tools.fw_m8.physics import close, require


FIELDS = ("assessment", "conditional", "evidence_resolved", "expected_status", "worst_status")
DECISIONS = ("W3", "W4", "W5", "W7", "W9", "W10", "P1")
ROLL_FIELDS = ("pitch_deg", "required_roll_deg", "travel_margin_deg", "parent_lift_n")
GOVERNOR_FIELDS = ("case_id", "assessment", "parent_supported", "margin_deg")


@cache
def reference():
    _, detail = identity.load()
    attr = candidate.decode(candidate.verified(candidate.blob(ATTRIBUTION, f"{identity.FOLDER}/attribution.json"),
                                                ATTRIBUTION_SHA, "M9 warning attribution"))
    return (identity.load_reference(), {item["round"]: item for item in detail if item["kind"] == "pair"},
            {item["id"]: item["warnings"] for item in attr["attempts"]})


def check_w3(records, limits, requirements, projected=None, column=None):
    throw = limits["elevon_throw"] * limits["trim_throw_max"]
    band = limits["pitch_trim_band"]
    cases, evaluated, nominal = {}, {}, {}
    for key, row in records.items():
        state = row["state"]
        in_scope = row["phase"] in {"cruise", "launch", "fast", "grid"}
        w4_nominal = in_scope and row["phase"] != "grid" and row["condition"]["mass_case"] == "expected" and (
            row["mode"] in {"off", "level"})
        require(row["w4_nominal"] == w4_nominal, f"{key} nominal W4 applicability")
        actual = row["checks"].get("W3")
        pitch = state.get("elevator_deg")
        if not in_scope or pitch is None:
            require(actual is None or (actual["assessment"] == "unresolved" and in_scope), f"{key} W3 unsupported authority")
            if w4_nominal:
                cases[key] = "unresolved"
            continue
        require(actual is not None, f"{key} missing W3")
        central = throw - abs(pitch)
        lower, upper = central - band, throw - max(0, abs(pitch) - band)
        judgement = "pass" if central >= band else "fail" if central < -band else "marginal"
        conditional = state["status"] != "supported"
        require(actual["assessment"] == judgement and actual["conditional"] is conditional
                and actual["evidence_resolved"] is True and actual["units"] == "deg", f"{key} W3 threshold or qualification")
        for field, measurement in (("deflection_deg", pitch), ("margin", lower), ("expected_margin", central),
                                   ("worst_margin", lower), ("best_margin", upper), ("model_band_deg", band)):
            close(actual[field], measurement, f"{key} W3 {field}")
        require(actual["required_range_deg"] == [-throw, throw], f"{key} W3 signed throw")
        if projected is not None:
            projection = projected[key]
            position = 0 if column == "first" else 1
            require(projection["checks"][position]["W3"] == {field: actual.get(field) for field in FIELDS},
                    f"{key} W3 compact check mapping")
            for field in ("margin", "expected_margin", "worst_margin", "best_margin"):
                close(actual[field], identity.metric(projection, f"W3.{field}", column, "deg"),
                      f"{key} W3 exact saved to projected {field}")
        evaluated[key] = lower
        if w4_nominal:
            nominal[key] = lower
            cases[key] = "unresolved" if conditional else judgement
    governing = min(nominal, key=lambda key: (nominal[key], key))
    verdict = next(result for result in ("unresolved", "fail", "marginal", "pass") if result in cases.values())
    require(requirements["W3"] == {"assessment": verdict, "cases": cases, "governing_case": governing},
            "W3 aggregate disposition or governor")
    return {"assessment": verdict, "governor": governing, "worst_margin_deg": nominal[governing],
            "evaluated": len(evaluated), "nominal_roles": len(cases)}


def check_roll(records, cases, roles, report, quantities, stops, projected=None, column=None):
    issues = Checks()
    band, helix, cap = run_roll_basis(issues, report, quantities, records, stops)
    require(not issues.issues, f"W4 independent local travel {issues.issues}")
    w4 = report["requirements"]["W4"]
    require(w4["assessment"] == "unresolved" and w4["common_roll_deg"] is None
            and w4["scope"] == "direct aerodynamic diagnostic", "W4 diagnostic was promoted to qualified travel")
    sources = w4["local_travel_deg"]
    w4_governor = w4["governing_case"]
    require(w4_governor in sources and sources[w4_governor] == min(sources.values()), "W4 governing trim")
    nominal = {key for key, rec in records.items() if rec["w4_nominal"]}
    unresolved = {key for key in nominal if records[key]["state"]["status"] != "supported"}
    require(set(w4["missing_cases"]) == unresolved and len(w4["missing_cases"]) == len(unresolved)
            and w4["stall_ineligible_cases"] == {key: {"status": "unresolved"} for key in nominal}
            and set(w4["blocked_days"]) == {records[key]["condition"]["day"] for key in nominal},
            "W4 missing primary evidence or day authority")
    verify_mixing(w4["mixing"], records, nominal, cap, band, stops)
    group, edge_groups = defaultdict(dict), defaultdict(dict)
    for key, role in roles.items():
        if role.phase != "roll":
            continue
        actual = records[key]
        state = actual["state"]
        parent = records[role.parent_id]
        parent_state = parent["state"]
        expected_status = parent_state["status"] == "supported"
        require(actual["parent"] == role.parent_id and actual["edge"] == key.rsplit(".", 1)[-1]
                and actual["sign"] == role.sign and actual["execution"] == "dispatched"
                and cases[key]["support"] == "direct" and bool(cases[key]["source_ids"])
                and state["status"] == "supported" and state["parent_supported"] is expected_status
                and state["assessment"] == ("pass" if expected_status else "unresolved")
                and state["authority_basis"] == "direct aerodynamic diagnostic",
                f"{key} improper terminal roll or parent authority")
        require(state["parent_state_sha256"] == parent["observation_hashes"]["full"]
                and state["parent_observation"] and all(
                    value == parent_state[field] for field, value in state["parent_observation"].items())
                and {"state_id", "status", "alpha_deg", "elevator_deg"} <= state["parent_observation"].keys(),
                f"{key} signed probe source observation")
        for field, target in (("sign", role.sign), ("helix", helix*role.sign), ("band_offset_deg", role.pitch_offset_deg),
                              ("diagnostic_common_roll_deg", cap)):
            close(state[field], target, f"{key} {field}")
        observations = []
        for probe in state["attempts"]:
            coeff = probe["loads"]["totals"]["coefficients"]
            observations.append({"helix": coeff["pb/2V"], "lift_n": probe["lift_n"], "roll_command_deg": coeff["roll"],
                                 "pitch_command_deg": coeff["pitch"], "roll_coefficient": coeff["Cltot"]})
        audit_roll(issues, state, observations, {
            "lift_n": parent_state["lift_n"], "pitch_command_deg": parent_state["elevator_deg"], "status": parent_state["status"],
        }, stops)
        require(not issues.issues, f"{key} signed probe/authority closure {issues.issues}")
        if projected is not None:
            for field in ROLL_FIELDS:
                close(state[field], identity.metric(projected[key], field, column, "N" if field == "parent_lift_n" else "deg"),
                      f"{key} {field} exact saved to projected roll")
        margin = state["travel_margin_deg"]
        row = {"case_id": key, "assessment": state["assessment"], "parent_supported": expected_status, "margin_deg": margin}
        group[role.speed_m_s, role.sign][key] = row
        edge_groups[f"{role.speed_m_s:g} m/s, {role.sign:+d}, {actual['edge']}"][key] = row
    require(len(group) == 4 and len(edge_groups) == 12 and all(len(rows) == 4 for rows in edge_groups.values()),
            "missing signed speed/direction/pitch settings")
    w5 = report["requirements"]["W5"]
    qualified = {key: row for bucket in group.values() for key, row in bucket.items() if row["parent_supported"]}
    unsupported = sum(len(bucket) for bucket in group.values()) - len(qualified)
    worst = min(qualified.values(), key=ordering)
    global_id, margin = w5["governing_direct_setting"]
    require(w5["assessment"] == w5["primary_matrix_assessment"] == "unresolved"
            and w5["tested_settings"] == w5["requested_settings"] == len(qualified)+unsupported
            and global_id == worst["case_id"], "W5 terminal summary or governor")
    close(margin, worst["margin_deg"], "W5 global governing signed margin")
    governors = {(row["speed_m_s"], row["sign"]): row for row in w5["signed_governors"]}
    require(governors.keys() == group.keys() and len(w5["signed_governors"]) == len(governors), "W5 signed governor inventory")
    for identity_key, candidates in group.items():
        published = governors[identity_key]
        eligible = [row for row in candidates.values() if row["parent_supported"]]
        winner = min(eligible, key=ordering)
        unavailable = {key for key in candidates if not candidates[key]["parent_supported"]}
        ties = {row["case_id"] for row in eligible if abs(row["margin_deg"] - winner["margin_deg"]) <= 1e-10}
        require(published["coverage"] == ("partial" if unavailable else "complete")
                and set(published["unavailable_case_ids"]) == unavailable
                and len(published["unavailable_case_ids"]) == len(unavailable)
                and set(row["case_id"] for row in published["ties"]) == ties and len(published["ties"]) == len(ties),
                f"{identity_key} W5 directional coverage, ties or authority")
        direction_rows = [published["governing"], *published["ties"]]
        require(published["governing"]["case_id"] == winner["case_id"], f"{identity_key} W5 directional governor")
        for declared in direction_rows:
            case = declared["case_id"]
            require(declared["parent"] == roles[case].parent_id and declared["pitch_setting"] == records[case]["edge"]
                    and declared["assessment"] == candidates[case]["assessment"],
                    f"{case} W5 signed governor lost parent, edge or assessment")
            close(declared["margin_deg"], candidates[case]["margin_deg"], f"{case} W5 signed margin")
    edges = {}
    for tag, candidates in edge_groups.items():
        physical = [row for row in candidates.values() if row["parent_supported"]]
        edges[tag] = {"requested": len(candidates), "direct_margins": len(candidates),
                      "unresolved_authority": len(candidates)-len(physical),
                      "diagnostic_governor": min(candidates.values(), key=ordering),
                      "supported_authority_governor": min(physical, key=ordering)}
    return ({"assessment": "unresolved", "governor": w4_governor, "diagnostic_cap_deg": cap},
            {"assessment": "unresolved", "governor": global_id, "worst_margin_deg": margin,
             "direct_settings": len(qualified)+unsupported, "without_parent_authority": unsupported, "edge_governors": edges})


def ordering(row):
    return row["margin_deg"], row["case_id"]


def verify_mixing(mixing, records, nominal, cap, band, stops):
    require(mixing.keys() == nominal, "W4 signed mixing denominator")
    for key, check in mixing.items():
        pitch = records[key]["state"].get("elevator_deg")
        if pitch is None:
            require(check.get("assessment") == "unresolved", f"{key} W4 mixing authority")
            continue
        require(check["conditional"] is True and check["evidence_resolved"] is True and check["units"] == "deg",
                f"{key} W4 diagnostic mixing was promoted")
        close(check["full_roll_deg"], cap, f"{key} diagnostic mixing roll command")
        rows = {(sample["surface"], sample["roll_direction"]): sample for sample in check["surfaces"]}
        require(rows.keys() == {(f"elevon_{surface}", sign) for surface in stops for sign in (-1, 1)}
                and len(rows) == len(check["surfaces"]), f"{key} W4 mixing directions")
        margins, pitch_intervals = [], []
        for (surface, sign), item in rows.items():
            side = surface.removeprefix("elevon_")
            roll = sign*cap*(1 if side == "right" else -1)
            value = pitch + roll
            low, high = stops[side]
            nominal_margin = min(value-low, high-value)
            for field, wanted in (("roll_command_deg", roll), ("deflection_deg", value)):
                close(item[field], wanted, f"{key} W4 {surface} {field}")
            require(item["travel_deg"] == {"min": low, "max": high}, f"{key} W4 signed stops")
            for actual, wanted in zip(item["deflection_band_deg"], (value-band, value+band), strict=True):
                close(actual, wanted, f"{key} W4 pitch band")
            close(item["margins_deg"][0], nominal_margin, f"{key} W4 nominal signed margin")
            close(item["margins_deg"][1], nominal_margin-band, f"{key} W4 worst signed margin")
            best_value = max(value-band, min((low+high)/2, value+band))
            best_margin = min(best_value-low, high-best_value)
            close(item["margins_deg"][2], best_margin, f"{key} W4 best signed margin")
            margins.append((nominal_margin, nominal_margin-band))
            pitch_intervals.append((low-roll, high-roll))
        for index, field in enumerate(("expected_margin", "worst_margin")):
            close(check[field], min(row[index] for row in margins), f"{key} W4 aggregate {field}")
        low, high = max(row[0] for row in pitch_intervals), min(row[1] for row in pitch_intervals)
        best_shared_pitch = max(pitch-band, min((low+high)/2, pitch+band))
        close(check["best_margin"], min(best_shared_pitch-low, high-best_shared_pitch), f"{key} W4 aggregate best_margin")
        close(check["margin"], check["worst_margin"], f"{key} W4 diagnostic governing margin")
        expected = "pass" if check["worst_margin"] >= -1e-8 else "fail" if check["best_margin"] < 0 else "marginal"
        require(check["assessment"] == expected, f"{key} W4 diagnostic mixing assessment")


def diagnostics(saved, records, roles, cases, report, projected):
    req = report["requirements"]
    for key in ("W7", "W9", "W10", "P1"):
        require(req[key]["assessment"] == "unresolved" and req[key]["evidence_resolved"] is False,
                f"{key} physical qualification was promoted")
    guard_roles = defaultdict(dict)
    for context in (saved["mission"]["primary"], *saved["mission"]["variations"]):
        guard_roles[context["atmosphere"]["day"]][context["mass_case"]] = context["id"]
    guards = report["day_guards"]
    require(guards.keys() == guard_roles.keys(), "day guard denominator")
    for day, roles_by_mass in guard_roles.items():
        guard = guards[day]
        require(guard["status"] == "unresolved" and set(guard["required_levels"]) == roles_by_mass.keys()
                and guard["levels"] == {mass: {"context": ctx, "status": "unresolved", "sample": None}
                                        for mass, ctx in roles_by_mass.items()}, f"{day} incorrectly resolved stall guard")
    grid = report["grid"]
    require(grid["complete"] and grid["guard"] == "unavailable" and grid["status"] == "inconclusive"
            and grid["proposed_station_m"] is None and grid["conditional_station_m"] is None
            and set(grid["cases"]) == {key for key, role in roles.items() if role.phase == "grid"},
            "CG grid was promoted without a day guard")
    installation = saved["geometry"]["installation"]
    require(installation["model"] == "uncut" and installation["W9"] == "open"
            and installation["cutout"]["state"] == "unresolved"
            and installation["cutout"]["required_disc_clearance_mm"] == 15, "installed motor/disc cutout or W9")
    vsm = saved["vsm"]
    counts = vsm["counts"]
    require(cases["low-speed.vsm"]["support"] == "unresolved" and vsm["status"] == "operating_support_gap"
            and counts["supported_states"] == 4 and counts["attempted_states"] == 9
            and not vsm["condition"]["fins"] and vsm["condition"]["speed_ms"] == 8
            and vsm["condition"]["elevon_deg"] == vsm["condition"]["thrust_n"] == 0
            and vsm["events"]["wing"]["status"] == vsm["events"]["local"]["status"] == "unresolved",
            "VSM diagnostic was promoted to installed stall authority")
    if projected is not None:
        require(all(projected["vsm"][field] == vsm[field] for field in ("status", "counts", "condition", "reason")),
                "VSM saved/projection mismatch")
    flow = saved["flow5"]
    selected = {}
    flow_counts = flow["counts"]
    require(flow_counts == {"cases": 2, "native_invocations": 4, "operating_points": 12, "retries": 0},
            "Flow5 exact method accounting")
    for tag, phase, mode in (("cruise", "cruise", "level"), ("climb", "launch", "steady")):
        parents = {key for key, role in roles.items() if role.phase == phase and role.mode == mode
                   and role.context_id == "warm-expected"}
        eligible = {}
        for key in parents:
            row = records[key]
            if row["state"]["status"] == "supported":
                eligible[key] = row["state"]["electrical_power_w"] if tag == "cruise" else row["checks"]["climb"]["margin"]
        key = (max if tag == "cruise" else min)(eligible, key=eligible.get)
        selection, compared = flow["selection"][tag], flow["comparisons"][tag]
        published_entries = {entry["case_id"]: entry for entry in selection["eligible"]}
        require(set(selection["considered_cases"]) == parents and len(selection["considered_cases"]) == len(parents)
                and len(published_entries) == len(selection["eligible"]) and published_entries.keys() == eligible.keys()
                and selection["selected"] == published_entries[key] and selection["status"] == "selected"
                and selection["coverage"] == "complete" and compared["case_id"] == key and compared["status"] == "compared",
                f"{tag} Flow5 wrong governing parent or applicability")
        for parent, entry in published_entries.items():
            close(entry["value"], eligible[parent], f"{tag} Flow5 selector value {parent}")
            require(entry["state_id"] == records[parent]["state"]["state_id"], f"{tag} Flow5 selected candidate state")
        record, binding, point = records[key], compared["binding"], compared["point"]
        state = record["state"]
        require(binding["case_id"] == key and binding["condition"] == record["condition"]
                and binding["state_id"] == state["state_id"] and binding["state_sha256"] == record["observation_hashes"]["full"],
                f"{tag} Flow5 parent observation binding")
        drag = point["induced_drag_n"] - state["loads"]["totals"]["trefftz_induced_drag_n"]
        axial = state["axial_excess_n"] - drag
        close(compared["induced_drag_delta_n"], drag, f"{tag} Flow5 induced drag")
        close(compared["axial_residual_with_flow5_n"], axial, f"{tag} Flow5 hypothetical axial residual")
        close(binding["avl_pitch_nm"], state["loads"]["totals"]["moment_body_about_reference_nm"][1],
              f"{tag} Flow5 source pitch about actual CG")
        pitch = point["pressure_pitch_nm"] - binding["avl_pitch_nm"]
        close(compared["pitch_difference_nm"], pitch, f"{tag} Flow5 installed pitch difference")
        close(compared["hypothetical_pitch_residual_nm"], state["pitch_residual_nm"]+pitch, f"{tag} Flow5 pitch substitution")
        warning, crossing = abs(pitch) > 0.002, (abs(axial) > 0.015) != (abs(state["axial_excess_n"]) > 0.015)
        require(compared["pitch_discrepancy"] is warning and compared["axial_tolerance_crossed"] is crossing,
                f"{tag} Flow5 discrepancy flag")
        strips = compared["distribution"]["projected_strips"]
        require(strips and all(right > left for left, right, _, _ in strips)
                and all(a[1] <= b[0] + 1e-10 for a, b in zip(strips, strips[1:])), f"{tag} Flow5 strip intervals")
        close(fsum(strip[2] for strip in strips), point["lift_n"], f"{tag} projected lift", 2e-5)
        close(fsum(strip[3] for strip in strips), point["induced_drag_n"], f"{tag} projected drag", 2e-5)
        if projected is not None:
            prev = projected["flow5"]["comparisons"][tag]
            for field in ("case_id", "status", "counts", "pitch_discrepancy", "axial_tolerance_crossed",
                          "induced_drag_delta_n", "lift_error_n"):
                require(prev[field] == compared[field], f"{tag} Flow5 exact saved/projection {field}")
        selected[tag] = {"case_id": key, "pitch_warning": warning, "axial_tolerance_crossed": crossing}
    return {"vsm_supported": 4, "vsm_attempted": 9, "grid": "inconclusive", "flow5": selected}


def warnings_by_id(saved, requirements):
    entries = {row["id"]: row for row in saved["warnings"]}
    require(len(entries) == len(saved["warnings"]), "duplicate warning identity")
    reference_ids = {f"{key}-{requirements[key]['assessment']}" for key in (*DECISIONS, "W2")}
    reference_ids.add("final_cad_clearance_pending")
    require(entries.keys() == reference_ids, "saved warning book differs")
    for key in (*DECISIONS, "W2"):
        item = requirements[key]
        source = item["governing_direct_setting"][0] if key == "W5" else item.get("governing_case")
        warning = entries[f"{key}-{item['assessment']}"]
        require(warning["requirement"] == key and warning["source_ids"] == ([source] if source else []),
                f"{key} warning governor changed")
    require(entries["final_cad_clearance_pending"]["source_ids"] == ["geometry"], "W9 CAD warning source")
    return {key: {"requirement": row["requirement"], "severity": row["severity"], "source_ids": row["source_ids"],
                  "reason_signature": sha256(json.dumps(row["reason"], ensure_ascii=True).encode()).hexdigest()} for key, row in entries.items()}



def diagnostic_warning_basis(report, diagnostic, roles, projected, side):
    result = {}
    for key in ("W6", "W12"):
        check = report["cruise_stability"][key]
        owner = check["governing"]["case_id"]
        require(check["assessment"] == "fail" and owner in roles and roles[owner].phase == "cruise"
                and projected[owner]["checks"][side][key]["assessment"] == "fail",
                f"{key} published lateral failure owner or phase")
        result[f"{key}-fail"] = [owner]
    for tag, row in diagnostic["flow5"].items():
        if row["pitch_warning"]:
            owner = row["case_id"]
            require(owner in roles and roles[owner].phase == ("cruise" if tag == "cruise" else "launch"),
                    f"{tag} projected Flow5 warning owner or phase")
            result[f"flow5_pitch_discrepancy.{tag}"] = [owner]
    return result


def audit_saved(attempt_id, saved):
    expected, round_details, attributed_warnings = reference()
    roles = expected["roles"]
    _, rest = attempt_id.split("-", 1)
    round_name, arm = rest.rsplit("-", 1)
    require(round_name in round_details and arm in {"d", "r"}, "unexpected attempt role")
    detail = round_details[round_name]
    side = 0 if arm == "d" else 1
    column = "first" if arm == "d" else "second"
    projected = {row["d"]: row for row in detail["matched_cases"]}
    records = saved["mission_result"]["records"]
    cases = {row["case_id"]: row for row in saved["cases"]}
    plans = expected["plans"][arm]
    require(records.keys() == roles.keys() == projected.keys()
            and cases.keys() == plans.keys() and len(cases) == len(saved["cases"]), "exact saved decision roster")
    for key, role in roles.items():
        record = records[key]
        require(record["id"] == key and record["phase"] == role.phase and record["mode"] == role.mode
                and record["context"] == role.context_id and record["primary"] == (role.context_id == "warm-expected")
                and record["condition"] == cases[key]["condition"] == plans[key]["condition"]
                and cases[key]["support"] == projected[key]["support"][side] and record["execution"] != "estimate-only",
                f"{key} exact saved role, support or projection")
    report = saved["mission_result"]["report"]
    requirements = report["requirements"]
    thresholds = saved["mission"]["quantities"]
    stops = saved["mission"]["signed_control_stops_deg"]
    require(stops == expected["stops"], "saved stop inputs differ")
    fields = {"trim_throw_max", "pitch_trim_band", "elevon_throw"}
    pitch_limits = {name: expected["limits"]["W3"][name] for name in fields}
    require(all(thresholds["pitch_trim_throw"][key] == value for key, value in pitch_limits.items())
            and thresholds["helix_angle"]["wingtip_helix_min"] == expected["limits"]["W5"]["wingtip_helix_min"],
            "saved W3/W5 source thresholds differ")
    w3 = check_w3(records, pitch_limits, requirements, projected, column)
    w4, w5 = check_roll(records, cases, roles, report, thresholds, stops, projected, column)
    declared_edges = detail["signed_roll_governors"][side]
    require(w5["edge_governors"].keys() == declared_edges.keys(), "W5 compact governor denominator")
    for key, bucket in w5["edge_governors"].items():
        peer = declared_edges[key]
        require(all(bucket[field] == peer[field] for field in ("requested", "direct_margins", "unresolved_authority")),
                f"{key} W5 compact authority")
        for field in ("diagnostic_governor", "supported_authority_governor"):
            own, original = bucket[field], peer[field]
            require(all(own[name] == original[name] for name in GOVERNOR_FIELDS if name != "margin_deg"),
                    f"{key} W5 compact governor identity")
            close(own["margin_deg"], original["margin_deg"], f"{key} W5 compact governor margin")
    for key in DECISIONS:
        visible = detail["requirements"][key][column]
        actual = requirements[key]
        require(visible["assessment"] == actual["assessment"] and visible["governing_case"] == actual.get("governing_case")
                and visible["governing_direct_setting"] == actual.get("governing_direct_setting"),
                f"{key} exact saved requirement/projection")
    readback = {name: detail["diagnostic_readback"][name][side] for name in ("flow5", "vsm")}
    diagnostic = diagnostics(saved, records, roles, cases, report, readback)
    base_warnings = warnings_by_id(saved, requirements)
    added_warnings = diagnostic_warning_basis(report, diagnostic, roles, projected, side)
    attributed = attributed_warnings[attempt_id]
    require(attributed["total"] == len(base_warnings) + len(added_warnings)
            and attributed["by_severity"] == dict(Counter(item["severity"] for item in base_warnings.values()) +
                                                   Counter(high=len(added_warnings))),
            "saved warnings and independent diagnostic bases do not reconcile with compact attribution")
    return {"attempt_id": attempt_id, "W3": w3, "W4": w4, "W5": w5, "diagnostics": diagnostic,
            "warnings": base_warnings, "diagnostic_warning_basis": added_warnings}


def audit_pairs(summaries):
    pairs = {}
    for round_name in identity.ROUNDS:
        d, r = (summaries[f"b19-{round_name}-{arm}"] for arm in "dr")
        for check in ("W3", "W4", "W5"):
            require((d[check]["assessment"], d[check]["governor"]) == (r[check]["assessment"], r[check]["governor"]),
                    f"{round_name} {check} exact saved paired disposition or governor changed")
        require(d["diagnostics"] == r["diagnostics"] and d["warnings"].keys() == r["warnings"].keys()
                and d["diagnostic_warning_basis"] == r["diagnostic_warning_basis"],
                f"{round_name} exact saved paired diagnostic/warning inventory changed")
        changes = []
        for key, a in d["warnings"].items():
            b = r["warnings"][key]
            require(all(a[field] == b[field] for field in ("requirement", "severity", "source_ids")),
                    f"{round_name} {key} paired warning decision or source changed")
            if a["reason_signature"] != b["reason_signature"]:
                changes.append(key)
        pairs[round_name] = {"changed_saved_warning_reason_ids": sorted(changes), "same_warning_dispositions": True,
                             "saved_warning_count": len(d["warnings"]),
                             "additional_projectable_warning_count": len(d["diagnostic_warning_basis"])}
    return pairs
