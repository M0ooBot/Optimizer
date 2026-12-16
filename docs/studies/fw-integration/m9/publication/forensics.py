"""Verify retained publication intervals and explain strict fact differences offline."""

import argparse
from base64 import b64decode
from binascii import Error as Base64Error
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
from subprocess import SubprocessError
import sys


HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "study")]
import api_driver as driver  # noqa: E402
import receipt_forensics as source  # noqa: E402
import study_sink as strict  # noqa: E402
from compare_saved import raw_file  # noqa: E402


SCHEMA = "fw-m9-publication-forensic-replay-v1"
NS = 10**9
ERRORS = (OSError, ValueError, KeyError, TypeError, IndexError, StopIteration, SubprocessError, Base64Error)


def decoded(record, expected=None):
    raw = b64decode(record["data"], validate=True)
    value = sha256(raw).hexdigest()
    strict.require(record["encoding"] == "base64" and type(record["length"]) is int and record["length"] == len(raw)
                   and record["sha256"] == value and (expected is None or value == expected),
                   "Supplemental byte length or SHA-256 differs from the original binding")
    return raw


def read_control(path, mode, plan_sha, audit_sha):
    outcome, deployment = driver.verified_control(path, mode, plan_sha, audit_sha)
    root = path.resolve(strict=True)
    audit = json.loads(raw_file(root, "audit.json", audit_sha))
    private = root / "private"
    digests = audit["private_artifact_sha256"]
    frames = [json.loads(line) for line in raw_file(private, "capture.jsonl", digests["capture.jsonl"]).splitlines()]
    result = json.loads(raw_file(private, "response.json", digests["response.json"])) if mode == driver.FULL else None
    interval = verify_interval(mode, outcome, audit, frames, result)
    return dict(outcome=outcome, deployment=deployment, interval=interval, frames=frames, result=result,
                pins=dict(plan_sha256=plan_sha, audit_sha256=audit_sha,
                          control_sha256=digests["publication-control.json"]))


def verify_interval(mode, outcome, audit, frames, result):
    header, terminal = frames[0], frames[-1]
    start_ns, finish_ns = header["at_ns"], terminal["at_ns"]
    interval_ns = outcome["publication_or_check_ns"]
    strict.require(header["clock"] == "monotonic_ns" and header["clock_id"]
                   and type(start_ns) is int and type(finish_ns) is int and finish_ns > start_ns >= 0
                   and type(header["child_ready_ns"]) is int and 0 <= header["child_ready_ns"] <= start_ns
                   and terminal["record"] == "publication_control"
                   and type(interval_ns) is int and 0 < interval_ns <= finish_ns - start_ns
                   and type(audit["publication_or_check_ns"]) is int and audit["publication_or_check_ns"] == interval_ns
                   and audit["facts_sha256"] == outcome["facts_sha256"] and audit["status"] == outcome["status"],
                   "Retained interval differs from its sealed audit or lies outside the client receipt window")
    limits = dict(mode=mode, recorded_interval_ns=interval_ns, enclosing_client_window_ns=finish_ns - start_ns,
                  absolute_hook_endpoints_retained=False)
    if mode == driver.FULL:
        event, = [frame for frame in frames if frame["record"] == "event" and frame["event"]["event"] == "committed"]
        response, = [frame for frame in frames if frame["record"] == "response"]
        receipt = result["timing"]
        staging, before, commit = (receipt[key] for key in ("evidence_staging_s", "elapsed_s", "committed_receipt_s"))
        strict.require(all(source.timed_number(value) for value in (staging, before, commit))
                       and event["event"]["elapsed_s"] == commit and 0 <= before <= commit
                       and staging <= interval_ns / NS <= commit - before
                       and start_ns <= event["at_ns"] <= response["at_ns"] <= finish_ns
                       and interval_ns <= event["at_ns"] - start_ns
                       and audit["structured_receipt_s"] == (response["at_ns"] - start_ns) / NS
                       and audit["committed_event_s"] == (event["at_ns"] - start_ns) / NS,
                       "Full saver interval disagrees with the retained stage or commit clock")
        limits.update(evidence_staging_s=staging, service_pre_saver_to_commit_upper_ns=ceil((commit - before) * NS),
                      submission_to_committed_receipt_ns=event["at_ns"] - start_ns)
    else:
        strict.require(result is None and audit["structured_receipt_s"] is None and outcome["committed_receipt"] is None,
                       "Sink claims an ordinary result or committed receipt")
    return limits


