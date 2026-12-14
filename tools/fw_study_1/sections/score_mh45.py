"""Score shared-contour MH45 lift, sampled peaks and attached drag by condition."""

import argparse
from collections import defaultdict
import csv
from pathlib import Path

import numpy as np

from tools.aero29.baseline.freeze import write_json
from tools.aero29.sections.benchmark import write_csv
from tools.aero29.sections.score import (
    DRAG_WINDOW, LIFT_WINDOW, attached_branch, errors, match_drag, measured_repeats, observation, peak as original_peak,
)
from tools.aero29.sections.sources import load_sources

SOLVERS = ("NeuralFoil", "XFOIL")
DRAG_GRID = np.arange(-7., 8.01, .25)
MIN_COVERAGE = .8
CONFIDENCE_FLOOR = .50


def eligible_prediction(method, sample):
    return "cl" in sample and (method != "NeuralFoil" or sample.get("confidence", 0.) >= CONFIDENCE_FLOOR)


def qualified_peak(angles, lift):
    sample = original_peak(angles, lift)
    maximum = sample.get("sampled_cl")
    if maximum is not None and np.count_nonzero(lift == maximum) > 1:
        sample.update(bracketed=False, alpha_bracket_deg=None, tied_maximum=True)
    return sample


def read_predictions(path):
    cases = defaultdict(dict)
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if not row["group"].startswith("mh45"):
                continue
            alpha = float(row["alpha_deg"])
            if row["group"] == "mh45-drag" and alpha == 0. and row["branch"] == "negative":
                continue
            branch = row["branch"] if row["group"] == "mh45-lift" else "ascending"
            tuning = {k: float(row[k]) for k in ("cl", "cd", "cm", "top_xtr", "bottom_xtr", "confidence")
                      if row.get(k)}
            cases[row["key"], branch, row["solver"]][alpha] = tuning
    return cases


def paired_errors(rows, field):
    return errors([row[field] for row in rows if row.get("paired") and field in row])


def finite_lift(method, polar, angles):
    return np.asarray([sample["cl"] if eligible_prediction(method, sample) else np.nan
                       for a in angles for sample in [polar.get(float(a), {})]])


def score_lift(block, branch, indices, polar):
    rows, summary = [], []
    obs = [observation(block, branch, i) for i in indices]
    observed_alpha = np.asarray([row["alpha_deg"] for row in obs])
    observed_cl = np.asarray([row["observed_cl"] for row in obs])
    observed_peak = qualified_peak(observed_alpha, observed_cl)
    common_finite = {a for a in observed_alpha if all("cl" in polar[method].get(a, {}) for method in SOLVERS)}
    common = {a for a in observed_alpha if all(eligible_prediction(method, polar[method].get(a, {}))
                                              for method in SOLVERS)}
    for method in SOLVERS:
        source, points = polar[method], []
        for row in obs:
            prediction = source.get(row["alpha_deg"], {})
            status = "matched" if eligible_prediction(method, prediction) else (
                "below_confidence_floor" if prediction else "missing_xfoil_or_neuralfoil_point")
            points.append(dict(**row, solver=method, paired=row["alpha_deg"] in common,
                               paired_finite=row["alpha_deg"] in common_finite, status=status,
                               **({"predicted_cl": prediction["cl"],
                                   "cl_error": prediction["cl"]-row["observed_cl"],
                                   "confidence": prediction.get("confidence")} if prediction else {})))
        eligible = [row for row in points if LIFT_WINDOW[0] <= row["alpha_deg"] <= LIFT_WINDOW[1]]
        shared = [row for row in eligible if row["paired"]]
        enough = len(shared) >= 3 and len(shared) >= MIN_COVERAGE*len(eligible)
        lift_errors = paired_errors(eligible, "cl_error")
        angles = sorted(source)
        model_peak = qualified_peak(np.asarray(angles), finite_lift(method, source, angles))
        model_finite_peak = qualified_peak(np.asarray(angles), np.array([source[a].get("cl", np.nan) for a in angles]))
        # Both model maxima need common stencils for a solver-to-solver comparison.
        alpha_at_max = model_peak.get("alpha_deg")
        if model_peak["bracketed"]:
            stencils = [alpha_at_max, *model_peak["alpha_bracket_deg"]]
            model_peak["common_stencil"] = all(
                eligible_prediction(other, polar[other].get(a, {})) for a in stencils for other in SOLVERS)
        can_score_peak = (observed_peak["bracketed"] and model_peak["bracketed"] and
                          model_peak.get("common_stencil", False) and len(common) >= MIN_COVERAGE*len(obs))
        lift_relative = ((model_peak["sampled_cl"]-observed_peak["sampled_cl"])/observed_peak["sampled_cl"]
                         if can_score_peak else None)
        angle_error = model_peak["alpha_deg"]-observed_peak["alpha_deg"] if can_score_peak else None
        slopes = {}
        if enough:
            x = [row["alpha_deg"] for row in shared]
            slopes = {field: float(np.polyfit(x, [row[field] for row in shared], 1)[0])
                      for field in ("observed_cl", "predicted_cl")}
        summary.append(dict(solver=method, block=block.key, kind=block.kind, branch=branch, reynolds=block.reynolds,
                            attempted=len(obs), available=sum("cl_error" in row for row in points),
                            paired=len(common), paired_before_confidence=len(common_finite),
                            attached_attempted=len(eligible), common_attached=lift_errors,
                            common_full=paired_errors(points, "cl_error"), slopes_per_deg=slopes,
                            attached_mae_target_pass=(lift_errors["mae"] <= .05 if enough else None),
                            measured_peak=observed_peak, model_peak=model_peak, finite_model_peak=model_finite_peak,
                            peak_cl_fraction_error=lift_relative, peak_alpha_deg_error=angle_error,
                            peak_cl_target_pass=abs(lift_relative) <= .1 if can_score_peak else None,
                            peak_angle_target_pass=abs(angle_error) <= 2. if can_score_peak else None))
        rows.extend(points)
    return rows, summary


