"""Recheck numbered Windows native evidence for both arms of one reviewed stock comparison."""

import argparse
from hashlib import sha256
import json
from math import isfinite
import os
from pathlib import Path
import re
import stat
import sys
from types import ModuleType


COHORT_REVISION = "6d701ecef15cd4c7bfa930f569b2d52e5240322b"
COHORT_SHA = "1f744f70989694a57a771697347dc819d2d1d2869f792a3c2e83cd57c3c48b1e"
PRIOR_COHORT_SHA = "9a23e6c5011b40fbe7e3d6d16d56dbe14c98bfbac89e00a7629c012aaeb040a1"
CENSUS_SCHEMA = "fw-m7-stock-thread-census-v2"
UI_APPROVAL_FIELDS = ("ui_environment_sha256", "ui_runtime_sha256")
ARCHIVE_SHA = "9160f0eaa756eaa4abe27486934f5e97521c77a3c97de755f298333cdbdcc3d5"
MANIFEST = "fw-m7-stock-numbered-comparison-audit-input-v1"
REPORT = "fw-m7-stock-numbered-comparison-audit-v1"
ARMS = {"d1": "stock-direct-v1", "d2": "stock-direct-v2"}
GIT_COUNTS = {"b06": 11, "b19": 10}
REGISTRATIONS = {
    "b06": {"d1": "8d788a53391aff1123d88d470b319117a708c1c5aba30aa0109485f4fb861369",
            "d2": "7cb07d10b9b4ad2a5c77ffd3beac2b81e8ed77e0edb9cb390568120b6e4819c6"},
    "b19": {"d1": "5e60c9251477291def0dd87b1c22e49e727696a91922f6747c72a2774f9f6aa4",
            "d2": "b00d65b2a3185495c88833678055feb1fa1717e408d1ea9dfe050a208e4e3bf9"},
}
REPORT_LIMIT = 128 * 1024**2
FILETIME_UNIX_EPOCH = 116_444_736_000_000_000
ORDINARY_RESERVATION_NS = 6_300 * 10**9


def require(value, reason):
    if not value:
        raise ValueError(reason)


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def read_bootstrap(path, pin):
    require(path.is_absolute() and path.resolve(strict=True) == path, "Use a canonical exact input path")
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        require(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= 2**20, "Expected small regular input")
        raw = stream.read(2**20 + 1)
        after = os.fstat(stream.fileno())
    current = path.lstat()
    require(os.path.samestat(after, current) and 0 < len(raw) == before.st_size == after.st_size == current.st_size
            and before.st_mtime_ns == after.st_mtime_ns == current.st_mtime_ns
            and before.st_ctime_ns == after.st_ctime_ns == current.st_ctime_ns
            and sha256(raw).hexdigest() == pin, "Exact input bytes or generation differ")
    return raw


def read_manifest(path, pin):
    raw = read_bootstrap(path, pin)
    value = json.loads(raw)
    require(type(value) is dict and raw == canonical(value), "Expected canonical audit manifest JSON")
    return value


def ref(value):
    require(type(value) is dict and set(value) == {"path", "sha256"}, "Invalid exact evidence reference")
    return Path(value["path"]), value["sha256"]


def load_archive(binding):
    path, pin = ref(binding)
    require(path.name == "archive_numbered_native.py" and pin == ARCHIVE_SHA,
            "Expected the exact reviewed numbered archive source")
    raw = read_bootstrap(path, pin)
    module = ModuleType("fw_m7_reviewed_numbered_archive")
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


