"""Plot the historical 5° span loading and the isolated sweep effect."""

import argparse
from pathlib import Path

import matplotlib.pyplot as plt

from tools.aero29.cfd.compare_sa import rows_by_edge


def stairs(axis, loads, **kwargs):
    edges = sorted(loads)
    axis.stairs([loads[key] for key in edges], [edges[0][0], *[edge[1] for edge in edges]], **kwargs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False, "font.size": 10,
                         "figure.dpi": 180, "axes.titleweight": "bold"})
    names = ("c4-alpha-5", "c4-sweep-only-alpha-5", "c5-alpha-5")
    labels = ("C4", "C4 sweep-only", "C5")
    colors = ("#344972", "#008078", "#c35130")
    chart, (forces, shares, effect) = plt.subplots(3, 1, sharex=True, figsize=(8.2, 8.0), layout="constrained")
    for name, label, color in zip(names, labels, colors, strict=True):
        raw = rows_by_edge(args.folder, name, "lift_n")
        normalized = rows_by_edge(args.folder, name, "lift_fraction")
        stairs(forces, raw, linewidth=1.8, color=color, label=label)
        stairs(shares, {edge: value * 100 for edge, value in normalized.items()}, linewidth=1.8, color=color)
    for prefix, color, label in [("", "#008078", "Fine grid"), ("coarse-", "#612e75", "Coarse grid"),
                                 ("continued-", "#a06124", "Fine grid, continued")]:
        baseline = f"{prefix}{names[0]}"
        changed = f"{prefix}{names[1]}"
        if not (args.folder / f"{baseline}-strips.csv").exists():
            continue
        original = rows_by_edge(args.folder, baseline, "lift_n")
        swept = rows_by_edge(args.folder, changed, "lift_n")
        delta = {key: swept.get(key, 0) - original.get(key, 0) for key in original.keys() | swept.keys()}
        stairs(effect, delta, linewidth=1.7, color=color, label=label)
    for axis in (forces, shares, effect):
        axis.axhline(0, lw=0.7, color="#6b7280")
        axis.axvspan(-315.6, 315.6, color="#a6a7ad", alpha=0.15, zorder=0)
        axis.grid(axis="y", alpha=0.16, zorder=0)
        axis.set_xlim(-550, 550)
    forces.set_title("C4 and C5 neutral CFD at 5° and 8.45 m/s", loc="left")
    forces.set_ylabel("Lift per 25 mm band (N)")
    forces.legend(frameon=False, ncol=3)
    shares.set_ylabel("Share of total lift (%)")
    effect.set_ylabel("Sweep-only change (N)")
    effect.legend(frameon=False, ncol=2)
    effect.set_xlabel("Span coordinate (mm)")
    chart.savefig(args.folder / "history-sa-span.png", dpi=180, facecolor="white")


if __name__ == "__main__":
    main()
