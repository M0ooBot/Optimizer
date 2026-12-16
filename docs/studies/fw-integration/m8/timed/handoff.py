"""Verify the portable B19 handoff and join reported staging to exact receipt clocks."""

from gzip import decompress
import json

import identity
from identity import candidate
from resources import FILES, check, clocks, close, index_unique, number, original_inventory


HANDOFF = "e57503fb58c59ac4016fd079ab927daaf2b14554"
ATTRIBUTION = "77bb2e602ccf020cb451c8ffaaf29927eaec6dbc"
MANIFEST_SHA = "173ea51db2d1c092e51a1ca10dc181ec14a3612b66a90a7eb1f768a3551b0a6d"
ATTRIBUTION_SHA = "e5a9e39983c8e0f9341d0d0eb5bac2e4aa22dd782bb4f9993d8c215242125c56"
MEMBERS = {f"{arm}/{kind}.json.gz" for arm in "dr" for kind in ("request", "preview")}
RECORDED_CLOCKS = (
    "client_commit_event_receipt_s", "client_commit_to_structured_response_s", "client_last_accounted_to_commit_s",
    "client_last_case_accounted_s", "client_last_reap_event_receipt_s", "client_structured_response_s",
)
STAGING = "server_saved_evidence_staging_duration_s"


def load():
    folder = f"{identity.FOLDER}/handoff"
    read = candidate.blob
    pinned = candidate.verified
    raw_manifest = pinned(read(HANDOFF, f"{folder}/manifest.json"), MANIFEST_SHA, "portable manifest")
    manifest = candidate.decode(raw_manifest)
    path_names = candidate._git("ls-tree", "-r", "--name-only", HANDOFF, "--", folder).decode().splitlines()
    check(set(path_names) == {f"{folder}/{name}" for name in MEMBERS | {"manifest.json"}}, "unexpected Git handoff inventory")
    files = {name: read(HANDOFF, f"{folder}/{name}") for name in MEMBERS}
    published = pinned(read(ATTRIBUTION, f"{identity.FOLDER}/attribution.json"), ATTRIBUTION_SHA, "M9 attribution")
    return manifest, files, candidate.decode(published), *identity.load()


def reference_bytes():
    direct = candidate.tar_files(candidate.verified(
        candidate.blob(candidate.CANDIDATE, f"{candidate.BASE}/candidate/stock-previews.tar.gz"),
        candidate.PREVIEW_HASH, "nominated direct preview archive"))
    reduced, _ = candidate.load_reduced()
    requests = {"d": "b19-screen.json", "r": "b19-reduced-screen.json"}
    files = {f"{arm}/request.json.gz": candidate.blob(candidate.SOURCE, f"{candidate.BASE}/workflow/requests/{name}")
             for arm, name in requests.items()}
    return files | {"d/preview.json.gz": direct["candidate-b19/response.json"],
                    "r/preview.json.gz": reduced["preview03-b19-reduced/response.json"]}


def audit_bundle(manifest, files, reference, report):
    sha = candidate.digest
    check(manifest["schema"] == "fw-m9-saved-result-exchange-v1" and manifest["scope"] == "portable_previews"
          and manifest["saved_results_in_bundle"] is False and manifest["key"] == report["workload"] == "b19"
          and manifest["workload"] == report["workload"] and manifest["purpose"] == report["purpose"] == "nominal"
          and manifest["source_revision"] == report["source"] == candidate.SOURCE
          and manifest["wheel_sha256"] == report["service_wheel_sha256"] == candidate.WHEEL_HASH,
          "handoff scope or candidate identity differs")
    check(manifest["audit_sha256"] == identity.REPORT_SHA
          and manifest["capture_index_sha256"] == report["exact_artifact_sha256"]["capture_index"]
          and manifest["operator_plan_sha256"] == report["exact_artifact_sha256"]["plan"], "sealed campaign manifest linkage differs")
    check(files.keys() == manifest["files"].keys() == reference.keys() == MEMBERS, "portable member inventory differs")
    originals = {}
    for name, payload in files.items():
        info = manifest["files"][name]
        check(len(payload) == info["gzip_bytes"] and sha(payload) == info["gzip_sha256"], f"{name} compressed binding differs")
        raw = decompress(payload)
        check(len(raw) == info["bytes"] and sha(raw) == info["sha256"], f"{name} decompressed binding differs")
        check(raw == reference[name], f"{name} does not equal the pinned M7 bytes")
        originals[name] = raw
    for arm, config in identity.CONFIGS.items():
        request = candidate.decode(originals[f"{arm}/request.json.gz"])["arguments"]
        preview = candidate.decode(originals[f"{arm}/preview.json.gz"])
        preimage = preview["plan_fingerprint_input"]
        check(request["configuration"] == preview["configuration"]["id"] == config
              and request["candidate_revision"] == preview["revision"] == "b19"
              and preimage["configuration"] == preview["configuration"]
              and candidate.digest(candidate.canonical(preimage)) == preview["plan_fingerprint"] == candidate.PLANS["b19", config],
              f"{arm} portable request or preview fingerprint differs")
    return originals