def comparison_inputs(archive, manifest):
    report_path, report_sha = ref(manifest["comparison"])
    raw = archive.read_bound(report_path, report_sha, REPORT_LIMIT)
    report = json.loads(raw, object_pairs_hook=archive.unique)
    source = archive.parse(*ref(manifest["comparison_input"]))
    require(type(report) is dict and raw == canonical(report)
            and report["schema"] == "fw-m7-stock-direct-comparison-v3"
            and report["registration_cohort_revision"] == COHORT_REVISION
            and report["registration_cohort_sha256"] == source["registration_cohort_sha256"] == COHORT_SHA
            and report.get("prior_registration_cohort_sha256") == PRIOR_COHORT_SHA
            and report.get("observer_census_schema") == source.get("observer_census_schema") == CENSUS_SCHEMA
            and set(source) == {"schema", "wing", *ARMS, "registration_cohort_sha256",
                                "observer_census_schema", *UI_APPROVAL_FIELDS}
            and source["schema"] == "fw-m7-stock-compare-input-v3"
            and all(type(source[key]) is str and re.fullmatch("[0-9a-f]{64}", source[key]) for key in UI_APPROVAL_FIELDS)
            and report["input_manifest_sha256"] == manifest["comparison_input"]["sha256"]
            and report["wing"] == source["wing"] and report["wing"] in GIT_COUNTS
            and set(report["proofs"]) == set(ARMS)
            and all(report["proofs"][role]["registration_sha256"] == REGISTRATIONS[report["wing"]][role] for role in ARMS)
            and report["disposition"] in {"hold_for_findings", "pending_independent_engineering_review"},
            "The Linux comparison and its exact fresh cohort input differ")
    return report, source


