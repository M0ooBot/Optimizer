"""Reproduce the published coverage roster and outcome from sealed compact evidence."""

import argparse
import gzip
from hashlib import sha256
from io import BytesIO
from itertools import islice
import json
from pathlib import Path
import re
import sys


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import coverage_data as coverage  # noqa: E402


TOOL = "16a96668163e6889c39b31e7406435174ec3e3ab"
PINS = {
    "manifest": ("reference/manifest.json", "b2a3bf9141b504d8283217a0e85f5c4951437ab605b67dcfd96de8d9d99fa538"),
    "report": ("screen/report.json", "93a7c69e6cee337e3a31a8db8618775e92bc8544eeb63a733207b625db2d734f"),
    "observer_close": ("screen/observer.json", "7172adac0a2cdd8e22878ad04ec8612ef28a5938a0d139873767846026200b4e"),
    "prepared": ("reference/prepared.json", "44f7d74a5204f6a454a5e517ac13fe25b956bbdf52a3a7e283190b9bf2f58cb7"),
    "operator_primer": ("prepared-review.json", "72a3e2224e18681dda942041f8c43a9f2e83c613786aa316753da87fb9a28a10"),
}
REVIEW = "95b89e16cd61768f2b6339816a15081e67665ff93b4da43f82fb85e0c614e400"
END = "338542983215c8812c5e0d550b997af63e4ec0d73c27eabf44d5ec2d6a0a3c57"
WINDOWS = {"preparation": ["2026-12-17T07:33:43Z", "2026-12-17T07:38:32Z"],
           "replay": ["2026-12-17T07:44:28Z", "2026-12-17T08:03:42Z"]}
OUTCOMES = {"accepted": "matched_earlier_screen", "addition": "matched_added_replay", "omitted": "historical_pair_omitted"}
RECEIPT_KEYS = ("wing", "case", "ordinal", "sequence", "attempt", "raw_only")
OBSERVATION_KEYS = ("samples", "complete_samples", "unknown_affinity_samples", "samples_with_claim_adjusted_headroom",
                    "peak_sampled_tree_rss_mib", "minimum_sampled_headroom_mib", "minimum_sampled_host_available_mib",
                    "missed_scheduled_samples")
require = coverage.require


def digest(raw):
    return sha256(raw).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def gzip_roster(raw):
    output = BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0) as stream:
        stream.write(raw)
    return output.getvalue()


def bound_records(root):
    records = {}
    for key, (name, expected) in PINS.items():
        raw = (root / name).read_bytes()
        require(digest(raw) == expected, f"Original {key} digest mismatch")
        records[key] = json.loads(raw)
    require((root / "tool-revision").read_text().strip() == TOOL, "Original tool revision mismatch")
    require(records["prepared"] == records["operator_primer"], "Preparation receipts differ")
    return records


def observer_receipt(root, closed):
    require(closed["status"] == "tracked_processes_absent" and closed["report_sha256"] == PINS["report"][1],
            "Observer close does not bind the completed replay")
    # Only the schema header and terminal row are needed. The recorded close binds the retained full stream.
    with (root / "observer.jsonl").open("rb") as stream:
        header = json.loads(stream.readline(16384))
        stream.seek(-min(stream.seek(0, 2), 16384), 2)
        tail = stream.read()
    require(tail.endswith(b"\n"), "Incomplete observer end record")
    raw = tail.splitlines(keepends=True)[-1]
    require(digest(raw) == END, "Observer end digest mismatch")
    last = json.loads(raw)
    require(header["schema"] == "fw-m9-resource-sample-v1" and header["budget_mib"] == 12288
            and header["observer_affinity_cpus"] == [closed["observer_cpu"]] == [19]
            and last["record"] == "end" and last["state"] == closed["status"]
            and last["samples"] == 2257 and last["complete_samples"] == 2255
            and last["unknown_affinity_samples"] == last["samples_with_claim_adjusted_headroom"] == 0
            and last["peak_sampled_tree_rss_mib"] == 1223.1796875,
            "Unexpected observer identity, budget, or outcome")
    return {key: last[key] for key in OBSERVATION_KEYS} | dict(state=last["state"], observer_cpu=19,
                sample_interval_ns=header["interval_ns"], recorded_full_stream_sha256=closed["samples_sha256"])