def verify_forensics(control):
    outcome = control["outcome"]
    facts, supplement = outcome["facts"], outcome.get("forensics")
    strict.require(supplement is not None and supplement["schema"] == "fw-m9-publication-forensics-v1",
                   "No supplemental private publication evidence was retained")
    workers = {}
    for phase, entries in supplement.get("flow5_worker_files", {}).items():
        strict.require(phase in facts["flow5_files"], "Supplemental worker files name an unbound Flow5 phase")
        for local, item in entries.items():
            strict.require(Path(local).name in strict.FLOW_WORKER_FILES, "Unexpected supplemental Flow5 artifact")
            workers[phase, local] = decoded(item, facts["flow5_files"][phase][local])

    vsm_record = supplement.get("vsm")
    vsm = json.loads(decoded(vsm_record)) if vsm_record is not None else None
    vsm_bound = vsm is not None and sha256(strict.canonical(strict.physical(vsm, {}))).hexdigest() == facts["vsm_sha256"]
    if control["result"] is not None and vsm is not None:
        saved_blob = (control["result"].get("vsm") or {}).get("blob")
        strict.require(saved_blob is None or vsm_record["sha256"] == saved_blob,
                       "Supplemental VSM bytes differ from the full publication's original saved object")
    lineage = supplement.get("flow5_source_lineage", {})
    events = supplement.get("native_source_events", [])
    cases = supplement.get("case_source_ids", {})
    expected_workers = {(phase, key) for phase, files in facts["flow5_files"].items() for key in files
                        if Path(key).name in strict.FLOW_WORKER_FILES}
    missing_workers = sorted(expected_workers - workers.keys())
    incomplete = [row.get("channel", "unspecified") for row in supplement["issues"]]
    if missing_workers:
        incomplete.append("missing_expected_worker_files")
    if vsm is None and facts["vsm_sha256"] != sha256(strict.canonical(None)).hexdigest():
        incomplete.append("missing_vsm_bytes")
    if cases:
        accounted = {row["event"]["case_id"]: row["event"]["source_ids"] for row in control["frames"]
                     if row["record"] == "event" and row["event"]["event"] == "case_accounted"}
        strict.require(cases == accounted, "Supplemental case source IDs differ from the retained client receipts")
    elif facts["cases"]:
        incomplete.append("missing_public_case_sources")
    case_facts = {row["case_id"]: row for row in facts["cases"]}
    for item in lineage.values():
        key = item["source_case_id"]
        strict.require(case_facts[item["selected"]["case_id"]]["source_case"] == key,
                       "Selected diagnostic source differs from the original case facts")
        attempts = item["native_attempts"]
        strict.require([part["native_sha256"] for part in attempts] == [part["files"] for part in facts["native"][key]],
                       "Selected diagnostic producer lacks its exact original AVL files")
        by_ordinal = {part["worker_attempt_ordinal"]: part["native_sha256"] for part in attempts}
        starts = [event for event in events if event["event"] == "native_started"
                  and event["method"] == "avl" and event["case_id"] == key]
        strict.require(len(starts) == len(by_ordinal) and all(
                       by_ordinal[str(event["operating_point"])]["commands.txt"] == event["command_sha256"]
                       and by_ordinal[str(event["operating_point"])]["airplane.avl"] == event["lattice_sha256"]
                       for event in starts), "Selected diagnostic producer lacks bound original AVL starts")
    return dict(workers=workers, vsm=vsm, vsm_bound=vsm_bound, lineage=lineage, events=events, cases=cases,
                incomplete_channels=incomplete, missing_worker_files=missing_workers)


def vsm_window(value, events):
    progress = [row for row in events if row["event"] == "vsm_progress" and row["case_id"] == "low-speed.vsm"]
    stages = value["timing_s"]
    begin, end = value["started"], value["finished"]
    strict.require(progress and [row["count"] for row in progress] == list(range(1, value["counts"]["native_calls"] + 1))
                   and begin <= min(row["at"] for row in progress) <= max(row["at"] for row in progress) <= end
                   and all(source.timed_number(stages[key]) for key in source.VSM_STAGES)
                   and stages["polar_preparation"] <= stages["preparation"]
                   and stages["preparation"] + stages["sweep"] == stages["total"] <= end - begin
                   and all(source.timed_number(row["wall_seconds"]) and row["wall_seconds"] <= stages["sweep"]
                           for row in value["samples"]), "VSM supplemental clocks do not match the retained worker window")
    return len(progress)


