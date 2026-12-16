"""Attribute sealed candidate receipts without reopening saved runs or staging paths."""

import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import audit  # noqa: E402


SCHEMA = "fw-m9-candidate-attribution-v1"
NS = 10**9
CLOCK_ROUNDING_S = 1e-6
DISK_GROUPS = ("scratch", "private_retained", "publication_stage", "public_retained", "combined")
SIZE_FIELDS = ("file_bytes", "allocated_bytes", "files")
SCAN_ISSUES = ("disappeared_entries", "unreadable_entries", "skipped_links_or_special")
STATUSES = {"completed", "partial", "not_started", "failed", "transport_failed", "cancelled", "not_run",
            "interrupted_unindexed", "setup_interrupted_unindexed", "invalid_capture"}
RETRACTIONS = {
    "Signed roll estimate authorizing evidence or selection changed": "authorization_or_selection_changed",
    "Direct roll evidence superseded a provisional estimate": "superseded_by_direct_evidence",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return sha256(raw).hexdigest()


def exact_pin(raw, expected, name):
    require(re.fullmatch(r"[0-9a-f]{64}", expected) and digest(raw) == expected, f"{name} digest differs")
    return raw


def label(value):
    return value if isinstance(value, str) and re.fullmatch(r"[\w.-]{1,180}", value, re.ASCII) else "other"


def finite(value):
    return type(value) in (float, int) and isfinite(value)


def opened(raw):
    return gzip.decompress(raw) if raw.startswith(b"\x1f\x8b") else raw


def sample_peaks(samples):
    return {group: {key: max((row["groups"][group][key] for row in samples if row["groups"][group][key] is not None),
                             default=None) for key in SIZE_FIELDS} for group in DISK_GROUPS}


def read_disk(raw):
    data = opened(raw)
    lines = data.splitlines()
    truncated = bool(lines and not data.endswith(b"\n"))
    if truncated:
        lines.pop()
    header, *rows = map(json.loads, lines)
    require(header["schema"] == "fw-m9-disk-samples-v1" and header["record"] == "header"
            and type(header["interval_ns"]) is int and header["interval_ns"] >= 5 * NS, "Invalid disk logger header")
    end = rows.pop() if rows and rows[-1]["record"] == "end" else None
    previous = header["monotonic_origin_ns"]
    for row in rows:
        start, stop = row["started_monotonic_ns"], row["finished_monotonic_ns"]
        groups = row["groups"]
        require(row["record"] == "sample" and type(start) is int and type(stop) is int and previous <= start <= stop
                and set(groups) == set(DISK_GROUPS), "Disk sampling order or groups differ")
        previous = stop
        for key in (*SIZE_FIELDS, *SCAN_ISSUES):
            members = [groups[group][key] for group in DISK_GROUPS[:-1]]
            require(all((type(value) is int and value >= 0) or (key == "allocated_bytes" and value is None) for value in members),
                    "Invalid disk sample totals")
            require(groups["combined"][key] == (sum(members) if None not in members else None),
                    "Combined disk total differs from its same-scan groups")
    if end:
        expected = {name: {key: (0 if key == "file_bytes" and value is None else value)
                           for key, value in group.items() if key != "files"}
                    for name, group in sample_peaks(rows).items()} if rows else {}
        require(end["samples"] == len(rows) and end["finished_monotonic_ns"] >= previous and end["observed_peaks"] == expected,
                "Disk logger terminal summary differs from individual samples")
    return rows, header, bool(end and not truncated)


def disk_window(samples, start, stop):
    overlap = [row for row in samples if row["started_monotonic_ns"] <= stop and row["finished_monotonic_ns"] >= start]
    clean = [row for row in overlap if not any(row["groups"]["combined"][field] for field in SCAN_ISSUES)]
    return dict(sample_count=len(overlap), fully_contained_samples=sum(start <= row["started_monotonic_ns"] and
                       row["finished_monotonic_ns"] <= stop for row in overlap), clean_sample_count=len(clean),
                largest_sample_start_gap_s=max(((b["started_monotonic_ns"] - a["started_monotonic_ns"]) / NS
                                               for a, b in zip(overlap, overlap[1:])), default=None),
                sampled_peaks=sample_peaks(overlap), sampled_clean_peaks=sample_peaks(clean))


def disk_clock_link(samples, header, begin, finish):
    # The sampler does not carry the controller's clock ID. Check both UTC anchors for consistency.
    origin = header["utc_origin_ns"] - header["monotonic_origin_ns"]
    offsets = [event["utc_ns"] - event["at_ns"] for event in (begin, finish)]
    overlaps = any(row["started_monotonic_ns"] <= finish["at_ns"] and
                   row["finished_monotonic_ns"] >= begin["at_ns"] for row in samples)
    return dict(usable_temporal_join=overlaps and min(offsets)-NS <= origin <= max(offsets)+NS,
                monotonic_windows_overlap=overlaps, disk_offset_minus_campaign_start_ns=origin-offsets[0],
                disk_offset_minus_campaign_end_ns=origin-offsets[1], comparison_slack_ns=NS)


def relative_timeline(capture, start, end):
    require(capture and capture[0]["record"] == "submission" and capture[0]["at_ns"] == start
            and capture[-1]["at_ns"] == end, "Receipt window differs from the audited attempt")
    stamps = [row["at_ns"] for row in capture]
    require(all(type(stamp) is int for stamp in stamps) and stamps == sorted(stamps), "Receipt timestamps are unordered")
    events = [row for row in capture if row["record"] == "event"]
    require(all(finite(row["event"]["elapsed_s"]) and row["event"]["elapsed_s"] >= 0 for row in events),
            "Invalid server-relative event clock")
    reaped = [row for row in events if row["event"]["event"] == "native_finished"]
    process_reaps = [row for row in reaped if "cleanup" not in row["event"]]
    timestamped = [row for row in process_reaps if finite(row["event"].get("occurred_elapsed_s"))]
    require(all(0 <= row["event"]["occurred_elapsed_s"] <= row["event"]["elapsed_s"] + CLOCK_ROUNDING_S
                for row in timestamped), "Native occurrence exceeds its service event clock")
    native = max(timestamped, key=lambda row: row["event"]["occurred_elapsed_s"], default=None)
    origin_upper = min(((row["at_ns"] - start) / NS - row["event"]["elapsed_s"] for row in events), default=None)
    if origin_upper is not None:
        origin_upper = origin_upper + CLOCK_ROUNDING_S if origin_upper >= -CLOCK_ROUNDING_S else None

    def client_s(row):
        return (row["at_ns"] - start) / NS if row is not None else None

    def terminal(kind):
        return next((row for row in reversed(events) if row["event"]["event"] == kind), None)

    accounted, commit = terminal("case_accounted"), terminal("committed")
    structured = capture[-1] if capture[-1]["record"] == "response" else None
    occurrence = native["event"]["occurred_elapsed_s"] if native else None
    reap_bound = None
    if occurrence is not None and origin_upper is not None and len(timestamped) == len(process_reaps):
        reap_bound = [max(0., occurrence - CLOCK_ROUNDING_S), min(client_s(native), occurrence + origin_upper)]
    return dict(client_last_reap_event_receipt_s=client_s(process_reaps[-1] if process_reaps else None),
                server_last_timestamped_process_reap_s=occurrence,
                client_last_process_reap_event_occurrence_receipt_s=client_s(native),
                client_to_actual_last_process_reap_bound_s=reap_bound,
                latest_reap_method=label(native["event"].get("method")) if native else None,
                latest_reap_case=label(native["event"].get("case_id")) if native else None,
                process_reap_events=len(process_reaps), process_reaps_without_occurrence=len(process_reaps)-len(timestamped),
                supervisor_cleanup_notifications=len(reaped)-len(process_reaps),
                client_last_case_accounted_s=client_s(accounted),
                server_last_case_accounted_event_s=accounted["event"]["elapsed_s"] if accounted else None,
                client_commit_event_receipt_s=client_s(commit),
                server_commit_event_s=commit["event"]["elapsed_s"] if commit else None,
                client_structured_response_s=client_s(structured),
                client_last_accounted_to_commit_s=delta(client_s(accounted), client_s(commit)),
                client_commit_to_structured_response_s=delta(client_s(commit), client_s(structured)))


def delta(start, end):
    return end - start if start is not None and end is not None else None


def estimate_counts(capture, result):
    events = [row["event"] for row in capture if row["record"] == "event"]
    estimates = {row["observation_id"]: row for row in events if row["event"] == "observation"
                 and row.get("observation_kind") == "signed-roll-estimate"}
    withdrawals = [row for row in events if row["event"] == "retraction" and row["observation_id"] in estimates]
    finalized = [row["estimate_observation_id"] for row in events if row["event"] == "case_accounted"
                 and row["support"] == "estimated" and row.get("estimate_observation_id") in estimates]
    remaining = set(estimates) - {row["observation_id"] for row in withdrawals} - set(finalized)
    sides = Counter(str(row["sign"]) for row in estimates.values() if type(row.get("sign")) is int and abs(row["sign"]) == 1)
    final = Counter(label(row.get("support")) for row in (result or {}).get("cases", ()) if row["category"] == "roll")
    return dict(signed_roll_published=len(estimates), signed_roll_retracted=len(withdrawals), signed_roll_finalized=len(finalized),
                signed_roll_outstanding=len(remaining), unique_estimated_roll_cases=len({row["case_id"] for row in estimates.values()}),
                count_by_sign=dict(sides), count_by_role=dict(Counter(label(row.get("role")) for row in estimates.values())),
                retraction_reasons=dict(Counter(RETRACTIONS.get(row["reason"], "other") for row in withdrawals)),
                other_retractions=sum(row["event"] == "retraction" for row in events)-len(withdrawals), final_roll_support=dict(final))


def warnings(result):
    rows = (result or {}).get("warnings", ())
    decisions, values, sources = Counter(), Counter(), Counter()
    for row in rows:
        identity = tuple(label(row.get(key)) for key in ("id", "requirement", "severity", "assessment", "criterion", "case_id"))
        decisions[identity] += 1
        # Include numeric evidence only. The original warning text and source IDs stay private.
        fields = tuple(row[key] if finite(row.get(key)) else None
                       for key in ("value", "limit", "margin", "worst_margin", "normalized_worst_margin"))
        values[(identity, fields)] += 1
        sources[(identity, audit.object_sha(row.get("source_ids")))] += 1
    return decisions, values, sources


def saved_summary(audited, detail, recorded, result):
    saved = audited.get("saved")
    if not saved:
        require(detail is None or not detail.get("original_files"), "Saved detail lacks an audited index binding")
        return None
    files = detail["original_files"]
    require(len(files) == saved["original_file_count"] and audit.object_sha(files) == saved["original_inventory_sha256"]
            and files["result.json"] == saved["saved_result_sha256"] == recorded["publication"]["saved_result_sha256"]
            and files["scheduler.json"] == saved["scheduler_sha256"] == recorded["publication"]["scheduler_sha256"]
            and detail["saved_result_sha256"] == files["result.json"] and detail["scheduler_sha256"] == files["scheduler.json"],
            "Saved file inventory differs from the audited result and scheduler")
    timing = result["timing"]
    phases = {}
    for name in ("work_and_cleanup_s", "evidence_staging_s", "elapsed_s", "committed_receipt_s"):
        value = timing.get(name)
        require(value is None or finite(value) and value >= 0, "Invalid saved service timing")
        phases[name] = value
    return dict(exact_original_file_count=len(files), exact_original_inventory_sha256=saved["original_inventory_sha256"],
                exact_saved_result_sha256=saved["saved_result_sha256"], exact_saved_scheduler_sha256=saved["scheduler_sha256"],
                original_public_bytes_exact=None,
                server_worker_and_cleanup_duration_s=phases["work_and_cleanup_s"],
                server_pre_saver_elapsed_s=phases["elapsed_s"],
                server_saved_evidence_staging_duration_s=phases["evidence_staging_s"],
                server_recorded_commit_elapsed_s=phases["committed_receipt_s"])


def read_attempt(root, slot, step, published, detail, boundaries, disk):
    directory = Path(slot["workload"]) / f"{slot['round']}-{slot['arm']}"
    raw_artifacts = {}
    if step is not None:
        original, pin = audit.stable_file(root, (directory / "attempt.json").as_posix())
        require(json.loads(original) == step and pin == published.get("original_attempt_sha256"), "Captured attempt differs from the audit")
        raw_artifacts["attempt"] = original
        for key, binding in step["artifacts"].items():
            require(key in {"request", "preview", "capture", "result"}, "Unrecognized attempt artifact")
            raw_artifacts[key] = audit.read_bound(root, directory, key + (".jsonl" if key == "capture" else ".json"), binding)
        raw_artifacts["wire"] = audit.read_bound(root, directory, "wire.jsonl", step["wire_capture"])
        require({key: digest(raw) for key, raw in raw_artifacts.items() if key != "attempt"} == published["artifact_sha256"],
                "Attempt artifact hashes differ from the audited sizes")
    else:
        for name, pin in published.get("retained_partial_artifact_sha256", {}).items():
            require(name in {"request.json", "preview.json", "wire.jsonl", "capture.jsonl", "result.json", "attempt.json"},
                    "Unrecognized partial attempt artifact")
            raw, actual = audit.stable_file(root, (directory / name).as_posix())
            require(actual == pin, "Interrupted attempt artifact differs from the audit")
            raw_artifacts[Path(name).stem] = raw
    status = published["status"]
    require(status in STATUSES, "Unrecognized audited attempt status")
    result = None
    if "result" in raw_artifacts and ("client" in published or published.get("saved")):
        try:
            result = json.loads(raw_artifacts["result"])
        except (TypeError, ValueError):
            require(not published.get("saved"), "Audited saved result must contain JSON")
        if not isinstance(result, dict):
            require(not published.get("saved"), "Audited saved result must contain a receipt object")
            result = None
    output = {**slot, "status": status, "artifacts": {key: dict(sha256=digest(raw), exact_bytes=len(raw))
                                                       for key, raw in raw_artifacts.items()},
              "exact_private_file_count": len(raw_artifacts), "exact_private_bytes": sum(map(len, raw_artifacts.values())),
              "saved": saved_summary(published, detail, step, result)}
    bounds = [row for row in boundaries if row.get("id") == slot["id"]]
    submit = audit.find_boundary(bounds, "submission")
    end_frame = next((row for row in bounds if row["event"] in {"response", "transport_failure"}), None)
    if submit and end_frame and "capture" in raw_artifacts and "client" in published:
        start, stop = submit["at_ns"], end_frame["at_ns"]
        require(start == published.get("submission_ns") and stop == published.get("endpoint_ns"), "External client boundaries differ from audit")
        capture = audit.jsonl(raw_artifacts["capture"])
        timeline = relative_timeline(capture, start, stop)
        client = published.get("client", {})
        require(timeline["client_commit_event_receipt_s"] == client.get("commit_event_s")
                and timeline["client_structured_response_s"] == client.get("response_s"), "Audit endpoint durations differ")
        estimates = estimate_counts(capture, result)
        signed = (published.get("saved") or {}).get("signed_roll")
        if signed is not None:
            require(all(estimates[f"signed_roll_{key}"] == signed[key] for key in ("published", "retracted", "finalized")),
                    "Signed roll events differ from the verified saved ledger")
        output.update(timeline=timeline, estimates=estimates,
                      sampled_disk_during_client_window=disk_window(disk, start, stop) if disk is not None else None)
        if end_frame["event"] == "response":
            later = next((row for row in boundaries if row["at_ns"] >= stop and row["event"] in
                          {"server_start", "predispatch_check", "cleanup_start", "not_run", "publication_check_failed"}), None)
            output["post_receipt_s"] = dict(to_next_controller_boundary=(later["at_ns"] - stop) / NS if later else None,
                                            later_boundary=later["event"] if later else None,
                                            exact_saved_binding_check_duration=None, exact_offline_audit_duration=None)
    elif submit:
        output["timeline_unavailable"] = "no_audited_client_prefix"
    warning_data = warnings(result)
    decisions = warning_data[0]
    output["warnings"] = dict(total=sum(decisions.values()), by_severity=dict(Counter(label(row.get("severity"))
                                           for row in (result or {}).get("warnings", ()))))
    if result:
        vsm_calls = result.get("work", {}).get("method_counts", {}).get("vsm", {}).get("native_invocations")
        require(vsm_calls is None or type(vsm_calls) is int and vsm_calls >= 0, "VSM library call count is invalid")
        output["vsm_in_process_calls"] = vsm_calls
    roles = {case["case_id"]: label(case["condition"].get("role") or case["category"])
             for case in result.get("cases", ())} if isinstance(result, dict) else None
    return output, warning_data, roles


def sampled_public_deltas(samples, attempts, audited):
    cumulative = 0
    ready_after = 0
    intact = True
    for attempt, prior in zip(attempts, audited):
        saved, timeline = attempt.get("saved"), attempt.get("timeline", {})
        if not saved or timeline.get("client_commit_event_receipt_s") is None:
            intact = False
            continue
        if not intact:
            continue
        end = prior["submission_ns"] + round(timeline["client_commit_event_receipt_s"] * NS)
        before = next((row["groups"]["public_retained"] for row in reversed(samples)
                       if ready_after <= row["started_monotonic_ns"] and row["finished_monotonic_ns"] <= end
                       and row["groups"]["public_retained"]["files"] == cumulative
                       and not any(row["groups"]["public_retained"][key] for key in SCAN_ISSUES)), None)
        cumulative += saved["exact_original_file_count"]
        after = next((row["groups"]["public_retained"] for row in samples if row["started_monotonic_ns"] >= end
                      and row["groups"]["public_retained"]["files"] == cumulative
                      and not any(row["groups"]["public_retained"][key] for key in SCAN_ISSUES)), None)
        ready_after = end
        if before and after:
            saved["sampled_retained_public_increment"] = {key: delta(before[key], after[key]) for key in SIZE_FIELDS}


def pair_summary(row, attempts, warning_data, roles):
    order = row["attempts"]
    entries = {attempts[identity]["arm"]: attempts[identity] for identity in order}
    out = dict(round=row["round"], order=[attempts[identity]["arm"] for identity in order],
               completed_client_pair=row["complete_client_pair"], source_timing_evidence_ready=row["timing_evidence_ready"],
               source_issue_count=len(row["issues"]))
    if set(entries) != {"d", "r"}:
        return out
    d, r = entries["d"], entries["r"]
    endpoints = ("client_last_reap_event_receipt_s", "client_last_case_accounted_s", "client_commit_event_receipt_s",
                 "client_structured_response_s", "client_last_accounted_to_commit_s", "client_commit_to_structured_response_s")
    out["r_minus_d_client_s"] = {key: delta(d.get("timeline", {}).get(key), r.get("timeline", {}).get(key)) for key in endpoints}
    out["r_minus_d_server_evidence_staging_s"] = delta((d["saved"] or {}).get("server_saved_evidence_staging_duration_s"),
                                                       (r["saved"] or {}).get("server_saved_evidence_staging_duration_s"))
    if all(roles[item["id"]] is not None for item in (d, r)):
        (ddecisions, dvalues, dsources), (rdecisions, rvalues, rsources) = (warning_data[item["id"]] for item in (d, r))
        out["warning_changes"] = dict(d_only_decisions=sum((ddecisions - rdecisions).values()),
                                      r_only_decisions=sum((rdecisions - ddecisions).values()),
                                      d_only_numeric_signatures=sum((dvalues - rvalues).values()),
                                      r_only_numeric_signatures=sum((rvalues - dvalues).values()),
                                      d_only_recorded_source_signatures=sum((dsources - rsources).values()),
                                      r_only_recorded_source_signatures=sum((rsources - dsources).values()))
    comparison = row.get("saved_comparison")
    if comparison:
        signs = comparison["signed_pitch_load_changes"]
        direct_roles = roles[d["id"]] or {}
        out["audited_signed_changes"] = dict(fields=len(signs), physical_cases=len({item["d_case_id"] for item in signs}),
                strict_polarity_flips=sum((item["d"] < 0 < item["r"] or item["r"] < 0 < item["d"])
                                          for item in signs if finite(item["d"]) and finite(item["r"])),
                includes_zero=sum(item["includes_zero"] is True for item in signs),
                by_field=dict(Counter(label(item["field"]) for item in signs)),
                by_role=dict(Counter(direct_roles.get(item["d_case_id"], "other") for item in signs)))
        out["audited_review_counts"] = {label(key): len(value) if isinstance(value, (list, dict)) else value
                                         for key, value in comparison["review_items"].items() if isinstance(value, (int, list, dict))}
    return out


def attribute(root, report_raw, details_raw, disk_raw, *, report_sha, disk_sha):
    report = json.loads(exact_pin(report_raw, report_sha, "Audit report"))
    details_uncompressed = exact_pin(opened(details_raw), report["detail_sha256"], "Audit detail")
    require(details_uncompressed.endswith(b"\n"), "Audit details were truncated")
    details = {row["id"]: {key: row[key] for key in ("original_files", "saved_result_sha256", "scheduler_sha256") if key in row}
               for row in map(json.loads, details_uncompressed.splitlines()) if row["kind"] == "attempt"}
    disk, disk_header, disk_complete = read_disk(exact_pin(disk_raw, disk_sha, "Disk stream"))
    root = root.resolve(strict=True)
    sealed = {key: audit.stable_file(root, name) for key, name in
              (("plan", "operator-plan.json"), ("capture_index", "capture-index.json"), ("boundaries", "boundaries.jsonl"))}
    require(all(pin == report["exact_artifact_sha256"][key] for key, (_, pin) in sealed.items()),
            "Sealed capture differs from the published audit binding")
    plan, index, bounds = json.loads(sealed["plan"][0]), json.loads(sealed["capture_index"][0]), audit.jsonl(sealed["boundaries"][0])
    workload, = plan["workloads"]
    name, purpose = workload["id"], plan["purpose"]
    require(report["schema"] == audit.SCHEMA and (name, purpose) in {("b19", "nominal"), ("b06", "nominal"), ("b19", "constrained")}
            and report["workload"] == name and report["purpose"] == purpose and report["eligible_timing_claim"] is False
            and report["clock_id"] == index["clock_id"] and report["campaign_completed"] is index["completed"],
            "Audit scope, completion or eligibility differs from the sealed capture")
    schedule = audit.expected_attempts(workload, purpose)
    audit.validate_index(index, schedule, sealed["plan"][1], purpose, bounds)
    begin, finish, _ = audit.validate_boundaries(bounds, index["clock_id"], purpose, name)
    start_ns, end_ns = begin["at_ns"], finish["at_ns"]
    clock_link = disk_clock_link(disk, disk_header, begin, finish)
    matched_disk = disk if clock_link["usable_temporal_join"] else None
    reported_attempts = report["attempts"]
    require([row["id"] for row in reported_attempts] == [slot["id"] for slot in schedule], "Audited attempt order differs")
    by_id = {row["id"]: row for row in index["attempts"]}
    attempts, warnings_by_id, roles = [], {}, {}
    for slot, published in zip(schedule, reported_attempts):
        key = slot["id"]
        current, warn, direct_roles = read_attempt(root, slot, by_id.get(key), published, details.get(key), bounds, matched_disk)
        attempts.append(current)
        warnings_by_id[key], roles[key] = warn, direct_roles
    if matched_disk is not None:
        sampled_public_deltas(matched_disk, attempts, reported_attempts)
    indexed = {row["id"]: row for row in attempts}
    pairs = [pair_summary(row, indexed, warnings_by_id, roles) for row in report["pairs"]]
    logs = {}
    for side in ("d", "r"):
        pin = report["server_log_sha256"].get(side)
        if pin is not None:
            raw, actual = audit.stable_file(root, f"{name}/server-{side}/server.log")
            require(actual == pin, "Sealed server log differs from its audited digest")
            logs[f"server_{side}"] = (raw, pin)
    documents = {key: {"sha256": pin, "exact_bytes": len(raw)} for key, (raw, pin) in (sealed | logs).items()}
    return dict(schema=SCHEMA, workload=name, purpose=purpose, audited_campaign_completed=index["completed"],
                observed_pairs=sum(pair["completed_client_pair"] for pair in pairs),
                observed_warm_pairs=report["observed_warm_pairs"], source_usable_warm_pairs=report["usable_warm_pairs"],
                eligible_timing_claim=False, m8_independent_review_required=True,
                original_sha256=dict(audit_report=report_sha, audit_details_file=digest(details_raw),
                                     audit_details_decoded=digest(details_uncompressed), disk_stream=disk_sha),
                exact_private_campaign_files=documents,
                exact_private_attributed_bytes=sum(entry["exact_bytes"] for entry in documents.values()) +
                                               sum(attempt["exact_private_bytes"] for attempt in attempts),
                disk=dict(stream_complete=disk_complete, registered_cadence_s=disk_header["interval_ns"] / NS,
                          clock_consistency=clock_link,
                          during_campaign=disk_window(matched_disk, start_ns, end_ns) if matched_disk is not None else None,
                          whole_stream=disk_window(disk, disk_header["monotonic_origin_ns"],
                                                   disk[-1]["finished_monotonic_ns"] if disk else disk_header["monotonic_origin_ns"])),
                attempts=attempts, pairs=pairs)


def evidence_reader(base, revision, git):
    if revision is None:
        directory = Path(base)
        return lambda name: (directory / name).read_bytes()
    path = PurePosixPath(base)
    require(not path.is_absolute() and ".." not in path.parts and re.fullmatch(r"[0-9a-f]{7,40}", revision),
            "Git evidence requires a relative directory and pinned commit")
    return lambda name: subprocess.check_output([git, "show", f"{revision}:{path / name}"], cwd=HERE.parents[4],
                                                stderr=subprocess.DEVNULL, timeout=30)


class ControlledParser(argparse.ArgumentParser):
    def error(self, _message):
        self.exit(2, "Invalid command arguments. See --help.\n")


def main():
    parser = ControlledParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="Sealed private capture directory")
    parser.add_argument("--evidence", required=True, help="Audit report, details and disk directory")
    parser.add_argument("--commit", help="Read the evidence directory as Git blobs at this commit")
    parser.add_argument("--git", default="git")
    parser.add_argument("--report-sha256", required=True)
    parser.add_argument("--disk-sha256", required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        read = evidence_reader(args.evidence, args.commit, args.git)
        result = attribute(args.capture, read("report.json"), read("details.jsonl.gz"), read("disk.jsonl.gz"),
                           report_sha=args.report_sha256, disk_sha=args.disk_sha256)
        formatted = json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"
        if args.output is None:
            sys.stdout.write(formatted)
        else:
            with args.output.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(formatted)
    except (*audit.INVALID, OverflowError, subprocess.SubprocessError) as error:
        # Filesystem and JSON errors may contain the operator's paths or source text.
        sys.stderr.write(f"Attribution failed ({type(error).__name__}). Check reviewed bindings and capture completeness.\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
