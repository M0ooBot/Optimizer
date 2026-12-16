"""Compare the authenticated public B19 direct and reduced compact evidence."""

from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
import json
from math import copysign, fsum, isfinite
from pathlib import Path
import sys
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "direct"))

from decisions import (
    case_bindings, check_diagnostics, check_longitudinal, check_roll, check_stability,
    check_windows, load_public, original_expectation,
)
from tools.fw_m8.binding import _git
from tools.fw_m8.mass import compare_mission
from tools.fw_m8.physics import close, digest, require, vector
from tools.fw_m8.policy import REGISTERED_LIMITS


WORKFLOW = "docs/studies/fw-integration/m7/workflow/b19"
REDUCED = "e264bbbf376f31793f61b7fb995d38c1d47ecfdc"
PUBLISHED = "a5e664e3839afdc8df2bc5498d2124f872c9b258"
ZIP_SHA = "5e8d53f760757e8fba08b0832a5abcd0fcca8e96fb1fad2f7f7dda2cc14370ee"
MANIFEST_SHA = "4ea7ea56a6b443b683a6cc4fe300f055397a273044ad772586f71a2797d1e149"
COMPARISON_SHA = "d55b8c49f29271150e30a09249f4c4f00db67c9c8acebe6248058a0aee76dffa"
STOCK_AVL = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
ARM_DIGESTS = {
    "stock-direct-v1": (
        "e62d6d94ef330a172f78012d244aecdca7413bc2ee2dbf6f29798711d1e3206c",
        "4207a0c04bf336a9b07c06548d7c0ef45412073abe62295353622e43137346ea",
        "f6575f5c080b1f5317a6f6af882915ecc25ccdb052f66a46d727c0b0733fa701",
    ),
    "stock-reduced-v1": (
        "683753ce83ac707cb756831db9aa2e2c6d5b2512bc5c37fd24bcd5f63dd3fec2",
        "f5d76390694fafc0df1843c753b29ea242ee0af5311128f21863b7012ea8e925",
        "1bfe21780f626837606f393437315a5c46cfd68c5d70b26fd3d4be2b3668f6ce",
    ),
}
STATE_FIELDS = (
    "lift_n", "alpha_deg", "elevator_deg", "aileron_deg", "gamma_deg", "normal_residual_n",
    "pitch_residual_nm", "moment_body_nm", "force_body_n", "thrust_n", "thrust_body_n",
    "thrust_moment_body_nm", "modeled_drag_n", "electrical_power_w", "axial_excess_n", "climb_rate_m_s",
)
ROLL_FIELDS = ("required_roll_deg", "travel_margin_deg", "pitch_deg", "parent_lift_n")
M7_BOUNDED = {
    "lift_n": "lift", "alpha_deg": "angle", "elevator_deg": "angle", "aileron_deg": "angle", "gamma_deg": "angle",
    "moment_body_nm": "moment", "thrust_moment_body_nm": "moment", "electrical_power_w": "electrical_power",
    "climb_rate_m_s": "steady_climb_rate", "required_roll_deg": "command", "pitch_deg": "angle",
    "travel_margin_deg": "remaining_control_travel", "Cn_beta_per_rad": "cn_beta",
    "Cl_beta_per_rad": "cl_beta", "dutch_roll_damping_ratio": "dutch_roll_damping",
}
M8_BOUNDED = M7_BOUNDED | {
    "parent_lift_n": "lift", "pitch_residual_nm": "moment", "climb.margin": "steady_climb_margin",
    **{f"W3.{name}": "remaining_control_travel" for name in ("margin", "expected_margin", "worst_margin", "best_margin")},
}
ASSESSMENTS = ("assessment", "conditional", "evidence_resolved", "expected_status", "worst_status")
SUPPORT = ("status", "aero_status", "assessment", "gap", "parent_supported")
DIRECT_WARNINGS = {"W2", "W3", "W4", "W5", "W7", "P1", "W9", "W10"}
AXES = {"geometry": ["aft", "right", "up"], "body": ["forward", "right", "down"],
        "wind": ["along velocity", "right at zero sideslip", "down normal to velocity"]}
