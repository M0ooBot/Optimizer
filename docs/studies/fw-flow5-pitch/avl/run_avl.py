"""Solve the issue 32 variants in stock AVL 3.52 with the repo's own deck writer.

    export AVL352=.../build-kit/AVL3.52rel09032025/bin/avl    # from m2/avl-evidence.tar.gz
    PYTHONPATH=src:. .venv/bin/python docs/studies/fw-flow5-pitch/avl/run_avl.py check WORK
    PYTHONPATH=src:. .venv/bin/python docs/studies/fw-flow5-pitch/avl/run_avl.py variants WORK

WORK receives the decks and raw AVL output. Each point is a fresh process, five at a time.
~/.local/bin/avl on this machine is a different, single-precision build of 3.52: it is not used.
"""
from concurrent.futures import ThreadPoolExecutor
import csv
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import sys
from time import perf_counter
from types import SimpleNamespace as NS

import aerosandbox as asb
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from planeopt.mvp_controls import AVL_CLAF_THICKNESS
from planeopt.mvp_fw_avl import FlyingWingAVL
from variants import NAMES, SOURCE, STATE, load

AVL = Path(os.environ["AVL352"]).resolve()
assert sha256(AVL.read_bytes()).hexdigest() == "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
# m2/avl.md and its archived stability.txt: B19 fixed trim at alpha 5.89444, elevon 4.86756
REFERENCE = {"CL": .41383, "Cm": 0., "CLa": 5.319097, "Cma": -.287471, "CDff": .0087650}
TOTALS = {"alpha_deg": "Alpha", "CL": "CLtot", "Cm": "Cmtot", "CDff": "CDff", "CLa": "CLa", "Cma": "Cma",
          "Cm_elevon": "Cmd01", "CL_elevon": "CLd01"}


def analysis(g, alpha, elevon=0., cg=STATE["cg_xyz_m"]):
    with np.load(SOURCE) as data:
        hinge, direction = data["hinge"], data["hinge_direction"]
    wing = asb.Wing(name="Main Wing", symmetric=True, xsecs=[
        asb.WingXSec(xyz_le=p, chord=c, twist=t, airfoil=asb.Airfoil("wing", coordinates=f))
        for p, c, t, f in zip(g.le, g.chord, g.twist_deg, g.contour)])
    plane = asb.Airplane(name=g.name, wings=[wing], s_ref=g.area, c_ref=g.mac, b_ref=g.span)
    hinges = tuple(None if np.isnan(h) else float(h) for h in hinge[:len(g.le)])
    candidate = NS(airplane=plane, fw_geometry=NS(hinge_fractions=hinges, hinge_direction_asb=direction))
    air = NS(density=lambda: STATE["density_kg_m3"], speed_of_sound=lambda: 340.)
    # The archived decks carry AeroSandbox's thickness rule. solve() writes any other CLAF over it.
    avl = FlyingWingAVL(candidate, str(AVL), claf=AVL_CLAF_THICKNESS)
    return avl.analysis(STATE["speed_m_s"], air, cg, alpha=alpha, pitch=elevon)


def solve(work, label, g, alpha, *, elevon=0., chordwise=None, claf=None):
    run = analysis(g, alpha, elevon)
    if chordwise:
        for wing in run.airplane.wings:
            wing.analysis_specific_options[type(run)]["chordwise_resolution"] = chordwise
    folder = work / label
    folder.mkdir(parents=True)
    deck = run.write_avl(folder / "airplane.avl").replace(f"{folder}/", "")
    if claf is not None:
        deck = re.sub(r"(?m)^(CLAF\n)\S+", rf"\g<1>{claf:g}", deck)
    (folder / "airplane.avl").write_text(deck)
    keys = run._default_keystroke_file_contents() + ["x", "st stability.txt", "fs strips.txt", "", "quit", ""]
    start = perf_counter()
    with (folder / "log.txt").open("w") as log:
        subprocess.run([AVL, "airplane.avl"], cwd=folder, input="\n".join(keys), text=True, stdout=log,
                       stderr=subprocess.STDOUT, check=True, timeout=600)
    text = (folder / "stability.txt").read_text()
    row = {k: float(re.search(rf"\b{v}\s*=\s*(\S+)", text)[1]) for k, v in TOTALS.items()}
    assert abs(row["alpha_deg"] - alpha) < 1e-4
    row |= dict(case=label, variant=g.name, chordwise=chordwise or 12, elevon_deg=elevon,
                seconds=round(perf_counter() - start, 2))
    print(row, flush=True)
    return row


def save(path, rows):
    with path.open("w", newline="") as file:
        writer = csv.DictWriter(file, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def summary(rows):
    """Slopes and zero-lift values from a straight fit over the five incidences."""
    out = []
    for name in dict.fromkeys(r["variant"] for r in rows):
        mine = [r for r in rows if r["variant"] == name]
        a, cl, cm = (np.array([r[k] for r in mine]) for k in ("alpha_deg", "CL", "Cm"))
        slope, cm0 = np.polyfit(cl, cm, 1)
        lift, base = np.polyfit(a, cl, 1)
        out.append(dict(variant=name, points=len(mine), CL_per_deg=lift, dCm_dCL=slope, zero_lift_alpha_deg=-base / lift,
                        Cm_zero_lift=cm0, max_fit_error_Cm=np.abs(np.polyval([slope, cm0], cl) - cm).max()))
    return out


if __name__ == "__main__":
    mode, work = sys.argv[1], Path(sys.argv[2]).resolve()
    if mode == "check":
        full = load()
        # 5.209 deg is the incidence of the archived neutral flow5 run; 4.924 is near its CL in AVL.
        jobs = [("reference", full, 5.89444, dict(elevon=4.86756)),
                ("neutral-12", full, 4., {}), ("neutral-6", full, 4., dict(chordwise=6)),
                ("at-flow5-alpha", full, 5.209, {})]
    else:
        panels = int(sys.argv[3]) if len(sys.argv) > 3 else 12
        jobs = [(f"{n}-a{a:g}-c{panels}", load(n), a, dict(chordwise=panels)) for n in NAMES for a in STATE["alpha_deg"]]
    with ThreadPoolExecutor(5) as pool:
        rows = list(pool.map(lambda j: solve(work, *j[:3], **j[3]), jobs))
    if mode == "check":
        error = {k: rows[0][k] - v for k, v in REFERENCE.items()}
        print("difference from the archived reference:", error)
        assert max(map(abs, error.values())) < 2e-5
        save(HERE / "check.csv", rows)
    else:
        suffix = "" if panels == 12 else f"-c{panels}"
        save(HERE / f"points{suffix}.csv", rows)
        save(HERE / f"results{suffix}.csv", summary(rows))
        print(*summary(rows), sep="\n")
