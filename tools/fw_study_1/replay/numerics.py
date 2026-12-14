"""Independent B19 continuation and symmetric control sensitivity (experiment 3)."""

from argparse import ArgumentParser
from math import isclose
from pathlib import Path
from time import perf_counter

from .run import IMPORT_SECONDS, crossings, environment, path_run, peak_rss_bytes, write_json

import numpy as np

from common import NU, RHO, b19_geometry
from polars import PolarTable
from run_python import CRUISE_REFERENCE

ANCHORS = tuple(range(0, 15))
PANELS = (16, 32, 64)
NEUTRAL_SPEEDS = (8.0, 10.5)
CONTROL_SPEEDS = (8.0, 10.5, 12.0, 16.0)
QUANTITIES = ("lift_n", "cl", "peak_utilization", "peak_station_mm",
              "wider_peak_utilization", "wider_peak_station_mm", "pitch_nm")


def sampled_peak(samples):
    candidates = [(index, row) for index, row in enumerate(samples) if row["solver_converged"]]
    if not candidates:
        return None
    index, row = max(candidates, key=lambda item: item[1]["lift_n"])
    tied = any(i != index and isclose(s["lift_n"], row["lift_n"], rel_tol=1e-9, abs_tol=1e-10)
               for i, s in candidates)
    flank_indexes = (index - 1, index + 1)
    has_bracket = 0 <= flank_indexes[0] and flank_indexes[1] < len(samples)
    # A sampled maximum requires a lower supported neighbor on both sides.
    has_bracket = (has_bracket and not tied and row["final_polar_screen_passes"] and all(
        samples[i]["final_polar_screen_passes"] and samples[i]["lift_n"] < row["lift_n"]
        for i in flank_indexes
    ))
    return dict(largest_sampled_lift_n=row["lift_n"], cl=row["cl"], alpha_deg=row["alpha_deg"],
                final_polar_screen_passes=row["final_polar_screen_passes"],
                tied_largest_sample=tied, supported_adjacent_flanks=has_bracket)


def curve_summary(curve):
    states = curve["samples"]
    return dict(
        branch=curve["branch"], speed_ms=curve["speed_ms"], half_panels=curve["half_panels"],
        attempted=len(states), converged=sum(s["solver_converged"] for s in states),
        support_count=sum(s["final_polar_screen_passes"] for s in states),
        failures=[dict(alpha_deg=s["alpha_deg"], status=s.get("solver_status", s["status"]))
                  for s in states if not s["solver_converged"]],
        coverage_or_confidence_gaps=[
            dict(alpha_deg=s["alpha_deg"], coverage=s["final_table_coverage"],
                 confidence=s["section_confidence_min"])
            for s in states if s["solver_converged"] and not s["final_polar_screen_passes"]
        ],
        sampled_peak=sampled_peak(states),
        first_upward_crossing=(crossings(states) if curve["branch"] != "down_1deg" else None),
    )


def paired_states(reference, comparison, variable):
    """Share geometry, commands and angles and change exactly one study factor."""
    ref = {row["alpha_deg"]: row for row in reference["samples"]}
    comp = {row["alpha_deg"]: row for row in comparison["samples"]}
    pairs = []
    for alpha in sorted(ref.keys() & comp.keys()):
        a, b = ref[alpha], comp[alpha]
        converged = a["solver_converged"] and b["solver_converged"]
        supported = a["final_polar_screen_passes"] and b["final_polar_screen_passes"]
        pairs.append(dict(
            alpha_deg=alpha, both_converged=converged, both_polar_screens_pass=supported,
            solver_status=[s.get("solver_status", s["status"]) for s in (a, b)],
            coverage=[s.get("final_table_coverage") for s in (a, b)],
            minimum_confidence=[s.get("section_confidence_min") for s in (a, b)],
            delta={key: b[key] - a[key] for key in QUANTITIES} if converged else None,
        ))
    return dict(variable=variable, speed_ms=reference["speed_ms"],
                reference_panels=reference["half_panels"], reference_branch=reference["branch"],
                comparison_panels=comparison["half_panels"], comparison_branch=comparison["branch"],
                state_pairs=pairs)


