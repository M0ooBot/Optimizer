"""Replay the archived B19 continuation paths using the pinned VSM adapter."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter

for variable in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMBA_NUM_THREADS"):
    os.environ[variable] = "1"

import numpy as np

from replay import digest, write_json


ASCENDING = [0.0, 2.0, 4.0]
DESCENDING = [20.0, 19.0, 18.0, 17.0, 16.0, 15.0, 14.0, 13.0, 12.0, 10.0, 8.0, 6.0, 4.0]
SOURCE = "a2a91cb02c05cef4c0201dfe2a666eba8e941f0f"
BUNDLE_SHA = "beebb555e44a272a3266bcb33aaa7a2f5f381c6ee3502d46c06f886f9da2c267"


def request_key(basis, direction, alpha, history, gamma) -> str:
    """Bind one continuation state to its initialization and predecessor keys."""
    values = {
        "basis": basis, "direction": direction, "alpha": alpha,
        "history": history,
        "initial_gamma": None if gamma is None else hashlib.sha256(
            np.asarray(gamma, dtype="<f8").tobytes()
        ).hexdigest(),
    }
    encoded = json.dumps(values, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def solve(bundle, directions, dispatch):
    from common import NU, RHO, SPEED, b19_geometry, json_ready
    from polars import PolarTable
    from vsm_probe import VsmProbe

    geometry = b19_geometry(bundle)
    assert geometry.source_sha == BUNDLE_SHA, geometry.source_sha
    basis = {"solver_source": SOURCE, "sections_sha256": geometry.source_sha,
             "panels_half": 32, "leg_direction": "rib", "speed_ms": SPEED,
             "reference_m": [0, 0, 0], "density": RHO, "kinematic_viscosity": NU,
             "max_gamma_iterations": 2000, "max_reynolds_refreshes": 8, "deflection_deg": 0}
    start = perf_counter()
    table = PolarTable(geometry, 0.0)
    rows = []
    for direction in directions:
        path = ASCENDING if direction == "ascending" else DESCENDING
        probe = VsmProbe(geometry, table, 32, (0, 0, 0))
        history = []
        track = []
        for alpha in path:
            key = request_key(basis, direction, alpha, history, probe.gamma)
            assert key not in dispatch
            summary, _ = probe.solve(alpha, SPEED)
            result = json.loads(json.dumps(summary, default=json_ready))
            dispatch[key] = result
            track.append({"angle": alpha, "key": key, "history": list(history),
                          "initialization": "fresh" if not history else "previous_gamma", **result})
            history.append(key)
        rows.append({"direction": direction, "rows": track})
    return {"basis": basis, "tracks": rows, "wall_seconds": perf_counter() - start}


def main(args):
    args.output.mkdir()
    combined = solve(args.bundle, ("ascending", "descending"), {})
    write_json(args.output / "reused-process.json", combined)
    for direction in ("ascending", "descending"):
        reference = args.output / f"fresh-{direction}.json"
        command = [sys.executable, __file__, "--bundle", str(args.bundle), "--fresh-json",
                   str(reference), "--direction", direction]
        log = args.output / f"fresh-{direction}.log"
        with log.open("wb") as output:
            subprocess.run(command, check=True, timeout=420, stdout=output, stderr=subprocess.STDOUT)
    comparison = {}
    for replay in combined["tracks"]:
        direction = replay["direction"]
        clean = json.loads((args.output / f"fresh-{direction}.json").read_text())["tracks"][0]
        assert len(clean["rows"]) == len(replay["rows"])
        for a, b in zip(replay["rows"], clean["rows"], strict=True):
            assert a["key"] == b["key"] and a["status"] == b["status"], (a, b)
            assert abs(a["lift_n"] - b["lift_n"]) <= 2e-5, (a, b)
        comparison[direction] = {"lift_n": replay["rows"][-1]["lift_n"],
                                 "four_degree_key": replay["rows"][-1]["key"],
                                 "compared_points": len(replay["rows"])}
    comparison["distinct_histories"] = (
        comparison["ascending"]["four_degree_key"] != comparison["descending"]["four_degree_key"]
    )
    comparison["angle_only_aliases"] = (
        combined["tracks"][0]["rows"][-1]["angle"] == combined["tracks"][1]["rows"][-1]["angle"]
    )
    comparison["matches_archived_rounding"] = {
        direction: round(comparison[direction]["lift_n"], 3) == round_anchor
        for direction, round_anchor in (("ascending", 2.413), ("descending", 2.329))
    }
    comparison["packages"] = {
        name: importlib.metadata.version(name) for name in (
            "vsm", "numpy", "scipy", "numba", "aerosandbox", "neuralfoil"
        )
    }
    from VSM.core import Solver
    comparison["vsm_solver_sha256"] = digest(Path(Solver.__file__))
    write_json(args.output / "comparison.json", comparison)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--fresh-json", type=Path)
    parser.add_argument("--direction", choices=("ascending", "descending"))
    args = parser.parse_args()
    sys.path[:0] = ["src", "tools/aero29/adapters"]
    if args.fresh_json:
        write_json(args.fresh_json, solve(args.bundle, (args.direction,), {}))
    else:
        main(args)
