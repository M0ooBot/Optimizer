"""Authenticate the separate B19 two-worker control without pooling its timings."""

from contextlib import redirect_stderr, redirect_stdout
from functools import lru_cache
from gzip import decompress
from importlib import import_module
from io import StringIO
import json
import os
from pathlib import Path

import handoff
import resources
import saved
from saved import candidate, identity, require


PIN = "573eafe59e53dbf5791d25041a4daf32829bdb72"
FOLDER = "docs/studies/fw-integration/m9/timing/constrained"
FILES = {
    "report.json": "a84a33529efb3e160d13a7ed74302ca37f69c3c291bd9e869cb7403daac0968c",
    "details.jsonl.gz": "910583dd26d69c1c2115b24c6fe4ac88b5acb8b717bf6ce703cfc052f2543162",
    "disk.jsonl.gz": "fe9ada554a27125728719155e2a9a5d2992721996d0e88470c3763e7de2d13ba",
    "tree-end.json": "8c84bde0059b55040b9f8a437b98338fbe306d2837c88fecaa8e6f6f11f12a49",
    "attribution.json": "63f9af9b46406b73aa0717f427456c6835dafff8e5904e1ba5d14bee90bf66ab",
    "handoff/manifest.json": "43d13c36acd2604c5e096e36e71915d305b62d5a804ffa161b7b2666860f770b",
}
DETAIL = "1c311a3ae105b04dc782774f61991071c432ac239c771c4e289b6fd5e93ca059"
PRIVATE_MANIFEST = "3e88c9bcd72ca14d47af2a6612cdcb9300bfd20f90b837f6eb7c25568ccd5e8b"
IDS = ("b19-cold-d", "b19-cold-r")
PLANS = {"d": "aa0c39d43be461aa0ca4097d01ebf3546a5667ef1dc8078505be491ff28fd866",
         "r": "9640e8227af136216d0d4a02726addfad639d1095a9a94454d8993278a8e454a"}
RESOURCE_POLICY = candidate.RESOURCES | {"workers": 2, "cpu_slots": 2}
AFFINITY = [14, 15, 16, 17]
RESERVATION = 3584


def bound_file(name):
    return candidate.verified(candidate.blob(PIN, f"{FOLDER}/{name}"), FILES[name], "constrained public evidence")


def campaign(report, details, pair):
    require(report["schema"] == "fw-m9-candidate-timing-audit-v1" and report["workload"] == "b19"
            and report["purpose"] == "constrained" and report["campaign_completed"] is True
            and report["eligible_timing_claim"] is False and report["nominal_timing_evidence_complete"] is False
            and report["m8_independent_review_required"] is True and not report["campaign_issues"]
            and report["usable_warm_pairs"] == report["observed_warm_pairs"] == 0
            and report["warm_observed_summary"] is report["warm_evidence_ready_summary"] is None,
            "control must remain a separate cold pair")
    require((report["candidate"], report["source"], report["service_wheel_sha256"], report["model_sha256"],
             report["stock_avl_sha256"]) == (candidate.CANDIDATE, candidate.SOURCE, candidate.WHEEL_HASH,
                                             candidate.MODEL_HASH, candidate.AVL)
            and report["host_policy"]["cpu_affinity"] == AFFINITY
            and report["host_policy"]["service_memory_limit_mib"] == RESOURCE_POLICY["memory_mib"],
            "control deployment or host identity differs")
    attempts = report["attempts"]
    require([(row["id"], row["arm"], row["round"], row["status"]) for row in attempts]
            == [(key, side, "cold", "completed") for key, side in zip(IDS, "dr", strict=True)]
            and tuple(details) == IDS and pair["round"] == "cold", "control attempt order or receipt coverage differs")
    d, r = attempts
    require(d["submission_ns"] < d["endpoint_ns"] < r["submission_ns"] < r["endpoint_ns"],
            "control attempt clocks overlap or run out of order")
    require(set(report["server_boundaries_monotonic_ns"]) == {"d", "r"}, "control retained server roster differs")
    for attempt in attempts:
        side = attempt["arm"]
        boundary = report["server_boundaries_monotonic_ns"][side]
        require(boundary["server_start"] < boundary["server_ready"] < attempt["submission_ns"]
                and r["endpoint_ns"] < boundary["cleanup_start"] <= boundary["cleanup_end"],
                "control server startup or cleanup chronology differs")
        resources.close(attempt["server_startup_s"], (boundary["server_ready"] - boundary["server_start"]) / 1e9,
                        "control cold startup clock differs")
    for book, keys in (("artifact_sha256", ("capture", "result", "wire")), ("saved", ("saved_result_sha256", "scheduler_sha256"))):
        require(all(d[book][key] != r[book][key] and all(identity.DIGEST.fullmatch(row[book][key]) for row in attempts) for key in keys),
                "control receipts reuse an original artifact identity")
    only, = report["pairs"]
    require(only["round"] == "cold" and tuple(only["attempts"]) == IDS and only["complete_client_pair"] is True
            and only["timing_evidence_ready"] is False and "separate_cpu_only_control" in only["issues"],
            "control pair has unexpected qualification or membership")


