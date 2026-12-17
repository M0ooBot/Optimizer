"""Independently bind B06 saved loads and explain the paired evidence gap."""

from collections import Counter
from functools import cache
import gzip
from io import BytesIO
import json
from math import copysign, isfinite
from pathlib import Path
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))

import yaml

from saved_physics import audit_cruise, audit_load, audit_w2, checked_blob, PHYSICAL
from tools.fw_m8 import binding
from tools.fw_m8.mass import compare_mission, reconstruct_model
from tools.fw_m8.physics import close, digest, require, vector
from tools.fw_m8.policy import REGISTERED_BALANCE_LIMITS as BALANCE, REGISTERED_LIMITS


PIN = "dd628e3fe6d484cd355da383cf98261c363f0d97:docs/studies/fw-integration/m9/timing/b06"
DIRECT = "520b0b207083d9a58d11a3d367a76e414faa0ad7:docs/studies/fw-integration/m7/direct/b06-client.tar.gz"
KEY = "design-high.launch.initial.level"
ANCESTOR = "design-high.launch.initial.off"
WARM_LEVEL = "warm-high.launch.initial.level"
WARM_OFF = "warm-high.launch.initial.off"
ROUNDS = ("cold", "warm-1", "warm-2", "warm-3")
M7_AIR = {
    "lift_n": ("N", "lift"),
    **{key: ("deg", "angle") for key in ("alpha_deg", "elevator_deg", "aileron_deg", "gamma_deg")},
    **{key: ("N", None) for key in ("normal_residual_n", "force_body_n", "thrust_n", "thrust_body_n")},
    "pitch_residual_nm": ("N m", None), "moment_body_nm": ("N m", "moment"),
    "thrust_moment_body_nm": ("N m", "moment"),
}
M7_POWERED = {"modeled_drag_n": ("N", None), "electrical_power_w": ("W", "electrical_power"),
              "axial_excess_n": ("N", None), "climb_rate_m_s": ("m/s", "steady_climb_rate")}
M7_ROLL = {"required_roll_deg": ("deg", "command"), "travel_margin_deg": ("deg", "command"),
           "pitch_deg": ("deg", "angle"), "parent_lift_n": ("N", None)}
M7_STATIC = {"thrust_n": ("N", None), "thrust_to_weight": ("1", None)}
M7_STABILITY = {"Cn_beta_per_rad": ("1/rad", "cn_beta"), "Cl_beta_per_rad": ("1/rad", "cl_beta"),
                "dutch_roll_damping_ratio": ("1", "dutch_roll_damping"),
                "roll_time_constant_s": ("s", None), "spiral_time_to_double_s": ("s", None)}
METRICS = M7_AIR | M7_POWERED | M7_ROLL | M7_STATIC | M7_STABILITY
FIELDS = ("margin", "worst_margin", "expected_margin", "best_margin")
PITCH_FIELDS = {"body_y_moment_nm": "moment_body_nm/1", "pitch_residual_nm": "pitch_residual_nm"}
M8_EXTRA = {"pitch_residual_nm": "moment", "parent_lift_n": "lift", "climb.margin": "steady_climb_margin",
            **{f"W3.{field}": "remaining_control_travel" for field in FIELDS}}


@cache
def source():
    original = checked_blob(DIRECT, "5462ba8f03e6afc0deb65c2a5bc0bc22f36b943b107d675b3871816d8b2dcb0c")
    with tarfile.open(fileobj=BytesIO(original)) as archive:
        declaration = json.load(archive.extractfile("direct02-b06/request.json"))["arguments"]["mission_declaration"]
    public = binding.public_inputs("b06")
    model = reconstruct_model(public.geometry, public.workbook, public.catalog)
    intent = yaml.safe_load(public.members[f"{public.design}/intent.yaml"])
    mission, rows, _, _ = binding._fresh_roster(public, model, declaration | {"static": True}, intent)
    limits, quantities = {}, PHYSICAL | {"pitch_trim_throw": ("elevon_throw", "trim_throw_max", "pitch_trim_band")}
    for item in intent["requirements"]:
        names = item["check"] if isinstance(item["check"], list) else [item["check"]]
        for key in quantities.keys() & set(names):
            limits[key] = {field: item["numbers"][field]["value"] for field in quantities[key]}
    require(limits.keys() == quantities.keys(), "B06 missing original thresholds")
    return declaration, model, mission, {row.case_id: row for row in rows}, limits


