"""Reconcile the retained private logs from one nominal M9 B19 pilot offline."""

from argparse import ArgumentParser
from collections import Counter
from math import isfinite
from pathlib import Path
from types import SimpleNamespace
import json
import re
import sys


HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / name) for name in ("client", "resources", "transport")]
import measure  # noqa: E402
import persistent_mcp as transport  # noqa: E402
import sample  # noqa: E402


SCHEMA = "fw-m9-nominal-pilot-audit-v1"
ATTEMPT = "b19-cold-baseline"
ATTEMPT_DIR = Path("b19/cold-baseline")
FILES = {
    "operator_plan": Path("operator-plan.json"), "capture_index": Path("capture-index.json"),
    "boundaries": Path("boundaries.jsonl"), "attempt": ATTEMPT_DIR / "attempt.json",
    "request": ATTEMPT_DIR / "request.json", "preview": ATTEMPT_DIR / "preview.json",
    "capture": ATTEMPT_DIR / "capture.jsonl", "wire": ATTEMPT_DIR / "wire.jsonl",
    "result": ATTEMPT_DIR / "result.json", "server_log": Path("b19/server-baseline/server.log"),
}
BASELINE = HERE.parent / "client" / "public-m7-direct-replay.json"
SUPPORT = ("direct", "estimated", "marginal", "unresolved", "excluded", "missing")
FAILURES = (KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError, OSError)


class Mismatch(ValueError):
    pass


def require(condition, code):
    if not condition:
        raise Mismatch(code)


def hex_digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def finite_number(value):
    return type(value) in (int, float) and isfinite(value)


def rows(raw):
    require(not raw or raw.endswith(b"\n"), "truncated_jsonl")
    return measure.decode(raw)


def validate_plan(raw, expected, request, preview):
    plan = json.loads(raw)
    require(hex_digest(expected) and measure.hash_bytes(raw) == expected, "reviewed_plan_digest_mismatch")
    (workload,) = plan["workloads"]
    require(plan["schema"] == transport.PLAN_SCHEMA and plan["purpose"] == transport.PILOT_PURPOSE
            and plan["handoff"] == {"name": "DIRECT", "commit": transport.DIRECT_HANDOFF,
                                    "service_revision": transport.CORRECTED_SERVICE}
            and set(plan["arms"]) == set(workload["arms"]) == {"baseline"}
            and workload["id"] == "b19" and workload["starting_arm"] == "baseline", "wrong_pilot_plan")
    arm, slot = plan["arms"]["baseline"], workload["arms"]["baseline"]
    require(arm["method"] == transport.STOCK_METHOD and arm["stock_executable"]["sha256"] == transport.STOCK_SHA
            and arm["wheel"]["sha256"] == transport.CORRECTED_WHEEL
            and hex_digest(arm["package_model_sha256"]) and hex_digest(arm["dependency_paths"]["sha256"])
            and len(arm["flow5"]["libraries"]) == 3, "wrong_stock_deployment")
    require(measure.hash_bytes(request) == slot["request"]["sha256"] == transport.PILOT_REQUEST_SHA
            and measure.hash_bytes(preview) == slot["preview"]["sha256"], "request_or_preview_digest_mismatch")
    request, preview = json.loads(request), json.loads(preview)
    preimage = measure.plan_preimage(preview)
    limits = {"workers": 5, "cpu_slots": 8, "memory_mib": 12288, "math_threads_per_worker": 1}
    require(preimage is not None and "scheduler" not in preimage
            and preview["revision"] == request["arguments"]["candidate_revision"] == "b19"
            and preview["engine"] == transport.ENGINE and preview["configuration"]["id"] == transport.CONFIGURATION
            and all(preview["resources"].get(key) == value for key, value in limits.items())
            and {"bare neutral VSM", "flow5 thick panel comparison"} <= set(preview["methods"]["methods_used"]),
            "wrong_nominal_preview")
    return arm, workload, request, preview, limits


