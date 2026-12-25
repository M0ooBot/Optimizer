"""Lifting-line runs for every configuration of the wing and tail tunnel study. Reads no measurement.

usage, from the repository root: PYTHONPATH=src:. .venv/bin/python docs/studies/lifting-line-tunnel/predict.py

Fixed before any comparison:
- Stations: four per interval of the source JSON (model.SPLIT).
- Headline mesh: the evaluator's own, 4 strips between stations. Check mesh: 8. Further meshes on MESH_CASES only.
  16 strips fail on the elliptical tail: the strips at its tip get a micron wide and some point backwards.
- Incidences and Mach treatment: as in tailed-tunnel/solve/predict.py. Tail upwash: the same way, with half the step.
- Every solve passes readback.check() first. The five turned V-tails cannot, and are marked exact = False.
Writes predictions.csv, upwash.csv, checks.csv, readback.csv and predictions.json.
"""
import json
import os
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np
import pandas as pd

import model
import readback

HERE = Path(__file__).resolve().parent
ALPHAS = np.arange(-4., 11., 2.)  # as the report measures incidence
MESHES = (None, 8)  # strips between stations. None is what the evaluator passes, AeroSandbox's 4
MESH_CASES = ("wing_alone", "mid_set4_tail_off_no_fillet", "mid_set4_tail_fin_0_no_fillet", "high_tail_0", "low_tail_0", "tail_off", "vtail47_it+0")
WORKERS = 3
STEP = .5  # deg of tail setting for the upwash derivative. A full degree puts the tiny tip panels of the ellipse 0.11 deg out


def approximate(name):
    return name.startswith("vtail") and not name.endswith("it+0")


def run(job):
    """One configuration at some incidences: rows and the worst read-back row per quantity."""
    source, name, alphas, options = job
    options = dict(options)
    core = options.pop("core", None)
    setting = options.pop("setting", 0.)
    path, original = Path(source), json.loads(Path(source).read_text())
    setup, = [c for c in original["configurations"] if c["name"] == name]
    if setting:  # the tail turned a little further, for the upwash derivative. It is read back against the changed source
        tail = [s for s in setup["surfaces"][1:] if s != "fin"][0]
        setup["incidence_deg"][tail] = (setup["incidence_deg"].get(tail) or 0.) + setting
        folder = Path(os.environ["LL_RUNS"]) / f"{path.stem}-{name}-{setting:+g}"
        folder.mkdir(parents=True, exist_ok=True)
        if not (folder / "airfoils").exists():
            (folder / "airfoils").symlink_to(path.parent / "airfoils")
        path = folder / path.name
        path.write_text(json.dumps(original))
    longitudinal, speed, point = model.load(path, name, **options)
    compressible = options.get("compressible", False)
    mach = original["flow"]["mach"] / (model.LOW_SPEED if original["flow"]["mach"] > .1 and not compressible else 1)
    offset = setup.get("report_alpha_minus_body_alpha_deg", 0)
    rows, tables = [], []
    for alpha in alphas:
        loads, lattice = model.solve(longitudinal, speed, point, alpha - offset, core)
        loads["body_alpha_deg"] = alpha - offset
        loose = approximate(name)
        if not options.get("quarter_chord"):  # that variant is off by design
            tables.append(readback.check(path, name, model.record(lattice), loads, mach, approximate=loose).assign(configuration=name))
        rows.append(dict(source=Path(source).name, configuration=name, exact=not loose, strips=options.get("strips") or lattice.spanwise_resolution,
                         stations=options.get("split", model.SPLIT), core_m=core or 1e-6, mach=round(mach, 4), quarter_chord=options.get("quarter_chord", False),
                         setting=setting, report_alpha_deg=alpha, panels=lattice.n_panels, **loads))
    table = pd.concat(tables) if tables else pd.DataFrame()
    return rows, table, len(table)


