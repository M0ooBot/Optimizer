"""Carry the two-dimensional section differences into three dimensions with AVL.

    PYTHONPATH=src:. .venv/bin/python docs/studies/fw-flow5-pitch/avl/run_adjusted.py WORK

Same binary, mesh and state as run_avl.py. These are diagnostic lattices, not proposals:
  claf1     full, with the CLAF cards set to 1 (AeroSandbox writes 1 + 0.77 t/c)
  as-built  the surface flow5 makes from the neutral deck (audit/flow5-as-built.npz), at the 191 stations
  thick     full, each section's zero-lift incidence and Cm0 moved from AVL's lattice value to the
            inviscid value of its real contour (audit/sections-all.csv)
  mesh8     the same, moved to the value of an 8 + 8 uniform-panel section like flow5's mesh
  mesh24    the same with 24 + 24 panels
  *-claf1   the other thin variants with CLAF 1
strip_correction() adds the change of dCm/dCL, which a lattice cannot take as an input.
"""
from concurrent.futures import ThreadPoolExecutor
import csv
from dataclasses import replace
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent / "audit")]
from run_avl import save, solve, summary
from sections_lattice import lattice
from variants import NOSE, load

ROUTES = {"thick": "source_contour_panel", "mesh8": "uniform_8_per_side", "mesh24": "uniform_24_per_side"}
with (HERE.parent / "audit/sections-all.csv").open() as file:
    SECTIONS = [{k: float(v) for k, v in r.items()} for r in csv.DictReader(file)]


def adjusted(route):
    g = load()
    twist, contour = g.twist_deg.copy(), g.contour.copy()
    for i, row in enumerate(SECTIONS):
        # One twist and one cos(2 theta) camber-slope mode reach both targets.
        mode = lattice(lambda x: np.cos(2 * np.arccos(1 - 2 * x)), row["claf"], small=True)
        want = {k: row[f"{route}_{k}"] - row[f"avl_camber_lattice12_{k}"] for k in ("zero_lift_deg", "cm0")}
        size = want["cm0"] / mode["cm0"]
        twist[i] -= want["zero_lift_deg"] - size * mode["zero_lift_deg"]
        c = 1 - 2 * np.clip(contour[i, :, 0], 0, 1)
        contour[i, :, 1] += size * .5 * (c - 2 / 3 * c ** 3 - 1 / 3)
    return replace(g, name="", twist_deg=twist, contour=contour)


def strip_correction(folder, route):
    """Change of aircraft Cm from sections whose aerodynamic centre is not where the lattice puts it."""
    g = load()
    total = 0.
    for line in (folder / "strips.txt").read_text().splitlines():
        cells = line.split()
        if len(cells) == 15 and cells[0].isdigit():
            y, z, chord, area, cl = float(cells[2]), float(cells[3]), float(cells[4]), float(cells[5]), float(cells[9])
            k = np.clip(np.searchsorted(g.le[:, 1], abs(y)) - 1, 0, len(g.le) - 2)
            edge = g.le[k + 1, 1:] - g.le[k, 1:]
            change = SECTIONS[k][f"{route}_dcm_dcl"] - SECTIONS[k]["avl_camber_lattice12_dcm_dcl"]
            total += change * cl * chord * area * edge[0] / np.linalg.norm(edge)
    return total / g.area / g.mac


if __name__ == "__main__":
    work = Path(sys.argv[1]).resolve()
    built = np.load(HERE.parent / "audit/flow5-as-built.npz")
    shapes = {"claf1": (load(), dict(claf=1.)),
              **{f"{n}-claf1": (load(n), dict(claf=1.)) for n in ("bare", "nocamber", "notwist", "plain")},
              "as-built": (replace(load(), **{k: built[k] for k in ("le", "chord", "twist_deg", "contour")}), {}),
              **{k: (adjusted(v), {}) for k, v in ROUTES.items()}}
    jobs = [(f"{name}-a{a}", replace(g, name=name), float(a), options)
            for name, (g, options) in shapes.items() for a in (2, 4, 6, 8)]
    with ThreadPoolExecutor(5) as pool:
        rows = list(pool.map(lambda j: solve(work, *j[:3], **j[3]), jobs))
    for r in rows:
        r["Cm_strip_correction"] = strip_correction(work / r["case"], ROUTES[r["variant"]]) if r["variant"] in ROUTES else 0.
    save(HERE / "adjusted.csv", rows)
    print(*summary(rows), sep="\n")
