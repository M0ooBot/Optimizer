"""Recheck the archived bare B19 condition without starting OpenFOAM."""

from argparse import ArgumentParser
from datetime import datetime, timedelta
import json
from pathlib import Path
import shutil

from tools import fw_m4_cfd_replay as m4
from tools.fw_m5_avl_pivots import digest, write_json
from tools.fw_m5_velocity import CPU, check_case, invoke


CANDIDATE = "d447a86d1cfeda671a76523477fd2034b241d58393d36061deacf54ff455ebba"
M4_STUDY = m4.PINNED.parent
PINS = {"stock": m4.STOCK_AVL, "private": CANDIDATE}


def baseline(reference):
    expected, _ = m4.native_avl(reference)
    _, native, _, _, cfd_hashes = m4.load_historical()
    meshes = tuple(native[name] for name in m4.CFD)
    historical = json.loads((M4_STUDY / "span-results.json").read_bytes())
    comparator = m4.compare(expected, meshes)
    if comparator != historical["current"]["against_cfd"] or cfd_hashes != historical["hashes"]:
        raise ValueError("Both OpenFOAM comparisons must reproduce the published M4 evidence")
    return comparator, meshes, cfd_hashes


def captured_curve(folder, reference):
    # The verified M4 record supplies geometry and physical conditions. Each arm
    # independently reparses its own byte-checked native loads and CPOML.
    context = json.loads((reference / "record.json").read_bytes())
    artifacts = {
        file.name: (folder / file.name).read_bytes()
        for file in reference.iterdir() if file.name not in {"record.json", "reference.json"}
    }
    case, strips = m4.recover_avl(context, artifacts)
    if len(strips) != 308 or {strip["surface"] for strip in strips} != {"wing left", "wing right"}:
        raise ValueError("Captured AVL arms must retain both bare surfaces and 308 strips")
    loads = []
    for strip in strips:
        left, right = sorted(1000 * strip[name][1] for name in ("edge_start_xyz_m", "edge_end_xyz_m"))
        loads.append(m4.Strip(left, right, -strip["force_wind_n"][2]))
    return m4.Curve(case, tuple(sorted(loads, key=lambda strip: strip.left)), m4.EXPECTED)


def replay(reference, root):
    expected, meshes, cfd_hashes = baseline(reference)
    arms = {}
    previous_end = None
    for arm, pin in PINS.items():
        folder = root / arm
        measurements = check_case(folder, reference, pin)
        record = json.loads((folder / "run.json").read_bytes())
        start = datetime.fromisoformat(record["start"])
        if previous_end is not None and start < previous_end:
            raise ValueError("Stock and private cross-checks were out of order or overlapped")
        previous_end = start + timedelta(seconds=measurements["seconds"])
        curve = captured_curve(folder, reference)
        against_cfd = m4.compare(curve, meshes)
        if against_cfd != expected:
            raise ValueError(f"{arm} differs from the matched M4 comparison on the archived grids")
        arms[arm] = dict(process_starts=1, operating_points=1, retries=0, solver_sha256=pin, **measurements,
                         native_summary=curve.summary(), against_cfd=dict(zip(m4.CFD, against_cfd["differences"], strict=True)),
                         common_edges_mm=against_cfd["common_edges_mm"])
    return dict(schema="fw-m5-bare-b19-pair-v1", arms=arms, openfoam_calls=0, lifting_line_calls=0,
                cfd_source=m4.REV, cfd_hashes=cfd_hashes)


def run(reference, root, candidate):
    baseline(reference)
    stock = Path(shutil.which("avl")).resolve()
    binaries = {"stock": stock, "private": candidate.resolve()}
    if any(digest(path) != PINS[arm] for arm, path in binaries.items()):
        raise ValueError("Unexpected stock or isolated private binary")
    root.mkdir()
    for arm, binary in binaries.items():
        invoke(root / arm, reference, binary, CPU)
    write_json(root / "report.json", replay(reference, root))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    subparsers = {mode: modes.add_parser(mode) for mode in ("reference", "run", "replay")}
    for mode, arguments in subparsers.items():
        arguments.add_argument("reference", type=Path)
        if mode != "reference":
            arguments.add_argument("output", type=Path)
    subparsers["run"].add_argument("candidate", type=Path)
    opts = parser.parse_args()
    if opts.mode == "run":
        run(opts.reference.resolve(), opts.output.resolve(), opts.candidate)
    elif opts.mode == "reference":
        baseline(opts.reference)
        print("Verified the original M4 comparisons on both OpenFOAM grids.")
    else:
        actual = replay(opts.reference, opts.output)
        if actual != json.loads((opts.output / "report.json").read_bytes()):
            raise ValueError("Saved bare comparison changed during replay")
        print("Verified both fresh AVL arms against the archived OpenFOAM grids.")
