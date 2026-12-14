"""Attributed display and matched comparisons for immutable development evidence."""

import json
from math import isfinite

from .mvp_fw_development_catalog import summarize_category
from .mvp_server import condition_differences


_VALUES = (
    "value", "limit", "expected_margin", "worst_margin", "best_margin", "required_range", "required_range_deg",
    "model_band", "model_band_deg", "expected_fraction", "fractions", "duration_s", "deflection_deg",
    "pitch_deg", "signed_available_deg", "critical_semispan_fraction", "elevon_section_lift_fraction",
    "rolling_moment_coefficient", "rolling_moment_nm", "roll_derivative_per_deg", "Cn_beta_per_rad",
    "Cl_beta_per_rad", "limiting_margins", "thrust_to_weight", "speed_ms", "grid_status", "matched_lift_coefficient",
)


def _key(row):
    return row["category"], row["criterion"], row["case_id"]


def _evidence(record):
    return {_key(row): row for category in record["categories"] for row in category["evidence"]}


def _view(row):
    fields = ("category", "criterion", "case_id", "coverage", "outcome", "state", "method", "units", "margin",
              "evidence_role", "condition", "stall_guard_dependencies", "source_run_id", "superseded_by",
              "superseded_reason", "previous")
    evidence = {key: row[key] for key in fields if key in row}
    evidence.update({key: row["row"][key] for key in ("reason", *_VALUES) if key in row["row"]})
    return evidence


def _prior(row):
    return {key: row[key] for key in ("source_run_id", "state", "outcome", "coverage", "reason", "superseded_by",
                                     "margin", "units", *_VALUES)
            if key in row}


def _updates(rows, previous):
    current = {_key(row): row for row in previous}
    for row in rows:
        key = _key(row)
        if key not in current:
            current[key] = row
        elif row["state"] != "unrequested":
            prior = current[key]
            current[key] = {**row, "previous": [*prior.get("previous", []), _prior(prior)]}
    return current


def _selection_updates(record, run_id, previous):
    current = {(item["id"], item["case_id"]): item for item in previous}
    for request in record["selected_outcomes"]:
        for case in request["cases"]:
            case["source_run_id"] = run_id
            for row in case["evidence"]:
                row["source_run_id"] = run_id
            key = request["id"], case["case_id"]
            current[key] = dict(case, id=request["id"], previous=[
                *current[key].get("previous", []), _prior(current[key]),
            ] if key in current else [])
    return list(current.values())


def _supersede(row, run_id, reason):
    updated = {**row, "state": "superseded", "outcome": "open", "coverage": "unassessed", "margin": None,
               "superseded_by": run_id, "superseded_reason": reason,
               "previous": [*row.get("previous", []), _prior(row)]}
    if "grid_status" in row:
        updated.update(grid_status="inconclusive", value=None)
    return updated


def _guard_updates(record, source_rows):
    updates = {}
    for day, outcome in record["stall_day_outcomes"].items():
        if outcome["full_day"] and outcome["state"] != "complete":
            updates[day] = {"state": "unavailable", "reason": outcome["reason"]}
            continue
        expected = source_rows.get(("stall", "stall_speed", f"{day}/expected"))
        if expected:
            speed = expected.get("value")
            updates[day] = {"state": "observed", "stall_speed_ms": speed} if _number(speed) and speed > 0 else {
                "state": "unavailable", "reason": expected.get("reason") or "Expected first-section stall is unavailable",
            }
    if grid := record.get("cg_screen"):
        guard = grid["stall_guard"]
        if guard["state"] in {"invalid", "unavailable"} and grid["grid_counts"]["planned"]:
            updates[guard["day"]] = {**updates.get(guard["day"], {}),
                                    "state": guard["state"], "reason": guard["reason"],
                                    "stall_speed_ms": guard.get("stall_speed_ms")}
    return updates