CASE_UNITS = {
    **{name: "N" for name in ("lift_n", "thrust_n", "modeled_drag_n", "axial_excess_n", "normal_residual_n",
                              "force_body_n", "thrust_body_n", "parent_lift_n")},
    **{name: "N m" for name in ("moment_body_nm", "thrust_moment_body_nm", "pitch_residual_nm")},
    **{name: "deg" for name in ("alpha_deg", "elevator_deg", "aileron_deg", "gamma_deg", "pitch_deg",
                                "required_roll_deg", "travel_margin_deg")},
    **{name: "1/rad" for name in ("Cl_beta_per_rad", "Cn_beta_per_rad")},
    "thrust_to_weight": "1", "dutch_roll_damping_ratio": "1", "climb_rate_m_s": "m/s",
    "roll_time_constant_s": "s", "spiral_time_to_double_s": "s", "electrical_power_w": "W",
}
REQUIREMENT_UNITS = {"W2": "MAC", "W3": "deg", "W11": "s", "climb": "m/s", "static": "ratio"}


def blob(pin, path, expected):
    return digest(_git("cat-file", "blob", f"{pin}:{WORKFLOW}/{path}"), expected, path)


def load_inputs():
    direct = load_public()
    manifest = json.loads(blob(REDUCED, "reduced/manifest.json", MANIFEST_SHA))
    raw = blob(REDUCED, "reduced/b19-reduced-comparison.zip", ZIP_SHA)
    require(manifest["archive"]["sha256"] == ZIP_SHA and manifest["archive"]["length"] == len(raw),
            "reduced manifest archive binding")
    with ZipFile(BytesIO(raw)) as archive:
        require(set(archive.namelist()) == manifest["files"].keys() and len(archive.namelist()) == len(manifest["files"]),
                "reduced archive file inventory")

        def artifact(name):
            spec = manifest["files"][name]
            require(archive.getinfo(name).file_size == spec["length"], f"{name} archive size")
            return digest(archive.read(name), spec["sha256"], name)

        receipt = json.loads(artifact("reduced03-b19/receipt.json"))
        require(receipt["is_error"] is False, "reduced client reported an error")
        request, response = (json.loads(digest(artifact(f"reduced03-b19/{name}.json"), receipt[f"{name}_sha256"], name))
                             for name in ("request", "response"))
        name, = [item for item in manifest["files"] if item.endswith("/result.json")]
        saved = json.loads(artifact(name))
        vsm_key = saved["vsm"]["blob"]
        vsm_path = name.removesuffix("result.json") + saved["blob_index"][vsm_key]
        check_reduced_vsm(saved["vsm"], json.loads(digest(artifact(vsm_path), vsm_key, "reduced raw VSM")))
    for field in ("run_id", "plan_fingerprint", "mission_result", "bindings", "vsm", "flow5", "cases"):
        require(response[field] == saved[field], f"saved reduced {field} differs from client")
    published = json.loads(blob(PUBLISHED, "direct-reduced-comparison.json", COMPARISON_SHA))["m7_direct_to_reduced"]
    direct_sha, direct_run = archived_direct_identity()
    require(direct[1]["run_id"] == direct_run and published["first"]["digest"] == direct_sha
            and published["second"]["digest"] == manifest["files"][name]["sha256"],
            "published comparison result identities")
    return direct, (request, response), published


def check_reduced_vsm(summary, raw):
    require({key: value for key, value in raw.items() if key != "samples"}
            == {key: value for key, value in summary.items() if key != "blob"}, "reduced raw VSM summary")
    samples = raw["samples"]
    require([sample["alpha_deg"] for sample in samples] == list(range(0, 17, 2)), "reduced VSM angle inventory")
    require([sample["alpha_deg"] for sample in samples if sample["operating_supported"]] == [0, 2, 4, 6],
            "reduced raw VSM support")
    for sample in samples:
        strips = sample["strips"]
        require(strips and len({row["strip_id"] for row in strips}) == len(strips) == sample["coverage"]["panels"],
                "reduced raw VSM strip inventory")
        for field in ("lift_n", "drag_n"):
            close(fsum(row[field] for row in strips), sample[field], f"reduced VSM raw strip {field}")
        for field in ("force_geometry_n", "moment_about_cg_geometry_nm"):
            vector([fsum(row[field][axis] for row in strips) for axis in range(3)], sample[field], f"reduced raw VSM {field}")
        require(sum(row["operating_supported"] for row in strips) == sample["coverage"]["supported_panels"],
                "reduced raw VSM strip support count")


