"""Reduce complete MH45 cases into screened loads, diagnostics and replay evidence."""

from __future__ import annotations

import argparse
from bisect import bisect_right
import csv
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import fmean

from .run import ANCHOR, CFD_SOURCES, PROFILE, drag_row, foam_build, load_benchmark, source_hash


WINDOW = 100
FORCE_LIMITS = {"cl": .060, "cd": .0025}
RESIDUAL_LIMIT = 1e-4
MASS_LIMIT = 1e-5
MESH_FILES = ("points", "faces", "owner", "neighbour", "boundary")
COEFFICIENTS = ("cl", "cd", "cd_pressure", "cd_viscous")


def interpolate(rows, target):
    """Interpolate on an increasing local branch with no extrapolation."""
    xs, ys = zip(*rows, strict=True)
    if any(a >= b for a, b in zip(xs, xs[1:])):
        raise ValueError("Expected strictly increasing lift coordinates")
    if target < xs[0] or target > xs[-1]:
        return None
    pivot = bisect_right(xs, target)
    if pivot == len(xs) or target == xs[pivot - 1]:
        return ys[pivot - 1]
    left = pivot - 1
    return ys[left] + (ys[pivot] - ys[left]) * (target - xs[left]) / (xs[pivot] - xs[left])


def force_window(values, previous, limit):
    mean = fmean(values)
    extent = max(values) - min(values)
    drift = fmean(values[WINDOW // 2:]) - fmean(values[:WINDOW // 2])
    return {"mean": mean, "range": extent, "second_minus_first_half": drift,
            "mean_minus_previous_window": mean - fmean(previous),
            "settling_gate_pass": max(extent, abs(drift)) <= limit / 10}


def matched_lift_diagnostic(run, observed):
    measured = [(float(drag_row(i)["observed_cl"]), float(drag_row(i)["observed_cd"]))
                for i in (5, 6, 7)]
    computed_cl = run["cl"]["mean"]
    corrected = interpolate(measured, computed_cl)
    return {
        "fixed_incidence_cl_error": computed_cl - float(observed["observed_cl"]),
        "fixed_incidence_cd_error": run["cd"]["mean"] - float(observed["observed_cd"]),
        "tunnel_cd_interpolated_at_cfd_cl": corrected,
        "cd_error_at_computed_lift": None if corrected is None else run["cd"]["mean"] - corrected,
    }


def mesh_metrics(case):
    text = (case / "log.checkMesh").read_text(encoding="ascii")
    if "Mesh OK." not in text:
        raise ValueError(f"Missing a passing checkMesh log for {case}")
    return {
        "max_aspect_ratio": float(re.search(r"Max aspect ratio = ([\d.]+)", text)[1]),
        "max_nonorthogonality_deg": float(re.search(r"Mesh non-orthogonality Max: ([\d.]+)", text)[1]),
        "max_skewness": float(re.search(r"Max skewness = ([\d.]+)", text)[1]),
        "poly_mesh_sha256": {name: hashlib.sha256((case / "constant/polyMesh" / name).read_bytes()).hexdigest()
                             for name in MESH_FILES},
    }


def row_history(base, case, setup):
    speed, rho, *_ = base.conditions(setup)
    denominator = 0.5 * rho * speed**2 * base.CHORD * base.SPAN
    for row in base.merge_rows(case, setup):
        components = row["drag_components_n"]
        coeff = {"iteration": row["iteration"], "cl": row["lift_n"] / denominator,
                 "cd": row["drag_n"] / denominator, "cd_pressure": components["pressure"] / denominator,
                 "cd_viscous": components["viscous"] / denominator,
                 "mass_imbalance": row.get("mass_imbalance")}
        if not math.isclose(coeff["cd_pressure"] + coeff["cd_viscous"], coeff["cd"], abs_tol=1e-12):
            raise ValueError(f"Drag components do not sum to total at {case}:{row['iteration']}")
        yield {**coeff, **{f"res_{field}": val for field, val in row.get("residuals", {}).items()}}


def wall_y_plus_snapshot(case, final):
    # This delayed function object writes under its first output time, not the run segment start.
    output = []
    for path in (case / "postProcessing/wallUnits").glob("*/yPlus.dat"):
        for line in path.read_text(encoding="ascii").splitlines():
            columns = line.split()
            if columns[:2] == [str(final), "section"]:
                output.append(list(map(float, columns[2:])))
    if len(output) != 1 or len(output[0]) != 3:
        raise ValueError(f"Expected one terminal section y+ sample in {case}")
    low, high, mean = output[0]
    if not all(math.isfinite(value) for value in output[0]) or not 0 <= low <= mean <= high:
        raise ValueError(f"Invalid terminal section y+ sample in {case}")
    return output[0]


def analyze(base, transition, case, restore_mesh=False):
    run = json.loads((case / "run.json").read_text())
    setup = run["setup"]
    final = setup["stopping"]["iteration_limit"]
    contour = case / "mh45-c-grid-input.dat"
    if source_hash(contour) != run["mesh_input_sha256_lf"]:
        raise ValueError(f"Mesher input digest differs from recorded data in {case}")
    base.COORDINATES[PROFILE] = contour
    if restore_mesh and not (case / "constant/polyMesh").exists():
        cells = base.make_mesh(case, run["grid"], airfoil=PROFILE)
        if cells != run["mesh_cells"]:
            raise ValueError(f"Regenerated mesh cell count differs in {case}")
    history = list(row_history(base, case, setup))
    tail = history[-WINDOW:]
    preceding = history[-2 * WINDOW:-WINDOW]
    if [row["iteration"] for row in history] != list(range(1, final + 1)):
        raise ValueError(f"Missing force iterations in {case}")
    expected = {"Uy", "Uz", "p"}
    if run["model"] == "SpalartAllmaras":
        expected.add("nuTilda")
    else:
        expected.update(("k", "omega"))
        if run["model"] == "kOmegaSSTLM":
            expected.update(("ReThetat", "gammaInt"))
    residuals = {field: max(row[f"res_{field}"] for row in tail) for field in sorted(expected)}
    mass = max(row["mass_imbalance"] for row in tail)
    balance = max(abs(row["cd"] - row["cd_pressure"] - row["cd_viscous"]) for row in tail)
    run.update(mesh_metrics(case))
    run.update(max_initial_residual_by_field=residuals, max_normalized_boundary_flux_imbalance=mass,
               residual_and_mass_gates_pass=max(residuals.values()) <= RESIDUAL_LIMIT and mass <= MASS_LIMIT,
               cd_component_closure_max_abs=balance,
               force_mean_iterations=[final - WINDOW + 1, final])
    run["wall_y_plus_min_max_mean"] = wall_y_plus_snapshot(case, final)
    run["reverse_wall_shear_x_over_chord_at_final"] = transition.shear_readback(
        case, run["grid"], final, airfoil=PROFILE)
    for key, limit in FORCE_LIMITS.items():
        run[key] = force_window([row[key] for row in tail], [row[key] for row in preceding], limit)
    run["cd_pressure"] = fmean(row["cd_pressure"] for row in tail)
    run["cd_viscous"] = fmean(row["cd_viscous"] for row in tail)
    run.update(matched_lift_diagnostic(run, run["tunnel_row"]))
    if run["model"] != "SpalartAllmaras":
        run["approach_probes_at_final"] = transition.approach_readback(case, setup["kinematic_viscosity_m2_s"], final)
    logs = sorted(case.glob("log.foamRun*"))
    log = logs[-1].read_text(encoding="ascii", errors="replace")
    run["foam_build"] = foam_build(logs[-1])
    for key in ("cfd_source_sha256_lf", "restart_cfd_source_sha256_lf"):
        if key in run and run[key] != CFD_SOURCES:
            raise ValueError(f"Mismatched solve source hashes in {case}")
    run["reduction_cfd_source_sha256_lf"] = CFD_SOURCES
    run["foam_n_procs"] = int(re.search(r"^nProcs\s+: (\d+)$", log, re.M)[1])
    run["max_lambda_iteration_warning_occurrences"] = sum(
        file.read_text(encoding="ascii", errors="replace").count("maxLambdaIter(") for file in logs)
    warning_steps = set()
    iteration = 0
    for line in log.splitlines():
        if match := re.match(r"^Time = (\d+)", line):
            iteration = int(match[1])
        if "maxLambdaIter(" in line and final - WINDOW < iteration <= final:
            warning_steps.add(iteration)
    run["final_window_iterations_with_max_lambda_warning"] = len(warning_steps)
    return run, history


def case_signature(run, *, ignore_angle=False):
    shared = ("geometry", "mesh_input_sha256_lf", "source_contour_sha256_lf", "cfd_benchmark_revision",
              "reduction_cfd_source_sha256_lf", "foam_build", "chord_m", "span_m", "farfield_radius_chord")
    setup = {key: value for key, value in run["setup"].items()
             if key != "stopping" and (not ignore_angle or key != "alpha_deg")}
    return (*(run[key] for key in shared), setup)


def assessment_signature(run):
    return (case_signature(run), run["tunnel_row"], run["force_mean_iterations"],
            run.get("restart_iteration"), run.get("relaxation"), run["model"],
            run.get("cfd_source_sha256_lf"), run.get("restart_cfd_source_sha256_lf"),
            run.get("inlet_nuTilda_to_nu"), run.get("inlet_intensity_percent"), run.get("inlet_nut_to_nu"))


def assess_grid_pair(coarse, fine):
    comparison = {}
    for coefficient, limit in FORCE_LIMITS.items():
        mesh_difference = abs(fine[coefficient]["mean"] - coarse[coefficient]["mean"])
        error = fine[f"fixed_incidence_{coefficient}_error"]
        passes = (mesh_difference <= limit / 4 and all(
            run["residual_and_mass_gates_pass"] and run[coefficient]["settling_gate_pass"]
            for run in (coarse, fine)))
        verdict = ("pass" if abs(error) <= limit else "fail") if passes else "inconclusive"
        comparison[coefficient] = {"coarse_fine_abs_difference": mesh_difference, "abs_error_limit": limit,
                                   "fine_fixed_incidence_signed_error": error, "verdict": verdict}
    return comparison


def compare(runs):
    report = {}
    condition_keys = {(run["model"], run["grid"], run["tunnel_row"]["source_sample"])
                      for run in runs.values()}
    if len(condition_keys) != len(runs):
        raise ValueError("Provide one result per model, grid and measured sample")
    for model in sorted({run["model"] for run in runs.values()}):
        anchor_runs = {run["grid"]: run for run in runs.values() if run["model"] == model
                       and int(run["tunnel_row"]["source_sample"]) == ANCHOR}
        if set(anchor_runs) == {"coarse", "fine"}:
            coarse, fine = anchor_runs["coarse"], anchor_runs["fine"]
            if assessment_signature(coarse) != assessment_signature(fine):
                raise ValueError(f"Inconsistent conditions in {model} grid comparison")
            if coarse["poly_mesh_sha256"] == fine["poly_mesh_sha256"]:
                raise ValueError(f"Identical meshes in {model} grid comparison")
            report[model] = assess_grid_pair(coarse, fine)
        elif anchor_runs:
            report[model] = {"verdict": "one grid available"}
    fine_sa = [(float(run["tunnel_row"]["alpha_deg"]), run) for run in runs.values()
               if run["grid"] == "fine" and run["model"] == "SpalartAllmaras"]
    fine_sa.sort(key=lambda item: item[0])
    if len(fine_sa) >= 2:
        first = fine_sa[0][1]
        if any(case_signature(first, ignore_angle=True) != case_signature(run, ignore_angle=True)
               or first["poly_mesh_sha256"] != run["poly_mesh_sha256"] for _, run in fine_sa[1:]):
            raise ValueError("Inconsistent setup for fine SA lift bracket")
        if any(first_angle >= last_angle for (first_angle, _), (last_angle, _) in zip(fine_sa, fine_sa[1:])):
            raise ValueError("Duplicate incidence in the lift bracket")
        target = drag_row(ANCHOR)
        cl, cd = float(target["observed_cl"]), float(target["observed_cd"])
        matched = interpolate([(run["cl"]["mean"], run["cd"]["mean"]) for _, run in fine_sa], cl)
        first_angle, first = fine_sa[0]
        last_angle, last = fine_sa[-1]
        angle_delta = last_angle - first_angle
        report["fine_sa_local_bracket"] = {
            "cfd_cd_interpolated_at_measured_cl": matched,
            "matched_cd_error": None if matched is None else matched - cd,
            "angle_deg": [first_angle, last_angle],
            "tunnel_cl_slope_per_deg": (float(last["tunnel_row"]["observed_cl"])
                                         - float(first["tunnel_row"]["observed_cl"])) / angle_delta,
            "sa_cl_slope_per_deg": (last["cl"]["mean"] - first["cl"]["mean"]) / angle_delta,
            "both_numerical_gates_pass": all(run["residual_and_mass_gates_pass"] and run["cl"]["settling_gate_pass"]
                                             and run["cd"]["settling_gate_pass"] for _, run in fine_sa),
        }
    for grid in ("coarse", "fine"):
        matched = {run["model"]: run for run in runs.values() if run["grid"] == grid
                   and int(run["tunnel_row"]["source_sample"]) == ANCHOR
                   and run["model"] in {"kOmegaSST", "kOmegaSSTLM"}}
        if len(matched) == 2:
            sst, lm = (matched[model] for model in ("kOmegaSST", "kOmegaSSTLM"))
            if (case_signature(sst) != case_signature(lm) or sst["tunnel_row"] != lm["tunnel_row"]
                    or sst["poly_mesh_sha256"] != lm["poly_mesh_sha256"]):
                raise ValueError(f"SST and SST-LM {grid} geometry or setup differs")
            inlet_keys = ("inlet_intensity_percent", "inlet_nut_to_nu", "inlet_k_m2_s2", "inlet_omega_s_inv")
            if any(sst[key] != lm[key] for key in inlet_keys):
                raise ValueError(f"SST and SST-LM {grid} inlet conditions differ")
            report[f"sst_lm_minus_sst_{grid}"] = {
                "cl": lm["cl"]["mean"] - sst["cl"]["mean"],
                "cd": lm["cd"]["mean"] - sst["cd"]["mean"],
                "cd_pressure": lm["cd_pressure"] - sst["cd_pressure"],
                "cd_viscous": lm["cd_viscous"] - sst["cd_viscous"],
                "force_windows_match": sst["force_mean_iterations"] == lm["force_mean_iterations"],
                "both_same_grid_numerical_gates_pass": all(
                    run["residual_and_mass_gates_pass"] and run["cl"]["settling_gate_pass"]
                    and run["cd"]["settling_gate_pass"] for run in (sst, lm)),
            }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cfd", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("case", type=Path, nargs="+")
    parser.add_argument("--restore-mesh", action="store_true",
                        help="Regenerate omitted polyMesh files from the archived contour and grid")
    args = parser.parse_args()
    if any(args.case.count(case) > 1 for case in args.case):
        parser.error("Provide each case once")
    base, transition = load_benchmark(args.cfd)
    args.output.mkdir(parents=True, exist_ok=True)
    results = {}
    for case in args.case:
        run, history = analyze(base, transition, case.resolve(), restore_mesh=args.restore_mesh)
        if case.name in results:
            raise ValueError(f"Duplicate case name {case.name}")
        results[case.name] = run
        fields = ["iteration", *COEFFICIENTS, "mass_imbalance", *(
            name for name in sorted({key for row in history for key in row}) if name.startswith("res_"))]
        with (args.output / f"{case.name}-history.csv").open("w", newline="", encoding="ascii") as file:
            writer = csv.DictWriter(file, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(history)
    report = {"runs": results, "comparison": compare(results)}
    (args.output / "result.json").write_text(json.dumps(report, indent=2) + "\n", encoding="ascii")


if __name__ == "__main__":
    main()
