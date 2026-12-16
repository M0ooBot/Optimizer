"""Independent offline resource and timing replay of the sealed B19 summaries."""
from collections import Counter
import gzip
from hashlib import sha256
import json
from math import isclose, isfinite
from pathlib import Path
import re
from statistics import median
from subprocess import check_output


ROOT = Path(__file__).resolve().parents[5]
PIN = "8c98b81376702ca272269e0f08c739b7de87f012"
FOLDER = "docs/studies/fw-integration/m9/timing/b19"
FILES = {
    "report.json": "159ef1981e7ae5e9aa2c26c9789ca75b88a75fe20183199ea77b0701d38bd2ce",
    "details.jsonl.gz": "8bbb82b25f020be94f1e561e91fceba689e2733efadcf84ff72c61fcf73e5d41",
    "disk.jsonl.gz": "99460b3a3042223db039d306cd17468aa5fa2667d47984fc73999cce9c457322",
    "tree-end.json": "a9bbb8703591650ee3a99ee814ef0b2d8aceb3f8a6840de9b59a0c5b9c6becef",
}
TARGETS = {"geometry": 10, "low_speed": 150, "aerodynamic": 60, "launch": None, "provisional_cg": None,
           "complete_cg": 90, "committed_receipt": 300}
ROUNDS = {"cold": "dr", "warm-1": "rd", "warm-2": "dr", "warm-3": "rd"}
GROUPS = {"combined", "private_retained", "public_retained", "publication_stage", "scratch"}
BYTE_FIELDS = {"file_bytes", "allocated_bytes"}
DISK_FIELDS = BYTE_FIELDS | {"files", "disappeared_entries", "skipped_links_or_special", "unreadable_entries"}
ISSUE = "claim_adjusted_resource_headroom_unknown_or_negative"
CHANGED = "Signed roll estimate authorizing evidence or selection changed"
REPLACED = "Direct roll evidence superseded a provisional estimate"
MIB = 2**20
GIB = 2**30
BUDGET = 12288


def check(test, message):
    if not test:
        raise ValueError(message)


def digest(raw):
    return sha256(raw).hexdigest()


def hash_format(value):
    return isinstance(value, str) and bool(re.fullmatch("[0-9a-f]{64}", value))


def canonical_digest(value):
    return digest(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())


def number(value):
    return type(value) in (int, float) and isfinite(value)


def close(a, b, label):
    check(number(a) and number(b) and isclose(a, b, rel_tol=0, abs_tol=1e-9), label)


def index_unique(rows, key):
    result = {}
    for row in rows:
        identifier = row[key]
        check(identifier not in result, f"duplicate {key} {identifier}")
        result[identifier] = row
    return result


def load():
    raw = {}
    for name, wanted in FILES.items():
        value = check_output(["git", "cat-file", "blob", f"{PIN}:{FOLDER}/{name}"], cwd=ROOT)
        check(digest(value) == wanted, f"pinned public artifact {name}")
        raw[name] = value
    report = json.loads(raw["report.json"])
    detail_bytes = gzip.decompress(raw["details.jsonl.gz"])
    check(digest(detail_bytes) == report["detail_sha256"], "detail stream hash")
    detail = [json.loads(line) for line in detail_bytes.splitlines()]
    disk = [json.loads(line) for line in gzip.decompress(raw["disk.jsonl.gz"]).splitlines()]
    return report, detail, disk, json.loads(raw["tree-end.json"])


def original_inventory(attempt, detail):
    inventory = detail["original_files"]
    saved = attempt["saved"]
    check(len(inventory) == saved["original_file_count"] and all(hash_format(value) for value in inventory.values())
          and canonical_digest(inventory) == saved["original_inventory_sha256"], "saved file hash inventory")
    for filename, field in (("result.json", "saved_result_sha256"), ("scheduler.json", "scheduler_sha256")):
        check(inventory[filename] == detail[field] == saved[field], f"saved {filename} identity")
    check(sum(name.startswith("objects/") for name in inventory) == saved["evidence_object_count"],
          "original evidence object count")
    expected_worker_files = {f"flow5/{phase}/{stage}/worker.json" for phase in ("cruise", "climb")
                             for stage in ("bracket", "direct")}
    check({name for name in inventory if name.endswith("/worker.json")} == expected_worker_files, "Flow5 work files")


