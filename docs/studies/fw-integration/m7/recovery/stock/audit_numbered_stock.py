"""Recheck numbered Windows native evidence for both arms of one reviewed stock comparison."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import sys
from types import ModuleType


COHORT_REVISION = "6d701ecef15cd4c7bfa930f569b2d52e5240322b"
COHORT_SHA = "1f744f70989694a57a771697347dc819d2d1d2869f792a3c2e83cd57c3c48b1e"
ARCHIVE_SHA = "4bc94db6339e8f0362084d710a50b4ce0a4f856bf4018ddc93f73fa052eb2d26"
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
    require(report["schema"] == "fw-m7-stock-direct-comparison-v3"
            and report["registration_cohort_revision"] == COHORT_REVISION
            and report["registration_cohort_sha256"] == source["registration_cohort_sha256"] == COHORT_SHA
            and source["schema"] == "fw-m7-stock-compare-input-v3"
            and report["input_manifest_sha256"] == manifest["comparison_input"]["sha256"]
            and report["wing"] == source["wing"] and report["wing"] in GIT_COUNTS
            and set(report["proofs"]) == set(ARMS)
            and all(report["proofs"][role]["registration_sha256"] == REGISTRATIONS[report["wing"]][role] for role in ARMS)
            and report["disposition"] in {"hold_for_findings", "pending_independent_engineering_review"},
            "The Linux comparison and its exact fresh cohort input differ")
    return report, source


def review_arm(archive, wing, role, refs, proof, source):
    require(type(refs) is dict and set(refs) == {"archive_input", "native_completion_clock", "native_release"},
            "Exact detached input, native outside completion and A release are required per arm")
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

    number = archive.review(*archived_input)
    require(number["schema"] == "fw-m7-stock-numbered-native-detached-archive-v1"
            and number["status"] == "verified_numbered_windows_evidence"
            and number["archive_input_sha256"] == archived_input[1]
            and number["scope_plan_sha256"] == plan_sha and number["registration_sha256"] == registration
            and number["launch_approval_sha256"] == approval_sha and number["operator_request_sha256"] == request_sha
            and number["windows_accounting_check_sha256"] == accounting_sha
            and release_utc_ns <= number["detached_clock"]["before"]["utc_ns"]
            and number["native_power_shell_helpers"] == 3 and number["native_git_sessions"] == GIT_COUNTS[wing],
            "The detached numbered archive does not reproduce the approved native accounting for this arm")
    publication = number["heartbeat_archive"]
    return dict(status=number["status"], registration_sha256=registration, operator_request_sha256=request_sha,
                scope_plan_sha256=plan_sha, launch_approval_sha256=approval_sha,
                observer_admission_sha256=admission_sha, supervisor_terminal_sha256=terminal_sha,
                observer_closure_sha256=linux_closure_sha, windows_accounting_check_sha256=accounting_sha,
                native_sameboot_sha256=sameboot_sha,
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
