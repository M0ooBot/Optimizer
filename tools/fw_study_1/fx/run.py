"""Replay pinned VSM on the frozen FX 63-137 sweeps and apply Study 1 scoring."""

from time import perf_counter

STARTED = perf_counter()

import argparse
import gzip
import hashlib
from importlib.metadata import distribution, version
import json
import os
from pathlib import Path
import platform
import sys

THREADS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMBA_NUM_THREADS",
           "BLIS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS")
for variable in THREADS:
    os.environ[variable] = "1"
os.environ.setdefault("MPLBACKEND", "Agg")

ROOT = Path(__file__).resolve().parents[3]
STUDY = ROOT / "docs/studies/fw3-issue-28"
sys.path.insert(0, str(ROOT / "tools/aero29/adapters"))

from followup import measured_geometry, write_rows
from common import NU, RHO, json_ready
from polars import PolarTable
from review_metrics import with_model_assessment
from run_python import table_utilization
from vsm_probe import VsmProbe

from tools.aero29.companion import score
from tools.aero29.baseline.freeze import sha256

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

IMPORT_SECONDS = perf_counter() - STARTED

FX_PROFILE = STUDY / "cfd/fx63137-ananda-coordinates.csv"
MEASUREMENTS = STUDY / "tunnel/ananda-observations.csv"
NATIVE = STUDY / "companion/native-fx.csv"
ARCHIVED_VSM = STUDY / "adapters/sweeps/ananda-predictions.csv"


