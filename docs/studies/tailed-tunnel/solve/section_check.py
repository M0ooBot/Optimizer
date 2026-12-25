"""Does flow5's chordwise mesh converge to the exact section? Writes section.csv.

usage, from the worktree root: PYTHONPATH=src:. .venv/bin/python docs/studies/tailed-tunnel/solve/section_check.py RUN_DIR

A Karman-Trefftz section has an exact inviscid pressure distribution. It is solved here as a rectangular wing of aspect
ratio 2000 with a wake to match, read on the middle strips.
"""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import aerosandbox as asb
import numpy as np
import pandas as pd

import flow5_deck as f5
from aircraft import State

ALPHA = 4.
HALF = 50.


def karman_trefftz(alpha, centre=-.09 + .0j, angle=15., n=4000):
    """Unit-chord contour (upper trailing edge round the nose to the lower) and pressure coefficient there."""
    k, r = 2 - angle / 180, abs(1 - centre)
    t = np.linspace(0, 2 * np.pi, n + 1)
    t0 = np.angle(1 - centre)
    s = centre + r * np.exp(1j * (t + t0))
    a = np.radians(alpha)
    up, down = (s + 1) ** k, (s - 1) ** k
    z = k * (up + down) / (up - down)
    dz = 4 * k ** 2 * (s ** 2 - 1) ** (k - 1) / (up - down) ** 2
    gamma = 4 * np.pi * r * np.sin(a + -t0)
    w = np.exp(-1j * a) - r ** 2 * np.exp(1j * a) / (s - centre) ** 2 + 1j * gamma / (2 * np.pi * (s - centre))
    with np.errstate(all="ignore"):
        speed = np.abs(w / dz)
    speed[[0, -1]] = 0.  # stagnation at a wedge trailing edge
    x0, chord = z.real.min(), z.real.max() - z.real.min()
    z = (z - x0) / chord
    return np.column_stack([z.real, z.imag]), 1 - speed ** 2


def section_loads(points, cp, alpha):
    """cl and cm about the quarter chord from the pressures round a contour, nose up positive."""
    d, mid, p = np.diff(points, axis=0), .5 * (points[1:] + points[:-1]), .5 * (cp[1:] + cp[:-1])
    force = np.column_stack([-p * d[:, 1], p * d[:, 0]])
    a = np.radians(alpha)
    return (force @ [-np.sin(a), np.cos(a)]).sum(), (mid[:, 1] * force[:, 0] - (mid[:, 0] - .25) * force[:, 1]).sum()


def main(out):
    exact = np.array([section_loads(*karman_trefftz(a), a) for a in np.linspace(2, 5, 13)])
    points, _ = karman_trefftz(ALPHA)
    pick = np.interp((1 - np.cos(np.linspace(0, np.pi, 75))) / 2, points[:np.argmin(points[:, 0]) + 1, 0][::-1],
                     np.arange(np.argmin(points[:, 0]) + 1)[::-1]).round().astype(int)
    lower = np.interp((1 - np.cos(np.linspace(0, np.pi, 75))) / 2, points[np.argmin(points[:, 0]):, 0],
                      np.arange(np.argmin(points[:, 0]), len(points))).round().astype(int)
    foil = asb.Airfoil("kt", coordinates=points[np.r_[pick[::-1], lower[1:]]])
    state = State(20., 1.225, 1.5e-5, (.25, 0., 0.))
    plane = asb.Airplane(name="section", s_ref=2 * HALF, c_ref=1., b_ref=2 * HALF, xyz_ref=[.25, 0, 0], wings=[
        asb.Wing(name="wing", symmetric=True, xsecs=[asb.WingXSec(xyz_le=[0, y, 0], chord=1., airfoil=foil) for y in (0, HALF)])])

    def run(job):
        spacing, chord, method = job
        folder = out / f"{spacing}-{chord}-{method}"
        if not (folder / "result.json").exists():  # not solve(): meshes that fail its lift check are of interest here
            f5.write(folder, plane, state, [ALPHA], f5.Mesh(
                span=10, chord=chord, chord_spacing=spacing, method=method, wake_chords=1e4, threads=2))
            f5.run(folder)
        total = f5.loads(folder).iloc[0]
        q = f5.panels(folder)
        q = q[q.side.isin(["top", "bottom"]) & (q[["y1", "y2", "y3"]].mean(axis=1).abs() < .3 * HALF)]
        force = -q[["nx", "ny", "nz"]].to_numpy() * (q.cp0 * q.area).to_numpy()[:, None]
        width = .6 * HALF
        a = np.radians(ALPHA)
        x, z = q[["x1", "x2", "x3"]].mean(axis=1) - .25, q[["z1", "z2", "z3"]].mean(axis=1)
        cl = (force @ [-np.sin(a), 0, np.cos(a)]).sum() / width
        cm = (z * force[:, 0] - x * force[:, 2]).sum() / width
        want = np.interp(cl, exact[:, 0], exact[:, 1])
        return dict(spacing=spacing, chord=chord, method=method, cl=cl, cm_quarter=cm, cm_exact_at_this_cl=want,
                    centre_of_pressure_error_chord=-(cm - want) / cl, CL_pressure_minus_far=total.CL_pressure - total.CL)
    jobs = [(s, c, "TRIUNIFORM") for s in ("COSINE", "TANH", "INV_SINH", "UNIFORM") for c in (8, 16, 24, 32, 48, 64)]
    jobs += [("COSINE", c, "TRILINEAR") for c in (8, 16, 24, 32)]
    with ThreadPoolExecutor(4) as pool:
        table = pd.DataFrame(pool.map(run, jobs))
    table.to_csv(Path(__file__).with_name("section.csv"), index=False, float_format="%.6g", lineterminator="\n")
    print(np.ptp(points[:, 1]), exact[[0, -1]])
    print(table.round(5).to_string())


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
