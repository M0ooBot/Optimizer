"""How AVL's CLAF card changes a section, by lattice size. Station 108's camber, two dimensions.

    PYTHONPATH=src:. .venv/bin/python docs/studies/fw-flow5-pitch/audit/claf.py

Uses the true mean line, so camber input error plays no part. Writes claf.csv.
"""
import csv
from pathlib import Path
import sys

import numpy as np
from scipy.interpolate import CubicSpline

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from panel2d import section
from sections_lattice import lattice
from variants import load, split

contour = load().contour[108]
x, camber, thickness = split(contour)
spline = CubicSpline(np.arccos(np.clip(1 - 2 * x, -1, 1)), camber)
slope = lambda at: 2 * spline(np.arccos(1 - 2 * at), 1) / np.sin(np.arccos(1 - 2 * at))
claf = 1 + .77 * thickness.max()
rows = [dict(method="lattice", claf=c, chordwise=n, **lattice(slope, c, n)) for c in (1., claf) for n in (1, 6, 12, 24, 96, 384)]
rows.append(dict(method="vortex panels on the real contour", claf="", chordwise=480, **section(contour)))
with (HERE / "claf.csv").open("w", newline="") as file:
    writer = csv.DictWriter(file, list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows({k: f"{v:.6g}" if isinstance(v, float) else v for k, v in r.items()} for r in rows)
for r in rows:
    print({k: round(float(v), 5) if isinstance(v, float) else v for k, v in r.items()})
