"""Offline audit of the four compact K7 signed force and moment projections."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import copysign, isfinite
from pathlib import Path
import re
import subprocess


ROOT = Path(__file__).resolve().parents[6]
SOURCE = "docs/studies/fw-integration/m7/recovery/b06-trial/preflight"
PROJECTIONS = {
    "parent-v1": ("b06-parent-postcheck.json", "v1"),
    "parent-v2": ("b06-parent-postcheck.json", "v2"),
    "edit-v2": ("b06m7-v2-postcheck.json", "edit"),
}
PAIRS = [("parent-v1", "parent-v2"), ("parent-v2", "edit-v2"),
         ("parent-v2", "targeted-child")]
OFF = "warm-expected.launch.initial.off"
LEVEL = "warm-expected.launch.initial.level"
UNRESOLVED = "design-high.launch.initial.level"
UNPROJECTED = {"geometry", "low-speed.vsm", "flow5.climb", "flow5.cruise"}
INVALIDATED = {f"{LEVEL}.roll.{sign}.{pitch}" for sign in ("minus", "plus")
               for pitch in ("low", "nominal", "high")}
THRUST = {"requested_thrust_n", "modeled_delivered_thrust_n", "applied_thrust_n",
          "attempted_power_thrust_n", "available_power_thrust_n"}
POINTERS = {
    "body_y_n": "/force_body_n/1",
    "aerodynamic_body_y_n": "/loads/totals/force_body_n/1",
    "modeled_body_y_n": "/modeled_force_body_n/1",
    "pitch_residual_nm": "/pitch_residual_nm",
    "normal_residual_n": "/normal_residual_n",
    "axial_excess_n": "/axial_excess_n",
    "requested_thrust_n": "/requested_thrust_n",
    "modeled_delivered_thrust_n": "/power/thrust_n",
    "applied_thrust_n": "/thrust_n",
    "attempted_power_thrust_n": "/attempted_power/thrust_n",
    "available_power_thrust_n": "/available_power/thrust_n",
}


def check(condition, label):
    if not condition:
        raise ValueError(label)


def blob(revision, filename):
    return subprocess.check_output(["git", "show", f"{revision}:{SOURCE}/{filename}"], cwd=ROOT)


def values(row):
    return {field: saved["value"] for field, saved in row["fields"].items()}


def load_signed(index, raw):
    check(index["rows"] == dict(count=636, file="b06-signed-forces.jsonl",
                                sha256=sha256(raw).hexdigest()), "signed projection digest")
    check(index["units"] == {
        field: "N m" if field == "pitch_residual_nm" else "N"
        for field in POINTERS.keys() - {
            "normal_residual_n", "axial_excess_n", "attempted_power_thrust_n",
            "available_power_thrust_n",
        }
    }, "force and moment units")
    arms = defaultdict(dict)
    for line in raw.splitlines():
        row = json.loads(line)
        arm, key = row["arm"], row["case_id"]
        check(key not in arms[arm], f"{arm} duplicate role {key}")
        arms[arm][key] = row
    check(arms.keys() == index["runs"].keys() == PROJECTIONS.keys() | {"targeted-child"},
          "signed arm coverage")
    for arm, rows in arms.items():
        meta = index["runs"][arm]
        counts = Counter(field for row in rows.values() for field in row["fields"])
        check(len(rows) == meta["indexed_cases"] == 159 and counts == meta["case_field_counts"]
              and sum(row["observation_sha256"] is not None for row in rows.values())
              == meta["observation_records"] == (149 if arm == "targeted-child" else 155),
              f"{arm} signed coverage")
        check(meta["governing_off_case"] == rows[OFF]
              and meta["powered_recheck_case"] == rows[LEVEL], f"{arm} summary row binding")
        for key, row in rows.items():
            check_field_sources(row, f"{arm} {key}")
    return arms


def check_field_sources(row, label):
    fields = values(row)
    attempts = row.get("roll_attempts", [])
    for state in [row, *attempts]:
        for field, saved in state["fields"].items():
            check(saved["field"] == POINTERS.get(field, "/" + field)
                  and type(saved["value"]) in (int, float) and isfinite(saved["value"]),
                  f"{label} {field} source")
    check(all(attempt["state_pointer"] == f"/attempts/{i}"
              and attempt["status"] == "supported" and attempt["gap"] is None
              for i, attempt in enumerate(attempts)), f"{label} roll probe identity")
    recorded = row["dense_object"] is not None
    if recorded:
        check(re.fullmatch(r"objects/[0-9a-f]{64}", row["dense_object"])
              and re.fullmatch(r"[0-9a-f]{64}", row["observation_sha256"] or "")
              and row["observation_summary_verified"] is True
              and row["record_pointer"] == f"/mission_result/records/{row['case_id']}",
              f"{label} observation locators")
    else:
        check(not fields and not attempts and all(row[field] is None for field in (
            "saved_status", "observation_sha256", "observation_summary_verified", "record_pointer",
        )), f"{label} unavailable observation")
    if row["installed_propulsion_status"] == "unavailable":
        check(THRUST.isdisjoint(fields), f"{label} unavailable thrust")
    if row["mode"] == "off" and row["saved_status"] == "supported":
        check(THRUST & fields.keys() == {"applied_thrust_n"} and fields["applied_thrust_n"] == 0,
              f"{label} OFF applied zero")
    if row["installed_propulsion_status"] == "attempted":
        check("attempted_power_thrust_n" in fields and "applied_thrust_n" in fields
              and "modeled_delivered_thrust_n" not in fields
              and row["electrical_equilibrium_supported"] is False,
              f"{label} attempted versus delivered thrust")


def check_projection(arm, meta, signed, postcheck, raw):
    for name, value in postcheck["identity"].items():
        if name != "avl_sha256":
            check(meta[name] == value, f"{arm} postcheck {name}")
    check(meta["parent_run_id"] is None, f"{arm} evaluation lineage")
    points = postcheck["points"]
    check(points["sha256"] == sha256(raw).hexdigest(), f"{arm} points digest")
    rows = [json.loads(line) for line in raw.splitlines()]
    projected = {row["case_id"]: row for row in rows}
    check(len(rows) == len(projected) == points["rows"] == 159
          and projected.keys() == signed.keys(), f"{arm} points coverage")
    for key, prior in projected.items():
        row = signed[key]
        label = f"{arm} {key}"
        source, reader, state = prior["source"], prior["reader"], prior["state"]
        check(prior["run_id"] == meta["run_id"] and prior["category"] == row["category"]
              and prior["planned_support"] == row["plan_support"]
              and all(k in prior["condition"] and prior["condition"][k] == v
                      for k, v in row["condition"].items()),
              f"{label} case identity")
        check(source.get("dense", {}).get("file") == row["dense_object"]
              and source.get("record", {}).get("pointer") == row["record_pointer"]
              and reader.get("observation_verified") == row["observation_summary_verified"]
              and reader.get("execution") == row["execution"] and state.get("gap") == row["gap"],
              f"{label} observation provenance")
        if key not in UNPROJECTED:
            check(source["owner_case_id"] == key and reader["status"] == row["saved_status"]
                  and (reader["support"] == "available") == (row["saved_status"] == "supported"),
                  f"{label} modeled support")
        fields = values(row)
        check(all(fields.get(field) == state.get(field)
                  for field in ("alpha_deg", "elevator_deg", "electrical_power_w"))
              and fields.get("applied_thrust_n") == state["propulsion"].get("thrust_n")
              and row["electrical_equilibrium_supported"]
              == state["propulsion"].get("electrical_equilibrium_supported"),
              f"{label} projected state and applied thrust")
        if row["category"] == "roll":
            check(row["roll_assessment"] == state["assessment"], f"{label} roll assessment")


def check_child(runs, rows, report, parent_requirements):
    parent, child = runs["parent-v2"], runs["targeted-child"]
    parent_rows, child_rows = rows["parent-v2"], rows["targeted-child"]
    investigation = child["investigation"]
    check(child["run_id"] in report and child["result_sha256"] in report
          and child["parent_run_id"] == parent["run_id"] in report
          and investigation["parent_result_sha256"] == parent["result_sha256"] in report
          and all(child[key] == parent[key] for key in ("configuration", "revision", "model_sha256",
                                                        "plan_fingerprint", "configuration_fingerprint")),
          "child and original parent report binding")
    check(investigation["selected"] == [LEVEL] and investigation["dependencies"] == []
          and investigation["requested"] == [{"cases": [LEVEL], "id": "direct_powered"}]
          and investigation["invalidated"].keys() == INVALIDATED and f"`{LEVEL}`" in report
          and child["work"] == dict(logical_cases_accounted=2, logical_cases_dispatched=2,
                                    native_operating_points_completed=4, native_processes_reaped=4,
                                    native_processes_started=4, native_retries_started=0, native_reuses=0),
          "child selected request and bounded work")
    check(child_rows.keys() == parent_rows.keys() and Counter(row["scope"] for row in child_rows.values())
          == {"inherited": 148, "selected": 1, "invalidated": 6, "saved role": 4}
          and investigation["inherited_observation_count"] == 148, "child role coverage")
    for key, row in child_rows.items():
        previous = parent_rows[key]
        check(all(row[name] == previous[name] for name in ("category", "condition", "mode")),
              f"child case condition {key}")
        if key == LEVEL:
            check(row["scope"] == "selected" and row["saved_status"] == "supported"
                  and row["dense_object"] != previous["dense_object"]
                  and row["observation_sha256"] != previous["observation_sha256"]
                  and row["fields"] == previous["fields"], "selected powered child evidence")
        elif key in INVALIDATED:
            check(row["scope"] == "invalidated" and row["plan_support"] == "missing"
                  and row["role_reason"] == investigation["invalidated"][key]
                  and row["dense_object"] is None and previous["roll_attempts"],
                  f"child invalidation {key}")
        else:
            check(row["scope"] == ("saved role" if key in UNPROJECTED else "inherited")
                  and row == (previous | {"arm": "targeted-child", "scope": row["scope"]}),
                  f"child available or inherited evidence {key}")
    report_fields = {
        "Angle of attack": "alpha_deg",
        "Elevator command": "elevator_deg",
        "Applied thrust": "applied_thrust_n",
        "Electrical power": "electrical_power_w",
        "Pitch residual": "pitch_residual_nm",
    }
    for label, field in report_fields.items():
        match = re.search(rf"^\| {label} \| ([^|]+) \|$", report, re.MULTILINE)
        check(match and float(match[1].split()[0].rstrip("°").replace("−", "-"))
              == values(child_rows[LEVEL])[field], f"child report value {label}")
    off = investigation["inherited_off_governor"]
    check(off["case_id"] == OFF and off["parent_run_id"] == parent["run_id"]
          and off["parent_result_sha256"] == parent["result_sha256"]
          and off["parent_dense"] == off["child_dense"] == parent_rows[OFF]["dense_object"].split("/")[1]
          and off["parent_observation_hashes"]["full"] == parent_rows[OFF]["observation_sha256"]
          and all(parent_requirements[key]["governing_case"] == OFF for key in ("W3", "W4"))
          and all(values(child_rows[OFF])[field] == 0
                  for field in ("pitch_residual_nm", "body_y_n", "applied_thrust_n")), "OFF governor lineage")


def sign(value):
    return (value > 0) - (value < 0)


def signed_states(rows, field, probes):
    return {(key, state.get("state_pointer")): (state["fields"][field]["value"],
                                                state.get("status", row["saved_status"]))
            for key, row in rows.items() for state in (row.get("roll_attempts", []) if probes else [row])
            if field in state["fields"]}


def compare(left, right, field, probes):
    left, right = (signed_states(rows, field, probes) for rows in (left, right))
    common = left.keys() & right.keys()
    signs = Counter((sign(left[k][0]), sign(right[k][0])) for k in common)
    crossings = {k: (left[k], right[k]) for k in common if sign(left[k][0]) != sign(right[k][0])}
    return {
        "signs": signs,
        "crossings": crossings,
        "left_only": left.keys() - right.keys(),
        "right_only": right.keys() - left.keys(),
        "signed_zero_changes": sum(
            left[k][0] == right[k][0] == 0 and copysign(1, left[k][0]) != copysign(1, right[k][0])
            for k in common
        ),
        "max_delta": max((abs(right[k][0] - left[k][0]) for k in common), default=None),
    }


def audit():
    index = json.loads(blob("7e28de1d", "b06-signed-forces.json"))
    rows = load_signed(index, blob("7e28de1d", "b06-signed-forces.jsonl"))
    runs = index["runs"]
    for arm, (name, key) in PROJECTIONS.items():
        postcheck = json.loads(blob("91be7259", name))["arms"][key]
        check_projection(arm, runs[arm], rows[arm], postcheck,
                         blob("91be7259", postcheck["points"]["file"]))
        if arm == "parent-v2":
            parent_requirements = postcheck["requirements"]
    check_child(runs, rows, blob("91be7259", "b06-parent-v2-targeted-recheck.md").decode(),
                parent_requirements)
    for arm in rows:
        counts = runs[arm]["case_field_counts"]
        check([counts.get(key, 0) for key in ("requested_thrust_n", "modeled_delivered_thrust_n",
                                              "applied_thrust_n", "attempted_power_thrust_n")]
              == [0 if arm == "parent-v1" else 34, 42, 89, 2], f"{arm} thrust inventory")
    summaries = {(left, right, probes, field): compare(rows[left], rows[right], field, probes)
                 for left, right in PAIRS for probes in (False, True)
                 for field in ("pitch_residual_nm", "body_y_n", "normal_residual_n", "axial_excess_n")}
    report = blob("7e28de1d", "b06-signed-forces.md").decode()
    expected = [list(map(int, line.split("|")[2:-1])) for line in report.splitlines()
                if line.startswith("| Parent ")]
    actual = []
    for (_, _, _, field), stats in summaries.items():
        if field in ("pitch_residual_nm", "body_y_n"):
            signs = stats["signs"]
            actual.append([sum(signs.values()), signs[-1, -1], signs[1, 1], signs[0, 0],
                           signs[-1, 1], signs[1, -1],
                           sum(signs[0, s] + signs[s, 0] for s in (-1, 1)),
                           len(stats["left_only"])])
            check(not stats["right_only"] and stats["signed_zero_changes"] == 0, "signed report gaps")
    check(actual == expected, "reported signed transitions")
    return summaries


if __name__ == "__main__":
    for (left, right, probes, field), stats in audit().items():
        print(left, "to", right, "probe" if probes else "final", field,
              dict(sorted(stats["signs"].items())), "missing", sorted(stats["left_only"]),
              sorted(stats["right_only"]), "max |delta|", stats["max_delta"],
              "crossing support", dict(Counter((a[1], b[1]) for a, b in stats["crossings"].values())))
