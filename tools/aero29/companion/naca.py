"""Score retrospective solver checks against TN 2284 planform and span-load slopes."""

import argparse
from pathlib import Path

from .score import scoreable
from ..baseline.solvers import bin_force
from ..tunnel.score import error_record, interpolate_supported

import numpy as np
import pandas as pd


GRID = (-2., 0., 2., 4., 6.)


def span_prediction(grid, strips, targets):
    first = grid.iloc[0]
    span, area = first.bref_m, first.area_m2
    edges = np.linspace(0., span / 2, 51)
    centres = (edges[1:] + edges[:-1]) / span
    width = np.diff(edges)
    density = []
    closure = []
    for state in grid.itertuples():
        rows = strips.get(state.id)
        if rows is None:
            return np.full(len(targets), np.nan), (np.nan, np.nan, np.nan)
        left, right = rows.left_m.to_numpy(), rows.right_m.to_numpy()
        reported = rows.lift_N.to_numpy()
        if not np.isclose(reported.sum(), state.strip_lift_n, rtol=0., atol=.002):
            return np.full(len(targets), np.nan), (np.nan, np.nan, np.nan)
        force = bin_force(left, right, reported, edges)
        coverage = bin_force(left, right, right-left, edges)
        q = .5 * state.density_kg_m3 * state.speed_ms**2
        residual = abs(reported.sum() - state.lift_n)
        closure.append((residual, residual / (q * area), residual / abs(state.lift_n) if state.lift_n else np.nan))
        values = force / (width * q * (area / span))
        values[~np.isclose(coverage, width, rtol=1e-5, atol=1e-8)] = np.nan
        density.append(values)
    density = np.asarray(density)
    valid = np.isfinite(density).all(axis=0)
    slope = np.full(len(width), np.nan)
    if valid.any():
        slope[valid] = np.polyfit(grid.CL, density[:, valid], 1)[0]
    return interpolate_supported(centres, slope, targets), max(closure, key=lambda point: point[0])


def compare(observations, originals, predictions, strips):
    point_rows, rollup = [], []
    geometry_points = {name: group for name, group in strips.groupby("id", sort=False)}
    for (case, solver, config, branch), batch in predictions.groupby(
        ["case", "solver", "configuration", "model_branch"], sort=False
    ):
        grid = batch.set_index("alpha_deg").reindex(GRID)
        observation = observations[observations.case.eq(case)]
        cl_valid = sum(scoreable(row, "CL") == "valid" for _, row in grid.iterrows())
        moment_valid = sum(scoreable(row, "Cm") == "valid" for _, row in grid.iterrows())
        field = dict(case=case, solver=solver, configuration=config, model_branch=branch,
                     evidence="retrospective", angles_attempted=len(GRID), angles_valid_CL=cl_valid,
                     angles_valid_Cm=moment_valid)
        pitch_fit = np.nan
        cl_fit = np.nan
        if cl_valid == len(GRID):
            cl_fit = np.polyfit(GRID, grid.CL, 1)[0]
            if moment_valid == len(GRID) and np.ptp(grid.CL) > 1e-10:
                pitch_fit = np.polyfit(grid.CL, grid.Cm, 1)[0]
        for quantity, value in (("dCL_dalpha_per_deg", cl_fit), ("dCm_dCL", pitch_fit)):
            measured = observation[observation.quantity.eq(quantity)].value.item()
            point_rows.append(dict(field, quantity=quantity, measurement=measured, prediction=value,
                                   error=value-measured))
        measured_span = observation[observation.quantity.eq("dcl_chord_over_dCL_cavg")].sort_values("eta")
        eta = measured_span.eta.to_numpy()
        spans = np.full(len(eta), np.nan)
        closure_N, closure_CL, closure_relative = np.nan, np.nan, np.nan
        if cl_valid == len(GRID) and np.ptp(grid.CL) > 1e-10:
            spans, (closure_N, closure_CL, closure_relative) = span_prediction(grid, geometry_points, eta)
        for station, measured, unscaled in zip(eta, measured_span.value, spans, strict=True):
            prediction = unscaled if closure_N <= .002 else np.nan
            point_rows.append(dict(field, quantity="span-load slope", eta=station, measurement=measured,
                                   prediction=prediction, error=prediction-measured, unscaled_span_prediction=unscaled))
        rollup.append(dict(field, dCL_dalpha_per_deg=cl_fit, dCm_dCL=pitch_fit,
                           max_abs_strip_closure_N=closure_N, CL_equivalent_of_max_closure=closure_CL,
                           fraction_of_lift_at_max_closure=closure_relative))
    base = originals[originals.quantity.isin(("dCL_dalpha_per_deg", "dCm_dCL", "span-load slope"))].copy()
    base["configuration"] = "original study, corrected pitch datum"
    base["model_branch"] = "independent"
    base["evidence"] = np.where(base.case.eq("TN2284-45"), "original sealed holdout", "original open comparison")
    base["angles_attempted"] = base["angles_valid_CL"] = base["angles_valid_Cm"] = len(GRID)
    fields = ["case", "solver", "configuration", "model_branch", "evidence", "angles_attempted",
              "angles_valid_CL", "angles_valid_Cm"]
    for key, rows in base.groupby(fields, sort=False):
        dictionary = dict(zip(fields, key, strict=True))
        rollup.append(dict(dictionary, **{quantity: rows[rows.quantity.eq(quantity)].prediction.item()
                                         for quantity in ("dCL_dalpha_per_deg", "dCm_dCL")}))
    points = pd.concat([base[fields + ["quantity", "eta", "measurement", "prediction", "error"]],
                        pd.DataFrame(point_rows)], ignore_index=True)
    grouped = points[points.quantity.eq("span-load slope")].groupby(fields, sort=False)
    by_span = []
    for key, rows in grouped:
        rows = rows.sort_values("eta")
        eta = rows.eta.to_numpy()
        weights = np.diff(np.r_[eta[0], .5 * (eta[:-1] + eta[1:]), eta[-1]])
        errors = error_record(key[0], key[1], "span-load slope", rows.error, weights=weights)
        diagnostic = error_record(key[0], key[1], "unscaled span diagnostic",
                                  rows.unscaled_span_prediction-rows.measurement, weights=weights)
        by_span.append(dict(zip(fields, key, strict=True), span_attempted=len(rows), span_valid=errors["valid"],
                            span_bias=errors["bias"], span_MAE=errors["MAE"], span_worst=errors["worst_abs"],
                            unscaled_span_count=diagnostic["valid"], unscaled_span_diagnostic_MAE=diagnostic["MAE"]))
    return points, pd.DataFrame(rollup).merge(pd.DataFrame(by_span), on=fields, validate="one_to_one")