def _guard_gap(row, day, update, earlier):
    command_guard = row.get("stall_guard_dependencies", {}).get(day)
    if command_guard is not None:
        if update["state"] == "unavailable":
            reason = update["reason"] or "The later matching stall prerequisite is unavailable"
            return f"The {day}-day W7 prerequisite for the common W4 command is unavailable. {reason}"
        stall = update.get("stall_speed_ms")
        if _number(stall) and stall != command_guard["stall_speed_ms"]:
            return f"The later {day}-day stall estimate changes the launch speed used in the common W4 command"
    if row["category"] == "cg" and row.get("grid_status") == "no_common_domain":
        return None
    condition = row["condition"]
    if (condition.get("day") != day or condition.get("phase") not in {"launch", "cruise", "fast"}
            or row["category"] == "geometry_mass"
            or condition.get("screen") == "thrust_to_weight"):
        return None
    speed, stall = condition.get("speed_ms"), update.get("stall_speed_ms")
    if update["state"] == "unavailable":
        return update["reason"] or "The later matching stall prerequisite is unavailable"
    if _number(stall) and _number(speed) and speed <= stall:
        return update.get("reason") or "The later matching stall result is at or above the tested speed"
    previous_speed = (earlier or {}).get("stall_speed_ms")
    if condition["phase"] == "launch" and _number(stall) and _number(previous_speed) and stall != previous_speed:
        return "The later expected stall estimate changes the required launch speed"
    return None


def _cumulative_categories(categories, previous, rows, run_id):
    older = {category["id"]: category for category in previous}
    totals = []
    for current in categories:
        category = current["id"]
        relevant = [row for row in rows if row["category"] == category and row["state"] != "unrequested"]
        history = older.get(category, {})
        newly_assessed = any(row["source_run_id"] == run_id for row in relevant)
        gaps = current["missing_prerequisites"] if newly_assessed else history.get("missing_prerequisites", [])
        gap_reasons = [row.get("superseded_reason", row.get("reason"))
                       for row in relevant if row["coverage"] != "screened"]
        totals.append(dict(id=category, **summarize_category(category, relevant),
                           source_run_ids=list(dict.fromkeys(row["source_run_id"] for row in relevant)),
                           missing_prerequisites=list(dict.fromkeys(reason for reason in (*gaps, *gap_reasons) if reason))))
    return totals


def cumulative_development(record, run_id, parent):
    """Use the newest assessment of each case and retain attributed links to earlier assessments."""
    for category in record["categories"]:
        for row in category["evidence"]:
            row["source_run_id"] = run_id
    for task in record["tasks"]:
        task["source_run_id"] = run_id
    if record.get("cg_screen") is not None:
        record["cg_screen"]["source_run_id"] = run_id
        record["cg_screen"]["stall_guard"]["source_run_id"] = run_id

    parent_view = parent["cumulative"] if parent else {}
    source_rows = {_key(row): _view(row) for row in _evidence(record).values()}
    latest = _updates(source_rows.values(), parent_view.get("evidence", []))
    selections = _selection_updates(record, run_id, parent_view.get("selected_outcomes", []))
    guard_updates = _guard_updates(record, source_rows)
    guard_history = dict(parent_view.get("stall_guards", {}))
    for day, outcome in guard_updates.items():
        guard_history[day] = dict(outcome, source_run_id=run_id)
    for key, row in latest.items():
        if row["source_run_id"] == run_id or row["state"] == "superseded":
            continue
        for day, update in guard_updates.items():
            if reason := _guard_gap(row, day, update, parent_view.get("stall_guards", {}).get(day)):
                latest[key] = _supersede(row, run_id, reason)
                break

    for index, selection in enumerate(selections):
        if selection["source_run_id"] == run_id or selection["state"] == "superseded":
            continue
        referenced = [latest.get(_key(item), {}) for item in selection["evidence"]]
        if superseded := [row for row in referenced if row.get("superseded_by") == run_id]:
            selections[index] = _supersede(selection, run_id, superseded[0]["superseded_reason"])

    lineage = [*parent_view.get("lineage", []), run_id]
    evidence = list(latest.values())
    categories = _cumulative_categories(record["categories"], parent_view.get("categories", []), evidence, run_id)
    return dict(lineage=lineage, evidence=evidence, categories=categories, selected_outcomes=selections,
                stall_guards=guard_history)


def _number(value):
    return type(value) in (int, float) and isfinite(value)


