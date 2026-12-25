"""Replay the archived B19 flow5 runs through the general writer and worker.

usage, from the worktree root: PYTHONPATH=src:. .venv/bin/python docs/studies/tailed-tunnel/solve/validate_b19.py RUN_DIR
"""
import sys
from pathlib import Path

import aerosandbox as asb
import numpy as np
import pandas as pd

import flow5_deck as f5
from aircraft import State

PITCH = Path(__file__).resolve().parents[2] / "fw-flow5-pitch"
sys.path[:0] = [str(PITCH), str(PITCH / "flow5")]
from planeopt import fw_successor_flow_deck as deck  # noqa: E402
from solve import translation  # noqa: E402
from variants import STATE, load  # noqa: E402

FLOW = State(STATE["speed_m_s"], STATE["density_kg_m3"], STATE["kinematic_viscosity_m2_s"], STATE["cg_xyz_m"])


def airplane(name="full"):
    g = load(name)
    keep = [i for i in deck.STATIONS if i < len(g.le)]
    wing = asb.Wing(name="wing", symmetric=True, xsecs=[
        asb.WingXSec(xyz_le=g.le[i], chord=g.chord[i], twist=g.twist_deg[i], airfoil=asb.Airfoil(f"s{i}", coordinates=g.contour[i]))
        for i in keep])
    return asb.Airplane(name=name, wings=[wing], xyz_ref=STATE["cg_xyz_m"], s_ref=g.area, c_ref=g.mac, b_ref=g.span)


def archived_placement(leading, chord, twist, two_sided):
    """The B19 writer's own placement: vertical quarter-chord shift, no mitre in the twist."""
    _, size, angle, profiles = translation("full")[1]
    flat = translation("full")[1][0].copy()
    flat[:, 0] += .25 * size * (np.cos(angle) - 1)
    return flat, size, np.degrees(angle), None


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    archive = pd.read_csv(PITCH / "flow5" / "points.csv")
    general, rows = (f5.station_frame, f5.strips, f5.shear), []
    y = translation("full")[1][0][:, 1]
    for placement in ("archived", "general"):
        f5.station_frame, f5.strips, f5.shear = general
        if placement == "archived":  # the B19 writer shares strips out by y, not by length along the span
            f5.station_frame, f5.shear = archived_placement, lambda profile, twist: profile
            f5.strips = lambda _, total: general[1](np.diff(y), total)
        for chord in (8, 24):
            folder = f5.solve(out / f"b19-{placement}-48x{chord}", airplane(), FLOW, STATE["alpha_deg"],
                              f5.Mesh(span=48, chord=chord))
            new = f5.loads(folder)
            old = archive.query("variant == 'full' and mode == 'thick' and span == 48 and chord == @chord and wake == 30 and nx == 5")
            for (_, a), (_, b) in zip(new.iterrows(), old.iterrows(), strict=True):
                rows.append(dict(placement=placement, chord=chord, alpha_deg=a.alpha_deg, CL=a.CL, CL_archive=b.CL,
                                 CDi=a.CDi, CDi_archive=b.CDi, Cm=a.Cm, Cm_archive=b.Cm))
    table = pd.DataFrame(rows)
    table.round(6).to_csv(Path(__file__).parent / "validation-b19.csv", index=False, lineterminator="\n")
    for key, part in table.groupby(["placement", "chord"]):
        print(key, {k: float(f"{(part[k] - part[k + '_archive']).abs().max():.2g}") for k in ("CL", "CDi", "Cm")})


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