@cache
def evidence():
    report = json.loads(checked_blob(PIN+"/report.json", "dea6e2890ef700e6163491c408e384260eaa50d0963111cf93181224f4dedfbd"))
    packed = checked_blob(PIN+"/details.jsonl.gz", "04df221a5525dd49529ed502bc916c91c3b17b572e05b86d2ab68c34bbe435d6")
    rows = [json.loads(line) for line in digest(gzip.decompress(packed), report["detail_sha256"], "sealed B06 details").splitlines()]
    attempts = {row["id"]: row for row in rows if row["kind"] == "attempt"}
    pairs = {row["round"]: row for row in rows if row["kind"] == "pair"}
    require(report["workload"] == "b06" and len(rows) == 12 and len(attempts) == 8 and pairs.keys() == set(ROUNDS),
            "B06 timed numerical evidence inventory")
    return report, attempts, pairs


def fields(row):
    state, checks = row["state"], row["checks"]
    supported = state["status"] == "supported"
    if row["execution"] == "estimate-only":
        state = state | (state.get("reduction_estimate") or {})
    necessary = set()
    if row["phase"] == "roll":
        metrics = {key: state.get(key) for key in M7_ROLL}
        if state.get("attempts") and supported:
            necessary.update(("required_roll_deg", "parent_lift_n", "pitch_deg"))
    elif row["phase"] == "static":
        metrics = {"thrust_n": state.get("thrust_n"), "thrust_to_weight": state.get("thrust_to_weight")}
        if supported:
            necessary.update(M7_STATIC)
    else:
        metrics = {key: state.get(key) for key in M7_AIR | M7_POWERED}
        if supported or state.get("aero_status") == "supported":
            necessary.update(M7_AIR)
        if supported and row["mode"] in {"level", "steady"}:
            necessary.update(("electrical_power_w", "modeled_drag_n", "axial_excess_n"))
            if row["mode"] == "steady":
                necessary.add("climb_rate_m_s")
    for name, check in checks.items():
        metrics.update({f"{name}.{field}": check[field] for field in FIELDS if check.get(field) is not None})
    if "W6" in checks:
        direction = checks["W6"]["evidence"]
        mode = checks["W12"]["evidence"]["expected"]
        metrics.update({key: direction[key] for key in ("Cn_beta_per_rad", "Cl_beta_per_rad")})
        metrics.update({key: mode[key] for key in ("dutch_roll_damping_ratio", "roll_time_constant_s", "spiral_time_to_double_s")})
        necessary.update(M7_STABILITY)
    necessary.update(key for key, value in metrics.items() if value is not None)
    return metrics, necessary


def component_values(value):
    items = value if isinstance(value, list) else [value]
    require(items and all(type(item) in (float, int) and isfinite(item) for item in items), "B06 nonfinite numerical reading")
    return items


def abs_sign(before, after):
    a, b = (before > 0, before < 0), (after > 0, after < 0)
    if a != b:
        return "crosses_zero" if before and after else "has_zero_endpoint"
    if before == after == 0 and copysign(1, before) != copysign(1, after):
        return "signed_zero_encoding"
    return None