def main():
    names = [(str(s), c) for s in model.SOURCES for c in model.setups(s) if c["surfaces"]]
    tails = [(s, c) for s, c in names if "htail" in c["surfaces"]]
    jobs, labels = [], []

    def add(label, source, name, alphas=ALPHAS, **options):
        jobs.append((source, name, tuple(alphas), options))
        labels.append(label)
    for strips in MESHES:
        for s, c in names:
            add("predictions", s, c["name"], strips=strips)
        for s, c in tails:  # TN 1478 needs none, its tail moments carry the report's own wall correction
            for step in (-STEP, STEP):
                add("upwash", s, c["name"], ALPHAS[[2, 4]], strips=strips, setting=step)
    for s, c in names:
        name = c["name"]
        if name in MESH_CASES:
            for strips in (1, 2) if "htail" in c["surfaces"] else (1, 2, 16):
                add("mesh", s, name, ALPHAS[:7], strips=strips)
            for strips in MESHES:
                add("core", s, name, ALPHAS[:7], strips=strips, core=1e-8)
        if "vtail" in s:
            add("mach", s, name, ALPHAS[:7], compressible=True)
        if approximate(name):
            add("quarter chord", s, name, ALPHAS[:7], quarter_chord=True)
    order = sorted(range(len(jobs)), key=lambda k: -(jobs[k][3].get("strips") or 4) * len(jobs[k][2]))
    found = [None] * len(jobs)
    with ProcessPoolExecutor(WORKERS) as pool:
        for n, (k, result) in enumerate(zip(order, pool.map(run, [jobs[k] for k in order]))):
            found[k] = result
            if n % 20 == 0:
                print(n, len(jobs), flush=True)
    frames = {}
    for label, (rows, _, _) in zip(labels, found):
        frames.setdefault(label, []).extend(dict(check=label, **r) for r in rows)
    save = lambda name, frame: frame.to_csv(HERE / name, index=False, float_format="%.7g", lineterminator="\n")
    save("predictions.csv", pd.DataFrame(frames["predictions"]).drop(columns=["check", "setting", "quarter_chord"]))
    save("checks.csv", pd.concat([pd.DataFrame(v) for k, v in frames.items() if k not in ("predictions", "upwash")]).drop(columns="setting"))
    up = pd.DataFrame(frames["upwash"]).pivot_table(index=["source", "configuration", "strips"], columns="setting", values=["CL", "Cm_surfaces"])
    out = pd.DataFrame({"dCL_per_deg": (up["CL"][STEP] - up["CL"][-STEP]) / 2 / STEP, "dCm_per_deg": (up["Cm_surfaces"][STEP] - up["Cm_surfaces"][-STEP]) / 2 / STEP})
    save("upwash.csv", out.reset_index())
    table = pd.concat([t for _, t, _ in found if len(t)])
    worst = table.assign(ratio=(table.difference / table.tolerance).abs()).sort_values("ratio").groupby(["configuration", "surface", "quantity"], sort=True).tail(1)
    save("readback.csv", worst.sort_values(["configuration", "surface", "quantity"])[["configuration", "surface", "quantity", "expected", "solved", "difference", "tolerance", "ok"]])
    digest = lambda p: sha256(Path(p).read_bytes()).hexdigest()
    (HERE / "predictions.json").write_text(json.dumps(dict(
        frozen={n: digest(HERE / n) for n in ("predictions.csv", "upwash.csv", "checks.csv", "readback.csv")},
        source={p.name: digest(p) for p in model.SOURCES}, scripts={n: digest(HERE / n) for n in ("model.py", "readback.py", "predict.py")},
        readback=dict(solves=sum(len(r) for r, _, _ in found), checks=int(sum(n for _, _, n in found)),
                      failed_exact=int((~table[~table.configuration.map(approximate)].ok & ~table.surface.str.startswith("vtail")).sum()),
                      approximate=sorted(table[~table.ok].configuration.unique()))), indent=1) + "\n")
    print((HERE / "predictions.json").read_text())


if __name__ == "__main__":
    main()
