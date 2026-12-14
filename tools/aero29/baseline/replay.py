"""Replay the issue 28 lifting-line and AVL baseline and rectangular control."""

import argparse
import subprocess
import csv
import os
from pathlib import Path
import traceback

# The comparison slot is one CPU. Set limits before NumPy imports.
for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "BLIS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[key] = "1"

import aerosandbox as asb
from planeopt.atmosphere import Atmosphere
from planeopt.mvp_candidate import read_candidate

from .freeze import MANIFEST, STUDY, unpack, write_json
from .solvers import bin_force, run_avl, run_ll, write_strips
import json
import numpy as np


def rectangular_wing():
    foil = asb.Airfoil("naca0012")
    wing = asb.Wing("rectangular AR 4", symmetric=True, xsecs=[
        asb.WingXSec(xyz_le=[0, 0, 0], chord=.25, airfoil=foil),
        asb.WingXSec(xyz_le=[0, .5, 0], chord=.25, airfoil=foil),
    ])
    return asb.Airplane("rectangular AR 4", wings=[wing], s_ref=.25, c_ref=.25, b_ref=1.)


def _record(directory, key, run):
    path = directory / f"{key}-strips.csv"
    write_strips(path, run.strips)
    row = dict(case=key, status="ok", **run.summary)
    row["strip_file"] = path.name
    summary = directory / f"{key}.json"
    write_json(summary, row)
    print(key, "CL", row["CL"], "lift", row["lift_N"], "closure", row["closure_N"], flush=True)
    return row


def replay(candidate, atmosphere, speed, avl, output):
    bore = candidate.bare_airplane
    rect = rectangular_wing()
    cases = [
        ("b19-bare-ll16", lambda: [run_ll(bore, atmosphere, speed, angle, 0, [0, 0, 0]) for angle in (0, 4)]),
        ("b19-bare-avl", lambda: run_avl(candidate, bore, atmosphere, speed, (0., 4.), 0., [0, 0, 0],
                                        avl, output / "avl-bare", capture_legacy=True)),
        ("b19-bare-ll8", lambda: [run_ll(bore, atmosphere, speed, angle, 0, [0, 0, 0], spanwise=8) for angle in (0, 4)]),
        ("b19-bare-ll16-core1e8", lambda: [
            run_ll(bore, atmosphere, speed, angle, 0, [0, 0, 0], core=1e-8) for angle in (0, 4)
        ]),
        ("rectangular-ar4-ll", lambda: [run_ll(rect, atmosphere, speed, 4, 0, [.0625, 0, 0], spanwise=64)]),
        ("rectangular-ar4-avl", lambda: run_avl(None, rect, atmosphere, speed, (4.,), 0, [.0625, 0, 0],
                                                avl, output / "avl-rectangular", spanwise=64)),
    ]
    rows = []
    for key, solve in cases:
        try:
            for result in solve():
                angle = float(result.summary["alpha_deg"])
                rows.append(_record(output, f"{key}-alpha{angle:g}", result))
        except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError) as error:
            message = str(error)
            rows.append(dict(case=key, status="failed", reason=message, traceback=traceback.format_exc()))
            print(key, "failed", message, flush=True)
        write_json(output / "scorecard.json", rows)
    return rows


def _published(path):
    with path.open(newline="") as source:
        reader = csv.DictReader(source)
        rows = list(reader)
        names = reader.fieldnames[2:]
    edges = np.r_[float(rows[0]["left_mm"]), [float(row["right_mm"]) for row in rows]] / 1000
    forces = {key: np.array([float(row[key]) for row in rows]) for key in names}
    return edges, forces