def clocks(attempt, detail):
    client = attempt["client"]
    elapsed = (attempt["endpoint_ns"] - attempt["submission_ns"]) / 1e9
    close(elapsed, client["response_s"], "submit/endpoint response clock")
    committed = client["commit_event_s"]
    check(number(committed) and 0 < committed < elapsed and attempt["status"] == client["status"] == "completed",
          "committed event/receipt chronology")
    close(client["receipt_after_commit_event_s"], elapsed - committed, "client receipt lag")
    cases = detail["cases"]
    milestones = index_unique(detail["observation_history"], "milestone")
    check(milestones.keys() == TARGETS.keys() - {"committed_receipt"}, "client milestone inventory")
    observation_ids = [row["id"] for row in milestones.values()]
    check(all(isinstance(identity, str) and identity for identity in observation_ids)
          and len(observation_ids) == len(set(observation_ids)), "missing or duplicate milestone observation identity")
    qualified = {"committed_receipt": elapsed}
    raw = {}
    consistent_categories = {"geometry": {"geometry"}, "low_speed": {"vsm"},
                             "aerodynamic": {"cruise", "launch", "grid", "fast", "roll"},
                             "launch": {"launch", "roll"}}
    for key, row in milestones.items():
        sources = row["sources"]
        check(len(sources) == len(set(sources)) > 0 and set(sources) <= cases.keys()
              and row["source_support"] == {source: cases[source]["support"] for source in sources},
              f"milestone source/support {key}")
        check(row["provisional"] is (key == "provisional_cg")
              and 0 <= row["server_s"] <= row["received_s"] < committed, f"milestone clock/provisional state {key}")
        if key in consistent_categories:
            check(len(sources) == 1 and cases[sources[0]]["category"] in consistent_categories[key],
                  f"milestone source category {key}")
        if key == "complete_cg":
            expected = {case for case, record in cases.items() if record["category"] in {"grid", "cruise"}}
            check(len(expected) == 33 and set(sources) == expected, "complete CG denominator")
        eligible = all(value == "direct" for value in row["source_support"].values())
        check(row["qualified_for_milestone"] is eligible, f"milestone qualification {key}")
        qualified[key] = row["received_s"] if eligible else None
        raw[key] = row["received_s"]
    provisional = milestones["provisional_cg"]
    replacement = milestones["complete_cg"]
    retire = provisional["retraction"]
    check(retire["event"] == "retraction" and retire["observation_id"] == provisional["id"]
          and retire["replacement_id"] == replacement["id"]
          and provisional["server_s"] < retire["elapsed_s"] <= replacement["server_s"]
          and all(row["retraction"] is None for key, row in milestones.items() if key != "provisional_cg"),
          "provisional and complete CG chronology")
    check(qualified["low_speed"] is None and all(value is not None for key, value in qualified.items() if key != "low_speed"),
          "unqualified low-speed receipt or missing required milestone")
    for key, value in qualified.items():
        published = client["milestones_s"][key]
        if value is None:
            check(published is None, f"unqualified milestone credited {key}")
        else:
            close(published, value, f"milestone receipt {key}")
    misses = {key: None if qualified[key] is None else max(0, qualified[key] - target)
              for key, target in TARGETS.items() if target is not None}
    for key, miss in misses.items():
        if miss is None:
            check(client["target_miss_s"][key] is None, f"unknown target miss {key}")
        else:
            close(client["target_miss_s"][key], miss, f"target miss {key}")
    return {**qualified, "low_speed_delivered_unqualified_s": raw["low_speed"], "commit_event_s": committed,
            "response_after_commit_s": elapsed - committed}


