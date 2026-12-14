"""Score physical tunnel measurements on shared attached-flow ranges."""

import argparse
from ast import literal_eval
from pathlib import Path

from .predict import exact_quarter_chord_x, write_csv

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


COLORS = {"LL": "#a13d27", "AVL": "#2c6590"}
BRANCHES = ("up", "down")


def error_record(case, solver, quantity, errors, branch="", weights=None):
    errors = np.asarray(errors, dtype=float)
    valid = np.isfinite(errors)
    record = dict(case=case, solver=solver, quantity=quantity, branch=branch,
                  attempted=len(errors), valid=int(valid.sum()), n=int(valid.sum()),
                  bias=None, MAE=None, worst_abs=None)
    if valid.any():
        selected = errors[valid]
        weights = None if weights is None else np.asarray(weights)[valid]
        if weights is not None and not weights.sum():
            weights = None
        record.update(bias=float(np.average(selected, weights=weights)),
                      MAE=float(np.average(abs(selected), weights=weights)),
                      worst_abs=float(abs(selected).max()))
    return record


def interpolate_supported(x, values, targets, *, valid=None):
    """Interpolate within adjacent successful samples of an increasing branch."""
    x, values, targets = (np.asarray(column, dtype=float) for column in (x, values, targets))
    finite = np.isfinite(x) & np.isfinite(values)
    if valid is not None:
        finite &= np.asarray(valid, dtype=bool)
    adjacent = finite[:-1] & finite[1:]
    result = np.full(len(targets), np.nan)
    for i, target in enumerate(targets):
        exact = np.flatnonzero(finite & (x == target))
        between = np.flatnonzero(adjacent & (x[:-1] < target) & (target < x[1:]))
        if len(exact) == 1 and not len(between):
            result[i] = values[exact[0]]
        elif not len(exact) and len(between) == 1:
            left = between[0]
            result[i] = np.interp(target, x[left:left+2], values[left:left+2])
    return result


def branch_data(data, reynolds, quantity, branch):
    preferred = {("CL", 80000): "5a", ("CL", 100000): "5b", ("CD", 80000): "6", ("CD", 100000): "6",
                 ("Cm", 80000): "9b", ("Cm", 100000): "7a"}
    sample = data[(data.Re_MAC == reynolds) & (data.quantity == quantity) & (data.branch == branch)
                  & (data.figure == preferred[quantity, reynolds])]
    return sample.sort_values("alpha_deg")


def ananda_scores(data, prediction):
    score, points, peak = [], [], []
    for (case, reynolds, solver), predicted in prediction.groupby(["case", "Re_MAC", "solver"], sort=False):
        predicted = predicted.sort_values("alpha_deg")
        ok = (predicted.status == "ok").to_numpy()
        for branch in BRANCHES:
            lift = branch_data(data, reynolds, "CL", branch)
            drag = branch_data(data, reynolds, "CD", branch)
            pitching = branch_data(data, reynolds, "Cm", branch)
            for quantity, sample in (("CL", lift), ("Cm", pitching)):
                attached = sample[sample.alpha_deg.between(0., 8.)]
                values_model = interpolate_supported(predicted.alpha_deg, predicted[quantity], attached.alpha_deg,
                                                     valid=ok)
                error = values_model - attached.value
                score.append(error_record(case, solver, quantity + " at matched alpha", error, branch))
            if solver == "LL":
                attached = drag[drag.alpha_deg.between(0., 8.)]
                matched = interpolate_supported(lift.alpha_deg, lift.value, attached.alpha_deg)
                monotonic = predicted[predicted.alpha_deg.between(-2., 8.)]
                values_model = interpolate_supported(monotonic.CL, monotonic.CD, matched,
                                                     valid=monotonic.status == "ok")
                score.append(error_record(case, solver, "CD at matched CL", values_model - attached.value, branch))
            for angle in (0., 4., 8.):
                values = {"case": case, "solver": solver, "branch": branch, "alpha_deg": angle}
                valid = 0
                for quantity, sample in (("CL", lift), ("CD", drag), ("Cm", pitching)):
                    tunnel = interpolate_supported(sample.alpha_deg, sample.value, [angle])[0]
                    model = interpolate_supported(predicted.alpha_deg, predicted[quantity], [angle], valid=ok)[0]
                    values[quantity + "_tunnel"] = tunnel
                    values[quantity + "_solver"] = model
                    valid += int(np.isfinite(tunnel) and np.isfinite(model))
                values.update(attempted=3, valid=valid, CD_solver_kind="full native LL" if solver == "LL" else
                              "inviscid AVL")
                points.append(values)
            top = lift.loc[lift.value.idxmax()]
            peak.append(dict(case=case, solver="tunnel", branch=branch, alpha_deg=top.alpha_deg, CL=top.value))
        finite = predicted[ok & np.isfinite(predicted.CL)]
        if not finite.empty:
            top = finite.loc[finite.CL.idxmax()]
            peak.append(dict(case=case, solver=solver, branch="single", alpha_deg=top.alpha_deg, CL=top.CL,
                             endpoint=top.alpha_deg == finite.alpha_deg.max(),
                             attempted=len(predicted), valid=len(finite)))
    unique_peaks = {(row["case"], row["solver"], row["branch"]): row for row in peak}
    return score, points, list(unique_peaks.values())


