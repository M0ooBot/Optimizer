"""Project exact B06 launch and signed-roll evidence from the sealed offline exchange."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import sys
from types import SimpleNamespace


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import saved_result_exchange as exchange


AUDIT_SHA256 = "dea6e2890ef700e6163491c408e384260eaa50d0963111cf93181224f4dedfbd"
MANIFEST_SHA256 = "1ee2f778f60015e0041ebb9d455b8f679d6231d8d8dd24d914eea2b254fa2115"
LAUNCH_FIELDS = ("alpha_deg", "elevator_deg", "electrical_power_w", "thrust_n", "climb_rate_m_s",
                 "axial_excess_n", "normal_residual_n", "pitch_residual_nm", "moment_body_nm")
ROLL_FIELDS = ("pitch_deg", "helix", "available_roll_range_deg", "diagnostic_common_roll_deg",
               "travel_margin_deg", "endpoint_residuals", "parent_supported", "band_offset_deg")
ESTIMATE_FIELDS = ("pitch_deg", "helix", "available_roll_range_deg", "required_roll_deg",
                   "travel_margin_deg", "local_travel_margin_deg", "command_band_deg", "direct_reason")
LAUNCH_OMITTED = ("warm-high.launch.initial.level", "design-high.launch.initial.level")
LAUNCH_PARENT = tuple(f"warm-expected.launch.initial.{mode}" for mode in ("off", "level", "full", "steady"))
ROLL = tuple(f"{parent}.roll.{sign}.{offset}" for parent in LAUNCH_PARENT
             for sign in ("minus", "plus") for offset in ("high", "low"))


def project(data, fields):
    return {field: data[field] for field in fields if field in data}


def disposition(row, saved_attempts):
    starts = row["counts"].get("process_starts", 0)
    exchange.require(starts == len(saved_attempts), "Selected role starts differ from saved attempt references")
    if row["execution"] == "estimate-only":
        exchange.require(starts == 0, "Estimate-only role has a native attempt")
        return "estimate_only"
    if starts:
        return "native_dispatched"
    if row["state"].get("powered_prediction", {}).get("outcome") == "initialization-gap":
        return "blocked_before_native_seed_initialization"
    if row["state"].get("gap") == "No signed differential travel interval at this pitch":
        return "travel_precheck_without_native"
    return "no_native_start"


def summarize(saved, selected):
    mission = saved["mission_result"]
    records = mission["records"]
    public = {row["case_id"]: row for row in saved["cases"]}
    counts = Counter()
    by_case = {}
    for case, row in records.items():
        counts[row["phase"]] += row["counts"].get("process_starts", 0)
        if case not in selected:
            continue
        state = row["state"]
        index = saved["evidence_index"][case]
        exchange.require(index["case"] in saved["blob_index"], "Saved case evidence object is missing")
        entry = dict(execution=row["execution"], support=public[case]["support"],
                     disposition=disposition(row, index["attempts"]),
                     state=project(state, ("status", "aero_status", "assessment", "gap")),
                     counts={field: row["counts"].get(field, 0)
                             for field in ("process_starts", "electrical_solves", "direct_evaluations")},
                     saved_attempt_ordinals=sorted(map(int, index["attempts"])),
                     dense_object_sha256=index["case"], observation_sha256=row["observation_hashes"])
        if row["phase"] == "roll":
            entry["w4_nominal"] = row["w4_nominal"]
            entry["direct_or_precheck"] = project(state, ROLL_FIELDS)
            entry["estimate"] = project(state.get("reduction_estimate", {}), ESTIMATE_FIELDS)
        else:
            entry["state"].update(project(state, LAUNCH_FIELDS))
            entry["w3"] = project(row["checks"].get("W3", {}),
                                  ("assessment", "conditional", "evidence_resolved", "reason", "margin", "units"))
            if "powered_prediction" in state:
                entry["prediction"] = project(state["powered_prediction"],
                                              ("initialization", "outcome", "power_lookups", "local_iterations"))
        by_case[case] = entry
    exchange.require(by_case.keys() == selected, "A selected exact role is missing")
    exchange.require(sum(counts.values()) == saved["counts"]["avl"]["process_starts"], "Native starts do not reconcile")
    requirements = mission["report"]["requirements"]
    return dict(mission_cases=len(records), avl_process_starts_by_phase=dict(counts), roles=by_case,
                requirements={key: project(requirements[key], ("assessment", "governing_case")) for key in ("W3", "W4", "W5")},
                roles_with_avl_starts=sorted(case for case, row in records.items() if row["counts"].get("process_starts", 0)))


def summarize_pairs(detail, report, bundle, inventory):
    ordered = {row["round"]: row for row in report["pairs"]}
    evidence = {row["round"]: row for row in detail if row["kind"] == "pair"}
    attempt_details = {row["id"]: row for row in detail if row["kind"] == "attempt"}
    exchange.require(ordered.keys() == evidence.keys(), "Pair comparison inventory differs")
    selected = set(LAUNCH_OMITTED + LAUNCH_PARENT + ROLL)
    for round_name, pair in ordered.items():
        comparison = evidence[round_name]
        review = pair["saved_comparison"]["review_items"]
        arms = {}
        for attempt in report["attempts"]:
            if attempt["round"] != round_name:
                continue
            name = f"{attempt['id']}/result.json.gz"
            raw = gzip.decompress(exchange.read_bound(bundle, name, inventory[name]["gzip_sha256"]))
            exact = attempt["saved"]["saved_result_sha256"]
            saved = json.loads(exchange.bound(raw, exact))
            attempts_source = attempt_details[attempt["id"]]
            exchange.require(attempts_source["saved_result_sha256"] == exact, "Attempt details bind different saved bytes")
            archived_estimates = [project(row, ("case_id", "estimate_sha256", "finalized", "source_sha256"))
                                  | {"retraction_reason": (row["retraction"] or {}).get("reason")}
                                  for row in attempts_source["signed_roll_history"] if row["case_id"] in selected]
            arms[attempt["arm"]] = summarize(saved, selected) | dict(saved_result_sha256=exact,
                                                                     signed_roll_estimate_history=archived_estimates,
                                                                     work=project(attempt["work"], (
                                                                         "native_operating_points_completed",
                                                                         "native_processes_reaped", "native_retries_started")))
        d_starts, r_starts = (set(arms[arm].pop("roles_with_avl_starts")) for arm in ("d", "r"))
        missing = Counter()
        asymmetry = {}
        changed_checks = {}
        for match in comparison["matched_cases"]:
            case = match["d"]
            for metric, ledger in match["metrics"].items():
                if ledger["status"] != "missing":
                    continue
                side = missing_side(ledger)
                missing[side] += 1
                if side != "both":
                    asymmetry.setdefault(case, {}).setdefault(side, []).append(metric)
            if match["checks_changed"]:
                changed_checks[case] = match["checks"]
        governors = [{name: evidence for name, evidence in arm.items() if name.startswith("8 m/s")}
                     for arm in comparison["signed_roll_governors"]]
        yield dict(round=round_name, arms=arms, d_avl_starts_only_roles=sorted(d_starts - r_starts),
                   r_avl_starts_only_roles=sorted(r_starts - d_starts), missing_metric_counts=dict(missing),
                   asymmetric_missing_metrics=asymmetry, changed_case_checks=changed_checks,
                   signed_roll_governors=governors,
                   audit_review=project(review, ("changed_physical_inputs", "changed_requirements", "changed_support",
                                                 "changed_diagnostic_dispositions")),
                   metric_status_counts=pair["saved_comparison"]["metric_status_counts"],
                   signed_load_ledger_entries=len(pair["saved_comparison"]["signed_pitch_load_changes"]))


def missing_side(ledger):
    first, second = ledger["first"], ledger["second"]
    exchange.require(first is None or second is None, "Missing metric has both values")
    if first is None and second is None:
        return "both"
    return "d_missing" if first is None else "r_missing"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True, help="Restricted saved-result exchange for B06")
    args = parser.parse_args()
    try:
        report, key = exchange.read_audit(HERE / "report.json", AUDIT_SHA256)
        args.audit_sha256, args.manifest_sha256 = AUDIT_SHA256, MANIFEST_SHA256
        verified = exchange.verify(args, report, key)
        exchange.require(verified["scope"] == "private_saved" and verified["artifacts"] == 8,
                         "Use the exact private B06 originals")
        manifest = json.loads(exchange.read_bound(args.bundle, "manifest.json", MANIFEST_SHA256))
        raw_detail = gzip.decompress((HERE / "details.jsonl.gz").read_bytes())
        detail = list(map(json.loads, exchange.bound(raw_detail, report["detail_sha256"]).splitlines()))
        payload = dict(schema="fw-m9-b06-launch-roll-v1", saved_manifest_sha256=MANIFEST_SHA256,
                       input_bindings=project(report, ("candidate", "source", "service_wheel_sha256", "model_sha256",
                                                       "stock_avl_sha256")),
                       audit_sha256=AUDIT_SHA256, detail_sha256=report["detail_sha256"],
                       pairs=list(summarize_pairs(detail, report, args.bundle, manifest["files"])))
        exchange.require(not exchange.disclosure_findings(payload), "Portable projection has path or credential patterns")
    except (OSError, ValueError, KeyError, TypeError, IndexError, EOFError) as error:
        parser.exit(2, f"B06 evidence could not be verified ({type(error).__name__}).\n")
    print(json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False))


if __name__ == "__main__":
    main()