def validate_index(raw, expected):
    index = json.loads(raw["capture_index"])
    (attempt,) = index["attempts"]
    require(index["schema"] == "fw-m9-transport-capture-v1" and index["purpose"] == transport.PILOT_PURPOSE
            and index["plan_sha256"] == expected and index["eligible_timing_claim"] is False and index["not_run"] == []
            and attempt == json.loads(raw["attempt"]) and attempt["id"] == ATTEMPT
            and (attempt["workload"], attempt["round"], attempt["arm"]) == ("b19", "cold", "baseline"),
            "capture_index_or_attempt_mismatch")
    artifacts = {**attempt["artifacts"], "wire": attempt["wire_capture"]}
    require(set(artifacts) == {"request", "preview", "capture", "wire"} | ({"result"} if "result" in raw else set()),
            "attempt_artifact_inventory_mismatch")
    require(all(binding == {"path": FILES[name].as_posix(), "sha256": measure.hash_bytes(raw[name])}
                for name, binding in artifacts.items()), "attempt_artifact_digest_mismatch")
    return index, attempt


def validate_boundaries(raw, index, attempt, capture):
    boundaries = rows(raw)
    kinds = [row["event"] for row in boundaries]
    require(kinds[0] == "campaign_start" and kinds[-1] == "campaign_end"
            and all(type(row["at_ns"]) is int and row["at_ns"] >= 0 for row in boundaries)
            and all(a["at_ns"] <= b["at_ns"] for a, b in zip(boundaries, boundaries[1:]))
            and boundaries[0]["clock_id"] == boundaries[-1]["clock_id"] == index["clock_id"]
            and type(boundaries[0]["client_pid"]) is int and boundaries[0]["client_pid"] > 0
            and boundaries[0]["client_pid"] == boundaries[-1]["client_pid"], "boundary_clock_or_root_mismatch")
    terminal_frame = capture[-1]["record"]
    kinds_expected = {
        "response": ("server_ready", "submission", "response"),
        "transport_failed": ("server_ready", "submission", "transport_failure"),
        "dispatch_blocked": ("server_ready", "dispatch_blocked"),
    }
    sequence = kinds_expected[terminal_frame]
    if sequence[-1] == "dispatch_blocked" and "startup_failed" in kinds:
        sequence = ("startup_failed", "dispatch_blocked")
    require(type(index["cleanup_failed"]) is bool, "invalid_transport_cleanup_state")
    cleanup = "cleanup_failed" if index["cleanup_failed"] else "cleanup_end"
    require(kinds == ["campaign_start", "server_start", *sequence, "cleanup_start", cleanup, "campaign_end"],
            "unexpected_boundary_sequence")
    by_kind = {row["event"]: row for row in boundaries}
    require(all((row["workload"], row["arm"]) == ("b19", "baseline") for row in boundaries[1:-1])
            and by_kind[sequence[-1]]["at_ns"] == capture[-1]["at_ns"]
            and by_kind[sequence[-1]]["status"] == attempt["status"], "terminal_boundary_mismatch")
    for kind in (name for name in sequence if name != sequence[0]):
        require(by_kind[kind]["id"] == ATTEMPT and by_kind[kind]["round"] == "cold", "boundary_attempt_mismatch")
    if terminal_frame != "dispatch_blocked":
        require(capture[0]["clock_id"] == index["clock_id"] and capture[0]["at_ns"] == by_kind["submission"]["at_ns"]
                and attempt["started_utc_ns"] == by_kind["submission"]["utc_ns"], "submission_boundary_mismatch")
    else:
        require(len(capture) == 1 and attempt["started_utc_ns"] is None, "blocked_dispatch_claims_submission")
    return by_kind


