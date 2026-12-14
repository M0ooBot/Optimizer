"""Score physical MH45 lift and matched-Cl attached drag."""

import argparse
import csv
from pathlib import Path

import numpy as np

from ..baseline.freeze import write_json
from .benchmark import write_csv
from .solvers import GRID, SOLVERS
from .sources import load_sources


LIFT_WINDOW = (-2., 6.)
DRAG_WINDOW = (-7., 8.)


def errors(values):
    data = np.array(values, dtype=float)
    return ({"n": len(data), "bias": float(np.mean(data)), "mae": float(np.mean(np.abs(data))),
             "max_abs_error": float(np.max(np.abs(data)))} if len(data)
            else {"n": 0, "bias": None, "mae": None, "max_abs_error": None})


def samples(rows, field):
    return np.asarray([row.get(field) if row is not None else np.nan for row in rows], dtype=float)


def peak(alphas, lift):
    """Require valid bracketing neighbours around the positive-lift sampled maximum."""
    if len(alphas) < 3 or not np.isfinite(lift).any():
        return {"bracketed": False}
    i = int(np.nanargmax(lift))
    bracket = None
    if 0 < i < len(alphas) - 1 and np.isfinite(lift[i - 1:i + 2]).all() and (
        lift[i] > max(lift[i - 1], lift[i + 1])
    ):
        bracket = [float(alphas[i - 1]), float(alphas[i + 1])]
    return {"alpha_deg": float(alphas[i]), "sampled_cl": float(lift[i]),
            "bracketed": bracket is not None, "alpha_bracket_deg": bracket}


def attached_branch(alphas, polar, bounds=DRAG_WINDOW):
    """Find the valid contiguous increasing-lift segment linked to zero alpha."""
    cl, cd = (samples(polar, name) for name in ("cl", "cd"))
    valid = np.isfinite(cl) & np.isfinite(cd) & (cd > 0.) & (alphas >= bounds[0]) & (alphas <= bounds[1])
    increasing = valid[:-1] & valid[1:] & (np.diff(cl) > 0.)
    zero = int(np.searchsorted(alphas, 0.))
    if zero >= len(alphas) or alphas[zero] != 0. or not valid[zero]:
        return np.array([], dtype=int)
    left = right = zero
    while left > 0 and increasing[left - 1]:
        left -= 1
    while right < len(alphas) - 1 and increasing[right]:
        right += 1
    return np.arange(left, right + 1) if right > left else np.array([], dtype=int)


def match_drag(target, alphas, polar, branch):
    selected = [polar[i] for i in branch]
    lift = samples(selected, "cl")
    if len(lift) < 2 or not lift[0] <= target <= lift[-1]:
        return {}
    output = {"predicted_alpha_deg": float(np.interp(target, lift, alphas[branch]))}
    for field in ("cd", "confidence", "top_xtr", "bottom_xtr"):
        values = samples(selected, field)
        if np.isfinite(values).all():
            output[f"predicted_{field}"] = float(np.interp(target, lift, values))
    return output


def read_points(path):
    point_sets = {}
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            key = (row["identifier"], row["geometry"], float(row["ncrit"]), row["solver"])
            points = point_sets.setdefault(key, {})
            points[float(row["alpha_deg"])] = {
                field: float(row[field]) for field in ("cl", "cd", "cm", "confidence", "top_xtr", "bottom_xtr")
                if row.get(field)
            }
    return point_sets


def measured_repeats(block):
    branches = block.branches()
    if block.kind == "drag":
        wakes = block.readings[:, 3:]
        width = wakes.max(axis=1) - wakes.min(axis=1)
        return {"wake_spread_cd_median": float(np.median(width)), "wake_spread_cd_max": float(width.max())}
    up, down = (block.readings[branches[direction]] for direction in ("ascending", "descending"))
    down = down[::-1]
    take = (up[:, 0] >= max(LIFT_WINDOW[0], down[0, 0])) & (up[:, 0] <= min(LIFT_WINDOW[1], down[-1, 0]))
    change = np.interp(up[take, 0], down[:, 0], down[:, 1]) - up[take, 1]
    return {"descending_minus_ascending_cl": errors(change)}


def observation(block, direction, index):
    alpha, cl, third, *wakes = block.readings[index]
    row = {"block": block.key, "kind": block.kind, "reynolds": block.reynolds, "source_run": block.source_run,
           "source_sample": int(index + 1), "direction": direction, "alpha_deg": float(alpha), "observed_cl": float(cl)}
    if block.kind == "lift":
        row["tunnel_computed_cm"] = float(third)
    else:
        row.update(observed_cd=float(third), **{f"wake{i}_cd": float(cd) for i, cd in enumerate(wakes, 1)})
        row["wake_cd_range"] = float(max(wakes) - min(wakes))
    return row


