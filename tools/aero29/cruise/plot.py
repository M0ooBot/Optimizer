"""Produce the cruise drag-versus-lift figure and a paired bare-wing comparison."""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from ..baseline.freeze import write_json


def speed_rows(report, speed, geometry):
    return [row for row in report["sweeps"]
            if row.get("speed_m_s") == speed and row.get("geometry") == geometry and "lift_N" in row]


def common_bare_lift(bare):
    """Interpolate each branch only over its shared, increasing lift range."""
    if any("production" not in row for row in bare):
        return {"status": "unsupported", "reason": "A production LL8 state failed inside the declared sweep"}
    avl_lift = np.array([row["lift_N"] for row in bare])
    avl_drag = np.array([row["profiles"]["streamwise"]["drag_N"] for row in bare], dtype=float)
    ll_lift = np.array([row["production"]["lift_N"] for row in bare])
    ll_drag = np.array([row["production"]["drag_N"] for row in bare])
    if min(len(avl_lift), len(ll_lift)) < 2 or not np.isfinite(avl_drag).all():
        return {"status": "unsupported", "reason": "Missing AVL or LL drag coverage across the stated sweep"}
    if not np.all(np.diff(avl_lift) > 0) or not np.all(np.diff(ll_lift) > 0):
        return {"status": "unsupported", "reason": "The full declared sweep has a nonmonotonic lift branch"}
    low, high = max(avl_lift[0], ll_lift[0]), min(avl_lift[-1], ll_lift[-1])
    if low >= high:
        return {"status": "unsupported", "reason": "No shared lift interval"}
    lift = np.linspace(low, high, 5)
    avl = np.interp(lift, avl_lift, avl_drag)
    ll = np.interp(lift, ll_lift, ll_drag)
    difference = avl - ll
    return dict(status="ok", force_basis="Both bare surfaces with the saved 12 m/s pitch command",
                lift_N=lift.tolist(), avl_streamwise_N=avl.tolist(), ll8_N=ll.tolist(),
                difference_avl_minus_ll8_N=difference.tolist(),
                paired_bias_N=float(difference.mean()), paired_mae_N=float(abs(difference).mean()),
                max_absolute_difference_N=float(abs(difference).max()))


def drag_figure(report, output):
    fig, axes = plt.subplots(2, 2, figsize=(11.7, 7.7), layout="constrained", sharey="row")
    fig.suptitle("B19 drag versus lift", x=.015, ha="left", fontsize=19, weight="bold")
    colors = {"streamwise": "#067775", "perpendicular": "#6f4f99", "production": "#be522c"}
    comparisons = []
    for col, speed in enumerate((12., 16.)):
        full, bare = (speed_rows(report, speed, geometry) for geometry in ("full", "bare"))
        comparisons.append({"speed_m_s": speed, **common_bare_lift(bare)})
        for ax, rows, title in zip(axes[:, col], (full, bare),
                                   ("Finned lift authority", "Bare surface only"), strict=True):
            ax.set_title(f"{speed:g} m/s · {title}", loc="left", fontsize=12)
            ax.grid(axis="y", color="#d7dfe3", linewidth=.8)
            ax.spines[["top", "right"]].set_visible(False)
            for convention, style in (("streamwise", "-"), ("perpendicular", "--")):
                lift = [r["lift_N"] for r in rows]
                drag = [r["profiles"][convention]["drag_N"] for r in rows]
                ax.plot(lift, drag, style, marker="o", markersize=4, color=colors[convention],
                        label=f"AVL + NeuralFoil, {convention}")
            if rows and bare:
                ll_by_angle = {row["alpha_deg"]: row["production"] for row in bare if "production" in row}
                common = [row for row in rows if row["alpha_deg"] in ll_by_angle]
                ll = [ll_by_angle[row["alpha_deg"]] for row in common]
                lift = [row["lift_N"] for row in common] if rows is full else [row["lift_N"] for row in ll]
                ax.plot(lift, [row["drag_N"] for row in ll], color=colors["production"], marker="s", markersize=4,
                        label="Production LL8 drag")
            ax.set_xlabel("Wind-axis aerodynamic lift (N)")
            if col == 0:
                ax.set_ylabel("Wind-axis drag (N)")
        ax = axes[0, col]
        for suffix, method in (("production", "production"), ("streamwise", "streamwise"),
                               ("perpendicular", "perpendicular")):
            case = next((row for row in report["cases"]
                         if row["case"] == f"v{speed:g}-{suffix}-retrim" and row["status"] == "ok"), None)
            if case is not None and method in case["comparison"]:
                sample = case["comparison"][method]
                ax.scatter(sample["lift_N"], sample["drag_N"], color=colors[method], marker="D",
                           s=64, linewidths=.8, edgecolors="white", label=None, zorder=5)
        if col == 0:
            ax.legend(loc="upper left", fontsize=8.5, frameon=False)
    fig.savefig(output / "b19-drag-versus-lift.png", dpi=175)
    plt.close(fig)
    write_json(output / "b19-bare-matched-lift.json", comparisons)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    drag_figure(json.loads(args.study.read_text()), args.output)