def score_drag(block, indices, polar):
    obs = [observation(block, "ascending", i) for i in indices]
    finite_models = {name: [table.get(a, {}) for a in DRAG_GRID] for name, table in polar.items()}
    models = {name: [point if eligible_prediction(name, point) else None for point in rows]
              for name, rows in finite_models.items()}
    finite_branches = {name: attached_branch(DRAG_GRID, rows) for name, rows in finite_models.items()}
    branches = {name: attached_branch(DRAG_GRID, records) for name, records in models.items()}
    rows = {name: [] for name in SOLVERS}
    for observed in obs:
        eligible = DRAG_WINDOW[0] <= observed["alpha_deg"] <= DRAG_WINDOW[1]
        matches = {name: match_drag(observed["observed_cl"], DRAG_GRID, models[name], branches[name])
                   if eligible else {} for name in SOLVERS}
        paired = all("predicted_cd" in row for row in matches.values())
        paired_finite = eligible and all(match_drag(observed["observed_cl"], DRAG_GRID, finite_models[name],
                                        finite_branches[name]).get("predicted_cd") is not None for name in SOLVERS)
        for name, item in matches.items():
            row = dict(solver=name, **observed, eligible=eligible, paired=paired, paired_finite=paired_finite, **item,
                       status="matched" if "predicted_cd" in item else (
                           "outside_contiguous_lift_branch" if eligible else "outside_alpha_window"))
            if "predicted_cd" in item:
                row["cd_error"] = item["predicted_cd"]-observed["observed_cd"]
            rows[name].append(row)
    output = []
    for name, points in rows.items():
        eligible = sum(row["eligible"] for row in points)
        result = paired_errors(points, "cd_error")
        output.append(dict(solver=name, block=block.key, kind=block.kind, branch="ascending", reynolds=block.reynolds,
                           attempted=len(obs), eligible=eligible, available=sum("cd_error" in row for row in points),
                           common_matched_cd=result, paired_before_confidence=sum(row["paired_finite"] for row in points),
                           quantitative_coverage=eligible > 0 and result["n"] >= MIN_COVERAGE*eligible))
    same_alpha = [x["cd"]-n["cd"] for x, n in zip(models["XFOIL"], models["NeuralFoil"], strict=True)
                  if x and n and "cd" in x and "cd" in n]
    return [row for group in rows.values() for row in group], output, errors(same_alpha)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("polars", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    trials = read_predictions(args.polars / "polar-points.csv")
    all_obs, scores, model_differences, uncertainty = [], [], {}, {}
    for block in load_sources():
        uncertainty[block.key] = measured_repeats(block)
        for branch, indices in block.branches().items():
            predictions = {name: trials[block.key, branch, name] for name in SOLVERS}
            if block.kind == "lift":
                rows, result = score_lift(block, branch, indices, predictions)
            else:
                rows, result, same_alpha = score_drag(block, indices, predictions)
                model_differences[block.key] = dict(same_alpha_cd_xfoil_minus_neuralfoil=same_alpha)
            scores.extend(result)
            all_obs.extend(rows)
    args.out.mkdir(parents=True, exist_ok=True)
    write_csv(args.out / "mh45-physical-points.csv", all_obs)
    write_json(args.out / "mh45-physical-scores.json",
               dict(blocks=scores, measurement_scatter=uncertainty, same_alpha_model_comparison=model_differences))


if __name__ == "__main__":
    main()
