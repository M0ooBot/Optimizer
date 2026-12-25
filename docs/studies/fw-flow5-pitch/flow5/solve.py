"""Solve the shared B19 variants in flow5 with the archived translation (planeopt.fw_successor_flow_deck).

usage, from the worktree root (project environment from uv sync --all-extras):
    PYTHONPATH=src:. .venv/bin/python docs/studies/fw-flow5-pitch/flow5/solve.py TOOL_DIR RUN_DIR

TOOL_DIR is the output of build.sh. RUN_DIR keeps every request and native export; finished runs in it are reused.
Writes points.csv (one row per incidence) and results.csv (one row per polar) beside this file.
"""
import csv
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace as NS

import aerosandbox as asb
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from planeopt import fw_successor_flow_deck as deck  # noqa: E402
from variants import NAMES, NOSE, STATE, load  # noqa: E402

BASE = dict(mode="thick", span=48, chord=8, wake=30, nx=5)
RUNS = [dict(variant=v, mode=m) for v in NAMES for m in ("thick", "thin")]
RUNS += [dict(variant="full", mode=m, span=s, chord=c) for m in ("thick", "thin")
         for s, c in ((36, 6), (72, 12), (96, 16), (48, 16), (48, 24), (48, 32), (96, 24))]
RUNS += [dict(variant="full", mode="thick", span=96, chord=32), dict(variant="full", mode="thin", span=144, chord=24)]
RUNS += [dict(variant="full", mode=m, wake=w, nx=n) for m in ("thick", "thin") for w, n in ((10, 5), (100, 5), (30, 20))]
# The other variants at a finer chordwise mesh, to separate mesh error from geometry effects.
RUNS += [dict(variant=v, mode=m, chord=24) for v in NAMES[1:] for m in ("thick", "thin")]


def geometry(name):
    """A shared variant. Two suffixes make the local ones: -sharp (no trailing-edge gap) and -bare (no fins)."""
    base, _, change = name.partition("-")
    g = load(base)
    if change == "sharp":  # shear both sides linearly in x; the mean line does not move
        contour = g.contour.copy()
        half = .5 * (contour[:, :1, 1] - contour[:, -1:, 1])
        contour[:, :NOSE + 1, 1] -= half * contour[:, :NOSE + 1, 0]
        contour[:, NOSE + 1:, 1] += half * contour[:, NOSE + 1:, 0]
        contour[:, [0, -1], 1] = contour[:, [0, -1], 1].mean(1, keepdims=True)
        return replace(g, contour=contour)
    if change == "bare":
        n = len(load("bare").le)
        return replace(g, le=g.le[:n], chord=g.chord[:n], twist_deg=g.twist_deg[:n], contour=g.contour[:n])
    assert not change
    return g


def translation(name):
    """The archived station subset and section placement, neutral elevons."""
    g, full = geometry(name), load("full")
    n = len(g.le)
    # deck.sections insists on the 191 source sections; a wing without fins is their inner part.
    source = g if n == len(full.le) else load("full" if name == "bare" else name.partition("-")[0])
    airplane = NS(wings=[NS(xsecs=[NS(xyz_le=p, chord=c, twist=t, airfoil=asb.Airfoil("s", coordinates=f))
                                   for p, c, t, f in zip(source.le, source.chord, source.twist_deg, source.contour)])])
    hinges = [.7 if 131 <= i <= 141 else None for i in range(len(source.le))]  # unused at zero deflection
    keep = [k for k, i in enumerate(deck.STATIONS) if i < n]
    assert deck.STATIONS[keep[-1]] == n - 1, "the variant tip must be a translated station"
    parts = deck.sections(NS(full_airplane=airplane, vsm_geometry=NS(hinge_fractions=hinges)), 0.)
    return g, tuple(part[:len(keep)] for part in parts)


def replace_tag(path, tag, value):
    text = path.read_text()
    start, end = text.index(f"<{tag}>") + len(tag) + 2, text.index(f"</{tag}>")
    path.write_text(text[:start] + str(value) + text[end:])


def label(run):
    r = {**BASE, **run}
    return "{variant}-{mode}-{span}x{chord}-w{wake}n{nx}".format(**r)