def verify_attempt(manifest, attr, attempt, detail, originals):
    label = attempt["id"]
    arm = attempt["arm"]
    for row in (manifest, attr):
        check(all(row[key] == attempt[key] for key in ("id", "arm", "round")), f"{label} attempt identity differs")
    check(attr["status"] == attempt["status"] == "completed" and detail["id"] == label, f"{label} receipt status or detail identity")
    original_inventory(attempt, detail)
    saved = attempt["saved"]
    captured = attempt["artifact_sha256"]
    check(manifest == {field: attempt[field] for field in ("id", "arm", "round", "original_attempt_sha256")} | {
        "preview_sha256": captured["preview"], "request_sha256": captured["request"], "returned_result_sha256": captured["result"],
        "saved_result_sha256": saved["saved_result_sha256"], "saved_scheduler_sha256": saved["scheduler_sha256"],
    }, f"{label} manifest attempt hashes differ")
    check(len({manifest[key] for key in ("returned_result_sha256", "saved_result_sha256", "saved_scheduler_sha256")}) == 3,
          f"{label} returned result, saved result and scheduler identities conflated")
    hashes = captured | {"attempt": attempt["original_attempt_sha256"]}
    artifacts = attr["artifacts"]
    check(artifacts.keys() == hashes.keys() and all(
          info["sha256"] == hashes[name] and type(info["exact_bytes"]) is int and info["exact_bytes"] > 0
          for name, info in artifacts.items())
          and attr["exact_private_file_count"] == len(artifacts)
          and attr["exact_private_bytes"] == sum(info["exact_bytes"] for info in artifacts.values()), f"{label} attribution capture inventory differs")
    for kind in ("request", "preview"):
        raw = originals[f"{arm}/{kind}.json.gz"]
        check(artifacts[kind] == {"exact_bytes": len(raw), "sha256": candidate.digest(raw)},
              f"{label} {kind} does not bind the decompressed bytes")
    attr_saved = attr["saved"]
    check(all(attr_saved[f"exact_{key}"] == saved[key] for key in
              ("saved_result_sha256", "original_file_count", "original_inventory_sha256"))
          and attr_saved["exact_saved_scheduler_sha256"] == saved["scheduler_sha256"]
          and attr_saved["original_public_bytes_exact"] is None, f"{label} attributed saved artifacts differ")
    return stages(attr, clocks(attempt, detail), attempt["work"]["native_processes_reaped"])


