"""Recover wind-axis strip lift from native AVL body forces at both test speeds."""
import csv
import json
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
import numpy as np

from tools.aero29.baseline.solvers import _avl_analysis, _avl_geometry, _avl_strips, _fs_rows
from tools.aero29.cruise.pitch import load_study


def main(base):
    _, study, model = load_study(base / "frozen")
    report = json.loads((base / "results.json").read_text())
    air = model.atmosphere
    plane = study.avl.airplane
    cases = [(c, base) for c in report["cases"] if c["speed_ms"] == 8]
    for name in ("full", "off", "steady-cap", "steady-level"):
        folder = base / f"10-{name}"
        cases.append((json.loads((folder / "case.json").read_text())["case"], folder))
    analysis = _avl_analysis(study.setup.candidate, plane, 12, air, 0, 0, report["cg"], study.avl.executable)
    edges, tangents = _avl_geometry(analysis, 12, 40)
    fig, axes = plt.subplots(2, 1, figsize=(10.6, 7.1), sharex=True)
    labels = {"full": ("#086268", "Full thrust at 15°"), "steady-cap": ("#c35a1e", "Steady 15° trim"),
              "off": ("#636b88", "Power off at 0°")}
    records = []
    for case, directory in cases:
        state = case["state"]
        v, label = case["speed_ms"], case["mode"]
        src = directory / "avl" / state["id"]
        fs = _fs_rows(src.with_suffix(".fs").read_text(), machine=True)
        body = _fs_rows(src.with_suffix(".fsb").read_text(), machine=True, body=True)
        data = _avl_strips(np.round(fs, 4), fs, body, edges, tangents, v, state["alpha_deg"], air)
        assert abs(data["lift_N"].sum()-state["lift_n"]) < .001
        for i in range(len(data["y_m"])):
            records.append(dict(speed_ms=v, case=label, source=state["id"], **{k: arr[i] for k, arr in data.items()}))
        if label not in labels:
            continue
        y = data["y_m"] * 1000
        width = np.abs(data["right_m"] - data["left_m"])
        load = np.divide(data["lift_N"], width, out=np.full_like(width, np.nan), where=width>1e-8)
        keep = (y > 0) & (y <= 473.708)
        ax = axes[0 if v == 8 else 1]
        color, caption = labels[label]
        ax.plot(y[keep], load[keep], lw=2, color=color, label=caption,
                ls={"off":"--","full":"-","steady-cap":"-."}[label])
        if label == "full":
            for r in state["profile"]["strips"]:
                if r["section_cd"] is None:
                    x = r["station_y_m"]*1000
                    ax.plot(x, load[np.argmin(abs(y-x))], "o", color="#a22645", ms=7, zorder=8)
    with (base / "strip-loads.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=records[0])
        writer.writeheader()
        writer.writerows(records)
    for ax, v in zip(axes, [8, 10]):
        ax.set_xlim(0,474)
        ax.set_ylabel("Lift per span (N/m)")
        ax.set_title(f"{v} m/s", fontweight="bold", loc="left", fontsize=12, pad=4)
        ax.grid(axis="y", alpha=.23)
        ax.spines[["right","top"]].set_visible(False)
    axes[1].set_xlabel("Distance from centreline (mm)")
    axes[0].legend(loc="lower left", ncol=3, bbox_to_anchor=(0,1.16), frameon=False)
    fig.suptitle("B19   /   Starboard main-wing loading", x=.10, y=.974, ha="left", fontsize=18, fontweight="bold")
    fig.text(.10,.050,"The red dot marks a gap in the original section drag table. AVL still returned lift at that station.",fontsize=10)
    fig.text(.10,.021,"Warm day, forward CG, uncut geometry. Both wings, tip blends and fins are included in the CSV.",fontsize=10)
    fig.subplots_adjust(left=.10,right=.966,top=.783,bottom=.154,hspace=.30)
    fig.savefig(base / "loading.png",dpi=120)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