def method_reconciliation(attempt, detail, diagnostics):
    original_inventory(attempt, detail)
    cases = detail["cases"]
    support = Counter(row["support"] for row in cases.values())
    work = attempt["work"]
    check(support == {"direct": 130, "excluded": 16, "unresolved": 5}
          and len(cases) == work["logical_cases_planned"] == work["logical_cases_accounted"]
          and work["logical_cases_dispatched"] == len(cases) - support["excluded"] - 1, "logical case accounting")
    check(sum(row["reused_from_case"] is not None for row in cases.values()) == work["native_reuses"] == 1,
          "retained exact reuse count")
    methods = attempt["external_work_by_method"]
    check(methods.keys() == {"avl", "flow5"}, "external method accounting")
    flow_counts = diagnostics["flow5"]["counts"]
    vsm_counts = diagnostics["vsm"]["counts"]
    vsm = attempt["diagnostics"]["vsm_library_calls"]
    check(vsm == vsm_counts["native_calls"] == 17 and vsm_counts["attempted_states"] == 9
          and vsm_counts["supported_states"] == 4 and diagnostics["vsm"]["status"] == "operating_support_gap",
          "in-process VSM work or support")
    check(methods["flow5"] == attempt["diagnostics"]["flow5"] == {
        "process_starts": flow_counts["native_invocations"], "process_reaps": flow_counts["native_invocations"],
        "attempted_points": flow_counts["operating_points"], "completed_points": flow_counts["operating_points"],
    } and flow_counts == {"cases": 2, "native_invocations": 4, "operating_points": 12, "retries": 0}
          and not attempt["diagnostics"]["flow5_gaps"] and attempt["diagnostics"]["flow5_result_report_available"],
          "Flow5 process and point totals")
    totals = {}
    for method, counterpart in (("process_starts", "native_processes_started"), ("process_reaps", "native_processes_reaped"),
                                ("attempted_points", "native_operating_points_attempted"),
                                ("completed_points", "native_operating_points_completed")):
        value = sum(rows[method] for rows in methods.values())
        check(value == work[counterpart], f"external method sum {counterpart}")
        totals[counterpart] = value
    avl = methods["avl"]["process_starts"]
    check(all(value == avl for value in methods["avl"].values())
          and avl == {"d": 275, "r": 178}[attempt["arm"]] and work["native_retries_started"] == 0,
          "AVL processes, operating points or retries")

    history = detail["signed_roll_history"]
    estimates = index_unique(history, "id")
    reasons = Counter()
    roll_rows = {key for key, row in cases.items() if row["category"] == "roll"}
    replaced, retired = set(), {}
    for key, event in estimates.items():
        retraction = event["retraction"]
        case = event["case_id"]
        check(case in roll_rows and cases[case]["support"] == "direct"
              and retraction["event"] == "retraction" and retraction["observation_id"] == key
              and retraction["case_id"] == case and not event["finalized"]
              and 0 <= event["server_s"] <= event["received_s"] < event["retraction_received_s"] <= attempt["client"]["commit_event_s"]
              and retraction["elapsed_s"] >= event["server_s"] and retraction["reason"] in {CHANGED, REPLACED},
              "provisional estimate entered terminal work or was not retracted")
        check(case not in replaced and event["received_s"] > retired.get(case, 0), "overlapping or reappearing provisional estimate")
        retired[case] = event["retraction_received_s"]
        if retraction["reason"] == REPLACED:
            check(case not in replaced, "repeat direct estimate supersession")
            replaced.add(case)
        reasons[retraction["reason"]] += 1
    check(len(estimates) == work["estimates_published"] and len(roll_rows) == 48
          and replaced == (roll_rows if attempt["arm"] == "r" else set()), "estimate/direct setting denominator")
    published = attempt["saved"]["signed_roll"]
    check(published == {"finalized": 0, "published": len(estimates), "retracted": len(estimates),
                        "retraction_reasons": dict(reasons)}, "terminal estimate ledger")
    return totals | {"avl_processes": avl, "flow5_processes": 4, "flow5_points": 12, "vsm_library_calls": vsm,
                     "provisional_estimates": len(estimates), "direct_supersessions": len(replaced)}


