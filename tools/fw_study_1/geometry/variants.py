"""Run the predeclared B19 representation variations on the archived path."""

from argparse import ArgumentParser
from contextlib import nullcontext
from dataclasses import replace
import gzip
import json
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from ..replay.run import (FACTORS, IMPORT_SECONDS, SPEEDS, WEIGHT_N, crossings, environment,
                          peak_rss_bytes, replay_curve, write_json)
from .b19 import frozen, save_csv

import aerosandbox as asb
import numpy as np

from common import NU, RHO, b19_geometry, polar, span_nodes
import polars
from polars import PolarTable
from tools.aero29.sections.contour import kulfan_in_original_frame
import vsm_probe

VARIANTS = {
    "A-export-chord-anchors": (True, False, False),
    "B-centre-panel-stations": (False, True, False),
    "C-common-fitted-section": (False, False, True),
    "ABC-combined": (True, True, True),
}


def centre_mesh(geometry, half_panels, reference):
    nodes = span_nodes(geometry, half_panels)
    joint = geometry.centre_y
    y_inside = reference.span_station[reference.span_station <= joint + 1e-10]
    qc_inside = reference.qc[:len(y_inside), 0]
    curvature = np.abs(np.gradient(np.gradient(qc_inside, y_inside), y_inside))
    weights = 1 + joint * curvature
    measure = np.r_[0, np.cumsum(np.diff(y_inside) * (weights[:-1] + weights[1:]) / 2)]
    inner = (nodes > 0) & (nodes < joint)
    targets = np.linspace(0, measure[-1], np.count_nonzero(inner) + 2)[1:-1]
    nodes[inner] = np.interp(targets, measure, y_inside)
    return nodes


def prefit_polar(profile, *args, **kwargs):
    contour, _ = kulfan_in_original_frame(asb.Airfoil(coordinates=profile), points_per_side=241)
    return polar(contour.coordinates, *args, **kwargs)


def pair_by_angle(reference, variant, name):
    both = []
    a = {s["alpha_deg"]: s for s in reference["samples"]}
    b = {s["alpha_deg"]: s for s in variant["samples"]}
    for alpha in sorted(a.keys() & b.keys()):
        first, second = a[alpha], b[alpha]
        converged = first["solver_converged"] and second["solver_converged"]
        pair = dict(variant=name, half_panels=variant["half_panels"], speed_ms=variant["speed_ms"],
                    alpha_deg=alpha, both_converged=converged,
                    baseline_final_polar_screen=first["final_polar_screen_passes"],
                    variant_final_polar_screen=second["final_polar_screen_passes"])
        if converged:
            for key in ("lift_n", "cl", "drag_n", "pitch_nm", "peak_utilization",
                        "peak_station_mm", "wider_peak_utilization", "wider_peak_station_mm",
                        "section_confidence_min"):
                pair.update({f"baseline_{key}": first[key], f"variant_{key}": second[key],
                             f"delta_{key}": second[key] - first[key]})
        both.append(pair)
    return both


def threshold_rows(reference, variant, name):
    rows = []
    for window, field in (("diagnostic", "peak_utilization"), ("full_lookup", "wider_peak_utilization")):
        for threshold in FACTORS:
            a, b = (crossings(curve["samples"], field, threshold) for curve in (reference, variant))
            rows.append(dict(
                variant=name, half_panels=variant["half_panels"], speed_ms=variant["speed_ms"],
                window=window, threshold=threshold, baseline=a, changed=b,
                delta_lift_at_threshold_n=b["lift_n"] - a["lift_n"] if a and b else None,
                delta_alpha_at_threshold_deg=b["alpha_deg"] - a["alpha_deg"] if a and b else None,
                baseline_weight_residual_n=a["lift_n"] - WEIGHT_N if a else None,
                changed_weight_residual_n=b["lift_n"] - WEIGHT_N if b else None,
                validation="unavailable", exact_sample_counts=[len(curve["samples"]) for curve in (reference, variant)],
            ))
    return rows


def run(bundle, baseline, output):
    with gzip.open(baseline, "rt", encoding="utf-8") as stream:
        original = json.load(stream)
    base = {(n["half_panels"], c["speed_ms"]): c for n in original["data"] for c in n["curves"]}
    reference = frozen(bundle)[1]["bare"]
    archived_geometry = b19_geometry(bundle)
    results, pairs, thresholds = {}, [], []
    start = perf_counter()
    for name, (anchors, centre, fit) in VARIANTS.items():
        prepare = perf_counter()
        geometry = (replace(archived_geometry, le=reference.le, te=reference.te)
                    if anchors else archived_geometry)

        def reset_mesh(shape, n):
            return centre_mesh(shape, n, reference)

        with patch.object(polars, "polar", prefit_polar) if fit else nullcontext():
            table = PolarTable(geometry)
        preparation = perf_counter() - prepare
        curves = []
        for n in (32, 64):
            for speed in SPEEDS:
                with patch.object(vsm_probe, "span_nodes", reset_mesh) if centre else nullcontext():
                    curve = replay_curve(geometry, table, speed, n)
                curves.append(curve)
                key = (n, speed)
                pairs.extend(pair_by_angle(base[key], curve, name))
                thresholds.extend(threshold_rows(base[key], curve, name))
                print(f"{name} · {speed:g} m/s · {n}/half · {len(curve['samples'])} states",
                      flush=True)
        results[name] = dict(
            preparation_seconds=preparation, cases=len(curves),
            attempts=sum(len(curve["samples"]) for curve in curves),
            solve_seconds=sum(curve["seconds"] for curve in curves),
        )
        nodes = {n: reset_mesh(geometry, n) if centre else span_nodes(geometry, n) for n in (32, 64)}
        write_json(output / f"{name}.json.gz", dict(
            variant=name, metadata=environment(), sections_sha256=geometry.source_sha,
            s_ref_m2=geometry.area, mac_m=geometry.mac, rho_kg_m3=RHO, nu_m2_s=NU,
            y_nodes_by_panel_count_m=nodes, preparation_seconds=preparation, data=curves,
        ))
    save_csv(output / "variant-paired-states.csv", pairs)
    write_json(output / "variant-crossings-and-timing.json", dict(
        baseline=str(baseline), method=environment(), import_seconds=IMPORT_SECONDS,
        elapsed_seconds=perf_counter() - start, peak_rss_bytes=peak_rss_bytes(),
        variants=results, threshold_comparisons=thresholds,
    ))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.bundle, args.baseline, args.output)