def metric_result(key, name, entry):
    before, after = entry["first"], entry["second"]
    if name in METRICS:
        unit, tolerance = METRICS[name]
        require(entry["units"] == unit, f"{key} {name} paired units")
    else:
        measure, field = name.split(".", 1)
        unit = {"W2": "MAC", "W3": "deg", "W11": "s", "climb": "m/s", "static": "ratio"}[measure]
        require(field in FIELDS and entry["units"] == [unit if val is not None else None for val in (before, after)],
                f"{key} {name} paired requirement units")
        tolerance = None
    if before is None or after is None:
        require(entry["status"] == "missing" and "difference" not in entry, f"{key} missing {name} was credited")
        return "missing", (), None
    a, b = component_values(before), component_values(after)
    delta = [y-x for x, y in zip(a, b, strict=True)]
    require(component_values(entry["difference"]) == delta, f"{key} {name} published difference")
    grade = "within" if tolerance else "compared"
    require(entry["status"] == grade, f"{key} {name} published comparison classification")
    if regime := tolerance or M8_EXTRA.get(name):
        rule = REGISTERED_LIMITS[regime]
        allowed = [abs(value)*rule.maximum if rule.relative else rule.maximum for value in a]
        require(unit == rule.unit and all(abs(error) <= ceiling for error, ceiling in zip(delta, allowed, strict=True)),
                f"{key} {name} exceeds registered magnitude ceiling")
        if tolerance:
            close(entry["tolerance"], allowed[0], f"{key} {name} published magnitude ceiling")
    difference = tuple((i, kind, x, y) for i, (x, y) in enumerate(zip(a, b, strict=True))
                       if (kind := abs_sign(x, y)))
    return grade, difference, max(map(abs, delta))


def diagnose_critical(record, ancestor, arm, pitch_limits, stops):
    state, check = record["state"], record["checks"]["W3"]
    source = ancestor["state"]
    seed = record["seed"]
    require(seed in {ANCESTOR, WARM_OFF} and state["status"] == source["status"] == "unresolved",
            "8 m/s high-mass launch support")
    require(source.get("aero_status") != "supported" and not source.get("loads")
            and source["gap"] == "Native solution outside attached-flow angle or combined command bounds",
            "critical OFF parent support or cause")
    clearance = pitch_limits["elevon_throw"]
    throw = clearance*pitch_limits["trim_throw_max"]
    band = pitch_limits["pitch_trim_band"]
    require(stops == {"left": [-clearance, clearance], "right": [-clearance, clearance]}, "critical physical stop")
    if arm == "r":
        power = state["powered_prediction"]
        require(state["gap"] == "Compatible mission seed with supported aerodynamic loads unavailable"
                and power["outcome"] == "initialization-gap" and power["initialization"] == "mission parent"
                and state["direct_evaluations"] == power["local_iterations"] == 0 and power["power_lookups"] == 1
                and not state["attempts"] and not power["predictions"] and not power["prediction_solves"],
                "critical reduced pre-prediction failure evidence")
        require(check["assessment"] == "unresolved" and check["evidence_resolved"] is False
                and not any(state.get(name) is not None for name in ("alpha_deg", "elevator_deg", "loads", "axial_excess_n", "modeled_drag_n")),
                "critical reduced case supplied unsupported numerical evidence")
        return dict(cause="no supported aerodynamic mission seed", direct_checks=0, local_prediction_iterations=0,
                    W3="unresolved", numerical_comparison=False)
    require(arm == "d", "unexpected critical arm")
    if seed == WARM_OFF:
        require(state["gap"] == "State outside attached-flow angle or combined command bounds"
                and state["aero_status"] == "unresolved" and len(state["attempts"]) == 1
                and check["assessment"] == "unresolved" and check["evidence_resolved"] is False
                and all(state.get(name) is None for name in ("profile", "modeled_drag_n", "axial_excess_n", "electrical_power_w"))
                and abs(state["normal_residual_n"]) > BALANCE["normal_force_n"]
                and abs(state["pitch_residual_nm"]) > BALANCE["pitch_moment_n_m"],
                "warm-high D retained point is not a closed trim")
        return dict(cause="attached-flow angle or combined command bounds", direct_native_checks=1,
                    alpha_deg=state["alpha_deg"], trial_pitch_deg=state["elevator_deg"], thrust_n=state["thrust_n"],
                    normal_residual_n=state["normal_residual_n"], pitch_residual_nm=state["pitch_residual_nm"],
                    W3="unresolved", numerical_comparison=False)
    coverage = state["profile"]["coverage"]
    budget = state["profile"]["drag_budget"]
    require(state["gap"] == "Incomplete matched strip profile drag" and state["aero_status"] == "supported"
            and coverage["complete"] is False and coverage["supported_strips"] < coverage["total_strips"]
            and len(coverage["missing_strip_ids"]) == coverage["total_strips"]-coverage["supported_strips"]
            and len(set(coverage["missing_strip_ids"])) == len(coverage["missing_strip_ids"])
            and all(type(key) is int and 1 <= key <= coverage["total_strips"] for key in coverage["missing_strip_ids"])
            and all(type(coverage[name]) is int for name in ("supported_strips", "total_strips"))
            and 0 <= coverage["supported_strips"] < coverage["total_strips"]
            and all(isfinite(coverage[name]) for name in ("supported_area_m2", "total_area_m2"))
            and 0 < coverage["supported_area_m2"] < coverage["total_area_m2"]
            and budget["supports_dependent_power"] is False and budget["total_drag_n"] is None
            and "incomplete section profile support" in budget["reasons"]
            and all(state[name] is None for name in ("modeled_drag_n", "axial_excess_n", "electrical_power_w")),
            "critical direct profile coverage or power suppression")
    pitch = state["elevator_deg"]
    center = throw - abs(pitch)
    reserve = clearance - abs(pitch)
    require(check["assessment"] == "fail" and check["conditional"] is True and check["evidence_resolved"] is True
            and center < -band, "critical conditional W3 failure")
    for name, value in (("expected_margin", center), ("worst_margin", center-band), ("best_margin", center+band),
                        ("margin", center-band), ("deflection_deg", pitch)):
        close(check[name], value, f"critical W3 {name}")
    require(abs(state["normal_residual_n"]) <= BALANCE["normal_force_n"]
            and abs(state["pitch_residual_nm"]) <= BALANCE["pitch_moment_n_m"], "critical direct retained aerodynamic closure")
    close(coverage["area_fraction"], coverage["supported_area_m2"]/coverage["total_area_m2"], "critical supported strip area")
    return dict(cause="incomplete matched strip profile drag", alpha_deg=state["alpha_deg"], pitch_deg=pitch,
                thrust_n=state["thrust_n"], normal_residual_n=state["normal_residual_n"],
                pitch_residual_nm=state["pitch_residual_nm"], direct_native_checks=len(state["attempts"]),
                profile_strips=[coverage["supported_strips"], coverage["total_strips"]],
                profile_area_fraction=coverage["area_fraction"], physical_stop_reserve_deg=reserve,
                physical_stop_reserve_with_band_deg=reserve-band, W3="conditional model fail",
                W3_nominal_margin_deg=center, W3_worst_margin_deg=center-band, W3_best_margin_deg=center+band,
                numerical_comparison=False)