def check_sampled(summary):
    samples, complete = summary["samples"], summary["complete_samples"]
    check(type(samples) is int and type(complete) is int and 0 < complete <= samples, "sampled resource coverage")
    check(summary["samples_with_claim_adjusted_headroom"] == 0 and summary["minimum_claim_adjusted_headroom_mib"] is None,
          "unmeasured claim-adjusted headroom reported as known")
    peak = summary["peak_sampled_tree_rss_mib"]
    host = summary["minimum_sampled_host_available_mib"]
    check(number(peak) and 0 < peak < BUDGET and number(host) and host > 0, "sampled resource limits")
    close(summary["peak_known_rss_subtotal_mib"], peak, "sampled process-tree subtotal")
    close(summary["minimum_sampled_headroom_mib"], BUDGET - peak, "RSS headroom arithmetic")
    return peak, host


def capacity(attempt):
    sampled = attempt["resources"]
    peak, host = check_sampled(sampled)
    close(sampled["minimum_budget_or_host_headroom_mib"], min(BUDGET - peak, host), "budget/host headroom arithmetic")
    check(sampled["minimum_claim_adjusted_or_host_headroom_mib"] is None
          and ISSUE in attempt["processing_issues"] and sampled["sampled_affinity_violations"] == 0,
          "sampled resource gate or claimed affinity")
    c = attempt["predispatch_capacity"]
    check(c["per_attempt_minimum_bytes"] == c["public_reserve_bytes"] == 2*GIB and c["service_admission_mib"] == BUDGET
          and c["host_available_mib"] >= BUDGET and c["public_free_bytes"] >= c["public_reserve_bytes"]
          and min(c["scratch_free_bytes"], c["windows_c_free_bytes"]) >= c["per_attempt_minimum_bytes"],
          "predispatch capacity admission")
    scheduler = attempt["saved"]["concurrency"]
    check(scheduler["peak_observed_busy_pool_slots"] == scheduler["peak_observed_native_processes_in_flight"] == 5
          and scheduler["peak_pool_reserved_cpus"] == 5 and scheduler["pool_slots_still_active_at_end"] == 0
          and scheduler["pool_host_memory_wait_observations"] == 0
          and 0 < scheduler["min_pool_host_available_after_outstanding_claims_mib"] <= c["host_available_mib"]
          and 0 <= scheduler["peak_pool_outstanding_host_claims_mib"] <= scheduler["peak_pool_accounted_memory_mib"]
          == scheduler["peak_pool_reserved_memory_mib"] <= BUDGET,
          "scheduler admitted capacity or cleanup")
    return {"peak_sampled_rss_mib": peak, "minimum_sampled_budget_headroom_mib": BUDGET - peak,
            "minimum_sampled_host_available_mib": host, "claim_adjusted_headroom_mib": None,
            "scheduler_admission_headroom_mib": scheduler["min_pool_host_available_after_outstanding_claims_mib"],
            "windows_c_free_at_admission_bytes": c["windows_c_free_bytes"],
            "public_free_at_admission_bytes": c["public_free_bytes"],
            "scratch_free_at_admission_bytes": c["scratch_free_bytes"]}


def disk_summary(disk, attempts):
    header, *samples, end = disk
    check(header["record"] == "header" and header["schema"] == "fw-m9-disk-samples-v1"
          and header["interval_ns"] == 30_000_000_000 and end["record"] == "end" and end["samples"] == len(samples),
          "disk sample header/count")
    previous_finish = header["monotonic_origin_ns"]
    for row in samples:
        check(row["record"] == "sample" and previous_finish <= row["started_monotonic_ns"]
              <= row["finished_monotonic_ns"] <= end["finished_monotonic_ns"] and row["groups"].keys() == GROUPS,
              "disk sample order or groups")
        previous_finish = row["finished_monotonic_ns"]
        for fields in row["groups"].values():
            check(fields.keys() == DISK_FIELDS and all(type(n) is int and n >= 0 for n in fields.values()),
                  "invalid disk measurement")
        for field in DISK_FIELDS:
            check(row["groups"]["combined"][field] == sum(row["groups"][name][field] for name in GROUPS - {"combined"}),
                  "combined disk sample is not a sum of simultaneous groups")
    peaks = {name: {field: max(row["groups"][name][field] for row in samples) for field in BYTE_FIELDS} for name in GROUPS}
    check(peaks == end["observed_peaks"], "disk peak ledger")
    largest_gap = max(b["started_monotonic_ns"] - a["started_monotonic_ns"] for a, b in zip(samples, samples[1:]))
    check(samples[0]["started_monotonic_ns"] < attempts[0]["submission_ns"]
          and samples[-1]["finished_monotonic_ns"] > attempts[-1]["endpoint_ns"], "disk campaign boundary coverage")
    by_attempt = {}
    for a in attempts:
        selected = [row for row in samples if a["submission_ns"] <= row["started_monotonic_ns"]
                    <= row["finished_monotonic_ns"] <= a["endpoint_ns"]]
        check(selected, f"unmeasured disk receipt window {a['id']}")
        by_attempt[a["id"]] = {"samples": len(selected),
                               **{field: max(row["groups"]["combined"][field] for row in selected) for field in BYTE_FIELDS}}
    return {"samples": len(samples), "max_start_gap_s": largest_gap / 1e9, "peaks": peaks, "per_attempt": by_attempt,
            "disappeared_entries": sum(row["groups"]["combined"]["disappeared_entries"] for row in samples),
            "unreadable_entries": sum(row["groups"]["combined"]["unreadable_entries"] for row in samples),
            "skipped_links_or_special": sum(row["groups"]["combined"]["skipped_links_or_special"] for row in samples)}


