"""Checks added after an independent review of this study. The frozen predictions and the method are not touched.

usage, from the repository root:
    PYTHONPATH=src:. AVL352=PINNED_AVL .venv/bin/python docs/studies/lifting-line-tunnel/review.py WORK_DIR [TAILED_RUNS]

body-treatment.csv  the comparison again with four ways of adding the body
turned-tails.csv    where each code put the trailing edge of the turned V-tails. Needs TAILED_RUNS, the raw runs of tailed-tunnel/solve/predict.py
section-test.csv    how much dCm/dCL moves with incidence when the section lift is a straight line instead of NeuralFoil's
own-aircraft.csv    static margin of vtail_sample over incidence, with the lifting line both ways and with AVL
PINNED_AVL is the executable in docs/studies/fw-integration/m2/avl-evidence.tar.gz. avl_run.py refuses any other.
"""
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import aerosandbox as asb
import numpy as np
import pandas as pd

import compare as C
import model
import readback

HERE = Path(__file__).resolve().parent
sys.path.insert(1, str(HERE.parent / "tailed-tunnel/solve"))
ALPHAS = np.arange(-4., 9., 2.)
SECTIONS = ("NeuralFoil", "straight lift", "straight lift, drag and moment held")
TURNED = ("vtail35_it-5", "vtail47_it+4.5", "vtail47_it-5", "vtail47_it-9.5", "vtail55_it-5")


def save(name, rows):
    frame = pd.DataFrame(rows)
    frame.to_csv(HERE / name, index=False, float_format="%.5g", lineterminator="\n")
    return frame


def solvers():
    table, up = pd.read_csv(HERE / "predictions.csv"), pd.read_csv(HERE / "upwash.csv")
    out = {}
    for method, strips in C.METHODS.items():
        t = {k: v.sort_values("report_alpha_deg") for k, v in table[table.strips == strips].groupby("configuration")}
        u = {r.configuration: (r.dCL_per_deg, r.dCm_per_deg) for r in up[up.strips == strips].itertuples()}
        out[method] = lambda n, t=t, u=u: (*t[n][["report_alpha_deg", "CL", "Cm_surfaces", "Cm_body"]].to_numpy().T, u.get(n))
    old = C.old.predicted()
    upwash = C.old.read("solve/upwash.csv")
    for method in C.BESIDE:
        code, claf, wake, mesh = C.old.METHODS[method]
        u = {r["configuration"]: (float(r["dCL_per_deg"]), float(r["dCm_per_deg"])) for r in upwash if (r["code"], r["claf"], r["body"]) == (code, claf, "False")}

        def solver(n, key=(code, claf, False, wake, mesh), u=u):
            a, cl, cm = old[(n, *key)] if (n, *key) in old else old[(n, *key[:3], "body axis", key[4])]
            return a, cl, cm, 0. * a, u.get(n)
        out[method] = solver
    return out


def body_treatment(seen):
    slope, rows = C.old.slope, []
    munk = {v: C.old.munk("geometry-vtail.json" if v else "geometry.json") for v in (False, True)}
    alone = np.array([seen["body_alone"][a] for a in sorted(seen["body_alone"]) if a <= C.old.FIT[1]])
    alone = slope(alone[:, 0], alone[:, 2])
    for method, solver in solvers().items():
        for name, off in C.old.PAIRS.items():
            p, z = C.measured_points(seen, name), C.measured_points(seen, off)
            q, w = C.at_points(solver, name, p, C.old.UPWASH[1]), C.at_points(solver, off, z, C.old.UPWASH[1])
            terms = {"evaluator's term": munk[C.is_v(name)], "measured moment of the body alone": np.nan if C.is_v(name) else alone,
                     "term that makes the method's own tail-off slope exact": slope(z[:, 0], z[:, 2]) - slope(z[:, 0], w[1]), "no body": 0.}
            cases = "V-tail turned" if C.turned(name) else "V-tail level" if C.is_v(name) else "Report 678"
            for body, term in terms.items():
                if np.isfinite(term):
                    rows.append(dict(cases=cases, configuration=name, points=len(p), method=method, body=body, body_term_per_deg=term,
                                     error=slope(q[0], q[1] + term * p[:, 0]) - slope(p[:, 1], p[:, 2])))
    t = save("body-treatment.csv", rows)
    print(t.pivot_table(index=["cases", "body"], columns="method", values="error", sort=False).round(4).to_string())
    for beside in ("AVL, CLAF 1", "AVL, CLAF 1, AeroSandbox strips"):
        e = t[t.cases == "Report 678"].pivot_table(index=["body", "configuration"], columns="method", values="error").abs()
        closer = (e[beside] < e["lifting line, evaluator's mesh"]).groupby("body").sum()
        print(beside, "closer than the lifting line, of 12:", closer.to_dict())


