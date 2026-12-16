"""Package and audit the operator-captured, solver-free constrained M9 preview."""

from argparse import ArgumentParser
import gzip
from io import BytesIO
import json
from pathlib import Path
import re
import sys
import tarfile


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "client"))
from measure import client_envelope, decode, hash_bytes, plan_preimage, require, validate_events  # noqa: E402
from public_m7 import DIRECT_COMMIT, DIRECT_PREVIEW, DIRECT_SCREEN, direct_members, exchange, wire_members  # noqa: E402


SCHEMA = "fw-m9-constrained-pilot-preflight-v1"
CAPTURE = "preview-01"
RAW_SHA = {
    "request.json": "42f50878df302a1c85a673c5ad754e37c8414db1f57668197623777e588b50e5",
    "events.jsonl": "2e99e6b118ec45fad13b0ac00737b8263c4344aa2ad1b3804cb31dd8dbf218e2",
    "response.json": "d7df78a5f9f01c8d80289ce8424a9a67174cb0bf7bd69857f32bcb9ffc60bf0d",
    "receipt.json": "a70d464a3c445da941e11d96d6ffb661d2277a6b8f8d3dde7cf9f4d181504a24",
}
REMOVED = ("server_python", "source_roots", "dependency_roots")
PORTABLE_RECEIPT_SHA = "95b52a5429e4dff9049d2052ffaffb074e0fed8ba08eace1af0752a825fba02f"
REPORTED_DEPLOYMENT = {
    "capture_minute_utc": "2026-12-16T09:12Z",
    "cpu_affinity": [19],
    "corrected_service_commit": "8d70dcd1dae579ee0488bf99043e5a02e33ca01b",
    "wheel_sha256": "e93ba564c65a25afef4b1ae459d1ecdf57ec39ae9a13a7e541031150d2512a50",
}


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def without_locations(value):
    if isinstance(value, dict):
        return all(without_locations(key) and without_locations(item) for key, item in value.items())
    if isinstance(value, list):
        return all(without_locations(item) for item in value)
    if isinstance(value, str):
        return not re.search(r"(?:^|\s)(?:/[^/\s]|[A-Za-z]:[\\/]|\\\\)|/home/|/mnt/|\\Users\\", value, re.I)
    return True


def portable_members(raw):
    require({name: hash_bytes(data) for name, data in raw.items()} == RAW_SHA,
            "Pilot raw wire files differ from the recorded digests")
    receipt = json.loads(raw["receipt.json"])
    require(all(name in receipt for name in REMOVED), "Pilot raw receipt location inventory differs")
    portable = {**raw, "receipt.json": json_bytes({key: val for key, val in receipt.items() if key not in REMOVED})}
    portable["manifest.json"] = json_bytes(dict(
        schema=SCHEMA, capture=CAPTURE, original_sha256=RAW_SHA,
        portable_sha256={name: hash_bytes(data) for name, data in portable.items()},
        removed_receipt_location_fields=list(REMOVED), operator_attested_deployment=REPORTED_DEPLOYMENT,
    ))
    check_portable(portable)
    return portable


def check_portable(members):
    manifest = json.loads(members["manifest.json"])
    require(set(members) == {*RAW_SHA, "manifest.json"} and manifest["schema"] == SCHEMA
            and manifest["capture"] == CAPTURE and manifest["original_sha256"] == RAW_SHA
            and manifest["operator_attested_deployment"] == REPORTED_DEPLOYMENT
            and manifest["removed_receipt_location_fields"] == list(REMOVED)
            and manifest["portable_sha256"] == {name: hash_bytes(members[name]) for name in RAW_SHA},
            "Pilot portable inventory differs from the recorded manifest")
    require(all(hash_bytes(members[name]) == RAW_SHA[name] for name in RAW_SHA if name != "receipt.json"),
            "Pilot request, events or response was altered")
    require(hash_bytes(members["receipt.json"]) == PORTABLE_RECEIPT_SHA,
            "Portable pilot receipt differs from the reviewed capture")
    receipt = json.loads(members["receipt.json"])
    require(not any(name in receipt for name in REMOVED), "Portable receipt retains operator location fields")
    for name in RAW_SHA:
        payload = decode(members[name]) if name.endswith(".jsonl") else json.loads(members[name])
        require(without_locations(payload), f"Portable {name} contains a private location")
    require(receipt["request_sha256"] == RAW_SHA["request.json"] and receipt["response_sha256"] == RAW_SHA["response.json"],
            "Pilot receipt does not bind the exact unmodified request and response")
    return manifest


