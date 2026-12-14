"""Compare companion solvers against the published FX 63-137 wind-tunnel curves."""

import argparse
from itertools import combinations
from pathlib import Path

from .native import ANGLES, REYNOLDS
from ..tunnel.score import branch_data, interpolate_supported

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


ATTACHED = tuple(angle for angle in ANGLES if 0 <= angle <= 8)
HIGH = tuple(angle for angle in ANGLES if 10 <= angle <= 20)
DRAG_ANGLES = tuple(angle for angle in ANGLES if angle <= 8)
BRANCHES = ("up", "down")
QUANTITIES = ("CL", "CD", "Cm")
TOTAL_DRAG = {"total", "full native ll", "native total", "full"}
GEOMETRY = {
    "c_ref_m": (0.0889, ("c_ref_m", "cref_m")),
    "b_ref_m": (0.3556, ("b_ref_m", "bref_m", "span_m")),
    "s_ref_m2": (0.03161284, ("s_ref_m2", "area_m2")),
    "x_ref_m": (0.022225, ("x_ref_m", "moment_ref_x_m", "xref_m")),
}
REQUIRED = {"case", "solver", "configuration", "reynolds", "model_branch", "status",
            "alpha_deg", "CL", "CD", "Cm", "CD_prediction_kind"}


def read_predictions(paths, profile_path=None):
    tables = []
    for path in paths + ([profile_path] if profile_path else []):
        table = pd.read_csv(path)
        if missing := REQUIRED - set(table):
            raise ValueError(f"{path}: missing {', '.join(sorted(missing))}")
        table = table[table.case.isin([f"Ananda-{reynolds}" for reynolds in REYNOLDS])].copy()
        table["source_file"] = str(path)
        for label, (expected, aliases) in GEOMETRY.items():
            for column in aliases:
                if column in table:
                    supported = table[column].dropna()
                    if not np.allclose(supported, expected, rtol=1e-6, atol=1e-8):
                        raise ValueError(f"{path}: {label} differs from the full-size FX input")
        if path == profile_path:
            repeats = table[table.solver.eq("AVL")]
            existing = pd.concat(tables, ignore_index=True)
            baseline = existing[existing.solver.eq("AVL")]
            keys = ["reynolds", "alpha_deg"]
            columns = keys + list(QUANTITIES)
            check = repeats[columns].merge(baseline[columns], on=keys, suffixes=("_profile", "_baseline"),
                                           validate="one_to_one")
            if len(check) != len(repeats):
                raise ValueError("Missing inviscid baseline for the separate AVL+profile export")
            for quantity in QUANTITIES:
                if not np.allclose(check[quantity + "_profile"], check[quantity + "_baseline"], atol=1e-8,
                                   rtol=1e-8, equal_nan=True):
                    raise ValueError(f"The separate profile sweep's parent AVL {quantity} differs from the baseline")
            table = table[~table.solver.eq("AVL")]
        tables.append(table)
    combined = pd.concat(tables, ignore_index=True)
    if not combined.model_branch.isin((*BRANCHES, "independent")).all():
        raise ValueError("Each solver state must declare its acquisition branch")
    identifiers = ["solver", "configuration", "reynolds", "model_branch", "alpha_deg"]
    if combined.duplicated(identifiers).any():
        raise ValueError("Duplicate solver configuration, Reynolds number, branch and angle")
    mixed = combined.groupby(["solver", "configuration"]).model_branch.transform("nunique") > 1
    cold = mixed & combined.model_branch.eq("independent")
    combined.loc[cold, "configuration"] += " (cold start)"
    return combined


def truth(value):
    return str(value).strip().lower() in {"true", "1", "1.0", "yes"}


