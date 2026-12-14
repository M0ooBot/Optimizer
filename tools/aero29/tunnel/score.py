"""Score physical tunnel measurements on shared attached-flow ranges."""

import argparse
from pathlib import Path

from .predict import write_csv

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


COLORS = {"LL": "#a13d27", "AVL": "#2c6590"}
BRANCHES = ("up", "down")


def error_record(case, solver, quantity, errors, branch="", weights=None):
    errors = np.asarray(errors)
    return dict(case=case, solver=solver, quantity=quantity, branch=branch, n=len(errors),
                bias=float(np.average(errors, weights=weights)), MAE=float(np.average(abs(errors), weights=weights)),
                worst_abs=float(abs(errors).max()))


def branch_data(data, reynolds, quantity, branch):
    preferred = {("CL", 80000): "5a", ("CL", 100000): "5b", ("CD", 80000): "6", ("CD", 100000): "6",
                 ("Cm", 80000): "9b", ("Cm", 100000): "7a"}
    sample = data[(data.Re_MAC == reynolds) & (data.quantity == quantity) & (data.branch == branch)
                  & (data.figure == preferred[quantity, reynolds])]
    return sample.sort_values("alpha_deg")


def ananda_scores(data, prediction):
    score, points, peak = [], [], []
    for (case, reynolds, solver), predicted in prediction.groupby(["case", "Re_MAC", "solver"], sort=False):
        predicted = predicted[predicted.status == "ok"].sort_values("alpha_deg")
        if predicted.empty:
            continue
        for branch in BRANCHES:
            lift = branch_data(data, reynolds, "CL", branch)
            drag = branch_data(data, reynolds, "CD", branch)
            pitching = branch_data(data, reynolds, "Cm", branch)
            for quantity, sample in (("CL", lift), ("Cm", pitching)):
                attached = sample[sample.alpha_deg.between(0., 8.)]
                values_model = np.interp(attached.alpha_deg, predicted.alpha_deg, predicted[quantity])
                error = values_model - attached.value
                score.append(error_record(case, solver, quantity + " at matched alpha", error, branch))
            if solver == "LL":
                # Compute measured CL at each measured drag alpha and compare at
                # matched CL, restricted to the common monotonic attached range.
                attached = drag[drag.alpha_deg.between(0., 8.)].copy()
                matched = np.interp(attached.alpha_deg, lift.alpha_deg, lift.value)
                monotonic = predicted[predicted.alpha_deg.between(-2., 8.)]
                if np.any(np.diff(monotonic.CL) <= 0) or np.any(np.diff(matched) <= 0):
                    raise ValueError("Matched-lift comparison requires strictly monotonic ranges")
                common = (matched >= monotonic.CL.min()) & (matched <= monotonic.CL.max())
                values_model = np.interp(matched[common], monotonic.CL, monotonic.CD)
                score.append(error_record(case, solver, "CD at matched CL", values_model - attached.value[common], branch))
            for angle in (0., 4., 8.):
                values = {"case": case, "solver": solver, "branch": branch, "alpha_deg": angle}
                for quantity, sample in (("CL", lift), ("CD", drag), ("Cm", pitching)):
                    values[quantity + "_tunnel"] = np.interp(angle, sample.alpha_deg, sample.value)
                    values[quantity + "_solver"] = float(np.interp(angle, predicted.alpha_deg, predicted[quantity]))
                values["CD_solver_kind"] = "full native LL" if solver == "LL" else "inviscid AVL"
                points.append(values)
            top = lift.loc[lift.value.idxmax()]
            peak.append(dict(case=case, solver="tunnel", branch=branch, alpha_deg=top.alpha_deg, CL=top.value))
        top = predicted.loc[predicted.CL.idxmax()]
        peak.append(dict(case=case, solver=solver, branch="single", alpha_deg=top.alpha_deg, CL=top.CL,
                         endpoint=top.alpha_deg == predicted.alpha_deg.max()))
    unique_peaks = {(row["case"], row["solver"], row["branch"]): row for row in peak}
    return score, points, list(unique_peaks.values())


