"""Observe the pinned VSM Picard angle queries on a small archive subset."""

from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from .run import compare_archive, environment, peak_rss_bytes, replay_curve, write_json

import numpy as np

from common import b19_geometry
from polars import A_GRID, PolarTable
import run_w7
from vsm_probe import VsmProbe


class TrialAngleProbe(VsmProbe):
    """Record the α returned by the solver before each fixed-point update."""

    def solve(self, alpha, speed):
        totals = dict(
            angle_queries=0, below_lookup=0, above_lookup=0,
            iterations=0, re_loop_solves=0, minimum_alpha_deg=None, maximum_alpha_deg=None,
        )
        touched = np.zeros(len(self.y), dtype=bool)
        compute = self.solver.compute_aerodynamic_quantities
        circulation = self.solver.gamma_loop

        def record(gamma):
            result = compute(gamma)
            local = result[0]
            lo, hi = local < A_GRID[0], local > A_GRID[-1]
            totals["angle_queries"] += len(local)
            totals["below_lookup"] += int(np.count_nonzero(lo))
            totals["above_lookup"] += int(np.count_nonzero(hi))
            totals["iterations"] += 1
            touched[:] |= lo | hi
            min_angle, max_angle = np.rad2deg([local.min(), local.max()])
            totals["minimum_alpha_deg"] = (min_angle if totals["minimum_alpha_deg"] is None
                                           else min(min_angle, totals["minimum_alpha_deg"]))
            totals["maximum_alpha_deg"] = (max_angle if totals["maximum_alpha_deg"] is None
                                           else max(max_angle, totals["maximum_alpha_deg"]))
            return result

        def observe_iterations(*args, **kwargs):
            totals["re_loop_solves"] += 1
            # This scope excludes the final recomputation and static lookup
            # slope estimation outside the fixed-point loop.
            with patch.object(self.solver, "compute_aerodynamic_quantities", record):
                return circulation(*args, **kwargs)

        with patch.object(self.solver, "gamma_loop", observe_iterations):
            state, strips = super().solve(alpha, speed)
        totals["unique_panels_outside"] = int(touched.sum())
        state["native_picard_angle_audit"] = totals
        return state, strips


def run(bundle, archive, output):
    start = perf_counter()
    geometry = b19_geometry(bundle)
    table = PolarTable(geometry)
    with gzip.open(archive, "rt", encoding="utf-8") as stream:
        exact = json.load(stream)["data"]
    originals = {(group["half_panels"], curve["speed_ms"]): curve for group in exact for curve in group["curves"]}
    records = []
    for n, speed in ((32, 8.0), (64, 8.0), (32, 9.0)):
        with patch.object(run_w7, "VsmProbe", TrialAngleProbe):
            trial = replay_curve(geometry, table, speed, n)
        reference = originals[n, speed]
        reference = dict(reference, samples=[{k: v for k, v in s.items() if k != "strips"}
                                             for s in reference["samples"]])
        # compare_archive expects a list of panel groups. Strip only timing
        # fields and large per-strip arrays from the preexisting side.
        reference.pop("seconds", None)
        parity = compare_archive(
            [dict(half_panels=n, curves=[trial])],
            [dict(half_panels=n, curves=[reference])],
        )
        if parity["differences"]:
            raise ValueError(f"The angle observer changed the original replay for {n}/half at {speed:g} m/s")
        records.append(dict(
            half_panels=n, speed_ms=speed, samples=[
                dict(alpha_deg=s["alpha_deg"], final_panels_outside_table=s["final_panels_outside_table"],
                     final_alpha_above_table_panels=s["final_alpha_above_table_panels"],
                     polar_refresh_rows_clamped=s["polar_queries_clipped"],
                     **s["native_picard_angle_audit"])
                for s in trial["samples"]
            ], parity=parity, seconds=trial["seconds"],
        ))
    write_json(output / "native-angle-queries.json", dict(
        metadata=environment(), elapsed_seconds=perf_counter() - start, peak_rss_bytes=peak_rss_bytes(),
        scope="alpha passed to panel CL interpolation inside each native base/Picard circulation loop",
        cases=records,
    ))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.bundle, args.baseline, args.output)
