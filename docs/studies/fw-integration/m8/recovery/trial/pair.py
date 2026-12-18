"""Independent comparison of two completed public FW routine result records."""

import argparse
from collections import Counter, defaultdict
from functools import cache
import json
from math import isclose, isfinite
from pathlib import Path, PurePosixPath
import re
import runpy


M8 = Path(__file__).resolve().parents[2]
OUTER_FIELDS = ("phase", "mode", "context", "parent", "sign", "edge", "primary", "seed", "w4_nominal")
CONDITION_FIELDS = (
    "phase", "role", "speed_m_s", "speed_source", "mass_case", "day", "atmosphere", "placement",
    "battery_xyz_m", "battery_x_m", "power_mode", "climb_path_limit_deg", "climb_target_m_s",
    "parent_power_mode", "pitch_offset_deg", "pitch_setting", "signed_helix_target", "rationale", "diagnostic_basis",
    "native_reference_xyz_m",
)
STATUS_FIELDS = ("status", "aero_status", "assessment", "gap")
STUDY_PHASES = {"static", "launch", "cruise", "fast", "grid", "roll"}
TRIM_PHASES = {"launch", "cruise", "fast"}
PLACEMENT_FIELDS = ("battery_x_m", "battery_xyz_m", "mass_kg", "cg_xyz_m", "inertia_kg_m2")
V2_BINDING = {"configuration": "stock-direct-v2", "reductions": [], "powered": None, "roll": None,
              "direct_powered_method": "stock-avl-direct-delivered-thrust-v2"}
ROLL_RESIDUAL_LIMIT = 2e-5
SCALAR_FIELDS = ("elevator_deg", "electrical_power_w", "travel_margin_deg", "required_roll_deg")


def require(condition, label):
    if not condition:
        raise ValueError(label)


def numeric(value):
    return type(value) in (int, float) and isfinite(value)


def same(a, b):
    return isclose(a, b, abs_tol=1e-9, rel_tol=0) if numeric(a) and numeric(b) else a == b


def records(run):
    require(run["schema"] == "fw-routine-result-v1" and run["status"] == "completed"
            and run["kind"] == "mission" and run["parent_run_id"] is None and run["investigation"] is None, "expected a completed routine result without a parent run")
    require(run["mission"]["revision"] == run["mission_declaration"]["revision"] == run["revision"],
            "saved revision disagreement")
    method = run["configuration"]["id"]
    binding = run["bindings"].get("experiment")
    reduction = (run["mission_result"].get("identity_data") or {}).get("reduction") or {}
    require(run["engine"] == "fw-successor-routine-v1" and method in {"stock-direct-v1", "stock-direct-v2"}
            and run["bindings"]["engine"] == run["engine"] and run["bindings"]["configuration"] == run["configuration"],
            "expected the bound trial engine and stock-direct configuration")
    require(not reduction.get("switches") and not run.get("switches")
            and not (binding or {}).get("reductions"), "trial result uses reductions")
    require(binding == (V2_BINDING if method == "stock-direct-v2" else None), "wrong direct method binding")
    require(PurePosixPath(run["design_folder"].replace("\\", "/")).name == "flying-wing-1", "expected FW1 design")
    cases = {row["case_id"]: row for row in run["cases"]}
    rows = run["mission_result"]["records"]
    require(len(cases) == len(run["cases"]), "duplicate summary case ID")
    require({key for key, case in cases.items() if case["category"] in STUDY_PHASES} == rows.keys(),
            "summary and saved mission inventories disagree")
    mission = run["mission"]
    placements = {(context["id"], place["id"]): place
                  for context in (mission["primary"], *mission["variations"]) for place in context["placements"]}
    for key, row in rows.items():
        require(row["id"] == key and cases[key]["condition"] == row["condition"]
                and cases[key]["category"] == row["phase"] and cases[key]["mode"] == row["mode"], f"{key} summary and saved row disagree")
        condition = row["condition"]
        place = placements.get((row["context"], condition["placement"]))
        require(place is not None and all(place[field] == condition[field] for field in PLACEMENT_FIELDS),
                f"{key} case placement or derived state disagrees with mission")
        require(row["execution"] != "estimate-only" and cases[key]["support"] != "estimated",
                f"{key} trial result uses estimated work")
    return rows, cases