def naca_scores(data, prediction, span_prediction, frozen_slopes):
    score, checks = [], []
    for (case, solver), predicted in prediction.groupby(["case", "solver"], sort=False):
        predicted = predicted[predicted.status == "ok"].sort_values("alpha_deg")
        if predicted.empty:
            continue
        experiment = data[data.case == case]
        span = span_prediction[(span_prediction.case == case) & (span_prediction.solver == solver)]
        p0 = predicted[predicted.alpha_deg.between(-2., 2.)]
        near_zero_lift = predicted.iloc[np.argsort(np.abs(predicted.CL))[:3]]
        cl_slope = float(np.polyfit(p0.alpha_deg, p0.CL, 1)[0])
        cm_slope = float(np.polyfit(near_zero_lift.CL, near_zero_lift.Cm, 1)[0])
        frozen = frozen_slopes[(frozen_slopes.case == case) & (frozen_slopes.solver == solver)].iloc[0]
        for quantity, local in (("dCL_dalpha_per_deg", cl_slope), ("dCm_dCL", cm_slope)):
            observed = experiment[experiment.quantity == quantity].value.item()
            value = float(frozen[quantity])
            checks.append(dict(case=case, solver=solver, quantity=quantity, measurement=observed,
                               prediction=value, error=value-observed, local_sensitivity=local))
        stations = experiment[experiment.quantity == "dcl_chord_over_dCL_cavg"].sort_values("eta")
        eta = stations.eta.to_numpy()
        interp = np.interp(eta, span.eta_mid, span.dcl_chord_over_dCL_cavg)
        # Trapezoidal weights integrate over only the observed extent.
        edges = np.r_[eta[0], .5 * (eta[:-1] + eta[1:]), eta[-1]]
        score.append(error_record(case, solver, "span-load slope", interp - stations.value, weights=np.diff(edges)))
        for x, observed, fit in zip(eta, stations.value, interp, strict=True):
            checks.append(dict(case=case, solver=solver, quantity="span-load slope", eta=x,
                               measurement=observed, prediction=fit, error=fit-observed))
        moment = experiment[experiment.quantity == "Cm"].sort_values("CL")
        turns = np.flatnonzero(np.diff(predicted.CL) <= 0)
        attached = predicted.iloc[:turns[0] + 1] if turns.size else predicted
        moment = moment[moment.CL.between(attached.CL.min(), attached.CL.max())]
        interp = np.interp(moment.CL, attached.CL, attached.Cm)
        score.append(error_record(case, solver, "Cm at matched CL (native coverage)", interp - moment.value))
        for cl, observed, fit in zip(moment.CL, moment.value, interp, strict=True):
            checks.append(dict(case=case, solver=solver, quantity="Cm at matched CL", CL=cl,
                               measurement=observed, prediction=fit, error=fit-observed))
    moments = pd.DataFrame(checks).dropna(subset=["CL"])
    for case, group in moments.groupby("case", sort=False):
        common = group.groupby("CL").solver.transform("nunique") == 2
        for solver, rows in group[common].groupby("solver", sort=False):
            score.append(error_record(case, solver, "Cm at matched CL (shared coverage)", rows.error))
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
                ax.plot(curve.alpha_deg, curve[quantity], color=color, label=solver)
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
    args = parser.parse_args()
    root = args.directory
    def read(name):
        return pd.read_csv(root / f"{name}.csv")


    ananda = read("ananda-observations")
    ananda_prediction = read("ananda-predictions")
    naca = read("naca-observations")
    naca_prediction = read("naca-predictions")
    naca_span = read("naca-span-slopes")
    errors, points, peaks = ananda_scores(ananda, ananda_prediction)
    naca_errors, naca_points = naca_scores(naca, naca_prediction, naca_span, read("naca-slopes"))
    write_csv(root / "ananda-errors.csv", errors)
    write_csv(root / "ananda-reference-angles.csv", points)
    write_csv(root / "ananda-peaks.csv", peaks)
    write_csv(root / "naca-errors.csv", naca_errors)
    write_csv(root / "naca-point-comparison.csv", naca_points)
    plot_ananda(ananda, ananda_prediction, root / "ananda-tunnel-comparison.png")
    plot_naca(naca, naca_span, root / "naca-tunnel-loading-slope.png")


if __name__ == "__main__":
    main()