def stages(attr, receipt, expected_reaps):
    label = attr["id"]
    t = attr["timeline"]
    saved = attr["saved"]
    response, commit = receipt["committed_receipt"], receipt["commit_event_s"]
    close(t["client_structured_response_s"], response, f"{label} client response clock differs")
    close(t["client_commit_event_receipt_s"], commit, f"{label} client commit clock differs")
    close(t["client_commit_to_structured_response_s"], response - commit, f"{label} post-commit interval differs")
    accounted = t["client_last_case_accounted_s"]
    last_reap = t["client_last_reap_event_receipt_s"]
    check(all(number(x) for x in (accounted, last_reap)) and 0 < last_reap <= accounted < commit
          and t["process_reap_events"] == expected_reaps and 0 <= t["process_reaps_without_occurrence"] <= expected_reaps,
          f"{label} last reap/accounting chronology differs")
    post_accounting = commit - accounted
    close(t["client_last_accounted_to_commit_s"], post_accounting, f"{label} post-accounting interval differs")
    worker = saved["server_worker_and_cleanup_duration_s"]
    pre_saver = saved["server_pre_saver_elapsed_s"]
    stage = saved[STAGING]
    server_commit = t["server_commit_event_s"]
    server_reap = t["server_last_timestamped_process_reap_s"]
    server_accounted = t["server_last_case_accounted_event_s"]
    reap_receipt = t["client_last_process_reap_event_occurrence_receipt_s"]
    low, high = t["client_to_actual_last_process_reap_bound_s"]
    close(saved["server_recorded_commit_elapsed_s"], server_commit, f"{label} recorded server commit differs")
    check(all(number(x) for x in (worker, pre_saver, stage, server_reap, server_accounted, reap_receipt, low, high))
          and 0 < worker <= pre_saver and 0 < server_reap <= server_accounted <= pre_saver
          and server_accounted <= accounted and 0 < stage < post_accounting
          and pre_saver + stage <= server_commit <= commit
          and 0 < low <= high <= reap_receipt <= last_reap,
          f"{label} worker, staging or commit chronology differs")
    close(low, server_reap - 1e-6, f"{label} last-reap lower bound differs from the server clock")
    check(high <= server_reap + min(commit - server_commit, accounted - server_accounted, reap_receipt - server_reap) + 1e-6,
          f"{label} last-reap upper bound exceeds the visible client clock envelope")
    return dict(staging_s=stage, worker_and_cleanup_s=worker, client_response_s=response,
                staging_share_of_response=stage / response, staging_share_of_post_accounting=stage / post_accounting,
                server_post_staging_to_commit_s=server_commit - pre_saver - stage,
                client_after_commit_s=response - commit, saved_original_file_count=saved["exact_original_file_count"])


