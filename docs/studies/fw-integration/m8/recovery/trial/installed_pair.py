"""Replay the compact public K7 installed B06 comparison without PlaneOpt."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import isclose, isfinite
from pathlib import Path
from subprocess import check_output


REV = "91be7259"
PREFLIGHT = "docs/studies/fw-integration/m7/recovery/b06-trial/preflight"
ROOT = Path(__file__).resolve().parents[6]
SIDES = ("baseline", "edited")
REVISIONS = {"baseline": "b06", "edited": "b06m7"}
NON_OPERATING = {"geometry", "vsm", "flow5"}
ATMOSPHERE = ("pressure_pa", "temperature_k", "density_kg_m3", "dynamic_viscosity_pa_s")
CONDITION = (
    "phase", "mass_case", "placement", "speed_m_s", "battery_x_m", "battery_xyz_m",
    "climb_path_limit_deg", "climb_target_m_s", "role", "power_mode",
)
ROLL_CONDITION = (
    "parent_power_mode", "diagnostic_basis", "pitch_setting", "pitch_offset_deg", "signed_helix_target",
)
INSTALLED = ("mass_kg", "cg_xyz_m", "inertia_kg_m2", "reference")
EMPTY = "empty signed travel interval (upper minus lower bound)"
SHORTFALL = "signed travel does not bracket balance (equivalent command shortfall)"
LOAD = "Wind-axis lift integrated over the outer 40% of the shared projected main-wing span, at each revision's own trim"


def require(condition, context):
    if not condition:
        raise ValueError(context)


def close(left, right):
    return isfinite(left) and isfinite(right) and isclose(left, right, rel_tol=0, abs_tol=1e-10)


def git_bytes(name):
    return check_output(["git", "show", f"{REV}:{PREFLIGHT}/{name}"], cwd=ROOT)


def load_evidence():
    stem = "b06-washout-comparison"
    raw, verified, scope = (git_bytes(f"{stem}.{kind}.json") for kind in ("raw", "verified", "scopes"))
    run, review, receipt = map(json.loads, (raw, verified, scope))
    for kind, content in (("raw", raw), ("verified", verified)):
        require(sha256(content).hexdigest() == receipt[f"{kind}_sha256"], f"{kind} blob digest")
    require(review["comparison_sha256"] == receipt["raw_sha256"], "checker input digest")

    approval = json.loads(git_bytes("approval-observed-exit.json"))
    for side, revision in REVISIONS.items():
        inputs = run[side]["run"]["input_hashes"]
        approved = approval["source"]["revisions"][revision]
        preview = approval["previews"][f"{revision}-stock-direct-v2"]
        require(run[side]["mission_sha256"] == preview["mission_sha256"]
                and all(inputs[f"{key}.json"] == approved[f"{key}_sha256"] for key in ("candidate", "sections")),
                f"{revision}: approved mission and geometry")

    parent = json.loads(git_bytes("b06-parent-postcheck.json"))
    edit = json.loads(git_bytes("b06m7-v2-postcheck.json"))
    arms = {"baseline": parent["arms"]["v2"], "edited": edit["arms"]["edit"]}
    require(parent["installed_wheel_sha256"] == edit["installed_wheel_sha256"], "wheel digest")
    points = {}
    for side, arm in arms.items():
        point_receipt = arm["points"]
        content = git_bytes(point_receipt["file"])
        require(sha256(content).hexdigest() == point_receipt["sha256"], f"{side} point blob digest")
        rows = [json.loads(line) for line in content.splitlines()]
        points[side] = {p["case_id"]: p for p in rows}
        require(len(points[side]) == len(rows) == point_receipt["rows"], f"{side} case uniqueness")
    return run, review, receipt, arms, points


def physical_condition(condition, category):
    keys = CONDITION + (ROLL_CONDITION if category == "roll" else ())
    result = {key: condition[key] for key in keys}
    result["atmosphere"] = {key: condition["atmosphere"][key] for key in ATMOSPHERE}
    result["reference_axes"] = condition["reference"]["coordinates"]
    return result


def match_cases(raw, points):
    inventories = {side: {} for side in SIDES}
    for row in raw["matched"]:
        for side in SIDES:
            case = row[side]
            case_id = case["case_id"]
            require(case_id not in inventories[side], f"{side} duplicate case {case_id}")
            inventories[side][case_id] = case
    for side in SIDES:
        for row in raw["unmatched"][side]:
            case = row["case"]
            case_id = case["case_id"]
            require(case_id not in inventories[side], f"{side} duplicate case {case_id}")
            inventories[side][case_id] = case

    indices, unmatched = {}, {}
    for side, inventory in inventories.items():
        require(inventory.keys() == points[side].keys(), f"{side} case inventory")
        index, excluded = {}, {}
        for case_id, endpoint in inventory.items():
            point = points[side][case_id]
            condition, category = endpoint["condition"], point["category"]
            require(all(condition[key] == value for key, value in point["condition"].items()),
                    f"{side} saved physical input: {case_id}")
            if category in NON_OPERATING:
                excluded[case_id] = "non_operating_case"
                continue
            key = json.dumps(physical_condition(condition, category), sort_keys=True)
            require(key not in index, f"{side} ambiguous physical match: {case_id}")
            index[key] = case_id
        unmatched[side] = excluded
        indices[side] = index

    base, edit = (indices[side] for side in SIDES)
    pairs = {(base[key], edit[key]) for key in base.keys() & edit.keys()}
    for side, other in (("baseline", "edited"), ("edited", "baseline")):
        unmatched[side].update({indices[side][key]: "no_matching_condition"
                                for key in sorted(indices[side].keys() - indices[other].keys())})
    return pairs, unmatched


def endpoint(value, basis):
    return {"value": value, "basis": basis, "supported": value is not None}


def compare(left, right, units):
    status, delta = "unavailable", None
    if left["supported"] and right["supported"]:
        status = "incompatible"
        if left["basis"] == right["basis"]:
            status, delta = "matched", right["value"] - left["value"]
    return {"baseline": left, "edited": right, "status": status, "units": units, "delta": delta}


def check_item(expected, actual, context):
    require(expected.keys() == actual.keys(), f"{context}: fields")
    for key, value in expected.items():
        observed = actual[key]
        if isinstance(value, dict):
            check_item(value, observed, f"{context}/{key}")
        elif type(value) is float:
            require(type(observed) in (int, float) and close(value, observed), f"{context}/{key}")
        else:
            require(value == observed, f"{context}/{key}")


def roll_endpoint(point):
    state, case_id = point["state"], point["case_id"]
    sign = -1 if ".minus." in case_id else 1
    require(state["sign"] == sign and sign * state["helix"] > 0, f"{case_id}: signed target")
    require(state["assessment"] == "fail" and state["parent_supported"], f"{case_id}: expected modeled failure")
    lower, upper = state["available_roll_range_deg"]
    if upper < lower:
        margin = upper - lower
        require(close(margin, state["travel_margin_deg"]) and not state.get("endpoint_residuals"),
                f"{case_id}: empty interval evidence")
        return endpoint(margin, EMPTY)

    left, right = state["endpoint_residuals"]
    require(left * right > 0 and state["travel_margin_deg"] < 0, f"{case_id}: non-bracketing evidence")
    return endpoint(state["travel_margin_deg"], SHORTFALL)


def saved_metrics(point):
    category, state = point["category"], point["state"]
    mode = point["condition"]["power_mode"]
    require(point["reader"]["observation_verified"], f"{point['case_id']}: reader observation")
    if category == "roll":
        return {"signed_roll_travel_margin_deg": roll_endpoint(point)}
    values = {}
    if category in {"launch", "cruise", "fast"}:
        trim = state.get("elevator_deg")
        values["pitch_trim_deg"] = endpoint(trim, f"{mode} equilibrium symmetric command")
        values["pitch_trim_deg"]["supported"] &= point["reader"]["status"] == "supported"
    if mode != "off":
        power = state["propulsion"]
        value = power["electrical_power_w"] if power["electrical_equilibrium_supported"] else None
        require(value == state.get("electrical_power_w"), f"{point['case_id']}: modeled power binding")
        values["electrical_power_w"] = endpoint(value, f"{mode} modeled electrical input")
    return values


def load_metric(report, case_points):
    endpoints = []
    common = min(report[side]["span_m"] for side in SIDES)
    require(close(common, report["common_semispan_m"]) and close(common * 0.6, report["outer_start_y_m"]),
            "load integration bounds")
    for side in SIDES:
        data = report[side]
        case_id = case_points[side]["case_id"]
        require(data["evidence_id"] == f"{case_id}:native-strips"
                and data["evidence_id"] in case_points[side]["evidence_ids"], f"{side} load evidence link")
        require(data["status"] == "available" and close(data["integrated_span_m"], common),
                f"{side} load integration support")
        total, outer = data["main_wing_lift_n"], data["outer_lift_n"]
        require(0 < outer < total and abs(data["closure_residual_n"]) < 0.001, f"{side} load force closure")
        share = 100 * outer / total
        require(close(share, data["outer_share_pct"]), f"{side} load force ratio")
        endpoints.append(endpoint(share, LOAD))
    expected = compare(*endpoints, "percentage points")
    check_item(expected, report["outer_share"], "load share")
    return expected


def mask_evidence_paths(record):
    # The portable postcheck replaces selected result-relative links.
    if isinstance(record, dict):
        return {key: ({name: "[local path removed]" for name in value} if key == "evidence_links"
                      else mask_evidence_paths(value)) for key, value in record.items()}
    if isinstance(record, list):
        return [mask_evidence_paths(value) for value in record]
    return record


def verify_arm(comparison, postcheck, points, revision):
    run = comparison["run"]
    identity = postcheck["identity"]
    require(run["revision"] == revision and run["configuration"]["id"] == "stock-direct-v2"
            and run["engine"] == "fw-successor-routine-v1" and run["status"] == "completed"
            and run["parent_run_id"] is None and run["kind"] == "mission",
            f"{revision}: installed mission type")
    require(identity == {
        "avl_sha256": run["solver"]["executable_sha256"], "configuration": run["configuration"]["id"],
        "configuration_fingerprint": run["configuration"]["fingerprint"], "model_sha256": run["model_sha256"],
        "plan_fingerprint": comparison["plan_fingerprint"], "result_sha256": comparison["result_sha256"],
        "revision": run["revision"], "run_id": run["run_id"],
    }, f"{revision}: postcheck identity")
    for case_id, point in points.items():
        require(point["run_id"] == identity["run_id"], f"{case_id}: saved run ownership")
        if point["category"] not in NON_OPERATING:
            require(point["source"]["owner_case_id"] == case_id
                    and point["source"]["record"]["pointer"] == f"/mission_result/records/{case_id}",
                    f"{case_id}: record link")
    for field in ("installation", "cg", "margins"):
        require(comparison[field] == postcheck[field], f"{revision}: {field} projection")
    for field, source in (("warnings", "warnings"), ("cruise_stability", "stability")):
        require(mask_evidence_paths(comparison[field]) == postcheck[source], f"{revision}: {field} projection")
    for req, summary in postcheck["requirements"].items():
        full = comparison["requirements"][req]
        require(all(full[key] == value for key, value in summary.items()), f"{revision}: {req} projection")
    for req, summary in comparison["cruise_stability"].items():
        checks = [point["checks"][req] for point in points.values() if req in point["checks"]]
        require(Counter(check["assessment"] for check in checks)["fail"] == summary["counts"]["fail"]
                and len(checks) == summary["counts"]["applicable"], f"{revision}: {req} support")
    require(Counter(p["planned_support"] for p in points.values()) == postcheck["case_support_counts"],
            f"{revision}: planned support inventory")


def replay(raw, verified, scope, arms, points):
    require(raw["delta_convention"] == "edited minus baseline" and raw["warnings"] == verified["warnings"],
            "comparison header")
    for stage in ("compare", "verify"):
        receipt = scope[stage]
        require(receipt["original_wait"] == receipt["unit_wait"] == 0, f"{stage}: original waits")
        require(all(len(receipt[key]) == 64 and all(c in "0123456789abcdef" for c in receipt[key])
                    for key in ("terminal_sha256", "closure_sha256")), f"{stage}: closure binding")
    require(arms["baseline"]["identity"]["plan_fingerprint"] != arms["edited"]["identity"]["plan_fingerprint"]
            and raw["baseline"]["mission_sha256"] != raw["edited"]["mission_sha256"], "distinct plan and mission bindings")
    for side in SIDES:
        identity = arms[side]["identity"]
        require({key: identity[key] for key in ("run_id", "result_sha256")} == verified["inputs"][side]
                == scope["inputs"][side], f"{side}: saved identity")
        verify_arm(raw[side], arms[side], points[side], REVISIONS[side])
    for key in ("avl_sha256", "configuration_fingerprint", "model_sha256"):
        require(arms["baseline"]["identity"][key] == arms["edited"]["identity"][key],
                f"{key}: shared installed package binding")
    for key in ("candidate.json", "definition.json"):
        require(raw["baseline"]["run"]["input_hashes"][key] != raw["edited"]["run"]["input_hashes"][key],
                f"{key}: revision-specific geometry binding")

    pairs, unmatched = match_cases(raw, points)
    reported = {tuple(row[side]["case_id"] for side in SIDES): row for row in raw["matched"]}
    checked = {tuple(row["cases"][side] for side in SIDES): row for row in verified["matched"]}
    require(reported.keys() == checked.keys() == pairs
            and len(pairs) == len(raw["matched"]) == len(verified["matched"])
            == raw["matched_count"] == scope["matched_cases"], "reported matched roster")
    for side in SIDES:
        expected = unmatched[side]
        check = {r["case_id"]: r["reason"] for r in verified["unmatched"][side]}
        report = {r["case"]["case_id"]: r["reason"] for r in raw["unmatched"][side]}
        require(expected == check == report and len(expected) == len(verified["unmatched"][side])
                == len(raw["unmatched"][side]) == scope["unmatched_cases"][side], f"{side}: unmatched roster")

    deltas, coverage, changed_basis = defaultdict(dict), Counter(), {}
    load_forces = {}
    units = {"pitch_trim_deg": "deg", "electrical_power_w": "W", "signed_roll_travel_margin_deg": "deg"}
    for pair in sorted(pairs):
        row, proof = reported[pair], checked[pair]
        saved = {side: points[side][case_id] for side, case_id in zip(SIDES, pair)}
        case_id = pair[0]
        phase = saved["baseline"]["category"]
        mode = "roll" if phase == "roll" else saved["baseline"]["condition"]["power_mode"]
        require(row["phase"] == proof["phase"] == phase and row["mode"] == proof["mode"] == mode,
                f"{case_id}: phase/mode")
        for side in SIDES:
            require(physical_condition(row[side]["condition"], phase) == row["matched_condition"],
                    f"{case_id}: reported condition")
            require(all(row[side][key] == value for key, value in saved[side]["reader"].items())
                    and row[side]["evidence_ids"] == saved[side]["evidence_ids"], f"{case_id}: reader evidence")
            if phase == "roll":
                state = saved[side]["state"]
                require(all(value == state[key] for key, value in row[side]["roll"].items())
                        and state["helix"] == row["matched_condition"]["signed_helix_target"],
                        f"{case_id}: saved signed endpoints")
        installed = {key: {side: row[side]["condition"][key] for side in SIDES} for key in INSTALLED}
        require(row["installed_input_changes"] == proof["installed_input_changes"] == installed, f"{case_id}: installed inputs")
        left, right = (saved_metrics(saved[side]) for side in SIDES)
        expected = {key: compare(left[key], right[key], units[key]) for key in left}
        check_item(expected, row["metrics"], f"{case_id}: comparison metric")
        check_item(expected, proof["metrics"], f"{case_id}: verified metric")
        require(bool(row.get("load_distribution")) == bool(proof["load_distribution"]) == (phase == "cruise"),
                f"{case_id}: load coverage")
        if phase == "cruise":
            load = proof["load_distribution"]
            expected["outer_share"] = load_metric(load, saved)
            check_item(load, row["load_distribution"], f"{case_id}: raw load distribution")
            load_forces[case_id] = {key: load["edited"][key] - load["baseline"][key]
                                    for key in ("main_wing_lift_n", "outer_lift_n")}
        for key, metric in expected.items():
            coverage[key] += sum(metric[side]["supported"] for side in SIDES)
            if metric["status"] == "incompatible":
                changed_basis[case_id] = {side: metric[side] for side in SIDES}
            if metric["status"] == "matched":
                basis = metric["baseline"]["basis"] if key == "signed_roll_travel_margin_deg" else key
                deltas[basis][case_id] = metric["delta"]
    require(coverage == verified["verified_supported_values"] == scope["verified_supported_values"],
            "metric support totals")
    return {
        "matched": len(pairs), "unmatched": unmatched, "supported_values": dict(coverage),
        "deltas": deltas, "changed_basis": changed_basis, "load_forces": load_forces,
    }


if __name__ == "__main__":
    summary = replay(*load_evidence())
    summary["deltas"] = {
        key: {
            "count": len(values), "increased": sum(delta > 0 for delta in values.values()),
            "tied": sum(delta == 0 for delta in values.values()),
            "minimum": min(values.items(), key=lambda row: row[1]),
            "maximum": max(values.items(), key=lambda row: row[1]),
        }
        for key, values in summary["deltas"].items()
    }
    summary["load_forces"] = {case_id: values for case_id, values in summary["load_forces"].items()
                              if case_id.startswith("warm-expected") and case_id.endswith(".level")}
    print(json.dumps(summary, indent=2))