def portable(report):
    manifest = candidate.decode(bound_file("handoff/manifest.json"))
    require(manifest["schema"] == "fw-m9-saved-result-exchange-v1" and manifest["scope"] == "portable_previews"
            and manifest["saved_results_in_bundle"] is False and manifest["key"] == manifest["purpose"] == "constrained"
            and manifest["workload"] == "b19" and manifest["audit_sha256"] == FILES["report.json"]
            and manifest["source_revision"] == report["source"] and manifest["wheel_sha256"] == report["service_wheel_sha256"]
            and manifest["capture_index_sha256"] == report["exact_artifact_sha256"]["capture_index"]
            and manifest["operator_plan_sha256"] == report["exact_artifact_sha256"]["plan"]
            and manifest["files"].keys() == handoff.MEMBERS, "control portable manifest is unbound")
    files = {}
    for name, info in manifest["files"].items():
        packed = candidate.verified(candidate.blob(PIN, f"{FOLDER}/handoff/{name}"), info["gzip_sha256"], "control gzip member")
        raw = candidate.verified(decompress(packed), info["sha256"], "control preview member")
        require(len(packed) == info["gzip_bytes"] and len(raw) == info["bytes"], "control portable member length differs")
        files[name] = raw
    for row, attempt in zip(manifest["attempts"], report["attempts"], strict=True):
        artifacts = attempt["artifact_sha256"]
        require(row == {key: attempt[key] for key in ("id", "arm", "round", "original_attempt_sha256")} | {
            "request_sha256": artifacts["request"], "preview_sha256": artifacts["preview"], "returned_result_sha256": artifacts["result"],
            "saved_result_sha256": attempt["saved"]["saved_result_sha256"], "saved_scheduler_sha256": attempt["saved"]["scheduler_sha256"],
        }, "control portable manifest attempt links differ")
        require(all(candidate.digest(files[f"{row['arm']}/{kind}.json.gz"]) == row[f"{kind}_sha256"]
                    for kind in ("request", "preview")), "control portable request or preview is not the actual attempt input")
    return files


def check_previews(files, nominal):
    schemas = {name: candidate.decode(candidate.verified(candidate.blob(candidate.SOURCE, f"{candidate.BASE}/contract/{name}"),
                                                        digest, name)) for name, digest in candidate.SCHEMAS.items()}
    result = {}
    for side, config in identity.CONFIGS.items():
        request, preview = (candidate.decode(files[f"{side}/{kind}.json.gz"]) for kind in ("request", "preview"))
        nominal_request, nominal_preview = (candidate.decode(nominal[f"{side}/{kind}.json.gz"]) for kind in ("request", "preview"))
        candidate.validate(request, schemas, config, "request")
        candidate.validate(preview, schemas, config, "preview")
        args = nominal_request["arguments"] | {"compute": {"cpu_limit": 2, "mode": "custom", "use_accelerators": False}}
        require(request == nominal_request | {"arguments": args}, "control request changes fields other than admitted CPU slots")
        vary = {"plan_fingerprint_input", "plan_fingerprint", "resources"}
        require({key: value for key, value in preview.items() if key not in vary}
                == {key: value for key, value in nominal_preview.items() if key not in vary},
                "control preview alters the nominated physical roles or work bounds")
        preimage = preview["plan_fingerprint_input"]
        nominal_preimage = nominal_preview["plan_fingerprint_input"]
        require({key: value for key, value in preimage.items() if key not in {"resource_policy", "planner_sha256"}}
                == {key: value for key, value in nominal_preimage.items() if key not in {"resource_policy", "planner_sha256"}}
                and preimage["resource_policy"] == RESOURCE_POLICY
                and preview["resources"] == RESOURCE_POLICY | {"max_concurrent_reserved_mib": RESERVATION},
                "control preview resource policy or planned mission differs")
        require(candidate.digest(candidate.canonical(preimage)) == preview["plan_fingerprint"] == PLANS[side],
                "control plan fingerprint differs")
        result[side] = preview
    return result


