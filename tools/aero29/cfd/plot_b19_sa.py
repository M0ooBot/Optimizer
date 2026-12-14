"""Plot integrated B19 loads and the within-band lift increments on one grid."""

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


def load_strip(path):
    data = np.genfromtxt(path, delimiter=",", names=True)
    edges = np.r_[data["left_mm"], data["right_mm"][-1]]
    return edges, data["lift_n"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False, "font.size": 10,
                         "figure.dpi": 180, "axes.titleweight": "bold"})
    chart, (forces, increment) = plt.subplots(2, 1, sharex=True, figsize=(8.2, 6.2), layout="constrained")
    angles = (0, 4, 8, 12)
    colors = ("#676e81", "#157889", "#d05633", "#6f4999")
    prior = None
    for alpha, color in zip(angles, colors):
        path = args.folder / f"b19-fine-{alpha}-strips.csv"
        if not path.exists():
            continue
        edges, lifts = load_strip(path)
        forces.stairs(lifts, edges, linewidth=1.8, label=f"{alpha}°", color=color)
        if prior is not None:
            old_edges, old_lifts, old_alpha = prior
            np.testing.assert_allclose(old_edges, edges, rtol=0., atol=1e-7)
            increment.stairs((lifts - old_lifts) / (alpha - old_alpha), edges, linewidth=1.8,
                             label=f"{old_alpha}° to {alpha}°", color=color)
        prior = edges, lifts, alpha
    for axis in (forces, increment):
        axis.axhline(0, lw=0.7, color="#6b7280")
        axis.axvspan(-150, 150, color="#a6a7ad", alpha=0.18, zorder=0)
        axis.grid(axis="y", alpha=0.16, zorder=0)
        axis.legend(frameon=False, ncol=4)
        axis.set_xlim(-475, 475)
    forces.set_title("B19 bare-wing loading on the same OpenFOAM SA grid", loc="left")
    forces.set_ylabel("Lift per 25 mm band (N)")
    increment.set_ylabel("Lift change per degree (N/°)")
    increment.set_xlabel("Span coordinate (mm)")
    chart.savefig(args.folder / "b19-sa-span.png", dpi=180, facecolor="white")


if __name__ == "__main__":
    main()