def ranges(values):
    return {"n": len(values), "minimum": min(values), "median": median(values), "maximum": max(values)}


def warm_summary(pairs, original):
    recomputed = {}
    for key, target in TARGETS.items():
        if key == "low_speed":
            check(key not in original, "unqualified low speed included in timing statistics")
            continue
        ds = [pair[key]["d"] for pair in pairs]
        rs = [pair[key]["r"] for pair in pairs]
        difference = [b-a for a, b in zip(ds, rs, strict=True)]
        pct = [100*(b-a)/a for a, b in zip(ds, rs, strict=True)]
        rr = {"baseline_s": ranges(ds), "candidate_s": ranges(rs), "seconds_change": ranges(difference),
              "paired_percent_change": ranges(pct),
              "percent_change_of_medians": 100*(median(rs)-median(ds))/median(ds), "target_s": target}
        misses = None if target is None else {"baseline": ranges([max(0, n-target) for n in ds]),
                                               "candidate": ranges([max(0, n-target) for n in rs])}
        archived = original[key]
        check(archived["target_s"] == target and archived["absolute_miss_s"] == misses, f"warm target miss summary {key}")
        for field in ("baseline_s", "candidate_s", "seconds_change", "paired_percent_change"):
            for statistic, value in rr[field].items():
                close(archived[field][statistic], value, f"warm summary {key}/{field}/{statistic}")
        close(archived["percent_change_of_medians"], rr["percent_change_of_medians"], f"warm median percent {key}")
        recomputed[key] = rr | {"absolute_miss_s": misses}
    return recomputed


