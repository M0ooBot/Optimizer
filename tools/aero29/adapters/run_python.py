"""Run P04/P06's two nonlinear adapters and save dimensional strip and case outputs."""

import argparse
import csv
import json
import os
from pathlib import Path
import time

# Set these before NumPy, SciPy, Numba or solver modules are imported.
for variable in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
                 "NUMBA_NUM_THREADS", "BLIS_NUM_THREADS"):
    os.environ[variable] = "1"

import numpy as np

from common import (B19_KEY, SPEED, b19_geometry, control_geometry,
                    isolate_centre, json_ready)
from polars import A_GRID, PolarTable
from review_metrics import DIAGNOSTIC_PEAK_WINDOW, section_coverage, with_model_assessment

CRUISE_REFERENCE = (0.3064936194080153, 1.97713686571081e-20, 0.007493010164351341)
CRUISE_COMMAND = 4.86756


def probe_points(geometry, matrix):
    if matrix == "smoke":
        yield "up", 8, 0.0, SPEED, [0.0, 4.0], (0.0, 0.0, 0.0)
        return
    if geometry.name == "control":
        for n in (16, 32, 64):
            yield "up", n, 0.0, SPEED, [0.0, 2.0, 4.0, 6.0, 8.0] if n == 32 else [4.0], (0.,)*3
        return
    if geometry.name == B19_KEY:
        neutral = [0., 2., 4., 6., 8., 10., 12., 13., 14., 15., 16., 17., 18., 19., 20.]
        for n in (16, 32, 64):
            yield "up", n, 0.0, SPEED, neutral if n == 32 else [4.0, 13.0], (0.,)*3
        yield "down", 32, 0.0, SPEED, neutral[::-1], (0.,)*3
        yield "up", 32, CRUISE_COMMAND, SPEED, neutral[:-2], (0.,)*3
        yield "up", 32, 1.0, SPEED, [0.0, 2.0, 4.0], (0.,)*3
    else:
        yield "up", 32, 0.0, SPEED, [0.0, 2.0, 4.0, 6.0, 8.0, 12.0, 16.0], (0.,)*3
    if geometry.name in {B19_KEY, "b19-full"}:
        for speed in (12.0, 16.0):
            yield "up", 32, CRUISE_COMMAND, speed, [3.39444, 5.89444, 8.39444], CRUISE_REFERENCE


def solver_jobs(backend, variant, geometry, matrix):
    for point in probe_points(geometry, matrix):
        direction, n, command, speed, *tail = point
        if variant in {"perpendicular", "unswept"} and not (
                command == 0 and direction == "up" and n in {8, 32} and speed == SPEED
                and geometry.name in {"control", B19_KEY}):
            continue
        if backend == "machupx" and variant == "linear" and direction == "down":
            continue
        yield direction, n, command, speed, *tail


def make_probe(name, variant, geometry, table, n, reference):
    if name == "vsm":
        from vsm_probe import VsmProbe

        return VsmProbe(geometry, table, n, reference, leg_direction=variant)
    from mach_probe import MachProbe

    return MachProbe(geometry, table, n, reference, mode="linear" if variant == "linear" else "nonlinear",
                     swept=variant != "unswept")


def table_utilization(geometry, table, strips):
    y, re, local_cl = (strips[k] for k in ("y", "re", "cl_section"))
    flapped = np.zeros(len(y), dtype=bool)
    if geometry.control:
        flapped = (np.abs(y) >= geometry.control[0]) & (np.abs(y) <= geometry.control[1])
    alpha = np.deg2rad(strips["alpha_section_deg"])
    confidence = table.values(y, re, alpha, flapped)[:, 3]
    rows = table.per_panel(y, re, flapped)
    peak_lo, peak_hi = np.deg2rad(DIAGNOSTIC_PEAK_WINDOW)
    mask = (A_GRID >= peak_lo) & (A_GRID <= peak_hi)
    peaks = np.argmax(rows[:, mask, 0], axis=1)
    peak_cl = rows[:, mask, 0][np.arange(len(y)), peaks]
    peak_alpha = A_GRID[mask][peaks]
    strips.update(model_cl_max=peak_cl, polar_confidence=confidence,
                  model_peak_alpha_deg=np.rad2deg(peak_alpha), model_utilization=local_cl/peak_cl)
    index = np.argmax(local_cl/peak_cl)
    result = dict(peak_utilization=local_cl[index]/peak_cl[index], peak_station_mm=abs(y[index])*1000,
                  local_re_min=np.min(re), local_re_max=np.max(re),
                  section_confidence_min=np.min(confidence))
    coverage, flags = section_coverage(re, strips["alpha_section_deg"], confidence, table.re_grid)
    result.update(coverage)
    strips.update(flags)
    if geometry.control:
        # Use the right wing and interpolate between physical control-point stations.
        ix = np.argsort(y)
        midpoint = np.mean(geometry.control)
        utilization = np.interp(midpoint, y[ix], (local_cl/peak_cl)[ix])
        result["elevon_midpoint_utilization"] = utilization
    return result