def compare_vsm(left, right):
    if not left["vsm_bound"] or not right["vsm_bound"]:
        return dict(status="unverified_normalized_binding", timings=[], other=[])
    values = (left["vsm"], right["vsm"])
    counts = [vsm_window(evidence["vsm"], evidence["events"]) for evidence in (left, right)]
    timing, other = [], []
    for path, first, second in source.differences(*values):
        row = dict(pointer=source.pointer(path), full=source.scalar(first), sink=source.scalar(second))
        if path in {("started",), ("finished",)} or len(path) == 2 and path[0] == "timing_s" and path[1] in source.VSM_STAGES:
            timing.append(row)
        elif len(path) == 3 and path[0] == "samples" and path[2] == "wall_seconds":
            samples = [value["samples"][path[1]] for value in values]
            if (samples[0]["id"], samples[0]["alpha_deg"]) == (samples[1]["id"], samples[1]["alpha_deg"]):
                timing.append(row)
            else:
                other.append(row)
        else:
            other.append(row)
    return dict(status="timings_only" if not other else "contains_unexplained_fields", timings=timing, other=other,
                checked_vsm_progress_counts=counts)


def flow_clock(evidence, phase, role):
    lineage = evidence["lineage"][phase]
    selected, binding = lineage["selected"], lineage["comparison_binding"]
    strict.require((binding["case_id"], binding["state_id"], binding["state_sha256"]) ==
                   (selected["case_id"], selected["state_id"], lineage["observation_hashes"]["full"]),
                   "Supplemental Flow5 selection differs from its original state binding")
    work = f"flow5.{phase}.{role}"
    events = [row for row in evidence["events"] if row.get("work_id") == work]
    start, finish = events
    fields = ("attempt_id", "source_case_id", "pid", "operating_points", "work_id", "method", "case_id")
    strict.require(start["event"] == "native_started" and finish["event"] == "native_finished"
                   and all(start[key] == finish[key] for key in fields) and start["method"] == "flow5"
                   and start["attempt_id"] == f"flow5:{phase}:{role}:{start['pid']}"
                   and start["case_id"] == f"flow5.{phase}" and start["source_case_id"] == selected["case_id"]
                   and finish["status"] == "returned" and finish["operating_points_completed"] == start["operating_points"],
                   "Flow5 timing payload does not bind its returned native process")
    value = json.loads(evidence["workers"][phase, f"{role}/worker.json"])
    strict.require(all(source.timed_number(value[key]) for key in source.FLOW_SECONDS)
                   and sum(value[key] for key in source.FLOW_SECONDS - {"wall_seconds"}) <= value["wall_seconds"]
                   <= finish["at"] - start["at"], "Flow5 worker clock is outside its returned process window")
    comparable_binding = sha256(strict.canonical(strict.physical(binding, {binding["state_sha256"]: "@SELECTED@"}))).hexdigest()
    return value, (start["operating_points"], selected["case_id"], comparable_binding)


def compare_flow_file(phase, name, left, right):
    role, _, filename = name.partition("/")
    if (phase not in {"climb", "cruise"} or role not in {"bracket", "direct"} or filename not in strict.FLOW_WORKER_FILES
            or (phase, name) not in left["workers"] or (phase, name) not in right["workers"]):
        return dict(status="unexplained_artifact")
    first, first_source = flow_clock(left, phase, role)
    second, second_source = flow_clock(right, phase, role)
    if first_source != second_source:
        return dict(status="changed_native_source_binding")
    if filename == "worker.log":
        detail = dict(timing_differences=[], other_differences=[])
        source.explain_log([left["workers"][phase, name], right["workers"][phase, name]], (first, second), detail)
        for field, rows in detail.items():
            detail[field] = [{key.replace("mcp_", "full_").replace("api_", "sink_"): value for key, value in row.items()}
                             for row in rows]
        return dict(status="timings_only" if not detail["other_differences"] else "contains_unexplained_lines",
                    returned_process_role_and_normalized_selection_match=True, **detail)
    timing, other = [], []
    for path, a, b in source.differences(first, second):
        item = dict(pointer=source.pointer(path), full=source.scalar(a), sink=source.scalar(b))
        (timing if len(path) == 1 and path[0] in source.FLOW_SECONDS else other).append(item)
    return dict(status="timings_only" if not other and timing else "contains_unexplained_fields_or_serialization",
                timing_differences=timing, other_differences=other,
                returned_process_role_and_normalized_selection_match=True)