def scoreable(row, quantity):
    """Separate reported values from eligibility for primary comparison."""
    status = str(row.get("status", "missing")).lower()
    partial = status in {"partial", "profile_unsupported"}
    if status != "ok" and not partial:
        return status
    if quantity == "CD" and str(row.get("CD_prediction_kind", "")).lower() not in TOTAL_DRAG:
        return "total drag unavailable"
    declared = row.get(quantity + "_valid")
    if pd.notna(declared) and not truth(declared):
        return str(row.get(quantity + "_reason", "adapter quantity screen")).replace("nan", "adapter quantity screen")
    if partial and pd.isna(declared):
        return "quantity validity unspecified"
    if not np.isfinite(row.get(quantity, np.nan)):
        return "coefficient unavailable"
    mode = row.get(quantity + "_support")
    if str(mode).lower() in {"extrapolated", "unsupported", "low confidence"}:
        return str(mode).lower()
    return "valid"


def reference_curve(data, reynolds, branch):
    expected = {}
    for quantity in QUANTITIES:
        series = branch_data(data, reynolds, quantity, branch)
        expected[quantity] = interpolate_supported(series.alpha_deg, series.value, ATTACHED + HIGH)
    return pd.DataFrame(expected, index=pd.Index(ATTACHED + HIGH, name="alpha_deg"))


def branch_grid(table, reynolds, branch):
    selected = table[table.reynolds.eq(reynolds)]
    available = set(table.model_branch)
    model_branch = branch if branch in available else "independent"
    if branch not in available and "independent" not in available:
        model_branch = branch
    result = selected[selected.model_branch.eq(model_branch)].set_index("alpha_deg").reindex(ANGLES)
    result.index.name = "alpha_deg"
    result["status"] = result.status.fillna("missing")
    return result, model_branch


def drag_at_lift(grid, target):
    """Return drag and angles of its unique eligible bracket at a measured CL."""
    grid = grid.loc[list(DRAG_ANGLES)]
    cl = grid.CL.to_numpy(dtype=float)
    alpha = grid.index.to_numpy(dtype=float)
    valid_lift = np.array([scoreable(row, "CL") == "valid" for _, row in grid.iterrows()])
    valid_drag = np.array([scoreable(row, "CD") == "valid" for _, row in grid.iterrows()])
    rising = valid_lift[:-1] & valid_lift[1:]
    turns = np.flatnonzero(rising & (cl[1:] <= cl[:-1]))
    valid = valid_lift & valid_drag
    if turns.size:
        valid[turns[0] + 1:] = False
    cd = interpolate_supported(cl, grid.CD, [target], valid=valid)[0]
    if not np.isfinite(cd):
        return cd, np.nan, np.nan
    exact = np.flatnonzero(valid & (cl == target))
    if exact.size:
        a = alpha[exact[0]]
        return cd, a, a
    left = np.flatnonzero(valid[:-1] & valid[1:] & (cl[:-1] < target) & (target < cl[1:]))[0]
    return cd, alpha[left], alpha[left+1]


def drag_components(grid, target_cl, lower, upper):
    """Use the same successful CL bracket for the archived drag components."""
    if not np.isfinite(lower):
        return {}
    rows = grid.loc[[lower] if lower == upper else [lower, upper]]
    source = rows.iloc[0].solver
    if source == "AVL+NF":
        field_i, field_p, basis = "CD_trefftz", "CD_profile", "AVL Trefftz + NeuralFoil section lookup"
        factor = 1.
    elif source == "flow5":
        field_i, field_p, basis = "cd_induced", "cd_profile", "flow5 native potential + XFOIL"
        factor = 1.
    elif source == "MachUpX":
        field_i, field_p, basis = "drag_induced_n", "drag_profile_n", "MachUpX force decomposition divided by qS"
        factor = 1. / (.5 * rows.density_kg_m3 * rows.speed_ms**2 * rows.area_m2)
    else:
        return {}
    if field_i not in rows or field_p not in rows or rows[[field_i, field_p]].isna().any().any():
        return {}
    induced = np.array(rows[field_i] * factor)
    profile = np.array(rows[field_p] * factor)
    return dict(CD_induced=float(np.interp(target_cl, rows.CL, induced)),
                CD_profile=float(np.interp(target_cl, rows.CL, profile)), component_basis=basis)


