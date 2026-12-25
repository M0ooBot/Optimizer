"""Mesh spread of both codes on Report 678 wings with and without the tail (no body), and of flow5 on B19.

usage, from the worktree root: PYTHONPATH=src:. .venv/bin/python docs/studies/tailed-tunnel/solve/mesh_study.py RUN_DIR

Writes mesh.csv and mesh-b19.csv. Uses no measurements.
"""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

import avl_run
import flow5_deck as f5
from aircraft import load

ALPHAS = (4., 8.)
FLOW5 = [dict(span=24, chord=c, chord_spacing=s) for s, cs in (("TANH", (8, 16, 24, 32, 48)), ("COSINE", (8, 16, 24, 32, 48))) for c in cs]
FLOW5 += [dict(span=n, chord=16, chord_spacing="TANH") for n in (12, 16, 36, 48, 64)] + [dict(span=48, chord=32, chord_spacing="TANH")]
# aligned=False is the spacing AeroSandbox writes. AVL stops if a surface has fewer strips than sections.
AVL = [dict(chord=c, span=60, aligned=True) for c in (6, 8, 12, 16)] + [dict(chord=12, span=n, aligned=True) for n in (15, 30)]
AVL += [dict(chord=8, span=90, aligned=True), dict(chord=24, span=60, aligned=True)]
AVL += [dict(chord=12, span=n, aligned=False) for n in (15, 30, 45, 60)] + [dict(chord=c, span=30, aligned=False) for c in (6, 8, 16, 24)]


def numbers(on, off):
    """Slopes from 4 and 8 degrees, and the tail's share at 4."""
    lift = np.ptp(on.CL)
    return dict(CL_at_4=on.CL.iloc[0], CL_per_deg=lift / 4, Cm_at_4=on.Cm.iloc[0], dCm_dCL=(on.Cm.iloc[1] - on.Cm.iloc[0]) / lift,
                dCm_dCL_tail_off=(off.Cm.iloc[1] - off.Cm.iloc[0]) / np.ptp(off.CL), dCL_tail_at_4=on.CL.iloc[0] - off.CL.iloc[0],
                dCm_tail_at_4=on.Cm.iloc[0] - off.Cm.iloc[0], dCm_tail_per_deg=np.ptp(on.Cm - off.Cm) / 4 * -1)


def main(out):
    aircraft = {name: load(name, body=False) for name in ("high_tail_0", "high_tail_off")}
    middle = {name: load(name, body=False) for name in ("mid_tail_0", "mid_tail_off")}

    def flow5(options):
        mesh = f5.Mesh(core_radius_m=1e-7, threads=5, **options)
        label = "{chord_spacing}-{span}x{chord}".format(**options)
        try:
            on, off = (f5.loads(f5.solve(out / label / name, plane, state, ALPHAS, mesh)) for name, (plane, state) in aircraft.items())
        except RuntimeError as error:
            return dict(configuration="high_tail_0", code="flow5", claf="", **options, note=str(error))
        return dict(configuration="high_tail_0", code="flow5", claf="", **options, **numbers(on, off), CL_pressure_minus_far=on.CL_pressure.iloc[0] - on.CL.iloc[0])

    def avl(job):
        claf, planes, options = job
        try:
            on, off = (pd.DataFrame([avl_run.solve(out / "avl-{chord}x{span}-{aligned}".format(**options) / claf / name / f"a{a:g}", plane, state,
                                                   a, claf=claf, **options) for a in ALPHAS]) for name, (plane, state) in planes.items())
        except RuntimeError:
            return dict(configuration=next(iter(planes)), code="AVL", claf=claf, **options, note="AVL stopped")
        return dict(configuration=next(iter(planes)), code="AVL", claf=claf, **options, **numbers(on, off), CL_pressure_minus_far=on.CL.iloc[0] - on.CL_far.iloc[0])

    with ThreadPoolExecutor(5) as pool:
        rows = list(pool.map(avl, [(c, p, o) for p in (aircraft, middle) for c in ("written", "one") for o in AVL]))
    big = [o for o in FLOW5 if o["span"] * o["chord"] > 800]
    for group, workers in (([o for o in FLOW5 if o not in big], 3), (big, 2)):
        with ThreadPoolExecutor(workers) as pool:
            rows = rows + list(pool.map(flow5, group))
    table = pd.DataFrame(rows)
    table.to_csv(Path(__file__).with_name("mesh.csv"), index=False, float_format="%.6g", lineterminator="\n")
    print(table.round(5).to_string())


def b19(out):
    from validate_b19 import FLOW, airplane
    rows = []
    for spacing in ("COSINE", "TANH"):
        for chord in (8, 16, 24, 32, 48):
            folder = out / f"b19-{spacing}-48x{chord}"
            r = f5.loads(f5.solve(folder, airplane(), FLOW, (0., 2., 4., 6., 8.), f5.Mesh(span=48, chord=chord, chord_spacing=spacing, threads=8)))
            rows.append(dict(chord_spacing=spacing, chord=chord, CL_per_deg=np.polyfit(r.alpha_deg, r.CL, 1)[0], dCm_dCL=np.polyfit(r.CL, r.Cm, 1)[0],
                             Cm_at_CL_0306=np.polyval(np.polyfit(r.CL, r.Cm, 2), .306), Cm_zero_lift=np.polyfit(r.CL, r.Cm, 2)[-1],
                             CL_pressure_minus_far=(r.CL_pressure - r.CL).abs().max()))
    table = pd.DataFrame(rows)
    table.to_csv(Path(__file__).with_name("mesh-b19.csv"), index=False, float_format="%.6g", lineterminator="\n")
    print(table.round(5).to_string())


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
    b19(Path(sys.argv[1]).resolve())