def original_release_checker(archive, archive_manifest, approval, approval_pin, scope, terminal, clock, release_utc_ns,
                             attempt, watch_root, windows_root):
    pins = archive_manifest["refs"]
    evidence = clock["evidence_sha256"]
    response_pin = evidence.get("windows_release_checker_response")
    wait_pin = evidence.get("windows_release_checker_wait")
    anchor_pin = evidence.get("native_numbered_anchors")
    require(response_pin == pins["operators_release"] and wait_pin == pins["release_checker_wait"],
            "The archive substitutes the independently retained Windows release checker response or wait")
    require(anchor_pin == pins["anchors"], "The archive substitutes the independently retained original FIFO anchor")
    armed = archive.parse(windows_root / "native-windows-release-armed.json", pins["release_armed"])
    ready = archive.parse(windows_root / "native-linux-release-ready.json", pins["release_ready"])
    response = archive.parse(windows_root / "native-windows-release-operators.json", response_pin)
    wait = archive.parse(windows_root / "native-windows-release-check-wait.json", wait_pin)
    anchors = archive.parse(attempt / "native-numbered-anchors.json", anchor_pin)
    release = archive.parse(watch_root / "linux-release.json", pins["release"])
    checker = armed["checker"]
    samples = wait["samples"]
    require(armed["schema"] == "fw-m7-stock-numbered-native-release-check-armed-v1"
            and ready["schema"] == "fw-m7-stock-numbered-native-release-ready-v1"
            and response["schema"] == "fw-m7-stock-numbered-native-operators-live-v1" and response["stage"] == "release"
            and wait["schema"] == "fw-m7-stock-numbered-native-release-check-wait-v1"
            and anchors["schema"] == "fw-m7-stock-numbered-native-anchor-v1"
            and release["schema"] == "fw-m7-stock-native-windows-release-v1"
            and anchors["operator_request_sha256"] == release["operator_request_sha256"] == approval["operator_request_sha256"]
            and anchors["scope_plan_sha256"] == release["scope_plan_sha256"] == approval["plan_sha256"]
            and anchors["launch_approval_sha256"] == release["launch_approval_sha256"] == approval_pin
            and anchors["windows_release_sha256"] == pins["release"]
            and release["registration_sha256"] == approval["registration_sha256"]
            and all(armed[key] == ready[key] == approval[key] for key in
                    ("operator_request_sha256", "observer_admission_sha256", "registration_sha256"))
            and armed["scope_plan_sha256"] == ready["scope_plan_sha256"] == approval["plan_sha256"]
            and pins["observer_admission"] == approval["observer_admission_sha256"]
            and response["registration_sha256"] == wait["registration_sha256"] == approval["registration_sha256"]
            and response["release_ready_sha256"] == pins["release_ready"]
            and response["release_check_armed_sha256"] == ready["armed_sha256"] == pins["release_armed"]
            and wait["response_sha256"] == response_pin
            and anchors["windows_release_rendezvous"] == {
                "armed_sha256": pins["release_armed"], "ready_sha256": pins["release_ready"],
                "response_sha256": response_pin, "checker": checker}
            and all(type(row) is dict and set(row) == {"pid", "start_filetime_100ns"}
                    and type(row["pid"]) is int and row["pid"] > 1
                    and type(row["start_filetime_100ns"]) is int and row["start_filetime_100ns"] > FILETIME_UNIX_EPOCH
                    and row == checker for row in (checker, response["checker"], wait["checker"]))
            and type(wait["actual_tool_exit_code"]) is int and wait["actual_tool_exit_code"] == 0
            and type(samples) is list and len(samples) == 2
            and all(shot["original_absent"] is True and shot["possible_survivor"] is False for shot in samples),
            "The original Windows release checker generation, scope, response and exit evidence do not join")
    admission, armed_at, ready_at, check_start, observed, ready_end, armed_end, fifo_lower, fifo_upper, fifo_fence, wait_at, first, last = (
        scope["utc_ns"], armed["at_utc_ns"], ready["ready_utc_ns"], response["started_utc_ns"],
        response["observed_utc_ns"], ready["not_after_utc_ns"], armed["not_after_utc_ns"],
        anchors["fifo"]["write_lower"]["utc_ns"], anchors["fifo"]["write_upper"]["utc_ns"],
        anchors["fifo"]["fence_after"]["utc_ns"], wait["tool_wait_observed_utc_ns"],
        samples[0]["utc_ns"], samples[1]["utc_ns"])
    require(all(type(stamp) is int and stamp > 0 for stamp in
                (admission, armed_at, ready_at, check_start, observed, ready_end, armed_end,
                 fifo_lower, fifo_upper, fifo_fence, wait_at, first, last)),
            "The original Windows release checker requires positive integer UTC nanoseconds")
    holder_start = archive.utc_ns(clock["holder_start_utc"])
    cutoff = archive.utc_ns(clock["holder_cutoff_utc"])
    checker_birth = (checker["start_filetime_100ns"] - FILETIME_UNIX_EPOCH) * 100
    fifo = anchors["fifo"]
    fifo_monotonic = (
        fifo["write_lower"]["monotonic_before_ns"], fifo["write_lower"]["monotonic_after_ns"],
        fifo["write_upper"]["monotonic_before_ns"], fifo["write_upper"]["monotonic_after_ns"],
        fifo["fence_after"]["monotonic_before_ns"], fifo["fence_after"]["monotonic_after_ns"],
    )
    terminal_utc, terminal_monotonic = terminal["utc_ns"], terminal["at_ns"]
    release_ms = release["at_unix_ms"]
    require(all(type(stamp) is int and stamp > 0 for stamp in (release_ms, terminal_utc, terminal_monotonic, *fifo_monotonic))
            and observed // 10**6 <= release_ms <= fifo_lower // 10**6
            and fifo_fence < terminal_utc
            and list(fifo_monotonic) == sorted(fifo_monotonic) and fifo_monotonic[-1] < terminal_monotonic,
            "Original FIFO must follow the release marker and precede the original Linux terminal on both clocks")
    require(holder_start <= admission <= checker_birth <= armed_at <= ready_at <= check_start <= observed
            < ready_end <= armed_end < cutoff
            and observed <= fifo_lower <= fifo_upper <= fifo_fence < clock["utc_ns"]
            and fifo_fence - observed <= 6 * 10**9
            and observed <= wait_at <= first < last < clock["utc_ns"] <= release_utc_ns <= cutoff,
            "Original Windows release checker, FIFO and absence are out of order or outside the approved reservation")
    return anchor_pin, response_pin, wait_pin