@lru_cache(maxsize=1)
def anchors():
    saved.configure_git()
    report = candidate.decode(bound_file("report.json"))
    raw = candidate.verified(decompress(bound_file("details.jsonl.gz")), DETAIL, "control detail")
    require(report["detail_sha256"] == DETAIL, "control detail hash differs from the sealed report")
    rows = [candidate.decode(line) for line in raw.splitlines()]
    require([row["kind"] for row in rows] == ["attempt", "attempt", "pair"], "control detail stream layout differs")
    details = identity.index(rows[:2], "id")
    campaign(report, details, rows[2])
    files = portable(report)
    nominal = saved.b19_anchors()
    previews = check_previews(files, nominal["source_files"])
    return dict(key="constrained", manifest_sha=PRIVATE_MANIFEST, report_sha=FILES["report.json"], report=report,
                details=details, pair=rows[2], source_files=files, reference=nominal["reference"], previews=previews)


def index_plan(document, attempt, anchors):
    side = attempt["arm"]
    preview = anchors["previews"][side]
    preimage = document["plan_fingerprint_input"]
    require(document["schema"] == "fw-routine-result-v1" and document["kind"] == "mission" and document["status"] == "completed"
            and document["engine"] == candidate.ENGINE and document["configuration"] == preview["configuration"]
            and document["revision"] == "b19" and document["design_folder"] == "flying-wing-1"
            and document["parent_run_id"] is None and document["investigation"] is None and saved.RUN.fullmatch(document["run_id"]),
            "control saved stock result identity differs")
    require(document["plan_fingerprint"] == preview["plan_fingerprint"] == PLANS[side]
            and preimage == preview["plan_fingerprint_input"] and preimage["resource_policy"] == RESOURCE_POLICY
            and document["work"]["bounds"] == preview["work_bounds"] and document["work"]["actual"] == attempt["work"],
            "control saved plan or realized work differs")
    ref = anchors["reference"]
    mission = document["mission"]
    mission_result = document["mission_result"]
    mission_identity = mission_result["identity_data"]
    require(mission == ref["mission"] and document["mission_declaration"] == ref["mission_declaration"]
            and candidate.digest(candidate.canonical(mission)) == preimage["mission_sha256"] == mission_identity["mission"]
            and candidate.digest(candidate.canonical(mission_identity)) == mission_result["identity"]
            and mission_identity["quantities"] == mission["quantities"] and mission_identity["run_id"] == document["run_id"],
            "control saved mission provenance differs")
    expected = ref["bindings"] | {"configuration": preview["configuration"]}
    if side == "d":
        expected.pop("experiment")
    deployment = document["solver_deployment"]
    flow = deployment["flow5"]
    require(document["bindings"] == expected and document["input_hashes"] == expected["input_hashes"]
            and deployment["host"] == "linux" and deployment["gaps"] == [] and deployment["avl"]["sha256"] == candidate.AVL
            and flow["worker"]["sha256"] == candidate.FLOW_WORKER
            and {key: row["sha256"] for key, row in flow["libraries"].items()} == candidate.FLOW_LIBS
            and document["vsm"]["solver"] == expected["methods"]["vsm"]["solver"], "control saved runtime binding differs")
    used = document["work"]["resources"]
    require((used["numerical_workers"], used["math_threads_per_worker"]) == (2, 1)
            and sorted(used["allowed_cpus"]) == AFFINITY, "control realized worker or affinity differs")
    require(document["scheduler_evidence"] == {"file": "scheduler.json", "sha256": attempt["saved"]["scheduler_sha256"]},
            "control saved scheduler locator differs")
    return preview