def roll_basis(row):
    state = row["state"]
    if (row["execution"] != "dispatched" or not numeric(state.get("travel_margin_deg"))
        or not state.get("available_roll_range_deg")):
        return "unavailable"
    low, high = state["available_roll_range_deg"]
    if not all(map(numeric, (low, high))):
        return "unavailable"
    attempts = state.get("attempts") or []
    command = state.get("required_roll_deg")
    endpoints = state.get("endpoint_residuals")
    if low > high:
        if not attempts and command is None and endpoints is None and same(high - low, state["travel_margin_deg"]):
            return "empty_interval"
    elif attempts and all(attempt.get("status") == "supported" for attempt in attempts):
        if command is None and endpoints and len(endpoints) == 2 and all(map(numeric, endpoints)):
            if (endpoints[0] * endpoints[1] > 0 and min(map(abs, endpoints)) > ROLL_RESIDUAL_LIMIT
                    and state["travel_margin_deg"] < 0):
                return "native_no_bracket"
        elif (numeric(command) and low <= command <= high and endpoints is None
              and numeric(state.get("roll_residual")) and abs(state["roll_residual"]) <= ROLL_RESIDUAL_LIMIT
              and same(state["travel_margin_deg"], min(command - low, high - command))):
            return "native_balanced"
    return "unavailable"


def paired_metric(a, b, field, blocked=None):
    first, second = (row["state"].get(field) for row in (a, b))
    if blocked is None and not all(map(numeric, (first, second))):
        blocked = "missing_measurement"
    return {"parent": first, "edit": second, "delta": None if blocked else second - first, "blocked": blocked}


def supported(row, case):
    return row["state"]["status"] == "supported" and case["support"] in {"direct", "marginal"}


def roll_authority(row, rows, cases, basis):
    parent = rows.get(row["parent"])
    expected = "pass" if basis == "native_balanced" else "fail"
    return (basis != "unavailable" and parent is not None and row["id"].startswith(f'{parent["id"]}.roll.')
            and supported(row, cases[row["id"]]) and supported(parent, cases[parent["id"]])
            and row["state"].get("parent_supported") is True and row["state"].get("assessment") == expected
            and bool(parent["observation_hashes"].get("full"))
            and row["state"].get("parent_state_sha256") == parent["observation_hashes"]["full"])


def pair_row(a, b, case_a, case_b, authority):
    condition_a, condition_b = (row["condition"] for row in (a, b))
    changed = [key for key in OUTER_FIELDS if a.get(key) != b.get(key)]
    changed += [f"condition.{key}" for key in CONDITION_FIELDS if condition_a.get(key) != condition_b.get(key)]
    checks = [{key: {field: check.get(field) for field in ("assessment", "conditional", "evidence_resolved")}
               for key, check in row.get("checks", {}).items()} for row in (a, b)]
    support = [{**{key: row["state"].get(key) for key in STATUS_FIELDS}, "case_support": case["support"],
                "execution": row["execution"], "dispatch_gap": row["dispatch_gap"],
                "profile": (row["state"].get("profile") or {}).get("coverage")}
               for row, case in ((a, case_a), (b, case_b))]
    derived_changes = {key: [condition_a.get(key), condition_b.get(key)]
                       for key in ("mass_kg", "cg_xyz_m", "inertia_kg_m2", "reference")
                       if condition_a.get(key) != condition_b.get(key)}
    changed_values = {key: [a.get(key), b.get(key)] for key in OUTER_FIELDS if key in changed}
    changed_values |= {f"condition.{key}": [condition_a.get(key), condition_b.get(key)]
                       for key in CONDITION_FIELDS if f"condition.{key}" in changed}
    entry = {"condition_changes": changed, "condition_values": changed_values, "derived_changes": derived_changes,
             "support": support,
             "checks": checks, "metrics": {}}
    if changed:
        return entry
    if a["phase"] in TRIM_PHASES:
        blocked = None if supported(a, case_a) and supported(b, case_b) else "unsupported_operating_state"
        entry["metrics"] = {field: paired_metric(a, b, field, blocked) for field in SCALAR_FIELDS[:2]}
    if a["phase"] == "roll":
        bases = [roll_basis(row) for row in (a, b)]
        entry["roll"] = {"sign": a["sign"], "edge": a["edge"], "parent": a["parent"], "basis": bases}
        blocked = None
        if bases[0] != bases[1]:
            blocked = "different_roll_margin_basis"
        elif not all(authority):
            blocked = "unsupported_roll_authority"
        entry["metrics"]["travel_margin_deg"] = paired_metric(a, b, "travel_margin_deg", blocked)
    return entry