def public_roster(manifest, proof):
    rows = []
    for wing in coverage.WINGS:
        source = manifest["wings"][wing]["source"]["attempt_id"]
        for group, outcome in OUTCOMES.items():
            for row in proof["full_roster"][wing][group]:
                require(re.fullmatch(r"process-[0-9]{4}", row["worker"])
                        and re.fullmatch(r"avl:process-[0-9]{4}:start-[0-9]{4}", row["attempt"])
                        and coverage.original.CASE.fullmatch(row["case"]),
                        "Roster contains an unprojected public identity")
                rows.append(dict(row, historical_request=source, disposition=outcome))
    return sorted(rows, key=lambda row: (coverage.WINGS.index(row["wing"]), row["sequence"]))


def paired_results(manifest, report, roster):
    screen = coverage.read_screen()
    require(report["schema"] == "fw-m9-historical-native-coverage-replay-v1"
            and report["status"] == "exact_native_match" and report["eligible_service_timing"] is False
            and report["executables"] == screen["executables"] and report["runtime_libraries"] == screen["runtime_libraries"]
            and len(report["runtime_libraries"]) == 9 and (report["historical_denominator"], report["previously_accepted"],
            report["proposed_additions"], report["omitted"]) == (511, 20, 36, 455),
            "Wrong replay result or effective binary/library binding")
    references = [row for wing in coverage.WINGS for row in manifest["wings"][wing]["partition"]["addition"]]
    added = [row for row in roster if row["disposition"] == OUTCOMES["addition"]]
    pairs = []
    for i, (ref, checked, row) in enumerate(zip(references, added, report["pairs"], strict=True)):
        expected_order = ["d", "ad"] if i % 2 == 0 else ["ad", "d"]
        rss = row["peak_rss_kib"]
        exact = row["exact"]
        files = ref["files"]
        require(all(ref[key] == checked[key] == row[key] for key in RECEIPT_KEYS)
                and row["order"] == expected_order and exact["operating_points"] == 1 and exact["exit"] == checked["exit"] == 0
                and rss["ad"] > 0 and rss["d"] > 0 and rss["ad"] * 100 <= rss["d"] * 105
                and all(coverage.original.HASH.fullmatch(exact[key]) for key in ("done_sha256", "full_log_sha256"))
                and all(coverage.original.HASH.fullmatch(value) for value in files.values())
                and coverage.original.input_files(files) | coverage.original.REQUIRED_OUTPUTS == files.keys(),
                "Pair differs from the approved original evidence or exact native/RSS gate")
        pairs.append({key: row[key] for key in RECEIPT_KEYS} | dict(historical_request=checked["historical_request"],
                     order=expected_order, peak_rss_kib=rss, exact_native_match=True, original_case=checked["original_case"],
                     complete_fresh_log_sha256=exact["full_log_sha256"], completion_barrier_sha256=exact["done_sha256"],
                     exit=exact["exit"], operating_points=1, historical_native_files=len(files),
                     exact_historical_native_map_sha256=digest(encode(files)),
                     exact_historical_core_sha256={key: files[key] for key in
                                                   coverage.original.REQUIRED_INPUTS | coverage.original.REQUIRED_OUTPUTS}))
    return pairs


