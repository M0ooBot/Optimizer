"""Replay B06 exact saved roll authority and the matched compact evidence gaps."""
from collections import Counter, defaultdict
from functools import cache
from gzip import decompress
from hashlib import sha256
import json
from math import cos, isfinite, radians, sin

import identity
from identity import candidate
from saved_decisions import check_w3
from tools.fw_m3_balance_audit import audit_roll, Checks, run_roll_basis
from tools.fw_m8.physics import close, require
from tools.fw_m8.binding import public_inputs
import yaml


PIN = "dd628e3fe6d484cd355da383cf98261c363f0d97"
FOLDER = "docs/studies/fw-integration/m9/timing/b06"
REPORT = "dea6e2890ef700e6163491c408e384260eaa50d0963111cf93181224f4dedfbd"
DETAILS = "04df221a5525dd49529ed502bc916c91c3b17b572e05b86d2ab68c34bbe435d6"
CONDITIONAL = "design-high.launch.initial.level"
COVERAGE = {"d": {"direct": 136, "excluded": 18, "unresolved": 5},
            "r": {"direct": 130, "excluded": 18, "unresolved": 5, "estimated": 6}}
FORECAST = {f"warm-expected.launch.initial.{mode}.roll.{sign}.high"
            for mode in ("level", "full", "steady") for sign in ("minus", "plus")}
CHECK_FIELDS = ("assessment", "conditional", "evidence_resolved", "expected_status", "worst_status")


@cache
def projection():
    report = candidate.decode(candidate.verified(candidate.blob(PIN, f"{FOLDER}/report.json"), REPORT, "B06 report"))
    packed = candidate.verified(candidate.blob(PIN, f"{FOLDER}/details.jsonl.gz"), DETAILS, "B06 compact detail")
    raw = candidate.verified(decompress(packed), report["detail_sha256"], "decoded B06 compact detail")
    records = [candidate.decode(line) for line in raw.splitlines()]
    pairs = identity.index([row for row in records if row["kind"] == "pair"], "round")
    require(list(pairs) == list(identity.ROUNDS) and len(records) == 12 and len(report["attempts"]) == 8,
            "B06 compact package roster")
    return pairs, identity.index(report["pairs"], "round"), identity.index(report["attempts"], "id")


@cache
def w3_limits():
    source = public_inputs("b06")
    intent = yaml.safe_load(source.members[f"{source.design}/intent.yaml"])
    row, = [item for item in intent["requirements"] if item["id"] == "W3"]
    return {key: row["numbers"][key]["value"] for key in ("elevon_throw", "trim_throw_max", "pitch_trim_band")}


def exact_projection(metric, value, column, message):
    seen = metric[column]
    if value is None:
        require(seen is None and metric["status"] == "missing", message)
    else:
        close(seen, value, message)


def pitch_evidence(records, columns, column):
    result = records[CONDITIONAL]
    state, verdict = result["state"], result["checks"]["W3"]
    simulated = state.get("elevator_deg")
    published = columns[CONDITIONAL]
    require(state["status"] == "unresolved" and published["support"] == ["unresolved", "unresolved"],
            "high-mass conditional pitch unexpectedly qualified")
    pos = 0 if column == "first" else 1
    require(published["checks"][pos]["W3"] == {field: verdict.get(field) for field in CHECK_FIELDS},
            "changed high-mass W3 verdict differs from compact projection")
    exact_projection(published["metrics"]["elevator_deg"], simulated, column, "high-mass saved pitch differs")
    for field in ("margin", "expected_margin", "worst_margin", "best_margin"):
        exact_projection(published["metrics"][f"W3.{field}"], verdict.get(field), column, "high-mass W3 margin differs")
    if column == "first":
        require(simulated is not None and verdict["assessment"] == "fail" and verdict["conditional"] is True
                and verdict["evidence_resolved"] is True, "direct conditional W3 failure disappeared")
    else:
        require(simulated is None and verdict["assessment"] == "unresolved" and verdict["evidence_resolved"] is False,
                "missing reduced W3 measurement was promoted or filled")
    return {"support": "unresolved", "check": verdict["assessment"], "conditional": verdict.get("conditional"),
            "pitch_deg": simulated, "worst_margin_deg": verdict.get("worst_margin")}


def interval(stops, pitch, cap):
    left, right = stops["left"], stops["right"]
    return max(right[0]-pitch, pitch-left[1], -cap), min(right[1]-pitch, pitch-left[0], cap)