def _verified_documents(bundle_dir, inputs):
    with saved.confined_bundle(bundle_dir) as root:
        entries = saved.verify_manifest(saved.read_regular(root, "manifest.json", saved.MAX_MANIFEST), inputs)
        require(set(os.listdir(root)) == entries.keys() | {"manifest.json"}, "control bundle directory inventory differs")
        run_ids = set()
        for attempt in inputs["report"]["attempts"]:
            identifier = attempt["id"]
            with saved.directory(identifier, parent=root) as member:
                require(os.fstat(member).st_dev == os.fstat(root).st_dev and os.listdir(member) == ["result.json.gz"],
                        "control saved member inventory differs")
                document = saved.decode_saved(saved.read_regular(member, "result.json.gz", saved.MAX_COMPRESSED), entries[identifier])
            plan = index_plan(document, attempt, inputs)
            detail = inputs["details"][identifier]
            saved.verify_objects(document, detail, attempt, plan)
            summary = saved.verify_cases(document, plan, detail)
            require(document["run_id"] not in run_ids and summary["cases"] == 151 and summary["mission_records"] == 147,
                    "control saved identity or case denominator differs")
            run_ids.add(document["run_id"])
            yield identifier, document, summary


def iter_saved(bundle_dir):
    """Yield (public attempt ID, authenticated saved index) in cold D then R order."""
    for identifier, document, _ in _verified_documents(bundle_dir, anchors()):
        yield identifier, document


def capacity(attempt):
    sampled = attempt["resources"]
    peak, host = resources.check_sampled(sampled)
    headroom = RESOURCE_POLICY["memory_mib"] - peak
    resources.close(sampled["minimum_budget_or_host_headroom_mib"], min(headroom, host), "control sampled headroom differs")
    require(sampled["minimum_claim_adjusted_or_host_headroom_mib"] is None
            and resources.ISSUE in attempt["processing_issues"] and sampled["sampled_affinity_violations"] == 0,
            "control observed RSS overstates verified headroom")
    before = attempt["predispatch_capacity"]
    require(before["per_attempt_minimum_bytes"] == before["public_reserve_bytes"] == 2 * resources.GIB
            and before["host_available_mib"] >= before["service_admission_mib"] == RESOURCE_POLICY["memory_mib"]
            and before["public_free_bytes"] >= before["public_reserve_bytes"]
            and min(before["scratch_free_bytes"], before["windows_c_free_bytes"]) >= before["per_attempt_minimum_bytes"],
            "control storage or admission threshold differs")
    pool = attempt["saved"]["concurrency"]
    require(pool["peak_observed_busy_pool_slots"] == pool["peak_observed_native_processes_in_flight"]
            == pool["peak_pool_reserved_cpus"] == RESOURCE_POLICY["workers"]
            and pool["pool_slots_still_active_at_end"] == pool["pool_host_memory_wait_observations"] == 0
            and pool["peak_pool_reserved_memory_mib"] == pool["peak_pool_accounted_memory_mib"] == RESERVATION
            and 0 <= pool["peak_pool_outstanding_host_claims_mib"] <= RESERVATION
            and 0 < pool["min_pool_host_available_after_outstanding_claims_mib"] <= before["host_available_mib"],
            "control scheduler slot, memory or cleanup witness differs")
    return dict(peak_sampled_rss_mib=peak, sampled_headroom_mib=headroom, claim_adjusted_headroom_mib=None)


