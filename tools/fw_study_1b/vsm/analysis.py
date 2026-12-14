"""Offline method C continuity, demand and spanwise evidence reduction."""

from argparse import ArgumentParser
from collections import Counter
import csv
import gzip
import json
from pathlib import Path

import numpy as np

from ..geometry.fixtures import CASE_IDS
from .peak import first_passage
from .run import N_PANELS, SPEEDS, write_json


def read_rows(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def forces_by_region(strips, manifest):
    edges = np.asarray([(s["edge_lo_m"], s["edge_hi_m"]) for s in strips])
    forces = np.asarray([s["lift_n"] for s in strips])
    widths = edges[:, 1] - edges[:, 0]
    if np.any(widths <= 0):
        raise ValueError("Folded integration requires positive strip widths")

    def integrate(lo, hi):
        right = np.maximum(0., np.minimum(edges[:, 1], hi) - np.maximum(edges[:, 0], lo))
        left = np.maximum(0., np.minimum(edges[:, 1], -lo) - np.maximum(edges[:, 0], -hi))
        return float((right + left) @ (forces / widths))

    bins = np.asarray(manifest["bin_edges_m"])
    lift = np.asarray([integrate(a, b) for a, b in zip(bins[:-1], bins[1:], strict=True)])
    total = float(forces.sum())
    elevon = manifest["control_y_m"]
    return dict(
        inner150_fraction=integrate(0., .15) / total,
        outer40_fraction=integrate(manifest["outer40_boundary_m"], manifest["semispan_m"]) / total,
        elevon_fraction=integrate(*elevon) / total,
        folded_closure_n=float(lift.sum() - total), folded_force_n=lift, folded_force_per_span_n_m=lift / np.diff(bins),
    )


def emit_csv(path, rows):
    columns = list(dict.fromkeys(k for row in rows for k in row))
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def reduce(directory, manifest):
    data = {name: read_rows(directory / f"controlled-{name}.jsonl.gz") for name in CASE_IDS}
    submitted = json.loads((directory / "controlled-events.json").read_bytes())["events"]
    by_event = {(e["track"]["variant"], e["track"]["panels_per_half"], e["track"]["speed_ms"]): e
                for e in submitted}
    counts = Counter()
    audit, raw_demands, alternates = [], [], []
    for name, rows in data.items():
        raw_demands.extend(dict(r["case"], **forces_by_region(r["strips"], manifest))
                           if r["strips"] and r["case"].get("demand_supported") else r["case"]
                           for r in rows if r["case"].get("demand_target"))
        for row in rows:
            case = row["case"]
            if case["attempted"]:
                counts["attempted"] += 1
                counts["converged"] += bool(case["solver_converged"])
                counts["pass_operating_polar_screen"] += bool(case.get("operating_polar_supported"))
                counts["pass_whole_wing_peak_screen"] += bool(case.get("event_eligible"))
                for field in ("trial_angle_queries", "trial_angle_clips_below", "trial_angle_clips_above",
                              "re_refresh_row_clips"):
                    counts[field] += case.get(field, 0)
        saved = directory / f"{name}-cl010-lower-subinterval.jsonl.gz"
        diag = read_rows(saved) if saved.exists() else []
        for n in N_PANELS:
            primary = [r for r in rows if r["case"]["panels_per_half"] == n and r["case"].get("demand_supported")
                       and r["case"].get("demand_target") == "cl_0.10"]
            tested = [r for r in diag if r["case"]["panels_per_half"] == n and r["case"].get("demand_supported")]
            if primary or tested:
                record = (primary or tested)[0]
                context = record["case"]
                metrics = forces_by_region(record["strips"], manifest)
                alternates.append(dict(
                    variant=name, panels_per_half=n, matched=True, scope="primary" if primary else "diagnostic",
                    alpha_deg=context["alpha_deg"], cl=context["cl"], residual_n=context["demand_residual_n"],
                    **{k: v for k, v in metrics.items() if not k.startswith("folded_force")},
                ))
            else:
                alternates.append(dict(variant=name, panels_per_half=n, matched=False))
            for speed in SPEEDS:
                original = by_event[name, n, speed]
                path = [r for r in rows if r["case"]["configuration"] == "primary"
                        and r["case"]["attempt_stage"] == "scheduled" and r["case"]["speed_ms"] == speed
                        and r["case"]["panels_per_half"] == n]
                post_gate = first_passage(path)
                if post_gate and not original["event_supported"]:
                    raise ValueError("The stricter offline event gate introduced a new passage")
                changed = original["event_supported"] and post_gate is None
                supported_angles = [r["case"]["alpha_deg"] for r in path if r["case"]["operating_polar_supported"]]
                audit.append(dict(
                    variant=name, speed_ms=speed, panels_per_half=n, attempted_count=len(path),
                    valid_polar_states=len(supported_angles), last_operating_angle_deg=max(supported_angles, default=None),
                    supported_peak_strips_at_last_supported_angle=next(
                        (r["case"]["supported_peak_panel_count"] for r in reversed(path)
                         if r["case"]["operating_polar_supported"]), None,
                    ),
                    original_local_passage=original["event_supported"], whole_wing_passage=original["whole_wing_event_supported"],
                    stricter_connected_gate_changes_passage=changed,
                    conditional_speed_result="no_supported_high_speed_anchor" if not any(
                        by_event[name, n, v]["whole_wing_event_supported"] for v in SPEEDS
                    ) else "see_numeric_event_evidence",
                ))
    base = {r["panels_per_half"]: r for r in alternates if r["variant"] == "base" and r["matched"]}
    for row in alternates:
        anchor = base.get(row["panels_per_half"])
        if row["matched"] and anchor:
            for key in ("alpha_deg", "inner150_fraction", "outer40_fraction", "elevon_fraction"):
                row[f"delta_{key}"] = row[key] - anchor[key]
    write_json(directory / "continuity-and-demand-audit.json",
               dict(counts=dict(counts), speed_rows=audit, demands=raw_demands, alt_cl010=alternates))
    emit_csv(directory / "alternative-cl010-paired.csv", alternates)
    plot_spans(directory, data["base"], manifest)


def plot_spans(directory, data, manifest):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    from matplotlib.lines import Line2D

    fig, axes = plt.subplots(2, 2, figsize=(11, 6.8), layout="constrained", sharex=True)
    fig.suptitle("B19 method C at 8 m/s · loading and resolved local margin")
    for column, n in enumerate(N_PANELS):
        rows = [r for r in data if r["case"]["panels_per_half"] == n and r["case"]["speed_ms"] == 8.
                and r["case"]["configuration"] == "primary"]
        selected = [next(r for r in rows if r["case"].get("demand_target") == "cl_0.05"
                         and r["case"].get("demand_supported")),
                    max((r for r in rows if r["case"]["attempt_stage"] == "scheduled"
                         and r["case"]["operating_polar_supported"]), key=lambda r: r["case"]["alpha_deg"])]
        for color, row in zip(("#18678f", "#a14c14"), selected, strict=True):
            case = row["case"]
            a = forces_by_region(row["strips"], manifest)
            axes[0, column].stairs(a["folded_force_per_span_n_m"], 1000. * np.asarray(manifest["bin_edges_m"]),
                                   color=color, label=f"{case['alpha_deg']:.2f}°")
            positive = sorted((s for s in row["strips"] if s["y_m"] > 0.), key=lambda s: s["y_m"])
            y = [s["y_m"] * 1000. for s in positive]
            m = np.array([s["angle_margin_deg"] if s["peak_supported"] else np.nan for s in positive])
            axes[1, column].plot(y, m, color=color, marker=".", ms=3)
            axes[1, column].scatter(np.asarray(y)[~np.isfinite(m)], np.zeros(np.count_nonzero(~np.isfinite(m))),
                                    color=color, marker="x", alpha=.5, s=13)
        axes[0, column].set_title(f"{n} panels per half")
        axes[0, column].legend(loc="best", fontsize=8)
        axes[1, column].set_xlabel("Projected span from centre (mm)")
        for ax in axes[:, column]:
            ax.axvspan(*(np.asarray(manifest["control_y_m"]) * 1000), color="#56839c", alpha=.08)
            ax.axvline(1000. * manifest["outer40_boundary_m"], color=".55", lw=.8, linestyle="--")
            ax.grid(alpha=.18)
    axes[0, 0].set_ylabel("Folded wind lift per span (N/m)")
    axes[1, 0].set_ylabel("Section peak angle minus local angle (°)")
    fig.legend(handles=[Line2D([0], [0], marker="x", color=".4", ls="none", label="Unresolved peak (shown at zero)"),
                        Line2D([0], [0], color=".55", ls="--", label="Outer 40% begins")],
               loc="outside lower center", ncol=2)
    fig.savefig(directory / "b19-supported-span-margin.png", dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--geometry", type=Path, required=True)
    args = parser.parse_args()
    reduce(args.results, json.loads(args.geometry.read_bytes()))
