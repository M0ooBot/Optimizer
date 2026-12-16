"""Replay the public M7 previews and B06 cutoff directly from pinned Git objects."""

from argparse import ArgumentParser
from collections import Counter
import gzip
from io import BytesIO
import json
from pathlib import Path
import subprocess
import tarfile

from measure import HERE, attempt_report, client_envelope, decode, hash_bytes, require, validate_events


PREVIEW_COMMIT = "a49bd9f1eb890b1a30881c4e9dd8e9421eb05a23"
CUTOFF_COMMIT = "942c9bfbc16318fd45f870ec4e8e48169d8bacaf"
SERVICE_COMMIT = "ee043e14f6efc4f5504986cc68c79e04c6f133ea"
ROOT = HERE.parents[4]
WORKFLOW = "docs/studies/fw-integration/m7/workflow"
PREVIEW_HASHES = {
    "b19": ("20cfdb2b44587ea941bbc96a1d801450c409de4253bb1470eca4c8de6dabe8b0",
            "d8a22a90b20e79729fd4fedfa6c449ca7e377d3df772cebe1ad2f3aa2afd91ce"),
    "b06": ("610f68fe3fad3a0229785b5e94c45c1f897b19cbc4ae1085dc0cd4a76da870d0",
            "df8442329f8b1097534fc2a8cde47187bcb5f96b3e33c4d1016e30a897c25250"),
    "b06m7": ("dee757f00229718cea15811f05435a5893e0538a4d801a73f4d2e2f8d1033438",
              "357286c3f8058c778dd5cbd00d2846426ddf4c4855a364a831761b2ce257b621"),
}
ARCHIVE_SHA = "e891253550b8bda27745e52ea6f2718bb078a0dd831203e01edd184d6f50eedd"
EVENTS_SHA = "152c2727dc12816c90b21fcca9262578469058c2dce2d1b04bbe9a67206f31f7"
ARCHIVED_PREVIEW = "direct-ee043e14/preview-b06"
ARCHIVED_CUTOFF = "cutoff01"
WIRE_FILES = ("request.json", "response.json", "events.jsonl", "receipt.json")


def public_blob(commit, name, expected):
    data = subprocess.check_output(["git", "show", f"{commit}:{WORKFLOW}/{name}"], cwd=ROOT, timeout=20)
    require(hash_bytes(data) == expected, f"Public M7 {name} differs from the pinned digest")
    return data


def preview_pair(design):
    request_sha, preview_sha = PREVIEW_HASHES[design]
    request = json.loads(public_blob(PREVIEW_COMMIT, f"requests/{design}-screen.json", request_sha))
    preview = json.loads(gzip.decompress(public_blob(PREVIEW_COMMIT, f"previews/{design}.json.gz", preview_sha)))
    return request, preview


def cutoff_members():
    bundle = public_blob(CUTOFF_COMMIT, "cutoff/client.tar.gz", ARCHIVE_SHA)
    names = {f"{part}/{name}" for part in (ARCHIVED_PREVIEW, ARCHIVED_CUTOFF) for name in WIRE_FILES}
    with tarfile.open(fileobj=BytesIO(bundle), mode="r:gz") as archive:
        members = archive.getmembers()
        require(len(members) == len(names) and {member.name for member in members} == names
                and all(member.isfile() for member in members), "Unexpected cutoff archive member inventory")
        return {member.name: archive.extractfile(member).read() for member in members}


def exchange(members, directory):
    files = {name: members[f"{directory}/{name}"] for name in WIRE_FILES}
    request, response, receipt = (json.loads(files[name]) for name in ("request.json", "response.json", "receipt.json"))
    require(receipt["request_sha256"] == hash_bytes(files["request.json"])
            and receipt["response_sha256"] == hash_bytes(files["response.json"]),
            "M7 receipt hashes differ from the raw request or response")
    return request, response, decode(files["events.jsonl"]), receipt


def public_report():
    pairs = {}
    for design in PREVIEW_HASHES:
        request, preview = preview_pair(design)
        audit = validate_events([], request, preview, None)
        require(not audit["unbound_launch"], f"{design} launch roles remain unbound")
        by_category = dict(Counter(row["category"] for row in preview["cases"]))
        pairs[design] = dict(request_sha256=PREVIEW_HASHES[design][0], compressed_preview_sha256=PREVIEW_HASHES[design][1],
                             plan_fingerprint=audit["plan"], case_counts=by_category,
                             launch_roles={role: len(rows) for role, rows in audit["declared_launch_cases"].items()},
                             diagnostic_gaps=[row["case_id"] for row in preview["cases"]
                                              if row["category"] in {"vsm", "flow5"} and row.get("gap")])
    members = cutoff_members()
    require(hash_bytes(members[f"{ARCHIVED_CUTOFF}/events.jsonl"]) == EVENTS_SHA, "Published cutoff event digest differs")
    prior_request, preview, preview_events, preview_receipt = exchange(members, ARCHIVED_PREVIEW)
    request, result, events, receipt = exchange(members, ARCHIVED_CUTOFF)
    require(prior_request["arguments"].get("preview") is True and request["arguments"].get("time_limit_s") == 90,
            "Expected an unrestricted preview paired with a 90-second cutoff")
    frozen_keys = ("design_folder", "engine", "configuration", "candidate_revision", "compute", "mission_declaration")
    require(all(prior_request["arguments"][key] == request["arguments"][key] for key in frozen_keys)
            and [event["event"] for event in preview_events] == ["submitted", "plan_ready"],
            "Published preview and cutoff request bindings differ")
    client_envelope(preview_events, preview_receipt, prior_request)
    preview_check = validate_events(preview_events, request, preview, None)
    require(not preview_check["unbound_launch"], "Cutoff preview launch roles are unbound")
    cutoff = attempt_report(events, request, preview, result, client_receipt=receipt)
    require(cutoff["status"] == "partial" and not cutoff["pending_attempts"] and cutoff["exclusion_reasons"],
            "Expected a closed partial cutoff")
    method_counts = result["work"]["method_counts"]
    vsm_account, = (event for event in events if event["event"] == "case_accounted" and event["case_id"] == "low-speed.vsm")
    vsm = vsm_account["counts"]
    require(vsm["native_calls"] == method_counts["vsm"]["native_invocations"],
            "VSM library calls differ between the case and method ledgers")
    report_keys = ("status", "clock_basis", "plan_fingerprint", "exclusion_reasons", "work", "external_work_by_method",
                   "observations_s", "observation_history", "commit_event_s", "final_response_s", "server_startup_s",
                   "target_miss_s")
    return dict(preview_commit=PREVIEW_COMMIT, cutoff_commit=CUTOFF_COMMIT, source_service_commit=SERVICE_COMMIT,
                cutoff_archive_sha256=ARCHIVE_SHA, cutoff_event_sha256=EVENTS_SHA, previews=pairs,
                cutoff={key: cutoff[key] for key in report_keys} | dict(
                    event_count=len(events), support_counts=dict(Counter(row["support"] for row in result["cases"])),
                    omitted_mission_cases=len(result["omissions"]),
                    vsm=dict(library_calls=vsm["native_calls"], supported_states=vsm["supported_states"],
                             requested_states=vsm["requested_states"]),
                    avl_method_ledger=method_counts["avl"], flow5_method_ledger=method_counts["flow5"],
                ), eligible_service_timing_pairs=0)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    report = public_report()
    if args.verify:
        require(json.loads(args.verify.read_bytes()) == report, "Saved M7 public replay differs")
        print(f"Verified {args.verify}")
    else:
        print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