def overlay(output, rows, semispan):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    edges, forces = _published(STUDY / "b19-4deg-strips.csv")
    edges[0], edges[-1] = -semispan, semispan
    published_names = {
        "LL16_N": "Issue LL16", "AVL_N": "Issue AVL", "CFD_coarse_N": "OpenFOAM, 438k",
        "CFD_finer_N": "OpenFOAM, 719k", "CFD_with_fins_N": "OpenFOAM with fins, 730k",
    }
    plotted = {published_names[k]: data for k, data in forces.items()}
    overlays = {"b19-bare-ll16-alpha4": "Replay LL16", "b19-bare-avl-alpha4": "Replay AVL"}
    for row in rows:
        if row.get("status") == "ok" and row["case"] in overlays:
            path = output / row["strip_file"]
            strip = np.genfromtxt(path, delimiter=",", names=True)
            plotted[overlays[row["case"]]] = bin_force(
                strip["left_m"], strip["right_m"], strip["lift_N"], edges,
            )

    fig, ax = plt.subplots(figsize=(10, 5.8), layout="constrained")
    colors = {
        "Issue LL16": "#ed782e", "Replay LL16": "#7e2e0c", "Issue AVL": "#417bba", "Replay AVL": "#002c5d",
        "OpenFOAM, 438k": "#309872", "OpenFOAM, 719k": "#0a674f",
        "OpenFOAM with fins, 730k": "#9b429f",
    }
    audit = []
    for key, lift in plotted.items():
        totals = (float(lift.sum()), float(lift[(edges[:-1] >= -.05) & (edges[1:] <= .05)].sum()),
                  float(lift[(edges[:-1] >= -.15) & (edges[1:] <= .15)].sum()))
        main_N, centre_50_N, centre_150_N = totals
        total_N = 2.367 if key == "OpenFOAM with fins, 730k" else main_N
        shares = [100 * value / total_N for value in (centre_50_N, centre_150_N)]
        audit.append(dict(series=key, total_N=total_N, main_bands_N=main_N, outside_bands_N=total_N - main_N,
                          centre_50_N=centre_50_N, centre_150_N=centre_150_N,
                          centre_50_percent=shares[0], centre_150_percent=shares[1]))
        label = f"{key} · {total_N:.3f} N · {shares[0]:.1f}% / {shares[1]:.1f}%"
        ax.stairs(lift, edges * 1000, label=label, color=colors[key],
                  linestyle="--" if key.startswith("Replay") else "-", linewidth=1.4)
    ax.axvspan(-150, 150, color="#dfe9ef", alpha=.55)
    ax.axvspan(-50, 50, color="#bbcddd", alpha=.45)
    ax.axhline(0, color="#4a5662", linewidth=.65)
    ax.set(ylim=(-.004, .155), xlabel="Span station (mm)", ylabel="Wind-axis lift per strip (N)",
           title="B19 strip lift at 4° and 9.649 m/s · neutral elevons")
    ax.grid(axis="y", color="#e5e9eb", linewidth=.6)
    ax.legend(loc="upper center", ncol=2, fontsize=8, title="Total lift · share within ±50 / ±150 mm")
    fig.savefig(output / "b19-span-load.png", dpi=165)
    plt.close(fig)
    with (output / "b19-overlay-summary.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=audit[0].keys())
        writer.writeheader()
        writer.writerows(audit)
    with (output / "b19-4deg-binned.csv").open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["left_mm", "right_mm", *plotted])
        writer.writerows(zip(edges[:-1] * 1000, edges[1:] * 1000, *plotted.values(), strict=True))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--avl", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--bundle", type=Path)
    config = p.parse_args()
    config.out.mkdir(parents=True, exist_ok=False)
    manifest = json.loads(MANIFEST.read_text())
    conditions = manifest["issue_baseline"]
    atmosphere = Atmosphere.from_provenance(conditions["atmosphere"])
    bundle = config.bundle or unpack(config.out / "frozen")
    candidate = read_candidate(bundle)
    if candidate.hashes["sections.json"] != manifest["geometry"]["sections_sha256"]:
        raise ValueError("B19 baseline requires the exact archived sections")
    rows = replay(candidate, atmosphere, conditions["speed_m_s"], config.avl, config.out)
    overlay(config.out, rows, manifest["geometry"]["bare_semispan_m"])
    if any(row["status"] == "failed" for row in rows):
        raise SystemExit(1)