def roll_case(key, row, parent, planned, support, cap, stops):
    state = row["state"]
    condition = planned["condition"]
    target = condition["signed_helix_target"]
    offset = condition["pitch_offset_deg"]
    pitch = parent["state"]["elevator_deg"] + offset
    sign = -1 if target < 0 else 1
    require(parent["id"] == planned["depends_on"][0] == row["parent"]
            and row["sign"] == sign and parent["state"]["status"] == "supported",
            f"{key} parent identity or authority")
    observed = state["reduction_estimate"] if support == "estimated" else state
    for field, wanted in (("helix", target), ("band_offset_deg", offset), ("pitch_deg", pitch),
                          ("diagnostic_common_roll_deg", cap)):
        close(observed[field], wanted, f"{key} {field}")
    a, b = interval(stops, pitch, cap)
    for found, wanted in zip(observed["available_roll_range_deg"], (a, b), strict=True):
        close(found, wanted, f"{key} signed travel interval")
    probes = state["attempts"]
    checked = observed.get("required_roll_deg")
    margin = observed.get("travel_margin_deg")
    require(state["parent_state_sha256"] == parent["observation_hashes"]["full"], f"{key} roll parent hash differs")
    if support == "estimated":
        require(row["execution"] == state["status"] == "estimate-only" and not probes
                and observed["status"] == "estimated" and state["assessment"] == "unresolved"
                and state.get("parent_lift_n") is None and row["counts"].get("process_starts", 0) == 0
                and a <= b and type(checked) in (int, float) and isfinite(checked) and checked*sign < 0,
                f"{key} estimate has measured authority, or lacks a finite forecast")
        close(margin, min(checked-a, b-checked), f"{key} forecast margin")
        require(margin < 0, f"{key} forecast hid the failed direction")
        return {"basis": "forecast_only", "assessment": "unresolved", "margin_deg": margin,
                "required_roll_deg": checked, "parent_lift_n": None, "pitch_deg": pitch}
    require(row["execution"] == "dispatched" and state["status"] == "supported"
            and state["parent_supported"] is True and state["sign"] == sign, f"{key} expected directly assessed setting")
    native = []
    for probe in probes:
        coeff = probe["loads"]["totals"]["coefficients"]
        deriv = probe["avl"]["stability"]["coefficients"]
        angle = radians(coeff["Alpha"])
        native.append({"helix": coeff["pb/2V"], "lift_n": probe["lift_n"], "roll_command_deg": coeff["roll"],
                       "pitch_command_deg": coeff["pitch"], "roll_coefficient": coeff["Cltot"],
                       "roll_control_per_deg": cos(angle)*deriv["Cld02"] - sin(angle)*deriv["Cnd02"]})
    verifier = Checks()
    base = parent["state"]
    audit_roll(verifier, state, native, {"lift_n": base["lift_n"], "pitch_command_deg": base["elevator_deg"],
                                       "status": base["status"]}, stops)
    require(not verifier.issues and state["assessment"] == "fail" and checked is None and margin < 0,
            f"{key} changed direct failure or signed evidence")
    require((not native) == (a > b), f"{key} analytical infeasibility versus failed native bracket")
    return {"basis": "empty_interval" if a>b else "failed_native_bracket", "assessment": "fail", "margin_deg": margin,
            "required_roll_deg": checked, "parent_lift_n": state["parent_lift_n"], "pitch_deg": pitch}


