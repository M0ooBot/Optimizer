"""Reconstruct public M9 findings from pinned audit, wire and exact saved indexes."""

import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess


REVISION = "13a3d8bf6ddfde82a9f7caa6f723bac1bcf53c53"
TIMING = "docs/studies/fw-integration/m9/timing"
PINS = {
    "b19": {
        "audit": "159ef1981e7ae5e9aa2c26c9789ca75b88a75fe20183199ea77b0701d38bd2ce",
        "wire": "7fe4b137d0f732bac4595511852067334b4a8722a38f6d3c850e71cc15960876",
        "manifest": "5f792e47bfa8e7a593c3b30a99fe5097a18f30f664b6c75d018d9e4fc3deac31",
        "crossings": 16,
        "cases": 147,
    },
    "b06": {
        "audit": "dea6e2890ef700e6163491c408e384260eaa50d0963111cf93181224f4dedfbd",
        "wire": "ff81490d6eabcc1ceb35d8794f6f4efbe1f512f2d7f0182313a83e31072b5f47",
        "manifest": "1ee2f778f60015e0041ebb9d455b8f679d6231d8d8dd24d914eea2b254fa2115",
        "crossings": 17,
        "cases": 155,
    },
}
ROUNDS = ("cold", "warm-1", "warm-2", "warm-3")
METHODS = {"d": "stock-direct-v1", "r": "stock-reduced-v1"}
SEED_CASES = {"warm-high.launch.initial.level", "design-high.launch.initial.level"}
ROLL_CASES = {f"warm-expected.launch.initial.{mode}.roll.{sign}.high"
              for mode in ("level", "full", "steady") for sign in ("minus", "plus")}
OFF_CASES = {f"warm-expected.launch.initial.off.roll.{sign}.high" for sign in ("minus", "plus")}
BAD_OUTPUT = re.compile(r"[\\/]|-----BEGIN |\bfw_routine-|\bgh[pousr]_[A-Za-z0-9]", re.IGNORECASE)


def require(test, description):
    if not test:
        raise ValueError(description)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def bound(raw, expected, description):
    require(digest(raw) == expected, description)
    return raw


def sealed_git_blob(git, wing, name):
    return subprocess.run(
        [git, "show", f"{REVISION}:{TIMING}/{wing}/{name}"],
        check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    ).stdout


def safe_read(root, relative):
    path = root
    require(root.is_dir() and not root.is_symlink(), "Invalid bundle directory")
    for part in relative.split("/"):
        path /= part
        require(not path.is_symlink(), "Unexpected symlink in the bundle")
    require(path.is_file(), "Expected bundle artifact is missing")
    return path.read_bytes()


def open_sources(git, wing, bundle):
    pins = PINS[wing]
    report = json.loads(bound(sealed_git_blob(git, wing, "report.json"), pins["audit"], "Audit digest differs"))
    raw_details = gzip.decompress(sealed_git_blob(git, wing, "details.jsonl.gz"))
    details = [json.loads(line) for line in bound(raw_details, report["detail_sha256"],
                                                  "Decoded detail digest differs").splitlines()]
    manifest = json.loads(bound(safe_read(bundle, "manifest.json"), pins["manifest"], "Bundle manifest digest differs"))
    require(report["schema"] == "fw-m9-candidate-timing-audit-v1"
            and report["campaign_completed"] and report["purpose"] == "nominal" and report["workload"] == wing,
            "Expected the sealed nominal campaign")
    require(manifest["schema"] == "fw-m9-saved-result-exchange-v1"
            and manifest["scope"] == "private_saved" and manifest["saved_results_in_bundle"]
            and manifest["key"] == manifest["workload"] == wing and manifest["purpose"] == "nominal"
            and manifest["audit_sha256"] == pins["audit"]
            and manifest["source_revision"] == report["source"]
            and manifest["wheel_sha256"] == report["service_wheel_sha256"],
            "Wrong bundle scope or immutable deployment binding")
    attempts = {row["id"]: row for row in report["attempts"]}
    require(len(attempts) == 8 and len(manifest["attempts"]) == 8
            and set(manifest["files"]) == {f"{name}/result.json.gz" for name in attempts},
            "Bundle inventory differs from registered attempts")
    for row in manifest["attempts"]:
        attempt = attempts[row["id"]]
        require(all(row[key] == attempt[key] for key in ("arm", "round", "original_attempt_sha256"))
                and row["saved_result_sha256"] == attempt["saved"]["saved_result_sha256"]
                and row["saved_scheduler_sha256"] == attempt["saved"]["scheduler_sha256"]
                and row["returned_result_sha256"] == attempt["artifact_sha256"]["result"],
                "Bundle attempt binding differs from audit")
    wire_raw = bound(sealed_git_blob(git, wing, "wire.jsonl.gz"), pins["wire"], "Wire archive digest differs")
    return report, manifest, details, gzip.decompress(wire_raw)


