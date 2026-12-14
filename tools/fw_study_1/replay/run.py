"""Replay the frozen bare-wing VSM cases without modifying archived code."""

from argparse import ArgumentParser
from collections import defaultdict
import gzip
from importlib import metadata
from itertools import pairwise
import json
import math
import os
from pathlib import Path
import platform
import subprocess
from time import perf_counter
from unittest.mock import patch

# These must be set before the numerical libraries load.
for variable in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
                 "NUMBA_NUM_THREADS", "BLIS_NUM_THREADS"):
    os.environ[variable] = "1"

IMPORT_START = perf_counter()
import numpy as np

from common import ALPHA_POLAR, MASS, NU, RHO, SPEED, b19_geometry, json_ready, wind_vectors
from polars import A_GRID, PolarTable
from review_metrics import with_model_assessment
from run_python import table_utilization
import run_w7
from vsm_probe import VsmProbe

IMPORT_SECONDS = perf_counter() - IMPORT_START
FACTORS = (0.9, 1.0, 1.1)
SPEEDS = (7.0, 8.0, 9.0, SPEED, 10.5, 11.5)
WEIGHT_N = MASS * 9.80665
ARCHIVE = Path("docs/studies/fw3-issue-28/adapters/vsm-w7.json.gz")


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".gz":
        with gzip.open(path, "wt", encoding="utf-8", compresslevel=6) as stream:
            json.dump(value, stream, default=json_ready, allow_nan=False, separators=(",", ":"))
    else:
        path.write_text(json.dumps(value, default=json_ready, allow_nan=False, indent=2) + "\n",
                        encoding="utf-8")


