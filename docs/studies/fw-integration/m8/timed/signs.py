"""Independent numerical replay of the public exact-candidate B19 timing pairs."""

from collections import Counter, defaultdict
from hashlib import sha256
import gzip
import json
from math import cos, copysign, isfinite, radians, sin
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reduced"))

from pair import AXES, CASE_UNITS, M7_BOUNDED, M8_BOUNDED, REQUIREMENT_UNITS
from pair import COMPARISON_SHA, PUBLISHED, blob
from pair import audit as audit_earlier
from pair import load_inputs as load_earlier
from pair import load_public, original_expectation
from tools.fw_m8.binding import _git
from tools.fw_m8.physics import close, digest, moment_at, read_public_mission, require, vector
from tools.fw_m8.policy import REGISTERED_BALANCE_LIMITS, REGISTERED_LIMITS


PIN = "8c98b81376702ca272269e0f08c739b7de87f012"
ROOT = "docs/studies/fw-integration/m9/timing/b19"
HASHES = {
    "report.json": "159ef1981e7ae5e9aa2c26c9789ca75b88a75fe20183199ea77b0701d38bd2ce",
    "details.jsonl.gz": "8bbb82b25f020be94f1e561e91fceba689e2733efadcf84ff72c61fcf73e5d41",
}
CANDIDATE = "3f273682a0148bfa5d7cb1e445b33dde3f928593"
MODEL = "1bfe21780f626837606f393437315a5c46cfd68c5d70b26fd3d4be2b3668f6ce"
ROUNDS = ("cold", "warm-1", "warm-2", "warm-3")
G = 9.80665
HEX = re.compile(r"[0-9a-f]{64}\Z")
PITCH_FIELDS = {"body_y_moment_nm": "moment_body_nm/1", "pitch_residual_nm": "pitch_residual_nm"}


def load():
    payload = {key: digest(_git("cat-file", "blob", f"{PIN}:{ROOT}/{key}"), expected, key)
               for key, expected in HASHES.items()}
    report = json.loads(payload["report.json"])
    raw = digest(gzip.decompress(payload["details.jsonl.gz"]), report["detail_sha256"], "decompressed details")
    return report, [json.loads(line) for line in raw.splitlines()]


def metric_inventory():
    earlier = json.loads(blob(PUBLISHED, "direct-reduced-comparison.json", COMPARISON_SHA))["m7_direct_to_reduced"]
    cases = indexed(earlier["pairs"], lambda row: row["first_id"])
    require(all(case["first_id"] == case["second_id"] for case in cases.values()), "previous paired role inventory")
    return {key: frozenset(case["metrics"]) for key, case in cases.items()}


def indexed(rows, key):
    result = {}
    for row in rows:
        value = key(row)
        require(value not in result, f"duplicate evidence {value}")
        result[value] = row
    return result


def unit_values(value):
    values = value if isinstance(value, list) else [value]
    require(values and all(type(part) in (int, float) and isfinite(part) for part in values),
            "nonfinite numerical observation")
    return values


def sign_class(before, after):
    if before == after == 0 and copysign(1, before) != copysign(1, after):
        return "signed_zero_encoding"
    if (before > 0, before < 0) == (after > 0, after < 0):
        return None
    return "crosses_zero" if before and after else "departs_zero" if after else "reaches_zero"


