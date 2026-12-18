"""Verify the archived M1 evidence with the public solver-free readers."""
import argparse
from hashlib import sha256
import json
from math import fsum
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory

from planeopt.fw_successor_store import read_successor_curve, read_successor_raw, read_successor_run


def check_run(design, run_id):
    index = read_successor_run(design, run_id)
    case, = index["cases"]
    case_id = case["case_id"]
    curve, = case["curves"]
    rows = []
    for page in range(len(curve["pages"])):
        rows.extend(read_successor_curve(design, run_id, case_id, page=page)["rows"])
    if (len(rows) != 380 or index["status"] != "completed" or case["status"] != "completed"
            or any(row["strip_id"] != n for n, row in enumerate(rows, 1))):
        raise ValueError(f"Unexpected saved case or strip coverage for {run_id}")
    for raw in index["raw_artifacts"]:
        read_successor_raw(design, run_id, case_id, raw["artifact_id"], length=1)
    loads = case["loads"]
    closure = loads["closure"]
    for axes in ("body", "wind"):
        components = zip(*(row[f"force_{axes}_n"] for row in rows), strict=True)
        integrated = [fsum(values) for values in components]
        residuals = (abs(a - b) for a, b in zip(integrated, loads["totals"][f"force_{axes}_n"], strict=True))
        if max(residuals) > closure["tolerance_n"]:
            raise ValueError(f"Saved strip force closure failed for {run_id}: {axes}")
    snapshot = Path(index["result_path"]).parent / "inputs"
    for name, expected in index["bindings"]["snapshot_hashes"].items():
        if sha256((snapshot / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Input snapshot mismatch for {run_id}: {name}")
    return dict(run_id=run_id, case_id=case_id, pages=len(curve["pages"]), rows=len(rows),
                raw_objects=len(index["raw_artifacts"]), bound_inputs=len(index["bindings"]["snapshot_hashes"]),
                totals=loads["totals"], state=loads["state"], closure=closure,
                first_strip=rows[0], last_strip=rows[-1])


def replay(archive, expected):
    if sha256(archive.read_bytes()).hexdigest() != expected:
        raise ValueError("Archive SHA-256 mismatch")
    with TemporaryDirectory() as root, tarfile.open(archive) as bundle:
        bundle.extractall(root, filter="data")
        design = Path(root) / "flying-wing-1"
        return [check_run(design, path.name) for path in sorted((design / "runs").iterdir())]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("sha256")
    args = parser.parse_args()
    print(json.dumps(replay(args.archive, args.sha256), indent=2))


if __name__ == "__main__":
    main()
