"""Bind the eight portable M9 B19 timing receipts to public candidate evidence."""

from collections import Counter, defaultdict
from gzip import decompress
import json
from math import isclose, isfinite
from pathlib import Path
import re
import sys

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "candidate"))
import check as candidate
from tools.fw_m8.binding import public_inputs


PIN = "8c98b81376702ca272269e0f08c739b7de87f012"
FOLDER = "docs/studies/fw-integration/m9/timing/b19"
REPORT_SHA = "159ef1981e7ae5e9aa2c26c9789ca75b88a75fe20183199ea77b0701d38bd2ce"
DETAIL_GZIP_SHA = "8bbb82b25f020be94f1e561e91fceba689e2733efadcf84ff72c61fcf73e5d41"
DETAIL_SHA = "5d0a67f03918562e3637e76a364088ac85ded267b6bc373bc3f21e3b8ff5f774"
ROUNDS = ("cold", "warm-1", "warm-2", "warm-3")
ORDER = ("dr", "rd", "dr", "rd")
CONFIGS = {"d": candidate.D, "r": candidate.R}
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
SUPPORT = {"direct": 130, "excluded": 16, "unresolved": 5}
RETRACTIONS = {
    "Signed roll estimate authorizing evidence or selection changed",
    "Direct roll evidence superseded a provisional estimate",
}
REQUIREMENTS = {"P1", "W2", "W3", "W4", "W5", "W7", "W9", "W10"}
DIAGNOSTICS = {"geometry", "low-speed.vsm", "flow5.cruise", "flow5.climb"}


def require(condition, label):
    if not condition:
        raise ValueError(label)