def original_completion(archive, refs, scope, plan, approval, request, terminal, observer, observer_sha,
                        terminal_sha, clock, release, archive_manifest, operator_closure, sameboot, attempt, approval_pin):
    holder = plan["holder"]
    holder_start = archive.utc_ns(holder["start_utc"])
    cutoff = archive.utc_ns(request["reservation_not_after_utc"])
    require(holder == request["holder"] and scope["holder"]["pid"] == holder["pid"] == clock["holder_pid"]
         and scope["holder"]["start_ticks"] == holder["start_ticks"] == clock["holder_start_ticks"]
         and type(holder["pid"]) is int and holder["pid"] > 1
         and type(holder["start_ticks"]) is int and holder["start_ticks"] > 0
         and archive.utc_ns(clock["holder_start_utc"]) == holder_start
         and archive.utc_ns(clock["holder_cutoff_utc"]) == cutoff
         and cutoff - holder_start == ORDINARY_RESERVATION_NS,
         "Outside clock holder generation or slot differs from the exact approved request and plan")
    phase_clock = clock["evidence_sha256"]
    proof_path, proof_pin = ref(refs["native_pidfd_exit"])
    cleanup_path, cleanup_pin = ref(refs["native_linux_postexit"])
    require(proof_pin == phase_clock["pidfd_exit"] and cleanup_pin == phase_clock["linux_postexit"],
         "A outside clock does not bind the original Linux exit and absence proofs")
    exited = archive.parse(proof_path, proof_pin)
    cleanup = archive.parse(cleanup_path, cleanup_pin)
    require(plan["schema"] == "fw-m7-stock-supervisor-plan-v1" and plan["mode"] == "submit"
            and plan["registration_sha256"] == approval["registration_sha256"]
            and plan["cgroup"]["path"] == scope["group"]
            and plan["trusted_development"]["admission_sha256"] == approval["observer_admission_sha256"]
            and scope["schema"] == "fw-m7-stock-observer-admission-v1"
         and scope["supervisor"] == approval["supervisor"] == observer["supervisor"] == exited["supervisor"]
         == cleanup["supervisor_generation"]
         and scope["invocation_id"] == approval["invocation_id"] == observer["invocation_id"] == exited["invocation_id"]
         == cleanup["invocation_id"]
         and observer["status"] == "observed_clear" and observer["issue"] is None and observer["processes_remaining"] == []
         and observer["terminal_sha256"] == terminal_sha == cleanup["supervisor_terminal_sha256"]
         and observer["admission_sha256"] == approval["observer_admission_sha256"] == exited["admission_sha256"]
         == cleanup["observer_admission_sha256"]
         and terminal["mode"] == "submit" and terminal["plan_sha256"] == approval["plan_sha256"] == exited["plan_sha256"]
         and terminal["registration_sha256"] == approval["registration_sha256"]
         and terminal["result"]["status"] == "completed" and terminal["result"]["cleanup_verified"] is True
         and terminal["result"]["exit_code"] == 0 and exited["schema"] == "fw-m7-exit-watch-observed-v1"
         and cleanup["schema"] == "fw-m7-stock-renewed-native-outside-linux-cleanup-v1"
         and cleanup["status"] == "scope-and-known-generations-absent" and cleanup["observer_reported_status"] == "observed_clear"
         and cleanup["observer_closure_sha256"] == observer_sha and cleanup["pidfd_observed_sha256"] == proof_pin
         and cleanup["boot_id"] == exited["boot_id"] and cleanup["source_scope"] == scope["group"],
         "Original Linux native terminal, admission, observer and outside exit/absence do not join")
    operator_seconds = operator_closure["verified_at_monotonic_s"]
    after_close = sameboot["after_close"]["epoch"]
    require(operator_closure["status"] == "observed_clear"
            and operator_closure["supervisor_receipt_sha256"] == terminal_sha
            and operator_closure["closure_sha256"] == observer_sha
            and operator_closure["registration_sha256"] == approval["registration_sha256"]
            and operator_closure["plan_sha256"] == approval["plan_sha256"] and operator_closure["unit"] == approval["unit"]
            and operator_closure["observer_admission_sha256"] == approval["observer_admission_sha256"]
            and operator_closure["operator_request_sha256"] == approval["operator_request_sha256"]
            and after_close["boot_id"] == exited["boot_id"] == cleanup["boot_id"]
            and type(operator_seconds) in (int, float) and isfinite(operator_seconds)
            and observer["at_ns"] / 1e9 <= operator_seconds < clock["monotonic_before_ns"] / 1e9,
            "Original operator closure belongs to another boot or occurred after outside completion")
    exit_clock = exited["clock"]
    scans = cleanup["scans"]
    require(type(scans) is list and len(scans) == 2
         and all(row["group_present"] is False and row["known_remaining"] == [] for row in scans)
         and terminal["utc_ns"] <= min(observer["utc_ns"], exit_clock["utc_ns"])
         and max(observer["utc_ns"], exit_clock["utc_ns"]) <= scans[0]["at_utc_ns"] < scans[1]["at_utc_ns"] <= clock["utc_ns"]
         and terminal["at_ns"] <= min(observer["at_ns"], exit_clock["monotonic_before_ns"])
         and exit_clock["monotonic_before_ns"] <= exit_clock["monotonic_after_ns"]
         and max(observer["at_ns"], exit_clock["monotonic_after_ns"]) <= scans[0]["at_monotonic_ns"]
         < scans[1]["at_monotonic_ns"] <= clock["monotonic_before_ns"],
         "Completion predates an authenticated original Linux terminal, exit or physical absence")
    watch_root = Path(archive_manifest["roots"]["watch"]["path"])
    windows_root = Path(archive_manifest["roots"]["outside"]["path"])
    archive_refs = archive_manifest["refs"]
    finish = archive.parse(watch_root / "linux-finish.json", archive_refs["finish"])
    closed = archive.parse(watch_root / "windows-watch-closure.json", archive_refs["closure"])
    host = archive.parse(watch_root / "windows-watch-host-exit.json", archive_refs["host_exit"])
    outside = archive.parse(windows_root / "native-windows-outside-teardown.json", archive_refs["outside_teardown"])
    release_utc_ns = archive.utc_ns(release["holder_release_utc"])
    anchor_pin, response_pin, checker_pin = original_release_checker(
        archive, archive_manifest, approval, approval_pin, scope, terminal, clock, release_utc_ns,
        attempt, watch_root, windows_root)
    shots = outside["samples"]
    require(finish["linux_observer_exit"] == 0 and finish["linux_supervisor_terminal_sha256"] == terminal_sha
         and finish["linux_observer_closure_sha256"] == observer_sha
         and closed["status"] == "observed_clear" and closed["linux_finish_sha256"] == archive_refs["finish"]
         and host["exit_code"] == 0 and outside["observer_actual_exit_code"] == 0
         and observer["utc_ns"] // 10**6 <= finish["at_unix_ms"] <= closed["at_unix_ms"] <= host["exit_unix_ms"]
         <= outside["observer_actual_exit_utc_ns"] // 10**6
         and type(shots) is list and len(shots) == 2
         and all(row["known_pid_present"] == [] and row["unreadable_candidates"] == 0 for row in shots)
         and outside["observer_actual_exit_utc_ns"] <= outside["observer_wait_observed_utc_ns"]
         < shots[0]["utc_ns"] < shots[1]["utc_ns"] <= clock["utc_ns"] <= archive.utc_ns(release["holder_release_utc"]),
         "Completion or release predates an original Windows closure, exit or outside absence")
    require(terminal["utc_ns"] <= after_close["utc_ns"] <= clock["utc_ns"]
            and terminal["at_ns"] <= after_close["monotonic_before_ns"] <= after_close["monotonic_after_ns"]
            <= clock["monotonic_before_ns"], "Original same-boot close is after A outside completion")
    return cleanup_pin, proof_pin, anchor_pin, response_pin, checker_pin