def largest_local_grid(valid):
    """Contiguous admissible interval around zero incidence on the frozen grid."""
    center = GRID.index(0.)
    if not valid[center]:
        return ()
    left = right = center
    while left > 0 and valid[left - 1]:
        left -= 1
    while right + 1 < len(GRID) and valid[right + 1]:
        right += 1
    return GRID[left:right + 1]


def near_zero_diagnostics(observations, predictions, original):
    """Compare each new solver with AVL over the same contiguous subset."""
    for (case, solver, config, branch), batch in predictions.groupby(
        ["case", "solver", "configuration", "model_branch"], sort=False
    ):
        grid = batch.set_index("alpha_deg").reindex(GRID)
        selected = largest_local_grid([all(scoreable(row, name) == "valid" for name in ("CL", "Cm"))
                                       for _, row in grid.iterrows()])
        baseline = original[original.case.eq(case) & original.solver.eq("AVL")].set_index("alpha_deg")
        baseline = baseline.reindex(selected)
        subset = grid.reindex(selected)
        comparable = len(selected) >= 3 and baseline.status.eq("ok").all()
        for quantity, x, values, avl_x, avl_values in (
            ("dCL_dalpha_per_deg", selected, subset.CL, selected, baseline.CL),
            ("dCm_dCL", subset.CL, subset.Cm, baseline.CL, baseline.Cm_corrected),
        ):
            measured = observations[observations.case.eq(case) & observations.quantity.eq(quantity)].value.item()
            estimate = np.polyfit(x, values, 1)[0] if comparable else np.nan
            avl = np.polyfit(avl_x, avl_values, 1)[0] if comparable else np.nan
            yield dict(case=case, solver=solver, configuration=config, model_branch=branch, angles_available=len(selected),
                       grid_deg=" ".join(f"{angle:g}" for angle in selected),
                       primary_grid_angles=len(GRID), comparison="diagnostic common contiguous interval through 0°",
                       quantity=quantity, tunnel_reported_slope=measured, prediction=estimate,
                       AVL_same_interval=avl, error=estimate-measured, AVL_error=avl-measured)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observations", type=Path, required=True)
    parser.add_argument("--original-scores", type=Path, required=True)
    parser.add_argument("--original-datum-correction", type=Path)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--strips", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    inputs = [pd.read_csv(path) for path in (args.observations, args.original_scores, args.predictions, args.strips)]
    points, rollup = compare(*inputs)
    points.to_csv(args.output / "naca-companion-points.csv", index=False)
    rollup.to_csv(args.output / "naca-companion-summary.csv", index=False)
    if args.original_datum_correction:
        datum = pd.read_csv(args.original_datum_correction)
        diagnostics = list(near_zero_diagnostics(inputs[0], inputs[2], datum))
        pd.DataFrame(diagnostics).to_csv(args.output / "naca-near-zero-diagnostic.csv", index=False)


if __name__ == "__main__":
    main()