def wire_history(raw, report, selected):
    rows = (json.loads(line) for line in raw.splitlines())
    header = next(rows)
    require(header["record"] == "campaign" and header["schema"] == "fw-m9-public-progress-wire-v1"
            and header["workload"] == report["workload"] and header["purpose"] == report["purpose"]
            and header["original_audit_sha256"] == PINS[report["workload"]]["audit"]
            and header["audit_detail_decoded_sha256"] == report["detail_sha256"],
            "Wire campaign is outside the sealed comparison")
    audited = {row["id"]: row for row in report["attempts"]}
    histories = {}
    for header in rows:
        require(header["record"] == "attempt", "Expected a wire attempt header")
        attempt = audited[header["id"]]
        require(header["arm"] == attempt["arm"] and header["round"] == attempt["round"]
                and header["original_wire_sha256"] == attempt["artifact_sha256"]["wire"]
                and header["original_capture_sha256"] == attempt["artifact_sha256"]["capture"],
                "Wire attempt does not bind the audited capture")
        include = attempt["round"] in selected
        events = []
        if include:
            require(attempt["id"] not in histories, "Duplicate selected wire history")
            histories[attempt["id"]] = (header, events)
        for number in range(1, header["progress_records"] + 1):
            row = next(rows)
            event = row["event"]
            require(row["record"] == "progress" and event["sequence"] == number, "Wire sequence differs")
            if include:
                events.append((row["at_ns"] - header["submission_ns"], event))
    require(histories.keys() == {name for name, row in audited.items() if row["round"] in selected},
            "Selected wire histories are incomplete")
    return histories


def load_saved(bundle, manifest, attempt, details):
    name = f"{attempt['id']}/result.json.gz"
    artifact = manifest["files"][name]
    compressed = bound(safe_read(bundle, name), artifact["gzip_sha256"], "Compressed saved index digest differs")
    expected = attempt["saved"]["saved_result_sha256"]
    raw = bound(gzip.decompress(compressed), expected, "Exact saved index digest differs")
    require((len(raw), len(compressed)) == (artifact["bytes"], artifact["gzip_bytes"])
            and artifact["sha256"] == details["saved_result_sha256"] == expected
            and details["scheduler_sha256"] == attempt["saved"]["scheduler_sha256"],
            "Saved index is outside the attempt binding")
    saved = json.loads(raw)
    require(saved["schema"] == "fw-routine-result-v1" and saved["kind"] == "mission"
            and saved["status"] == "completed" and saved["configuration"]["id"] == METHODS[attempt["arm"]]
            and saved["scheduler_evidence"]["sha256"] == details["scheduler_sha256"],
            "Saved schema, configuration or scheduler binding differs")
    return saved


def choose(row, names):
    return {name: row[name] for name in names if name in row}


def evidence(saved, case_id, audited=None):
    row = saved["mission_result"]["records"][case_id]
    index = saved["evidence_index"].get(case_id, {})
    case_digest = index.get("case")
    require(case_digest is None or case_digest in saved["blob_index"], "Case is outside its evidence index")
    if audited is not None:
        require(case_digest == audited["dense_case_object_sha256"]
                and row["observation_hashes"] == audited["observation_hashes"],
                "Saved case evidence disagrees with the timing details")
    return {"dense_case_sha256": case_digest, "observation_sha256": row["observation_hashes"]["summary"]}


def crossing(d_value, r_value):
    return (type(d_value) in (float, int) and math.isfinite(d_value)
            and type(r_value) in (float, int) and math.isfinite(r_value)
            and d_value != 0 and r_value != 0 and (d_value < 0) != (r_value < 0))