def audit(manifest, files, attribution, report, details, reference):
    identity.audit_report_identity(report, details, {"package": {"model_sha256": candidate.MODEL_HASH}})
    originals = audit_bundle(manifest, files, reference, report)
    check(attribution["schema"] == "fw-m9-candidate-attribution-v1"
          and attribution["purpose"] == report["purpose"] and attribution["workload"] == report["workload"]
          and attribution["original_sha256"] == {
              "audit_report": identity.REPORT_SHA, "audit_details_decoded": identity.DETAIL_SHA,
              "audit_details_file": identity.DETAIL_GZIP_SHA, "disk_stream": FILES["disk.jsonl.gz"],
          }, "attribution evidence linkage differs")
    check(attribution["audited_campaign_completed"] is report["campaign_completed"] is True
          and attribution["eligible_timing_claim"] is report["eligible_timing_claim"] is False
          and attribution["m8_independent_review_required"] is report["m8_independent_review_required"] is True
          and attribution["source_usable_warm_pairs"] == report["usable_warm_pairs"] == 0, "attribution claim scope differs")
    ids = [row["id"] for row in report["attempts"]]
    detail_by_id = index_unique([row for row in details if row["kind"] == "attempt"], "id")
    check(all([row["id"] for row in book] == ids for book in (manifest["attempts"], attribution["attempts"])),
          "eight attempt manifests, detail rows or arm order differ")
    by_id = {}
    for handoff, attr, attempt in zip(manifest["attempts"], attribution["attempts"], report["attempts"], strict=True):
        label = attempt["id"]
        by_id[label] = verify_attempt(handoff, attr, attempt, detail_by_id[label], originals)
    boundaries = report["server_boundaries_monotonic_ns"]
    for position, (attr, attempt) in enumerate(zip(attribution["attempts"], report["attempts"], strict=True)):
        post = attr["post_receipt_s"]
        gap = post["to_next_controller_boundary"]
        end = attempt["endpoint_ns"]
        check(number(gap) and gap > 0 and post["exact_saved_binding_check_duration"] is None
              and post["exact_offline_audit_duration"] is None, f"{attempt['id']} post-receipt scope differs")
        if position in (0, len(ids)-1):
            boundary, later = (("server_start", boundaries["r"]["server_start"]) if position == 0
                               else ("cleanup_start", min(arm["cleanup_start"] for arm in boundaries.values())))
            check(post["later_boundary"] == boundary, f"{attempt['id']} post-receipt boundary differs")
            close(gap, (later - end) / 1e9, f"{attempt['id']} post-receipt clock differs")
        else:
            following = report["attempts"][position + 1]["submission_ns"]
            check(post["later_boundary"] == "predispatch_check" and gap < (following - end) / 1e9,
                  f"{attempt['id']} post-receipt clock outside attempt sequence")
    campaign_files = attribution["exact_private_campaign_files"]
    campaign_hashes = {key: report["exact_artifact_sha256"][key] for key in ("boundaries", "capture_index", "plan")}
    campaign_hashes |= {f"server_{arm}": sha for arm, sha in report["server_log_sha256"].items()}
    check(campaign_files.keys() == campaign_hashes.keys() and all(
          row["sha256"] == campaign_hashes[name] and type(row["exact_bytes"]) is int and row["exact_bytes"] > 0
          for name, row in campaign_files.items()), "attribution campaign artifact hashes differ")
    check(sum(row["exact_private_bytes"] for row in attribution["attempts"])
          + sum(row["exact_bytes"] for row in campaign_files.values()) == attribution["exact_private_attributed_bytes"],
          "attribution total capture bytes differ")
    attr_attempts = index_unique(attribution["attempts"], "id")
    pairs = {}
    check([row["round"] for row in attribution["pairs"]] == [row["round"] for row in report["pairs"]] == list(identity.ROUNDS)
          and attribution["observed_pairs"] == len(identity.ROUNDS)
          and attribution["observed_warm_pairs"] == report["observed_warm_pairs"] == 3, "paired attribution rounds differ")
    for pair, original, order in zip(attribution["pairs"], report["pairs"], identity.ORDER, strict=True):
        name = pair["round"]
        d, r = (f"b19-{name}-{arm}" for arm in "dr")
        check(pair["order"] == list(order) and original["attempts"] == [f"b19-{name}-{arm}" for arm in order]
              and pair["completed_client_pair"] is original["complete_client_pair"] is True
              and pair["source_timing_evidence_ready"] is original["timing_evidence_ready"] is False
              and pair["source_issue_count"] == len(original["issues"]), f"{name} paired receipt binding differs")
        changes = pair["r_minus_d_client_s"]
        check(changes.keys() == set(RECORDED_CLOCKS), f"{name} paired clock fields differ")
        for clock in RECORDED_CLOCKS:
            close(changes[clock], attr_attempts[r]["timeline"][clock] - attr_attempts[d]["timeline"][clock],
                  f"{name} paired {clock} differs")
        delta_response = by_id[r]["client_response_s"] - by_id[d]["client_response_s"]
        delta_stage = by_id[r]["staging_s"] - by_id[d]["staging_s"]
        close(delta_response, original["observed"]["committed_receipt"]["r_minus_d_s"], f"{name} paired response differs")
        close(delta_stage, pair["r_minus_d_server_evidence_staging_s"], f"{name} paired staging differs")
        check(delta_response < 0 and delta_stage < 0, f"{name} observed response or staging direction differs")
        pairs[name] = dict(r_minus_d_response_s=delta_response, r_minus_d_staging_s=delta_stage,
                           staging_share_of_observed_difference=delta_stage / delta_response)
    return dict(attempts=by_id, pairs=pairs, portable_input_files=len(originals), observed_pairs=len(pairs),
                eligible_timing_claim=False, saved_bodies_present=False,
                staging_provenance="recorded server duration joined to client clocks")


if __name__ == "__main__":
    print(json.dumps(audit(*load(), reference_bytes()), indent=2, sort_keys=True, allow_nan=False))