def retained_sizes(disk, attempts, attribution):
    samples = disk[1:-1]
    good = [row for row in samples if not any(row["groups"]["combined"][key] for key in
            ("disappeared_entries", "unreadable_entries", "skipped_links_or_special"))]
    count = 0
    increases = {}
    for attempt, attr in zip(attempts, attribution, strict=True):
        commit = attempt["submission_ns"] + round(attempt["client"]["commit_event_s"] * 1e9)
        next_count = count + attempt["saved"]["original_file_count"]
        before = next((row["groups"]["public_retained"] for row in reversed(good)
                       if row["finished_monotonic_ns"] <= commit and row["groups"]["public_retained"]["files"] == count), None)
        after = next((row["groups"]["public_retained"] for row in good
                      if row["started_monotonic_ns"] >= commit and row["groups"]["public_retained"]["files"] == next_count), None)
        require(before is not None and after is not None, "control commit lacks a retained storage sample")
        increase = {key: after[key] - before[key] for key in ("files", "file_bytes", "allocated_bytes")}
        require(increase == attr["saved"]["sampled_retained_public_increment"], "control retained storage increment differs")
        increases[attempt["id"]] = increase
        count = next_count
    return dict(clean_samples=len(good), incomplete_samples=len(samples)-len(good), sampled_increases=increases)


def evidence_clocks(inputs, attribution, disk, tree):
    report = inputs["report"]
    require(attribution["schema"] == "fw-m9-candidate-attribution-v1" and attribution["purpose"] == "constrained"
            and attribution["workload"] == "b19" and attribution["audited_campaign_completed"] is True
            and attribution["eligible_timing_claim"] is False and attribution["source_usable_warm_pairs"] ==
            attribution["observed_warm_pairs"] == 0 and attribution["observed_pairs"] == 1
            and attribution["original_sha256"] == dict(audit_report=FILES["report.json"], audit_details_decoded=DETAIL,
                                                        audit_details_file=FILES["details.jsonl.gz"], disk_stream=FILES["disk.jsonl.gz"]),
            "control attribution scope or provenance differs")
    callbacks, output = {}, {}
    for pos, (attempt, attr) in enumerate(zip(report["attempts"], attribution["attempts"], strict=True)):
        identifier, arm = attempt["id"], attempt["arm"]
        detail = inputs["details"][identifier]
        row = attr["saved"]
        require(all(attr[key] == attempt[key] for key in ("id", "arm", "round", "status"))
                and row["exact_saved_result_sha256"] == detail["saved_result_sha256"]
                and row["exact_saved_scheduler_sha256"] == detail["scheduler_sha256"]
                and row["exact_original_inventory_sha256"] == attempt["saved"]["original_inventory_sha256"]
                and row["exact_original_file_count"] == attempt["saved"]["original_file_count"]
                and row["original_public_bytes_exact"] is None, "control attribution does not match original indexes")
        hashes = attempt["artifact_sha256"] | {"attempt": attempt["original_attempt_sha256"]}
        require(attr["artifacts"].keys() == hashes.keys() and all(item["sha256"] == hashes[key] for key, item in attr["artifacts"].items())
                and all(attr["artifacts"][kind]["exact_bytes"] == len(inputs["source_files"][f"{arm}/{kind}.json.gz"])
                        for kind in ("request", "preview")), "control attributed client capture differs")
        receipt = resources.clocks(attempt, detail)
        stage = handoff.stages(attr, receipt, attempt["work"]["native_processes_reaped"])
        require(receipt["complete_cg"] > 90 and receipt["committed_receipt"] > 300, "control delivery outcome differs")
        diagnostic = {key: values[pos] for key, values in inputs["pair"]["diagnostic_readback"].items()}
        work = resources.method_reconciliation(attempt, detail, diagnostic)
        output[identifier] = dict(receipts=receipt, staging=stage, resources=capacity(attempt), work=work)
        callbacks[arm] = attr
    summary, = report["pairs"]
    pair, = attribution["pairs"]
    require(pair["round"] == summary["round"] and pair["order"] == ["d", "r"] and pair["completed_client_pair"] is True
            and pair["source_timing_evidence_ready"] is False and pair["source_issue_count"] == len(summary["issues"]),
            "control attribution claims a qualified pair")
    d, r = (output[identifier] for identifier in IDS)
    for key, values in summary["observed"].items():
        before, after = (item["receipts"][key] for item in (d, r))
        if before is None:
            require(after is values["d"] is values["r"] is values["r_minus_d_s"] is None, "unsupported control receipt is credited")
        else:
            resources.close(values["d"], before, "control paired D receipt differs")
            resources.close(values["r"], after, "control paired R receipt differs")
            resources.close(values["r_minus_d_s"], after-before, "control paired response delta differs")
    require(pair["r_minus_d_client_s"].keys() == set(handoff.RECORDED_CLOCKS), "control attribution clock fields differ")
    for clock, delta in pair["r_minus_d_client_s"].items():
        resources.close(delta, callbacks["r"]["timeline"][clock] - callbacks["d"]["timeline"][clock], "control attributed clock delta differs")
    resources.close(pair["r_minus_d_server_evidence_staging_s"], r["staging"]["staging_s"] - d["staging"]["staging_s"],
                    "control staged evidence delta differs")
    disk_readback = resources.disk_summary(disk, report["attempts"])
    disk_readback.update(retained_sizes(disk, report["attempts"], attribution["attempts"]))
    whole = report["resources"]
    summary = whole["campaign"]
    peak, _ = resources.check_sampled(tree)
    resources.check_sampled(summary)
    require(tree["record"] == "end" and tree["state"] == "tracked_processes_absent"
            and whole["sampled_tree_cleanup_confirmed"] is True and whole["stream_truncated"] is False
            and summary["sampled_affinity_violations"] == 0 and summary["samples"] <= tree["samples"]
            and summary["complete_samples"] <= tree["complete_samples"], "control observer or process tree cleanup differs")
    for key in ("peak_sampled_tree_rss_mib", "minimum_sampled_headroom_mib", "minimum_sampled_host_available_mib"):
        resources.close(tree[key], summary[key], "control terminal and campaign resource summaries differ")
    resources.close(peak, max(a["resources"]["peak_sampled_tree_rss_mib"] for a in report["attempts"]),
                    "control campaign and attempt peak RSS differ")
    return dict(attempts=output, disk=disk_readback, peak_tree_rss_mib=peak, timing_qualified=False, pooled_with_nominal=False)


