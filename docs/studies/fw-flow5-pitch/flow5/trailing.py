"""Follow-up runs asked for by the audit: a sharp trailing edge, and 'plain' without its fins. Thick mode.

usage, from the worktree root, after solve.py (finished runs in RUN_DIR are reused):
    PYTHONPATH=src:. .venv/bin/python docs/studies/fw-flow5-pitch/flow5/trailing.py TOOL_DIR RUN_DIR

EXPECTATION, written before the runs, from ../audit/trailing-edge.csv (two dimensions, station 108):
- sharp minus blunt section Cm0 is +0.0002, +0.0006 and +0.0008 at 8, 24 and 32 panels per side, and it is
  still only +0.0016 at 48. So the aircraft Cm at CL 0.306 should move by less than about +0.001 up to 32
  panels, for full and notwist alike. The loss of Cm0 at 8 panels should remain with a sharp edge.
- If blunt closure stops convergence in flow5 too, blunt should flatten from 32 to 48 while sharp keeps rising.
- plain-bare is a flat, untwisted, symmetric wing, so its Cm0 should be zero to about 1e-4. If so, the
  -0.003 of plain comes from the finned geometry (thickness of an asymmetric shape), not from the wing mesh.

Writes trailing.csv.
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np

from circulation import coefficients
from solve import BASE, HERE, label, polar_rows, solve

# 16, 20 and 28 were added after the sharp 32 result came out irregular; they were not part of the plan above.
RUNS = [dict(variant=v, chord=c) for v in ("full", "full-sharp", "notwist", "notwist-sharp")
        for c in (8, 16, 20, 24, 28, 32, 48)]
RUNS += [dict(variant=v, chord=c) for v in ("plain", "plain-bare") for c in (8, 24)]
CL = .306


def main(tool, out):
    solve(tool, out, RUNS)
    results = []
    for run in RUNS:
        folder = out / label(run)
        row = dict(variant=run["variant"], span=BASE["span"], chord=run["chord"])
        if json.loads((folder / "worker.json").read_text())["status"] != "exported":
            assert "vortex core size" in (folder / "log.txt").read_text()
            results.append(dict(row, note="refused by flow5: smallest panel under 50 vortex core radii"))
            print(results[-1])
            continue
        polar, rows = polar_rows(folder), coefficients(folder)
        cl, cm, a, ring = (np.array(x) for x in ([p["CL"] for p in polar], [p["Cm"] for p in polar],
                                                 [p["α (°)"] for p in polar], [r["Cm"] for r in rows]))
        at = lambda y, x=CL: float(np.polyval(np.polyfit(cl, y, 2), x))
        results.append(dict(row, **{k: f"{v:.5f}" for k, v in dict(
            dCL_dalpha_per_deg=np.polyfit(a, cl, 1)[0], alpha0_deg=at(a, 0), Cm0=at(cm, 0), Cm_at_CL_0p306=at(cm),
            alpha_at_CL_0p306=at(a), dCm_dCL=np.polyfit(cl, cm, 1)[0],
            Cm_circulation_at_CL_0p306=at(ring)).items()}, note=""))
        print(results[-1])
    with (HERE / "trailing.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, results[0], lineterminator="\n", restval="")
        writer.writeheader()
        writer.writerows(results)


if __name__ == "__main__":
    main(*(Path(p).resolve() for p in sys.argv[1:3]))
