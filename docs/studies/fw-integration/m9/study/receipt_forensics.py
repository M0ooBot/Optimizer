"""Explain the retained corrected B19 MCP/API differences without changing their strict comparison."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import re
import sys


sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare_saved as comparison
from evidence import git_bytes


transport = comparison.transport
require = transport.require
SCHEMA = "fw-m9-corrected-b19-receipt-forensics-v1"
CORRECTED = transport.CORRECTED_SERVICE
WORKER_SOURCE = "a78b47fbd62a3b83396267892227eb41eb526409"
FLOW_WORKER = "81baaa552947b28ef28917190967eff3c4000c7bddc31f5939ef8ff15765af75"
SOURCES = {
    "avl_ids": (CORRECTED, "src/planeopt/fw_successor_runtime.py",
                "166f3794e1a95c14c07e4106cf4ea5ad9429a004c0a61257f4fb945c6f742895"),
    "flow5_ids_and_log": (CORRECTED, "src/planeopt/fw_successor_flow.py",
                          "13fbb2ca7e6e39f9c5e4a759f1115cb73c0feed749e1432ddf18ec8327824d63"),
    "vsm_worker_wrapper": (CORRECTED, "src/planeopt/fw_successor_runtime_worker.py",
                           "bed5016f49b9bd58a1032c503d599c0c8f4b0d4b644735e46d1bedf85fa45b73"),
    "vsm_solver_timers": (CORRECTED, "src/planeopt/fw_successor_vsm.py",
                          "83a52ef62bec2f22bb0760fbad2dbb61b760a5474ecc3112e013afb0021fd872"),
    "flow5_worker_timers": (WORKER_SOURCE, "tools/fw_study_2/flow/worker.cpp",
                            "de436078b50e119d6239111cb764d687fb58ab72bd32e86f01e78ba534f9fa69"),
    "flow5_build_provenance": (CORRECTED, "docs/studies/fw-integration/m4/flow5/provenance.json",
                               "d18dd7c6cd7211a2d2de5e4396152b7c2e9d38143cc004d605f63227f2f6ecbb"),
}
FLOW_SECONDS = {"input_seconds", "xfoil_seconds", "mesh_seconds", "solve_seconds", "export_seconds", "wall_seconds"}
VSM_STAGES = {"preparation", "polar_preparation", "sweep", "total"}
LOG_SECONDS = re.compile(
    rb" *(?P<stage>Connecting triangular panels|Making the unit RHS vectors|Making the influence matrix|"
    rb"Adding the wake's contribution|LAPACK - LU factorization|Back-substituting RHS)"
    rb"\.\.\. +done in (?P<seconds>[0-9]+\.[0-9]{3}) s(?:\r?\n)?\Z"
)
MISSING = object()


def source_proof(git):
    raw = {label: git_bytes(git, path, sha, commit=commit) for label, (commit, path, sha) in SOURCES.items()}
    deployment = json.loads(raw["flow5_build_provenance"])
    require(deployment["worker_sha256"] == FLOW_WORKER and deployment["study2_source_commit"] == WORKER_SOURCE,
            "Flow5 worker source does not match the recorded build provenance")
    require(all(f'summary["{name}"] = elapsed(start);'.encode() in raw["flow5_worker_timers"] for name in FLOW_SECONDS)
            and b"std::chrono::steady_clock" in raw["flow5_worker_timers"], "Unexpected source for Flow5 timing fields")
    return {label: dict(commit=commit, path=path, sha256=sha) for label, (commit, path, sha) in SOURCES.items()}


def differences(left, right, path=()):
    if isinstance(left, dict) and isinstance(right, dict):
        for key in sorted(left.keys() | right.keys()):
            yield from differences(left.get(key, MISSING), right.get(key, MISSING), (*path, key))
    elif isinstance(left, list) and isinstance(right, list) and len(left) == len(right):
        for index, (first, second) in enumerate(zip(left, right)):
            yield from differences(first, second, (*path, index))
    elif left is MISSING or right is MISSING or transport.canonical(left) != transport.canonical(right):
        yield path, left, right


def pointer(path):
    return "/" + "/".join(str(part).replace("~", "~0").replace("/", "~1") for part in path)


def scalar(value):
    if value is MISSING:
        return {"present": False}
    if isinstance(value, str) and not re.search(r"(?<![A-Za-z0-9_])(?:/(?!/)|[A-Za-z]:[\\/]|\\\\)", value):
        return value
    if value is None or type(value) in (int, float, bool):
        return value
    return {"value_sha256": comparison.object_sha(value)}


def timed_number(value):
    return type(value) in (int, float) and isfinite(value) and value >= 0


def events_of(frames):
    return [frame["event"] for frame in frames if frame["record"] == "event"]


def native_sources(run, frames):
    starts, returned, accounted, aliases = {}, {}, {}, {}
    per_case = Counter()
    saved = run["saved"]
    for event in events_of(frames):
        kind, case = event["event"], event.get("case_id")
        if kind == "native_started":
            method = event["method"]
            sig = dict(method=method, owning_case=case, work_id=event["work_id"])
            if method == "avl":
                per_case[case] += 1
                ordinal = str(event["operating_point"])
                files = saved["evidence_index"][case]["attempts"][ordinal]["native"]
                require(event["attempt_id"] == f"avl:{event['pid']}:{event['start_ticks']}"
                        and event["work_id"] == case and event["command_sha256"] == files["commands.txt"]
                        and event["lattice_sha256"] == files["airplane.avl"], "AVL identity does not bind the saved attempt")
                sig.update(case_attempt=per_case[case], command_sha256=files["commands.txt"],
                           lattice_sha256=files["airplane.avl"], native_files_sha256=comparison.object_sha(files))
            elif method == "flow5":
                _, phase, role = event["work_id"].split(".")
                require(phase in {"climb", "cruise"} and role in {"bracket", "direct"} and case == f"flow5.{phase}"
                        and event["attempt_id"] == f"flow5:{phase}:{role}:{event['pid']}"
                        and event["source_case_id"] == saved["flow5"]["comparisons"][phase]["case_id"],
                        "Flow5 identity does not bind the saved phase and selected case")
                sig.update(phase=phase, role=role, selected_case=event["source_case_id"])
            else:
                raise ValueError("Unexpected native method in corrected B19 receipt")
            starts[event["attempt_id"]] = event, sig
        elif kind == "native_finished":
            start, sig = starts[event["attempt_id"]]
            if event["status"] == "returned":
                require(all(event[key] == start[key] for key in ("method", "pid", "case_id", "work_id"))
                        and event["sequence"] > start["sequence"]
                        and event["occurred_elapsed_s"] >= start["occurred_elapsed_s"], "Native completion lacks its start")
                completed = event["operating_points_completed"] if start["method"] == "flow5" else int(event["point_returned"])
                attempted = start.get("operating_points", 1)
                require(completed == attempted, "Returned native comparison did not complete its bound points")
                sig.update(attempted_points=attempted, completed_points=completed, status=event["status"])
                proof = dict(attempt_id=event["attempt_id"], start_sequence=start["sequence"],
                             finish_sequence=event["sequence"], worker_operating_point=start.get("operating_point"),
                             started_elapsed_s=start["occurred_elapsed_s"], returned_elapsed_s=event["occurred_elapsed_s"])
                returned[event["attempt_id"]] = dict(signature=sig, receipt=proof)
        elif kind == "native_reused":
            aliases[case] = event
        elif kind == "case_accounted":
            accounted[case] = event
    return returned, accounted, aliases


def verify_source_link(case, index, label, sources):
    returned, accounted, aliases = sources
    event = accounted.get(case)
    work = returned.get(label)
    if work is None or event is None or index >= len(event["source_ids"]) or event["source_ids"][index] != label:
        return None
    receipt, sig = work["receipt"], work["signature"]
    if receipt["finish_sequence"] >= event["sequence"]:
        return None
    alias = aliases.get(case)
    if case != sig["owning_case"] and (alias is None or alias["source_id"] != label
            or alias["source_case_id"] != sig["owning_case"] or alias["work_id"] != sig["work_id"]
            or not receipt["finish_sequence"] < alias["sequence"] < event["sequence"]):
        return None
    return dict(signature=sig, receipt=receipt | {"case_accounted_sequence": event["sequence"],
                                                 "reuse_sequence": alias["sequence"] if alias else None})


def explain_cases(runs, source_ledgers):
    left, right = ({row["case_id"]: row for row in run["wire"]["cases"]} for run in runs)
    explained, other = [], []
    for change, first, second in differences(left, right):
        case = change[0]
        if len(change) == 3 and change[1] == "source_ids" and isinstance(change[2], int):
            source_index = change[2]
            pre, post = (verify_source_link(case, source_index, label, ledger)
                         for label, ledger in zip((first, second), source_ledgers))
            if pre is not None and post is not None and pre["signature"] == post["signature"]:
                explained.append(dict(path=pointer(change), case_id=case, source_index=source_index,
                                      same_returned_work=pre["signature"], mcp=pre["receipt"], api=post["receipt"]))
                continue
        other.append(dict(path=pointer(change), mcp=scalar(first), api=scalar(second)))
    return explained, other


def vsm_changes(runs):
    values, proofs = [], []
    for run in runs:
        blob = run["saved"]["vsm"]["blob"]
        value = comparison.read_object(run, blob)
        scheduler_sha = run["proof"]["scheduler_sha256"]
        raw = comparison.raw_file(run["route"], "scheduler.json", scheduler_sha)
        events = json.loads(raw)["events"]["native_and_observations"]
        progress = [row for row in events if row["event"] == "vsm_progress" and row["case_id"] == "low-speed.vsm"]
        settled, = [row for row in events if row["event"] == "case_accounted" and row["case_id"] == "low-speed.vsm"]
        begin, end = value["started"], value["finished"]
        stages = value["timing_s"]
        require(len(progress) > 0 and [row["count"] for row in progress] == list(range(1, value["counts"]["native_calls"] + 1))
                and begin <= min(row["at"] for row in progress) <= max(row["at"] for row in progress) <= end <= settled["at"]
                and all(timed_number(stages[key]) for key in VSM_STAGES)
                and stages["polar_preparation"] <= stages["preparation"]
                and stages["preparation"] + stages["sweep"] == stages["total"] <= end - begin
                and all(timed_number(sample["wall_seconds"]) and sample["wall_seconds"] <= stages["sweep"]
                        for sample in value["samples"]), "VSM timing fields are not bound to the saved worker clock or stages")
        values.append(value)
        proofs.append(dict(vsm_blob_sha256=blob, scheduler_sha256=scheduler_sha, saved_progress_count=len(progress),
                           first_progress_monotonic_s=min(row["at"] for row in progress),
                           last_progress_monotonic_s=max(row["at"] for row in progress),
                           case_accounted_monotonic_s=settled["at"]))
    explained, other = [], []
    for change, first, second in differences(*values):
        field = dict(path=pointer(change), mcp=scalar(first), api=scalar(second))
        if change in {("started",), ("finished",)}:
            explained.append(field | {"clock": "M7 worker wrapper perf_counter seconds"})
        elif len(change) == 2 and change[0] == "timing_s" and change[1] in VSM_STAGES:
            explained.append(field | {"clock": "VSM internal perf_counter duration seconds"})
        elif len(change) == 3 and change[0] == "samples" and change[2] == "wall_seconds":
            samples = [value["samples"][change[1]] for value in values]
            if (samples[0]["id"], samples[0]["alpha_deg"]) == (samples[1]["id"], samples[1]["alpha_deg"]):
                explained.append(field | {"clock": "VSM individual angle perf_counter duration seconds",
                                          "sample_id": samples[0]["id"], "alpha_deg": samples[0]["alpha_deg"]})
                continue
            other.append(field)
        else:
            other.append(field)
    return dict(explained=explained, other_differences=other, proof=proofs)


def flow5_changes(runs, source_ledgers, changed_files):
    explanations, unresolved = [], []
    for changed in changed_files:
        phase, local = changed["artifact"]
        role, _, filename = local.partition("/")
        if phase not in {"climb", "cruise"} or role not in {"bracket", "direct"} or filename not in {"worker.json", "worker.log"}:
            unresolved.append(changed)
            continue
        bound, clocks, raw_logs = [], [], []
        for run, ledger, expected in zip(runs, source_ledgers, (changed["mcp_sha256"], changed["api_sha256"])):
            saved = run["saved"]["flow5"]
            artifacts = saved["comparisons"][phase]["artifacts"]
            require(saved["worker_sha256"] == FLOW_WORKER and artifacts[local] == expected,
                    "Flow5 bytes differ from the saved diagnostic artifact binding")
            folder = f"flow5/{phase}/{role}"
            timing = json.loads(comparison.raw_file(run["route"], f"{folder}/worker.json", artifacts[f"{role}/worker.json"]))
            work, = [item for item in ledger[0].values() if item["signature"]["work_id"] == f"flow5.{phase}.{role}"]
            elapsed = work["receipt"]["returned_elapsed_s"] - work["receipt"]["started_elapsed_s"]
            require(all(timed_number(timing[key]) for key in FLOW_SECONDS)
                    and sum(timing[key] for key in FLOW_SECONDS - {"wall_seconds"}) <= timing["wall_seconds"] <= elapsed,
                    "Flow5 timer is outside its returned process interval")
            clocks.append(timing)
            bound.append(work)
            if filename == "worker.log":
                raw_logs.append(comparison.raw_file(run["route"], f"{folder}/worker.log", expected))
        detail = changed | {"mcp_native": bound[0], "api_native": bound[1], "timing_differences": [], "other_differences": []}
        if bound[0]["signature"] != bound[1]["signature"]:
            unresolved.append(changed | {"reason": "worker_phase_or_native_point_binding_changed"})
            continue
        if filename == "worker.json":
            for path, first, second in differences(*clocks):
                field = dict(path=pointer(path), mcp=scalar(first), api=scalar(second))
                bucket = "timing_differences" if len(path) == 1 and path[0] in FLOW_SECONDS else "other_differences"
                detail[bucket].append(field)
        else:
            explain_log(raw_logs, clocks, detail)
        explanations.append(detail)
    return dict(files=explanations, unexplained_files=unresolved)


def explain_log(raw, clocks, detail):
    first, second = (value.splitlines(keepends=True) for value in raw)
    if len(first) != len(second):
        detail["other_differences"].append({"different_log_line_counts": [len(first), len(second)]})
        return
    for line, (before, after) in enumerate(zip(first, second), 1):
        if before == after:
            continue
        parsed = [LOG_SECONDS.fullmatch(value) for value in (before, after)]
        if all(parsed):
            a, b = parsed
            start_a, stop_a = a.span("seconds")
            start_b, stop_b = b.span("seconds")
            stage = a.group("stage").decode("ascii")
            timer = "mesh_seconds" if stage == "Connecting triangular panels" else "solve_seconds"
            if (before[:start_a], before[stop_a:]) == (after[:start_b], after[stop_b:]) and all(
                    float(entry.group("seconds")) <= values[timer] for entry, values in zip(parsed, clocks)):
                detail["timing_differences"].append(dict(line=line, stage=stage,
                                                         mcp_seconds=a.group("seconds").decode("ascii"),
                                                         api_seconds=b.group("seconds").decode("ascii")))
                continue
        detail["other_differences"].append(dict(line=line, mcp_sha256=sha256(before).hexdigest(),
                                                api_sha256=sha256(after).hexdigest()))


def receipt_clock(frames):
    submit = frames[0]["at_ns"]
    end = frames[-1]["at_ns"]
    commits = [row for row in frames if row["record"] == "event" and row["event"]["event"] == "committed"]
    commit, = commits
    require(submit <= commit["at_ns"] <= end, "Committed progress is outside its client receipt interval")
    return dict(submission_ns=submit, committed_progress_ns=commit["at_ns"], response_ns=end,
                server_commit_elapsed_s=commit["event"]["elapsed_s"],
                response_from_submission_ns=end - submit, response_after_committed_progress_ns=end - commit["at_ns"])


def run(args, initial, initial_sha):
    operator = initial["mcp"]
    api = initial["api"]
    p = transport.load_plan(args.pilot_plan, operator["plan_sha256"], pilot_only=True)
    comparison.verify_deployment(p[2], p[1]["arms"]["baseline"])
    mcp_bytes, mcp_frames = comparison.pilot_capture(args.pilot_attempt, operator["attempt_sha256"])
    api_bytes, api_frames = comparison.ordinary_capture(args.ordinary_capture, api["plan_sha256"], api["audit_sha256"])
    q = transport.load_plan(args.ordinary_capture / "private" / "operator-plan.json", api["plan_sha256"], pilot_only=True)
    require(p[1]["arms"] == q[1]["arms"] and initial["status"] == "differences_found", "Different corrected deployment or original disposition")
    runs = [comparison.verify_receipt(raw, frames, plan) for raw, frames, plan in
            ((mcp_bytes, mcp_frames, p), (api_bytes, api_frames, q))]
    replayed = comparison.analyze(*(comparison.manifest(arm) for arm in runs))
    require(all(replayed[key] == initial[key] for key in ("status", "normalized_sha256", "changed_groups", "changed_cases",
                                                         "changed_native_artifacts")),
            "The original strict comparison did not reproduce")
    attest = source_proof(args.git)
    ledgers = [native_sources(arm, frames) for arm, frames in zip(runs, (mcp_frames, api_frames))]
    passed, cases_open = explain_cases(runs, ledgers)
    vsm = vsm_changes(runs)
    flow = flow5_changes(runs, ledgers, initial["changed_native_artifacts"]["flow5"])
    unclassified_groups = {key: val for key, val in initial["changed_groups"].items() if key != "vsm"}
    unclassified_cases = {case: {key: val for key, val in channels.items() if key != "public"}
                          for case, channels in initial["changed_cases"].items() if set(channels) - {"public"}}
    explained_cases = {row["case_id"] for row in passed}
    remaining_case_ids = sorted(initial["changed_cases"].keys() - explained_cases)
    other_avl = initial["changed_native_artifacts"]["avl"]
    unresolved = dict(groups=unclassified_groups, case_channels=unclassified_cases, case_fields=cases_open,
                      case_ids_without_an_explained_field=remaining_case_ids, avl_artifacts=other_avl,
                      vsm_fields=vsm["other_differences"], flow5_files=flow["unexplained_files"],
                      flow5_fields_and_lines={f"{row['artifact'][0]}/{row['artifact'][1]}": row["other_differences"]
                                             for row in flow["files"] if row["other_differences"]})
    return dict(schema=SCHEMA, status="unresolved_differences" if any(unresolved.values()) else "explained_original_differences",
                initial_report_sha256=initial_sha, original_status=initial["status"], original_report_reproduced=True,
                eligible_timing_claim=False, corrected_source_proof=attest,
                cases_with_explained_process_ids=len(explained_cases), replaced_source_ids=passed,
                vsm=vsm, flow5=flow, unresolved=unresolved,
                client_clock=dict(mcp=receipt_clock(mcp_frames), api=receipt_clock(api_frames)),
                unverified=["independent solver validation", "independent re-timing of Flow5 library log messages",
                            "Flow5 kernel start ticks outside the retained receipt", "causal timing attribution"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("initial_report", type=Path)
    parser.add_argument("--initial-report-sha256", required=True)
    parser.add_argument("--pilot-attempt", type=Path, required=True)
    parser.add_argument("--pilot-plan", type=Path, required=True)
    parser.add_argument("--ordinary-capture", type=Path, required=True)
    parser.add_argument("--git", default="git")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        if args.output is not None:
            target = args.output.resolve()
            require(not target.exists() and all(not target.is_relative_to(path.resolve())
                                                 for path in (args.pilot_attempt, args.ordinary_capture)),
                    "Use a fresh supplemental output outside the original captures")
        raw = args.initial_report.read_bytes()
        pin = sha256(raw).hexdigest()
        require(pin == args.initial_report_sha256, "Strict original comparison digest differs")
        result = run(args, json.loads(raw), pin)
    except comparison.ISSUES as error:
        result = dict(schema=SCHEMA, status="unverified", initial_report_sha256=args.initial_report_sha256,
                      issue=str(error) if not re.search(r"[/\\]", str(error)) else type(error).__name__,
                      eligible_timing_claim=False)
    report = json.dumps(result, sort_keys=True, indent=2, allow_nan=False).encode() + b"\n"
    if args.output is None:
        sys.stdout.buffer.write(report)
    else:
        transport.save(args.output, report)
    return int(result["status"] != "explained_original_differences")


if __name__ == "__main__":
    raise SystemExit(main())