def neutral_matrix(geometry, table):
    curves, paired = [], []
    branches = (
        ("up_1deg", ANCHORS, False),
        ("up_0.5deg", tuple(i / 2 for i in range(29)), False),
        ("down_1deg", ANCHORS[::-1], False),
        ("fresh_1deg", ANCHORS, True),
    )
    for speed in NEUTRAL_SPEEDS:
        up_by_panels = {}
        for n in PANELS:
            curve = path_run(geometry, table, speed, n, ANCHORS, reference=CRUISE_REFERENCE)
            curve["branch"] = "up_1deg"
            up_by_panels[n] = curve
            curves.append(curve)
            print(f"Neutral {speed:g} m/s, {n}/half, up_1deg", flush=True)
        paired.extend(paired_states(up_by_panels[32], up_by_panels[n], "panel_density")
                      for n in (16, 64))
        for (name, angles, fresh), variable in zip(
                branches[1:], ("angle_step", "continuation_direction", "initialization"), strict=True):
            curve = path_run(geometry, table, speed, 32, angles, fresh=fresh, reference=CRUISE_REFERENCE)
            curve["branch"] = name
            curves.append(curve)
            paired.append(paired_states(up_by_panels[32], curve, variable))
            print(f"Neutral {speed:g} m/s, 32/half, {name}", flush=True)
    return curves, paired


def control_summary(neutral, plus, minus):
    rows = [neutral, plus, minus]
    keys = ("lift_n", "pitch_nm", "cm", "roll_nm", "peak_utilization", "peak_station_mm")
    converged = all(row["solver_converged"] for row in rows)
    return dict(
        angle_deg=neutral["alpha_deg"], commands_deg=[0.0, 1.0, -1.0],
        all_converged=converged,
        all_polar_screens_pass=all(row["final_polar_screen_passes"] for row in rows),
        statuses=[row.get("solver_status", row["status"]) for row in rows],
        coverage=[row.get("final_table_coverage") for row in rows],
        minimum_confidence=[row.get("section_confidence_min") for row in rows],
        delta_positive={key: plus[key] - neutral[key] for key in keys} if converged else None,
        delta_negative={key: minus[key] - neutral[key] for key in keys} if converged else None,
        central_per_deg={key: (plus[key] - minus[key]) / 2.0 for key in keys} if converged else None,
        roll_command="symmetric_only", interpretation="fixed_angle_sensitivity",
    )


def symmetric_control_matrix(geometry, tables):
    cases, summaries = [], []
    for speed in CONTROL_SPEEDS:
        for n in (32, 64):
            # Paired controls at 4 and 6 degrees. Each command restarts from an
            # identical copy of the respective neutral continuation solution.
            path = path_run(geometry, tables[0], speed, n, range(7),
                            reference=CRUISE_REFERENCE)
            command_cases = []
            for alpha in (4, 6):
                neutral = path["samples"][alpha]
                seed = (neutral["strips"]["gamma"] if neutral["solver_converged"] else None)
                if seed is None:
                    summaries.append(dict(speed_ms=speed, half_panels=n, angle_deg=alpha,
                                          status="neutral_seed_unavailable"))
                    continue
                results = {}
                for command, table in tables.items():
                    result = path_run(geometry, table, speed, n, [alpha], seed=seed,
                                      reference=CRUISE_REFERENCE, capture_native=True)["samples"][0]
                    results[command] = result
                    command_cases.append(dict(alpha_deg=alpha, command_deg=command, result=result))
                summary = control_summary(results[0], results[1], results[-1])
                summaries.append(dict(speed_ms=speed, half_panels=n, **summary))
            cases.append(dict(neutral_path=path, command_cases=command_cases))
            print(f"Symmetric controls {speed:g} m/s, {n}/half", flush=True)
    return cases, summaries


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    start = perf_counter()
    geometry = b19_geometry(args.bundle)
    tables = {command: PolarTable(geometry, command) for command in (0, 1, -1)}
    info = dict(**environment(), sections_sha256=geometry.source_sha, rho_kg_m3=RHO,
                nu_m2_s=NU, reference_cg_m=CRUISE_REFERENCE, geometry="bare B19 uncut",
                boundary_condition="power_off_fixed_speed", physical_validation="unavailable_for_B19")
    preparation = perf_counter() - start
    neutral, differences = neutral_matrix(geometry, tables[0])
    write_json(args.output / "numerics-neutral-raw.json.gz", dict(metadata=info, data=neutral))
    control, summaries = symmetric_control_matrix(geometry, tables)
    write_json(args.output / "numerics-control-raw.json.gz", dict(metadata=info, data=control))
    timing = dict(import_seconds=IMPORT_SECONDS, preparation_seconds=preparation,
                  elapsed_since_preparation_start_seconds=perf_counter() - start,
                  peak_rss_bytes=peak_rss_bytes())
    write_json(args.output / "numerics-summary.json",
               dict(metadata=info, timing=timing, curves=[curve_summary(curve) for curve in neutral],
                    comparisons=differences, symmetric_control_response=summaries))


if __name__ == "__main__":
    main()