def roll_summary(cases, roll_rows, report, public_groups, records):
    published = report["requirements"]["W5"]
    signed_groups, edge_groups = defaultdict(dict), defaultdict(dict)
    for key, entry in roll_rows.items():
        row = records[key]
        speed, sign, edge = row["condition"]["speed_m_s"], row["sign"], row["edge"]
        signed_groups[speed, sign][key] = entry
        edge_groups[f"{speed:g} m/s, {sign:+d}, {edge}"][key] = entry
    governors = {(row["speed_m_s"], row["sign"]): row for row in published["signed_governors"]}
    require(governors.keys() == signed_groups.keys() and len(governors) == len(published["signed_governors"]),
            "B06 signed governor inventory")
    reported_global = published["governing_direct_setting"]
    winners, qualified, edges = {}, {}, {}
    for group, rows in signed_groups.items():
        direct = {key: row["margin_deg"] for key, row in rows.items() if cases[key]["support"] == "direct"}
        qualified.update(direct)
        winner = min(direct, key=lambda key: (direct[key], key))
        stated = governors[group]["governing"]
        published_group = governors[group]
        unavailable = set(rows) - direct.keys()
        ties = {key for key, margin in direct.items() if abs(margin-direct[winner]) <= 1e-10}
        require(stated["case_id"] == winner and stated["assessment"] == "fail"
                and published_group["coverage"] == ("partial" if unavailable else "complete")
                and set(published_group["unavailable_case_ids"]) == unavailable
                and len(published_group["unavailable_case_ids"]) == len(unavailable)
                and {row["case_id"] for row in published_group["ties"]} == ties and len(published_group["ties"]) == len(ties),
                f"{group} direct governor, tie or authority coverage")
        for row in [stated, *published_group["ties"]]:
            case = row["case_id"]
            require(row["assessment"] == "fail" and row["parent"] == records[case]["parent"]
                    and row["pitch_setting"] == records[case]["edge"], f"{case} direct group source or assessment")
            close(row["margin_deg"], direct[case], f"{case} recorded group margin")
        close(stated["margin_deg"], direct[winner], f"{group} directional margin")
        winners[f"{group[0]:g} m/s {group[1]:+d}"] = {"case_id": winner, "margin_deg": direct[winner]}
    global_key = min(qualified, key=lambda key: (qualified[key], key))
    native_count = sum(row["basis"] == "failed_native_bracket" for row in roll_rows.values())
    require(published["assessment"] == "unresolved" and published["primary_matrix_assessment"] == "fail"
            and published["requested_settings"] == 48 and published["tested_settings"] == native_count
            and reported_global[0] == global_key, "B06 W5 disposition, native coverage or global direct governor")
    close(reported_global[1], qualified[global_key], "B06 W5 global direct margin")
    require(edge_groups.keys() == public_groups.keys() and len(edge_groups) == 12, "B06 speed/sign/pitch coverage")
    for group, items in edge_groups.items():
        direct = {key: item["margin_deg"] for key, item in items.items() if cases[key]["support"] == "direct"}
        winner = min(direct, key=lambda key: (direct[key], key))
        public = public_groups[group]
        require(len(items) == public["requested"] == 4 and len(direct) == public["direct_margins"]
                and public["unresolved_authority"] == 0, f"{group} compact measured/forecast denominator")
        for field in ("diagnostic_governor", "supported_authority_governor"):
            item = public[field]
            require(item["case_id"] == winner and item["assessment"] == "fail" and item["parent_supported"] is True,
                    f"{group} compact measured governor lost its failure")
            close(item["margin_deg"], direct[winner], f"{group} compact measured margin")
        edges[group] = {"case_id": winner, "margin_deg": direct[winner], "direct_settings": len(direct),
                        "failure_basis": items[winner]["basis"]}
    return {"assessment": "unresolved", "primary_matrix_assessment": published["primary_matrix_assessment"],
            "global_governor": global_key, "global_margin_deg": qualified[global_key], "signed_governors": winners,
            "edge_governors": edges, "direct_settings": len(qualified), "native_settings": native_count,
            "analytical_empty_intervals": len(qualified)-native_count, "estimated_settings": 48-len(qualified)}


def metric_source(record, field):
    state = record["state"]
    if "." in field:
        check, name = field.split(".", 1)
        return record["checks"].get(check, {}).get(name)
    if field == "spiral_time_to_double_s":
        return record["checks"].get("W12", {}).get("evidence", {}).get("expected", {}).get(field)
    if state["status"] == "estimate-only" and field in {"pitch_deg", "travel_margin_deg", "required_roll_deg"}:
        return state["reduction_estimate"].get(field)
    return state.get(field)


def absent_metrics(rows, records, column, public_counts):
    count = Counter()
    missing = []
    for key, row in rows.items():
        for field, measurement in row["metrics"].items():
            status = measurement["status"]
            count[status] += 1
            if status != "missing":
                continue
            before, after = (measurement[part] for part in ("first", "second"))
            require(before is None or after is None, f"{key} {field} missing metric has two values")
            live = metric_source(records[key], field)
            expected = measurement[column]
            if expected is None:
                require(live is None, f"{key} {field} missing compact value has exact saved evidence")
            elif isinstance(expected, list):
                require(len(live) == len(expected), f"{key} {field} metric shape differs")
                for a,b in zip(live, expected, strict=True):
                    close(a, b, f"{key} {field} asymmetric retained vector")
            else:
                close(live, expected, f"{key} {field} asymmetric retained value")
            missing.append((key, field, "both" if before is None and after is None else "d" if before is None else "r"))
    require(count == public_counts and count.keys() == {"compared", "within", "missing"},
            "B06 numeric comparison denominator")
    return {"metric_status_counts": dict(count), "missing_by_arm": dict(Counter(row[2] for row in missing)),
            "missing_by_field": dict(Counter(row[1] for row in missing))}



