"""Replay the additional solvers on the two frozen physical tunnel comparisons."""

import argparse
import csv
import hashlib
import json
import logging
from pathlib import Path
from subprocess import SubprocessError
from time import perf_counter

# Configure single-thread numerical libraries before loading NumPy.
from run_python import table_utilization

import numpy as np

from common import Geometry, NU, RHO, json_ready
from flow5_probe import XFOIL_REYNOLDS, prepare, run
from followup import measured_geometry, write_rows
from mach_probe import MachProbe
from polars import PolarTable
from reduce_flow5 import native_probes
from review_metrics import with_model_assessment
from vsm_probe import VsmProbe

FX_ANGLES = tuple(float(a) for a in range(-4, 21, 2))
NACA_ANGLES = (-2., 0., 2., 4., 6.)
NACA_REYNOLDS_GRID = np.geomspace(35_000, 4_500_000, 21)
SOURCES = {
    "VSM": "2.3.0/a2a91cb",
    "MachUpX": "2.7.2/9935476 + explicit-coordinate sweep fix",
    "flow5": "7.58/498394f",
}


def models(study, experiment):
    if experiment == "ananda":
        path = study/"cfd/fx63137-ananda-coordinates.csv"
        geo = measured_geometry(path)
        for re in (80000, 100000):
            yield f"Ananda-{re}", geo, re, (geo.mac/4, 0., 0.), "CHK-STD-1", path
        return

    tunnel = study/"tunnel"
    path = tunnel/"n64212.dat"
    points = np.loadtxt(path, skiprows=2)
    profile = np.concatenate((points[25::-1], points[27:]))
    with (tunnel/"naca-geometry.csv").open(newline="", encoding="utf-8") as file:
        planform = list(csv.DictReader(file))
    with (tunnel/"naca-predictions.csv").open(newline="", encoding="utf-8") as file:
        references = {row["case"]: row for row in csv.DictReader(file) if row["status"] == "ok"}
    with (tunnel/"naca-pitch-datum-correction.csv").open(newline="", encoding="utf-8") as file:
        datums = {row["case"]: float(row["x_corrected_m"]) for row in csv.DictReader(file)}
    for sweep in (0, 35, 45):
        case = f"TN2284-{sweep:02d}"
        native = references[case]
        coords = [r for r in planform if r["case"] == case]
        x, y, chord = (np.array([float(r[k]) for r in coords]) for k in ("x_le_m", "y_m", "chord_m"))
        le = np.c_[x, y, np.zeros_like(x)]
        te = le+np.c_[chord, np.zeros_like(y), np.zeros_like(y)]
        foil = profile * [1., np.cos(np.deg2rad(sweep))]
        geo = Geometry(case, le, te, chord, np.zeros_like(y),
                       np.repeat(foil[None, :, :], len(y), axis=0),
                       float(native["s_ref_m2"]), float(native["c_ref_m"]), float(native["b_ref_m"]),
                       hashlib.sha256(path.read_bytes()).hexdigest())
        yield case, geo, int(native["Re_MAC"]), (datums[case], 0., 0.), native["model"], path


def point_metadata(case, solver, config, branch, index, alpha):
    stem = f"{case}-{solver}-{config}-{branch}-{alpha:g}"
    band = "stress" if alpha > 8 else "primary_attached" if alpha >= 0 else "low_angle"
    return dict(id=stem, case=case, model_branch=branch, sweep_order=index+1,
                solver=solver, configuration=config, alpha_deg=alpha, score_band=band,
                solver_source=SOURCES[solver], CD_prediction_kind="inviscid" if config.endswith("inviscid") else "total")