def pack(raw_root, output):
    require(not output.resolve().is_relative_to(raw_root.resolve()),
            "Portable evidence must be written outside the original capture")
    raw = {name: (raw_root / name).read_bytes() for name in RAW_SHA}
    members = portable_members(raw)
    with output.open("xb") as stream, gzip.GzipFile(filename="", fileobj=stream, mode="wb", mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w") as archive:
            for name, data in sorted(members.items()):
                info = tarfile.TarInfo(name)
                info.size = len(data)
                archive.addfile(info, BytesIO(data))


def replay(bundle):
    members = wire_members(bundle, {*RAW_SHA, "manifest.json"})
    manifest = check_portable(members)
    request = json.loads(members["request.json"])
    preview = json.loads(members["response.json"])
    events = decode(members["events.jsonl"])
    receipt = json.loads(members["receipt.json"])
    direct = direct_members()
    prior, reference, _, _ = exchange(direct, DIRECT_PREVIEW)
    ordinary, _, _, _ = exchange(direct, DIRECT_SCREEN)
    require(plan_preimage(reference) is not None, "Historical DIRECT preview lacks a plan preimage")
    require(request == prior and request["arguments"].get("preview") is True
            and [event["event"] for event in events] == ["submitted", "plan_ready"],
            "Pilot preview request or solver-free event sequence differs")
    audit = validate_events(events, ordinary, preview, None)
    offsets, receipt_s, startup_s = client_envelope(events, receipt, request)
    require(audit["counters"]["logical_cases_planned"] == len(preview["cases"]) == 151
            and all(value == 0 for name, value in audit["counters"].items() if name != "logical_cases_planned")
            and not audit["unbound_launch"], "Pilot preview has unexpected work or unbound launch roles")
    same_fields = ("configuration", "revision", "cases", "coverage", "gaps", "requirement_gaps", "aliases", "opening",
                   "work_bounds", "installation", "reference", "thresholds", "counts", "methods")
    require(all(preview[key] == reference[key] for key in same_fields), "Pilot roster or physical plan differs from DIRECT")
    actual = preview["resources"]
    expected = reference["resources"]
    require(request["arguments"]["compute"]["cpu_limit"] == 8 and
            (actual["cpu_slots"], actual["workers"], actual["memory_mib"]) == (1, 1, 10508)
            and (expected["cpu_slots"], expected["workers"], expected["memory_mib"]) == (8, 5, 12288)
            and preview["plan_fingerprint"] != reference["plan_fingerprint"],
            "Pilot constrained resource binding differs")
    return dict(schema=SCHEMA, disposition="solver-free constrained proof", archive_sha256=hash_bytes(bundle),
                original_member_sha256=manifest["original_sha256"], portable_member_sha256=manifest["portable_sha256"],
                operator_attested_deployment=manifest["operator_attested_deployment"], observed_host=preview["native_host"],
                direct_artifact_commit=DIRECT_COMMIT, preview_equals_direct_fields=list(same_fields),
                pilot_plan_fingerprint=preview["plan_fingerprint"], direct_plan_fingerprint=reference["plan_fingerprint"],
                requested_compute=request["arguments"]["compute"], pilot_resources=actual, direct_resources=expected,
                event_count=len(events), plan_ready_received_s=offsets[2], preview_received_s=receipt_s,
                client_startup_s=startup_s, counters=audit["counters"], eligible_service_timing_pairs=0)


def main():
    parser = ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    build = modes.add_parser("pack")
    build.add_argument("raw", type=Path)
    build.add_argument("archive", type=Path)
    verify = modes.add_parser("verify")
    verify.add_argument("archive", type=Path)
    verify.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.mode == "pack":
        pack(args.raw, args.archive)
        return
    report = replay(args.archive.read_bytes())
    if args.report:
        require(json.loads(args.report.read_bytes()) == report, "Saved pilot report differs from archive replay")
        print(f"Verified {args.report}")
    else:
        print(json_bytes(report).decode(), end="")


if __name__ == "__main__":
    main()