def unqualified_vsm(vsm):
    condition = vsm["condition"]
    require(vsm["counts"]["supported_states"] == 7 and vsm["counts"]["attempted_states"] == 9
            and vsm["status"] == "operating_support_gap"
            and vsm["events"]["local"]["status"] == vsm["events"]["wing"]["status"] == "unresolved"
            and not condition["fins"] and condition["speed_ms"] == 8
            and condition["thrust_n"] == condition["elevon_deg"] == 0,
            "B06 bare VSM diagnostic was promoted or changed")


def audit_saved(attempt_id, saved):
    pairs, pair_reports, attempts = projection()
    attempt = attempts[attempt_id]
    arm, round_name = attempt["arm"], attempt["round"]
    column, position = ("first", 0) if arm == "d" else ("second", 1)
    compact = pairs[round_name]
    rows = identity.index(compact["matched_cases"], "d")
    records = saved["mission_result"]["records"]
    cases = identity.index(saved["cases"], "case_id")
    planned = identity.index(saved["plan_fingerprint_input"]["cases"], "case_id")
    require(records.keys() == rows.keys() and len(rows) == 155 and cases.keys() == planned.keys()
            and len(cases) == 159 and Counter(row["support"] for row in cases.values()) == COVERAGE[arm],
            "B06 exact saved roles or support denominator")
    for key, row in rows.items():
        record = records[key]
        require(row["r"] == key and row["physical_inputs_match"] is True
                and record["id"] == key and record["condition"] == planned[key]["condition"] == cases[key]["condition"]
                and cases[key]["support"] == row["support"][position], f"{key} B06 matched support or bound condition")
    report = saved["mission_result"]["report"]
    require(all(report["requirements"][key]["assessment"] == "unresolved" for key in ("W7", "W9", "W10", "P1"))
            and saved["geometry"]["installation"]["W9"] == "open" and saved["geometry"]["installation"]["model"] == "uncut"
            and saved["geometry"]["installation"]["cutout"]["required_disc_clearance_mm"] == 15
            and report["grid"]["proposed_station_m"] is None
            and all(guard["status"] == "unresolved" for guard in report["day_guards"].values()),
            "B06 physical decision authority or installation gap changed")
    require(all(cases[f"flow5.{phase}"]["support"] == "excluded"
                and cases[f"flow5.{phase}"]["reason_code"] == "flow5_geometry_unqualified" for phase in ("cruise", "climb"))
            and not saved["flow5"]["enabled"], "B06 deliberately excluded Flow5 diagnostic")
    unqualified_vsm(saved["vsm"])
    observed_pitch = {
        key: record if record["state"].get("aero_status", record["state"]["status"]) == "supported" else
        record | {"state": record["state"] | {"elevator_deg": None}}
        for key, record in records.items()
    }
    w3 = check_w3(observed_pitch, w3_limits(), report["requirements"])
    for key, record in records.items():
        exact = record["checks"].get("W3")
        compared = rows[key]["checks"][position].get("W3")
        require(compared == (None if exact is None else {field: exact.get(field) for field in CHECK_FIELDS}),
                f"{key} exact saved W3 verdict differs from paired projection")
        if exact is not None:
            for field in ("margin", "expected_margin", "worst_margin", "best_margin"):
                projection_row = rows[key]["metrics"].get(f"W3.{field}")
                if projection_row is not None:
                    exact_projection(projection_row, exact.get(field), column, f"{key} exact saved W3 {field}")
                else:
                    require(exact.get(field) is None, f"{key} compact W3 margin omitted")
    special = pitch_evidence(records, rows, column)
    quant, stops = saved["mission"]["quantities"], saved["mission"]["signed_control_stops_deg"]
    checker = Checks()
    _, _, cap = run_roll_basis(checker, report, quant, records, stops)
    w4 = report["requirements"]["W4"]
    governor = w4["governing_case"]
    room = w4["local_travel_deg"]
    require(not checker.issues and cap == 0 and w4["assessment"] == "unresolved" and w4["common_roll_deg"] is None
            and governor in room and room[governor] == min(room.values()),
            "B06 diagnostic mixing cap or qualified W4 authority changed")
    outcomes = {}
    for key, record in records.items():
        if record["phase"] != "roll":
            continue
        support = cases[key]["support"]
        result = roll_case(key, record, records[record["parent"]], planned[key], support, cap, stops)
        sources = cases[key]["source_ids"]
        if support == "estimated":
            require(sources == [record["parent"]], f"{key} terminal estimate cites a foreign parent")
        else:
            require(len(sources) == len(set(sources)) == len(record["state"]["attempts"])
                    == record["counts"].get("operating_points", 0), f"{key} direct evidence source/point denominator")
        for field in ("travel_margin_deg", "required_roll_deg", "parent_lift_n", "pitch_deg"):
            source = "margin_deg" if field == "travel_margin_deg" else field
            if field in rows[key]["metrics"]:
                exact_projection(rows[key]["metrics"][field], result[source], column, f"{key} saved signed projection {field}")
            else:
                require(result[source] is None, f"{key} compact projection dropped a signed metric")
        outcomes[key] = result
    expected_forecasts = FORECAST if arm == "r" else set()
    require({key for key, row in outcomes.items() if row["basis"] == "forecast_only"} == expected_forecasts,
            "B06 terminal estimate coverage")
    w5 = roll_summary(cases, outcomes, report, compact["signed_roll_governors"][position], records)
    metrics = absent_metrics(rows, records, column, pair_reports[round_name]["saved_comparison"]["metric_status_counts"])
    warnings = exact_warnings(saved, report)
    return {"attempt_id": attempt_id, "support": dict(Counter(row["support"] for row in cases.values())),
            "W3": w3, "conditional_high_mass_W3": special, "W4": {"cap_deg": cap, "assessment": w4["assessment"]},
            "W5": w5, "roll": outcomes, "missing": metrics, "warnings": warnings}