def audit_attempt(attempt, summary, roles):
    files, saved, cases = attempt["original_files"], summary["saved"], attempt["cases"]
    require(summary["id"] == attempt["id"] and summary["status"] == "completed", "attempt identity")
    require(len(files) == saved["original_file_count"]
            and all(isinstance(value, str) and HEX.fullmatch(value) for value in files.values())
            and sha256(json.dumps(files, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
            == saved["original_inventory_sha256"], "original file inventory digest")
    for path, name in (("result.json", "saved_result_sha256"), ("scheduler.json", "scheduler_sha256")):
        require(files[path] == attempt[name] == saved[name], f"{attempt['id']} original {path} link")
    require(cases.keys() == roles.keys() | {"geometry", "low-speed.vsm", "flow5.cruise", "flow5.climb"},
            "attempt case denominator")
    require(Counter(item["support"] for item in cases.values()) == {"direct": 130, "excluded": 16, "unresolved": 5},
            "changed attempt support denominator")
    for key, case in cases.items():
        role = roles.get(key)
        row_pointer = f"/mission_result/records/{key}"
        require(case["saved_case_pointer"] == (row_pointer if role else None)
                and isinstance(case["public_case_sha256"], str) and HEX.fullmatch(case["public_case_sha256"]),
                f"{key} case/result pointer")
        if role:
            require(case["category"] == role.phase and (case["support"] == "excluded") == bool(role.gap),
                    f"{key} planned phase or exclusion")
            obs = case["observation_hashes"]
            if obs is not None:
                require(obs.keys() == {"full", "summary"} and all(HEX.fullmatch(key) for key in obs.values()),
                        f"{key} observation hashes")
        dense, original = case["dense_case_object_sha256"], case["reused_from_case"]
        if dense:
            require(not original and files.get(f"objects/{dense}") == dense
                    and case["native_evidence_pointer"] == f"/evidence_index/{key}",
                    f"{key} dense case/object pointer")
        if original:
            require(original in cases and not dense and case["native_evidence_pointer"] is None,
                    f"{key} invalid reuse source")
            producer = cases[original]
            src = producer["dense_case_object_sha256"]
            require(original != key and producer["support"] == case["support"] == "direct" and src
                    and case["reused_dense_case_object_sha256"] == src
                    and case["reused_native_evidence_pointer"] == producer["native_evidence_pointer"]
                    and case["observation_hashes"] == producer["observation_hashes"]
                    and case["values"] == producer["values"], f"{key} stale shared native sources")
        require(case["units"].keys() == case["values"].keys() and all(unit is None for unit in case["units"].values()),
                f"{key} unexpected original unit tags")
    return cases


def verify_physics(case, key, role, density, placement, mission, readings):
    vals, totals = case["values"], case["load_totals"]
    if not totals:
        require(not {"moment_body_nm", "pitch_residual_nm", "lift_n"} & vals.keys(), f"{key} aerodynamic source absent")
        return False
    axes = case["load_axes"]
    require(all(axes[key] == value for key, value in AXES.items()), f"{key} source axes")
    reference = case["avl_reference"]
    require(reference.keys() == {"actual_cg_geometry_m", "dimensions", "point_geometry_m"}, f"{key} incomplete AVL reference")
    dimensions = reference["dimensions"]
    for field in ("area_m2", "chord_m", "span_m"):
        close(dimensions[field], mission["reference"][field], f"{key} source reference {field}")
    cg = placement["cg_xyz_m"]
    for origin in (reference["actual_cg_geometry_m"], reference["point_geometry_m"], totals["reference_xyz_m"]):
        vector(origin, cg, f"{key} moment about actual CG")
    speed = role.speed_m_s
    area, chord, span = (dimensions[name] for name in ("area_m2", "chord_m", "span_m"))
    scale = 0.5 * density * speed**2 * area
    c = totals["coefficients"]
    close(c["Alpha"], readings["alpha_deg"], f"{key} reported incidence versus AVL coefficient")
    alpha, gamma = radians(c["Alpha"]), radians(readings["gamma_deg"])
    aero_force = [scale*c[field] for field in ("CXtot", "CYtot", "CZtot")]
    aero_moment = [scale*length*c[field] for length, field in zip((span, chord, span), ("Cltot", "Cmtot", "Cntot"), strict=True)]
    vector(totals["force_body_n"], aero_force, f"{key} AVL body force")
    vector(totals["moment_body_about_reference_nm"], aero_moment, f"{key} AVL body moment")
    vector(case["avl_moment"], aero_moment, f"{key} AVL actual CG moment")
    close(case["avl_body_y_about_actual_cg_nm"], aero_moment[1], f"{key} AVL Y moment source")
    installation = mission["installation"]
    thrust = [sign*axis*vals["thrust_n"] for sign, axis in zip((-1, 1, -1), installation["thrust_axis"], strict=True)]
    installed_moment = moment_at((0, 0, 0), thrust, installation["thrust_point_xyz_m"], cg)
    vector(vals["thrust_body_n"], thrust, f"{key} installed thrust force")
    vector(vals["thrust_moment_body_nm"], installed_moment, f"{key} installed thrust moment")
    vector(vals["force_body_n"], [a+b for a, b in zip(aero_force, thrust, strict=True)], f"{key} total body force")
    combined_moment = [a+b for a, b in zip(aero_moment, installed_moment, strict=True)]
    vector(vals["moment_body_nm"], combined_moment, f"{key} total body moment")
    require(case["body_y_moment_nm"] == vals["moment_body_nm"][1] == vals["pitch_residual_nm"],
            f"{key} duplicate pitch representations disagree")
    lift = scale*c["CLtot"]
    close(vals["lift_n"], lift, f"{key} lift")
    normal = lift + sin(alpha)*thrust[0] - cos(alpha)*thrust[2] - placement["mass_kg"]*G*cos(gamma)
    close(vals["normal_residual_n"], normal, f"{key} normal trim closure")
    if "axial_excess_n" in readings:
        axial = cos(alpha)*thrust[0] + sin(alpha)*thrust[2] - readings["modeled_drag_n"] - placement["mass_kg"]*G*sin(gamma)
        close(readings["axial_excess_n"], axial, f"{key} recomputed axial residual")
    if case["support"] == "direct":
        require(abs(normal) <= REGISTERED_BALANCE_LIMITS["normal_force_n"]
                and abs(combined_moment[1]) <= REGISTERED_BALANCE_LIMITS["pitch_moment_n_m"],
                f"{key} per-arm trim threshold crossed")
    return True


def source_links(source, attempt, key, field):
    case = attempt["cases"][key]
    require(source["case_id"] == key and source["support"] == case["support"]
            and source["saved_result_sha256"] == attempt["saved_result_sha256"]
            and source["json_pointer"] == f"{case['saved_case_pointer']}/state/{PITCH_FIELDS[field]}",
            f"{key} signed value/result link")
    for name in ("avl_reference", "load_axes", "dense_case_object_sha256", "native_evidence_pointer",
                 "reused_dense_case_object_sha256", "reused_native_evidence_pointer"):
        require(source[name] == case[name], f"{key} signed {name} link")


def compare_signed_rows(summary, d, r, cases):
    expected = {}
    for key in cases:
        before, after = (arm["cases"][key]["values"].get("pitch_residual_nm") for arm in (d, r))
        if before is None or after is None:
            require(before is after is None, f"{key} missing paired pitch residual")
            continue
        status = sign_class(before, after)
        if status and status != "signed_zero_encoding":
            expected[key] = (before, after, status)
    rows = indexed(summary["signed_pitch_load_changes"], lambda row: (row["d_case_id"], row["field"]))
    require(rows.keys() == {(key, field) for key in expected for field in PITCH_FIELDS}, "pitch exception denominator")
    for (key, field), row in rows.items():
        before, after, status = expected[key]
        require(row["r_case_id"] == key and row["units"] == "N m"
                and row["d"] == before and row["r"] == after and row["delta"] == after-before
                and row["includes_zero"] == (status != "crosses_zero"), f"{key} signed value, sign or units")
        for side, arm in (("d", d), ("r", r)):
            source_links(row[f"{side}_source"], arm, key, field)
        left, right = (arm["cases"][key] for arm in (d, r))
        require(row["native_axes_match"] is True and left["load_axes"] == right["load_axes"]
                and row["native_reference_match"] is True and left["avl_reference"] == right["avl_reference"],
                f"{key} incomparable pitch sign")
    return {key: {"direct": a, "reduced": b, "abs_delta": abs(b-a), "classification": status, "units": "N m"}
            for key, (a, b, status) in expected.items()}


def paired_numbers(row, key, roles, d, r, maxima, findings):
    metrics = row["metrics"]
    role = roles[key]
    left, right = (arm["cases"][key] for arm in (d, r))
    require(row["r"] == key and row["physical_inputs_match"] is True
            and row["support"] == [left["support"], right["support"]] and left["support"] == right["support"],
            f"{key} mismatched paired case or support")
    require(not row["checks_changed"] and row["checks"][0] == row["checks"][1], f"{key} changed paired check dispositions")
    if left["load_totals"]:
        require(row["native_axes_match"] is True and row["native_reference_match"] is True,
                f"{key} comparable reference/axis summary")
    results = Counter()
    for name, metric in metrics.items():
        if name in CASE_UNITS:
            units = CASE_UNITS[name]
            require(metric["units"] == units, f"{key} {name} units")
        else:
            units = REQUIREMENT_UNITS[name.split(".", 1)[0]]
            require(metric["units"] == [units, units], f"{key} {name} requirement units")
        a, b = (unit_values(metric[side]) for side in ("first", "second"))
        for case, side in ((left, "first"), (right, "second")):
            if name in case["values"]:
                require(case["values"][name] == metric[side], f"{key} {name} paired reading differs from attempt")
        delta = [y-x for x, y in zip(a, b, strict=True)]
        require(unit_values(metric["difference"]) == delta, f"{key} {name} published delta")
        summary = maxima.setdefault(name, {"abs_delta": -1})
        if (magnitude := max(map(abs, delta))) > summary["abs_delta"]:
            summary.update(abs_delta=magnitude, case_id=key, units=units)
        status = "within" if name in M7_BOUNDED else "compared"
        require(metric["status"] == status, f"{key} {name} published metric classification")
        results[status] += 1
        limit = REGISTERED_LIMITS[M8_BOUNDED[name]] if name in M8_BOUNDED else None
        for i, (x, y, change) in enumerate(zip(a, b, delta, strict=True)):
            if limit:
                require(units == limit.unit, f"{key} {name} registered units")
                ceiling = abs(x)*limit.maximum if limit.relative else limit.maximum
                require(abs(change) <= ceiling, f"{key} {name} registered magnitude ceiling")
                if name in M7_BOUNDED:
                    close(metric["tolerance"], ceiling, f"{key} {name} declared ceiling")
                if limit.relative and x and (relative := abs(change/x)) > summary.get("max_relative", -1):
                    summary.update(max_relative=relative, relative_case_id=key)
            if sign := sign_class(x, y):
                tag = "signed_zero" if sign == "signed_zero_encoding" else "bounded" if limit else "unbounded"
                findings[tag].append((key, name, i, sign, x, y))
        if name == "axial_excess_n" and role.mode in {"level", "steady"} and left["support"] == "direct":
            require(all(abs(value) <= REGISTERED_BALANCE_LIMITS["axial_force_n"] for value in [*a, *b]),
                    f"{key} independently checked per-arm axial trim limit")
    return results


def check_signed_roll(cases, rolls, roles, mission, limits, d, r):
    left, right = (mission["signed_control_stops_deg"][key] for key in ("left", "right"))
    band = limits["pitch_trim_throw"]["pitch_trim_band"]
    allowance = REGISTERED_LIMITS["remaining_control_travel"].maximum
    result = []
    for column, observed, arm in zip(("first", "second"), rolls, (d, r), strict=True):
        def reading(key, quantity):
            return cases[key]["metrics"][quantity][column]

        pitches = []
        for key, role in roles.items():
            if "elevator_deg" not in cases[key]["metrics"]:
                continue
            nominal = role.context_id.endswith("-expected") and role.phase in {"cruise", "launch", "fast"} and role.mode in {"off", "level"}
            if nominal or role.phase == "launch" and role.context_id == mission["primary"]["id"]:
                pitches.append(reading(key, "elevator_deg"))
        cap = max(0, min(min(pitch-stop[0], stop[1]-pitch)-band for stop in (left, right) for pitch in pitches))
        groups = defaultdict(list)
        for key, role in roles.items():
            if role.phase != "roll":
                continue
            pitch = reading(role.parent_id, "elevator_deg") + role.pitch_offset_deg
            close(reading(key, "pitch_deg"), pitch, f"{key} pitch edge")
            close(reading(key, "parent_lift_n"), reading(role.parent_id, "lift_n"), f"{key} signed parent lift")
            command = reading(key, "required_roll_deg")
            lo = max(right[0]-pitch, pitch-left[1], -cap)
            hi = min(right[1]-pitch, pitch-left[0], cap)
            margin = min(command-lo, hi-command)
            require(command*role.sign < 0 and margin >= 0, f"{key} signed travel or command direction")
            close(reading(key, "travel_margin_deg"), margin, f"{key} independently recomputed signed travel")
            supported = arm["cases"][role.parent_id]["support"] == "direct"
            label = f"{role.speed_m_s:g} m/s, {role.sign:+d}, {key.rsplit('.', 1)[-1]}"
            groups[label].append((margin, key, supported))
        require(groups.keys() == observed.keys() and len(groups) == 12, "timed signed group inventory")
        for label, group in groups.items():
            require(len(group) == 4, "missing signed parent setting")
            diagnosis = min(group)
            authority = min(item for item in group if item[2])
            saved = observed[label]
            require(saved["requested"] == saved["direct_margins"] == 4
                    and saved["unresolved_authority"] == sum(not item[2] for item in group)
                    and all(item[0] - diagnosis[0] <= allowance for item in group), f"{label} signed authority/near ties")
            for name, (margin, owner, supported) in (("diagnostic_governor", diagnosis), ("supported_authority_governor", authority)):
                check = saved[name]
                require(check["case_id"] == owner and check["parent_supported"] is supported
                        and check["assessment"] == ("pass" if supported else "unresolved"),
                        f"{label} {name} identity")
                close(check["margin_deg"], margin, f"{label} direct signed governor margin")
        result.append({"cap_deg":cap, "diagnostic_groups": len(groups), "near_tied_settings": sum(map(len, groups.values())),
                       "authority_gaps": sum(not supported for group in groups.values() for _, _, supported in group)})
    return result


def audit_round(summary, pair, d, r, expected, metric_keys):
    _, mission, roles, limits, _ = expected
    contexts = {x["id"]: x for x in (mission["primary"], *mission["variations"])}
    placements = {(x["id"], p["id"]): p for x in contexts.values() for p in x["placements"]}
    archive = read_public_mission()
    densities = {row["atmosphere"]["temperature_k"]: row["atmosphere"]["density_kg_m3"]
                 for row in (archive["primary"], *archive["variations"])}
    cases = indexed(pair["matched_cases"], lambda row: row["d"])
    require(cases.keys() == roles.keys() == metric_keys.keys()
            and len(cases) == summary["matched_cases"] == summary["compatible_physical_inputs"],
            "paired role denominator")
    counters, closure, maxima, findings = Counter(), Counter(), {}, defaultdict(list)
    for key, row in cases.items():
        role = roles[key]
        atmosphere = contexts[role.context_id]["atmosphere"]
        density = densities[atmosphere["temperature_k"]]
        close(density, atmosphere["density_kg_m3"], f"{key} original versus derived density", 1e-6)
        metrics = row["metrics"]
        require(metrics.keys() == metric_keys[key], f"{key} paired metric inventory changed")
        for name, side, arm in (("d", "first", d), ("r", "second", r)):
            if verify_physics(arm["cases"][key], key, role, density,
                              placements[role.context_id, role.placement_id], mission,
                              {quantity: metric[side] for quantity, metric in metrics.items()}):
                closure[name] += 1
        counters.update(paired_numbers(row, key, roles, d, r, maxima, findings))
    require(counters == summary["metric_status_counts"], "paired numerical denominator")
    signature = compare_signed_rows(summary, d, r, cases)
    signed = check_signed_roll(cases, pair["signed_roll_governors"], roles, mission, limits, d, r)
    duplicate = {(key, quantity, i) for key, quantity, i, _, _, _ in findings["bounded"]}
    require(duplicate == {(key, q, i) for key in signature for q, i in (("pitch_residual_nm", 0), ("moment_body_nm", 1))}
            and len(findings["bounded"]) == len(duplicate), "bounded sign exceptions other than duplicated pitch")
    return {
        "pairs": dict(counters), "recomputed_avl_and_trim_states": dict(closure), "maxima": maxima,
        "pitch_signs": signature, "registered_sign_fields": len(duplicate), "strict_sign_agreement": not duplicate,
        "signed_roll": signed,
        "unbounded_sign_issues": dict(Counter(name for _, name, *_ in findings["unbounded"])),
        "axial_sign_modes": dict(Counter(roles[key].mode for key, name, *_ in findings["unbounded"] if name == "axial_excess_n")),
        "signed_zero_encodings": len(findings["signed_zero"]),
    }


def audit(report, details, expectation=None):
    require(report["candidate"] == CANDIDATE and report["model_sha256"] == MODEL and report["workload"] == "b19",
            "wrong timed candidate")
    expected = expectation or original_expectation(load_public()[0])
    attempts = indexed((row for row in details if row["kind"] == "attempt"), lambda row: row["id"])
    pairs = indexed((row for row in details if row["kind"] == "pair"), lambda row: row["round"])
    summaries = indexed(report["attempts"], lambda row: row["id"])
    require(len(details) == 12 and len(attempts) == 8 and attempts.keys() == summaries.keys()
            and pairs.keys() == set(ROUNDS), "timed evidence inventory")
    for key, attempt in attempts.items():
        audit_attempt(attempt, summaries[key], expected[2])
    result = {}
    metric_keys = metric_inventory()
    pair_reports = indexed(report["pairs"], lambda row: row["round"])
    require(pair_reports.keys() == pairs.keys(), "timed report pair inventory")
    for number in ROUNDS:
        pair, summary = pairs[number], pair_reports[number]
        d, r = (f"b19-{number}-{arm}" for arm in ("d", "r"))
        require(set(summary["attempts"]) == {d, r} and summary["complete_client_pair"] is True,
                "timed pair arm inventory")
        for key, arm in ((d, "d"), (r, "r")):
            require(summaries[key]["round"] == number and summaries[key]["arm"] == arm, "timed report arm identity")
        result[number] = audit_round(summary["saved_comparison"], pair, attempts[d], attempts[r], expected, metric_keys)
    return result


def compare_history(timed):
    earlier = audit_earlier(*load_earlier())
    reference = {row["case_id"]: (row["direct"], row["reduced"])
                 for row in earlier["m8_numeric_sign_changes"] if row["quantity"] == "pitch_residual_nm"}
    return {key: {case: (data["direct"], data["reduced"]) for case, data in entry["pitch_signs"].items()} == reference
            for key, entry in timed.items()}


if __name__ == "__main__":
    timed = audit(*load())
    print(json.dumps({"timed_pairs": timed, "exact_prior_pitch_sign_values": compare_history(timed), "solver_dispatches": 0},
                     indent=2, sort_keys=True, allow_nan=False))
