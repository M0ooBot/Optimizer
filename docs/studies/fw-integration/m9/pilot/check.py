"""Read-only checks for the reviewed nominal B19 plan and its saved pilot result."""

from argparse import ArgumentParser
import json
from math import isfinite
from pathlib import Path
import subprocess
import sys
from tarfile import TarError
from zipfile import BadZipFile


HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / name) for name in ("client", "transport")]
from measure import hash_bytes, plan_preimage  # noqa: E402
import persistent_mcp as transport  # noqa: E402
import public_m7 as direct  # noqa: E402
from prepare_pilot import package_model_sha  # noqa: E402


SCHEMA = "fw-m9-nominal-pilot-check-v1"
PREVIEW_FIELDS = (
    "configuration", "revision", "cases", "coverage", "gaps", "requirement_gaps", "aliases", "opening",
    "work_bounds", "installation", "reference", "thresholds", "counts", "methods", "resources",
    "plan_fingerprint_input", "plan_fingerprint",
)
READ_ERRORS = (OSError, ValueError, TypeError, KeyError, AttributeError, ImportError, RuntimeError, OverflowError,
               subprocess.SubprocessError, TarError, BadZipFile)


class ControlledParser(ArgumentParser):
    def error(self, _message):
        self.exit(2, "Invalid command arguments. See --help.\n")


def report(check, **values):
    return dict(schema=SCHEMA, check=check, eligible_service_timing_pairs=0, **values)


def reference(git):
    raw = subprocess.check_output([git, "show", f"{direct.DIRECT_COMMIT}:{direct.M7}/direct/b19-client.tar.gz"],
                                  cwd=direct.ROOT, stderr=subprocess.DEVNULL, timeout=30)
    transport.require(hash_bytes(raw) == direct.DIRECT_SHA, "DIRECT archive digest differs")
    members = direct.wire_members(raw, set(direct.DIRECT_FILES))
    direct.verify_direct_members(members)
    return members


def compare_plan(request, preview, workload, members):
    _, historical, _, _ = direct.exchange(members, direct.DIRECT_PREVIEW)
    original_request, original_result, _, _ = direct.exchange(members, direct.DIRECT_SCREEN)
    transport.require(plan_preimage(preview) is not None and plan_preimage(historical) is not None,
                      "A nominal plan needs the public fingerprint preimage")
    differences = [name for name in PREVIEW_FIELDS if preview[name] != historical[name]]
    if original_request != request:
        differences.append("request")
    if original_result["bindings"]["input_hashes"] != workload["input_hashes"]:
        differences.append("input_hashes")
    return differences


def check_plan(path, expected, git):
    try:
        raw, plan, root, _ = transport.load_plan(path, expected, pilot_only=True)
        workload, = plan["workloads"]
        arm = plan["arms"]["baseline"]
        slot = workload["arms"]["baseline"]
        _, preview_raw, request, preview = transport.load_request(root, slot)
        transport.require(workload["id"] == "b19", "Unexpected nominal workload identifier")
        wheel = transport.pinned_file(root, arm["wheel"])
        transport.require(package_model_sha(wheel) == arm["package_model_sha256"], "Incorrect wheel model digest")
    except READ_ERRORS:
        return report("plan", passed=False, issue="reviewed_plan_or_pins_invalid")
    try:
        differences = compare_plan(request, preview, workload, reference(git))
    except READ_ERRORS:
        return report("plan", passed=False, issue="direct_reference_or_preview_invalid")
    return report("plan", passed=not differences, differing_fields=differences,
                  operator_plan_sha256=hash_bytes(raw), preview_sha256=hash_bytes(preview_raw),
                  plan_fingerprint=preview["plan_fingerprint"], direct_archive_sha256=direct.DIRECT_SHA,
                  stock_wheel_sha256=transport.CORRECTED_WHEEL)


def saved_readers():
    from planeopt.fw_results import list_saved_runs
    from planeopt.fw_successor_routine_report import public_record
    from planeopt.fw_successor_routine_store import read_parent

    return read_parent, list_saved_runs, public_record


def check_saved(wire_path, design):
    try:
        wire_raw = wire_path.read_bytes()
        wire = json.loads(wire_raw)
        transport.require(wire["status"] in {"completed", "partial"} and wire["engine"] == transport.ENGINE
                          and wire["revision"] == "b19" and wire["configuration"]["id"] == transport.CONFIGURATION
                          and wire["bindings"]["solver"]["executable_sha256"] == transport.STOCK_SHA,
                          "Wrong saved pilot type")
        read_parent, list_saved_runs, public_record = saved_readers()
        run = wire["run_id"]
        index, route, digest = read_parent(design, run)
        target = route / "result.json"
        projected = public_record({**index, "result": str(target), "result_path": str(target)})
        published_time = wire["timing"]["committed_receipt_s"]
        transport.require(type(published_time) in (int, float) and isfinite(published_time) and published_time >= 0
                          and "committed_receipt_s" not in index["timing"], "Wrong receipt-only timing")
        expected_wire = projected | {"timing": projected["timing"] | {"committed_receipt_s": published_time}}
        transport.require(expected_wire == wire,
                          "Saved result does not equal client receipt")
        transport.require(sum(row["run_id"] == run for row in list_saved_runs(design)["runs"]) == 1,
                          "Saved run is missing or repeated in the run listing")
    except READ_ERRORS:
        return report("saved", passed=False, issue="saved_result_or_run_listing_invalid")
    try:
        scheduler = wire["scheduler_evidence"]
        timeline = route / "scheduler.json"
        transport.require(timeline.resolve() == timeline and scheduler["file"] == "scheduler.json"
                          and transport.digest(timeline) == scheduler["sha256"], "Scheduler digest differs")
    except READ_ERRORS:
        return report("saved", passed=False, issue="saved_scheduler_digest_invalid",
                      received_result_sha256=hash_bytes(wire_raw), saved_result_sha256=digest)
    return report("saved", passed=True, status=wire["status"], received_result_sha256=hash_bytes(wire_raw),
                  saved_result_sha256=digest, saved_scheduler_sha256=scheduler["sha256"], run_listed=True)


def main():
    parser = ControlledParser(description=__doc__)
    commands = parser.add_subparsers(dest="check", required=True)
    plan = commands.add_parser("plan", help="Check a prepared operator plan against pinned M7 DIRECT")
    plan.add_argument("operator_plan", type=Path)
    plan.add_argument("--expected-plan-sha256", required=True)
    plan.add_argument("--git", default="git", help="Use the Windows Git executable for a Windows-linked WSL checkout")
    saved = commands.add_parser("saved", help="Check the saved receipt and run listing after teardown")
    saved.add_argument("wire_result", type=Path)
    saved.add_argument("design", type=Path, help="Private design directory that owns the saved run")
    args = parser.parse_args()
    result = (check_plan(args.operator_plan, args.expected_plan_sha256, args.git) if args.check == "plan"
              else check_saved(args.wire_result, args.design))
    print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