def prediction_point(reynolds, reference_branch, solver, configuration, model_branch, alpha, phase, comparison,
                     quantity, reference, predicted, raw, status, **extra):
    valid = status == "valid" and np.isfinite(reference)
    return dict(reynolds=reynolds, reference_branch=reference_branch, solver=solver, configuration=configuration,
                model_branch=model_branch, reused_branch=(model_branch == "independent"),
                alpha_deg=alpha, phase=phase, comparison=comparison, quantity=quantity, observed=reference,
                prediction=predicted if valid else np.nan, raw_prediction=raw,
                status=status if np.isfinite(reference) else "observation unavailable",
                error=predicted-reference if valid else np.nan, **extra)


def points_and_peaks(data, predictions):
    points, peaks = [], []
    for (solver, config), table in predictions.groupby(["solver", "configuration"], sort=False):
        for reynolds in REYNOLDS:
            for branch in BRANCHES:
                grid, model_branch = branch_grid(table, reynolds, branch)
                expected = reference_curve(data, reynolds, branch)
                for angle in expected.index:
                    phase = "attached" if angle in ATTACHED else "high angle"
                    row = grid.loc[angle]
                    for quantity in ("CL", "Cm", "CD"):
                        if quantity == "CD" and phase == "attached":
                            drag, lower, upper = drag_at_lift(grid, expected.loc[angle, "CL"])
                            if np.isfinite(drag):
                                status = "valid"
                            elif not any(str(kind).lower() in TOTAL_DRAG for kind in grid.CD_prediction_kind.dropna()):
                                status = "total drag unavailable"
                            else:
                                status = "no supported increasing lift bracket"
                            points.append(prediction_point(
                                reynolds, branch, solver, config, model_branch, angle, phase, "matched CL", "CD",
                                expected.loc[angle, "CD"], drag, drag, status, target_CL=expected.loc[angle, "CL"],
                                lower_alpha_deg=lower, upper_alpha_deg=upper,
                                **drag_components(grid, expected.loc[angle, "CL"], lower, upper)))
                        else:
                            status = scoreable(row, quantity)
                            points.append(prediction_point(
                                reynolds, branch, solver, config, model_branch, angle, phase, "fixed alpha", quantity,
                                expected.loc[angle, quantity], row[quantity], row[quantity], status))
                valid = {float(a): scoreable(row, "CL") == "valid" for a, row in grid.iterrows()}
                selected = grid.CL.where(pd.Series(valid)).dropna()
                top_alpha = float(selected.idxmax()) if len(selected) else np.nan
                lower, upper = top_alpha - 2., top_alpha + 2.
                sample_peak = expected.CL.idxmax()
                peaks.append(dict(
                    solver=solver, configuration=config, reynolds=reynolds, reference_branch=branch,
                    model_branch=model_branch, attempted=len(ANGLES), valid=len(selected),
                    model_peak_alpha_deg=top_alpha, model_peak_CL=selected.max(),
                    bracketed=valid.get(lower, False) and valid.get(upper, False) and
                    (grid.loc[lower, "CL"] < selected.max() and grid.loc[upper, "CL"] < selected.max()),
                    tunnel_grid_peak_alpha_deg=sample_peak, tunnel_grid_peak_CL=expected.CL.max(),
                    tunnel_grid_peak_endpoint=sample_peak == HIGH[-1],
                ))
    frame = pd.DataFrame(points)
    return pd.concat([frame, differences(frame)], ignore_index=True), pd.DataFrame(peaks)