def rebuild_crossings(wing, saved, attempts, comparison, audit):
    records = {arm: run["mission_result"]["records"] for arm, run in saved.items()}
    matched = comparison["matched_cases"]
    require(len(matched) == PINS[wing]["cases"], "Wrong physical role count")
    for arm in METHODS:
        require(len({row[arm] for row in matched}) == len(matched)
                and {row[arm] for row in matched} == records[arm].keys(), "Role matching is not one-to-one")
    findings = []
    checked = {}
    for pair in matched:
        ids = {arm: pair[arm] for arm in METHODS}
        rows = {arm: records[arm][ids[arm]] for arm in METHODS}
        states = {arm: rows[arm]["state"] for arm in METHODS}
        require(pair["physical_inputs_match"] and rows["d"]["condition"] == rows["r"]["condition"]
                and rows["d"]["phase"] == rows["r"]["phase"] and rows["d"]["mode"] == rows["r"]["mode"],
                "Frozen physical role differs between arms")
        pitch = {arm: states[arm].get("pitch_residual_nm") for arm in METHODS}
        moment = {arm: (states[arm].get("moment_body_nm") or (None, None, None))[1] for arm in METHODS}
        if not crossing(pitch["d"], pitch["r"]) and not crossing(moment["d"], moment["r"]):
            continue
        require(pitch == moment and pair["native_axes_match"] and pair["native_reference_match"],
                "Signed body Y does not duplicate pitch at the same reference")
        condition = rows["d"]["condition"]
        public_role = choose(condition, ("role", "phase", "day", "mass_case", "placement", "speed_m_s", "power_mode"))
        values = {}
        for arm, case_id in ids.items():
            source = attempts[arm]["cases"][case_id]
            require(source["body_y_moment_nm"] == pitch[arm]
                    and source["values"]["pitch_residual_nm"] == pitch[arm]
                    and source["load_axes"]["body"] == ["forward", "right", "down"],
                    "Raw saved pitch and audited source disagree")
            values[arm] = dict(case_id=case_id, pitch_residual_nm=pitch[arm],
                               avl_body_y_about_actual_cg_nm=source["avl_body_y_about_actual_cg_nm"],
                               w3_margin_deg=rows[arm]["checks"].get("W3", {}).get("margin"),
                               **evidence(saved[arm], case_id, source))
        checked[ids["d"], ids["r"]] = (pitch["d"], pitch["r"])
        findings.append(dict(role=public_role, arms=values))
    audit_values = {}
    for row in audit["saved_comparison"]["signed_pitch_load_changes"]:
        key = (row["d_case_id"], row["r_case_id"])
        require(not row["includes_zero"] and row["native_axes_match"] and row["native_reference_match"]
                and row["units"] == "N m" and row["field"] in ("body_y_moment_nm", "pitch_residual_nm")
                and checked.get(key) == (row["d"], row["r"]), "Audit contains an unmatched signed change")
        audit_values.setdefault(key, set()).add(row["field"])
    require(len(findings) == PINS[wing]["crossings"] and audit_values.keys() == checked.keys()
            and all(len(fields) == 2 for fields in audit_values.values())
            and len(audit["saved_comparison"]["signed_pitch_load_changes"]) == len(findings) * 2,
            "Exact nonzero pitch sign ledger does not reconcile")
    return findings


def gap_arm(saved, case_id):
    row = saved["mission_result"]["records"][case_id]
    public = next(case for case in saved["cases"] if case["case_id"] == case_id)
    state = row["state"]
    counts = row["counts"]
    attempts = saved["evidence_index"][case_id]["attempts"]
    starts = counts.get("process_starts", 0)
    require(starts == len(attempts), "Case attempt references differ from native starts")
    return dict(
        execution=row["execution"], support=public["support"], state_status=state["status"],
        native_starts=starts, native_points=counts.get("operating_points", 0),
        status_reason=state.get("gap"), conditional_w3=choose(row["checks"].get("W3", {}),
                                                             ("assessment", "conditional", "evidence_resolved", "margin")),
        prediction=choose(state.get("powered_prediction", {}), ("outcome", "power_lookups", "local_iterations")),
        roll=choose(state, ("assessment", "helix", "band_offset_deg", "available_roll_range_deg",
                            "travel_margin_deg", "endpoint_residuals")),
        estimate=choose(state.get("reduction_estimate", {}), ("travel_margin_deg", "local_travel_margin_deg")),
        **evidence(saved, case_id),
    )


