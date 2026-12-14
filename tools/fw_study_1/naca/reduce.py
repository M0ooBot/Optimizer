"""Collect TN 2284 residual intervals and common-station span-loading errors."""

import argparse
from collections import defaultdict
import csv
from pathlib import Path

import numpy as np

from tools.aero29.baseline.freeze import write_json
from tools.aero29.sections.benchmark import write_csv


def summarize(points):
    by_observation = defaultdict(list)
    for row in points:
        key = tuple(row[name] for name in ("case", "solver", "quantity", "eta", "CL"))
        by_observation[key].append(row)
    ranges = []
    for (case, solver, quantity, eta, cl), variants in by_observation.items():
        for family, names in (
            ("tip and profile", {"corrected-baseline", "tip-only", "oblique-only", "tip-and-oblique"}),
            ("filler omission", {"filler-grid-control", "filler-omitted"}),
        ):
            selected = [r for r in variants if r["variant"] in names]
            if not selected:
                continue
            accepted = [float(row["residual"]) for row in selected if row["residual"]]
            baseline_name = "corrected-baseline" if family == "tip and profile" else "filler-grid-control"
            baseline = next(row for row in selected if row["variant"] == baseline_name)
            error = float(baseline["residual"]) if baseline["residual"] else None
            if len(accepted) < 2 or error is None:
                assessment = "unresolved"
            elif min(accepted) <= 0. <= max(accepted):
                assessment = "range spans observation"
            elif min(map(abs, accepted)) < abs(error) - 1e-12:
                assessment = "partial reduction"
            else:
                assessment = "no reduction"
            ranges.append(dict(case=case, solver=solver, quantity=quantity, eta=eta, CL=cl, family=family,
                               attempted=len(selected), supported=len(accepted), baseline_residual=error,
                               min_residual=min(accepted) if accepted else None,
                               max_residual=max(accepted) if accepted else None, assessment=assessment,
                               extraction_only_estimate=baseline["extraction_estimate"],
                               archived_blind_to_corrected_datum_change=baseline["datum_only_delta"]))
    loading = {}
    for case in sorted({r["case"] for r in points}):
        group = [r for r in points if r["case"] == case and r["quantity"] == "span-load slope"]
        keys = sorted({(r["solver"], r["variant"]) for r in group})
        common = set.intersection(*[{float(r["eta"]) for r in group if (r["solver"], r["variant"]) == pair
                                      and r["residual"]} for pair in keys])
        eta = np.array(sorted(common))
        weights = np.diff(np.r_[eta[0], .5*(eta[1:]+eta[:-1]), eta[-1]]) if len(eta) > 1 else np.ones(len(eta))
        stats = []
        for solver, variant in keys:
            residuals = {float(r["eta"]): float(r["residual"]) for r in group if (r["solver"], r["variant"]) ==
                         (solver, variant) and r["residual"]}
            values = [residuals[a] for a in eta]
            stats.append(dict(solver=solver, variant=variant, available=len(residuals), paired=len(values),
                              bias=float(np.average(values, weights=weights)) if values else None,
                              mae=float(np.average(np.abs(values), weights=weights)) if values else None,
                              worst_abs=float(np.max(np.abs(values))) if values else None))
        loading[case] = dict(stations=eta.tolist(), comparison=stats)
    return ranges, loading


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    with (args.directory / "residuals.csv").open(encoding="utf-8", newline="") as stream:
        ranges, loading = summarize(list(csv.DictReader(stream)))
    write_csv(args.directory / "residual-ranges.csv", ranges)
    write_json(args.directory / "loading-score.json", loading)


if __name__ == "__main__":
    main()