def audit(report, detail, disk, tree):
    check(report["workload"] == "b19" and report["purpose"] == "nominal" and report["campaign_completed"]
          and report["host_policy"]["service_memory_limit_mib"] == BUDGET
          and report["host_policy"]["cpu_affinity"] == list(range(8)), "nominal B19 campaign identity")
    attempts = report["attempts"]
    order = [f"b19-{rnd}-{arm}" for rnd, arms in ROUNDS.items() for arm in arms]
    check([a["id"] for a in attempts] == order and all(
        a["id"] == f"b19-{a['round']}-{a['arm']}" and a["submission_ns"] < a["endpoint_ns"] for a in attempts)
          and all(a["endpoint_ns"] < b["submission_ns"] for a, b in zip(attempts, attempts[1:])),
          "eight cold/warm receipt slots or chronology")
    attempt_details = index_unique((row for row in detail if row["kind"] == "attempt"), "id")
    pair_details = index_unique((row for row in detail if row["kind"] == "pair"), "round")
    pair_rows = index_unique(report["pairs"], "round")
    check(len(detail) == 12 and set(attempt_details) == set(order)
          and pair_details.keys() == pair_rows.keys() == ROUNDS.keys(), "attempt and pair detail denominators")
    summary = {}
    raw_boundaries = report["server_boundaries_monotonic_ns"]
    for a in attempts:
        run = attempt_details[a["id"]]
        bounds = raw_boundaries[a["arm"]]
        check(bounds["server_start"] < bounds["server_ready"] <= a["submission_ns"] < a["endpoint_ns"]
              <= bounds["cleanup_start"] < bounds["cleanup_end"], "server lifetime vs client receipt window")
        if a["round"] == "cold":
            close(a["server_startup_s"], (bounds["server_ready"] - bounds["server_start"]) / 1e9, "server startup duration")
        else:
            check(a["server_startup_s"] is None, "warm receipt incorrectly includes startup")
        diagnostic = {name: pair_details[a["round"]]["diagnostic_readback"][name][0 if a["arm"] == "d" else 1]
                      for name in ("flow5", "vsm")}
        summary[a["id"]] = {"client": clocks(a, run), "work": method_reconciliation(a, run, diagnostic),
                            "resources": capacity(a)}
    pairs = {}
    for rnd, arms in ROUNDS.items():
        pair = pair_rows[rnd]
        expected = {"d": f"b19-{rnd}-d", "r": f"b19-{rnd}-r"}
        check(pair["attempts"] == [expected[arm] for arm in arms] and pair["complete_client_pair"]
              and not pair["timing_evidence_ready"] and all(f"{arm}:{ISSUE}" in pair["issues"] for arm in arms),
              "pair declared eligible without claim-adjusted capacity")
        observed = {}
        for key in TARGETS:
            ds, rs = (summary[expected[arm]]["client"][key] for arm in "dr")
            difference = rs-ds if ds is not None and rs is not None else None
            observed[key] = {"d": ds, "r": rs, "r_minus_d_s": difference}
            for field, measure in observed[key].items():
                original = pair["observed"][key][field]
                if measure is None:
                    check(original is None, f"unqualified paired metric {key}")
                else:
                    close(original, measure, f"paired client clock {rnd}/{key}")
        pairs[rnd] = observed
    check(report["observed_warm_pairs"] == 3 and report["usable_warm_pairs"] == 0
          and report["warm_evidence_ready_summary"] is None and not report["eligible_timing_claim"]
          and not report["nominal_timing_evidence_complete"], "campaign eligibility overstatement")
    host = report["resources"]
    campaign = host["campaign"]
    check_sampled(campaign)
    check_sampled(tree)
    check(tree["record"] == "end" and tree["state"] == "tracked_processes_absent" and host["sampled_tree_cleanup_confirmed"]
          and not host["stream_truncated"] and campaign["sampled_affinity_violations"] == 0
          and campaign["samples"] <= tree["samples"] and campaign["complete_samples"] <= tree["complete_samples"],
          "tree observer terminal summary")
    for key in ("peak_sampled_tree_rss_mib", "minimum_sampled_host_available_mib", "minimum_sampled_headroom_mib"):
        close(tree[key], campaign[key], f"tree observer summary {key}")
    close(campaign["peak_sampled_tree_rss_mib"], max(a["resources"]["peak_sampled_tree_rss_mib"] for a in attempts),
          "campaign and receipt peak RSS")
    warm = warm_summary([pair for rnd, pair in pairs.items() if rnd != "cold"], report["warm_observed_summary"])
    return {"attempts": summary, "pairs": pairs, "warm_observed": warm, "eligible_timing_claim": False,
            "disk": disk_summary(disk, attempts),
            "resource_observation": {"campaign_samples": campaign["samples"], "tree_end_samples": tree["samples"],
                                     "unknown_affinity_samples": tree["unknown_affinity_samples"],
                                     "whole_tree_claim_adjusted_samples": tree["samples_with_claim_adjusted_headroom"],
                                     "campaign_peak_rss_mib": campaign["peak_sampled_tree_rss_mib"],
                                     "campaign_minimum_rss_headroom_mib": campaign["minimum_sampled_headroom_mib"],
                                     "campaign_minimum_host_available_mib": campaign["minimum_sampled_host_available_mib"]},
            "solver_dispatches": 0}


if __name__ == "__main__":
    print(json.dumps(audit(*load()), indent=2, sort_keys=True, allow_nan=False))