def launch_roll(saved):
    d, r = (saved[arm]["mission_result"]["records"] for arm in METHODS)
    def starts(row):
        return row["counts"].get("process_starts", 0)

    seed_gaps = {case for case, row in r.items() if row["phase"] == "launch" and starts(d[case]) > 0
                 and starts(row) == 0 and row["state"].get("powered_prediction", {}).get("outcome") == "initialization-gap"}
    omissions = {case for case, row in r.items() if row["phase"] == "roll" and starts(d[case]) > 0
                 and starts(row) == 0 and row["execution"] == "estimate-only"}
    require(seed_gaps == SEED_CASES and omissions == ROLL_CASES, "B06 missing direct work differs")
    projected = {case: {arm: gap_arm(saved[arm], case) for arm in METHODS}
                 for case in sorted(seed_gaps | omissions | OFF_CASES)}
    conditional = projected["design-high.launch.initial.level"]["d"]["conditional_w3"]
    require(conditional["assessment"] == "fail" and conditional["conditional"] and conditional["evidence_resolved"],
            "The direct conditional W3 failure is absent")
    require(all(projected[case]["d"]["roll"]["assessment"] == "fail" for case in omissions)
            and all(projected[case][arm]["native_starts"] == 0
                    and projected[case][arm]["roll"]["available_roll_range_deg"][0]
                    > projected[case][arm]["roll"]["available_roll_range_deg"][1]
                    for case in OFF_CASES for arm in METHODS),
            "The omitted roll failures or OFF prechecks differ")
    return {label: {case: projected[case] for case in sorted(cases)}
            for label, cases in (("seed_gaps", seed_gaps), ("omitted_native_roll", omissions), ("off_precheck", OFF_CASES))}


def observations(saved, detail, attempt, history):
    header, events = history
    public = {row["case_id"]: row for row in saved["cases"]}
    labels = ("provisional_cg", "complete_cg", "low_speed")
    observed = {event["milestone"]: (arrival, event) for arrival, event in events
                if event["event"] == "observation" and event.get("milestone") in labels}
    reviewed = {row["milestone"]: row for row in detail["observation_history"] if row["milestone"] in labels}
    require(observed.keys() == reviewed.keys() == set(labels), "Expected milestones are missing from wire or audit")
    for name, (arrival, event) in observed.items():
        audit = reviewed[name]
        require(audit["received_s"] == arrival / 1e9 and audit["sources"] == event["source_ids"]
                and audit["source_support"] == {case: public[case]["support"] for case in event["source_ids"]},
                "Milestone clock, sources or saved support differ")
    provisional_at, provisional = observed["provisional_cg"]
    complete_at, complete = observed["complete_cg"]
    low_at, low = observed["low_speed"]
    [(retracted_at, retraction)] = [(arrival, event) for arrival, event in events if event["event"] == "retraction"
                                    and event["observation_id"] == provisional["observation_id"]]
    require(provisional["provisional"] and not complete["provisional"] and provisional_at < retracted_at <= complete_at
            and retraction["replacement_id"] == complete["observation_id"]
            and retraction["reason"] == reviewed["provisional_cg"]["retraction"]["reason"]
            and reviewed["complete_cg"]["qualified_for_milestone"]
            and reviewed["complete_cg"]["retraction"] is None,
            "Provisional CG is not bound to the final direct replacement")
    ready_families = {family: sorted(case for case, row in provisional["data"][family].items()
                                     if row.get("status") == "pending") for family in ("grid", "cruise")}
    missing_at_provisional = set(ready_families["grid"] + ready_families["cruise"])
    require(missing_at_provisional == set(complete["source_ids"]) - set(provisional["source_ids"]),
            "Provisional pending roles differ from the final additions")
    vsm = saved["vsm"]
    require(low["source_ids"] == ["low-speed.vsm"] and saved["mission"]["low_speed"] is not None
            and public["low-speed.vsm"]["support"] == "unresolved"
            and vsm["status"] == "operating_support_gap" and vsm["blob"] in saved["blob_index"]
            and not reviewed["low_speed"]["qualified_for_milestone"]
            and attempt["client"]["milestones_s"]["low_speed"] is None
            and low["data"]["counts"]["supported_states"] < low["data"]["counts"]["attempted_states"],
            "Low-speed qualification or diagnostic binding differs")
    [(commit_at, _)] = [(arrival, event) for arrival, event in events if event["event"] == "committed"]
    response_at = header["structured_response_ns"] - header["submission_ns"]
    require(commit_at / 1e9 == attempt["client"]["commit_event_s"]
            and response_at / 1e9 == attempt["client"]["response_s"], "Client delivery does not reconcile")
    return dict(
        cg=dict(provisional_received_ns=provisional_at, provisional_sources=provisional["source_ids"],
                pending_at_provisional=ready_families, retraction_received_ns=retracted_at,
                retraction_reason=retraction["reason"], complete_received_ns=complete_at,
                final_source_count=len(complete["source_ids"])),
        low_speed=dict(progress_received_ns=low_at, qualified=False, case_id="low-speed.vsm", status=vsm["status"],
                       diagnostic_sha256=vsm["blob"], reason=public["low-speed.vsm"]["reason"],
                       **choose(low["data"]["counts"], ("supported_states", "attempted_states"))),
        commit_received_ns=commit_at, response_received_ns=response_at,
    )