def exact_warnings(saved, report):
    warnings = identity.index(saved["warnings"], "id")
    require(len(warnings) == 11 and warnings["final_cad_clearance_pending"]["source_ids"] == ["geometry"],
            "B06 saved warning denominator")
    for phase in ("cruise", "climb"):
        require(warnings[f"flow5.{phase}-coverage"]["source_ids"] == [f"flow5.{phase}"], f"{phase} Flow5 exclusion warning source")
    for criterion, row in report["requirements"].items():
        owner = row["governing_direct_setting"][0] if criterion == "W5" else row.get("governing_case")
        warning = warnings[f"{criterion}-{row['assessment']}"]
        require(warning["requirement"] == criterion and warning["source_ids"] == ([owner] if owner else []),
                f"{criterion} B06 warning owning case or assessment")
    return {key: {"severity": row["severity"], "source_ids": row["source_ids"],
                  "reason_signature": sha256(json.dumps(row["reason"], ensure_ascii=True).encode()).hexdigest()}
            for key, row in warnings.items()}


def audit_pairs(summaries):
    results = {}
    for round_name in identity.ROUNDS:
        d, r = (summaries[f"b06-{round_name}-{arm}"] for arm in ("d", "r"))
        require(d["W3"]["assessment"] == r["W3"]["assessment"] == "fail"
                and d["W5"]["assessment"] == r["W5"]["assessment"] == "unresolved"
                and d["W4"] == r["W4"] and d["missing"] == r["missing"],
                f"{round_name} B06 physical outcomes or missing metric count changed")
        replaced = {}
        for key in sorted(FORECAST):
            direct, estimate = d["roll"][key], r["roll"][key]
            require(direct["assessment"] == "fail" and direct["basis"] == "failed_native_bracket"
                    and estimate["assessment"] == "unresolved" and estimate["basis"] == "forecast_only"
                    and direct["margin_deg"] < 0 and estimate["margin_deg"] < 0,
                    f"{key} B06 failure replaced by apparent supported pass")
            replaced[key] = {"direct_margin_deg": direct["margin_deg"], "forecast_margin_deg": estimate["margin_deg"],
                             "direct_assessment": "fail", "forecast_authority": "unresolved"}
        require(d["warnings"].keys() == r["warnings"].keys(), f"{round_name} B06 warning inventory changed")
        results[round_name] = {"replaced_failed_probes": replaced,
                               "changed_signed_governors": sorted(key for key, row in d["W5"]["signed_governors"].items()
                                                                  if row["case_id"] != r["W5"]["signed_governors"][key]["case_id"]),
                               "changed_edge_governors": sorted(key for key, row in d["W5"]["edge_governors"].items()
                                                                if row["case_id"] != r["W5"]["edge_governors"][key]["case_id"]),
                               "changed_saved_warning_keys": sorted(key for key in d["warnings"] if d["warnings"][key] != r["warnings"][key])}
    return results