def audit_saved(attempt_id, saved):
    _, detailed, pairs = evidence()
    declaration, model, mission, roles, limits = source()
    require(saved["mission_declaration"] == declaration and saved["mission"]["source_hashes"] == mission["source_hashes"],
            "B06 saved physical input source")
    compare_mission(model, saved["mission"])
    for group, entries in limits.items():
        for name, value in entries.items():
            close(saved["mission"]["quantities"][group][name], value, f"B06 declared {group}/{name}")
    records = saved["mission_result"]["records"]
    round_name, arm = attempt_id.removeprefix("b06-").rsplit("-", 1)
    require(arm in {"d", "r"} and round_name in ROUNDS, "unexpected B06 arm")
    column = "first" if arm == "d" else "second"
    arm_index = 0 if arm == "d" else 1
    pair = {row["d"]: row for row in pairs[round_name]["matched_cases"]}
    require(records.keys() == pair.keys() == roles.keys() and len(pair) == len(pairs[round_name]["matched_cases"]) == 155,
            "B06 saved metric role denominator")
    details = detailed[attempt_id]["cases"]
    contexts = {row["id"]: row for row in (mission["primary"], *mission["variations"])}
    places = {(row["id"], place["id"]): place for row in contexts.values() for place in row["placements"]}
    signed, necessary_map = {}, {}
    for key, row in records.items():
        role, paired, detail, condition = roles[key], pair[key], details[key], row["condition"]
        state = row["state"]
        if row["execution"] == "estimate-only":
            require(role.phase == "roll" and not state.get("attempts"), f"{key} estimated terminal support")
            support = "estimated"
        else:
            support = "excluded" if role.gap else "direct" if state["status"] == "supported" else "unresolved"
        require(row["phase"] == role.phase and row["mode"] == role.mode and condition["speed_m_s"] == role.speed_m_s
                and condition["placement"] == role.placement_id and paired["r"] == key and paired["physical_inputs_match"] is True
                and paired["support"][arm_index] == detail["support"] == support, f"{key} B06 role or support mismatch")
        context = contexts[role.context_id]
        place = places[role.context_id, role.placement_id]
        for field, tol in (("density_kg_m3", 1e-6), ("dynamic_viscosity_pa_s", 1e-10), ("pressure_pa", .01), ("temperature_k", 1e-8)):
            close(condition["atmosphere"][field], context["atmosphere"][field], f"{key} B06 physical {field}", tol)
        close(condition["mass_kg"], place["mass_kg"], f"{key} B06 installed mass")
        vector(condition["cg_xyz_m"], place["cg_xyz_m"], f"{key} B06 installed CG")
        for actual, wanted in zip(condition["inertia_kg_m2"], place["inertia_kg_m2"], strict=True):
            vector(actual, wanted, f"{key} B06 installed inertia")
        for field in ("area_m2", "chord_m", "span_m"):
            close(condition["reference"][field], mission["reference"][field], f"{key} B06 geometric reference")
        basis = saved["evidence_index"].get(key)
        require((basis["case"] if basis else None) == detail["dense_case_object_sha256"],
                f"{key} B06 dense original address")
        value = audit_load(row, detail, mission, key)
        if value is not None:
            signed[key] = value
        observed, necessary = fields(row)
        necessary_map[key] = sorted(necessary)
        projected = paired["metrics"]
        require(necessary <= projected.keys(), f"{key} missing expected paired metric")
        for name, metric in projected.items():
            require(metric[column] == observed.get(name), f"{key} {name} detached B06 saved reading")
            if "." in name and name.split(".", 1)[0] in row["checks"]:
                label = row["checks"][name.split(".", 1)[0]].get("units")
                require(metric["units"][arm_index] == label, f"{key} {name} exact saved margin unit")
    require(len(signed) == (83 if arm == "d" else 81), "B06 measured load coverage")
    health = diagnose_critical(records[KEY], records[ANCESTOR], arm, limits["pitch_trim_throw"],
                               mission["signed_control_stops_deg"])
    warm = diagnose_critical(records[WARM_LEVEL], records[WARM_OFF], arm, limits["pitch_trim_throw"],
                             mission["signed_control_stops_deg"])
    report = saved["mission_result"]["report"]
    return dict(signed_load_states=len(signed), critical_design_high_level=health, warm_high_initial_level=warm,
                W2=audit_w2(records, roles, report, limits["static_margin_window"]),
                cruise_stability=audit_cruise(records, report, limits),
                metric_inventory=necessary_map)