def _same(first, second):
    return json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def _comparable(first, second, changed_bindings):
    if first is None or second is None:
        return ["Current evidence is missing" if second is None else "Earlier evidence is missing"]
    gaps = []
    if any(row["state"] not in {"direct", "inferred"} or not row["evidence_resolved"] for row in (first, second)):
        gaps.append("Current or earlier evidence is unresolved")
    gaps.extend(changed_bindings)
    fields = ("criterion", "condition", "method", "declaration", "requirement_id", "thresholds", "coverage", "units", "state")
    gaps.extend(condition_differences(
        {field: json.loads(json.dumps(first.get(field))) for field in fields},
        {field: json.loads(json.dumps(second.get(field))) for field in fields},
    ))
    return gaps


def _signed_margin(row):
    return next((row["row"].get(key) for key in ("worst_margin", "margin") if _number(row["row"].get(key))), None)


def _input_digests(record):
    prefix = f"designs/{record['design_folder']}/geometry/{record['revision']}/"
    return {f"candidate/{name.removeprefix(prefix)}" if name.startswith(prefix) else name: digest
            for name, digest in record["snapshot_hashes"].items()}


def development_comparison(current, previous):
    """Compare only complete matching measurements and show both sides of every evidence gap."""
    bindings = [field for field in ("policy_version", "cg_policy_version") if current[field] != previous[field]]
    solver_fields = ("model_sha256", "solver_versions", "avl_executable_sha256", "model_settings", "avl_execution")
    bindings.extend(field for field in solver_fields
                    if not _same(current["provenance"][field], previous["provenance"][field]))
    rows = []
    earlier, later = _evidence(previous), _evidence(current)
    for key in dict.fromkeys((*later, *earlier)):
        old, new = earlier.get(key), later.get(key)
        differences = _comparable(old, new, bindings)
        delta = None
        if not differences:
            first, second = _signed_margin(old), _signed_margin(new)
            if first is not None and second is not None:
                delta = second - first
        rows.append(dict(category=key[0], criterion=key[1], case_id=key[2], previous=_view(old) if old else None,
                         current=_view(new) if new else None, comparable=not differences, differences=differences,
                         signed_margin_change=delta))
    old_hashes, new_hashes = _input_digests(previous), _input_digests(current)
    changed = {name: dict(previous=old_hashes.get(name), current=new_hashes.get(name))
               for name in sorted(old_hashes.keys() | new_hashes.keys()) if old_hashes.get(name) != new_hashes.get(name)}
    return dict(run_id=previous["run_id"], previous_revision=previous["revision"], current_revision=current["revision"],
                changed_inputs=changed, differences=bindings, rows=rows)


def _short_view(row):
    short = {key: value for key, value in row.items() if key not in {"condition", "previous"}}
    short.update({key: row["condition"][key] for key in ("day", "mass_level", "workbook_case", "phase", "speed_basis",
                                                       "power_mode", "trim_basis", "speed_ms", "pitch_deg",
                                                       "nominal_pitch_deg", "matched_lift_coefficient")
                  if key in row["condition"]})
    return short


def development_summary(record, cg_summary):
    fields = ("parent_id", "coverage_complete", "selected_outcomes", "remaining_selections", "remaining_checks",
              "stall_day_outcomes", "unsupported_criteria")
    result = {key: record[key] for key in fields}
    result["investigations"] = [{"id": investigation["id"], "case_count": len(investigation["cases"]),
                                 "missing_dependencies": investigation["missing_dependencies"],
                                 "time_estimate_s": investigation["time_estimate_s"],
                                 "time_estimate_basis": investigation["time_estimate_basis"]}
                                for investigation in record["investigations"]]
    result["categories"] = [{**{key: value for key, value in category.items() if key != "evidence"},
                              "evidence": [_short_view(_view(row)) for row in category["evidence"]
                                           if row["state"] != "unrequested"]}
                             for category in record["categories"]]
    result["cumulative"] = {key: record["cumulative"][key] for key in
                            ("lineage", "categories", "selected_outcomes", "stall_guards")}
    if record.get("cg_screen") is not None:
        result["cg_screen"] = cg_summary(record["cg_screen"])
    if comparison := record.get("comparison"):
        result["comparison"] = {key: value for key, value in comparison.items() if key not in {"rows", "changed_inputs"}}
        result["comparison"]["changed_inputs"] = list(comparison["changed_inputs"])
        result["comparison"]["rows"] = [dict(row, **{key: _short_view(row[key]) for key in ("previous", "current") if row[key]})
                                        for row in comparison["rows"]]
    return result
