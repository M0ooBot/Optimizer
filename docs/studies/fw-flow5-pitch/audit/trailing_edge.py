"""Does flow5's merged trailing-edge node matter? Station 108, two dimensions.

    PYTHONPATH=src:. .venv/bin/python docs/studies/fw-flow5-pitch/audit/trailing_edge.py

"merged" closes the 0.23% chord gap over the last panel, as Surface::makeSideNodes does.
"wedge" removes the same gap evenly along the chord first, so nothing is left to merge.
Writes trailing-edge.csv.
"""
import csv
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from flow5_surface import cosine, side
from panel2d import low_order, section
from variants import NOSE, load

contour = load().contour[108]
wedge = contour.copy()
half = .5 * (contour[0, 1] - contour[-1, 1])
wedge[:NOSE + 1, 1] -= half * contour[:NOSE + 1, 0]
wedge[NOSE:, 1] += half * contour[NOSE:, 0]
rows = []
for name, shape in (("merged", contour), ("wedge", wedge)):
    exact = shape.copy()
    if name == "wedge":
        exact[[0, -1]] = exact[[0, -1]].mean(0)
    rows.append(dict(trailing_edge=name, method="vortex panels, 480", **section(exact)))
    for n in (6, 8, 12, 16, 24, 32, 48, 96, 192):
        up, low = side(shape, cosine(n))
        mesh = np.vstack([up[::-1], low[1:]])
        mesh[[0, -1]] = mesh[[0, -1]].mean(0)
        rows.append(dict(trailing_edge=name, method=f"uniform panels, {n} per side", **low_order(mesh)))
with (HERE / "trailing-edge.csv").open("w", newline="") as file:
    writer = csv.DictWriter(file, list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows({k: f"{v:.6g}" if not isinstance(v, str) else v for k, v in r.items()} for r in rows)
for r in rows:
    print({k: v if isinstance(v, str) else round(float(v), 5) for k, v in r.items()})
