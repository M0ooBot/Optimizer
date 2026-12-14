"""Plot raw and fitted XFOIL signed error at the ten measured MH45 cruise points."""

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch


def draw(report, output):
    rows = [row for row in report["scores"]["rows"] if row["cruise"]]
    figure, axis = plt.subplots(figsize=(8.4, 5.4), layout="constrained")
    axis.axvspan(-15, 15, color="#e3edeb", zorder=0)
    axis.axvline(0, color="#7a9396", alpha=.7, linewidth=.8, zorder=1)
    linestyle = dict(color="#a4abae", linewidth=.65, alpha=.8)
    raw_c, fit_c = "#246d74", "#be4f33"
    labels, legend = [], []
    for index, row in enumerate(rows):
        reynolds = int(row["block"].split("-")[-1])
        labels.append(f"{reynolds:,}     {row['measured_cl']:.3f}")
        fit, raw = (row[method]["relative_error"] for method in ("A", "raw"))
        if fit is not None and raw is not None:
            axis.plot([100*fit, 100*raw], [index - .13, index + .13], **linestyle)
        if index and rows[index-1]["block"] != row["block"]:
            axis.axhline(index - .5, linewidth=.65, color="#dfe4e6", zorder=0)
        for marker, result, offset, color in (("o", fit, -.13, fit_c), ("D", raw, .13, raw_c)):
            if result is None:
                axis.annotate("×  missing bracket", (-29.1, index + offset), color=color,
                              xytext=(0, -3.5), textcoords="offset points", fontsize=8.5)
            else:
                axis.scatter(100*result, index + offset, color=color, marker=marker, s=38, zorder=3)
    axis.set(yticks=range(len(rows)), yticklabels=labels, ylim=(len(rows)-.5, -.5), xlim=(-31, 16))
    axis.set_xlabel("Signed Cd error against measured wake-average (%)")
    axis.set_title("MH45 cruise-point drag errors", loc="left", fontsize=16, pad=14, fontweight="semibold")
    axis.tick_params(axis="both", length=0)
    axis.set_ylabel("Reynolds number    Cl", labelpad=12)
    for direction in ("left", "top", "right"):
        axis.spines[direction].set_visible(False)
    axis.spines["bottom"].set_color("#9aaeb3")
    legend.extend([
        Line2D([0], [0], color="white", marker="o", markerfacecolor=fit_c, label="Fitted XFOIL"),
        Line2D([0], [0], color="white", marker="D", markerfacecolor=raw_c, label="Raw closed-edge XFOIL"),
        Patch(facecolor="#e3edeb", edgecolor="none", label="±15% target"),
    ])
    axis.legend(handles=legend, frameon=False, loc="upper right", fontsize=9)
    figure.savefig(output, dpi=200, facecolor="white")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("report", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    draw(json.loads(args.report.read_text()), args.output)


if __name__ == "__main__":
    main()