def turned_tails(runs):
    """Trailing edge at root and tip against a rigid turn: how far along the span, and how far off the surface."""
    rows, source = [], model.SOURCES[1]
    data = __import__("json").loads(source.read_text())
    for name in TURNED:
        (le, te, _), _ = [v for k, v in readback.shape.expected(data, name, source.parent).items() if k.startswith("vtail")][0]
        axis, up = readback.shape.frame(le[0], le[1])
        add = lambda code, k, got: rows.append(dict(configuration=name, code=code, end=("root", "tip")[k], along_span_mm=1e3 * (got - te[k]) @ axis,
                                                    off_surface_mm=1e3 * (got - te[k]) @ up, aft_mm=1e3 * (got - te[k])[0]))
        plane, speed, point = model.load(source, name)
        for k in (0, 1):
            add("lifting line", k, np.asarray(plane.airplane.wings[1]._compute_xyz_of_WingXSec(-k, 1, 0), dtype=float))
        # AVL: the strips it lists run from their leading edge straight aft, at one y and z. The ends are extrapolated.
        text = (runs / "geometry-vtail" / name / "avl-bare-one-12x60/a0/elements.txt").read_text()
        strips = []
        for block in re.split(r"Surface #\s*\d+", text)[1:]:
            if block.splitlines()[0].strip().startswith("vtail") and "YDUP" not in block.splitlines()[0]:
                for strip in re.split(r"Strip #\s*\d+", block)[1:]:
                    lines = [[float(v) for v in r.split()] for r in strip.splitlines() if len(r.split()) == 7 and r.split()[0].isdigit()]
                    v = {k.strip(): float(x) for k, x in re.findall(r"(Xle|Yle|Zle|Ave. Chord)\s*=\s*([-+.\dE]+)", strip)}
                    e = np.array(lines)
                    assert np.ptp(e[:, 2]) < 1e-3 and np.ptp(e[:, 3]) < 1e-3  # printed y and z of the elements of one strip
                    strips.append((v["Yle"], v["Xle"] + v["Ave. Chord"], v["Zle"]))
        y, x, z = np.array(sorted(strips)).T
        for k in (0, 1):
            add("AVL", k, np.array([np.polyval(np.polyfit(y, x, 1), le[k, 1]), le[k, 1], np.polyval(np.polyfit(y, z, 1), le[k, 1])]))
        # flow5: the mesh point nearest to where the trailing edge should end
        for mesh in sorted((runs / "geometry-vtail" / name).glob("flow5-*")):
            if "+" in mesh.name:
                continue
            p = pd.read_csv(mesh / "panels.csv")
            nodes = p[[f"{a}{k}" for k in "123" for a in "xyz"]].to_numpy().reshape(-1, 3)
            for k in (0, 1):
                add("flow5 " + mesh.name.split("-")[1], k, nodes[np.linalg.norm(nodes - te[k], axis=1).argmin()])
    print(save("turned-tails.csv", rows).round(2).to_string())


class Section:
    """Replace what the lifting line gets from NeuralFoil while the block runs."""

    def __init__(self, kind):
        self.kind, self.real = kind, asb.Airfoil.get_aero_from_neuralfoil

    def __enter__(self):
        if self.kind == "NeuralFoil":
            return
        real, held = self.real, "held" in self.kind

        def straight(foil, alpha, *args, **options):
            alpha = np.asarray(alpha, dtype=float)
            level = real(foil, 0. * alpha, *args, **options)
            out = dict(level if held else real(foil, alpha, *args, **options))
            out["CL"] = level["CL"] + 2 * np.pi * np.radians(alpha)
            return out
        asb.Airfoil.get_aero_from_neuralfoil = straight

    def __exit__(self, *_):
        asb.Airfoil.get_aero_from_neuralfoil = self.real


def tunnel_case(job):
    source, name, kind = job
    setup, = [c for c in model.setups(source) if c["name"] == name]
    m, speed, point = model.load(source, name)
    with Section(kind):
        runs = [model.solve(m, speed, point, a - setup.get("report_alpha_minus_body_alpha_deg", 0))[0] for a in ALPHAS]
    return name, kind, np.array([[r["CL"], r["Cm_surfaces"], r["Cm_body"]] for r in runs]).T