def replay_client(raw, expected, report):
    arm, workload, request, preview, limits = validate_plan(raw["operator_plan"], expected, raw["request"], raw["preview"])
    index, attempt = validate_index(raw, expected)
    capture, wire = rows(raw["capture"]), rows(raw["wire"])
    boundaries = validate_boundaries(raw["boundaries"], index, attempt, capture)
    event_rows = [row for row in capture if row["record"] == "event"]
    require(len(event_rows) == len(wire) and all(a["at_ns"] == b["at_ns"] and a["raw_message"] == b["raw_message"]
                and json.loads(b["raw_message"]) == a["event"] for a, b in zip(event_rows, wire)), "raw_wire_mismatch")
    status = attempt["status"]
    report.update(dict(nominal_limits=limits, client=dict(status="dispatch_blocked" if "dispatch_blocked" in boundaries
                                                        else status if status in {"completed", "partial", "not_started"}
                                                        else "transport_failed", wire_events=len(wire)),
                       transport_cleanup_confirmed=index["cleanup_failed"] is False))
    require(hex_digest(preview["plan_fingerprint"]), "invalid_plan_fingerprint")
    report["nominal_plan_fingerprint"] = preview["plan_fingerprint"]
    if "dispatch_blocked" in boundaries:
        return boundaries
    require(capture[0]["kind"] == "normal" and capture[0]["delivery"] == "ordinary", "wrong_client_delivery")
    result = None
    if capture[-1]["record"] == "response":
        result = json.loads(raw["result"])
        transport.validate_response(result, preview, arm, workload)
        require(result["status"] == status and not attempt["failure"] and attempt["wire_errors"] == [],
                "structured_response_status_mismatch")
    else:
        require(status == "transport_failed" and bool(attempt["failure"]), "transport_failure_status_mismatch")
    replay = measure.attempt_report(capture, request, preview, result)
    require(result is None or replay["status"] == status, "client_terminal_status_mismatch")
    require(not replay["unsupported_native_methods"] and not replay["unsupported_native_statuses"],
            "unclassified_native_work")
    fields = ("work", "external_work_by_method", "observations_s", "target_miss_s", "commit_event_s", "final_response_s")
    report["client"].update({key: replay[key] for key in fields})
    report["client"]["evidence_exclusions"] = replay["exclusion_reasons"]
    report["client"]["server_startup_s"] = (boundaries["server_ready"]["at_ns"] - boundaries["server_start"]["at_ns"]) / 1e9
    if replay["final_response_s"] is not None and replay["commit_event_s"] is not None:
        report["client"]["response_after_commit_s"] = replay["final_response_s"] - replay["commit_event_s"]
    if result and status in {"completed", "partial"}:
        invalid_reason_fields = sum("reason_code" in row and
                                    (not isinstance(row["reason_code"], str) or not row["reason_code"])
                                    for row in result["cases"])
        report["client"]["invalid_case_reason_codes"] = invalid_reason_fields
        require(invalid_reason_fields == 0, "invalid_corrected_case_reason_code")
        support = Counter(row["support"] for row in result["cases"])
        report["client"]["support_counts"] = {key: support[key] for key in SUPPORT if support[key]}
        names = ("case_dispatched", "retraction", "native_started", "native_finished")
        report["client"]["protocol_event_counts"] = {key: sum(row["event"]["event"] == key for row in event_rows)
                                                    for key in names}
        counts = result["work"]["method_counts"]
        vsm_calls = counts.get("vsm", {}).get("native_invocations")
        require(vsm_calls is None or type(vsm_calls) is int and vsm_calls >= 0, "invalid_vsm_library_call_count")
        report["client"].update(vsm_library_calls=vsm_calls, warnings=len(result["warnings"]),
                                case_gaps=len(result["gaps"]), requirement_gaps=len(result["requirement_gaps"]))
    return boundaries


def resource_window(samples, start, end):
    summary = sample.summarize(samples, from_ns=start, to_ns=end)
    require(all(value is None or finite_number(value) for value in summary.values()), "invalid_resource_numeric_value")
    selected = [row for row in samples if start <= row["started_monotonic_ns"] and row["finished_monotonic_ns"] <= end]
    outside = sum(any(lo < 0 or hi > 7 for lo, hi in process["affinity_cpu_ranges"] or [])
                  for row in selected for process in row["processes"])
    pressure = {}
    for kind in ("cpu", "memory", "io"):
        peak = {}
        for state in ("some", "full"):
            observed = [row["host"].get("pressure", {}).get(kind, {}).get(state) for row in selected]
            avg10 = [item["avg10"] for item in observed if item is not None]
            require(all(finite_number(value) and 0 <= value <= 100 for value in avg10), "invalid_pressure_numeric_value")
            peak[state] = max(avg10, default=None)
        pressure[kind] = peak
    return {**summary, "sampled_process_rows_with_cpu_outside_0_7": outside, "peak_psi_avg10_pct": pressure}


