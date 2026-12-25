"""Two-dimensional zero-lift incidence and quarter-chord Cm of the B19 sections, by six routes.

    PYTHONPATH=src:. .venv/bin/python docs/studies/fw-flow5-pitch/audit/sections.py NATIVE AVLSRC DECK WORK

NATIVE  extracted docs/studies/fw-flow-b/native.tar.gz
AVLSRC  build-kit/AVL3.52rel09032025/src from m2/avl-evidence.tar.gz (compiled into WORK with gfortran)
DECK    an AVL deck folder of the full variant, WORK/full-a4-c12 of avl/run_avl.py
Run geometry.py first. Writes sections.csv, camber-slope.csv and sections-all.csv.
"""
import csv
from pathlib import Path
import re
import subprocess
import sys

import numpy as np
from scipy.interpolate import CubicSpline

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from flow5_surface import cosine, side
from panel2d import low_order, section, thin
from sections_lattice import lattice
from planeopt.fw_successor_flow_deck import STATIONS
from variants import NOSE, load, split

native, source, deck, work = (Path(a).resolve() for a in sys.argv[1:5])
FOILS = [np.loadtxt(native / "neutral-12/foils" / f"B19-s{k:02d}.dat", skiprows=1) for k in range(len(STATIONS))]
SHOW = (0, 55, 108, 131, 142, 166, 184)
work.mkdir(parents=True, exist_ok=True)
tool = work / "avlcamber"
# -fdefault-real-8 is how the archived stock executable was built (double-precision real).
subprocess.run(["gfortran", "-O", "-std=legacy", "-w", "-fdefault-real-8", "-o", tool, HERE / "avlcamber.f",
                *(source / f for f in ("airutil.f", "spline.f", "sgutil.f", "userio.f"))], check=True)


def avl_slope(path):
    """dz/dx as AVL evaluates it anywhere on the chord."""
    def slope(x):
        x = np.atleast_1d(x)
        text = "\n".join([str(path), str(len(x)), *(repr(float(v)) for v in x)])
        out = subprocess.run([tool], input=text, text=True, capture_output=True, check=True).stdout
        return np.array([[float(v) for v in line.split()] for line in out.splitlines()[-len(x):]])[:, 1]
    # AVL's own interpolant needs no more than this many samples.
    grid = .5 * (1 - np.cos(np.linspace(0, np.pi, 280)))
    values = slope(grid)
    return slope, lambda x: np.interp(x, grid, values)


def mean_line(contour):
    """dz/dx of the vertical mean line, differentiated in the Glauert angle to keep the nose regular."""
    x, camber, _ = split(contour)
    theta = np.arccos(np.clip(1 - 2 * x, -1, 1))
    spline = CubicSpline(theta, camber)
    def slope(at):
        t = np.arccos(1 - 2 * at)
        return 2 * spline(t, 1) / np.sin(t)
    return slope


def flow5_polygon(contour, n):
    """The section polygon flow5 meshes with n chordwise panels: cosine nodes, one trailing-edge node."""
    up, low = side(contour, cosine(n))
    mesh = np.vstack([up[::-1], low[1:]])
    mesh[[0, -1]] = mesh[[0, -1]].mean(0)
    return mesh


g = load()
built = np.load(HERE / "flow5-as-built.npz")
clafs = [float(v) for v in re.findall(r"^CLAF\n(\S+)", (deck / "airplane.avl").read_text(), re.M)]
xs = np.array([.01, .05, .1, .25, .5, .7, .8, .9, .95, .98, .99, .999])
table, slopes, everything = [], [], []
for i in range(len(g.le)):
    claf = clafs[i]
    raw, smooth = avl_slope(deck / f"airplane.avl.af{i}")
    true = mean_line(g.contour[i])
    routes = {
        "avl_camber_thin": thin(smooth),
        "avl_camber_lattice12": lattice(raw, claf),
        "true_mean_line_thin": thin(true),
        "source_contour_panel": section(g.contour[i]),
        **{f"uniform_{n}_per_side": low_order(flow5_polygon(g.contour[i], n)) for n in (8, 24)},
    }
    if i in SHOW:
        foil = FOILS[STATIONS.index(i)]
        routes |= {
            "flow5_contour_panel": section(foil),
            "flow5_sheared_panel": section(built["contour"][i]),
            **{f"uniform_{n}_per_side": low_order(flow5_polygon(foil, n)) for n in (6, 8, 12, 16, 24, 48, 96)},
        }
        for name, r in routes.items():
            table.append(dict(station=i, y_m=g.le[i, 1], chord_m=g.chord[i], twist_deg=g.twist_deg[i], claf=claf, route=name, **r))
        a, b = raw(xs), true(xs)
        slopes += [dict(station=i, x=x, avl=p, true=q, difference_deg=np.degrees(p - q)) for x, p, q in zip(xs, a, b)]
    everything.append(dict(station=i, y_m=g.le[i, 1], chord_m=g.chord[i], claf=claf, **{
        f"{n}_{k}": r[k] for n, r in routes.items() if n in ("avl_camber_lattice12", "true_mean_line_thin", "source_contour_panel", "uniform_8_per_side", "uniform_24_per_side")
        for k in r}, sheared_zero_lift_deg=(s := section(built["contour"][i]))["zero_lift_deg"], sheared_cm0=s["cm0"]))
for name, rows in (("sections", table), ("camber-slope", slopes), ("sections-all", everything)):
    with (HERE / f"{name}.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows({k: f"{v:.6g}" if isinstance(v, float) else v for k, v in r.items()} for r in rows)
for i in SHOW:
    print(f"station {i}")
    for r in table:
        if r["station"] == i:
            print(f"  {r['route']:22s} zero lift {r['zero_lift_deg']:+.4f} deg  Cm0 {r['cm0']:+.5f}  "
                  f"slope {r['lift_slope']:.4f}  dCm/dCL {r['dcm_dcl']:+.4f}")