def compact_sha(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return candidate.digest(raw)


def index(rows, field):
    result = {row[field]: row for row in rows}
    require(len(result) == len(rows), f"duplicate {field} in portable evidence")
    return result


def load():
    report = candidate.decode(candidate.verified(candidate.blob(PIN, f"{FOLDER}/report.json"), REPORT_SHA, "M9 report"))
    packed = candidate.verified(candidate.blob(PIN, f"{FOLDER}/details.jsonl.gz"), DETAIL_GZIP_SHA, "M9 details gzip")
    detail = candidate.verified(decompress(packed), DETAIL_SHA, "M9 uncompressed details")
    require(detail.endswith(b"\n") and report["detail_sha256"] == DETAIL_SHA, "report details digest differs")
    return report, [candidate.decode(line) for line in detail.splitlines()]


def load_reference():
    source = candidate.tar_files(candidate._git("archive", candidate.SOURCE, "src/planeopt", "LICENSE", "pyproject.toml"))
    wheel = candidate.zip_files(candidate.verified(candidate.blob(candidate.CANDIDATE, f"{candidate.BASE}/candidate/{candidate.WHEEL}"),
                                                  candidate.WHEEL_HASH, "nominated wheel"))
    package = candidate.audit_wheel(wheel, source)
    schemas = {name: candidate.decode(candidate.verified(candidate.blob(candidate.SOURCE, f"{candidate.BASE}/contract/{name}"),
                                                        sha, name)) for name, sha in candidate.SCHEMAS.items()}
    previews = candidate.tar_files(candidate.verified(candidate.blob(candidate.CANDIDATE,
                                                                   f"{candidate.BASE}/candidate/stock-previews.tar.gz"),
                                                     candidate.PREVIEW_HASH, "candidate preview archive"))
    reduced, manifest = candidate.load_reduced()
    saved = candidate.decode(reduced[f"designs/flying-wing-1/runs/{manifest['run_id']}/result.json"])
    candidate.audit_deployment(saved, package["model_sha256"])
    captures = {
        "d": (previews, "candidate-b19", "b19-screen.json"),
        "r": (reduced, "preview03-b19-reduced", "b19-reduced-screen.json"),
    }
    plans, artifacts = {}, {}
    saved_mission = saved["mission"]
    for side, (files, prefix, request_name) in captures.items():
        exchange = candidate.capture(files, prefix)
        request = candidate.blob(candidate.SOURCE, f"{candidate.BASE}/workflow/requests/{request_name}")
        args = candidate.decode(request)["arguments"]
        require(exchange[0]["arguments"] == {**args, "preview": True}, "public request differs from the frozen preview")
        candidate.validate(candidate.decode(request), schemas, CONFIGS[side], "request")
        plans[side] = candidate.audit_preview(exchange, schemas, "b19", CONFIGS[side], saved_mission)
        artifacts[side] = {"request": candidate.digest(request),
                           "preview": candidate.digest(files[f"{prefix}/response.json"])}
    expectation, roles = candidate.derive_roles("b19", saved["mission_declaration"], saved_mission)
    for rows in plans.values():
        candidate.audit_roles(rows, "b19", expectation, roles)
    source = public_inputs("b19")
    input_digests = {name: candidate.digest(content) for name, content in source.members.items()}
    require(input_digests == {f"inputs/{name}": sha for name, sha in saved["bindings"]["snapshot_hashes"].items()},
            "nominated B19 snapshot differs from independently authenticated public bytes")
    intent = yaml.safe_load(source.members[f"{source.design}/intent.yaml"])
    limits = {row["id"]: {name: item["value"] for name, item in row.get("numbers", {}).items()}
              for row in intent["requirements"]}
    historical_support = {row["case_id"]: row["support"] for row in saved["cases"]}
    check_names = {key: set(row["checks"]) for key, row in saved["mission_result"]["records"].items()}
    return dict(package=package, plans=plans, roles=roles, artifacts=artifacts, inputs=input_digests,
                limits=limits, support=historical_support, stops=saved_mission["signed_control_stops_deg"],
                check_names=check_names)


def audit_report_identity(report, details, reference):
    require((report["schema"], report["workload"], report["purpose"]) ==
            ("fw-m9-candidate-timing-audit-v1", "b19", "nominal"), "unexpected M9 report scope")
    require((report["candidate"], report["source"], report["model_sha256"], report["service_wheel_sha256"],
             report["stock_avl_sha256"]) == (candidate.CANDIDATE, candidate.SOURCE, reference["package"]["model_sha256"],
                                             candidate.WHEEL_HASH, candidate.AVL),
            "reported campaign does not bind the nominated stock deployment")
    host = report["host_policy"]
    require(host["cpu_affinity"] == list(range(8)) and host["service_memory_limit_mib"] == candidate.RESOURCES["memory_mib"],
            "reported campaign resource identity differs from nomination")
    require(report["campaign_completed"] is True and report["eligible_timing_claim"] is False
            and report["m8_independent_review_required"] is True and not report["campaign_issues"],
            "public campaign outcome or review gate differs")
    scheduled = [(f"b19-{name}-{side}", name, side) for name, order in zip(ROUNDS, ORDER, strict=True) for side in order]
    require([(row["id"], row["round"], row["arm"]) for row in report["attempts"]] == scheduled,
            "timed receipt order, arm or round differs")
    require([row["round"] for row in report["pairs"]] == list(ROUNDS), "timed pair rounds differ")
    wanted_details = [(kind, key) for name, order in zip(ROUNDS, ORDER, strict=True)
                      for kind, key in (("attempt", f"b19-{name}-{order[0]}"), ("attempt", f"b19-{name}-{order[1]}"), ("pair", name))]
    require([(row["kind"], row.get("id", row.get("round"))) for row in details] == wanted_details,
            "portable detail order or coverage differs")
    for category in ("capture", "result", "wire"):
        digests = [row["artifact_sha256"][category] for row in report["attempts"]]
        require(len(set(digests)) == len(scheduled) and all(DIGEST.fullmatch(sha) for sha in digests),
                f"timed {category} captures lack distinct exact identities")
    for field in ("saved_result_sha256", "scheduler_sha256"):
        require(len({row["saved"][field] for row in report["attempts"]}) == len(scheduled),
                f"timed attempt reuses {field}")
    require(len({row["original_attempt_sha256"] for row in report["attempts"]}) == len(scheduled)
            and all(DIGEST.fullmatch(row["original_attempt_sha256"]) for row in report["attempts"]),
            "original timed attempt identity differs")


def audit_attempt(attempt, detail, reference):
    side = attempt["arm"]
    plan = reference["plans"][side]
    cases = detail["cases"]
    originals = detail["original_files"]
    saved = attempt["saved"]
    label = attempt["id"]
    require(attempt["status"] == attempt["client"]["status"] == "completed"
            and detail["id"] == label, f"{label} lacks a completed matching receipt")
    require(all(attempt["artifact_sha256"][key] == sha for key, sha in reference["artifacts"][side].items()),
            f"{label} request or preview identity differs")
    require(originals["result.json"] == saved["saved_result_sha256"] == detail["saved_result_sha256"]
            and originals["scheduler.json"] == saved["scheduler_sha256"] == detail["scheduler_sha256"],
            f"{label} original result or scheduler SHA-256 differs")
    require(len(originals) == saved["original_file_count"] and compact_sha(originals) == saved["original_inventory_sha256"]
            and all(DIGEST.fullmatch(sha) for sha in originals.values()), f"{label} original file inventory differs")
    require({name: sha for name, sha in originals.items() if name.startswith("inputs/")} == reference["inputs"],
            f"{label} staged B19 input bytes differ")
    objects = {key.removeprefix("objects/") for key, sha in originals.items()
               if key.startswith("objects/") and key.removeprefix("objects/") == sha}
    require(len(objects) == saved["evidence_object_count"] == sum(name.startswith("objects/") for name in originals),
            f"{label} wrong content-addressed object inventory")
    require(cases.keys() == plan.keys() and Counter(row["support"] for row in cases.values()) == SUPPORT,
            f"{label} missing role or terminal support budget")
    roles = reference["roles"]
    require(len({row["public_case_sha256"] for row in cases.values()}) == len(plan),
            f"{label} duplicate published case hash")
    dense = [row["dense_case_object_sha256"] for row in cases.values() if row["dense_case_object_sha256"] is not None]
    require(len(set(dense)) == len(dense) == len(roles) - sum(bool(row.get("alias_of")) for row in plan.values()),
            f"{label} duplicate or missing dense case object address")
    for key, row in cases.items():
        expected = plan[key]
        require(row["category"] == expected["category"] and row["support"] == reference["support"][key]
                and DIGEST.fullmatch(row["public_case_sha256"]), f"{label} {key} changed case role or support")
        if key in DIAGNOSTICS:
            require(row["saved_case_pointer"] is None and row["native_evidence_pointer"] is None
                    and row["observation_hashes"] is None and row["dense_case_object_sha256"] is None
                    and row["reused_from_case"] is None and row["reused_dense_case_object_sha256"] is None
                    and row["reused_native_evidence_pointer"] is None,
                    f"{label} {key} presents a diagnostic as a mission observation")
            continue
        require(key in roles and row["saved_case_pointer"] == f"/mission_result/records/{key}"
                and row["observation_hashes"].keys() == {"full", "summary"}
                and all(DIGEST.fullmatch(sha) for sha in row["observation_hashes"].values()),
                f"{label} {key} lacks its own saved mission pointer")
        alias = expected.get("alias_of")
        require(row["reused_from_case"] == alias, f"{label} {key} misbound reuse")
        if alias:
            parent = cases[alias]
            require(row["dense_case_object_sha256"] is None and row["native_evidence_pointer"] is None
                    and row["reused_dense_case_object_sha256"] == parent["dense_case_object_sha256"] in objects
                    and row["reused_native_evidence_pointer"] == parent["native_evidence_pointer"]
                    and row["observation_hashes"] == parent["observation_hashes"],
                    f"{label} {key} reuse differs from its authorized source")
        else:
            require(row["dense_case_object_sha256"] in objects and row["native_evidence_pointer"] == f"/evidence_index/{key}"
                    and row["reused_native_evidence_pointer"] is None and row["reused_dense_case_object_sha256"] is None,
                    f"{label} {key} dense observation is missing or misbound")
        loads = row["avl_reference"]
        if loads is not None:
            condition = expected["condition"]
            cg = condition["cg_xyz_m"]
            require(loads["actual_cg_geometry_m"] == cg == loads["point_geometry_m"]
                    and loads["dimensions"] == {key: condition["reference"][key] for key in ("area_m2", "span_m", "chord_m")},
                    f"{label} {key} AVL reference differs from the authenticated plan")
    require(saved["observations"] == {"thin_states_verified": len(roles), "reused_sources_verified": 1},
            f"{label} claimed observation denominator differs")
    return audit_roll_lineage(attempt, detail, roles)


def audit_roll_lineage(attempt, detail, roles):
    lineage = defaultdict(list)
    history = detail["signed_roll_history"]
    saved = attempt["saved"]["signed_roll"]
    if attempt["arm"] == "d":
        require(not history and saved == dict(finalized=0, published=0, retracted=0, retraction_reasons={}),
                "stock direct receipt includes estimate traffic")
        return 0
    cases = detail["cases"]
    changes = Counter()
    for row in history:
        key = row["case_id"]
        role = roles[key]
        prior = lineage[key]
        require(role.phase == "roll" and row["sign"] == role.sign and row["source_id"] == role.parent_id
                and row["source_sha256"] == cases[role.parent_id]["observation_hashes"]["full"]
                and row["id"] == f"roll-estimate:{key}:{len(prior) + 1}"
                and DIGEST.fullmatch(row["estimate_sha256"]) and row["finalized"] is False,
                f"{key} projected estimate lacks its authorized role or parent")
        retraction = row["retraction"]
        require(retraction["event"] == "retraction" and retraction["configuration"] == candidate.R
                and retraction["case_id"] == key and retraction["observation_id"] == row["id"]
                and retraction["reason"] in RETRACTIONS and row["received_s"] <= row["retraction_received_s"]
                and row["server_s"] <= retraction["elapsed_s"],
                f"{key} projected estimate has no matching retraction")
        require(not prior or (prior[-1][0] != "Direct roll evidence superseded a provisional estimate"
                              and prior[-1][1] < retraction["sequence"] and prior[-1][2] < row["received_s"]),
                f"{key} estimate published before retraction or after direct replacement")
        changes[retraction["reason"]] += 1
        prior.append((retraction["reason"], retraction["sequence"], row["retraction_received_s"]))
    signed = {key for key, role in roles.items() if role.phase == "roll"}
    require(lineage.keys() == signed and all(items[-1][0] == "Direct roll evidence superseded a provisional estimate"
                                            and cases[key]["support"] == "direct" for key, items in lineage.items())
            and saved == dict(finalized=0, published=len(history), retracted=len(history), retraction_reasons=dict(changes)),
            "reduced signed estimates remain active or final direct settings are missing")
    return len(history)


def metric(row, key, arm, unit):
    value = row["metrics"][key]
    require(value["units"] in (unit, [unit, unit]), f"{row['d']} {key} unit differs")
    result = value[arm]
    require(type(result) in (int, float) and isfinite(result), f"{row['d']} {key} has no finite recorded value")
    return result


def disposition(row, arm, checks, limits):
    key = row["d"]
    margins = {}
    for criterion, unit, width in (("W2", "MAC", limits["W2"]["static_margin_band"]),
                                  ("W3", "deg", limits["W3"]["pitch_trim_band"])):
        if criterion not in checks:
            continue
        nominal = metric(row, f"{criterion}.expected_margin", arm, unit)
        worst = metric(row, f"{criterion}.worst_margin", arm, unit)
        require(isclose(worst, nominal - width, rel_tol=0, abs_tol=1e-8)
                and isclose(worst, metric(row, f"{criterion}.margin", arm, unit), rel_tol=0, abs_tol=1e-8),
                f"{key} {criterion} comparison band differs")
        if criterion == "W3":
            pitch = metric(row, "elevator_deg", arm, "deg")
            bound = limits["W3"]["elevon_throw"] * limits["W3"]["trim_throw_max"]
            require(isclose(nominal, bound - abs(pitch), rel_tol=0, abs_tol=1e-8)
                    and isclose(metric(row, "W3.best_margin", arm, "deg"), bound - max(0., abs(pitch) - width),
                                rel_tol=0, abs_tol=1e-8), f"{key} W3 signed command window differs")
        else:
            require(isclose(metric(row, "W2.best_margin", arm, "MAC"), nominal + width, rel_tol=0, abs_tol=1e-8),
                    f"{key} W2 retained margin band differs")
        label = "pass" if nominal >= width else "fail" if nominal < -width else "marginal"
        require(checks[criterion]["assessment"] == label, f"{key} {criterion} classification differs")
        margins[criterion] = ("unresolved" if checks[criterion]["conditional"] else label, worst)
    if "W6" in checks:
        yaw, roll = (metric(row, name, arm, "1/rad") for name in ("Cn_beta_per_rad", "Cl_beta_per_rad"))
        threshold, band = limits["W6"]["cn_beta_min"], limits["W6"]["avl_band"]
        worst_yaw, worst_roll = yaw - abs(yaw) * band - threshold, -(roll + abs(roll) * band)
        label = "fail" if yaw < threshold or roll >= 0 else "marginal" if worst_yaw < 0 or worst_roll <= 0 else "pass"
        require(checks["W6"]["assessment"] == label, f"{key} W6 directional classification differs")
        margins["W6"] = (label, min(worst_yaw, worst_roll))
    if "W12" in checks:
        damping = metric(row, "dutch_roll_damping_ratio", arm, "1")
        require(damping < limits["W12"]["dutch_roll_damping_min"] and checks["W12"]["assessment"] == "fail",
                f"{key} W12 nominal damping failure differs")
        margins["W12"] = ("fail", damping - limits["W12"]["dutch_roll_damping_min"])
    return margins


def case_kind(plan, role, arm):
    if role.gap:
        return "excluded"
    if plan.get("alias_of"):
        return "reused"
    if role.phase == "static":
        return "static"
    if arm == "r" and "local_iterations" in plan.get("method_bounds", {}):
        return "bounded-powered"
    return "direct"


def audit_governors(rows, detail, reference):
    requirements = detail["requirements"]
    require(requirements.keys() == REQUIREMENTS, "requirement summary inventory differs")
    roles, plans, limits = reference["roles"], reference["plans"], reference["limits"]
    output = {}
    for position, side, arm in ((0, "d", "first"), (1, "r", "second")):
        scope, all_margins, roll_groups, travel = defaultdict(dict), defaultdict(dict), defaultdict(dict), {}
        for key, item in rows.items():
            role = roles[key]
            condition = plans[side][key]["condition"]
            nominal = condition["mass_case"] == "expected" and role.phase in {"cruise", "launch", "fast"} and role.mode in {"off", "level"}
            decisions = disposition(item, arm, item["checks"][position], limits)
            for criterion, governed in decisions.items():
                all_margins[criterion][key] = governed
            for criterion in ("W2", "W3"):
                if nominal and (criterion == "W3" or role.phase == "cruise"):
                    scope[criterion][key] = decisions.get(criterion, ("unresolved", None))
            primary_launch = role.phase == "launch" and role.context_id == "warm-expected"
            if (nominal or primary_launch) and ("elevator_deg" in item["metrics"]):
                pitch = metric(item, "elevator_deg", arm, "deg")
                travel[key] = min(min(pitch - low, high - pitch) for low, high in reference["stops"].values())
                travel[key] -= limits["W3"]["pitch_trim_band"]
        cap = max(0., min(travel.values()))
        left, right = (reference["stops"][name] for name in ("left", "right"))
        for key, role in roles.items():
            if role.phase != "roll":
                continue
            item = rows[key]
            parent = rows[role.parent_id]
            pitch = metric(parent, "elevator_deg", arm, "deg") + role.pitch_offset_deg
            command = metric(item, "required_roll_deg", arm, "deg")
            low = max(right[0] - pitch, pitch - left[1], -cap)
            high = min(right[1] - pitch, pitch - left[0], cap)
            margin = min(command - low, high - command)
            require(isclose(metric(item, "pitch_deg", arm, "deg"), pitch, rel_tol=0, abs_tol=1e-8)
                    and isclose(metric(item, "travel_margin_deg", arm, "deg"), margin, rel_tol=0, abs_tol=1e-8),
                    f"{side} {key} signed parent pitch or command travel differs")
            group = f"{role.speed_m_s:g} m/s, {role.sign:+d}, {key.rsplit('.', 1)[-1]}"
            roll_groups[group][key] = (margin, parent["support"][position] == "direct")
        result = {}
        for criterion in ("W2", "W3"):
            candidates = scope[criterion]
            labels = {label for label, _ in candidates.values()}
            aggregate = next(label for label in ("unresolved", "fail", "marginal", "pass") if label in labels)
            governor = min((margin, key) for key, (_, margin) in candidates.items() if margin is not None)[1]
            reported = requirements[criterion][arm]
            require((reported["assessment"], reported["governing_case"]) == (aggregate, governor),
                    f"{side} {criterion} aggregate classification or governor differs")
            result[criterion] = governor
        w4 = requirements["W4"][arm]
        result["W4"] = min((margin, key) for key, margin in travel.items())[1]
        require(w4["assessment"] == "unresolved" and w4["governing_case"] == result["W4"],
                f"{side} W4 travel governor or unresolved authority differs")
        summaries = detail["signed_roll_governors"][position]
        require(roll_groups.keys() == summaries.keys() and len(roll_groups) == 12, f"{side} signed group coverage differs")
        authority = []
        for group, settings in roll_groups.items():
            summary = summaries[group]
            qualified = {key: margin for key, (margin, eligible) in settings.items() if eligible}
            require(len(settings) == summary["requested"] == summary["direct_margins"] == 4
                    and summary["unresolved_authority"] == 4 - len(qualified), f"{side} {group} changed roll authority")
            governors = {"diagnostic_governor": min((margin, key) for key, (margin, _) in settings.items()),
                         "supported_authority_governor": min((margin, key) for key, margin in qualified.items())}
            authority.extend((margin, key) for key, margin in qualified.items())
            for name, (margin, key) in governors.items():
                observed = summary[name]
                eligible = settings[key][1]
                require(observed["case_id"] == key and observed["parent_supported"] == eligible
                        and observed["assessment"] == ("pass" if eligible else "unresolved")
                        and isclose(observed["margin_deg"], margin, rel_tol=0, abs_tol=1e-8),
                        f"{side} {group} {name} differs")
        margin, key = min(authority)
        w5 = requirements["W5"][arm]
        require(w5["assessment"] == "unresolved" and w5["governing_direct_setting"][0] == key
                and isclose(w5["governing_direct_setting"][1], margin, rel_tol=0, abs_tol=1e-8),
                f"{side} W5 global direct setting or unresolved authority differs")
        result["W5"] = key
        result["roll_without_parent_authority"] = 48 - len(authority)
        for criterion in ("W6", "W12"):
            measured = all_margins[criterion]
            require(len(measured) == 24 and all(label == "fail" for label, _ in measured.values()),
                    f"{side} {criterion} cruise scope or nominal failure differs")
            result[f"{criterion}_retained_minimum"] = min((margin, key) for key, (_, margin) in measured.items())[1]
        for criterion in ("P1", "W7", "W9", "W10"):
            summary = requirements[criterion][arm]
            require(summary["assessment"] == "unresolved" and summary["governing_case"] is None
                    and summary.get("reason"), f"{side} {criterion} required physical gap disappeared")
        output[side] = result
    require(output["d"] == output["r"], "paired governing conditions or remaining authority differ")
    for criterion, row in requirements.items():
        require(row["assessment_changed"] is False and row["matched_governor"] is not False
                and row["first"]["assessment"] == row["second"]["assessment"],
                f"paired {criterion} published decision differs")
    return output["d"]


def audit_diagnostics(rows, detail, reference):
    diagnostics = detail["diagnostic_readback"]
    vsm = diagnostics["vsm"]
    require(len(vsm) == 2 and vsm[0] == vsm[1], "paired retained VSM diagnostic differs")
    summary = vsm[0]
    condition = summary["condition"]
    samples = summary["samples"]
    require(summary["status"] == "operating_support_gap" and condition["fins"] is False
            and condition["speed_ms"] == 8 and condition["thrust_n"] == condition["elevon_deg"] == 0
            and [row["alpha_deg"] for row in samples] == list(range(0, 17, 2))
            and [row["alpha_deg"] for row in samples if row["operating_supported"]] == [0, 2, 4, 6]
            and all(row["operating_supported"] or row["failure_reason"] for row in samples),
            "bare neutral VSM coverage or remaining gap differs")
    flow = diagnostics["flow5"]
    require(len(flow) == 2, "paired Flow5 arms differ")
    selected = {}
    for phase, quantity, choose, unit in (("cruise", "electrical_power_w", max, "W"), ("climb", "climb.margin", min, "m/s")):
        governors = []
        for side, arm, report in zip(("d", "r"), ("first", "second"), flow, strict=True):
            plan = reference["plans"][side][f"flow5.{phase}"]
            selection = report["selection"][phase]
            eligible = index(selection["eligible"], "case_id")
            require(set(plan["depends_on"]) == set(selection["considered_cases"]) == eligible.keys()
                    and selection["coverage"] == "complete", f"{side} Flow5 {phase} parent denominator differs")
            governor = choose((metric(rows[key], quantity, arm, unit), key) for key in eligible)[1]
            bound = selection["selected"]
            summary = report["comparisons"][phase]
            require(bound == eligible[governor] and summary["case_id"] == governor and summary["status"] == "compared"
                    and isclose(bound["value"], metric(rows[governor], quantity, arm, unit), rel_tol=0, abs_tol=1e-8)
                    and summary["pitch_discrepancy"] is True and summary["axial_tolerance_crossed"] is False,
                    f"{side} Flow5 {phase} governor, pitch warning or axial disposition differs")
            governors.append(governor)
        require(governors[0] == governors[1], f"paired Flow5 {phase} selected parent differs")
        selected[phase] = governors[0]
    return selected


def audit_pair(report, detail, attempts, reference):
    require(report["round"] == detail["round"] and report["complete_client_pair"] is True,
            "paired decision evidence belongs to another round")
    rows = index(detail["matched_cases"], "d")
    roles = reference["roles"]
    require(rows.keys() == roles.keys(), "paired physical decision roster is incomplete")
    for key, item in rows.items():
        require(item["r"] == key and item["physical_inputs_match"] is True and item["checks_changed"] is False,
                f"{key} wrong case match or reported checks changed")
        require(item["checks"][0] == item["checks"][1] and item["checks"][0].keys() == reference["check_names"][key],
                f"{key} missing or changed decision checks")
        require(item["support"] == [row["cases"][key]["support"] for row in attempts],
                f"{key} paired support differs from attempt evidence")
        require(item["evidence_kind"] == [case_kind(reference["plans"][side][key], roles[key], side) for side in ("d", "r")],
                f"{key} estimate, reduction or reuse classification differs")
    saved = report["saved_comparison"]
    require(saved["matched_cases"] == saved["compatible_physical_inputs"] == len(rows)
            and saved["independent_qualification_required"] is True
            and all(not value for value in saved["review_items"].values()), "paired decision summary differs")
    return dict(governors=audit_governors(rows, detail, reference), flow5=audit_diagnostics(rows, detail, reference),
                mission_roles=len(rows))


def audit(report, details, reference):
    audit_report_identity(report, details, reference)
    by_id = index([row for row in details if row["kind"] == "attempt"], "id")
    pair_details = index([row for row in details if row["kind"] == "pair"], "round")
    replay = {}
    for attempt in report["attempts"]:
        label = attempt["id"]
        replay[label] = dict(plan_sha256=candidate.PLANS["b19", CONFIGS[attempt["arm"]]],
                             roles=len(by_id[label]["cases"]), inputs=len(reference["inputs"]),
                             estimate_publications=audit_attempt(attempt, by_id[label], reference))
    output = {}
    for report_pair, order in zip(report["pairs"], ORDER, strict=True):
        name = report_pair["round"]
        require(report_pair["attempts"] == [f"b19-{name}-{side}" for side in order], f"{name} pair attempt identity differs")
        output[name] = audit_pair(report_pair, pair_details[name], [by_id[f"b19-{name}-{side}"] for side in ("d", "r")], reference)
    return dict(attempts=replay, pair_decisions=output, installed_identity_source="reported campaign projection",
                portable_bindings="exact candidate wheel, public request/preview and input bytes; saved artifact hash locators")


if __name__ == "__main__":
    print(json.dumps(audit(*load(), load_reference()), indent=2, sort_keys=True))