def attach_signs(sign_changes, attempts, expected):
    observed = {}
    for row in sign_changes:
        key, name = row["d_case_id"], row["field"]
        require((key, name) not in observed and key in expected and name in PITCH_FIELDS,
                "B06 duplicated or unknown signed evidence row")
        observed[key, name] = row
        old, new = expected[key]
        require(row["r_case_id"] == key and row["d"] == old and row["r"] == new and row["delta"] == new-old
                and row["units"] == "N m" and not row["includes_zero"]
                and row["native_axes_match"] is True and row["native_reference_match"] is True,
                f"{key} B06 sign values or units")
        left, right = (attempts[arm]["cases"][key] for arm in ("d", "r"))
        require(left["load_axes"] == right["load_axes"] and left["avl_reference"] == right["avl_reference"],
                f"{key} B06 signed axes or reference differs")
        for arm, attempt in attempts.items():
            recorded, source = attempt["cases"][key], row[f"{arm}_source"]
            require(source["case_id"] == key and source["support"] == recorded["support"]
                    and source["saved_result_sha256"] == attempt["saved_result_sha256"]
                    and source["json_pointer"] == f"{recorded['saved_case_pointer']}/state/{PITCH_FIELDS[name]}",
                    f"{key} B06 signed original pointer")
            for field in ("avl_reference", "load_axes", "native_evidence_pointer", "dense_case_object_sha256",
                          "reused_dense_case_object_sha256", "reused_native_evidence_pointer"):
                require(source[field] == recorded[field], f"{key} B06 signed source {field}")
    require(observed.keys() == {(key, name) for key in expected for name in PITCH_FIELDS}, "B06 signed source denominator")