def memory_peak_mib():
    """Read process high-water working set, including native allocations."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in
                ("peak_rss", "rss", "quota_peak_paged", "quota_paged",
                 "quota_peak_nonpaged", "quota_nonpaged", "pagefile", "peak_pagefile")
            ]

        read = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
        read.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        read.restype = wintypes.BOOL
        current = ctypes.WinDLL("kernel32", use_last_error=True).GetCurrentProcess
        current.restype = wintypes.HANDLE
        counts = Counters()
        counts.cb = ctypes.sizeof(counts)
        if not read(current(), ctypes.byref(counts), counts.cb):
            raise ctypes.WinError(ctypes.get_last_error())
        return counts.peak_rss / 2**20

    import resource
    size = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return size / (2**20 if sys.platform == "darwin" else 1024)


def replay(geometry, table, raw_file, configuration="rib"):
    rows, batches = [], []
    reference = (geometry.mac / 4, 0, 0)
    with gzip.open(raw_file, "wt", encoding="utf-8", compresslevel=5) as raw:
        for re in score.REYNOLDS:
            speed = re * NU / geometry.mac
            for branch in score.BRANCHES:
                started = perf_counter()
                probe = VsmProbe(geometry, table, 32, reference)
                setup_s = perf_counter() - started
                angles = score.ANGLES if branch == "up" else score.ANGLES[::-1]
                for order, alpha in enumerate(angles, start=1):
                    point = perf_counter()
                    row = {
                        "case": f"Ananda-{re}", "model": "CHK-STD-1", "solver": "VSM",
                        "configuration": configuration, "model_branch": branch, "reynolds": re,
                        "sweep_order": order, "alpha_deg": alpha, "speed_ms": speed,
                        "half_panels": 32, "initialization": "zero_gamma" if probe.gamma is None else "previous_gamma",
                        "CD_prediction_kind": "total", "density_kg_m3": RHO,
                        "kinematic_viscosity_m2_s": NU, "area_m2": geometry.area,
                        "cref_m": geometry.mac, "bref_m": geometry.b_ref, "moment_ref_x_m": reference[0],
                        "airfoil_sha256": geometry.source_sha, "nf_re_min": table.re_grid[0],
                        "nf_re_max": table.re_grid[-1], "physical_reference": "retrospective FX benchmark",
                    }
                    strips = {}
                    try:
                        result, strips = probe.solve(alpha, speed)
                        result.update(table_utilization(geometry, table, strips))
                        row.update(result)
                    except (ValueError, RuntimeError, FloatingPointError, np.linalg.LinAlgError) as error:
                        row.update(status="failed", reason=f"{type(error).__name__}: {error}")
                        probe.gamma = None
                    for target, original in zip(("CL", "CD", "Cm"), ("cl", "cd", "cm"), strict=True):
                        row[target] = row.pop(original, None)
                    with_model_assessment(row)
                    row["elapsed_s"] = perf_counter() - point
                    raw.write(json.dumps({"case": row, "strips": strips}, default=json_ready) + "\n")
                    rows.append(row)
                batch_rows = rows[-len(angles):]
                batches.append(dict(reynolds=re, branch=branch, attempted=len(angles),
                                    converged=sum(row["solver_converged"] for row in batch_rows),
                                    screened=sum(row["final_polar_screen_passes"] for row in batch_rows),
                                    probe_setup_s=setup_s, points_s=sum(row["elapsed_s"] for row in batch_rows),
                                    wall_s=perf_counter() - started, process_peak_mib=memory_peak_mib()))
    return rows, batches


def sampled_peak(values):
    """Bound the sampled maximum only with unique maximum and lower immediate neighbors."""
    sampled = values.dropna()
    answer = dict(peak_alpha_deg=None, peak_CL=None, peak_status="no supported samples", flank_step_deg=None)
    if sampled.empty:
        return answer
    alpha, top = sampled.idxmax(), sampled.max()
    answer.update(peak_alpha_deg=alpha, peak_CL=top)
    index = values.index.get_loc(alpha)
    if np.isclose(sampled, top, atol=1e-10, rtol=0).sum() > 1:
        answer["peak_status"] = "tied maximum"
    elif index == 0 or index == len(values) - 1:
        answer["peak_status"] = "endpoint maximum"
    elif np.any(~np.isfinite(values.iloc[[index - 1, index + 1]])):
        answer["peak_status"] = "unsupported adjacent flank"
    elif np.all(values.iloc[[index - 1, index + 1]] < top):
        answer.update(peak_status="bounded", flank_step_deg=values.index[index + 1] - alpha)
    else:
        answer["peak_status"] = "non-lower adjacent flank"
    return answer


def peak_comparisons(data, predictions):
    results = []
    for re in score.REYNOLDS:
        for branch in score.BRANCHES:
            grid_angles = [angle for angle in score.ANGLES if angle >= 0]
            measured = score.reference_curve(data, re, branch).reindex(grid_angles).CL
            reference = sampled_peak(measured)
            for (solver, configuration), model in predictions.groupby(["solver", "configuration"], sort=False):
                grid, source_branch = score.branch_grid(model, re, branch)
                grid = grid.loc[grid_angles]
                valid = [score.scoreable(row, "CL") == "valid" for _, row in grid.iterrows()]
                predicted = sampled_peak(grid.CL.where(valid))
                row = dict(reynolds=re, reference_branch=branch, model_branch=source_branch, solver=solver,
                           configuration=configuration, attempted=len(grid), supported=sum(valid),
                           **{f"tunnel_{k}": v for k, v in reference.items()},
                           **{f"model_{k}": v for k, v in predicted.items()})
                if reference["peak_status"] == predicted["peak_status"] == "bounded":
                    da = predicted["peak_alpha_deg"] - reference["peak_alpha_deg"]
                    dcl = (predicted["peak_CL"] - reference["peak_CL"]) / reference["peak_CL"]
                    row.update(angle_error_deg=da, relative_CL_error=dcl,
                               within_both_sampled_targets=abs(da) <= 2 and abs(dcl) <= 0.1)
                results.append(row)
    return pd.DataFrame(results)


def moment_slopes(points):
    attached = points[points.phase.eq("attached") & points.comparison.eq("fixed alpha")]
    results = []
    for (re, branch), group in attached.groupby(["reynolds", "reference_branch"], sort=False):
        by_model = {}
        for (solver, config), rows in group.groupby(["solver", "configuration"], sort=False):
            by_model[(solver, config)] = rows.pivot(index="alpha_deg", columns="quantity",
                                                    values=["prediction", "observed"]).dropna()
        common = sorted(set.intersection(*(set(table.index) for table in by_model.values())))
        for (solver, config), table in by_model.items():
            fit = table.loc[common]
            row = dict(reynolds=re, reference_branch=branch, solver=solver, configuration=config,
                       available_attached=len(table), common_points=len(common),
                       angles_deg=",".join(str(a) for a in common))
            if len(fit) >= 2 and all(np.ptp(fit[column, "CL"]) > 0 for column in ("observed", "prediction")):
                observed = fit["observed"]
                predicted = fit["prediction"]
                angle_ref = np.polyfit(fit.index, observed.Cm, 1)[0]
                angle_fit = np.polyfit(fit.index, predicted.Cm, 1)[0]
                lift_ref = np.polyfit(observed.CL, observed.Cm, 1)[0]
                lift_fit = np.polyfit(predicted.CL, predicted.Cm, 1)[0]
                row.update(observed_dCm_dalpha_per_deg=angle_ref, model_dCm_dalpha_per_deg=angle_fit,
                           observed_dCm_dCL=lift_ref, model_dCm_dCL=lift_fit,
                           angle_sign_error=np.sign(angle_fit) != np.sign(angle_ref),
                           lift_sign_error=np.sign(lift_fit) != np.sign(lift_ref))
            results.append(row)
    return pd.DataFrame(results)


def plot(data, predictions, output):
    figure, axes = plt.subplots(2, 3, figsize=(12.2, 7.2), layout="constrained")
    colors = {"VSM": "#13688d", "LL": "#b95427", "AVL": "#754f97"}
    for re, axs in zip(score.REYNOLDS, axes, strict=True):
        for quantity, axis in zip(("CL", "Cm", "CD"), axs, strict=True):
            for branch, marker in (("up", "o"), ("down", "v")):
                observed = score.reference_curve(data, re, branch)
                if quantity == "CD":
                    observed = observed.loc[list(score.ATTACHED)]
                x = observed.CL if quantity == "CD" else observed.index
                axis.plot(x, observed[quantity], marker, mfc="none", ms=4, c="#252525", label=f"Tunnel {branch}")
            for (solver, _), model in predictions.groupby(["solver", "configuration"], sort=False):
                for branch in ("up", "down") if solver == "VSM" else ("up",):
                    grid, _ = score.branch_grid(model, re, branch)
                    if quantity == "CD":
                        grid = grid.loc[list(score.DRAG_ANGLES)]
                    support = np.array([score.scoreable(row, quantity) == "valid" and
                                        (quantity != "CD" or score.scoreable(row, "CL") == "valid")
                                        for _, row in grid.iterrows()])
                    x = grid.CL if quantity == "CD" else grid.index
                    name = f"VSM {branch}" if solver == "VSM" else solver
                    if any(support):
                        axis.plot(x, grid[quantity].where(support), "-." if branch == "down" else "-",
                                  color=colors[solver], label=name)
                    if solver == "VSM" and quantity != "CD":
                        axis.plot(x, grid[quantity].where(~support), "x", color=colors[solver], alpha=0.35,
                                  ms=4, label="VSM screened out" if branch == "up" else None)
            if quantity != "CD":
                axis.axvspan(9, 20.25, color="#999999", alpha=0.09)
            axis.set(title=f"Re {re:,}", ylabel=quantity,
                     xlabel="Lift coefficient" if quantity == "CD" else "Incidence (deg)")
            axis.grid(alpha=0.24)
    axes[0, 0].legend(ncol=2, fontsize=8, frameon=False)
    figure.savefig(output, dpi=160, metadata={"Title": "Frozen FX 63-137 wing replay"})
    plt.close(figure)


def compare_replay(out):
    archived = pd.read_csv(ARCHIVED_VSM).query("solver == 'VSM' and configuration == 'rib'")
    values = ["CL", "CD", "Cm", "section_confidence_min"]
    key = ["reynolds", "model_branch", "alpha_deg"]
    replayed = pd.read_csv(out / "vsm-cold.csv")
    warm = pd.read_csv(out / "vsm-warm.csv")
    for name, reference in (("archive", archived), ("warm", warm)):
        check = replayed.merge(reference[key + values + ["status"]], on=key,
                               validate="one_to_one", suffixes=("", "_reference"))
        if len(check) != len(replayed):
            raise ValueError(f"Missing {name} replay state")
        errors = {field: check[field] - check[f"{field}_reference"] for field in values}
        check[key + ["status", "status_reference"]].assign(**errors).to_csv(out / f"replay-vs-{name}.csv", index=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)

    prep = perf_counter()
    geometry = measured_geometry(FX_PROFILE)
    geometry_s = perf_counter() - prep
    timings = {}
    for label in ("cold", "warm"):
        start = perf_counter()
        table = PolarTable(geometry)
        prepare_s = perf_counter() - start
        predictions, batches = replay(geometry, table, out / f"vsm-{label}-raw.jsonl.gz")
        write_rows(out / f"vsm-{label}.csv", predictions)
        timings[label] = dict(polar_preparation_s=prepare_s, wall_s=perf_counter() - start,
                              process_peak_mib=memory_peak_mib(), batches=batches)
        print(f"{label}: {len(predictions)} states in {timings[label]['wall_s']:.1f}s", flush=True)

    reduce_start = perf_counter()
    data = pd.read_csv(MEASUREMENTS)
    predictions = score.read_predictions([NATIVE, out / "vsm-cold.csv"])
    points, _ = score.points_and_peaks(data, predictions)
    scores, paired = score.summarize(points)
    scores["complete_condition"] = scores.attempted.eq(scores.valid)
    scores["attached_CL_target_met"] = pd.Series(pd.NA, index=scores.index, dtype="boolean")
    target = scores.phase.eq("attached") & scores.comparison.eq("fixed alpha") & scores.quantity.eq("CL")
    scores.loc[target & scores.complete_condition, "attached_CL_target_met"] = scores.MAE.le(0.05)
    headline, relative_drag = score.attached_overview(points)
    for name, table in (("points", points), ("scores", scores), ("paired", paired), ("peaks", peak_comparisons(data, predictions)),
                        ("moment-slopes", moment_slopes(points)), ("attached", headline), ("drag-paired-with-ll", relative_drag)):
        table.to_csv(out / f"fx-{name}.csv", index=False)
    compare_replay(out)
    plot(data, predictions, out / "fx-replay.png")

    meta = dict(platform=platform.platform(), python=sys.version, workers=1, threads=dict.fromkeys(THREADS, "1"),
                versions={name: version(name) for name in ("VSM", "neuralfoil", "aerosandbox", "numpy", "numba", "scipy",
                                                            "pandas", "matplotlib")},
                vsm_origin=json.loads(distribution("VSM").read_text("direct_url.json") or "{}"),
                input_hashes={str(path.relative_to(ROOT)): sha256(path) for path in (FX_PROFILE, MEASUREMENTS, NATIVE, ARCHIVED_VSM)},
                script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), import_s=IMPORT_SECONDS,
                frozen_geometry_preparation_s=geometry_s, timings=timings,
                cold_end_to_end_through_first_write_s=IMPORT_SECONDS + geometry_s + timings["cold"]["wall_s"],
                reduction_and_plot_s=perf_counter() - reduce_start, total_python_wall_s=perf_counter() - STARTED,
                timing_scope="Cold is first pass of process with installed disk cache. Warm repeats table build and solver work in the same process.",
                archived_native_timing="docs/studies/fw3-issue-28/companion/native-fx-timing.csv")
    (out / "timing.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
