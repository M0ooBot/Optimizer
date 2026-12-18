"""Render offline load-shape and cumulative force comparisons for M4."""
import argparse
from pathlib import Path

import matplotlib.pyplot as plt

from tools.fw_m4_cfd_replay import load_historical, native_avl


def render(avl, output):
    historical, native, *_ = load_historical()
    current, _ = native_avl(avl)
    curves = {"Replay LL16": historical["Replay LL16"], "M4 AVL": current, **native}
    fig, axes = plt.subplots(2, figsize=(9, 7), sharex=True, layout="constrained")
    for (label, curve), color in zip(curves.items(), ("#7d54a3", "#292d35", "#25788d", "#b04c19"), strict=True):
        x = [curve.strips[0].left, *(s.right for s in curve.strips)]
        y = [1000 * s.lift / (s.right - s.left) for s in curve.strips]
        axes[0].stairs(y, x, baseline=None, label=label, color=color, linewidth=1.5)
        axes[1].plot(x, [0., *(curve.integrate(x[0], edge) for edge in x[1:])],
                     color=color, linewidth=1.5)
    for ax in axes:
        ax.axvspan(-150, 150, color="#7b8191", alpha=.09)
        ax.axvspan(-50, 50, color="#7b8191", alpha=.17)
        ax.grid(axis="y", alpha=.2)
    axes[0].set(title="Bare B19 at 4° and 9.649435 m/s", ylabel="Lift per span (N/m)")
    axes[0].legend(loc="upper left")
    axes[1].set(xlabel="Span station (mm)", ylabel="Cumulative lift from left tip (N)")
    fig.savefig(output, dpi=170)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("avl", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    render(args.avl, args.output)
