"""Replay the original MH45 comparison and isolate nose and trailing-edge changes."""

import argparse
import json
from pathlib import Path
from time import perf_counter

from .audit import asb, np, region_variant
from tools.aero29.baseline.freeze import _archive, sha256, write_json
from tools.aero29.sections.benchmark import write_csv
from tools.aero29.sections.contour import kulfan_in_original_frame, main as original_replay
from tools.aero29.sections.score import LIFT_WINDOW, errors, read_points
from tools.aero29.sections.solvers import Case, GRID, xfoil
from tools.aero29.sections.sources import GEOMETRIES, SOURCES, load_sources

REYNOLDS = (102100, 203700)


def points_from_replay(path):
    import csv

    with path.open(encoding="utf-8", newline="") as file:
        return {(int(r["reynolds"]), r["method"], float(r["alpha_deg"])): float(r["cl"])
                for r in csv.DictReader(file) if r["cl"]}


def rank_effects(points):
    records = {}
    fields = sorted({r["variant"] for r in points})
    for name in fields:
        selection = [r for r in points if r["variant"] == name]
        common = [r for r in selection if r.get("common")]
        delta = [r["change_from_raw_xfoil"] for r in common]
        residual = [r["residual"] for r in common]
        records[name] = dict(attempted=len(selection), supported=sum(r.get("residual") is not None for r in selection),
                             common=errors(residual), delta=errors(delta),
                             residual_range=[min(residual), max(residual)] if residual else None)
    return records


def run(exe, out):
    start = perf_counter()
    out.mkdir(parents=True, exist_ok=False)
    original_replay(argparse.Namespace(xfoil=exe, out=out / "original-replay"))
    replay_seconds = perf_counter()-start
    raw = out / "raw"
    path = SOURCES / GEOMETRIES["as-built"]
    raw_coords = np.loadtxt(path, skiprows=1)
    original = asb.Airfoil("MH45", coordinates=raw_coords)
    fitted = kulfan_in_original_frame(original)[0].coordinates
    variants = {name: asb.Airfoil(name, coordinates=region_variant(raw_coords, fitted, nose, tail))
                for name, nose, tail in (("nose-only", True, False),
                                         ("trailing-edge-only", False, True), ("nose-and-trailing-edge", True, True))}
    replay_values = points_from_replay(out / "original-replay/mh45-contour-polar-points.csv")
    archive_values = read_points(SOURCES.parent / "mh45-polar-points.csv")
    frozen = points_from_replay(SOURCES.parent / "mh45-contour-polar-points.csv")
    all_points, scores, solvetime = [], {}, []
    for block in load_sources():
        if block.kind != "lift" or block.reynolds not in REYNOLDS:
            continue
        re = block.reynolds
        ascending = block.readings[block.branches()["ascending"]]
        measured = {float(a): float(cl) for a, cl, _ in ascending if LIFT_WINDOW[0] <= a <= LIFT_WINDOW[1]}
        alpha = np.unique(np.r_[GRID, block.readings[:, 0]])
        alpha = alpha[(alpha >= LIFT_WINDOW[0]) & (alpha <= LIFT_WINDOW[1])]
        methods = [name for condition, name, a in replay_values if condition == re and a == 0.]
        values = {name: {a: replay_values.get((re, name, a)) for a in measured} for name in methods}
        replay_diffs = {name: errors([values[name][a]-frozen[re, name, a] for a in measured
                                      if (re, name, a) in frozen and values[name][a] is not None])
                        for name in methods}
        raw_prior = archive_values[block.key, "as-built", 9., "XFOIL"]
        for name, foil in variants.items():
            task = Case("mh45-geometry", f"{block.key}-{name}", name, re)
            run_dir = raw / task.identifier
            before = perf_counter()
            rows, meta = xfoil(exe, run_dir, task, foil, alpha,
                               paneling_commands=("PANE", "PSAV {direction}-panels.dat"))
            status = dict(**meta, reynolds=re, variant=name, wall_s=perf_counter()-before,
                          requested=len(alpha), supported=sum("cl" in row for row in rows))
            counts = [len(np.loadtxt(path)) for path in run_dir.glob("*-panels.dat")]
            if counts != [160, 160]:
                status["panel_count_failure"] = counts
                values[name] = {}
            else:
                values[name] = {r["alpha_deg"]: r["cl"] for r in rows if "cl" in r}
            solvetime.append(status)
            write_csv(run_dir / "points.csv", rows)
        shared = {a for a in measured if all(vals.get(a) is not None for vals in values.values())}
        points = []
        for method, vals in values.items():
            for a, cl in measured.items():
                prediction = vals.get(a)
                raw_cl = values["raw-160"].get(a)
                arch = raw_prior.get(a, {}).get("cl")
                points.append(dict(reynolds=re, alpha_deg=a, variant=method, common=a in shared, observed_cl=cl,
                                   original_archive_raw_cl=arch, current_raw_cl=raw_cl, predicted_cl=prediction,
                                   residual=prediction-cl if prediction is not None else None,
                                   original_raw_residual=arch-cl if arch is not None else None,
                                   change_from_raw_xfoil=(prediction-raw_cl if None not in (prediction, raw_cl) else None),
                                   measured_cl_calibration_estimate=.015*abs(cl), measured_alpha_estimate_deg=.08))
        scores[str(re)] = dict(coverage_qualified=len(shared) >= 4, shared=len(shared), attempted=len(measured),
                              variants=rank_effects(points), original_replay_minus_archive_by_method=replay_diffs)
        all_points.extend(points)
    write_csv(out / "geometry-residuals.csv", all_points)
    write_json(out / "geometry-sensitivity.json", dict(cases=scores, local_runs=solvetime, workers=1,
                original_replay_s=replay_seconds, wall_s=perf_counter()-start, xfoil_sha256=sha256(exe)))
    paths = [p.relative_to(out) for p in raw.rglob("*") if p.is_file()]
    paths += [Path("original-replay/mh45-contour-xfoil-raw.tar.gz"),
              Path("original-replay/mh45-contour-summary.json")]
    _archive(out, paths, out / "geometry-sensitivity-raw.tar.gz")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xfoil", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.xfoil.resolve(strict=True), args.out)


if __name__ == "__main__":
    main()
