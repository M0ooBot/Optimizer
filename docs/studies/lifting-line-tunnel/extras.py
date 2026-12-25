"""Three looks added after the comparison was seen. They explain it. They change nothing in it.

usage, from the repository root: PYTHONPATH=src:. .venv/bin/python docs/studies/lifting-line-tunnel/extras.py

window.csv   dCm/dCL over three points 4 deg apart end to end, as the evaluator takes its static margin, at several centres
designs.csv  size of the evaluator's body term on the repository's own V-tail aircraft at their default design variables
section.csv  NeuralFoil's lift slope of the tail section, by 1 deg steps
"""
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import compare as C

HERE = Path(__file__).resolve().parent
DESIGNS = ("vtail_sample", "vtail_rcv2", "vtail_span300", "speed_sample")


def window():
    seen = C.old.measured()
    p, up = pd.read_csv(HERE / "predictions.csv"), pd.read_csv(HERE / "upwash.csv")
    table = {k: v.sort_values("report_alpha_deg") for k, v in p[p.strips == 4].groupby("configuration")}
    tails = {r.configuration: (r.dCL_per_deg, r.dCm_per_deg) for r in up[up.strips == 4].itertuples()}
    solvers = {"lifting line, evaluator's mesh": lambda n: (*table[n][["report_alpha_deg", "CL", "Cm_surfaces", "Cm_body"]].to_numpy().T, tails.get(n)),
               "AVL, CLAF 1": C.avl("AVL, CLAF 1")}
    rows = []
    for name in C.old.PAIRS:
        for centre in (0, 2, 4, 6):
            if not all(a in seen[name] for a in (centre - 2, centre, centre + 2)):
                continue
            points = {name: {a: seen[name][a] for a in (centre - 2, centre, centre + 2)}}
            for method, solver in solvers.items():
                value, measured = next((v, m) for q, _, b, v, m, _ in C.lines(solver, points) if (q, b) == ("dCm/dCL", "Munk"))
                rows.append(dict(configuration=name, centre_deg=centre, method=method, value=value, measured=measured, error=value - measured))
    out = pd.DataFrame(rows)
    out.to_csv(HERE / "window.csv", index=False, float_format="%.5g", lineterminator="\n")
    out["report"] = np.where(out.configuration.str.startswith("vtail"), "1478", "678")
    spread = out.groupby(["report", "method", "configuration"])[["value", "measured"]].agg(np.ptp).groupby(["report", "method"]).agg(["mean", "max"])
    print("change of the windowed slope with incidence, per aircraft\n", spread.round(3).to_string())


def designs(name):
    """One aircraft a process: their helper modules share names."""
    from planeopt import aero
    from planeopt.cli import load_aircraft
    aircraft = load_aircraft(HERE.parents[2] / "aircraft" / name)[0]
    variables = dict(aircraft.DV_DEFAULTS)
    plane, bodies = aircraft.geometry(variables), aircraft.parasite_bodies(variables)
    lift = [float(aero._run_ll(plane, 11., a, 0., .47, aircraft.pitch_control_name)["CL"]) for a in (1., 5.)]
    slope = (lift[1] - lift[0]) / np.radians(4)
    body = float(aero.fuselage_cm_alpha(bodies, plane.s_ref, plane.c_ref))
    print(f"{name},{body:.4f},{slope:.3f},{body / slope:.4f}")


def section():
    import aerosandbox as asb
    alphas = np.arange(-6, 7, 1.)
    rows = []
    for reynolds in (1.5e6, 1.9e5):
        lift = asb.Airfoil("naca0009").get_aero_from_neuralfoil(alpha=alphas, Re=reynolds, mach=0, model_size="medium")["CL"]
        rows += [dict(section="NACA 0009", reynolds=reynolds, from_deg=a, to_deg=a + 1, cl_per_deg=s) for a, s in zip(alphas, np.diff(lift))]
    pd.DataFrame(rows).to_csv(HERE / "section.csv", index=False, float_format="%.4g", lineterminator="\n")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        designs(sys.argv[1])
    else:
        window()
        section()
        lines = [subprocess.run([sys.executable, __file__, n], capture_output=True, text=True) for n in DESIGNS]
        done = [r.stdout.strip().splitlines()[-1] if r.returncode == 0 else f"{n},,," for n, r in zip(DESIGNS, lines)]
        (HERE / "designs.csv").write_text("aircraft,body_dCm_dalpha_per_rad,CL_per_rad,body_term_in_dCm_dCL\n" + "\n".join(done) + "\n")
        print((HERE / "designs.csv").read_text(), [r.stderr[-300:] for r in lines if r.returncode])