def roll_groups(rows, cases):
    groups = defaultdict(list)
    for key, row in rows.items():
        if row["phase"] == "roll":
            group = (row["condition"]["speed_m_s"], row["sign"], row["edge"])
            basis = roll_basis(row)
            state = row["state"]
            groups[group].append({
                "case_id": key, "basis": basis, "margin_deg": state.get("travel_margin_deg"),
                "assessment": state.get("assessment"), "parent_supported": state.get("parent_supported"),
                "supported_authority": roll_authority(row, rows, cases, basis),
            })
    return groups


def minimum_cases(group):
    minimum = min((entry["margin_deg"] for entry in group), default=None)
    return [entry for entry in group if same(entry["margin_deg"], minimum)]


def roll_limiters(groups):
    return [{"speed_m_s": speed, "sign": sign, "edge": edge, "requested": len(group),
             "available": sum(entry["basis"] != "unavailable" for entry in group),
             "unresolved_authority": [entry["case_id"] for entry in group if not entry["supported_authority"]],
             "minima_by_basis": {basis: minimum_cases([entry for entry in group
                                                      if entry["supported_authority"] and entry["basis"] == basis])
                                 for basis in ("empty_interval", "native_no_bracket", "native_balanced")}}
            for (speed, sign, edge), group in groups.items()]


def trim_limiters(rows, cases):
    eligible = {key: abs(row["state"]["elevator_deg"]) for key, row in rows.items()
                if row["phase"] in TRIM_PHASES and supported(row, cases[key])
                and numeric(row["state"].get("elevator_deg"))}
    maximum = max(eligible.values(), default=None)
    return {"supported_cases": len(eligible), "absolute_command_deg": maximum,
            "case_ids": sorted(key for key, angle in eligible.items() if same(angle, maximum))}


@cache
def historical_inputs():
    replay = runpy.run_path(str(M8 / "edit/replay.py"))
    captures, _ = replay["load"]()
    _, roster, _ = replay["bind_run"](*captures[0])
    return replay, captures, frozenset(roster)


