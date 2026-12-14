"""Run the fixed S8036 holdout and geometry rounding sensitivity."""

from argparse import ArgumentParser
from collections import defaultdict
import csv
import json
from pathlib import Path
from time import perf_counter

from ..replay.run import IMPORT_SECONDS, environment, path_run, peak_rss_bytes, write_json
from ..replay.numerics import sampled_peak
from ..geometry.b19 import save_csv
from .geometry import MEAN_CHORD_M, SEMISPAN_M, TAPERS, model

import numpy as np

from common import NU, RHO
from polars import PolarTable

GRID = list(range(-4, 21, 2))
GEOMETRIES = dict(nominal=MEAN_CHORD_M, printed_AR=2 * SEMISPAN_M / 5.56)
VALIDATION = "diagnostic_only_unknown_as_built_and_transition"


def measurement(observations, alpha):
    for row in observations:
        if row["alpha_deg"] == alpha:
            return row["cl"], [row["marker"], row["marker"]]
    for lo, hi in zip(observations[:-1], observations[1:], strict=True):
        a, b = [row["alpha_deg"] for row in (lo, hi)]
        if a < alpha < b and b - a <= 3:
            f = (alpha - a) / (b - a)
            return lo["cl"] + f * (hi["cl"] - lo["cl"]), [lo["marker"], hi["marker"]]
    return None, []


def point(row, observations):
    alpha = row["alpha_deg"]
    observed, markers = measurement(observations, alpha)
    scope = "high_angle" if alpha > 8 else "attached" if alpha >= 0 else "continuation_start"
    predicted = row.get("cl")
    reasons = []
    if not markers:
        reasons.append("measurement_outside_or_gap")
    if not row["solver_converged"]:
        reasons.append(row.get("solver_status", row["status"]))
    if row.get("final_table_coverage") != "within":
        reasons.append("final_lookup_coverage")
    if row.get("final_confidence_screen") != "passes":
        reasons.append("section_confidence_below_0.50")
    return dict(alpha_deg=alpha, scope=scope, measured_cl=observed, measurement_markers=markers,
                vsm_cl=predicted, minimum_confidence=row.get("section_confidence_min"),
                numerical_convergence=row["solver_converged"],
                final_re_min=row.get("final_re_min"), final_re_max=row.get("final_re_max"),
                final_alpha_min_deg=row.get("final_alpha_min_deg"),
                final_alpha_max_deg=row.get("final_alpha_max_deg"),
                diagnostic_cl_residual=predicted - observed if not reasons else None,
                reasons=reasons)


def stats(points):
    supported = [row["diagnostic_cl_residual"] for row in points
                 if row["diagnostic_cl_residual"] is not None]
    return dict(attempted=len(points), paired=len(supported),
                complete=len(supported) == len(points),
                bias=np.mean(supported) if supported else None,
                mae=np.mean(np.abs(supported)) if supported else None,
                worst_absolute=np.max(np.abs(supported)) if supported else None)


def compare_effects(nominal, altered):
    rows = []
    for a, b in zip(nominal, altered, strict=True):
        if a["alpha_deg"] != b["alpha_deg"]:
            raise ValueError("Variant uses different comparison angles")
        pair = a["diagnostic_cl_residual"], b["diagnostic_cl_residual"]
        rows.append(dict(alpha_deg=a["alpha_deg"], scope=a["scope"], observed_cl=a["measured_cl"],
                         both_paired=all(v is not None for v in pair),
                         nominal_residual=pair[0], rounded_AR_residual=pair[1],
                         raw_vsm_delta_cl=(b["vsm_cl"] - a["vsm_cl"]
                                           if a["numerical_convergence"] and b["numerical_convergence"] else None),
                         residual_range=sorted(pair) if all(v is not None for v in pair) else None,
                         range_spans_observation=min(pair) <= 0 <= max(pair)
                         if all(v is not None for v in pair) else None))
    return rows


