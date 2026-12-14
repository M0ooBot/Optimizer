"""Plot the physical section benchmark and B19 extrapolation probes."""

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from .score import attached_branch, read_points, samples
from .solvers import GRID, SOLVERS
from .sources import load_sources


PALETTE = {"XFOIL": "#2563aa", "NeuralFoil": "#bf541e", "NeuralFoil production control": "#72529d"}
MEASURED = "#212c36"


def decorate(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(color="#e1e5e9", linewidth=.6)
    ax.set_axisbelow(True)


def stock_plot(directory):
    blocks = load_sources()
    polars = read_points(directory / "mh45-polar-points.csv")
    errors = defaultdict(list)
    with (directory / "mh45-scored-points.csv").open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            if (row["kind"], row["geometry"], row["ncrit"], row["common"]) == ("drag", "as-built", "9.0", "True"):
                errors[(row["block"], row["solver"])].append((float(row["observed_cl"]), float(row["error"])))

    fig, axes = plt.subplots(4, 3, figsize=(12, 10.7), sharex="col", sharey="col", layout="constrained")
    fig.suptitle("MH45 in the UIUC tunnel · as-built section, free transition at Ncrit 9",
                 x=.04, ha="left", fontsize=16, weight="semibold")
    for (lift_ax, drag_ax, err_ax), lift_block in zip(axes, (b for b in blocks if b.kind == "lift"), strict=True):
        re = lift_block.reynolds
        drag_blocks = [block for block in blocks if block.kind == "drag" and abs(block.reynolds / re - 1) < .04]
        for solver, color in PALETTE.items():
            lookup = polars.get((lift_block.key, "as-built", 9., solver))
            if lookup is not None:
                angles = np.array(sorted(lookup))
                lift_ax.plot(angles, samples([lookup[a] for a in angles], "cl"), color=color, lw=1.35, label=solver)
        for direction, indices in lift_block.branches().items():
            values = lift_block.readings[indices]
            lift_ax.scatter(values[:, 0], values[:, 1], facecolors=MEASURED if direction == "ascending" else "white",
                            edgecolors=MEASURED, linewidths=.7, s=14, zorder=5, label=f"UIUC {direction}")
        lift_ax.set_title(f"Lift Re {re:,}", loc="left", fontsize=10, weight="semibold")

        for block in drag_blocks:
            rows = block.readings
            wake_lo, wake_hi = rows[:, 3:].min(axis=1), rows[:, 3:].max(axis=1)
            drag_ax.errorbar(rows[:, 1], rows[:, 2], yerr=[rows[:, 2] - wake_lo, wake_hi - rows[:, 2]],
                             color=MEASURED, fmt="o", ms=3.3, lw=.7, zorder=5, label="UIUC mean and wake range")
            for solver in SOLVERS:
                lookup = polars[(block.key, "as-built", 9., solver)]
                points = [lookup.get(a) for a in GRID]
                branch = attached_branch(GRID, points)
                selected = [points[i] for i in branch]
                cl, cd = (samples(selected, key) for key in ("cl", "cd"))
                within = (cl >= min(rows[:, 1]) - .07) & (cl <= max(rows[:, 1]) + .07)
                drag_ax.plot(cl[within], cd[within], color=PALETTE[solver], lw=1.15)
                matched = np.asarray(errors[(block.key, solver)])
                if len(matched):
                    err_ax.scatter(matched[:, 0], matched[:, 1] * 1e4, color=PALETTE[solver], s=16,
                                   edgecolor="white", linewidth=.35, label=solver)
        drag_ax.set_title("Drag Re " + " / ".join(f"{block.reynolds:,}" for block in drag_blocks),
                          loc="left", fontsize=10, weight="semibold")
        err_ax.set_title("Matched attached points", loc="left", fontsize=10, weight="semibold")
        err_ax.axhline(0., color=MEASURED, lw=.75)
        for ax in (lift_ax, drag_ax, err_ax):
            decorate(ax)

    for ax, label in zip(axes[-1], ("Section angle of attack (°)", "Section lift coefficient", "Measured section lift coefficient")):
        ax.set_xlabel(label)
    for row in axes:
        for ax, label in zip(row, ("Section lift coefficient", "Section drag coefficient", "Predicted − measured Cd (×10⁻⁴)")):
            ax.set_ylabel(label)
    axes[0, 0].legend(loc="lower right", frameon=True, fontsize=7, ncol=2)
    axes[0, 1].legend(loc="upper left", frameon=True, fontsize=7)
    handles, labels = axes[0, 2].get_legend_handles_labels()
    distinct = dict(zip(labels, handles))
    axes[0, 2].legend(distinct.values(), distinct, loc="lower left", frameon=True, fontsize=7)
    fig.savefig(directory / "mh45-tunnel-benchmark.png", dpi=155)
    plt.close(fig)


def b19_plot(directory):
    report = json.loads((directory / "b19-section-summary.json").read_text())
    predictions = read_points(directory / "b19-section-points.csv")
    focus = ("centre-12", "critical-inboard-12", "elevon-mid-12")
    fig, axes = plt.subplots(2, len(focus), figsize=(12, 7), layout="constrained")
    fig.suptitle("B19 section sensitivities at 12 m/s · two-dimensional model results",
                 x=.04, ha="left", fontsize=16, weight="semibold")
    styles = {"nominal": "--", "exported-neutral": "-", "exported-cruise-command": ":"}
    labels = {"nominal": "Stock", "exported-neutral": "Exported", "exported-cruise-command": "Cruise command"}
    names = ("Centreline", "Inboard W7 station", "Elevon midpoint")
    for j, (section, name) in enumerate(zip(focus, names, strict=True)):
        lift_ax, drag_ax = axes[:, j]
        info = next(row for row in report["geometry"] if row["case"] == section)
        tag = " · above measured Re" if info["mh45_re_coverage"]["drag"] == "above_measured" else ""
        lift_ax.set_title(f"{name} · Re {info['reynolds_streamwise']:,}{tag}", loc="left",
                          fontsize=10, weight="semibold")
        for (identifier, form, ncrit, solver), polar in predictions.items():
            if identifier != section or ncrit != 9.:
                continue
            alpha = np.array(sorted(polar))
            label = f"{solver} · {labels[form]}"
            if solver == "NeuralFoil production control":
                label = "NeuralFoil · production control"
            lift_ax.plot(alpha, samples([polar[a] for a in alpha], "cl"), color=PALETTE[solver],
                         linestyle=styles[form], lw=1.5, label=label)
            grid = [polar[a] for a in GRID]
            branch = attached_branch(GRID, grid)
            selected = [grid[i] for i in branch]
            drag_ax.plot(samples(selected, "cl"), samples(selected, "cd"), color=PALETTE[solver],
                         linestyle=styles[form], lw=1.5)
        lift_ax.set(xlabel="Section angle of attack (°)", xlim=(-6., 19.))
        drag_ax.set(xlabel="Section lift coefficient", xlim=(-.2, 1.15), ylim=(0., .032))
        for ax in (lift_ax, drag_ax):
            decorate(ax)
    axes[0, 0].set_ylabel("Section lift coefficient")
    axes[1, 0].set_ylabel("Section drag coefficient")
    for ax in (axes[0, 0], axes[0, -1]):
        ax.legend(frameon=True, loc="lower right", fontsize=7)
    fig.savefig(directory / "b19-section-sensitivities.png", dpi=155)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("stock", "b19"))
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    (stock_plot if args.kind == "stock" else b19_plot)(args.directory)