def audit_pairs(summaries):
    report, attempts, pairs = evidence()
    output = {}
    for pair in report["pairs"]:
        number = pair["round"]
        arms = {arm: attempts[f"b06-{number}-{arm}"] for arm in ("d", "r")}
        sources = {arm: summaries[f"b06-{number}-{arm}"] for arm in arms}
        summary = pair["saved_comparison"]
        counts, missing, missing_fields, changes, signs = Counter(), Counter(), Counter(), Counter(), {}
        missing_roles, bounded_changes, axial_roles = set(), set(), Counter()
        maxima = {}
        for row in pairs[number]["matched_cases"]:
            key = row["d"]
            expected = set(sources["d"]["metric_inventory"][key]) | set(sources["r"]["metric_inventory"][key])
            require(row["metrics"].keys() == expected, f"{key} changed B06 metric denominator")
            for name, entry in row["metrics"].items():
                grade, differences, maximum = metric_result(key, name, entry)
                counts[grade] += 1
                if grade == "missing":
                    a, b = entry["first"], entry["second"]
                    missing["both" if a is b is None else "only_d" if a is None else "only_r"] += 1
                    missing_fields[name] += 1
                    missing_roles.add(key)
                if maximum is not None:
                    maxima[name] = max(maxima.get(name, 0), maximum)
                for position, kind, before, after in differences:
                    changes[name, kind] += 1
                    if kind != "signed_zero_encoding" and (name in M8_EXTRA or METRICS.get(name, (None, None))[1]):
                        bounded_changes.add((key, name, position, kind))
                    if name == "axial_excess_n" and kind == "crosses_zero":
                        mode = key.rsplit(".", 1)[-1]
                        axial_roles[mode] += 1
                        require(mode in {"level", "steady"} and max(abs(before), abs(after)) <= BALANCE["axial_force_n"],
                                f"{key} B06 axial crossing outside supported trim scope")
                    if name == "pitch_residual_nm" and kind == "crosses_zero":
                        signs[key] = (before, after)
                    if name == "moment_body_nm" and position == 1 and kind == "crosses_zero":
                        original = row["metrics"]["pitch_residual_nm"]
                        require((before, after) == (original["first"], original["second"]), f"{key} false duplicate pitch crossing")
        require(counts == summary["metric_status_counts"] and dict(missing) == {"both": 54, "only_r": 34, "only_d": 6},
                "B06 matched and missing totals")
        require(len(signs) == changes["moment_body_nm", "crosses_zero"] == 17
                and bounded_changes == {(key, metric, position, "crosses_zero") for key in signs
                                        for metric, position in (("pitch_residual_nm", 0), ("moment_body_nm", 1))},
                "B06 duplicate Y or other bounded sign crossing tally")
        attach_signs(summary["signed_pitch_load_changes"], arms, signs)
        output[number] = dict(metrics=dict(counts), missing_by_arm=dict(missing), roles_with_missing=len(missing_roles),
                              missing_by_quantity=dict(missing_fields), strict_sign_agreement=not bounded_changes,
                              axial_crossing_modes=dict(axial_roles),
                              signed_pitch_crossings=len(signs), duplicate_fields=2*len(signs),
                              unbounded_sign_crossings={name: count for (name, kind), count in changes.items()
                                                        if kind == "crosses_zero" and name not in M8_EXTRA
                                                        and not METRICS.get(name, (None, None))[1]},
                              signed_zero_encodings=sum(count for (_, kind), count in changes.items() if kind == "signed_zero_encoding"),
                              pitch_source_rows={key: {"d_nm": a, "r_nm": b, "absolute_delta_nm": abs(b-a)}
                                                 for key, (a, b) in signs.items()},
                              peak_differences=maxima)
    return output
