"""Where the wing's wake passes the tail, and what that does to flow5. Writes wake.csv.

usage, from the worktree root: PYTHONPATH=src:. .venv/bin/python docs/studies/tailed-tunnel/solve/wake.py RUN_DIR

flow5 and AVL both lay a straight wake. The real one leaves along the stream and is pushed down by the lift.
settled() estimates that direction: the incidence less the far downwash of an elliptic wing, 2 CL / (pi A).
"""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

import flow5_deck as f5
from aircraft import load

NEEDED = .25  # smallest usable gap between a straight wake and the tail's skin, over the tail's largest thickness


def settled(alpha, wing_lift, aspect_ratio):
    """Direction of the wake to the aircraft's x axis in degrees, positive up."""
    return alpha - np.degrees(2 * wing_lift / (np.pi * aspect_ratio))


def gap(airplane, wake_deg):
    """Smallest distance from the first wing's straight wake to the skin of any later surface, over that surface's
    largest thickness. Negative means the wake runs through it. Only spans that lie behind the wing count."""
    wing = airplane.wings[0]
    edge = np.array([[*(x.xyz_le + x.chord * np.array([np.cos(np.radians(x.twist)), 0, -np.sin(np.radians(x.twist))]))]
                     for x in wing.xsecs])
    smallest = np.inf
    for surface in airplane.wings[1:]:
        thickest = max(x.airfoil.max_thickness() * x.chord for x in surface.xsecs)
        for a, b in zip(surface.xsecs, surface.xsecs[1:]):
            for f in np.linspace(0, 1, 9):
                le, chord = a.xyz_le + f * (b.xyz_le - a.xyz_le), a.chord + f * (b.chord - a.chord)
                twist = np.radians(a.twist + f * (b.twist - a.twist))
                y = abs(le[1])
                if y > edge[-1, 1]:
                    continue
                x0, z0 = np.interp(y, edge[:, 1], edge[:, 0]), np.interp(y, edge[:, 1], edge[:, 2])
                s = np.linspace(0, 1, 41)
                above = z0 + np.tan(np.radians(wake_deg)) * (le[0] + s * chord * np.cos(twist) - x0) - (le[2] - s * chord * np.sin(twist))
                away = np.abs(above) - .5 * chord * a.airfoil.local_thickness(s)
                smallest = min(smallest, (-np.abs(above).max() if np.ptp(np.sign(above)) else away.min()) / thickest)
    return smallest


def main(out):
    mesh = f5.Mesh(span=24, chord=16, chord_spacing="TANH", core_radius_m=1e-7, threads=4)
    rows = []

    def run(job):
        name, alpha, wake, options = job
        plane, state = load(name, body=False)
        folder = out / f"{name}-a{alpha:g}-w{wake:g}" / "-".join(f"{k}{v:g}" for k, v in options.items() or [("base", 0)])
        if not (folder / "result.json").exists():
            f5.write(folder, plane, state, [alpha], f5.Mesh(**{**mesh.__dict__, **options}), wake=[wake])
            f5.run(folder)
        r = f5.loads(folder).iloc[0]
        tail = plane.wings[-1].name
        return dict(configuration=name, alpha_deg=alpha, wake_deg=wake, **{"wake_chords": 30., "wake_panels": 5, **options},
                    gap=gap(plane, wake), CL=r.CL, Cm=r.Cm, CL_tail_wake=r[f"CL_far {tail}"], CL_tail_pressure=r[f"CL {tail}"],
                    Cm_tail=r[f"Cm {tail}"], Cl=r.Cl)
    jobs = [("mid_tail_0", 4., w, {}) for w in (-4., -3., -2.5, -2., -1.5, -1., -.5, 0., .5, 1., 1.5, 2., 2.5, 3., 4., 6., 8.)]
    jobs += [("high_tail_0", 4., w, {}) for w in (-10., -9., -8., -7., -6., -5., -4., -2., 0., 2., 4., 6., 8.)]
    jobs += [("high_tail_0", 4., 0., dict(wake_chords=c)) for c in (10., 100., 300.)]
    jobs += [("high_tail_0", 4., 0., dict(wake_panels=n)) for n in (1, 20)]
    with ThreadPoolExecutor(3) as pool:
        table = pd.DataFrame(pool.map(run, jobs))
    table.to_csv(Path(__file__).with_name("wake.csv"), index=False, float_format="%.6g", lineterminator="\n")
    print(table.round(5).to_string())


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