def serial_rows(strips):
    for i in np.argsort(strips["y"]):
        yield {k: v[i] if np.ndim(v) == 1 else json.dumps(v[i], default=json_ready)
               for k, v in strips.items()}


def run_matrix(args, geometries):
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    results = []
    strips_output = []
    for geometry in geometries:
        tables = {}
        for backend in args.solver:
            variants = ("rib", "perpendicular") if backend == "vsm" else ("nonlinear", "linear", "unswept")
            for variant in variants:
                for direction, n, command, speed, alphas, reference in solver_jobs(
                        backend, variant, geometry, args.matrix):
                    if command not in tables:
                        tables[command] = PolarTable(geometry, command)
                    table = tables[command]
                    init_error = None
                    try:
                        solver = make_probe(backend, variant, geometry, table, n, reference)
                    except Exception as exc:
                        init_error = exc
                    if backend == "vsm" and init_error is None:
                        reference_qc = np.column_stack([np.interp(abs(solver.y), geometry.qc[:, 1], geometry.qc[:, j])
                                                        for j in (0, 2)])
                        max_qc_diff = np.max(np.linalg.norm(solver.qc[:, [0, 2]]-reference_qc, axis=1))
                    for i, alpha in enumerate(alphas):
                        key = (f"{backend}-{variant}-{geometry.name}-n{n}-d{command:g}"
                               f"-v{speed:g}-a{alpha:g}-{direction}")
                        case = dict(id=key, solver=backend, configuration=variant, geometry=geometry.name,
                                    half_panels=n, direction=direction, alpha_deg=alpha, speed_ms=speed,
                                    density=1.1828451563, deflection_deg=command, reference=reference,
                                    section_hash=geometry.source_sha, area_m2=geometry.area,
                                    projected_planform_m2=geometry.planform, cref_m=geometry.mac,
                                    semispan_mm=500*geometry.span)
                        start = time.perf_counter()
                        try:
                            if init_error is not None:
                                raise init_error
                            if backend == "vsm":
                                case["initialization"] = "previous_gamma" if solver.gamma is not None else "zero_gamma"
                                summary, strips = solver.solve(alpha, speed)
                                summary["max_qc_error_m"] = max_qc_diff
                            else:
                                previous_attempt = direction == "down" and i > 0
                                case["initialization"] = "previous_attempt_gamma" if previous_attempt else "linear_guess"
                                summary, strips, diagnostic = solver.solve(
                                    alpha, speed, continuation=previous_attempt,
                                )
                                log = [s.strip() for s in diagnostic.splitlines()
                                       if "converged. Final error:" in s]
                                summary["nonlinear_final_residual"] = (float(log[-1].split()[-1]) if log else None)
                                qc = np.column_stack([np.interp(abs(strips["y"]), geometry.qc[:, 1],
                                                                geometry.qc[:, j]) for j in (0, 2)])
                                summary["max_qc_error_m"] = np.max(np.linalg.norm(
                                    np.c_[strips["x_qc"], strips["z_qc"]]-qc, axis=1))
                            summary.update(table_utilization(geometry, table, strips))
                            case.update(summary)
                            strips_output.extend(dict(id=key, **row) for row in serial_rows(strips))
                        except Exception as exc:
                            case.update(status="error", reason=f"{type(exc).__name__}: {exc}")
                        with_model_assessment(case)
                        if "polar_queries_clipped" in case:
                            case["solver_lookup_rows_clamped"] = case["polar_queries_clipped"]
                        case["elapsed_s"] = time.perf_counter() - start
                        results.append(case)
                        if alpha == 4.0 or case["status"] != "ok":
                            print(key, case["status"], case.get("lift_n"), case.get("reason", ""), flush=True)
    (out / "python-cases.json").write_text(json.dumps(results, indent=2, default=json_ready) + "\n")
    columns = list(dict.fromkeys(k for row in strips_output for k in row))
    with (out / "python-strips.csv").open("w", newline="") as fp:
        writer = csv.DictWriter(fp, columns)
        writer.writeheader()
        writer.writerows(strips_output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--solver", nargs="+", choices=("vsm", "machupx"), default=["vsm", "machupx"])
    parser.add_argument("--matrix", choices=("smoke", "study"), default="study")
    parser.add_argument("--isolations", action="store_true")
    parser.add_argument("--full-wing", action="store_true")
    args = parser.parse_args()
    b19 = b19_geometry(args.bundle)
    geometries = [control_geometry(), b19]
    if args.isolations:
        geometries += [isolate_centre(b19, variant) for variant in ("continuation", "planform", "profiles")]
    if args.full_wing:
        geometries.append(b19_geometry(args.bundle, finned=True))
    run_matrix(args, geometries)


if __name__ == "__main__":
    main()