def replay_resources(raw, boundaries, expected_cpu):
    samples, state, truncated = sample.read_capture(SimpleNamespace(read_bytes=lambda: raw))
    header = json.loads(raw.splitlines()[0])
    (root,) = header["roots"]
    begin, end = boundaries["campaign_start"], boundaries["campaign_end"]
    require(root["pid"] == begin["client_pid"] and type(root["start_ticks"]) is int and root["start_ticks"] > 0
            and type(expected_cpu) is int and expected_cpu >= 8 and header["observer_affinity_cpus"] == [expected_cpu]
            and header["budget_mib"] == 12288 and header["interval_ns"] == 500_000_000, "resource_header_mismatch")
    require(type(header["monotonic_origin_ns"]) is int and 0 <= header["monotonic_origin_ns"] <= begin["at_ns"],
            "observer_clock_not_bound_to_campaign")
    present = root | {"state": "present"}
    require(all(row["started_monotonic_ns"] >= header["monotonic_origin_ns"]
                and row["observer_in_sampled_tree"] is False and len(row["roots"]) == 1
                and all(row["roots"][0][key] == val for key, val in root.items()) for row in samples),
            "resource_sample_root_or_clock_mismatch")
    require(any(row["finished_monotonic_ns"] <= begin["at_ns"] and row["roots"] == [present]
                and row["complete_sample"] is True and row["scan_complete"] is True
                and finite_number(row["host"]["available_mib"])
                and any(proc["relation"] == "root" and proc["identity_verified"] is True
                        and proc["pid"] == root["pid"] and proc["start_ticks"] == root["start_ticks"]
                        and proc["affinity_cpu_ranges"] == [[0, 7]] for proc in row["processes"]) for row in samples),
            "no_valid_predispatch_sample")
    last = samples[-1]
    cleanup = (not truncated and state == "tracked_processes_absent" and last["started_monotonic_ns"] > end["at_ns"]
               and last["roots"][0]["state"] == "absent" and last["processes"] == [] and last["scan_complete"] is True)
    values = dict(observer_cpu=expected_cpu, sampled_tree_cleanup_confirmed=cleanup, stream_truncated=truncated,
                  campaign=resource_window(samples, begin["at_ns"], end["at_ns"]))
    if "submission" in boundaries:
        finish = boundaries.get("response", boundaries.get("transport_failure"))
        values["request"] = resource_window(samples, boundaries["submission"]["at_ns"], finish["at_ns"])
    return values


def compare_direct(report, raw):
    direct = json.loads(raw)
    require(direct["direct_artifact_commit"] == transport.DIRECT_HANDOFF, "wrong_direct_reference")
    client = report["client"]
    comparisons = {}
    for name, earlier in (("work", direct["screen"]["work"]), ("support_counts", direct["support_counts"])):
        current = client.get(name, {})
        fields = measure.COUNTERS if name == "work" else SUPPORT
        comparisons[name] = {key: current.get(key, 0) - earlier.get(key, 0) for key in fields
                             if key in current or key in earlier}
    if client["vsm_library_calls"] is not None:
        comparisons["vsm_library_calls"] = client["vsm_library_calls"] - direct["source_method_counts"]["vsm"]["native_invocations"]
    return comparisons


def verify_scheduler(raw, result_raw):
    binding = json.loads(result_raw)["scheduler_evidence"]
    require(binding["sha256"] == measure.hash_bytes(raw), "scheduler_digest_mismatch")
    pool = json.loads(raw)["events"]["pool"]
    phases = [[row for row in pool if row["event"] == "pool_" + kind] for kind in ("submit", "start", "finish")]
    submit, start, finish = [{row["job"]: row for row in phase} for phase in phases]
    require(submit.keys() == start.keys() == finish.keys() and all(len(phase) == len(submit) for phase in phases),
            "scheduler_pool_work_not_reconciled")
    require(all(all(finite_number(tick) for tick in (submit[key]["at"], start[key]["at"], finish[key]["at"]))
                and 0 <= submit[key]["at"] <= start[key]["at"] <= finish[key]["at"] for key in submit),
            "scheduler_dispatch_clock_mismatch")
    return dict(pool_dispatches=len(submit), pool_dispatch_delta_vs_m7_direct=len(submit) - 133)