def differences(points):
    fixed = points[points.comparison.eq("fixed alpha") & points.quantity.isin(("CL", "Cm"))]
    fields = ["solver", "configuration", "reynolds", "reference_branch", "alpha_deg", "phase", "quantity"]
    low = fixed[fixed.reynolds.eq(REYNOLDS[0])]
    high = fixed[fixed.reynolds.eq(REYNOLDS[1])]
    join = [field for field in fields if field != "reynolds"]
    combined = high.merge(low, on=join, suffixes=("", "_low"), validate="one_to_one")
    combined = combined[combined.quantity.eq("CL")]
    rows = []
    for _, row in combined.iterrows():
        support = row.status == row.status_low == "valid"
        rows.append(prediction_point(
            "100000−80000", row.reference_branch, row.solver, row.configuration, row.model_branch,
            row.alpha_deg, row.phase, "Re100k minus Re80k", row.quantity,
            row.observed-row.observed_low, row.prediction-row.prediction_low,
            row.raw_prediction-row.raw_prediction_low, "valid" if support else "unpaired solver state"))
    rising = fixed[(fixed.reference_branch == "up") & (fixed.model_branch == "up")]
    returning = fixed[(fixed.reference_branch == "down") & (fixed.model_branch == "down")]
    join = [field for field in fields if field != "reference_branch"]
    for _, row in rising.merge(returning, on=join, suffixes=("", "_down"), validate="one_to_one").iterrows():
        support = row.status == row.status_down == "valid"
        rows.append(prediction_point(
            row.reynolds, "up−down", row.solver, row.configuration, "up−down", row.alpha_deg, row.phase,
            "ascending minus descending", row.quantity, row.observed-row.observed_down,
            row.prediction-row.prediction_down, row.raw_prediction-row.raw_prediction_down,
            "valid" if support else "unpaired solver state"))
    return pd.DataFrame(rows)


def metrics(errors):
    errors = errors.dropna()
    return dict(valid=len(errors), bias=errors.mean(), MAE=errors.abs().mean(), worst_abs=errors.abs().max())


def summarize(points):
    fields = ["reynolds", "reference_branch", "phase", "comparison", "quantity"]
    names = ["solver", "configuration"]
    scores, paired = [], []
    for key, group in points.groupby(fields, sort=False):
        fixed = dict(zip(fields, key, strict=True))
        methods = list(group.groupby(names, sort=False))
        for label, subset in methods:
            scores.append(dict(fixed, solver=label[0], configuration=label[1],
                               attempted=len(subset), **metrics(subset.error)))
        for (label_a, first), (label_b, second) in combinations(methods, 2):
            together = first[["alpha_deg", "error"]].merge(second[["alpha_deg", "error"]],
                                                           on="alpha_deg", suffixes=("_a", "_b"),
                                                           validate="one_to_one")
            coverage = dict(valid_a=int(together.error_a.notna().sum()), valid_b=int(together.error_b.notna().sum()))
            common = together.dropna()
            paired.append(dict(fixed, solver_a=label_a[0], configuration_a=label_a[1], solver_b=label_b[0],
                               configuration_b=label_b[1], attempted=len(together), **coverage,
                               paired=len(common),
                               **{f"a_{name}": value for name, value in metrics(common.error_a).items() if name != "valid"},
                               **{f"b_{name}": value for name, value in metrics(common.error_b).items() if name != "valid"}))
    return pd.DataFrame(scores), pd.DataFrame(paired)


def attached_overview(points):
    eligible = points[points.phase.eq("attached") & points.reference_branch.isin(BRANCHES)
                      & points.comparison.isin(("fixed alpha", "matched CL"))]
    keys = ["reynolds", "solver", "configuration", "comparison", "quantity"]
    headline = []
    for label, rows in eligible.groupby(keys, sort=False):
        headline.append(dict(zip(keys, label, strict=True), attempted=len(rows), **metrics(rows.error)))

    drag = eligible[eligible.quantity.eq("CD")]
    id_columns = ["reynolds", "reference_branch", "alpha_deg"]
    baseline = drag[drag.solver.eq("LL")][id_columns + ["error"]].rename(columns={"error": "ll_error"})
    aligned = drag[~drag.solver.eq("LL")].merge(baseline, on=id_columns, validate="many_to_one")
    relative = []
    for label, rows in aligned.groupby(keys, sort=False):
        shared = rows.dropna(subset=["error", "ll_error"])
        method = metrics(shared.error)
        ll = metrics(shared.ll_error)
        relative.append(dict(zip(keys, label, strict=True), attempted=len(rows),
                             supported_method=int(rows.error.notna().sum()), supported_LL=int(rows.ll_error.notna().sum()),
                             paired=len(shared), MAE_method=method["MAE"], MAE_LL=ll["MAE"],
                             bias_method=method["bias"], bias_LL=ll["bias"],
                             worst_method=method["worst_abs"], worst_LL=ll["worst_abs"]))
    return pd.DataFrame(headline), pd.DataFrame(relative)