def replay(git, wing, bundle, selected):
    report, manifest, details, raw_wire = open_sources(git, wing, bundle)
    wire = wire_history(raw_wire, report, selected)
    by_attempt = {row["id"]: row for row in details if row["kind"] == "attempt"}
    by_pair = {row["round"]: row for row in details if row["kind"] == "pair"}
    pairs = []
    for pair in report["pairs"]:
        round_name = pair["round"]
        if round_name not in selected:
            continue
        arms = {row["arm"]: row for row in report["attempts"] if row["round"] == round_name}
        summaries = {arm: by_attempt[row["id"]] for arm, row in arms.items()}
        saved = {arm: load_saved(bundle, manifest, row, summaries[arm]) for arm, row in arms.items()}
        findings = rebuild_crossings(wing, saved, summaries, by_pair[round_name], pair)
        payload = dict(round=round_name, pitch_residual_crossings=findings, body_y_counted_with_pitch=True,
                       arms={arm: dict(saved_result_sha256=summaries[arm]["saved_result_sha256"],
                                       scheduler_sha256=summaries[arm]["scheduler_sha256"],
                                       **observations(saved[arm], summaries[arm], row, wire[row["id"]]))
                             for arm, row in arms.items()})
        if wing == "b06":
            payload["launch_roll"] = launch_roll(saved)
        pairs.append(payload)
    require({pair["round"] for pair in pairs} == set(selected), "Selected pairs are incomplete")
    return dict(schema="fw-m7-recovery-public-baseline-v1", workload=wing, m9_revision=REVISION,
                audit_sha256=PINS[wing]["audit"], detail_sha256=report["detail_sha256"],
                wire_sha256=PINS[wing]["wire"], saved_manifest_sha256=PINS[wing]["manifest"],
                methods=METHODS, pairs=pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wing", choices=PINS)
    parser.add_argument("--bundle", required=True, type=Path, help="Approved local saved-index exchange")
    parser.add_argument("--git", default="git", help="Git executable with access to the local M9 revision")
    parser.add_argument("--round", choices=(*ROUNDS, "all"), default="cold")
    args = parser.parse_args()
    selected = ROUNDS if args.round == "all" else (args.round,)
    try:
        result = replay(args.git, args.wing, args.bundle, selected)
        output = json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False, ensure_ascii=False)
        require(not BAD_OUTPUT.search(output), "Compact projection contains path or private identity characters")
    except (OSError, KeyError, TypeError, IndexError, ValueError, StopIteration, subprocess.SubprocessError) as error:
        reason = str(error) if type(error) is ValueError else type(error).__name__
        parser.exit(2, f"Baseline replay failed: {reason}.\n")
    print(output)


if __name__ == "__main__":
    main()