def compare_saved(parent, edit, sections_sha256=None):
    """Return evidence for a matched-model comparison using the observed result schema."""
    require(parent["revision"] != edit["revision"] and parent["run_id"] != edit["run_id"]
            and parent["plan_fingerprint"] != edit["plan_fingerprint"]
            and parent["input_hashes"]["sections.json"] != edit["input_hashes"]["sections.json"],
            "parent and edit require distinct revision, run, plan and sections")
    require(parent["engine"] == edit["engine"] and parent["configuration"] == edit["configuration"]
            and parent["bindings"]["solver"] == edit["bindings"]["solver"]
            and all(parent["input_hashes"][key] == edit["input_hashes"][key]
                    for key in ("workbook.xlsx", "catalog", "intent.yaml"))
            and {**parent["mission_declaration"], "revision": edit["revision"]} == edit["mission_declaration"],
            "parent and edit comparison basis differs")
    (left, cases_a), (right, cases_b) = map(records, (parent, edit))
    _, captures, expected = historical_inputs()
    if sections_sha256 is None:
        sections_sha256 = [capture[2]["input_hashes"]["sections.json"] for capture in captures]
    for label, run, section in zip(("parent", "edit"), (parent, edit), sections_sha256, strict=True):
        require(re.fullmatch(r"[0-9a-f]{64}", section)
                and run["input_hashes"]["sections.json"] == run["bindings"]["input_hashes"]["sections.json"] == section,
                f"{label} sections digest differs from expected B06 input")
    observed = left.keys() | right.keys()
    require(observed == expected,
            f"B06 roster union differs, omitted in both: {sorted(expected - observed)}, extra: {sorted(observed - expected)}")
    pairs = {}
    for key in sorted(left.keys() & right.keys()):
        a, b = left[key], right[key]
        authority = [roll_authority(row, rows, cases, roll_basis(row))
                     for row, rows, cases in ((a, left, cases_a), (b, right, cases_b))
                     if row["phase"] == "roll"]
        pairs[key] = pair_row(a, b, cases_a[key], cases_b[key], authority)
    return {
        "runs": [{key: run[key] for key in ("revision", "run_id", "plan_fingerprint", "configuration")}
                 for run in (parent, edit)],
        "matched_conditions": sum(not row["condition_changes"] for row in pairs.values()),
        "condition_mismatches": {key: row["condition_changes"] for key, row in pairs.items() if row["condition_changes"]},
        "parent_only": sorted(left.keys() - right.keys()), "edit_only": sorted(right.keys() - left.keys()),
        "pairs": pairs,
        "trim_limiters": [trim_limiters(rows, cases) for rows, cases in ((left, cases_a), (right, cases_b))],
        "signed_limiters": [roll_limiters(roll_groups(rows, cases)) for rows, cases in ((left, cases_a), (right, cases_b))],
        "case_support_counts": [dict(Counter(case["support"] for case in cases.values())) for cases in (cases_a, cases_b)],
        "diagnostics": [{key: {"support": case["support"], "reason": case["reason"]}
                         for key, case in cases.items() if key not in rows}
                        for rows, cases in ((left, cases_a), (right, cases_b))],
        "warnings": [run["warnings"] for run in (parent, edit)],
    }


def verify_m7_governors(actual, groups, label):
    expected = {f"{speed:g} m/s, {sign:+d}, {edge}": group for (speed, sign, edge), group in groups.items()}
    require(actual.keys() == expected.keys(), f"{label} signed group inventory")
    for key, group in expected.items():
        shown = actual[key]
        available = [entry for entry in group if entry["basis"] != "unavailable"]
        authority = [entry for entry in available if entry["supported_authority"]]
        require((shown["requested"], shown["direct_margins"], shown["unresolved_authority"])
                == (len(group), len(available), len(available) - len(authority)), f"{label} {key} signed coverage")
        for category, eligible in (("diagnostic_governor", available), ("supported_authority_governor", authority)):
            governor = shown[category]
            candidates = minimum_cases(eligible)
            require((not candidates and governor is None) or any(
                governor is not None and all(same(governor[field], entry[field]) for field in (
                    "case_id", "margin_deg", "assessment", "parent_supported",
                )) for entry in candidates
            ), f"{label} {key} {category}")