def run(geometry, observations_path, output):
    start = perf_counter()
    output.mkdir(parents=True, exist_ok=True)
    source = json.loads(geometry.read_bytes())
    contour = np.asarray(source["section_data"]["uiuc_coordinates"])
    observations = defaultdict(list)
    with observations_path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            observations[float(row["taper"]), int(row["reynolds_mean_chord"])].append(dict(
                alpha_deg=float(row["alpha_deg"]), cl=float(row["cl"]), marker=int(row["marker"]),
            ))
    scores, raw, csv_rows = [], [], []
    for (taper, re), observed in sorted(observations.items()):
        if taper not in TAPERS:
            raise ValueError("Unexpected taper configuration")
        speed = re * NU / MEAN_CHORD_M
        record = dict(taper=taper, reynolds_mean_chord=re, mean_chord_speed_ms=speed,
                      measured_count=len(observed), measured_largest_sample=max(observed, key=lambda row: row["cl"]),
                      measured_global_peak="unresolved", predictions={})
        ascend = {}
        for name, mean_chord in GEOMETRIES.items():
            prepare = perf_counter()
            geo = model(taper, contour, mean_chord)
            lookup = PolarTable(geo)
            prep_seconds = perf_counter() - prepare
            record["predictions"][name] = {}
            for direction, grid in (("up", GRID), ("down", GRID[::-1])):
                curve = path_run(geo, lookup, speed, 32, grid,
                                 weight_n=None, validation=VALIDATION)
                key = dict(taper=taper, reynolds_mean_chord=re, geometry_variant=name, direction=direction)
                raw.append(dict(**key, geometric_mean_chord_m=mean_chord, fixed_area_for_cl_m2=geo.area,
                                fixed_c_ref_m=geo.mac, preparation_seconds=prep_seconds, curve=curve))
                status = dict(
                    converged=sum(s["solver_converged"] for s in curve["samples"]),
                    passes_polar_screen=sum(s["final_polar_screen_passes"] for s in curve["samples"]),
                    maximum=sampled_peak(curve["samples"]),
                )
                if direction == "up":
                    pairs = [point(row, observed) for row in curve["samples"] if row["alpha_deg"] >= 0]
                    status.update({scope: stats([r for r in pairs if r["scope"] == scope])
                                   for scope in ("attached", "high_angle")})
                    ascend[name] = pairs
                    csv_rows.extend(dict(key, **row) for row in pairs)
                record["predictions"][name][direction] = status
            print(f"S8036 {taper:g}, Re {re}, {name}", flush=True)
        record["geometry_comparison"] = compare_effects(ascend["nominal"], ascend["printed_AR"])
        scores.append(record)
    timings = dict(import_seconds=IMPORT_SECONDS, preparation_seconds=sum(
        row["preparation_seconds"] for row in raw if row["direction"] == "up"
    ), elapsed_seconds=perf_counter() - start, peak_rss_bytes=peak_rss_bytes())
    meta = dict(**environment(), rho_kg_m3=RHO, nu_m2_s=NU, nominal_reynolds_chord_m=MEAN_CHORD_M,
                physical_validation=VALIDATION, attempted_taper_values=TAPERS, geometry_source=source["source"])
    write_json(output / "s8036-predictions-raw.json.gz",
               dict(metadata=meta, timing=timings, data=raw, measured=[
                   dict(taper=taper, re=re, points=points) for (taper, re), points in observations.items()
               ]))
    write_json(output / "s8036-comparison.json", dict(metadata=meta, cases=scores))
    save_csv(output / "s8036-paired-states.csv", csv_rows)
    plot(raw, observations, output)


def plot(raw, observations, output):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    from matplotlib.lines import Line2D

    fig, axes = plt.subplots(5, 2, figsize=(10.5, 13.5), sharex=True, sharey=True, layout="constrained")
    fig.suptitle("S8036 tapered-wing holdout · lift", fontsize=17, weight="bold")
    lookup = {(row["taper"], row["reynolds_mean_chord"], row["geometry_variant"], row["direction"]):
              row["curve"]["samples"] for row in raw}
    for i, taper in enumerate(TAPERS):
        for j, re in enumerate((100000, 150000)):
            ax = axes[i, j]
            obs = observations[taper, re]
            ax.plot([r["alpha_deg"] for r in obs], [r["cl"] for r in obs],
                    color=".22", ls="none", marker="o", ms=3.4)
            for path, color, ls in (("up", "#18678f", "-"), ("down", "#a14c14", "-.")):
                rows = lookup[taper, re, "nominal", path]
                angles = [r["alpha_deg"] for r in rows]
                cl = [r["cl"] if r["solver_converged"] else np.nan for r in rows]
                passes = [r["final_polar_screen_passes"] for r in rows]
                ax.plot(angles, cl, color=color, ls=":", alpha=.45)
                ax.plot(angles, np.where(passes, cl, np.nan), color=color, ls=ls)
                ax.scatter(angles, np.where(passes, np.nan, cl), color=color, marker="x", s=10, alpha=.8)
            ax.set_title(f"Taper {taper:g}, Re {re:,}", fontsize=10)
            ax.grid(alpha=.22)
    for ax in axes[:, 0]:
        ax.set_ylabel("Lift coefficient")
    for ax in axes[-1, :]:
        ax.set_xlabel("Corrected incidence for observations (°)")
    fig.legend(handles=[
        Line2D([0], [0], color=".22", marker="o", ls="none", label="Fig. 7 measured"),
        Line2D([0], [0], color="#18678f", label="VSM upward"),
        Line2D([0], [0], color="#a14c14", ls="-.", label="VSM downward"),
        Line2D([0], [0], color=".4", ls=":", marker="x", label="Polar screen fails"),
    ], loc="outside lower center", ncol=4, fontsize=9)
    fig.savefig(output / "s8036-lift.png", dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--geometry", type=Path, required=True)
    parser.add_argument("--observations", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.geometry, args.observations, args.output)
