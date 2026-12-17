"""Independent physical and numerical review of the exact two-worker B19 control."""

from collections import Counter
from functools import cache
from gzip import decompress
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))

import identity
from b06_physics import attach_signs, fields, metric_result
from saved_decisions import (
    check_roll, check_w3, diagnostic_warning_basis, diagnostics, reference as decision_reference, warnings_by_id,
)
from saved_physics import audit_cruise, audit_load, audit_w2, checked_blob, references
from tools.fw_m8.mass import compare_mission
from tools.fw_m8.physics import close, digest, require, vector

PIN = "573eafe59e53dbf5791d25041a4daf32829bdb72:docs/studies/fw-integration/m9/timing/constrained"
REPORT = "a84a33529efb3e160d13a7ed74302ca37f69c3c291bd9e869cb7403daac0968c"
DETAIL = "910583dd26d69c1c2115b24c6fe4ac88b5acb8b717bf6ce703cfc052f2543162"
SLOTS = ("b19-cold-d", "b19-cold-r")
COUNTS = {"within": 821, "compared": 1095}
SUPPORT = {"direct": 130, "excluded": 16, "unresolved": 5}
LOCATORS = {"observation_hashes", "dense_case_object_sha256", "public_case_sha256", "reused_dense_case_object_sha256"}


def canonical(value):
    """Keep signed-zero appearance visible when comparing serialized observations."""
    return json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False)


def unpack(report, packed):
    rows = [json.loads(line) for line in digest(decompress(packed), report["detail_sha256"], "control detail stream").splitlines()]
    return (identity.index([row for row in rows if row["kind"] == "attempt"], "id"),
            identity.index([row for row in rows if row["kind"] == "pair"], "round"))


@cache
def control_projection():
    report = json.loads(checked_blob(PIN+"/report.json", REPORT))
    attempts, pairs = unpack(report, checked_blob(PIN+"/details.jsonl.gz", DETAIL))
    check_control_scope(report, attempts, pairs)
    return report, attempts, pairs["cold"]


def check_control_scope(report, attempts, pairs):
    require(report["purpose"] == "constrained" and report["workload"] == "b19"
            and report["candidate"] == identity.candidate.CANDIDATE
            and report["model_sha256"] == identity.candidate.MODEL_HASH
            and tuple(attempts) == tuple(row["id"] for row in report["attempts"]) == SLOTS
            and tuple(pairs) == ("cold",) and len(report["pairs"]) == 1
            and report["pairs"][0]["attempts"] == list(SLOTS)
            and report["host_policy"]["cpu_affinity"] == [14, 15, 16, 17]
            and all(row["saved"]["concurrency"]["peak_observed_busy_pool_slots"] == 2 for row in report["attempts"]),
            "two-worker control scope")
    require(report["observed_warm_pairs"] == report["usable_warm_pairs"] == 0
            and not report["eligible_timing_claim"] and not report["nominal_timing_evidence_complete"]
            and not report["pairs"][0]["timing_evidence_ready"], "control incorrectly credited as nominal timing")


@cache
def nominal_projection():
    report, rows = identity.load()
    attempts = identity.index([row for row in rows if row["kind"] == "attempt"], "id")
    pairs = identity.index([row for row in rows if row["kind"] == "pair"], "round")
    require(report["purpose"] == "nominal" and len(attempts) == 8 and tuple(pairs) == identity.ROUNDS, "nominal comparison scope")
    return attempts, pairs


def compare_cases(control_cases, nominal_cases):
    require(control_cases.keys() == nominal_cases.keys() and len(control_cases) == 151, "control versus nominal case denominator")
    changed = Counter()
    for key, case in control_cases.items():
        prior = nominal_cases[key]
        require(case.keys() == prior.keys(), f"{key} changed control original evidence fields")
        for name, value in case.items():
            if canonical(value) == canonical(prior[name]):
                continue
            require(name in LOCATORS, f"{key} changed original physical evidence {name}")
            changed[name] += 1
    return dict(changed)


def normalize_diagnostics(readback):
    check = {"vsm": readback["vsm"], "flow5": []}
    ids = {}
    for arm, flow in zip("dr", readback["flow5"], strict=True):
        selections = {}
        for phase in ("cruise", "climb"):
            selection = flow["selection"][phase]
            entries = identity.index(selection["eligible"], "case_id")
            selected = selection["selected"]
            require(selected == entries[selected["case_id"]], f"{phase} Flow5 selected local state identity")
            for key, item in entries.items():
                require(type(item["state_id"]) is int, f"{phase} local state reference")
                ids[arm, phase, "eligible", key] = item["state_id"]
            ids[arm, phase, "selected", selected["case_id"]] = selected["state_id"]
            selections[phase] = selection | {
                "eligible": [{key: value for key, value in item.items() if key != "state_id"} for item in selection["eligible"]],
                "selected": {key: value for key, value in selected.items() if key != "state_id"},
            }
        check["flow5"].append(flow | {"selection": selections})
    return check, ids


