"""Verify the frozen M1 refresh, its saved strips and trim without solvers."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory

from fw_successor_benchmark_replay import check_run
from planeopt.fw_successor_store import read_successor_run


SOURCE = "c39fdf29f8279d7d9eeeb65528e42c3b8e242c1c"
ORDER = [("cold", "on"), ("cold", "off"), ("warm-1", "on"), ("warm-1", "off"),
         ("warm-2", "off"), ("warm-2", "on"), ("warm-3", "on"), ("warm-3", "off")]
REQUIRED = dict(requested_cases=1, scheduled_tasks=1, native_invocations=1, operating_points=1,
                retries=0, lifting_line_attempts=0, trim_iterations=4)


def verify_trace(root, original):
    trace = [json.loads(line) for line in (root / "measurements.jsonl").read_bytes().splitlines()]
    manifest = trace[0]
    if manifest["source_revision"] != SOURCE or manifest["affinity"] != list(range(8)):
        raise ValueError("Source revision or affinity differs from the frozen protocol")
    if set(manifest["math_threads"].values()) != {"1"} or manifest["independent_sample_interval_s"] != 0.1:
        raise ValueError("Unexpected math thread count or sample interval")
    for filename, field in (("benchmark.py", "benchmark_sha256"), ("protocol.md", "protocol_sha256")):
        if sha256((root / filename).read_bytes()).hexdigest() != manifest[field]:
            raise ValueError(f"Manifest hash mismatch for {filename}")
    samples = [entry for entry in trace if "label" in entry]
    if [(entry["label"], entry["capture"]) for entry in samples] != ORDER:
        raise ValueError("Unexpected benchmark request order or count")
    for reference in original:
        if reference["rows"] != 380 or any(reference[key] != original[0][key] for key in
                                           ("state", "totals", "closure", "first_strip", "last_strip")):
            raise ValueError("Original M1 replay references disagree")
    design = root / "flying-wing-1"
    checked = []
    for entry in samples:
        result = entry["result"]
        run_id = result["run_id"]
        saved = read_successor_run(design, run_id)
        case, = saved["cases"]
        loads = case["loads"]
        if any(saved[key] != result[key] for key in ("bindings", "cases", "geometry", "solver_counts", "status")):
            raise ValueError(f"Client and saved result differ for {run_id}")
        if any(result["solver_counts"].get(key) != count for key, count in REQUIRED.items()):
            raise ValueError(f"Unexpected native call counts for {run_id}")
        if result["bindings"]["solver"]["executable_sha256"] != manifest["avl_sha256"]:
            raise ValueError(f"Solver hash mismatch for {run_id}")
        condition = loads["condition"]
        if not (condition["fins"] and condition["speed_ms"] == 12 and condition["power_mode"] == "off"
                and condition["day"] == "warm" and condition["workbook_case"] == "pack_forward"
                and condition["mass_level"] == "expected"):
            raise ValueError(f"Unexpected benchmark condition for {run_id}")
        if any(loads[key] != original[0][key] for key in ("state", "totals", "closure")):
            raise ValueError(f"Trim or closure diverges from original M1 for {run_id}")
        coefficients = loads["totals"]["coefficients"]
        if (abs(coefficients["CLtot"] - loads["state"]["target_cl"]) > 1e-4
                or abs(coefficients["Cmtot"]) > 1e-4):
            raise ValueError(f"Trim exceeds frozen model tolerances for {run_id}")
        if entry["capture"] == "off":
            if entry["events"] or saved["status"] != "inconclusive" or case.get("curves") or saved.get("raw_artifacts"):
                raise ValueError(f"Unexpected capture-off evidence for {run_id}")
            continue
        geometry, provisional = entry["events"]
        if (geometry["event"] != "geometry" or provisional["event"] != "loads"
                or provisional["loads"] != loads or provisional["strip_count"] != 380):
            raise ValueError(f"Missing or inconsistent provisional evidence for {run_id}")
        replayed = check_run(design, run_id)
        if any(replayed[key] != original[0][key] for key in ("first_strip", "last_strip")):
            raise ValueError(f"Saved boundary strips diverge from original M1 for {run_id}")
        checked.append(replayed)
    return dict(schema_version=1, source_revision=SOURCE, attempts=len(samples),
                capture_off_controls=len(samples) - len(checked), recovered_runs=checked, solver_calls=0)


def replay(archive, expected, original):
    if sha256(archive.read_bytes()).hexdigest() != expected:
        raise ValueError("Archive SHA-256 mismatch")
    with TemporaryDirectory() as root, tarfile.open(archive) as bundle:
        bundle.extractall(root, filter="data")
        return verify_trace(Path(root), json.loads(original.read_bytes()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("original", type=Path, help="Original M1 benchmark-replay.json")
    args = parser.parse_args()
    print(json.dumps(replay(args.archive, args.sha256, args.original), indent=2))