def review_arm(archive, wing, role, refs, proof, source):
    require(type(refs) is dict and set(refs) == {"archive_input", "native_completion_clock", "native_release",
                                                "native_pidfd_exit", "native_linux_postexit"},
            "Exact detached input, native exit, outside completion and A release are required per arm")
    archived_input = ref(refs["archive_input"])
    archive_manifest = archive.parse(*archived_input)
    submit = proof["launch_proofs"]["submit"]
    submit_ref = source["supervision"]["submit"]
    terminal = Path(submit_ref["path"])
    attempt = terminal.parent.parent
    require(Path(archive_manifest["roots"]["attempt"]["path"]) == attempt,
            "Numbered Windows records belong to a different Linux attempt")
    admission_sha = submit["observer_admission_sha256"]
    approval = archive.parse(*ref(submit_ref["approval"]))
    approval_sha = submit_ref["approval"]["sha256"]
    request_sha = submit["operator_request_sha256"]
    plan_sha = submit["plan_sha256"]
    registration = proof["registration_sha256"]
    terminal_sha = submit_ref["sha256"]
    linux_closure_sha = submit_ref["closure_sha256"]
    require(approval["phase"] == "submit" and approval["wing"] == wing and approval["configuration"] == ARMS[role]
            and approval_sha == submit["approval_sha256"]
            and approval["observer_admission_sha256"] == admission_sha
            and approval["registration_sha256"] == registration
            and approval["operator_request_sha256"] == archive_manifest["refs"]["operator_request"] == request_sha
            and approval["plan_sha256"] == plan_sha
            and terminal_sha == proof["supervisor_receipts_sha256"]["submit"]
            and linux_closure_sha == proof["observer_closures_sha256"]["submit"]
            and source["capture_sha256"] == proof["capture_sha256"],
            "The numbered Windows review does not bind this exact approved Linux submit")

    accounting_sha = archive_manifest["refs"]["accounting"]
    accounting = archive.parse(attempt / "windows-accounting-check.json", accounting_sha)
    clock = archive.parse(*ref(refs["native_completion_clock"]))
    release = archive.parse(*ref(refs["native_release"]))
    clock_evidence = clock["evidence_sha256"]
    sameboot_sha = clock_evidence["native_sameboot"]
    sameboot = archive.parse(attempt / "native-sameboot-check.json", sameboot_sha)
    request = archive.parse(attempt / "operator-request.json", request_sha)
    release_utc_ns = archive.utc_ns(release["holder_release_utc"])
    require(set(clock) == {"schema", "utc_ns", "evidence_sha256", "holder_cutoff_utc", "holder_pid", "holder_start_ticks",
                           "holder_start_utc", "monotonic_before_ns", "monotonic_after_ns"}
            and clock["schema"] == "fw-m7-native-outside-completion-clock-v1"
            and all(type(clock[key]) is int and clock[key] > 0 for key in
                    ("utc_ns", "monotonic_before_ns", "monotonic_after_ns", "holder_pid", "holder_start_ticks"))
            and clock["monotonic_before_ns"] <= clock["monotonic_after_ns"]
            and archive.utc_ns(clock["holder_start_utc"]) <= clock["utc_ns"] <= release_utc_ns
            <= archive.utc_ns(clock["holder_cutoff_utc"]),
            "Original outside completion and actual A release clocks do not join")
    require(accounting["status"] == "observed_clear"
            and request["phase"] == "submit" and request["wing"] == wing and request["configuration"] == ARMS[role]
            and request["registration_sha256"] == registration
            and sameboot["schema"] == "fw-m7-stock-private-native-continuity-check-v1"
            and sameboot["registration_sha256"] == registration
            and sameboot["cohort_sha256"] == request["cohort"]["sha256"]
            and sameboot["operator_request_sha256"] == request_sha and sameboot["approval_sha256"] == approval_sha
            and sameboot["plan_sha256"] == plan_sha and sameboot["supervisor_terminal_sha256"] == terminal_sha
            and sameboot["observer_closure_sha256"] == linux_closure_sha
            and sameboot["windows_accounting_check_sha256"] == accounting_sha
            and accounting["linux_supervisor_terminal_sha256"] == terminal_sha
            and accounting["linux_observer_closure_sha256"] == linux_closure_sha
            and release["schema"] == "fw-m7-stock-native-outside-joined-review-v1"
            and release["status"] == "verified-ordinary-completed" and release["registration_consumed"] is True
            and release["registration_sha256"] == registration
            and release["operator_request_sha256"] == request_sha and release["scope_plan_sha256"] == plan_sha
            and release["launch_approval_sha256"] == approval_sha and release["saved_result_sha256"] == proof["result_sha256"]
            and release["outside_completion_clock_sha256"] == refs["native_completion_clock"]["sha256"]
            and release["holder_release_source"] == "A operator confirmation"
            and release["verified_evidence_sha256"] == clock_evidence
            and clock_evidence["windows_accounting"] == accounting_sha
            and clock_evidence["supervisor_terminal"] == terminal_sha and clock_evidence["observer_closure"] == linux_closure_sha
            and clock_evidence["controller_capture"] == proof["capture_sha256"]
            and clock_evidence["operator"] == submit_ref["operator_closure_sha256"] == submit["operator_closure_sha256"],
            "The clean numbered Windows archive and independent A native completion or release differ")

    plan = archive.parse(attempt / "plan.json", plan_sha)
    scope = archive.parse(attempt / "observer" / "admission.json", admission_sha)
    closed = archive.parse(attempt / "observer" / "closure.json", linux_closure_sha)
    terminal_receipt = archive.parse(terminal, terminal_sha)
    operator_closure = archive.parse(attempt / "operator-closure-check.json", clock_evidence["operator"])
    linux_postexit_sha, pidfd_sha, anchor_sha, checker_response_sha, checker_wait_sha = original_completion(
        archive, refs, scope, plan, approval, request, terminal_receipt, closed, linux_closure_sha,
        terminal_sha, clock, release, archive_manifest, operator_closure, sameboot, attempt, approval_sha)
    number = archive.review(*archived_input)
    require(number["schema"] == "fw-m7-stock-numbered-native-detached-archive-v1"
            and number["status"] == "verified_numbered_windows_evidence"
            and number["archive_input_sha256"] == archived_input[1]
            and number["scope_plan_sha256"] == plan_sha and number["registration_sha256"] == registration
            and number["launch_approval_sha256"] == approval_sha and number["operator_request_sha256"] == request_sha
            and number["windows_accounting_check_sha256"] == accounting_sha
            and number["numbered_anchors_sha256"] == anchor_sha
            and number["windows_release_rendezvous"]["response_sha256"] == checker_response_sha
            and number["windows_release_rendezvous"]["checker_wait_sha256"] == checker_wait_sha
            and release_utc_ns <= number["detached_clock"]["before"]["utc_ns"]
            and number["native_power_shell_helpers"] == 3 and number["native_git_sessions"] == GIT_COUNTS[wing],
            "The detached numbered archive does not reproduce the approved native accounting for this arm")
    publication = number["heartbeat_archive"]
    return dict(status=number["status"], registration_sha256=registration, operator_request_sha256=request_sha,
                scope_plan_sha256=plan_sha, launch_approval_sha256=approval_sha,
                observer_admission_sha256=admission_sha, supervisor_terminal_sha256=terminal_sha,
                observer_closure_sha256=linux_closure_sha, windows_accounting_check_sha256=accounting_sha,
                native_sameboot_sha256=sameboot_sha, linux_postexit_sha256=linux_postexit_sha, pidfd_exit_sha256=pidfd_sha,
                native_numbered_anchors_sha256=anchor_sha,
                windows_release_checker_response_sha256=checker_response_sha,
                windows_release_checker_wait_sha256=checker_wait_sha,
                archive_input_sha256=archived_input[1], archive_ordered_sha256=publication["ordered_sha256"],
                archive_records=publication["count"], native_power_shell_helpers=number["native_power_shell_helpers"],
                native_git_sessions=number["native_git_sessions"], native_release_sha256=refs["native_release"]["sha256"])