def plot(data, predictions, output):
    fig, axes = plt.subplots(2, 3, figsize=(12.4, 7.0), sharex="col", layout="constrained")
    colors = plt.get_cmap("tab10")
    for row, reynolds in enumerate(REYNOLDS):
        for col, quantity in enumerate(("CL", "CD", "Cm")):
            ax = axes[row, col]
            for branch, marker in zip(BRANCHES, ("o", "v"), strict=True):
                ref = reference_curve(data, reynolds, branch)
                ref_x = ref.CL if quantity == "CD" else ref.index
                ref_y = ref[quantity] if quantity != "CD" else ref[quantity].where(ref.index <= 8)
                ax.plot(ref_x, ref_y, marker=marker, ms=4., ls="none", markerfacecolor="white", color="#222222",
                        label=f"Tunnel {branch}")
            configs = predictions.groupby(["solver", "configuration"], sort=False)
            for index, ((solver, config), table) in enumerate(configs):
                if config.endswith("(cold start)"):
                    continue
                if solver == "AVL+NF" and (config == "perpendicular" or quantity != "CD"):
                    continue
                grid, _ = branch_grid(table, reynolds, "up")
                label = solver if config in {"native", "inviscid"} or solver == "AVL+NF" else f"{solver} {config}"
                if quantity == "CD":
                    a = grid.loc[list(DRAG_ANGLES)]
                    valid = np.array([scoreable(sample, "CD") == scoreable(sample, "CL") == "valid"
                                      for _, sample in a.iterrows()])
                    if valid.any():
                        ax.plot(a.CL, a.CD.where(valid), color=colors(index), lw=1.5, label=label)
                else:
                    valid = [scoreable(sample, quantity) == "valid" for _, sample in grid.iterrows()]
                    ax.plot(grid.index, grid[quantity].where(valid), color=colors(index), lw=1.5, label=label)
                    if index == 0:
                        ax.axvspan(9., 20., alpha=.1, color="#999999", zorder=-2)
            subtitle = {"CL": "lift", "CD": "total drag · attached", "Cm": "pitching moment"}[quantity]
            ax.set_title(f"Re {reynolds:,} · {subtitle}")
            if row == 1:
                ax.set_xlabel("Lift coefficient" if quantity == "CD" else "Angle of attack (°)")
            ax.set_ylabel(rf"$C_{{{quantity[1:]}}}$")
            ax.grid(alpha=.23)
    force_handles, force_labels = axes[0, 0].get_legend_handles_labels()
    drag_handles, drag_labels = axes[0, 1].get_legend_handles_labels()
    if "AVL+NF" in drag_labels:
        force_handles.append(drag_handles[drag_labels.index("AVL+NF")])
        force_labels.append("AVL+NF")
    axes[0, 0].legend(force_handles, force_labels, loc="upper left", fontsize=7, ncol=2, frameon=False)
    fig.savefig(output, dpi=170)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measurements", type=Path, required=True)
    parser.add_argument("--predictions", type=Path, action="append", required=True)
    parser.add_argument("--profile-predictions", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    data = pd.read_csv(args.measurements)
    predictions = read_predictions(args.predictions, args.profile_predictions)
    points, peaks = points_and_peaks(data, predictions)
    scores, paired = summarize(points)
    headline, relative_drag = attached_overview(points)
    for name, frame in (("fx-points", points), ("fx-scores", scores), ("fx-paired-errors", paired), ("fx-peaks", peaks),
                        ("fx-attached-overview", headline), ("fx-drag-paired-with-ll", relative_drag)):
        frame.to_csv(args.output / f"{name}.csv", index=False)
    plot(data, predictions, args.output / "fx-companion.png")


if __name__ == "__main__":
    main()