def main():
    parser = saved.QuietArguments(description=__doc__)
    parser.add_argument("bundle_dir", type=Path, help="locally authorized saved-index bundle")
    parser.add_argument("--identity-only", action="store_true", help="run identity, receipt and resource checks only")
    args = parser.parse_args()
    stage = "authentication"
    try:
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            inputs = anchors()
            attribution = candidate.decode(bound_file("attribution.json"))
            disk = [candidate.decode(line) for line in decompress(bound_file("disk.jsonl.gz")).splitlines()]
            receipt = evidence_clocks(inputs, attribution, disk, candidate.decode(bound_file("tree-end.json")))
            attr = identity.index(attribution["attempts"], "id")
            peer = None if args.identity_only else import_module("control_checks")
            summary, checked = {}, {}
            for identifier, document, validated in _verified_documents(args.bundle_dir, inputs):
                summary[identifier] = validated
                timing = attr[identifier]["saved"]
                for original, projected in (("elapsed_s", "server_pre_saver_elapsed_s"),
                                             ("work_and_cleanup_s", "server_worker_and_cleanup_duration_s"),
                                             ("evidence_staging_s", handoff.STAGING)):
                    resources.close(document["timing"][original], timing[projected], "control saved stage duration differs")
                if peer:
                    stage = "physics and decisions"
                    checked[identifier] = peer.audit_saved(identifier, document)
                stage = "authentication"
            comparison = peer.audit_pairs(checked) if peer and hasattr(peer, "audit_pairs") else {}
            for item in checked.values():
                item.pop("metric_inventory", None)
            stage = "output"
            result = dict(authenticated=summary, resources=receipt, downstream=checked, pair=comparison,
                          scheduler_bodies_present=False, native_object_bodies_present=False)
            saved.safe_summary(result)
    except Exception:
        parser.exit(2, f"Control replay stopped during {stage}. Details withheld.\n")
    print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
