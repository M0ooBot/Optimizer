"""Plot directly solved B19 loading and sampled stall margin without filling gaps."""

from argparse import ArgumentParser
import gzip
import json
from pathlib import Path

from matplotlib import pyplot as plt
from matplotlib.lines import Line2D
import numpy as np

COLORS = {"A": "#23678a", "B": "#a4511b"}
LABEL = {"A": "A · LL16", "B": "B · AVL"}


def records(output, method):
    source = output/"states"/method/"base"/"primary"/"v-8"/"states.jsonl.gz"
    with gzip.open(source, "rt", encoding="utf-8") as stream:
        return list(map(json.loads, stream))


def render(output):
    figure, (loads, margins) = plt.subplots(1, 2, figsize=(11.8, 4.65), layout="constrained")
    handles = []
    for method in ("A", "B"):
        data = records(output, method)
        color = COLORS[method]
        fixed = [row["case"] for row in data if row["case"]["work_stage"] == "fixed-incidence"]
        for supported, shape in ((True, "o"), (False, "x")):
            points = [row for row in fixed if row["numerical_state_valid"]
                      and row["attached_domain_supported"] == supported]
            loads.scatter([row["alpha_deg"] for row in points], [row["lift_n"] for row in points],
                          color=color, marker=shape, s=23)
        weight = next(row["case"] for row in data if row["case"].get("demand_target") == "weight")
        if method == "B" and weight["algebraic_demand_matched"]:
            loads.scatter(weight["alpha_deg"], weight["lift_n"], color=color, marker="x", s=52)
            loads.annotate(f'{weight["alpha_deg"]:.2f}°', (weight["alpha_deg"], weight["lift_n"]),
                           xytext=(4, 6), textcoords="offset points", fontsize=8, color=color)
        sample = next(row["strips"] for row in data if row["case"]["alpha_deg"] == 8.
                      and not row["case"].get("demand_target"))
        positive = sorted((row for row in sample if row["y_m"] > 0.), key=lambda row: row["y_m"])
        x = np.array([row["y_m"]*1_000 for row in positive])
        has_polar = np.array([row["operating_polar_supported"] for row in positive])
        y = np.array([row["cl_margin"] if ok else np.nan for row, ok in zip(positive, has_polar, strict=True)])
        margins.plot(x, y, color=color, linewidth=1.45, linestyle="-" if method == "A" else "--")
        margins.scatter(x[~has_polar], [-.03 if method == "A" else -.09]*sum(~has_polar),
                        color=color, marker="|", s=14)
        handles.append(Line2D([], [], color=color, label=LABEL[method], lw=1.6,
                              linestyle="-" if method == "A" else "--"))
    loads.axhline(weight["target_lift_n"], color="#5d6060", linestyle=":", linewidth=1.3)
    loads.text(.35, weight["target_lift_n"]+.2, "Weight target", color="#555555", fontsize=8)
    loads.set(xlabel="Aircraft incidence (°)", ylabel="Wind-axis lift (N)", title="Direct 8 m/s probes")
    margins.axhline(0., color="#666666", linewidth=.7)
    margins.set(xlabel="Span from centre (mm)", ylabel="Section peak minus demanded Cl",
                title="Same incidence, 8° at 8 m/s")
    margins.grid(alpha=.22)
    loads.grid(alpha=.22)
    loads.legend(handles=[
        *handles,
        Line2D([], [], marker="o", linestyle="none", color="#535454", label="Pointwise A screen"),
        Line2D([], [], marker="x", linestyle="none", color="#535454", label="Unqualified load"),
    ], loc="upper left", fontsize=8, frameon=False)
    margins.legend(handles=[
        Line2D([], [], color=COLORS["A"], label="A section screen"),
        Line2D([], [], color=COLORS["B"], linestyle="--", label="B wake-angle proxy"),
        Line2D([], [], marker="|", color="#535454", linestyle="none", label="Local screen gap"),
    ], loc="lower right", fontsize=8, frameon=False)
    figure.savefig(output/"b19-direct-and-margin.png", dpi=175)
    plt.close(figure)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    render(parser.parse_args().out)