def classify(full, sink):
    first, second = (control["outcome"]["facts"] for control in (full, sink))
    left, right = verify_forensics(full), verify_forensics(sink)
    changed = []
    for path, a, b in source.differences(first, second):
        row = dict(pointer=source.pointer(path), full=source.scalar(a), sink=source.scalar(b))
        try:
            if path == ("vsm_sha256",):
                row["diagnostic"] = compare_vsm(left, right)
            elif len(path) == 3 and path[0] == "flow5_files":
                row["diagnostic"] = compare_flow_file(path[1], path[2], left, right)
            elif path == ("flow5_sha256",):
                row["diagnostic"] = {"status": "whole_flow5_object_not_reconstructible_from_supplement"}
            else:
                row["diagnostic"] = {"status": "unexplained_strict_fact"}
        except ERRORS as error:
            row["diagnostic"] = dict(status="unverified_supplemental_channel", error_type=type(error).__name__)
        changed.append(row)
    source_ids = sorted(key for key in left["cases"].keys() | right["cases"].keys()
                        if left["cases"].get(key) != right["cases"].get(key))
    return dict(changed_strict_facts=changed, changed_case_source_ids_outside_strict_facts=source_ids,
                incomplete_supplemental_channels=[side["incomplete_channels"] for side in (left, right)],
                missing_worker_files=[side["missing_worker_files"] for side in (left, right)])


def report(full, sink=None):
    data = dict(schema=SCHEMA, eligible_service_timing=False, full=full["pins"] | full["interval"])
    if sink is None:
        verified = verify_forensics(full)
        data.update(status="self_check_only", strict_pair_status="not_run", checked_worker_files=len(verified["workers"]),
                    vsm_normalized_binding_verified=verified["vsm_bound"],
                    incomplete_supplemental_channels=verified["incomplete_channels"],
                    missing_worker_files=verified["missing_worker_files"])
        if verified["vsm_bound"]:
            data["checked_vsm_progress_count"] = vsm_window(verified["vsm"], verified["events"])
        for phase, name in verified["workers"]:
            if name.endswith("/worker.json"):
                flow_clock(verified, phase, name.split("/")[0])
        return data
    strict.require(full["deployment"] == sink["deployment"], "Publication controls use different physical inputs")
    data["sink"] = sink["pins"] | sink["interval"]
    try:
        result = strict.compare(full["outcome"], sink["outcome"])
    except ValueError as error:
        if str(error) != "Numerical work, evidence or decisions differ across the study pair":
            raise
        data.update(strict_pair_status="rejected", strict_pair_reason=str(error))
    else:
        data.update(strict_pair_status="matched", strict_result=result)
    try:
        diagnostic = classify(full, sink)
    except ERRORS as error:
        diagnostic = dict(status="unverified_supplemental_evidence", error_type=type(error).__name__,
                          issue=source.scalar(str(error)))
    return data | {"status": "paired_diagnostic", "diagnostic": diagnostic}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", type=Path, required=True)
    parser.add_argument("--full-binding", nargs=2, required=True, metavar=("PLAN_SHA", "AUDIT_SHA"))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--self-check", action="store_true")
    mode.add_argument("--sink", type=Path)
    parser.add_argument("--sink-binding", nargs=2, metavar=("PLAN_SHA", "AUDIT_SHA"))
    parser.add_argument("--git", default="git")
    args = parser.parse_args()
    if (args.sink is None) != (args.sink_binding is None):
        parser.error("Bind the sink's reviewed plan and audit digests for paired replay")
    try:
        full = read_control(args.full, driver.FULL, *args.full_binding)
        sink = read_control(args.sink, driver.SINK, *args.sink_binding) if args.sink is not None else None
        source_pins = source.source_proof(args.git)
        data = report(full, sink) | {"clock_field_source_pins": source_pins}
    except ERRORS as error:
        data = dict(schema=SCHEMA, status="unverified", eligible_service_timing=False,
                    error_type=type(error).__name__, issue=source.scalar(str(error)))
    print(json.dumps(data, indent=2, sort_keys=True, allow_nan=False))
    return int(data["status"] == "unverified")


if __name__ == "__main__":
    raise SystemExit(main())
