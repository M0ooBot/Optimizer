"""Replay one stock D/R CANDIDATE campaign from its retained captures without a service."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from types import SimpleNamespace


HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "candidate"), str(HERE.parent / "resources")]
import evidence
import preflight
import sample
from measure import TARGETS, attempt_report, decode, object_sha, summarize_pairs
from evidence import require


SCHEMA = "fw-m9-candidate-timing-audit-v1"
INDEX_SCHEMA = "fw-m9-stock-candidate-capture-v1"
ROUNDS = ("cold", "warm-1", "warm-2", "warm-3")
TERMINAL = {"response", "transport_failure", "dispatch_blocked"}
MANDATORY = {"geometry", "aerodynamic", "complete_cg", "committed_receipt"}
STAGES = ("server_start", "server_ready", "startup_failed", "cleanup_start", "cleanup_end", "cleanup_failed")
INVALID = (OSError, TypeError, KeyError, IndexError, ValueError, RuntimeError)


def expected_attempts(workload, purpose):
    first = workload["starting_arm"]
    pair = first, "r" if first == "d" else "d"
    rounds = ROUNDS if purpose == "nominal" else ROUNDS[:1]
    name = workload["id"]
    return [dict(id=f"{name}-{round_name}-{side}", workload=name, arm=side, round=round_name)
            for index, round_name in enumerate(rounds)
            for side in (pair if index % 2 == 0 else pair[::-1])]


def jsonl(raw):
    require(not raw or raw.endswith(b"\n"), "Truncated candidate JSONL stream")
    return decode(raw) if raw else []


def stable_file(root, name):
    path = evidence.checked_relative(root, name)
    raw = path.read_bytes()
    return raw, sha256(raw).hexdigest()


def read_bound(root, directory, name, binding):
    path = (directory / name).as_posix()
    require(binding == {"path": path, "sha256": binding["sha256"]}, "Attempt artifact outside its scheduled location")
    raw, digest = stable_file(root, path)
    require(digest == binding["sha256"], "Attempt artifact bytes differ from its capture index")
    return raw


def validate_index(index, schedule, plan_sha, purpose, boundaries):
    require(index["schema"] == INDEX_SCHEMA and index["plan_sha256"] == plan_sha and index["purpose"] == purpose
            and index["eligible_timing_claim"] is False and type(index["cleanup_failed"]) is bool,
            "Candidate capture index lacks its approved study identity")
    attempted, skipped = index["attempts"], index["not_run"]
    keys = ("id", "workload", "arm", "round")
    all_rows = attempted + skipped
    require(len(all_rows) == len(schedule) and [{key: row[key] for key in keys} for row in all_rows] == schedule,
            "Candidate attempts or skipped suffix differ from the fixed cold/warm order")
    require([row["id"] for row in boundaries if row["event"] == "not_run"] == [row["id"] for row in skipped],
            "Not-run timeline differs from the original index")
    require(all(row.get("reason") for row in skipped), "Skipped arm lacks a retained reason")
    require(index["completed"] is (not skipped and all(row["status"] == "completed" and row.get("publication")
                                                       and not row.get("publication_failure") and not row.get("failure")
                                                       for row in attempted) and not index["cleanup_failed"]
                                    and not any(row["event"] == "campaign_aborted" for row in boundaries)),
            "Candidate completion flag disagrees with the recorded arms")
    require(index["cleanup_failed"] is any(row["event"] == "cleanup_failed" for row in boundaries),
            "Candidate cleanup flag disagrees with recorded server teardown")


def checked_capacity(values, planned, *, request=False):
    minimum = 2 * 1024**3
    keys = {"scratch_free_bytes", "windows_c_free_bytes", "public_free_bytes",
            "per_attempt_minimum_bytes", "public_reserve_bytes"}
    if request:
        keys |= {"host_available_mib", "service_admission_mib"}
    require(set(values) == keys and all(type(value) is int and value >= 0 for value in values.values())
            and values["per_attempt_minimum_bytes"] == minimum and values["public_reserve_bytes"] == planned * minimum
            and values["public_free_bytes"] >= values["public_reserve_bytes"]
            and all(values[key] >= minimum for key in ("scratch_free_bytes", "windows_c_free_bytes"))
            and (not request or values["service_admission_mib"] == 12288),
            "Submitted arm lacks its required contemporaneous storage or memory headroom")
    return values


def find_boundary(rows, kind):
    matched = [row for row in rows if row["event"] == kind]
    require(len(matched) <= 1, f"Repeated campaign boundary {kind}")
    return matched[0] if matched else None


def validate_boundaries(rows, clock, purpose, workload):
    allowed = {"campaign_start", "campaign_end", "predispatch_check", "submission", "not_run", "late_progress",
               "publication_check_failed", "campaign_aborted", *TERMINAL, *STAGES}
    require(len(rows) >= 2 and rows[0]["event"] == "campaign_start" and rows[-1]["event"] == "campaign_end"
            and all(row["event"] in allowed and type(row["at_ns"]) is int and row["at_ns"] >= 0
                    and type(row["utc_ns"]) is int for row in rows)
            and [row["at_ns"] for row in rows] == sorted(row["at_ns"] for row in rows),
            "Invalid campaign boundary or monotonic ordering")
    begin, end = find_boundary(rows, "campaign_start"), find_boundary(rows, "campaign_end")
    require(begin["clock_id"] == end["clock_id"] == clock and begin["client_pid"] == end["client_pid"]
            and begin["cpu_affinity"] == preflight.AFFINITY[purpose] and begin["publication_mount"] == "d-9p-exfat",
            "Campaign endpoints differ in clock, process, CPU policy or public storage")
    servers = {}
    for side in preflight.CONFIGURATIONS:
        arm = [row for row in rows if row.get("workload") == workload and row.get("arm") == side and row["event"] in STAGES]
        sequence = [row["event"] for row in arm]
        require(not sequence or (len(sequence) == 4 and sequence[0] == "server_start"
                                 and sequence[1] in {"server_ready", "startup_failed"}
                                 and sequence[2] == "cleanup_start" and sequence[3] in {"cleanup_end", "cleanup_failed"}),
                "Server startup and cleanup do not describe one persistent lifetime per arm")
        if sequence:
            servers[side] = {row["event"]: row["at_ns"] for row in arm}
    return begin, end, servers


def replay_attempt(root, step, plan_root, workload, clock, boundaries, server, *, saved_reader=evidence.read_saved):
    side, round_name, label = step["arm"], step["round"], step["id"]
    directory = Path(workload["id"]) / f"{round_name}-{side}"
    step_raw, attempt_sha = stable_file(root, (directory / "attempt.json").as_posix())
    require(json.loads(step_raw) == step, "Original attempt record differs from the capture index")
    files = step["artifacts"]
    require({"capture", "request", "preview"} <= files.keys() <= {"capture", "request", "preview", "result"},
            "Unexpected transport artifact inventory")
    artifacts = {key: read_bound(root, directory, key + (".jsonl" if key == "capture" else ".json"), binding)
                 for key, binding in files.items()}
    wire = read_bound(root, directory, "wire.jsonl", step["wire_capture"])
    request, preview = (json.loads(artifacts[name]) for name in ("request", "preview"))
    slot = workload["arms"][side]
    require(all(sha256(artifacts[name]).hexdigest() == slot[name]["sha256"] for name in ("request", "preview"))
            and preview["configuration"] == {"id": evidence.METHODS[side][0], "fingerprint": evidence.METHODS[side][1]},
            "Attempt request or frozen preview differs from the candidate plan")
    capture = jsonl(artifacts["capture"])
    progress = [row for row in capture if row["record"] == "event"]
    actual_progress = jsonl(wire)
    adjusted_progress = []
    raw_wire_issues = 0
    for row in actual_progress:
        try:
            obj = json.loads(row["raw_message"])
            require(isinstance(obj, dict), "Malformed upstream progress")
        except (ValueError, TypeError):
            raw_wire_issues += 1
        else:
            adjusted_progress.append(row)
    require((not raw_wire_issues or (step["status"] == "transport_failed" and step["wire_errors"]))
            and [{"at_ns": row["at_ns"], "raw_message": row["raw_message"]} for row in progress] == adjusted_progress
            and all(json.loads(row["raw_message"]) == row["event"] for row in progress),
            "Raw MCP progress does not match the decoded evidence")
    submit = find_boundary(boundaries, "submission")
    capacity = find_boundary(boundaries, "predispatch_check")
    ends = [row for row in boundaries if row["event"] in TERMINAL]
    require(len(ends) == 1 and ends[0]["status"] == step["status"], "Attempt lacks its matching terminal boundary")
    finish, = ends
    reasons = []
    if any(row["event"] == "late_progress" for row in boundaries):
        reasons.append("progress_after_terminal_receipt")
    compact = dict(id=label, arm=side, round=round_name, status=step["status"], original_attempt_sha256=attempt_sha,
                   artifact_sha256={key: item["sha256"] for key, item in files.items()} |
                   {"wire": step["wire_capture"]["sha256"]}, processing_issues=reasons)
    if "interrupted" in step:
        interruption = find_boundary(boundaries, "campaign_aborted")
        require(step["interrupted"] is True and submit is not None and finish["event"] == "transport_failure"
                and interruption is not None and interruption["reason"] == step["failure"],
                "Interrupted candidate request is missing its original terminal cause")
        compact["interrupted"] = True
        reasons.append("interrupted_in_flight")
    if raw_wire_issues:
        compact["undecodable_mcp_progress_rows"] = raw_wire_issues
    detail, saved = {}, None
    if submit is None:
        require(finish["event"] == "dispatch_blocked" and capture[0]["record"] == "dispatch_blocked"
                and len(capture) == 1 and capture[0]["at_ns"] == finish["at_ns"]
                and step["started_utc_ns"] is None and step["failure"], "Blocked arm claims actual dispatch")
        reasons.append("dispatch_blocked")
        return compact, saved, detail
    require(capacity is not None and capacity["at_ns"] <= submit["at_ns"] and
            server["server_ready"] <= submit["at_ns"] <= finish["at_ns"] <= server["cleanup_start"]
            and submit["utc_ns"] == step["started_utc_ns"] and capture[0]["at_ns"] == submit["at_ns"]
            and capture[0]["clock_id"] == clock and capture[-1]["at_ns"] == finish["at_ns"],
            "Attempt boundaries do not rebind its complete client interval")
    compact.update(submission_ns=submit["at_ns"], endpoint_ns=finish["at_ns"],
                   predispatch_capacity=checked_capacity(capacity["capacity"], 1, request=True),
                   server_startup_s=(server["server_ready"] - server["server_start"]) / 10**9 if round_name == "cold" else None)
    if finish["event"] == "transport_failure":
        require(step["failure"] and capture[-1]["record"] == "transport_failed"
                and capture[-1]["reason"] == step["failure"], "Failure is missing from the independent client trace")
        reasons.append("transport_failed")
        result = None
    else:
        require(not step["failure"] and not step["wire_errors"] and capture[-1]["record"] == "response",
                "Completed MCP transport contains an unaccounted failure")
        result = json.loads(artifacts["result"])
        require(result["status"] == step["status"], "Client response status differs from the capture index")
    try:
        report = attempt_report(capture, request, preview, result)
    except INVALID:
        if finish["event"] != "transport_failure":
            raise
        reasons.append("failed_transport_event_prefix_did_not_reconcile")
        return compact, None, {}
    compact.update(client=dict(status=report["status"], milestones_s=report["observations_s"],
                               commit_event_s=report["commit_event_s"], response_s=report["final_response_s"],
                               receipt_after_commit_event_s=report["final_response_s"] - report["commit_event_s"]
                               if report["final_response_s"] is not None and report["commit_event_s"] is not None else None,
                               target_miss_s=report["target_miss_s"]),
                   work=report["work"], external_work_by_method=report["external_work_by_method"])
    reasons.extend(report["exclusion_reasons"])
    detail["observation_history"] = report["observation_history"]
    detail["signed_roll_history"] = report.get("signed_roll_history", [])
    if result is not None and result["status"] in {"completed", "partial"}:
        require(result["bindings"]["model_sha256"] == evidence.MODEL
                and result["bindings"]["solver"]["executable_sha256"] == evidence.STOCK
                and object_sha(result["bindings"]["methods"]) == preflight.MODEL_BINDINGS_SHA
                and result["bindings"]["input_hashes"] == workload["input_hashes"]
                and (result["bindings"].get("experiment") == preview["policy"] if side == "r"
                     else "experiment" not in result["bindings"]),
                "Candidate response differs from pinned stock/model/staged inputs")
        try:
            compact["diagnostics"] = evidence.require_diagnostics(result, preview, workload["id"], report)
        except INVALID:
            reasons.append("candidate_diagnostic_result_did_not_reconcile")
        else:
            if workload["id"] == "b19" and result["status"] == "completed" and compact["diagnostics"]["flow5"] is None:
                reasons.append("eligible_b19_flow5_did_not_dispatch")
        if step.get("publication_failure"):
            reasons.append("recorded_publication_failure")
        expected_design = request["arguments"]["design_folder"]
        designs_root = plan_root / slot["designs_root"]
        design = (designs_root / expected_design).resolve(strict=True)
        require(design.parent == designs_root.resolve(strict=True), "Committed receipt has an invalid stage")
        raw_events = [row["event"] for row in progress]
        try:
            saved, route, verified, saved_detail = saved_reader(design, result, raw_events)
            commit = next(row for row in progress if row["event"]["event"] == "committed")
            require(step["publication"] == {"run_id": result["run_id"], "commit_received_ns": commit["at_ns"],
                                            "saved_result_sha256": verified["saved_result_sha256"],
                                            "scheduler_sha256": verified["scheduler_sha256"]},
                    "Retained original publication binding differs from saved readback")
        except (*INVALID, StopIteration):
            reasons.append("saved_candidate_readback_or_binding_invalid")
            return compact, None, detail
        if result["status"] == "completed":
            m7_run = dict(data=saved, label=result["run_id"], digest=verified["saved_result_sha256"], source=route / "result.json",
                          client=None, vsm=result.get("vsm"))
            if blob := (m7_run["vsm"] or {}).get("blob"):
                require(blob in saved["blob_index"], "VSM object is absent from the checked object inventory")
                m7_run["vsm"] = json.loads(evidence.checked_relative(route, saved["blob_index"][blob]).read_bytes())
            saved = m7_run
        else:
            saved = None
        compact["saved"] = verified
        detail.update(saved_detail, saved_result_sha256=verified["saved_result_sha256"],
                      scheduler_sha256=verified["scheduler_sha256"])
    return compact, saved, detail


def view_resources(raw, begin, end, affinity, observer_cpu):
    samples, state, truncated = sample.read_capture(SimpleNamespace(read_bytes=lambda: raw))
    header = json.loads(raw.splitlines()[0])
    root, = header["roots"]
    require(root["pid"] == begin["client_pid"] and type(root["start_ticks"]) is int and root["start_ticks"] > 0
            and header["observer_affinity_cpus"] == [observer_cpu] and observer_cpu not in affinity
            and header["budget_mib"] == 12288 and header["interval_ns"] == 500_000_000
            and type(header["monotonic_origin_ns"]) is int and header["monotonic_origin_ns"] <= begin["at_ns"],
            "Observer sample is not bound to the campaign process, clock, affinity and budget")
    present = root | {"state": "present"}
    require(all(row["started_monotonic_ns"] >= header["monotonic_origin_ns"]
                and row["observer_in_sampled_tree"] is False and len(row["roots"]) == 1
                and all(row["roots"][0][key] == val for key, val in root.items()) for row in samples),
            "Resource sample identities or clock origins differ")
    require(any(row["finished_monotonic_ns"] <= begin["at_ns"] and row["roots"] == [present]
                and row["complete_sample"] is True and row["scan_complete"] is True
                and evidence.finite(row["host"]["available_mib"])
                and any(proc["relation"] == "root" and proc["identity_verified"] is True
                        and proc["pid"] == root["pid"] and proc["start_ticks"] == root["start_ticks"]
                        and proc["affinity_cpu_ranges"] == [[min(affinity), max(affinity)]] for proc in row["processes"])
                for row in samples), "No validated observer sample before released campaign")
    last = samples[-1]
    cleanup_ok = (not truncated and state == "tracked_processes_absent" and last["started_monotonic_ns"] > end["at_ns"]
                  and last["roots"][0]["state"] == "absent" and last["processes"] == [] and last["scan_complete"] is True)
    return samples, dict(observer_cpu=observer_cpu, stream_truncated=truncated, sampled_tree_cleanup_confirmed=cleanup_ok,
                         campaign=resource_window(samples, affinity, begin["at_ns"], end["at_ns"]))


def resource_window(samples, affinity, begin, end):
    summary = sample.summarize(samples, from_ns=begin, to_ns=end)
    selected = [row for row in samples if begin <= row["started_monotonic_ns"] <= row["finished_monotonic_ns"] <= end]
    values = [summary["minimum_sampled_headroom_mib"], summary["minimum_sampled_host_available_mib"]]
    limits = [summary["minimum_claim_adjusted_headroom_mib"], summary["minimum_sampled_host_available_mib"]]
    outside = sum(any(lo < min(affinity) or hi > max(affinity) for lo, hi in proc["affinity_cpu_ranges"] or [])
                  for row in selected for proc in row["processes"])
    pressure = {}
    for kind in ("cpu", "memory", "io"):
        pressure[kind] = {state: max(((entry or {}).get("avg10") for row in selected
                                      if (entry := (row["host"].get("pressure") or {}).get(kind, {}).get(state))),
                                     default=None) for state in ("some", "full")}
    frequencies = [value for row in selected for value in (row["host"].get("cpu_frequency_khz") or {}).values()
                   if evidence.finite(value)]
    temperatures = [value for row in selected for value in (row["host"].get("thermal_milli_celsius") or {}).values()
                    if evidence.finite(value)]
    return summary | {"sampled_affinity_violations": outside, "peak_psi_avg10_percent": pressure,
                      "observed_frequency_range_khz": [min(frequencies), max(frequencies)] if frequencies else None,
                      "observed_thermal_range_milli_celsius": [min(temperatures), max(temperatures)] if temperatures else None,
                      "minimum_budget_or_host_headroom_mib": min(values) if all(evidence.finite(x) for x in values) else None,
                      "minimum_claim_adjusted_or_host_headroom_mib": min(limits)
                      if all(evidence.finite(x) for x in limits) else None}


def pair_report(name, attempts, saved, compare, issues, purpose):
    ordered = [attempts[side]["id"] for side in attempts]
    reasons = [*issues, *(f"{row['arm']}:{reason}" for row in attempts.values() for reason in row["processing_issues"])]
    row = dict(round=name, attempts=ordered, issues=reasons, complete_client_pair=False, timing_evidence_ready=False)
    if set(attempts) != {"d", "r"}:
        reasons.append("scheduled_pair_incomplete")
        return row, {}
    left, right = attempts["d"], attempts["r"]
    row["complete_client_pair"] = all(arm["status"] == "completed" and arm.get("client", {}).get("response_s") is not None
                                      for arm in (left, right))
    if all("client" in arm for arm in (left, right)):
        lhs, rhs = (arm["client"]["milestones_s"] for arm in (left, right))
        row["observed"] = {key: dict(d=lhs[key], r=rhs[key], r_minus_d_s=rhs[key] - lhs[key]
                                    if lhs[key] is not None and rhs[key] is not None else None) for key in TARGETS}
        if any(lhs[key] is None or rhs[key] is None for key in MANDATORY):
            reasons.append("missing_core_client_milestone")
    detail = {}
    if set(saved) == {"d", "r"}:
        try:
            paired, detail = compare(saved["d"], saved["r"])
        except INVALID:
            reasons.append("saved_candidate_pair_comparison_failed")
        else:
            row["saved_comparison"] = paired
            if any(paired["review_items"].values()):
                reasons.append("changed_or_unbound_evidence_requires_independent_review")
            if paired["signed_pitch_load_changes"]:
                reasons.append("signed_pitch_load_changes_require_m8_review")
    else:
        reasons.append("no_complete_verified_saved_pair")
    if purpose == "constrained":
        reasons.append("separate_cpu_only_control")
    row["timing_evidence_ready"] = not reasons
    return row, detail


def skipped_slot(capture_root, slot, boundaries):
    directory = Path(slot["workload"]) / f"{slot['round']}-{slot['arm']}"
    selected = [row for row in boundaries if row.get("id") == slot["id"]]
    submit = find_boundary(selected, "submission")
    usable = {}
    for name in ("request.json", "preview.json", "wire.jsonl", "capture.jsonl", "result.json", "attempt.json"):
        relative = (directory / name).as_posix()
        if (capture_root / relative).exists():
            usable[name] = evidence.digest(evidence.checked_relative(capture_root, relative))
    if submit is None and not usable:
        return slot | {"status": "not_run", "processing_issues": ["not_run_after_campaign_halt"]}
    return slot | {"status": "interrupted_unindexed" if submit else "setup_interrupted_unindexed",
                   "recorded_status": "not_run", "processing_issues": ["partial_original_evidence_without_attempt_index"],
                   "submission_ns": submit["at_ns"] if submit else None, "retained_partial_artifact_sha256": usable}


def audit(capture_root, plan_path, plan_sha, resource_path, observer_cpu, git, write_detail, *,
          load_plan=preflight.validate_plan, saved_reader=evidence.read_saved, comparison=None):
    raw_plan, plan, plan_root, _ = load_plan(plan_path, plan_sha)
    (workload,) = plan["workloads"]
    name, purpose, affinity = workload["id"], plan["purpose"], plan["cpu_affinity"]
    capture_root = capture_root.resolve(strict=True)
    plan_copy, retained_plan_sha = stable_file(capture_root, "operator-plan.json")
    require(plan_copy == raw_plan and retained_plan_sha == plan_sha, "Retained operator plan differs from its reviewed bytes")
    raw_index, index_sha = stable_file(capture_root, "capture-index.json")
    raw_boundaries, boundaries_sha = stable_file(capture_root, "boundaries.jsonl")
    index, boundaries = json.loads(raw_index), jsonl(raw_boundaries)
    schedule = expected_attempts(workload, purpose)
    validate_index(index, schedule, plan_sha, purpose, boundaries)
    begin, end, servers = validate_boundaries(boundaries, index["clock_id"], purpose, name)
    checked_capacity(begin["capacity"], len(schedule))
    expected_ids = {row["id"] for row in schedule}
    require(all(row["id"] in expected_ids for row in boundaries if "id" in row), "Foreign attempt on the campaign clock")
    timeline = [row["id"] for row in boundaries if row["event"] in TERMINAL | {"not_run"}]
    require(timeline == [row["id"] for row in schedule], "Attempt receipts or skipped slots changed schedule order")
    samples, resources = None, None
    resource_sha = None
    issues = []
    try:
        raw_resources = resource_path.read_bytes()
        resource_sha = sha256(raw_resources).hexdigest()
        samples, resources = view_resources(raw_resources, begin, end, affinity, observer_cpu)
    except INVALID:
        issues.append("resource_capture_invalid_or_unavailable")
    if resources and not resources["sampled_tree_cleanup_confirmed"]:
        issues.append("observer_did_not_confirm_sampled_tree_cleanup")
    if index["cleanup_failed"]:
        issues.append("at_least_one_server_cleanup_failed")

    if comparison is None:
        comparison_engine = None

        def comparison(left, right):
            nonlocal comparison_engine
            if comparison_engine is None:
                comparison_engine = evidence.comparator(git)
            return evidence.compare_saved(comparison_engine, left, right)

    attempts, pairs = [], []
    private, saved = {}, {}
    previous_end = None
    started = {step["id"]: step for step in index["attempts"]}
    expected_rounds = ROUNDS if purpose == "nominal" else ROUNDS[:1]
    for round_name in expected_rounds:
        pair = {}
        for slot in (step for step in schedule if step["round"] == round_name):
            label, side = slot["id"], slot["arm"]
            if label not in started:
                compact = skipped_slot(capture_root, slot, boundaries)
            else:
                step = started[label]
                try:
                    compact, owned, detail = replay_attempt(
                        capture_root, step, plan_root, workload, index["clock_id"],
                        [row for row in boundaries if row.get("id") == label], servers[side], saved_reader=saved_reader)
                except INVALID as error:
                    compact = slot | {"status": "invalid_capture", "recorded_status": step["status"],
                                      "processing_issues": ["candidate_attempt_artifact_validation_failed"],
                                      "validation_error_type": type(error).__name__}
                else:
                    if owned is not None:
                        saved[side] = owned
                        run_id = owned["label"]
                        if run_id in private:
                            compact["processing_issues"].append("repeated_saved_run_identity")
                        private[run_id] = label
                    if detail:
                        write_detail(dict(kind="attempt", id=label, **detail))
                    if "submission_ns" in compact:
                        start, stop = (compact[key] for key in ("submission_ns", "endpoint_ns"))
                        if previous_end is not None and start < previous_end:
                            compact["processing_issues"].append("overlapping_campaign_client_intervals")
                        previous_end = stop
                        if samples is not None:
                            window = compact["resources"] = resource_window(samples, affinity, start, stop)
                            if not window["complete_samples"]:
                                compact["processing_issues"].append("no_complete_resource_sample_during_request")
                            if window["sampled_affinity_violations"]:
                                compact["processing_issues"].append("sampled_process_exceeded_registered_affinity")
                            headroom = window["minimum_budget_or_host_headroom_mib"]
                            if headroom is None or headroom < 0:
                                compact["processing_issues"].append("sampled_resource_headroom_missing_or_negative")
                            claimed = window["minimum_claim_adjusted_or_host_headroom_mib"]
                            if claimed is None or claimed < 0:
                                compact["processing_issues"].append("claim_adjusted_resource_headroom_unknown_or_negative")
            attempts.append(compact)
            pair[side] = compact
        paired, details = pair_report(round_name, pair, saved, comparison, issues, purpose)
        pairs.append(paired)
        if details:
            write_detail(dict(kind="pair", round=round_name, **details))
        saved.clear()
    def warm_report(pair):
        observed = pair["observed"]
        return {"baseline": {key: row["d"] for key, row in observed.items()},
                "candidate": {key: row["r"] for key, row in observed.items()}}

    warm = [warm_report(pair) for pair in pairs[1:] if pair["timing_evidence_ready"]]
    observed_warm = [warm_report(pair) for pair in pairs[1:] if pair["complete_client_pair"]]
    logs = {}
    for side in servers:
        log = f"{name}/server-{side}/server.log"
        logs[side] = evidence.digest(evidence.checked_relative(capture_root, log)) if (capture_root / log).exists() else None
    return dict(schema=SCHEMA, workload=name, purpose=purpose, candidate=evidence.CANDIDATE, source=evidence.SOURCE,
                service_wheel_sha256=evidence.WHEEL, model_sha256=evidence.MODEL, stock_avl_sha256=evidence.STOCK,
                exact_artifact_sha256=dict(plan=plan_sha, capture_index=index_sha, boundaries=boundaries_sha,
                                           resource_samples=resource_sha),
                host_policy=dict(cpu_affinity=affinity, service_memory_limit_mib=12288,
                                 publication_mount=begin["publication_mount"], initial_capacity=begin["capacity"]),
                campaign_completed=index["completed"], clock_id=index["clock_id"],
                server_boundaries_monotonic_ns=servers, server_log_sha256=logs,
                attempts=attempts, pairs=pairs, resources=resources, campaign_issues=issues,
                usable_warm_pairs=len(warm), nominal_timing_evidence_complete=(purpose == "nominal"
                    and pairs[0]["timing_evidence_ready"] and len(warm) == 3),
                observed_warm_pairs=len(observed_warm), warm_observed_summary=summarize_pairs(observed_warm)
                if observed_warm else None, warm_evidence_ready_summary=summarize_pairs(warm) if warm else None,
                eligible_timing_claim=False, m8_independent_review_required=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("samples", type=Path)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--plan-sha256", required=True)
    parser.add_argument("--observer-cpu", type=int, required=True)
    parser.add_argument("--details", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--git", default="git")
    args = parser.parse_args()
    try:
        raw, plan, root, _ = preflight.validate_plan(args.plan, args.plan_sha256)
        arm = plan["arms"]["d"]
        bound = preflight.transport.pinned_file
        python, wheel, deps = (bound(root, arm[key]) for key in ("server_python", "wheel", "dependency_paths"))
        require(Path(sys.executable) == python and sys.version_info[:3] == (3, 12, 14),
                "Audit needs the reviewed installed candidate interpreter")
        preflight.transport.verify_installed_package(python, wheel, deps)

        def validated(_path, expected):
            require(expected == args.plan_sha256, "Unexpected audit plan selection")
            return raw, plan, root, None

        require(not args.report.exists() and not args.details.exists() and args.report.resolve() != args.details.resolve(),
                "Use fresh separate audit outputs")
        with args.details.open("xb") as stream:
            def write_detail(row):
                stream.write(preflight.transport.canonical(row) + b"\n")

            result = audit(args.capture, args.plan, args.plan_sha256, args.samples, args.observer_cpu, args.git,
                           write_detail, load_plan=validated)
        result["detail_sha256"] = evidence.digest(args.details)
        preflight.transport.save(args.report, preflight.transport.canonical(result) + b"\n")
    except INVALID as error:
        parser.exit(2, f"Candidate evidence audit could not complete ({type(error).__name__}).\n")


if __name__ == "__main__":
    main()
