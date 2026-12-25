"""Second route to flow5's Cm: the force of the free stream on flow5's own solved vortex system.

usage, from the worktree root, after solve.py:
    PYTHONPATH=src:. .venv/bin/python docs/studies/fw-flow5-pitch/flow5/circulation.py RUN_DIR

A triangle of uniform doublet density is a vortex ring. Summing density x circulation x (V x edge) over
every edge of every ring, without the trailing edges (the attached wake panel cancels those), gives lift
and moment straight from the solved doublets, with no surface velocity or pressure reconstruction. Forces
between elements of the closed body system cancel in pairs, and the source panels of a thick surface carry
no net force or moment, so the only thing left out is the velocity induced by the wake (induced drag and
its small moment arm, order CDi x height / chord).

The lift from this sum must equal flow5's far-field lift without its wake term. Writes circulation.csv.
"""
import csv
import sys
from pathlib import Path

import numpy as np

from moment import CG, REF, wind
from solve import BASE, HERE, RUNS, label, polar_rows, summary
from variants import STATE


def rings(folder):
    table = np.loadtxt(folder / "doublets.csv", delimiter=",", ndmin=2)
    side, trailing, corner = table[:, 0], table[:, 1] > 0, table[:, 2:11].reshape(-1, 3, 3)
    density = table[:, 11:].reshape(len(table), -1, 3)
    assert np.ptp(density, axis=2).max() == 0  # uniform over each triangle
    return side, trailing, corner, density[:, :, 0]


def coefficients(folder):
    side, trailing, corner, density = rings(folder)
    edge = np.roll(corner, -1, axis=1) - corner        # edge k runs from vertex k to k + 1
    middle = .5 * (np.roll(corner, -1, axis=1) + corner)
    live = np.ones(edge.shape[:2])
    live[trailing, 1] = 0                              # the trailing edge joins vertices 1 and 2
    rows = []
    for k, printed in enumerate(polar_rows(folder)):
        drag, lift = wind(printed["α (°)"])
        # flow5 stores the density over 4 pi at the flight speed; the vertices run so that the ring has its sign
        force = 2 * (4 * np.pi * density[:, k] / STATE["speed_m_s"])[:, None, None] * live[..., None] * np.cross(drag, edge)
        moment = np.cross(middle - CG, force)[..., 1].sum()
        rows.append(dict(alpha_deg=printed["α (°)"], CL=printed["CL"], CL_circulation=force.sum((0, 1)) @ lift / REF.area,
                         Cm=moment / REF.area / REF.mac, Cm_pressure=printed["Cm"]))
    return rows


def main(out):
    results = []
    for run in RUNS:
        folder = out / label(run)
        rows = coefficients(folder)
        circulation, pressure = summary(rows), summary([dict(r, Cm=r["Cm_pressure"]) for r in rows])
        results.append(dict({k: {**BASE, **run}[k] for k in ("variant", "mode", "span", "chord", "wake", "nx")},
                            max_CL_difference=f"{max(abs(r['CL'] - r['CL_circulation']) for r in rows):.2g}",
                            **{f"{k}_{name}": f"{s[k]:.6g}" for k in ("dCm_dCL", "Cm0", "Cm_at_CL_0p3")
                               for name, s in (("circulation", circulation), ("pressure", pressure))}))
        print(results[-1])
    with (HERE / "circulation.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, results[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