def verify_m7_comparison(comparison, view, runs):
    """Check historical M7 readout against the saved evidence and surface misleading arithmetic."""
    require(comparison["schema"] == "fw-m7-public-comparison-v1", "unrecognized M7 comparison")
    shape = comparison["shape"]
    for label, run in zip(("first", "second"), runs, strict=True):
        stated = shape[label]
        rows, cases = records(run)
        require((stated["label"], stated["revision"], stated["configuration"]) ==
                (run["run_id"], run["revision"], run["configuration"]), f"{label} shown identity")
        index = 0 if label == "first" else 1
        verify_m7_governors(shape["signed_roll_governors"][index], roll_groups(rows, cases), label)
        require(shape[f"{label}_cases"] == len(rows), f"{label} shown case count")
    require(shape["first_only"] == view["parent_only"] and shape["second_only"] == view["edit_only"]
            and shape["matching_logical_roles"] == len(view["pairs"])
            and shape["compatible_physical_inputs"] == view["matched_conditions"], "shown comparison coverage")
    shown = {row["first_id"]: row for row in shape["pairs"]}
    require(shown.keys() == view["pairs"].keys() and len(shown) == len(shape["pairs"]), "shown paired IDs")
    discrepancies = []
    verified_metrics = Counter()
    rows_a, rows_b = (run["mission_result"]["records"] for run in runs)
    for key, summary in view["pairs"].items():
        row = shown[key]
        saved = (rows_a[key], rows_b[key])
        require(row["second_id"] == key and row["matched_operating_inputs"] is (not summary["condition_changes"])
                and row["phase"] == saved[0]["phase"] and row["mode"] == saved[0]["mode"],
                f"{key} shown condition pairing")
        for index in (0, 1):
            for field in STATUS_FIELDS:
                require(row["support"][index][field] == summary["support"][index][field], f"{key} shown {field}")
            require(row["execution"][index] == saved[index]["execution"]
                    and row["declared_gaps"][index] == saved[index]["dispatch_gap"], f"{key} shown execution")
            require(row["profile_coverage"][index] == summary["support"][index]["profile"], f"{key} shown profile")
            shown_checks = {name: {field: check[field] for field in ("assessment", "conditional", "evidence_resolved")}
                            for name, check in row["checks"][index].items()}
            require(shown_checks == summary["checks"][index], f"{key} shown decisions")
        if "roll" in summary:
            require(row["roll"] == {k: summary["roll"][k] for k in ("sign", "edge", "parent")}, f"{key} shown roll role")
        if summary["condition_changes"]:
            require(not row["metrics"], f"{key} shows values for unmatched conditions")
            continue
        if rows_a[key]["phase"] not in TRIM_PHASES | {"roll"}:
            continue
        for field in SCALAR_FIELDS:
            measure = row["metrics"].get(field)
            endpoints = [item["state"].get(field) for item in saved]
            if measure is None:
                probed_roll = field == "required_roll_deg" and any(
                    item["phase"] == "roll" and item["state"].get("attempts") and item["state"]["status"] == "supported"
                    for item in saved
                )
                require(not probed_roll and all(value is None for value in endpoints), f"{key} omitted {field}")
                continue
            require(all(same(measure[name], value) for name, value in zip(("first", "second"), endpoints, strict=True)),
                    f"{key} shown {field} endpoints")
            delta = endpoints[1] - endpoints[0] if all(map(numeric, endpoints)) else None
            require(same(measure.get("difference"), delta), f"{key} shown {field} difference")
            verified_metrics[field] += 1
            blocked = summary["metrics"].get(field, {}).get("blocked")
            if delta is not None and blocked:
                discrepancies.append({"case_id": key, "field": field, "historical_difference": delta, "reason": blocked})
    return {"verified_metric_rows": dict(verified_metrics), "historical_differences_to_withhold": discrepancies}


def historical_replay():
    replay, captures, _ = historical_inputs()
    replay["bind_run"](*captures[1])
    runs = tuple(capture[2] for capture in captures)
    raw = replay["verified"](replay["git_blob"](replay["REGIONAL"]),
                            "9e0db8f257091ae6a4555abb52f54553bc9606f24011d33cd9fb3ba87bc7996c", "M7 comparison")
    comparison = json.loads(raw)
    view = compare_saved(*runs)
    view["m7_readout_check"] = verify_m7_comparison(comparison, view, runs)
    regions = comparison["proposal_evidence"]
    old, new = (capture[0] for capture in captures)
    _, joints = replay["geometry_pair"](old, new)
    matched = {key: tuple(run["mission_result"]["records"][key] for run in runs)
               for key, row in view["pairs"].items() if not row["condition_changes"]}
    view["reported_outer_share_delta_percentage_points"] = replay["loading_checked"](regions, joints, matched)
    return view


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("saved_results", nargs="*", type=Path, metavar="RESULT_JSON",
                        help="optional parent and edit result JSON, in that order")
    parser.add_argument("--sections-sha256", nargs=2, metavar=("PARENT_SHA256", "EDIT_SHA256"),
                        help="expected sections digests from a separately verified public export pair")
    args = parser.parse_args()
    if len(args.saved_results) not in (0, 2):
        parser.error("provide both saved results or use the pinned public replay with no arguments")
    if args.sections_sha256 and not args.saved_results:
        parser.error("explicit sections digests require two saved results")
    if args.saved_results:
        view = compare_saved(*(json.loads(path.read_bytes()) for path in args.saved_results),
                             sections_sha256=args.sections_sha256)
    else:
        view = historical_replay()
    print(json.dumps(view, allow_nan=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