def archived_direct_identity():
    raw = digest(_git("cat-file", "blob", f"7f29f4d3c37d1e3da1f9d715fd4da1354e52b7f1:{WORKFLOW}/archive/manifest.json"),
                 "f4b0f73341ead16216202f5462a14fe46698889817f77229e93375031ecbf53c", "restored direct index")
    run, = json.loads(raw)["runs"]
    require(run["revision"] == "b19", "restored direct run identity")
    return run["result_sha256"], run["run_id"]


def pair_identity(direct, reduced):
    for index, (request, response) in enumerate((direct, reduced)):
        mode = ("stock-direct-v1", "stock-reduced-v1")[index]
        args = request["arguments"]
        require(request["name"] == "screen_design" and args["candidate_revision"] == response["revision"] == "b19"
                and args["engine"] == response["engine"] == "fw-successor-routine-v1"
                and args["configuration"] == response["configuration"]["id"] == mode
                and response["mission_declaration"] == args["mission_declaration"]
                and response["status"] == "completed" and response["parent_run_id"] is None,
                "misidentified direct or reduced B19 arm")
        require(not response["omissions"] and not response["mission_result"]["omitted"], "missing published roles")
        configuration, plan, package = ARM_DIGESTS[mode]
        bindings = response["bindings"]
        preimage = response["plan_fingerprint_input"]
        require(response["configuration"] == bindings["configuration"] == {"id": mode, "fingerprint": configuration}
                and response["plan_fingerprint"] == plan
                and sha256(json.dumps(preimage, sort_keys=True, allow_nan=False).encode()).hexdigest() == plan
                and bindings["model_sha256"] == package and bindings["solver"]["executable_sha256"] == STOCK_AVL,
                "stock configuration, plan, package or executable digest differs")
        for name, value in (("mission_sha256", response["mission"]),
                            ("mission_declaration_sha256", args["mission_declaration"])):
            require(bindings[name] == sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest(),
                    f"stale {name} in paired screen")
        planned = {row["case_id"]: row for row in preimage["cases"]}
        final = {row["case_id"]: row for row in response["cases"]}
        require(list(planned) == list(final) and len(planned) == len(preimage["cases"]) == len(response["cases"]),
                "decorated case inventory differs from the frozen plan")
        for identity, case in planned.items():
            require(all(final[identity].get(key) == value for key, value in case.items()),
                    f"{identity} decorated case binding differs from the frozen plan")
    request_a, a = direct
    request_b, b = reduced
    require(request_a["arguments"]["mission_declaration"] == request_b["arguments"]["mission_declaration"],
            "changed mission declaration")
    for field in ("input_hashes", "snapshot_hashes", "mission_declaration_sha256", "mission_sha256", "solver", "methods"):
        require(a["bindings"][field] == b["bindings"][field], f"changed paired binding {field}")
    require(a["mission"] == b["mission"], "changed paired mission input")
    return {"model_package": [arm["bindings"]["model_sha256"] for arm in (a, b)],
            "same_model_package": a["bindings"]["model_sha256"] == b["bindings"]["model_sha256"]}


def arm_details(response, expected, *, reduced):
    model, mission, roles, limits, clearance = expected
    compare_mission(model, response["mission"])
    for group, numbers in limits.items():
        for field, value in numbers.items():
            close(response["mission"]["quantities"][group][field], value, f"source threshold {group}/{field}")
    rows, cases = case_bindings(response, mission, roles)
    report = response["mission_result"]["report"]
    warnings = {entry["id"]: entry for entry in response["warnings"]}
    require(len(warnings) == len(response["warnings"]), "duplicated warning")
    base, extra = [], {}
    for identity, warning in warnings.items():
        if identity == "final_cad_clearance_pending" or warning.get("requirement") in DIRECT_WARNINGS:
            base.append(warning)
        else:
            extra[identity] = warning["source_ids"]
    diagnostics = check_diagnostics(response | {"warnings": base}, rows, cases, roles, report, mission, clearance)
    stability = check_stability(rows, report, limits)
    expected_extra = {
        f"{name}-fail": [item["governor"]] for name, item in stability.items()
    } | {
        f"flow5_pitch_discrepancy.{name}": [item["parent"]] for name, item in diagnostics["flow5"].items()
        if item["pitch_warning"]
    }
    require(extra == (expected_extra if reduced else {}), "missing, changed or detached reduced warning")
    return rows, cases, {
        "support": dict(Counter(case["support"] for case in cases.values())),
        "closure": check_longitudinal(rows, mission["installation"], limits, model),
        "windows": check_windows(rows, limits, report), "stability": stability, "diagnostics": diagnostics,
        "roll": check_roll(rows, roles, report, response["mission"]["quantities"], mission["signed_control_stops_deg"]),
        "warnings": sorted(warnings),
    }