def windows(alphas, cl, cm):
    """Slope over three points at each centre from 0 to 6 deg."""
    return {int(a): np.polyfit(cl[i - 1:i + 2], cm[i - 1:i + 2], 1)[0] for i, a in enumerate(alphas) if 0 <= a <= 6}


def section_test():
    # Two sections on the longer cases, all three on the short ones
    jobs = [(str(s), n, k) for s in model.SOURCES for n in C.old.PAIRS if n in [c["name"] for c in model.setups(s)]
            for k in (SECTIONS if C.is_v(n) or n == "low_tail_+4" else SECTIONS[::2])]
    frozen, rows = pd.read_csv(HERE / "predictions.csv"), []
    with ProcessPoolExecutor(3) as pool:
        for name, kind, (cl, cm, body) in pool.map(tunnel_case, jobs):
            if kind == "NeuralFoil":
                f = frozen[(frozen.strips == 4) & (frozen.configuration == name)].sort_values("report_alpha_deg").head(len(ALPHAS))
                assert np.abs(f.CL.to_numpy() - cl).max() < 1e-5 and np.abs(f.Cm_surfaces.to_numpy() - cm).max() < 1e-5, name
            k = C.old.MACH_FACTOR if C.is_v(name) else 1.
            w = windows(ALPHAS, k * cl, k * cm + body)
            rows.append(dict(cases="V-tail" if C.is_v(name) else "Report 678", configuration=name, section=kind,
                             **{f"dCm_dCL_at_{a}": v for a, v in w.items()}, swing=np.ptp(list(w.values()))))
    t = save("section-test.csv", rows)
    print(t.groupby(["cases", "section"]).swing.agg(["size", "mean", "max"]).round(4).to_string())


def own_aircraft(work):
    import avl_run
    from planeopt import aero
    from planeopt.cli import load_aircraft
    aircraft = load_aircraft(HERE.parents[2] / "aircraft/vtail_sample")[0]
    variables = dict(aircraft.DV_DEFAULTS)
    plane, bodies = aircraft.geometry(variables), aircraft.parasite_bodies(variables)
    speed, x_cg, s, c = 11., .47, float(plane.s_ref), float(plane.c_ref)
    alphas, rows = np.arange(-2., 9., 2.), []
    body = np.radians(float(aero.fuselage_cm_alpha(bodies, s, c))) * alphas

    def add(method, cl, cm):
        w = windows(alphas, cl, cm + body)
        rows.append(dict(method=method, **{f"static_margin_at_{a}": -v for a, v in w.items()}, swing=np.ptp(list(w.values()))))
    for kind in SECTIONS:
        with Section(kind):
            r = [aero._run_ll(plane, speed, a, 0., x_cg, aircraft.pitch_control_name) for a in alphas]
            add("lifting line, " + kind, np.array([float(v["CL"]) for v in r]), np.array([float(v["Cm"]) for v in r]))
    # The evaluator's own estimator must say the same
    got = [aero.static_margin(plane, speed, x_cg, c, 0., aircraft.pitch_control_name, alpha0=a, bodies=bodies)["static_margin"] for a in (0, 2, 4, 6)]
    assert np.allclose(got, [rows[0][f"static_margin_at_{a}"] for a in (0, 2, 4, 6)], atol=1e-4), got
    clean = asb.Airplane(name="vtail_sample", wings=plane.wings, fuselages=[], s_ref=s, c_ref=c, b_ref=float(plane.b_ref), xyz_ref=[x_cg, 0, 0])
    state = SimpleNamespace(speed_m_s=speed, density_kg_m3=1.225, kinematic_viscosity_m2_s=1.46e-5, moment_point_m=(x_cg, 0., 0.))
    for claf in ("one", "written"):
        r = [avl_run.solve(work / f"vtail_sample-{claf}-a{a:g}", clean, state, a, claf=claf, chord=12, span=30) for a in alphas]
        add(f"AVL, CLAF {'1' if claf == 'one' else 'as written'}, 12x30 AeroSandbox strips", np.array([v["CL"] for v in r]), np.array([v["Cm"] for v in r]))
    print(save("own-aircraft.csv", rows).round(4).to_string())
    print("tail chord Reynolds number", [round(speed * float(x.chord) / 1.46e-5) for x in plane.wings[1].xsecs], "wing", round(speed * c / 1.46e-5))


def main(work, runs=None):
    body_treatment(C.old.measured())
    if runs:
        turned_tails(runs)
    own_aircraft(work)
    section_test()


if __name__ == "__main__":
    main(*(Path(p).resolve() for p in sys.argv[1:]))
