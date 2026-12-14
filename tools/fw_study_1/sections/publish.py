"""Package Experiment 2 evidence and plot paired B19 and physical MH45 comparisons."""

import argparse
import csv
import gzip
import json
from pathlib import Path
import shutil

import matplotlib.pyplot as plt
import numpy as np

from tools.aero29.baseline.freeze import write_json
from tools.aero29.sections.score import errors
from .score_mh45 import read_predictions

COLOR = {"NeuralFoil": "#126e82", "XFOIL": "#bb5b2f"}


def numeric(rows, key):
    return np.array([float(row[key]) if row.get(key) not in (None, "") else np.nan for row in rows])


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def check_b19(polar, output):
    groups = {}
    for row in read_rows(polar / "polar-points.csv"):
        if row["group"] != "b19" or (float(row["alpha_deg"]) == 0. and row["branch"] == "negative"):
            continue
        group = groups.setdefault((row["foil"], int(row["reynolds"])), {})
        group.setdefault(row["solver"], {})[float(row["alpha_deg"])] = row
    by_case = []
    for (foil, reynolds), group in groups.items():
        xfoil, neuralfoil = group["XFOIL"], group["NeuralFoil"]
        shared = [angle for angle, point in xfoil.items() if point["cl"] and neuralfoil[angle]["cl"]]
        primary = [angle for angle in shared if -2 <= angle <= 8]
        difference = lambda field: errors([float(xfoil[a][field])-float(neuralfoil[a][field]) for a in primary])
        by_case.append(dict(foil=foil, reynolds=reynolds, attempted=len(xfoil), common=len(shared),
                            attached_requested=sum(-2 <= a <= 8 for a in xfoil), attached_common=len(primary),
                            xfoil_minus_neuralfoil_attached_cl=difference("cl"),
                            xfoil_minus_neuralfoil_attached_cd=difference("cd")))
    write_json(output / "b19-section-grid-comparison.json", by_case)


def plot_wing(directory, output):
    results = json.loads((directory / "wing-results.json").read_text(encoding="utf-8"))
    strips = read_rows(directory / "wing-strips.csv")
    fig, ax = plt.subplots(2, 2, figsize=(11., 7.8), layout="constrained")
    for solver, track in results["arms"].items():
        color = COLOR[solver]
        angle = numeric(track, "incidence_deg")
        full = np.array([row["final_polar_state_supported"] for row in track])
        lift = numeric(track, "lift_n")
        ax[0, 0].plot(angle, lift, color=color, ls=":", alpha=.7)
        ax[0, 0].scatter(angle[full], lift[full], color=color, label=f"{solver} · final strips covered")
        ax[0, 0].scatter(angle[~full], lift[~full], edgecolors=color, facecolors="none", label=f"{solver} · unresolved strips")
        qualified = [row for row in strips if row["flow_source"] == "NeuralFoil" and row["polar_source"] == solver
                     and float(row["incidence_deg"]) == 6.25 and float(row["y_m"]) > 0.]
        qualified.sort(key=lambda row: float(row["y_m"]))
        station = 1000*numeric(qualified, "y_m")
        use = numeric(qualified, "diagnostic_utilization")
        wide = numeric(qualified, "wide_utilization")
        unbounded = np.array([row["diagnostic_peak_bracketed"] == "False" for row in qualified])
        ax[0, 1].plot(station, use, color=color, label=solver)
        ax[0, 1].scatter(station[unbounded], use[unbounded], edgecolors=color, facecolors="none", zorder=3, s=27)
        ax[1, 0].plot(station, wide, color=color, label=solver)
        unbounded_wide = np.array([row["wide_peak_bracketed"] == "False" for row in qualified])
        ax[1, 0].scatter(station[unbounded_wide], wide[unbounded_wide], edgecolors=color,
                         facecolors="none", zorder=3, s=27)
        if solver == "NeuralFoil":
            ax[1, 1].plot(station, numeric(qualified, "confidence"), color=color)
    ax[0, 0].set(title="Fixed-incidence coupled VSM", xlabel="Body incidence (°)", ylabel="Lift (N)")
    ax[0, 1].set(title="−2° to 24° sampled section limit", xlabel="Span station (mm)", ylabel="Local Cl / sampled maximum")
    ax[1, 0].set(title="−22° to 32° sampled section limit", xlabel="Span station (mm)", ylabel="Local Cl / sampled maximum")
    ax[1, 1].set(title="NeuralFoil confidence at the same states", xlabel="Span station (mm)", ylabel="Analysis confidence")
    for a in (ax[0, 1], ax[1, 0]):
        a.axhline(1, color=".4", lw=1, ls="--")
        a.scatter([], [], edgecolors=".35", facecolors="none", s=27, label="Sampled peak unbounded")
    ax[1, 1].axhline(.5, color=".4", lw=1, ls="--", label="Original confidence floor")
    for a in ax.flat:
        a.grid(alpha=.22)
    for a in ax.flat:
        a.legend(fontsize=7.5)
    fig.suptitle("Bare B19 at 8 m/s · span profiles compare both polars on the NeuralFoil flow at 6.25°", fontsize=12.5)
    fig.savefig(output / "b19-source-substitution.png", dpi=180)
    plt.close(fig)