def ananda_numeric_crosscheck(data, tables):
    """Compare the independent vector extraction with indexed thesis rows at 4°."""
    angle = 4.
    for (run, reynolds, branch), rows in tables.groupby(["run", "reynolds", "branch"], sort=False):
        rows = rows.sort_values("alpha_deg")
        for quantity in ("CL", "CD", "Cm"):
            sample = branch_data(data, round(reynolds, -3), quantity, branch)
            figure = interpolate_supported(sample.alpha_deg, sample.value, [angle])[0]
            indexed = interpolate_supported(rows.alpha_deg, rows[quantity if quantity != "Cm" else "CM"], [angle])[0]
            yield dict(run=run, Re_MAC=reynolds, branch=branch, quantity=quantity, alpha_deg=angle,
                       thesis=indexed, paper_vector=figure, vector_minus_thesis=figure-indexed)


def correct_naca_pitch(prediction, geometry):
    """Translate the archived moment to the exact quarter-chord of the same outline."""
    result = prediction.copy()
    for column in ("Cm_corrected", "x_corrected_m", "x_original_m", "dx_m"):
        result[column] = np.nan
    for case, group in geometry.groupby("case", sort=False):
        reference_x = exact_quarter_chord_x(group.x_le_m.to_numpy(), group.y_m.to_numpy(), group.chord_m.to_numpy())
        mask = (result.case == case) & (result.status == "ok")
        ok = result.loc[mask]
        original_x = ok.xyz_ref_m.map(lambda value: literal_eval(value)[0])
        shift = reference_x - original_x
        alpha = np.radians(ok.alpha_deg)
        normal_coefficient = ok.CL * np.cos(alpha) + ok.CD * np.sin(alpha)
        result.loc[mask, "Cm_corrected"] = ok.Cm + shift / ok.c_ref_m * normal_coefficient
        result.loc[mask, "x_corrected_m"] = reference_x
        result.loc[mask, "x_original_m"] = original_x
        result.loc[mask, "dx_m"] = shift
    return result