def measurements(row):
    state, checks = row["state"], row["checks"]
    fields = {"roll": ROLL_FIELDS, "static": ("thrust_n",)}.get(row["phase"], STATE_FIELDS)
    main = {key: state.get(key) for key in fields}
    if row["phase"] == "static":
        main["thrust_to_weight"] = checks["static"]["value"]
    if "W6" in checks:
        w6, w12 = checks["W6"]["evidence"], checks["W12"]["evidence"]["expected"]
        for key in ("Cl_beta_per_rad", "Cn_beta_per_rad"):
            main[key] = w6[key]
        for key in ("dutch_roll_damping_ratio", "roll_time_constant_s", "spiral_time_to_double_s"):
            main[key] = w12[key]
    for name, check in checks.items():
        for field in ("margin", "expected_margin", "worst_margin", "best_margin"):
            if check.get(field) is not None:
                main[f"{name}.{field}"] = check[field]
    return {key: value for key, value in main.items() if value is not None}


def numbers(value):
    series = value if isinstance(value, list) else [value]
    require(series and all(type(item) in (int, float) and isfinite(item) for item in series), "nonfinite paired evidence")
    return series


def check_measurement(left, right, published, name, case, maxima, findings):
    before, after = numbers(left), numbers(right)
    require(len(before) == len(after), f"{case} {name} incompatible components")
    errors = [b-a for a, b in zip(before, after, strict=True)]
    if name in CASE_UNITS:
        units = CASE_UNITS[name]
        require(published["units"] == units, f"{case} {name} published units differ")
    else:
        units = REQUIREMENT_UNITS[name.split(".", 1)[0]]
        require(published["units"] == [units, units], f"{case} {name} published units differ")
    vector(numbers(published["first"]), before, f"{case} {name} published direct")
    vector(numbers(published["second"]), after, f"{case} {name} published reduced")
    vector(numbers(published["difference"]), errors, f"{case} {name} published difference")
    maximum = max(map(abs, errors))
    summary = maxima.setdefault(name, {})
    if maximum > summary.get("max_abs", -1):
        summary.update(max_abs=maximum, case_id=case)
    flag = "registered" if name in M8_BOUNDED else "unbounded"
    for position, (a, b, error) in enumerate(zip(before, after, errors, strict=True)):
        change = (a > 0, a < 0) != (b > 0, b < 0)
        display_zero = a == b == 0 and copysign(1, a) != copysign(1, b)
        if change or display_zero:
            classification = ("signed_zero_encoding" if display_zero else "crosses_zero" if a and b
                              else "departs_zero" if b else "reaches_zero")
            findings["signed_zero" if display_zero else flag].append({
                "case_id": case, "quantity": name, "component": position, "units": units,
                "direct": a, "reduced": b, "absolute_difference": abs(error), "classification": classification,
            })
    if name in M8_BOUNDED:
        limit = REGISTERED_LIMITS[M8_BOUNDED[name]]
        ceilings = [abs(a)*limit.maximum if limit.relative else limit.maximum for a in before]
        require(all(abs(error) <= ceiling for error, ceiling in zip(errors, ceilings, strict=True)),
                f"{case} {name} exceeds registered difference ceiling")
        if limit.relative:
            relative_error = max((abs(error/a) if a else 0 for a, error in zip(before, errors, strict=True)), default=0)
            if relative_error > summary.get("max_relative", -1):
                summary.update(max_relative=relative_error, max_relative_case=case, relative_ceiling=limit.maximum)
        else:
            summary["ceiling"] = limit.maximum
    if name in M7_BOUNDED:
        require(published["status"] == "within", f"{case} {name} M7 bounded status")
        close(published["tolerance"], ceilings[0], f"{case} {name} published ceiling")
        return "within"
    require(published["status"] == "compared", f"{case} {name} M7 unbounded status")
    return "compared"