class GeometryWarnings(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


def make_probe(solver, config, geo, table, ref):
    if solver != "VSM":
        return MachProbe(geo, table, 32, ref, config), []
    messages = GeometryWarnings()
    logger = logging.getLogger()
    logger.addHandler(messages)
    try:
        probe = VsmProbe(geo, table, 32, ref)
    finally:
        logger.removeHandler(messages)
    return probe, messages.messages


def python_batch(case, geo, table, speed, ref, alphas, out):
    rows, strips, batches = [], [], []
    for solver, config, direction in (
        ("VSM", "rib", "up"),
        ("VSM", "rib", "down"),
        ("MachUpX", "linear", "independent"),
        ("MachUpX", "nonlinear", "independent"),
        ("MachUpX", "nonlinear", "up"),
        ("MachUpX", "nonlinear", "down"),
    ):
        start = perf_counter()
        init_error, geometry_warnings = None, []
        try:
            probe, geometry_warnings = make_probe(solver, config, geo, table, ref)
        except (ValueError, RuntimeError) as error:
            init_error = error
        previous_success = False
        rows_in_batch = []
        schedule = reversed(alphas) if direction == "down" else alphas
        logfile = out/f"{case}-{solver}-{config}-{direction}.txt"
        with logfile.open("w", encoding="utf-8") as log:
            for warning in geometry_warnings:
                log.write(f"Geometry warning: {warning}\n")
            for index, alpha in enumerate(schedule):
                point_start = perf_counter()
                row = point_metadata(case, solver, config, direction, index, alpha)
                row["half_panels"] = 32
                try:
                    if init_error:
                        raise init_error
                    if solver == "VSM":
                        row["initialization"] = "previous_gamma" if probe.gamma is not None else "zero_gamma"
                        result, data = probe.solve(alpha, speed)
                    else:
                        seed = direction != "independent" and previous_success
                        row["initialization"] = ("previous_successful_gamma" if seed else
                                                 "linear_solution" if config == "linear" else "linear_guess")
                        result, data, diagnostic = probe.solve(alpha, speed, continuation=seed)
                        log.write(f"\n--- alpha {alpha:g} deg ---\n{diagnostic}")
                    result.update(table_utilization(geo, table, data))
                    previous_success = result["status"] == "ok"
                    row.update(result)
                    for i, station in enumerate(data["y"]):
                        strips.append(dict(id=row["id"], y_m=station, left_m=data["edge_lo"][i],
                                           right_m=data["edge_hi"][i], lift_N=data["lift_n"][i],
                                           local_re=data["re"][i], local_alpha_deg=data["alpha_section_deg"][i],
                                           confidence=data["polar_confidence"][i]))
                except (ValueError, RuntimeError, FloatingPointError, np.linalg.LinAlgError) as error:
                    row.update(status="failed", reason=str(error).splitlines()[0])
                    previous_success = False
                    log.write(f"\n--- alpha {alpha:g} deg ---\n{type(error).__name__}: {error}\n")
                row["elapsed_s"] = perf_counter()-point_start
                with_model_assessment(row)
                if geometry_warnings:
                    row["geometry_warning"] = " | ".join(geometry_warnings)
                    if row["solver_converged"]:
                        row["status"] = "diagnostic_only"
                rows_in_batch.append(row)
        elapsed = perf_counter()-start
        batches.append(dict(case=case, solver=solver, configuration=config, model_branch=direction,
                            elapsed_s=elapsed, n_requested=len(alphas),
                            failures=sum(not row["solver_converged"] for row in rows_in_batch)))
        rows.extend(rows_in_batch)
    return rows, strips, batches


def native_batch(case, geo, re, speed, ref, alphas, out, executable, existing):
    rows, strips, batches, coverage = [], [], [], []
    ananda = case.startswith("Ananda")
    modes = ("thick-xfoil", "thin-inviscid") if ananda else ("thin-inviscid", "thick-inviscid")
    for mode in modes:
        folder = ((existing/f"flow5-fx-re{re}-{mode}") if existing else out/f"flow5-{case}-{mode}")
        start = perf_counter()
        meta, data, native_strips = {}, [], []
        reason = ""
        try:
            if existing is None:
                script = prepare(geo, folder, 28, 8, [mode], mode.endswith("xfoil"), speed, ref,
                                 (alphas[0], alphas[-1], alphas[1]-alphas[0]),
                                 xfoil_reynolds=(65000,*XFOIL_REYNOLDS), all_geometry_rows=not ananda)
                meta.update(process_exit=run(executable, script), batch_elapsed_s=perf_counter()-start)
                (folder/"batch.json").write_text(json.dumps(meta))
            else:
                meta = json.loads((folder/"batch.json").read_text())
            data, native_strips, available = native_probes(folder)
            coverage.append(available)
            log = (folder/"process.log").read_text(encoding="utf-8", errors="replace")
            if "element size is incompatible with the vortex core size" in log.lower():
                reason = "flow5 rejected a rounded-tip element smaller than 50 vortex-core radii"
            elif meta["process_exit"]:
                reason = f"flow5 process exit {meta['process_exit']}"
        except (ValueError, OSError, RuntimeError, SubprocessError) as error:
            reason = f"{type(error).__name__}: {error}"
        by_alpha = {item["alpha_deg"]: item for item in data}
        batch_rows = []
        for index, alpha in enumerate(alphas):
            row = point_metadata(case, "flow5", mode, "independent", index, alpha)
            native = by_alpha.get(alpha)
            if native:
                row.update({k:value for k,value in native.items() if k not in ("id", "solver")})
                if native["status"] == "ok":
                    strips.extend(dict(id=row["id"], y_m=item["y"], left_m=item["edge_lo"],
                                       right_m=item["edge_hi"], lift_N=item["lift_n"], local_re=item["re"])
                                  for item in native_strips if item["id"] == native["id"])
            else:
                row.update(status="no_operating_point", CD_prediction_kind="unavailable",
                           drag_coverage_status="no_operating_point")
            if row["status"] != "ok":
                row["reason"] = reason or "No matching native polar and strip operating point. See native log."
            row.update(half_panels=28, chord_panels=8, initialization="independent", **meta)
            row["solver_converged"] = row["status"] == "ok"
            row["solver_status"] = row["status"]
            batch_rows.append(row)
        rows.extend(batch_rows)
        batches.append(dict(case=case, solver="flow5", configuration=mode, model_branch="independent",
                            elapsed_s=meta.get("batch_elapsed_s"), n_requested=len(alphas),
                            failures=sum(not row["solver_converged"] for row in batch_rows)))
    return rows, strips, batches, coverage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", choices=("ananda", "naca"))
    parser.add_argument("--study", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--flow5", type=Path)
    parser.add_argument("--ananda-flow5-raw", type=Path)
    args = parser.parse_args()
    if args.experiment == "naca" and args.ananda_flow5_raw:
        parser.error("Ananda raw files only support the Ananda experiment")
    if not (args.flow5 or args.ananda_flow5_raw):
        parser.error("provide --flow5 or --ananda-flow5-raw")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    alphas = FX_ANGLES if args.experiment == "ananda" else NACA_ANGLES
    all_rows, all_strips, all_batches, flow_coverage, geometry = [], [], [], [], []
    for case, geo, re, ref, model, path in models(args.study, args.experiment):
        speed = re*NU/geo.mac
        table = (PolarTable(geo, re_grid=NACA_REYNOLDS_GRID) if case.startswith("TN2284") else PolarTable(geo))
        geometry.extend(dict(case=case, model=model, x_le_m=le[0], y_m=le[1], z_le_m=le[2],
                             x_te_m=te[0], z_te_m=te[2], chord_m=chord)
                        for le, te, chord in zip(geo.le, geo.te, geo.chord, strict=True))
        py_rows, py_strips, py_batches = python_batch(case, geo, table, speed, ref, alphas, out)
        rows, strips, batches, coverage = native_batch(case, geo, re, speed, ref, alphas, out,
                                                      args.flow5, args.ananda_flow5_raw)
        for row in [*py_rows, *rows]:
            row.update(model=model, Re_MAC=re, reynolds=re, speed_ms=speed, moment_ref_x_m=ref[0],
                       density_kg_m3=RHO, kinematic_viscosity_m2_s=NU, area_m2=geo.area,
                       cref_m=geo.mac, bref_m=geo.b_ref, projected_span_m=geo.span,
                       airfoil_path=path.as_posix(), airfoil_sha256=geo.source_sha, comparison="retrospective")
            if row["solver"] != "flow5":
                row.update(nf_re_min=table.re_grid[0], nf_re_max=table.re_grid[-1])
            row["CL"], row["CD"], row["Cm"] = (row.pop(k, None) for k in ("cl", "cd", "cm"))
        all_rows.extend([*py_rows, *rows])
        all_strips.extend([*py_strips, *strips])
        all_batches.extend([*py_batches, *batches])
        flow_coverage.extend(coverage)
        print(case, len(py_rows)+len(rows), "attempts complete", flush=True)
    for name, rows in (("predictions", all_rows), ("strips", all_strips),
                       ("batches", all_batches), ("geometry", geometry)):
        if rows:
            write_rows(out/f"{args.experiment}-{name}.csv", rows)
    (out/f"{args.experiment}-flow5-xfoil.json").write_text(json.dumps(flow_coverage, default=json_ready, indent=2)+"\n")


if __name__ == "__main__":
    main()