def audit_saved(attempt_id, saved):
    _, details, projection = control_projection()
    before, baselines = nominal_projection()
    require(attempt_id in SLOTS, "unknown control attempt")
    position = SLOTS.index(attempt_id)
    arm = "dr"[position]
    if position == 0:
        column = "first"
    else:
        column = "second"
    detail = details[attempt_id]
    origins = detail["cases"]
    startup = [row for row in detail["observation_history"] if row["milestone"] == "geometry"]
    require(len(startup) == 1 and startup[0]["id"] == f"{saved['run_id']}:geometry"
            and saved["configuration"]["id"] == ("stock-direct-v1", "stock-reduced-v1")[position],
            "control body cannot substitute the nominal attempt with the same public ID")
    changes = {label: compare_cases(origins, before[f"b19-{label}-{arm}"]["cases"]) for label in baselines}
    declaration, model, mission, roles, physics_limits = references()
    compare_mission(model, saved["mission"])
    require(saved["mission_declaration"] == declaration and saved["mission"]["source_hashes"] == mission["source_hashes"],
            "control physical source binding")
    for group, limits in physics_limits.items():
        for key, value in limits.items():
            close(saved["mission"]["quantities"][group][key], value, f"original control {group}/{key}")
    decision, *_ = decision_reference()
    records = saved["mission_result"]["records"]
    cases = identity.index(saved["cases"], "case_id")
    planned = identity.index(saved["plan_fingerprint_input"]["cases"], "case_id")
    compact = identity.index(projection["matched_cases"], "d")
    require(records.keys() == compact.keys() == roles.keys() and planned.keys() == cases.keys() == origins.keys()
            and len(records) == 147 and Counter(row["support"] for row in cases.values()) == SUPPORT
            and all(cases[key]["support"] == origins[key]["support"] for key in cases), "control case support inventory")
    contexts = {row["id"]: row for row in (mission["primary"], *mission["variations"])}
    places = {(row["id"], part["id"]): part for row in contexts.values() for part in row["placements"]}
    inventory, loads = {}, 0
    for key, row in records.items():
        comparison, original, role = compact[key], origins[key], roles[key]
        require(original["support"] == comparison["support"][position] and comparison["physical_inputs_match"] is True
                and comparison["r"] == key and row["condition"] == planned[key]["condition"] == cases[key]["condition"]
                and row["phase"] == role.phase and row["mode"] == role.mode and row["context"] == role.context_id
                and row["execution"] != "estimate-only", f"{key} control planned role or support")
        condition = row["condition"]
        context, place = contexts[role.context_id], places[role.context_id, role.placement_id]
        require(condition["placement"] == role.placement_id and condition["speed_m_s"] == role.speed_m_s,
                f"{key} control physical role")
        for name, tolerance in (("density_kg_m3", 1e-6), ("pressure_pa", .01), ("temperature_k", 1e-8),
                                ("dynamic_viscosity_pa_s", 1e-10)):
            close(condition["atmosphere"][name], context["atmosphere"][name], f"{key} control atmosphere {name}", tolerance)
        vector(condition["cg_xyz_m"], place["cg_xyz_m"], f"{key} control CG")
        close(condition["mass_kg"], place["mass_kg"], f"{key} control mass")
        for actual, expected in zip(condition["inertia_kg_m2"], place["inertia_kg_m2"], strict=True):
            vector(actual, expected, f"{key} control inertia")
        for name in ("area_m2", "chord_m", "span_m"):
            close(condition["reference"][name], mission["reference"][name], f"{key} control reference")
        dense = saved["evidence_index"].get(key)
        require((dense["case"] if dense else None) == original["dense_case_object_sha256"],
                f"{key} stale control original object")
        loads += audit_load(row, original, mission, key) is not None
        readings, needed = fields(row)
        inventory[key] = sorted(needed)
        metrics = comparison["metrics"]
        require(needed <= metrics.keys(), f"{key} control magnitude denominator")
        for name, metric in metrics.items():
            require(canonical(metric[column]) == canonical(readings.get(name)), f"{key} {name} detached saved reading")
    require(loads == 77, "control observed load denominator")
    report = saved["mission_result"]["report"]
    w2 = audit_w2(records, roles, report, physics_limits["static_margin_window"])
    stability = audit_cruise(records, report, physics_limits)
    w3 = check_w3(records, decision["limits"]["W3"], report["requirements"], compact, column)
    stops = mission["signed_control_stops_deg"]
    require(saved["mission"]["signed_control_stops_deg"] == stops
            and saved["mission"]["quantities"]["helix_angle"]["wingtip_helix_min"]
            == decision["limits"]["W5"]["wingtip_helix_min"], "control signed stops or helix")
    w4, w5 = check_roll(records, cases, roles, report, saved["mission"]["quantities"], stops, compact, column)
    for label, observed in w5["edge_governors"].items():
        require(observed == projection["signed_roll_governors"][position][label], f"{label} control signed governor projection")
    readback = {label: projection["diagnostic_readback"][label][position] for label in ("vsm", "flow5")}
    diagnostic = diagnostics(saved, records, roles, cases, report, readback)
    return dict(original_locator_changes_vs_nominal=changes, control_load_observations=loads, support=SUPPORT,
                W2=w2, stability=stability, W3=w3, W4=w4, W5=w5, diagnostics=diagnostic,
                warnings=warnings_by_id(saved, report["requirements"]),
                diagnostic_warning_basis=diagnostic_warning_basis(report, diagnostic, roles, compact, position),
                metric_inventory=inventory)