def lift_score(direction, obs, polar, paired_angles):
    rows = []
    for point in obs:
        predicted = polar.get(point["alpha_deg"], {})
        if "cl" in predicted:
            prediction = {"predicted_cl": predicted["cl"],
                          "error": predicted["cl"] - point["observed_cl"],
                          "confidence": predicted.get("confidence"), "status": "ok"}
        else:
            prediction = {"status": "missing_polar_point"}
        rows.append(dict(**point, **prediction, common=point["alpha_deg"] in paired_angles))
    shared_window = [row for row in rows if row["common"] and LIFT_WINDOW[0] <= row["alpha_deg"] <= LIFT_WINDOW[1]]
    alpha, observed, predicted = (
        np.asarray([row[k] for row in shared_window]) for k in ("alpha_deg", "observed_cl", "predicted_cl")
    )
    measured_slope, predicted_slope = (None, None) if len(alpha) < 3 else (
        float(np.polyfit(alpha, observed, 1)[0]), float(np.polyfit(alpha, predicted, 1)[0])
    )
    alpha_obs = np.asarray([row["alpha_deg"] for row in obs])
    lift_obs = np.asarray([row["observed_cl"] for row in obs])
    positive = GRID >= 0.
    scored = [row for row in rows if "error" in row]
    measured_peak = peak(alpha_obs, lift_obs)
    model_peak = peak(GRID[positive], samples([polar.get(a) for a in GRID[positive]], "cl"))
    both_bracketed = measured_peak["bracketed"] and model_peak["bracketed"]
    return rows, {
        "observed": len(obs), "direction": direction,
        "available_full_sweep": errors([row["error"] for row in scored]),
        "common_full_sweep": errors([row["error"] for row in scored if row["common"]]),
        "common_lift_window": errors([row["error"] for row in shared_window]),
        "lift_fit_n": len(alpha),
        "observed_cl_slope_per_deg": measured_slope,
        "predicted_cl_slope_per_deg": predicted_slope,
        "cl_slope_error_per_deg": predicted_slope - measured_slope if measured_slope is not None else None,
        "observed_peak": measured_peak,
        "predicted_peak": model_peak,
        "peak_cl_signed_error": model_peak["sampled_cl"] - measured_peak["sampled_cl"] if both_bracketed else None,
        "peak_alpha_deg_signed_error": model_peak["alpha_deg"] - measured_peak["alpha_deg"] if both_bracketed else None,
    }


def drag_score(obs, polars):
    grid = {solver: [polar.get(a) for a in GRID] for solver, polar in polars.items()}
    branches = {solver: attached_branch(GRID, rows) for solver, rows in grid.items()}
    scores = []
    matched_rows = {solver: [] for solver in polars}
    for row in obs:
        in_window = DRAG_WINDOW[0] <= row["alpha_deg"] <= DRAG_WINDOW[1]
        matches = {solver: match_drag(row["observed_cl"], GRID, grid[solver], branches[solver])
                   if in_window else {} for solver in polars}
        common = all(matches.values())
        for solver, result in matches.items():
            reason = "outside_tunnel_window"
            if in_window:
                reason = "outside_model_branch"
            if result:
                reason = "ok" if common else "outside_other_model_branch"
                result["error"] = result["predicted_cd"] - row["observed_cd"]
            matched_rows[solver].append(dict(**row, **result, common=common, eligible=in_window, status=reason))
    for solver, rows in matched_rows.items():
        branch = branches[solver]
        scores.append((solver, {
            "observed": len(obs), "eligible": sum(row["eligible"] for row in rows),
            "model_supported": sum("error" in row for row in rows),
            "alpha_range_of_model_branch": [float(GRID[branch[0]]), float(GRID[branch[-1]])] if len(branch) else None,
            "common_matched_cd": errors([row["error"] for row in rows if row["common"]]),
        }))
    return matched_rows, scores


def score(blocks, predictions):
    points, metrics, observations, uncertainty = [], [], [], []
    settings = sorted({(form, ncrit) for _, form, ncrit, _ in predictions})
    for block in blocks:
        uncertainty.append(dict(block=block.key, **measured_repeats(block)))
        for direction, indices in block.branches().items():
            readings = [observation(block, direction, index) for index in indices]
            observations.extend(readings)
            for form, ncrit in settings:
                polars = {solver: predictions[(block.key, form, ncrit, solver)] for solver in SOLVERS}
                meta = dict(block=block.key, kind=block.kind, reynolds=block.reynolds, geometry=form, ncrit=ncrit)
                if block.kind == "drag":
                    rows_by_solver, scores = drag_score(readings, polars)
                else:
                    paired = {float(a) for a in block.readings[:, 0] if all("cl" in p.get(a, {}) for p in polars.values())}
                    scores = []
                    rows_by_solver = {}
                    for solver, polar in polars.items():
                        rows_by_solver[solver], result = lift_score(direction, readings, polar, paired)
                        scores.append((solver, result))
                metrics.extend(dict(**meta, solver=solver, **result) for solver, result in scores)
                for solver, rows in rows_by_solver.items():
                    points.extend(dict(**row, geometry=form, ncrit=ncrit, solver=solver) for row in rows)
    return observations, points, metrics, uncertainty


def main(directory):
    observations, points, summaries, uncertainty = score(
        load_sources(), read_points(directory / "mh45-polar-points.csv"))
    write_csv(directory / "mh45-observations.csv", observations)
    write_csv(directory / "mh45-scored-points.csv", points)
    write_json(directory / "mh45-errors.json", {"blocks": summaries, "observed_scatter": uncertainty})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    main(parser.parse_args().directory)