def naca_scores(data, prediction, span_prediction, frozen_slopes):
    score, checks = [], []
    for (case, solver), predicted in prediction.groupby(["case", "solver"], sort=False):
        predicted = predicted.sort_values("alpha_deg")
        ok = predicted.status == "ok"
        experiment = data[data.case == case]
        span = span_prediction[(span_prediction.case == case) & (span_prediction.solver == solver)]
        p0 = predicted[predicted.alpha_deg.between(-2., 2.)]
        near_zero_lift = predicted[ok].iloc[np.argsort(np.abs(predicted[ok].CL))[:3]]
        cl_slope = float(np.polyfit(p0.alpha_deg, p0.CL, 1)[0]) if len(p0) == 3 and p0.status.eq("ok").all() else np.nan
        cm_slope = (float(np.polyfit(near_zero_lift.CL, near_zero_lift.Cm_corrected, 1)[0])
                    if len(near_zero_lift) == 3 and ok.all() else np.nan)
        frozen = frozen_slopes[(frozen_slopes.case == case) & (frozen_slopes.solver == solver)]
        fitting = predicted[predicted.alpha_deg.between(-2., 6.)]
        corrected_fit = len(fitting) == 5 and fitting.status.eq("ok").all()
        for quantity, local in (("dCL_dalpha_per_deg", cl_slope), ("dCm_dCL", cm_slope)):
            observed = experiment[experiment.quantity == quantity].value.item()
            original = float(frozen[quantity].item()) if len(frozen) else np.nan
            value = original
            if quantity == "dCm_dCL":
                value = float(np.polyfit(fitting.CL, fitting.Cm_corrected, 1)[0]) if corrected_fit else np.nan
            checks.append(dict(case=case, solver=solver, quantity=quantity, measurement=observed,
                               prediction=value, error=value-observed, original_datum_prediction=original,
                               local_sensitivity=local))
        stations = experiment[experiment.quantity == "dcl_chord_over_dCL_cavg"].sort_values("eta")
        eta = stations.eta.to_numpy()
        interp = interpolate_supported(span.eta_mid, span.dcl_chord_over_dCL_cavg, eta)
        # Trapezoidal weights integrate over only the observed extent.
        edges = np.r_[eta[0], .5 * (eta[:-1] + eta[1:]), eta[-1]]
        score.append(error_record(case, solver, "span-load slope", interp - stations.value, weights=np.diff(edges)))
        for x, observed, fit in zip(eta, stations.value, interp, strict=True):
            checks.append(dict(case=case, solver=solver, quantity="span-load slope", eta=x,
                               measurement=observed, prediction=fit, error=fit-observed))
        moment = experiment[experiment.quantity == "Cm"].sort_values("CL")
        turns = np.flatnonzero(np.diff(predicted.CL) <= 0)
        attached = predicted.iloc[:turns[0] + 1] if turns.size else predicted
        interp = interpolate_supported(attached.CL, attached.Cm_corrected, moment.CL, valid=attached.status == "ok")
        original = interpolate_supported(attached.CL, attached.Cm, moment.CL, valid=attached.status == "ok")
        score.append(error_record(case, solver, "Cm at matched CL (native coverage)", interp - moment.value))
        for cl, observed, fit, initial in zip(moment.CL, moment.value, interp, original, strict=True):
            checks.append(dict(case=case, solver=solver, quantity="Cm at matched CL", CL=cl,
                               measurement=observed, prediction=fit, error=fit-observed,
                               original_datum_prediction=initial))
    moments = pd.DataFrame(checks).dropna(subset=["CL"])
    for case, group in moments.groupby("case", sort=False):
        common = group.groupby("CL").error.transform("count") == 2
        for solver, rows in group.groupby("solver", sort=False):
            score.append(error_record(case, solver, "Cm at matched CL (shared coverage)", rows.error.where(common)))
    return score, checks


def plot_ananda(data, predictions, path):
    fig, axes = plt.subplots(2, 3, figsize=(11, 6.3), layout="constrained", sharex=True)
    for row, reynolds in enumerate((80000, 100000)):
        for col, quantity in enumerate(("CL", "CD", "Cm")):
            ax = axes[row, col]
            for branch, symbol in zip(BRANCHES, ("o", "^"), strict=True):
                points = branch_data(data, reynolds, quantity, branch)
                ax.plot(points.alpha_deg, points.value, marker=symbol, linestyle="none", color="#1f2428",
                        markersize=3.0, markerfacecolor="white", label=f"Tunnel {branch}")
            for solver, color in COLORS.items():
                if quantity == "CD" and solver == "AVL":
                    continue
                curve = predictions[(predictions.Re_MAC == reynolds) & (predictions.solver == solver)]
                ax.plot(curve.alpha_deg, curve[quantity].where(curve.status.eq("ok")), color=color, label=f"{solver}, 6/7 scale")
            ax.set_title(f"Re {reynolds:,} · $C_{{{quantity[1:].upper() if quantity != 'Cm' else 'm'}}}$")
            if row == 1:
                ax.set_xlabel("Angle of attack (°)")
            ax.axvline(4., color="#7f888e", lw=.7, ls=":")
            ax.grid(alpha=.2)
    axes[0, 0].legend(frameon=False, loc="upper left", fontsize=8)
    fig.savefig(path, dpi=170)
    plt.close(fig)


