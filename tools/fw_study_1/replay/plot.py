"""Create Study 1 B19 plots from the saved attempts, with unsupported states marked."""

from argparse import ArgumentParser
import gzip
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D
import numpy as np

COLORS = ("#18678f", "#b34c14")


def read(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)


def lift(directory):
    exact = read(directory / "exact-raw.json.gz")
    fig, axes = plt.subplots(2, 3, figsize=(13.2, 7.4), sharex=True, sharey=True,
                             layout="constrained")
    fig.suptitle("B19 neutral bare wing · archived continuation replay", fontsize=17, weight="bold")
    weight = exact["metadata"]["weight_n"]
    for color, series in zip(COLORS, exact["data"], strict=True):
        for axis, data in zip(axes.flat, series["curves"], strict=True):
            rows = data["samples"]
            angle = np.array([r["alpha_deg"] for r in rows])
            converged = np.array([r["solver_converged"] for r in rows])
            inside = np.array([r["final_table_coverage"] == "within" for r in rows])
            passes = np.array([r["final_polar_screen_passes"] for r in rows])
            lift_n = np.array([r["lift_n"] for r in rows])
            axis.plot(angle, np.where(passes, lift_n, np.nan), color=color, marker="o", ms=2.4)
            axis.plot(angle, np.where(inside & converged & ~passes, lift_n, np.nan),
                      color=color, linestyle=":", marker="o", fillstyle="none", ms=3.5)
            axis.scatter(angle[~inside & converged], lift_n[~inside & converged],
                         c=color, marker="x", s=13, alpha=.7, zorder=4)
            axis.scatter(angle[~converged], np.zeros(np.count_nonzero(~converged)),
                         c=color, marker="v", s=13, zorder=4)
            crossing = data["crossings"].get("1.0")
            if crossing:
                axis.scatter(crossing["alpha_deg"], crossing["lift_n"], color=color,
                             marker="D", s=33, facecolors="none", zorder=5)
            axis.set_title(f"{data['speed_ms']:.3g} m/s")
    for axis in axes.flat:
        axis.axhline(weight, color=".25", lw=1.0, ls="--", zorder=0)
        axis.grid(alpha=.22)
        axis.set_xticks(range(0, 23, 4))
    for axis in axes[-1]:
        axis.set_xlabel("Geometric incidence (°)")
    for axis in axes[:, 0]:
        axis.set_ylabel("Wing lift (N)")
    handles = [
        *[Line2D([0], [0], color=color, label=f"{panels} panels/half") for color, panels in
          zip(COLORS, (32, 64), strict=True)],
        Line2D([0], [0], color=".25", marker="o", linestyle=":", fillstyle="none", label="Confidence below 0.50"),
        Line2D([0], [0], color=".25", marker="x", linestyle="none", label="Outside final lookup"),
        Line2D([0], [0], color=".25", marker="D", linestyle="none", fillstyle="none",
               label="Diagnostic threshold crossing"),
        Line2D([0], [0], color=".25", linestyle="--", label="Weight 9.014 N"),
    ]
    fig.legend(handles=handles, loc="outside lower center", ncol=3, fontsize=9)
    fig.savefig(directory / "b19-lift-vs-incidence.png", dpi=170)
    plt.close(fig)


def span(directory):
    refined = read(directory / "refined-raw.json.gz")
    fig, axes = plt.subplots(2, 2, figsize=(11.5, 7.6), sharex=True, layout="constrained")
    fig.suptitle("B19 · section utilization and confidence near the 8 m/s crossing", fontsize=16, weight="bold")
    for col, data in enumerate(refined["data"]):
        angles = data["diagnostic_crossing"]["alpha_bracket_deg"]
        for color, angle in zip(COLORS, angles, strict=True):
            row = next(s for s in data["samples"] if s["alpha_deg"] == angle)
            strips = row["strips"]
            y = np.asarray(strips["y"]) * 1000
            right = np.flatnonzero(y >= 0)
            right = right[np.argsort(y[right])]
            for ls, key in (("-", "model_utilization"), ("--", "lookup_utilization")):
                axes[0, col].plot(y[right], np.asarray(strips[key])[right], ls=ls, color=color)
            axes[1, col].plot(y[right], np.asarray(strips["polar_confidence"])[right],
                              color=color, label=f"Incidence {angle:.2f}°")
            for ax, label in zip(axes[:, col], ("peak_station_mm", "lowest_confidence_station_mm"), strict=True):
                ax.axvline(row[label], color=color, alpha=.4, lw=1, linestyle=":")
        axes[0, col].set_title(f"{data['half_panels']} panels/half")
        axes[0, col].axhline(1, color=".30", lw=1)
        axes[1, col].axhline(.5, color=".30", lw=1)
        axes[1, col].legend(loc="lower right", fontsize=9)
        axes[1, col].set_xlabel("Span station from centreline (mm)")
        for ax in axes[:, col]:
            ax.grid(alpha=.22)
    axes[0, 0].set_ylabel("Local section CL / table peak")
    axes[1, 0].set_ylabel("Section model confidence")
    fig.legend(handles=[
        Line2D([0], [0], color=".25", label="Diagnostic −2° to 24°"),
        Line2D([0], [0], color=".25", ls="--", label="Full lookup −22° to 32°"),
        Line2D([0], [0], color=".25", ls=":", label="Maximum utilization or minimum confidence station"),
    ], loc="outside lower center", ncol=3, fontsize=8.5)
    fig.savefig(directory / "b19-span-utilization-confidence.png", dpi=170)
    plt.close(fig)


def symmetric_response(directory):
    data = json.loads((directory / "numerics-summary.json").read_bytes())["symmetric_control_response"]
    if not data:
        return
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.6), layout="constrained", sharey=True)
    fig.suptitle("B19 bare wing · symmetric pitch finite difference", fontsize=15, weight="bold")
    for axis, alpha in zip(axes, (4, 6), strict=True):
        for color, n in zip(COLORS, (32, 64), strict=True):
            rows = [r for r in data if r["angle_deg"] == alpha and r["half_panels"] == n]
            speed = [r["speed_ms"] for r in rows]
            values = [r["central_per_deg"]["pitch_nm"] if r.get("all_converged") else np.nan for r in rows]
            supported = [r.get("all_polar_screens_pass", False) for r in rows]
            axis.plot(speed, np.where(supported, values, np.nan), color=color, marker="o",
                      label=f"{n} panels/half")
            axis.scatter(speed, np.where(supported, np.nan, values), facecolors="none", edgecolors=color)
        axis.set_title(f"Fixed incidence {alpha}°", fontsize=11)
        axis.set_xlabel("Speed (m/s)")
        axis.grid(alpha=.22)
    axes[0].set_ylabel("Δ pitch moment / Δ command (N·m/°)")
    handles, _ = axes[0].get_legend_handles_labels()
    axes[1].legend(handles=[*handles, Line2D([0], [0], color=".3", marker="o", fillstyle="none",
                                           ls="none", label="Polar screen fails")], fontsize=9)
    fig.savefig(directory / "b19-symmetric-pitch-vs-speed.png", dpi=170)
    plt.close(fig)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    lift(args.directory)
    span(args.directory)
    if (args.directory / "numerics-summary.json").exists():
        symmetric_response(args.directory)