def compare_cases(a, b, public):
    indexed = {row["first_id"]: row for row in public["pairs"]}
    require(len(indexed) == len(public["pairs"]) and indexed.keys() == a.keys() == b.keys(),
            "paired record denominator differs")
    maxima, findings, counts = {}, defaultdict(list), Counter()
    for key, left in a.items():
        right, published = b[key], indexed[key]
        require(published["second_id"] == key and published["matched_operating_inputs"] is True
                and left["condition"] == right["condition"] and left["dispatch_gap"] == right["dispatch_gap"]
                and all(left[field] == right[field] == published[field] for field in ("phase", "mode"))
                and left["execution"] != "estimate-only" and right["execution"] != "estimate-only"
                and not published["includes_estimate_only_evidence"], f"{key} matched physical identity or terminal estimate")
        a_state, b_state = left["state"], right["state"]
        require(all(a_state.get(field) == b_state.get(field) for field in SUPPORT), f"{key} changed terminal support or cause")
        require(left["checks"].keys() == right["checks"].keys() and not published["checks_changed"]
                and not published["support_changed"], f"{key} missing or changed checks")
        for name, check in left["checks"].items():
            other = right["checks"][name]
            require(all(check.get(field) == other.get(field) for field in ASSESSMENTS), f"{key} {name} decision changed")
        for field in ("loads", "avl"):
            require(bool(a_state.get(field)) == bool(b_state.get(field)), f"{key} {field} support differs")
        if a_state.get("loads"):
            for state in (a_state, b_state):
                require(all(state["loads"]["axes"][axis] == labels for axis, labels in AXES.items()),
                        f"{key} wrong numerical axes")
                vector(state["loads"]["totals"]["reference_xyz_m"], left["condition"]["cg_xyz_m"],
                       f"{key} moment reference versus installed CG")
        require(not published["profile_coverage_changed"]
                and (a_state.get("profile") or {}).get("coverage") == (b_state.get("profile") or {}).get("coverage"),
                f"{key} changed profile support")
        first, second = measurements(left), measurements(right)
        require(first.keys() == second.keys() == published["metrics"].keys(), f"{key} comparable field inventory differs")
        for name, value in first.items():
            counts[check_measurement(value, second[name], published["metrics"][name], name, key, maxima, findings)] += 1
    require(counts == public["metric_status_counts"], "published numerical comparison totals differ")
    return counts, maxima, findings


def roll_groups(rows, roles, published):
    groups = defaultdict(dict)
    for key, role in roles.items():
        if role.phase != "roll":
            continue
        row = rows[key]
        sign = role.sign
        label = f"{role.speed_m_s:g} m/s, {sign:+d}, {key.rsplit('.', 1)[-1]}"
        groups[label][key] = row["state"]
    require(groups.keys() == published.keys() and len(groups) == 12, "signed group inventory")
    results = {}
    width = REGISTERED_LIMITS["remaining_control_travel"].maximum
    for key, group in groups.items():
        require(len(group) == 4 and all(row["attempts"] for row in group.values()), f"{key} missing measured signed setting")
        direct_governor = min(group, key=lambda case: (group[case]["travel_margin_deg"], case))
        supported = {case: state for case, state in group.items() if state["parent_supported"]}
        owner = min(supported, key=lambda case: (supported[case]["travel_margin_deg"], case))
        low = group[direct_governor]["travel_margin_deg"]
        high = max(state["travel_margin_deg"] for state in group.values())
        ties = sorted(case for case, row in group.items() if row["travel_margin_deg"] <= low + width)
        summary = published[key]
        require(summary["requested"] == summary["direct_margins"] == len(group)
                and summary["unresolved_authority"] == len(group) - len(supported),
                f"{key} signed support and authority coverage")
        for name, case in (("diagnostic_governor", direct_governor), ("supported_authority_governor", owner)):
            evidence = summary[name]
            require(evidence["case_id"] == case and evidence["assessment"] == group[case]["assessment"]
                    and evidence["parent_supported"] == group[case]["parent_supported"], f"{key} wrong {name}")
            close(evidence["margin_deg"], group[case]["travel_margin_deg"], f"{key} {name} margin")
        results[key] = {"diagnostic": direct_governor, "authority": owner, "near_ties": ties,
                        "spread_deg": high-low, "authority_gaps": len(group)-len(supported)}
    return results