def plot_physical(polar, output):
    rows = read_rows(output / "mh45-physical-points.csv")
    trials = read_predictions(polar / "polar-points.csv")
    fig, ax = plt.subplots(1, 2, figsize=(11.1, 4.45), layout="constrained")
    for branch in ("ascending", "descending"):
        block = "lift-102100"
        measured = [r for r in rows if r["block"] == block and r["direction"] == branch and r["solver"] == "XFOIL"]
        ls = "-" if branch == "ascending" else "--"
        ax[0].plot(numeric(measured, "alpha_deg"), numeric(measured, "observed_cl"), color=".25",
                   marker="o", ms=2.8, lw=1.1, ls=ls, label=f"Measured {branch}")
        for source, color in COLOR.items():
            values = trials[block, branch, source]
            angle = sorted(values)
            ax[0].plot(angle, [values[a].get("cl", np.nan) for a in angle], color=color, lw=1.1, ls=ls,
                       label=f"{source} {branch}")
    block = "drag-101100"
    measured = [r for r in rows if r["block"] == block and r["solver"] == "XFOIL" and r["eligible"] == "True"]
    obs = numeric(measured, "observed_cd")
    spread = np.vstack([numeric(measured, f"wake{i}_cd") for i in range(1, 5)])
    ax[1].errorbar(numeric(measured, "observed_cl"), obs, yerr=[obs-spread.min(axis=0), spread.max(axis=0)-obs],
                   color=".25", capsize=2.8, fmt="o", ms=3.5, lw=1.1, label="Measured mean and four-wake range")
    for source, color in COLOR.items():
        selection = [r for r in rows if r["block"] == block and r["solver"] == source and r["paired"] == "True"]
        ax[1].scatter(numeric(selection, "observed_cl"), numeric(selection, "predicted_cd"), color=color,
                      s=16, label=f"{source} common lift")
    ax[0].set(title="Lift, Re 102,100", xlabel="Section angle (°)", ylabel="Section Cl")
    ax[1].set(title="Drag at matched Cl, Re 101,100", xlabel="Section Cl", ylabel="Section Cd")
    for a in ax:
        a.grid(alpha=.22)
        a.legend(fontsize=7.5)
    fig.suptitle("Clean MH45 · common fitted contour for both section solvers", fontsize=12)
    fig.savefig(output / "mh45-matched-contour.png", dpi=180)
    plt.close(fig)


def archive_csv(source, destination):
    with source.open("rb") as inp, destination.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as out:
            shutil.copyfileobj(inp, out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--polars", required=True, type=Path)
    parser.add_argument("--wing", required=True, type=Path)
    parser.add_argument("--warm-polars", type=Path)
    parser.add_argument("--warm-wing", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    check_b19(args.polars, args.out)
    plot_wing(args.wing, args.out)
    plot_physical(args.polars, args.out)
    for folder, name in ((args.polars, "polar-points.csv"), (args.wing, "wing-strips.csv")):
        archive_csv(folder / name, args.out / f"{name}.gz")
    for name in ("polar-run.json", "polar-solves.json", "b19-xfoil-raw.tar.gz",
                 "mh45-drag-xfoil-raw.tar.gz", "mh45-lift-xfoil-raw.tar.gz"):
        shutil.copy2(args.polars / name, args.out / name)
    shutil.copy2(args.wing / "wing-results.json", args.out / "wing-results.json")
    for folder, source, target in ((args.warm_polars, "polar-run.json", "warm-polar-run.json"),
                                   (args.warm_wing, "wing-results.json", "warm-wing-timing.json")):
        if folder:
            payload = json.loads((folder / source).read_text(encoding="utf-8"))
            if source == "wing-results.json":
                payload.pop("arms")
                payload.pop("crossings")
            write_json(args.out / target, payload)


if __name__ == "__main__":
    main()
