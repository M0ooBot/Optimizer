"""Capture one frozen M2 AVL reference case or replay its saved raw evidence."""

import argparse
from dataclasses import replace
import json
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

import numpy as np

from planeopt.fw_successor_avl import FixedAVLState, enrich_avl
from planeopt.fw_successor_native import NativeResult, prepare_native, run_native
from planeopt.mvp_controls import AVL_CLAF_THICKNESS


CASES = ("trim", "trim-repeat", "fixed-trim", "transfer", "roll-positive", "roll-negative",
         "alpha3", "alpha5", "alpha7", "mesh6", "b06-trim", "archive-bare4")


def save(directory, prepared, result, elapsed):
    directory.mkdir(parents=True, exist_ok=True)
    for name, body in result.artifacts.items():
        (directory / name).write_bytes(body)
    record = dict(loads=result.loads, counts=result.counts, geometry=prepared.geometry,
                  bindings=prepared.bindings, case_elapsed_s=elapsed)
    (directory / "record.json").write_text(json.dumps(record, allow_nan=False))
    reference = enrich_avl(prepared, result)
    (directory / "reference.json").write_text(json.dumps(reference, allow_nan=False))


def replay(directory):
    record = json.loads((directory / "record.json").read_text())
    artifacts = {path.name: path.read_bytes() for path in directory.iterdir()
                 if path.is_file() and path.name not in ("record.json", "reference.json")}
    return enrich_avl(SimpleNamespace(geometry=record["geometry"]),
                      NativeResult(record["loads"], artifacts, record["counts"]))


def run(args):
    from planeopt.atmosphere import Atmosphere
    from planeopt.fw_successor_avl import run_fixed_avl

    started = perf_counter()
    args.output.mkdir(parents=True, exist_ok=True)
    bare = args.case == "archive-bare4"
    b06 = args.case == "b06-trim"
    prepared = prepare_native(args.b06_design if b06 else args.b19_design, "b06" if b06 else "b19",
                              catalog_dir=args.catalog, avl_command=args.avl, fins=not bare,
                              claf=AVL_CLAF_THICKNESS)
    match args.case:
        case case if case in ("trim", "trim-repeat", "b06-trim"):
            result = run_native(prepared, args.output)
        case case if case in ("fixed-trim", "transfer"):
            seed = json.loads((args.stock_trim / "record.json").read_text())["loads"]["state"]
            target = None if case == "fixed-trim" else tuple(np.asarray(seed["cg_xyz_m"]) + [.018, .007, -.012])
            result = run_fixed_avl(prepared, FixedAVLState(seed["alpha_deg"], seed["pitch_deg"], reference_xyz_m=target),
                                   args.output)
        case case if case in ("roll-positive", "roll-negative"):
            roll = 4. if case == "roll-positive" else -4.
            result = run_fixed_avl(prepared, FixedAVLState(5., -2., roll), args.output)
        case case if case in ("alpha3", "alpha5", "alpha7", "mesh6"):
            alpha = 5. if case == "mesh6" else float(case[-1])
            panels = 6 if case == "mesh6" else None
            result = run_fixed_avl(prepared, FixedAVLState(alpha, -2., chordwise_panels=panels), args.output)
        case case if case == "archive-bare4":
            baseline = json.loads(args.archived_manifest.read_text())["issue_baseline"]
            air = Atmosphere.from_provenance(baseline["atmosphere"])
            speed = baseline["speed_m_s"]
            prepared.avl.op_point.velocity = speed
            prepared.avl.op_point.atmosphere = air.asb()
            condition = dict(prepared.geometry["condition"], speed_ms=speed, pressure_pa=air.pressure_pa,
                             temperature_k=air.temperature_k, density_kg_m3=air.rho, phase="historical replay")
            prepared = replace(prepared, geometry=dict(prepared.geometry, condition=condition))
            result = run_fixed_avl(prepared, FixedAVLState(4., reference_xyz_m=(0., 0., 0.)), args.output)
        case _:
            raise ValueError("Unexpected AVL case")
    elapsed = perf_counter() - started
    save(args.output, prepared, result, elapsed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=(*CASES, "offline"))
    parser.add_argument("output", type=Path)
    for name in ("b19-design", "b06-design", "catalog", "archived-manifest", "stock-trim", "avl"):
        parser.add_argument(f"--{name}", type=Path)
    args = parser.parse_args()
    if args.case == "offline":
        reference = replay(args.output)
        stored = json.loads((args.output / "reference.json").read_text())
        if reference != stored:
            raise ValueError("Offline AVL evidence did not round-trip")
        print(json.dumps(dict(strips=len(reference["moment"]["strips"]), native_invocations=0)))
    else:
        run(args)


if __name__ == "__main__":
    main()