def prepare(folder, run, cg=STATE["cg_xyz_m"], angles=(0, 8, 2)):
    r = {**BASE, **run}
    g, parts = translation(r["variant"])
    deck.SPAN, deck.CHORD = r["span"], r["chord"]
    deck.write_deck(folder, parts, dict(
        speed_m_s=STATE["speed_m_s"], cg_xyz_m=cg, mass_kg=STATE["mass_kg"],
        reference_dimensions=dict(area_m2=g.area, chord_m=g.mac, span_m=g.span),
        atmosphere=dict(density_kg_m3=STATE["density_kg_m3"],
                        dynamic_viscosity_pa_s=STATE["kinematic_viscosity_m2_s"] * STATE["density_kg_m3"])), angles)
    polar = folder / f"{deck.POLAR}.xml"
    replace_tag(polar, "Thin_Surfaces", str(r["mode"] == "thin").lower())
    replace_tag(polar, "LengthFactor", r["wake"])
    replace_tag(polar, "NX", r["nx"])
    return g


def launch(tool, folder):
    env = dict(os.environ, XDG_CONFIG_HOME=str(folder / "config"), FW_EXPORT_PANELS="1", FW_EXPORT_VORTICES="1",
               FW_EXPORT_DOUBLETS="1")
    for line in (tool / "env.sh").read_text().splitlines():
        env.update(item.split("=", 1) for item in line.removeprefix("export ").split())
    with (folder / "log.txt").open("wb") as log:
        subprocess.run([tool / "worker-audit/build/fw2_flow5_worker", folder], cwd=folder, env=env, check=True,
                       stdout=log, stderr=subprocess.STDOUT)


def polar_rows(folder):
    lines = (folder / f"native/{deck.PLANE}/{deck.POLAR}.csv").read_text().splitlines()
    head = next(i for i, line in enumerate(lines) if line.lstrip().startswith("Ctrl"))
    names = [name.strip() for name in lines[head].split(",")]
    return [dict(zip(names, map(float, filter(str.strip, line.split(","))))) for line in lines[head + 1:] if line.strip()]


def summary(rows):
    """Slopes by least squares over the five incidences; zero-lift values from a quadratic in CL."""
    a, cl, cm = (np.array([r[k] for r in rows]) for k in ("alpha_deg", "CL", "Cm"))
    return dict(dCL_dalpha_per_deg=np.polyfit(a, cl, 1)[0], dCm_dCL=np.polyfit(cl, cm, 1)[0],
                alpha0_deg=np.polyfit(cl, a, 2)[-1], Cm0=np.polyfit(cl, cm, 2)[-1],
                Cm_at_CL_0p3=np.polyval(np.polyfit(cl, cm, 2), .3),
                alpha_at_CL_0p3=np.polyval(np.polyfit(cl, a, 2), .3))


def solve(tool, out, runs):
    out.mkdir(parents=True, exist_ok=True)
    todo = [r for r in runs if not (out / label(r)).exists()]
    # Decks are written one at a time because the archived writer reads its mesh from module constants.
    for run in todo:
        prepare(out / label(run), run)
    big = [r for r in todo if r.get("span", 48) * r.get("chord", 8) > 1200]
    small = [r for r in todo if r not in big]
    for group, workers in ((small, 6), (big, 2)):  # dense matrices: up to about 5 GB each
        with ThreadPoolExecutor(workers) as pool:
            list(pool.map(lambda r: launch(tool, out / label(r)), group))


def main(tool, out):
    solve(tool, out, RUNS)
    points, results = [], []
    q = .5 * STATE["density_kg_m3"] * STATE["speed_m_s"] ** 2 * load("full").area
    for run in RUNS:
        r = {k: {**BASE, **run}[k] for k in ("variant", "mode", "span", "chord", "wake", "nx")}
        folder = out / label(run)
        rows = [dict(**r, alpha_deg=p["α (°)"], CL=p["CL"], CL_pressure=p["Fz_sum_wind (N)"] / q,
                     CDi=p["CD_induced"], Cm=p["Cm"]) for p in polar_rows(folder)]
        assert [p["alpha_deg"] for p in rows] == list(STATE["alpha_deg"])
        points += rows
        results.append(dict(**r, **{k: f"{v:.6g}" for k, v in summary(rows).items()}))
    for name, table in (("points.csv", points), ("results.csv", results)):
        with (HERE / name).open("w", newline="") as file:
            writer = csv.DictWriter(file, table[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(table)


if __name__ == "__main__":
    main(*(Path(p).resolve() for p in sys.argv[1:3]))