def compare_projections(pair, nominal):
    for label in ("matched_cases", "requirements", "signed_roll_governors"):
        require(canonical(pair[label]) == canonical(nominal[label]), f"control {label} differs from nominal")
    actual, state_ids = normalize_diagnostics(pair["diagnostic_readback"])
    expected, prior_ids = normalize_diagnostics(nominal["diagnostic_readback"])
    require(canonical(actual) == canonical(expected) and state_ids.keys() == prior_ids.keys(),
            "control diagnostic numerical evidence differs from nominal")
    return dict(Counter(key[2] for key, state in state_ids.items() if state != prior_ids[key]))


def audit_pairs(summaries):
    report, attempts, pair = control_projection()
    _, baselines = nominal_projection()
    require(summaries.keys() == set(SLOTS), "control numerical arm denominator")
    expected = report["pairs"][0]["saved_comparison"]
    a, b = (summaries[slot] for slot in SLOTS)
    magnitudes, sign_changes, unbounded, maxima = Counter(), set(), Counter(), {}
    for row in pair["matched_cases"]:
        key = row["d"]
        required = set(a["metric_inventory"][key]) | set(b["metric_inventory"][key])
        require(row["r"] == key and row["metrics"].keys() == required and not row["checks_changed"],
                f"{key} control metric or verdict inventory")
        for name, metric in row["metrics"].items():
            status, changes, size = metric_result(key, name, metric)
            magnitudes[status] += 1
            if size is not None and size > maxima.get(name, -1):
                maxima[name] = size
            for position, kind, first, second in changes:
                require(kind == "crosses_zero", f"{key} unexpected zero encoding or endpoint")
                if name in {"normal_residual_n", "axial_excess_n"}:
                    unbounded[name] += 1
                    require(name != "axial_excess_n" or key.rsplit(".", 1)[-1] in {"level", "steady"},
                            f"{key} held-path surplus sign")
                else:
                    sign_changes.add((key, name, position, first, second))
    require(magnitudes == expected["metric_status_counts"] == COUNTS, "control magnitude counts")
    pitch = {key: (first, second) for key, name, position, first, second in sign_changes if name == "pitch_residual_nm"}
    require(len(pitch) == 16 and sign_changes == {
        (key, name, index, first, second) for key, (first, second) in pitch.items()
        for name, index in (("pitch_residual_nm", 0), ("moment_body_nm", 1))
    }, "control pitch representations or other strict sign differences")
    attach_signs(expected["signed_pitch_load_changes"], dict(zip("dr", (attempts[slot] for slot in SLOTS), strict=True)), pitch)
    require(unbounded == {"normal_residual_n": 18, "axial_excess_n": 29}, "control physical residual scope")
    require(a["diagnostics"] == b["diagnostics"] and all(a[name]["governor"] == b[name]["governor"] for name in ("W3", "W4", "W5")),
            "control changed decision governor or diagnostics")
    require(a["warnings"].keys() == b["warnings"].keys() and a["diagnostic_warning_basis"] == b["diagnostic_warning_basis"],
            "control warning or diagnostic warning scope")
    reasons = []
    for name, left in a["warnings"].items():
        right = b["warnings"][name]
        require(all(left[field] == right[field] for field in ("requirement", "severity", "source_ids")),
                f"{name} changed control warning disposition")
        if left["reason_signature"] != right["reason_signature"]:
            reasons.append(name)
    differences = {label: compare_projections(pair, baseline) for label, baseline in baselines.items()}
    return dict(magnitudes=dict(magnitudes), control_maxima=maxima,
                strict_sign_agreement=False, pitch_crossings=len(pitch), duplicate_pitch_fields=len(sign_changes),
                pitch_values_nm={key: [*values, abs(values[1]-values[0])] for key, values in pitch.items()},
                unbounded_residual_crossings=dict(unbounded), equivalent_numerical_projections_vs_nominal=True,
                changed_run_local_flow5_ids=differences, changed_saved_warning_reasons=sorted(reasons),
                eligible_timing_claim=False)