def plot_naca(data, spans, path):
    fig, axes = plt.subplots(1, 3, figsize=(10.8, 3.45), layout="constrained", sharey=True)
    for sweep, ax in zip((0, 35, 45), axes, strict=True):
        case = f"TN2284-{sweep:02d}"
        sample = data[(data.case == case) & (data.quantity == "dcl_chord_over_dCL_cavg")]
        ax.plot(sample.eta, sample.value, marker="o", linestyle="none", color="#1f2428",
                markersize=5, markerfacecolor="white", label="Tunnel")
        for solver, color in COLORS.items():
            curve = spans[(spans.case == case) & (spans.solver == solver)]
            ax.plot(curve.eta_mid, curve.dcl_chord_over_dCL_cavg, color=color, label=solver)
        ax.set_title(f"{sweep}° sweep" + (" · held out" if sweep == 45 else ""))
        ax.set_xlabel("Span station, y/(b/2)")
        ax.set_xlim(0., 1.)
        ax.grid(alpha=.2)
    axes[0].set_ylabel(r"$\mathrm{d}(c_l\,c)/\mathrm{d}(C_L\,c_{av})$")
    axes[0].legend(frameon=False, loc="lower left")
    fig.savefig(path, dpi=180)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--ananda-numeric-refs", type=Path, nargs=2, metavar=("RE80K", "RE100K"))
    args = parser.parse_args()
    root = args.directory
    def read(name):
        return pd.read_csv(root / f"{name}.csv")


    ananda = read("ananda-observations")
    ananda_prediction = read("ananda-predictions")
    naca = read("naca-observations")
    naca_prediction = correct_naca_pitch(read("naca-predictions"), read("naca-geometry"))
    naca_span = read("naca-span-slopes")
    references = args.ananda_numeric_refs or (
        root / "ananda-indexed-80k.csv", root.parent / "cfd" / "fx63137-ananda-holdout.csv"
    )
    if args.ananda_numeric_refs or all(path.is_file() for path in references):
        tables = pd.concat([pd.read_csv(path) for path in references], ignore_index=True)
        write_csv(root / "ananda-4deg-numeric-crosscheck.csv", list(ananda_numeric_crosscheck(ananda, tables)))
    errors, points, peaks = ananda_scores(ananda, ananda_prediction)
    naca_errors, naca_points = naca_scores(naca, naca_prediction, naca_span, read("naca-slopes"))
    write_csv(root / "ananda-errors.csv", errors)
    write_csv(root / "ananda-reference-angles.csv", points)
    write_csv(root / "ananda-peaks.csv", peaks)
    datum_columns = ["case", "solver", "alpha_deg", "status", "CL", "CD", "c_ref_m", "x_original_m",
                     "x_corrected_m", "dx_m", "Cm", "Cm_corrected"]
    naca_prediction[datum_columns].to_csv(root / "naca-pitch-datum-correction.csv", index=False)
    write_csv(root / "naca-errors.csv", naca_errors)
    write_csv(root / "naca-point-comparison.csv", naca_points)
    plot_ananda(ananda, ananda_prediction, root / "ananda-tunnel-comparison.png")
    plot_naca(naca, naca_span, root / "naca-tunnel-loading-slope.png")


if __name__ == "__main__":
    main()