def audit(root, samples, expected_plan_sha256, observer_cpu, scheduler=None):
    report = dict(schema=SCHEMA, original_sha256={}, issues=[], eligible_service_timing_pairs=0,
                  eligible_timing_claim=False)
    raw = {}
    inputs = {**{key: root / relative for key, relative in FILES.items()},
              "resource_samples": samples, "m7_direct_reference": BASELINE}
    if scheduler is not None:
        inputs["scheduler"] = scheduler
    for key, path in inputs.items():
        try:
            # All capture paths are fixed. Do not follow a capture-side link outside the private root.
            if key in FILES and not path.resolve(strict=True).is_relative_to(root.resolve()):
                report["issues"].append("artifact_outside_capture_" + key)
                continue
            data = path.read_bytes()
            report["original_sha256"][key] = measure.hash_bytes(data)
            if key != "server_log":
                raw[key] = data
        except OSError:
            if key not in {"result", "server_log"}:
                report["issues"].append("missing_" + key)
    try:
        boundaries = replay_client(raw, expected_plan_sha256, report)
    except Mismatch as error:
        report["issues"].append(str(error))
    except FAILURES:
        report["issues"].append("client_replay_invalid")
    else:
        try:
            report["resources"] = replay_resources(raw["resource_samples"], boundaries, observer_cpu)
            if not report["resources"]["sampled_tree_cleanup_confirmed"]:
                report["issues"].append("observer_cleanup_unconfirmed")
            if "request" in report["resources"] and not report["resources"]["request"]["complete_samples"]:
                report["issues"].append("no_complete_resource_sample_during_request")
            campaign = report["resources"]["campaign"]
            if campaign["sampled_process_rows_with_cpu_outside_0_7"]:
                report["issues"].append("observed_affinity_outside_pilot_cpus")
            if campaign["minimum_sampled_headroom_mib"] is not None and campaign["minimum_sampled_headroom_mib"] < 0:
                report["issues"].append("observed_rss_above_nominal_budget")
        except Mismatch as error:
            report["issues"].append(str(error))
        except FAILURES:
            report["issues"].append("resource_replay_invalid")
        if not report["transport_cleanup_confirmed"]:
            report["issues"].append("transport_cleanup_failed")
        if report["client"]["status"] != "completed":
            report["issues"].append("pilot_incomplete")
        else:
            if report["client"]["observations_s"]["complete_cg"] is None:
                report["issues"].append("completed_without_complete_cg")
            if report["client"]["evidence_exclusions"]:
                report["issues"].append("completed_client_evidence_has_exclusions")
            try:
                report["count_deltas_vs_m7_direct"] = compare_direct(report, raw["m7_direct_reference"])
            except FAILURES:
                report["issues"].append("reference_comparison_invalid")
    if scheduler is not None:
        try:
            report["scheduler"] = verify_scheduler(raw["scheduler"], raw["result"])
        except Mismatch as error:
            report["issues"].append(str(error))
        except FAILURES:
            report["issues"].append("scheduler_replay_invalid")
    report["reconciled"] = not report["issues"]
    return report


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("samples", type=Path)
    parser.add_argument("--expected-plan-sha256", required=True)
    parser.add_argument("--observer-cpu", type=int, required=True)
    parser.add_argument("--scheduler", type=Path, help="Optional original scheduler evidence bound by the result")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    report = audit(args.capture, args.samples, args.expected_plan_sha256, args.observer_cpu, args.scheduler)
    data = json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n"
    if args.report is None:
        sys.stdout.write(data)
    else:
        try:
            with args.report.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(data)
        except OSError:
            raise SystemExit("Could not create a new report file") from None
    return 0 if report["reconciled"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