def review(manifest_path, manifest_sha):
    manifest = read_manifest(manifest_path, manifest_sha)
    require(set(manifest) == {"schema", "comparison", "comparison_input", "archive_source", "arms"}
            and manifest["schema"] == MANIFEST and set(manifest["arms"]) == set(ARMS),
            "Use a separately reviewed D1/D2 Windows audit manifest")
    archive = load_archive(manifest["archive_source"])
    report, source = comparison_inputs(archive, manifest)
    wing = report["wing"]
    arms = {role: review_arm(archive, wing, role, manifest["arms"][role], report["proofs"][role], source[role])
            for role in ARMS}
    require(all(arms["d1"][key] != arms["d2"][key] for key in ("registration_sha256", "operator_request_sha256",
                                                              "launch_approval_sha256", "archive_input_sha256")),
            "D1 and D2 require distinct Windows and Linux native evidence")
    return dict(schema=REPORT, status="verified_windows_evidence_for_pair", wing=wing,
                audit_manifest_sha256=manifest_sha, comparison_sha256=manifest["comparison"]["sha256"],
                comparison_input_sha256=manifest["comparison_input"]["sha256"],
                disposition=report["disposition"], registration_cohort_sha256=COHORT_SHA,
                archive_source_sha256=ARCHIVE_SHA, arms=arms)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    args = parser.parse_args()
    try:
        sys.stdout.buffer.write(canonical(review(args.manifest, args.manifest_sha256)))
    except (AttributeError, KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"Numbered Windows comparison audit rejected ({type(error).__name__}).\n")


if __name__ == "__main__":
    main()
