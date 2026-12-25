"""Joined-body loads for the configurations in METHOD.md. Writes predictions.csv and predictions.json. Reads no measurement.

usage: predict.py RUN_DIR
"""
import csv
import json
import os
import sys
from pathlib import Path

import numpy as np

import mesh as M
import run as R
from gates import solve

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "tailed-tunnel" / "solve" / "predictions.csv"
ALPHAS = np.arange(-4., 9., 2.)     # as the report measures incidence
ASPECT = .762 ** 2 / .096774
CASES = {"body_alone": 0, "mid_tail_off_no_fillet": 0, "mid_set4_tail_off_no_fillet": 4, "mid_set4_tail_fin_0_no_fillet": 4,
         "mid_set4_tail_fin_-4_no_fillet": 4}
KEYS = ["CL", "CL_pressure", "Cm", "CDi"] + [f"{q}_{p}" for q in ("CL", "Cm") for p in M.PARTS]


def settled(name):
    """Wake directions of the bodiless flow5 runs: incidence less 2 CL / (pi A) of the wing without a tail."""
    name = name if "tail_off" in name else "mid_set4_tail_off_no_fillet"
    lift = {float(r["report_alpha_deg"]): float(r["CL_wing"]) for r in csv.DictReader(OLD.open())
            if (r["source"], r["configuration"], r["code"], r["wake"], r["mesh"]) == ("geometry.json", name, "flow5", "body axis", "24x16")}
    return {a: round(a - CASES[name] - np.degrees(2 * lift[a] / (np.pi * ASPECT)), 3) for a in ALPHAS}


def polar(out, name, wakes, size):
    """Loads at every incidence. The joining sheet goes under the body, or over it if the wake climbs."""
    rows = {}
    for side in ("bottom", "top"):
        states = [(w, a - CASES[name]) for a, w in wakes.items() if (w > .01) == (side == "top")]
        if states:
            for r in solve(out, name, states, size, side):
                r["CL_pressure"], r["CL"] = r["CL"], r["CL_wake"]
                rows[r["alpha_deg"] + CASES[name]] = r
    return [rows[a] for a in ALPHAS]


def main(out):
    table = []
    for name in CASES:
        level = dict.fromkeys(ALPHAS, 0.)
        coarse, found = polar(out, name, level, M.Size()), {}
        found["body axis"] = coarse
        fine = coarse
        if name != "body_alone":
            fine = polar(out, name, level, M.Size(refine=2))
            found["settled"] = polar(out, name, settled(name), M.Size())
        for kind, rows in found.items():
            for a, r, c, f in zip(ALPHAS, rows, coarse, fine):
                for mesh, extra in (("coarse", 0), ("extrapolated", 2)):
                    if name != "body_alone" or not extra:
                        table.append(dict(configuration=name, report_alpha_deg=a, body_alpha_deg=r["alpha_deg"], wake=kind, wake_deg=r["wake_deg"],
                                          mesh=mesh, **{k: f"{r[k] + extra * (f[k] - c[k]):.6g}" for k in KEYS}))
        print(name, flush=True)
    with (HERE / "predictions.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, table[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(table)
    (HERE / "predictions.json").write_text(json.dumps(dict(
        frozen={"predictions.csv": R.digest(HERE / "predictions.csv")}, source=R.digest(M.SOURCE), worker=R.digest(os.environ["BODY_WORKER"]),
        scripts={p: R.digest(HERE / p) for p in ("mesh.py", "run.py", "gates.py", "readback.py", "predict.py", "worker/worker.cpp")}), indent=1) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