def audit(direct, reduced, published, expectation=None):
    bindings = pair_identity(direct, reduced)
    require(published["first"]["label"] == direct[1]["run_id"] and published["second"]["label"] == reduced[1]["run_id"],
            "comparison was generated for different runs")
    for side, (_, response) in zip(("first", "second"), (direct, reduced), strict=True):
        require(published[side]["bindings"] == response["bindings"], f"comparison {side} bindings")
    expectation = expectation or original_expectation(direct[0])
    a, first_cases, first = arm_details(direct[1], expectation, reduced=False)
    b, second_cases, second = arm_details(reduced[1], expectation, reduced=True)
    dispositions = ("support", "reason", "reason_code")
    require(first_cases.keys() == second_cases.keys() and len(first_cases) == 151
            and all(all(first_cases[key].get(field) == second_cases[key].get(field) for field in dispositions)
                    for key in first_cases), "changed public case support or reason")
    run_a, run_b = direct[1], reduced[1]
    require(all(run_a["vsm"][name] == run_b["vsm"][name] for name in ("status", "counts", "events", "condition")),
            "changed VSM coverage or events")
    for name in ("cruise", "climb"):
        x, y = (run["flow5"]["comparisons"][name] for run in (run_a, run_b))
        require(x["case_id"] == y["case_id"] and x["pitch_discrepancy"] == y["pitch_discrepancy"]
                and not x["axial_tolerance_crossed"] and not y["axial_tolerance_crossed"],
                f"{name} changed Flow5 governor, warning or axial-tolerance crossing")
    reports = [run["mission_result"]["report"] for run in (run_a, run_b)]
    require(reports[0]["requirements"].keys() == reports[1]["requirements"].keys(), "changed requirement inventory")
    for name, before in reports[0]["requirements"].items():
        after = reports[1]["requirements"][name]
        require(all(before.get(field) == after.get(field) for field in ("assessment", "governing_case")),
                f"{name} changed aggregate verdict or governor")
    counts, maxima, findings = compare_cases(a, b, published)
    axial_scope = Counter()
    for finding in findings["unbounded"]:
        if finding["quantity"] == "axial_excess_n":
            row = a[finding["case_id"]]
            axial_scope[f"{row['phase']}.{row['mode']}.{row['state']['status']}"] += 1
    both_groups = [roll_groups(rows, expectation[2], saved)
                   for rows, saved in zip((a, b), published["signed_roll_governors"], strict=True)]
    require(all(both_groups[0][key]["near_ties"] == both_groups[1][key]["near_ties"]
                and both_groups[0][key]["diagnostic"] == both_groups[1][key]["diagnostic"]
                and both_groups[0][key]["authority"] == both_groups[1][key]["authority"]
                for key in both_groups[0]), "changed signed governor or near tie population")
    require([item["case_id"] for item in first["roll"]["governors"]]
            == [item["case_id"] for item in second["roll"]["governors"]], "changed speed/sign governor")
    return {
        "direct": first, "reduced": second, "case_count": len(a), "bounds": bindings,
        "archived_comparison_counts": dict(counts), "bounded_quantity_maxima": {
            key: value for key, value in maxima.items() if key in M8_BOUNDED
        }, "unbounded_quantity_maxima": {key: value for key, value in maxima.items() if key not in M8_BOUNDED},
        "m8_numeric_sign_changes": findings["registered"], "strict_sign_agreement": not findings["registered"],
        "unbounded_numeric_sign_changes": findings["unbounded"], "axial_sign_change_roles": dict(axial_scope),
        "signed_zero_encodings": findings["signed_zero"],
        "signed_groups": both_groups,
        "native_dispatches": 0,
    }


if __name__ == "__main__":
    print(json.dumps(audit(*load_inputs()), indent=2, sort_keys=True, allow_nan=False))