def peak_rss_bytes():
    if os.name != "nt":
        import resource

        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return rss if platform.system() == "Darwin" else rss * 1024

    import ctypes
    from ctypes import wintypes

    class ProcessMemoryCounters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD), ("page_fault_count", wintypes.DWORD),
            *[(field, ctypes.c_size_t) for field in (
                "peak_working_set", "working_set", "peak_paged_pool", "paged_pool",
                "peak_nonpaged_pool", "nonpaged_pool", "pagefile", "peak_pagefile",
            )],
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    get_memory = kernel.K32GetProcessMemoryInfo
    get_memory.argtypes = (wintypes.HANDLE, ctypes.POINTER(ProcessMemoryCounters), wintypes.DWORD)
    get_memory.restype = wintypes.BOOL
    counters = ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    if not get_memory(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return counters.peak_working_set


def environment():
    packages = ("VSM", "aerosandbox", "neuralfoil", "numpy", "scipy", "numba")
    vsm_origin = metadata.distribution("VSM").read_text("direct_url.json")
    origin = json.loads(vsm_origin) if vsm_origin else {}
    revision = origin.get("vcs_info", {}).get("commit_id")
    if revision is None and origin.get("url", "").startswith("file:"):
        from urllib.parse import urlsplit
        from urllib.request import url2pathname

        path = url2pathname(urlsplit(origin["url"]).path)
        rev_parse = subprocess.run(["git", "-C", path, "rev-parse", "HEAD"],
                                   capture_output=True, text=True, check=False)
        if rev_parse.returncode == 0:
            revision = rev_parse.stdout.strip()
    return dict(python=platform.python_version(), platform=platform.platform(),
                dependencies={package: metadata.version(package) for package in packages},
                vsm_commit=revision, workers=1, math_threads=1)


def extend_diagnostics(geometry, table, strips, summary, speed, alpha, *, weight_n=WEIGHT_N,
                       validation="unavailable_for_B19"):
    """Use the identical station and section angle for both polar diagnostics."""
    y, re = strips["y"], strips["re"]
    flapped = np.zeros(len(y), dtype=bool)
    if geometry.control is not None:
        flapped = (np.abs(y) >= geometry.control[0]) & (np.abs(y) <= geometry.control[1])
    rows = table.per_panel(y, re, flapped)
    indexes = np.arange(len(y))
    peaks = np.argmax(rows[:, :, 0], axis=1)
    strips["lookup_cl_at_final_re"] = table.values(
        y, re, np.deg2rad(strips["alpha_section_deg"]), flapped,
    )[:, 0]
    strips["lookup_cl_at_quarter_chord_angle"] = table.values(
        y, re, np.deg2rad(strips["alpha_quarter_chord_deg"]), flapped,
    )[:, 0]
    strips["lookup_cl_max"] = rows[indexes, peaks, 0]
    strips["lookup_peak_alpha_deg"] = ALPHA_POLAR[peaks]
    strips["lookup_utilization"] = strips["cl_section"] / strips["lookup_cl_max"]
    strips["lookup_peak_boundary"] = (peaks == 0) | (peaks == len(A_GRID) - 1)
    strips["section_cl_from_gamma"] = (
        2 * strips["gamma"] / (strips["speed_eff_ms"] * strips["chord_eff_m"])
    )
    strips["re_from_section_speed"] = strips["speed_eff_ms"] * strips["chord_eff_m"] / NU
    strips["re_if_freestream_geometric"] = speed * strips["chord_geom_m"] / NU
    strips["section_cl_if_freestream_geometric"] = (
        strips["section_cl_from_gamma"] * (strips["speed_eff_ms"] / speed)**2
        * strips["chord_eff_m"] / strips["chord_geom_m"]
    )
    drag_axis, lift_axis = wind_vectors(alpha)
    force = np.asarray(strips["force_body"])
    limiting = int(np.argmax(strips["model_utilization"]))
    worst = int(np.argmin(strips["polar_confidence"]))
    wider_limit = int(np.argmax(strips["lookup_utilization"]))
    summary.update(
        physical_validation=validation,
        limiting_panel=limiting, lowest_confidence_panel=worst, wider_limiting_panel=wider_limit,
        lowest_confidence_station_mm=abs(y[worst]) * 1000,
        wider_peak_station_mm=abs(y[wider_limit]) * 1000,
        wider_peak_utilization=strips["lookup_utilization"][wider_limit],
        max_re_reconstruction_error=np.max(np.abs(strips["re_from_section_speed"] - re)),
        max_final_re_cl_lookup_difference=np.max(
            np.abs(strips["lookup_cl_at_final_re"] - strips["cl_section"])
        ),
        drag_closure_n=force.sum(axis=0) @ drag_axis - summary["drag_n"],
        lift_closure_direct_n=force.sum(axis=0) @ lift_axis - summary["lift_n"],
        lateral_force_n=force[:, 1].sum(),
        max_mirror_vertical_force_error_n=np.max(np.abs(force[:, 2] - force[::-1, 2])),
        max_mirror_y_error_m=np.max(np.abs(y + y[::-1])),
    )
    if weight_n is not None:
        summary.update(weight_n=weight_n, cl_for_weight=weight_n / (0.5 * RHO * speed**2 * geometry.area))


def replay_curve(geometry, table, speed, half_panels):
    recorded = []

    def record(geo, lookup, strips):
        summary = table_utilization(geo, lookup, strips)
        recorded.append(strips)
        return summary

    # Only observe the strip records. Keep the original solve, initialization,
    # crossings and early stop in the archived implementation.
    start = perf_counter()
    with patch.object(run_w7, "table_utilization", record):
        curve = run_w7.first_crossing(geometry, table, speed, half_panels, FACTORS)
    curve["seconds"] = perf_counter() - start
    for sample, strips in zip(curve["samples"], recorded, strict=True):
        extend_diagnostics(geometry, table, strips, sample, speed, sample["alpha_deg"])
        sample["strips"] = strips
    return curve


def compare_archive(rows, archive):
    """Compare all shared numerical fields (including native failure states)."""
    max_abs = defaultdict(float)
    differences = []
    attempted = 0
    shared_fields = set()
    # The archived JSON lacked these bounds. The rest of the reductions should replay.
    added_coverage = {"status", "final_polar_screen_passes", "final_table_coverage"}

    def compare(a, b, path=()):
        if isinstance(b, dict):
            for key, value in b.items():
                if key in added_coverage or key.startswith("crossing_final_"):
                    continue
                if key not in a:
                    differences.append(dict(path=(*path, key), reason="missing_field"))
                    continue
                compare(a[key], value, (*path, key))
        elif isinstance(b, list):
            if len(a) != len(b):
                differences.append(dict(path=path, actual_length=len(a), archive_length=len(b)))
            for idx, (a_row, b_row) in enumerate(zip(a, b)):
                compare(a_row, b_row, (*path, idx))
        elif isinstance(b, (float, int)) and not isinstance(b, bool):
            field = next(str(part) for part in reversed(path) if isinstance(part, str))
            shared_fields.add(field)
            max_abs[field] = max(abs(a - b), max_abs[field])
            if not math.isclose(a, b, rel_tol=1e-7, abs_tol=1e-8):
                differences.append(dict(path=path, actual=a, archive=b))
        elif a != b:
            differences.append(dict(path=path, actual=a, archive=b))

    for new, old in zip(rows, archive, strict=True):
        for curve in new["curves"]:
            curve["crossings"] = {str(k): v for k, v in curve["crossings"].items()}
            attempted += len(curve["samples"])
        compare(new, old, (new["half_panels"],))
    return dict(attempted_states=attempted, shared_numeric_fields=sorted(shared_fields),
                comparison_rtol=1e-7, comparison_atol=1e-8, max_abs_delta=dict(max_abs),
                differences=differences, excluded_added_fields=sorted(added_coverage) + ["crossing_final_*"])


def path_run(geometry, table, speed, half_panels, angles, *, fresh=False, seed=None,
             reference=(0, 0, 0), capture_native=False, weight_n=WEIGHT_N,
             validation="unavailable_for_B19"):
    """Evaluate a declared continuation path and retain every attempt."""
    start = perf_counter()
    probe = VsmProbe(geometry, table, half_panels, reference)
    if seed is not None:
        probe.gamma = np.copy(seed)
    samples = []
    for index, alpha in enumerate(angles):
        state_start = perf_counter()
        if fresh:
            probe.gamma = None
        initialization = ("external_gamma" if index == 0 and seed is not None else
                          "previous_gamma" if probe.gamma is not None else "zero_gamma")
        summary = dict(alpha_deg=float(alpha), initialization=initialization, w7_eligible=False)
        try:
            native = []
            if capture_native:
                solve = probe.solver.solve

                def capture(*args, **kwargs):
                    result = solve(*args, **kwargs)
                    native[:] = [result]
                    return result

                with patch.object(probe.solver, "solve", capture):
                    data, strips = probe.solve(alpha, speed)
            else:
                data, strips = probe.solve(alpha, speed)
            summary.update(data)
            summary.update(table_utilization(geometry, table, strips))
            with_model_assessment(summary)
            extend_diagnostics(geometry, table, strips, summary, speed, alpha,
                               weight_n=weight_n, validation=validation)
            if "Mx" in (native[0] if native else {}):
                summary["roll_nm"] = native[0]["Mx"]
                summary["yaw_nm"] = native[0]["Mz"]
                strips["moment_body_about_reference_nm"] = np.asarray(native[0]["M_distribution"])
                summary["moment_closure_nm"] = strips["moment_body_about_reference_nm"].sum(axis=0) - [
                    native[0]["Mx"], native[0]["My"], native[0]["Mz"],
                ]
            summary["strips"] = strips
        except (ArithmeticError, RuntimeError, ValueError) as error:
            probe.gamma = None
            summary.update(status="error", solver_converged=False, final_polar_screen_passes=False,
                           physical_validation=validation, error=repr(error))
        summary["seconds"] = perf_counter() - state_start
        samples.append(summary)
    return dict(speed_ms=speed, half_panels=half_panels, samples=samples,
                seconds=perf_counter() - start, reference_m=reference)


def crossings(samples, utilization="peak_utilization", threshold=1.0):
    for low, high in pairwise(samples):
        if not low["solver_converged"] or not high["solver_converged"]:
            continue
        if not low[utilization] < threshold <= high[utilization]:
            continue
        fraction = (threshold - low[utilization]) / (high[utilization] - low[utilization])
        return dict(
            alpha_bracket_deg=[low["alpha_deg"], high["alpha_deg"]],
            alpha_deg=low["alpha_deg"] + fraction * (high["alpha_deg"] - low["alpha_deg"]),
            lift_n=low["lift_n"] + fraction * (high["lift_n"] - low["lift_n"]),
            endpoint_polar_screens=[row["final_polar_screen_passes"] for row in (low, high)],
            endpoint_table_coverage=[row["final_table_coverage"] for row in (low, high)],
            endpoint_min_confidence=[row["section_confidence_min"] for row in (low, high)],
            endpoint_station_mm=[row["peak_station_mm" if utilization == "peak_utilization"
                                          else "wider_peak_station_mm"] for row in (low, high)],
            physical_validation="unavailable_for_B19", w7_eligible=False,
        )
    return None


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["exact", "refined", "timing"])
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    start = perf_counter()
    geometry = b19_geometry(args.bundle)
    table = PolarTable(geometry)
    timing = dict(import_seconds=IMPORT_SECONDS, preparation_seconds=perf_counter() - start)
    output = args.output
    run_metadata = dict(
        **environment(), sections_sha256=geometry.source_sha, mass_kg=MASS, weight_n=WEIGHT_N,
        rho_kg_m3=RHO, nu_m2_s=NU, area_m2=geometry.area, semispan_mm=geometry.span * 500,
        mac_m=geometry.mac, geometry="bare B19 neutral and uncut",
        confidence_floor=0.50, lookup_re=table.re_grid, lookup_alpha_deg=ALPHA_POLAR[[0, -1]],
        section_normalization="0.5*rho*crossflow_speed^2*effective_chord",
    )
    if args.stage == "timing":
        timings = []
        for trial in ("cold_process", "warm_process"):
            trial_start = perf_counter()
            if trial == "warm_process":
                geometry = b19_geometry(args.bundle)
                table = PolarTable(geometry)
            prepare = timing["preparation_seconds"] if trial == "cold_process" else perf_counter() - trial_start
            curve = replay_curve(geometry, table, 7.0, 32)
            timings.append(dict(trial=trial, preparation_seconds=prepare,
                                solver_and_archive_reduction_seconds=curve["seconds"],
                                import_seconds=IMPORT_SECONDS if trial == "cold_process" else 0.0,
                                wall_seconds=perf_counter() - trial_start +
                                (prepare + IMPORT_SECONDS if trial == "cold_process" else 0.0),
                                states=len(curve["samples"]), peak_process_rss_bytes=peak_rss_bytes()))
        write_json(output / "timing.json", dict(metadata=run_metadata, data=timings))
        return
    if args.stage == "exact":
        rows = []
        for n in (32, 64):
            curves = []
            for speed in SPEEDS:
                try:
                    curve = replay_curve(geometry, table, speed, n)
                except (ArithmeticError, RuntimeError, ValueError) as error:
                    curve = dict(speed_ms=speed, half_panels=n, samples=[], crossings={},
                                 solver_status="error", error=repr(error))
                curves.append(curve)
                print(f"Exact {n} panels/half at {speed:g} m/s: {len(curve['samples'])} states",
                      flush=True)
            rows.append(dict(half_panels=n, weight_limits=run_w7.weight_crossings(curves, FACTORS),
                             curves=curves, supported_speed_ms=None, w7_eligible=False))
        with gzip.open(ARCHIVE, "rt", encoding="utf-8") as stream:
            comparison = compare_archive(rows, json.load(stream))
        write_json(output / "exact-comparison.json", comparison)
    else:
        angles = [*range(6), *[step / 20 for step in range(120, 141)]]
        rows = []
        for n in (32, 64):
            curve = path_run(geometry, table, 8.0, n, angles)
            curve["diagnostic_crossing"] = crossings(curve["samples"])
            curve["wider_crossing"] = crossings(curve["samples"], "wider_peak_utilization")
            rows.append(curve)
            print(f"Refined {n} panels/half: {curve['diagnostic_crossing']}", flush=True)
    timing.update(compute_and_prepare_seconds=perf_counter() - start, peak_rss_bytes=peak_rss_bytes())
    write_json(output / f"{args.stage}-raw.json.gz",
               dict(metadata=run_metadata, timing=timing, data=rows))


if __name__ == "__main__":
    main()
