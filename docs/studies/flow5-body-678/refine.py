"""Added after review. Strips and chordwise panels refined separately and together, without a tail. Writes refinement.csv.

usage: refine.py RUN_DIR       one solve at a time, up to about 4 GB

Body-axis wake, 9 mm body. dCm/dCL is taken as in compare.py: predictions at the tunnel's 0 and 4 degree points.
"""
import csv
import sys
from pathlib import Path

import numpy as np

import mesh as M
from compare import old
from gates import solve

HERE = Path(__file__).resolve().parent
ALPHAS = np.arange(-4., 9., 2.)
CASES = {"mid_set4_tail_off_no_fillet": 4, "wing_alone": 0, "mid_tail_off_no_fillet": 0}
SIZES = ((1, 16), (2, 32), (4, 16))     # strips relative to the coarse mesh, chordwise panels a side


def main(out):
    seen, rows = old.measured(), []
    for name, setting in CASES.items():
        p = np.array([seen[name][a] for a in (0, 4)])
        for refine, chord in SIZES:
            t = solve(out, name, [(0, a - setting) for a in ALPHAS], M.Size(refine=refine, chord=chord))
            cl, cm = (np.interp(p[:, 0], ALPHAS, [r[k] for r in t]) for k in ("CL_wake", "Cm"))
            rows.append(dict(configuration=name, strips=refine, chord_panels=chord, dCm_dCL=round(old.slope(cl, cm), 5),
                             measured=round(old.slope(p[:, 1], p[:, 2]), 5), CL_per_degree=round(old.slope(p[:, 0], cl), 5),
                             dCm_per_degree=round(old.slope(p[:, 0], cm), 6),
                             pressure_less_wake_lift_at_8=round(t[-1]["CL"] - t[-1]["CL_wake"], 5)))
            print(rows[-1], flush=True)
            with (HERE / "refinement.csv").open("w", newline="") as f:
                writer = csv.DictWriter(f, rows[0], lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