def project(root):
    records = bound_records(root)
    manifest, report = records["manifest"], records["report"]
    manifest_sha = PINS["manifest"][1]
    proof = coverage.review_projection(root / "reference", manifest_sha, coverage.DISPOSITION, full_roster=True)
    original_review = (json.dumps(proof, sort_keys=True, allow_nan=False) + "\n").encode()
    require(digest(original_review) == REVIEW and report["manifest_sha256"] == manifest_sha,
            "Independent full-roster review does not bind to the prepared manifest and replay")
    rows = public_roster(manifest, proof)
    require(len(rows) == 511, "Incomplete publication roster")
    roster = encode(dict(schema="fw-m9-historical-native-coverage-roster-v1", historical_attempts=511,
                         manifest_sha256=manifest_sha, reviewed_projection_sha256=REVIEW, rows=rows))
    packed = gzip_roster(roster)
    result = dict(schema="fw-m9-historical-native-coverage-results-v1", status="exact_native_match",
                  tool_revision=TOOL, raw_sha256={key: pin[1] for key, pin in PINS.items()} |
                  dict(reviewed_full_roster=REVIEW, observer_end_line=END), reservation_windows_utc=WINDOWS,
                  source={wing: manifest["wings"][wing]["source"] for wing in coverage.WINGS},
                  proposal=manifest["proposal"], concurrence=manifest["concurrence"], disposition=manifest["disposition"],
                  accepted_screen_projection_sha256=manifest["accepted_screen_projection_sha256"],
                  public_roster_sha256=digest(roster), public_roster_gzip_sha256=digest(packed),
                  partition=proof["partition"], analytical_stops=proof["analytical_stops"], powered_failures=proof["powered_failures"],
                  historical_pitch=proof["historical_pitch"], pairs=paired_results(manifest, report, rows),
                  executables=report["executables"], runtime_libraries=report["runtime_libraries"],
                  observer=observer_receipt(root, records["observer_close"]),
                  resources=dict(sequential_fresh_processes=72, avl_cpu=0, math_threads=1, address_space_limit_mib=12288),
                  prepared_logical_bytes=records["prepared"]["staged_logical_bytes"],
                  eligible_service_timing=False)
    return {"roster.json.gz": packed, "results.json": (json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()}


def public_progress(packed, wing):
    with gzip.GzipFile(fileobj=BytesIO(packed)) as stream:
        campaign = json.loads(next(stream))
        require(campaign["workload"] == wing and campaign["original_audit_sha256"] == coverage.PUBLIC_PINS[wing][1],
                "Public progress does not bind the registered audit")
        for line in stream:
            metadata = json.loads(line)
            progress = islice(stream, metadata["progress_records"])
            if metadata["id"] == coverage.run_id(wing):
                require(metadata["round"] == "warm-1" and metadata["arm"] == "d", "Unexpected historical attempt")
                return {event["sequence"]: event for event in (json.loads(item)["event"] for item in progress)}
            for _ in progress:
                pass
    raise ValueError("Historical warm direct progress absent")


def verify_public(directory):
    result = json.loads((directory / "results.json").read_bytes())
    packed = (directory / "roster.json.gz").read_bytes()
    decoded = gzip.decompress(packed)
    roster = json.loads(decoded)
    rows = roster["rows"]
    require(digest(packed) == result["public_roster_gzip_sha256"] and digest(decoded) == result["public_roster_sha256"]
            and roster["manifest_sha256"] == PINS["manifest"][1]
            and roster["reviewed_projection_sha256"] == result["raw_sha256"]["reviewed_full_roster"] == REVIEW
            and len(rows) == roster["historical_attempts"] == 511 and result["eligible_service_timing"] is False,
            "Public roster checksum, size or evidence binding differs")
    screen = coverage.read_screen()
    require(result["executables"] == screen["executables"] and result["runtime_libraries"] == screen["runtime_libraries"],
            "Public outcome differs from the exact reviewed executable and runtime-library bindings")
    partitions = {}
    for wing in coverage.WINGS:
        source = result["source"][wing]
        evidence = coverage.M9 / "timing" / wing
        wire_sha, audit_sha = coverage.PUBLIC_PINS[wing]
        wire = coverage.original.bound_bytes(evidence, "wire.jsonl.gz", wire_sha)
        audit = json.loads(coverage.original.bound_bytes(evidence, "report.json", audit_sha))
        events = public_progress(wire, wing)
        ledger = [row for row in rows if row["wing"] == wing]
        groups = coverage.partition(ledger, wing, screen["pairs"])
        partitions[wing] = groups
        require({key: len(group) for key, group in groups.items()} == result["partition"][wing]
                and all(row["disposition"] == OUTCOMES[key] for key, group in groups.items() for row in group)
                and {row["sequence"] for row in ledger} == {event["sequence"] for event in events.values()
                    if event["event"] == "native_started" and event.get("method") == "avl"}
                and len({row["reap_sequence"] for row in ledger}) == len(ledger) == source["native_count"],
                "Public progress does not reconcile to the complete warm direct roster")
        for row in ledger:
            start, end = events[row["sequence"]], events[row["reap_sequence"]]
            require(row["historical_request"] == source["attempt_id"] == coverage.run_id(wing)
                    and start["event"] == "native_started" and end["event"] == "native_finished"
                    and all(event["attempt_id"] == row["attempt"] and event["worker_pid"] == row["worker"]
                            and event["case_id"] == row["case"] and str(event["operating_point"]) == row["ordinal"]
                            and event["command_sha256"] == row["command_sha256"]
                            and event["lattice_sha256"] == row["deck_sha256"] for event in (start, end))
                    and end["point_returned"] == row["returned"] and end["returncode"] == row["exit"]
                    and end["status"] == row["status"] and not row["retry"],
                    "Public AVL start, reap, case, worker, deck or exit differs")
        require(coverage.historical_pitch(wing, audit, groups) == result["historical_pitch"][wing],
                "Historical physical pitch membership differs")
        if wing == "b06":
            accounted = {event["case_id"]: event for event in events.values() if event["event"] == "case_accounted"}
            for row in result["analytical_stops"]:
                end = events[row["sequence"]]
                require(end["event"] == "case_accounted" and end["case_id"] == row["case"] and end["reason"] == row["reason"]
                        and row["native_starts"] == 0 and not any(entry["case"] == row["case"] for entry in ledger),
                        "Analytical stop disagrees with public accounting")
            require({row["case"] for row in result["analytical_stops"]} == set(coverage.STOPS)
                    and {row["case"] for row in result["powered_failures"]} == set(coverage.POWERED_FAILURES),
                    "Public results omit a registered B06 signed failure")
            for row in result["powered_failures"]:
                native, = (entry for entry in groups["addition"] if entry["case"] == row["case"])
                case = accounted[row["case"]]
                require(row["ordinal"] == native["ordinal"] and row["raw_only"] == native["raw_only"]
                        and row["native_starts"] == 1 and native["returned"] and native["exit"] == 0
                        and row["reason"] == case["reason"] and row["original_status"] == case["status"]
                        and case["support"] == "direct" and row["assessment"] == "fail",
                        "Powered signed failure differs from public native exit or scientific accounting")
    additions = [row for wing in coverage.WINGS for row in partitions[wing]["addition"]]
    for row, pair in zip(additions, result["pairs"], strict=True):
        rss = pair["peak_rss_kib"]
        files = pair["exact_historical_core_sha256"]
        require(all(row[key] == pair[key] for key in RECEIPT_KEYS)
                and pair["exact_native_match"] is True and pair["operating_points"] == 1 and pair["exit"] == row["exit"]
                and rss["d"] > 0 and rss["ad"] > 0 and rss["ad"] * 100 <= rss["d"] * 105
                and files["airplane.avl"] == row["deck_sha256"] and files["commands.txt"] == row["command_sha256"],
                "Public result does not match the registered added pair or RSS gate")
    print("Verified 511 public AVL identities and dispositions, 33 pitch roles, and 36 reported pair bindings")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("local_root", nargs="?", type=Path, help="Private root containing the completed coverage replay metadata")
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument("--write", type=Path, help="Write both path-free files into an existing directory")
    options.add_argument("--verify", type=Path, help="Compare both existing public files with the sealed local metadata")
    options.add_argument("--verify-public", type=Path, help="Check path-free outcomes against the sealed public ledgers")
    args = parser.parse_args()
    if args.verify_public:
        require(args.local_root is None, "Public verification takes only the public results directory")
        return verify_public(args.verify_public)
    require(args.local_root is not None, "Supply the completed private replay root")
    for name, raw in project(args.local_root).items():
        if args.verify:
            found = (args.verify / name).read_bytes()
            # A checkout may convert the human-readable JSON line endings.
            if name.endswith(".json"):
                found = found.replace(b"\r\n", b"\n")
            require(found == raw, f"Public {name} differs from the sealed metadata")
        else:
            with (args.write / name).open("xb") as out:
                out.write(raw)
    print("Verified the 511 historical dispositions and 36 exact additions" if args.verify
          else "Wrote the path-free roster and results")


if __name__ == "__main__":
    main()
