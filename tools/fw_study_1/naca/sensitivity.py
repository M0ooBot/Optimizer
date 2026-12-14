"""Test TN 2284 geometry variants at fixed legacy lift, loading and pitch conditions."""

import argparse
import csv
from importlib.metadata import version
from pathlib import Path
import subprocess
from time import perf_counter

import psutil

from .audit import FT, MATCH, TUNNEL, asb, cuts, nominal_foil, np, reconstructed, rotate, streamwise_foil, unrotated_polygon
from tools.aero29.baseline.freeze import _archive, sha256, write_json
from tools.aero29.baseline.solvers import bin_force, run_avl, run_ll, write_strips
from tools.aero29.sections.benchmark import write_csv
from tools.aero29.tunnel.predict import STANDARD_ATMOSPHERE, naca_wing

ANGLES = (-2, 0, 2, 4, 6)
EXTRACTION = {"dCL_dalpha_per_deg": .0005, "dCm_dCL": .004, "span-load slope": .015, "Cm at matched CL": .006}


def geometries(sweep):
    baseline, reynolds, corrected, legacy, _ = naca_wing(sweep)
    _, _, blind, _, _ = naca_wing(sweep, frozen_datum=True)
    original, outline, unfilled, tip, root = reconstructed(sweep)
    nominal = nominal_foil()
    legacy_foil = nominal * [1., np.cos(np.deg2rad(sweep))]
    tip_only = legacy.copy()
    yi = legacy[:, 1]
    join = yi[1]
    target = join+(yi[2:]-join)*(tip*FT*(1.-5e-4)-join)/(yi[-1]-join)
    samples = cuts(outline, target/FT, root)*FT
    tip_only[2:, :] = np.column_stack((samples[:, 1], samples[:, 0], samples[:, 2]-samples[:, 1]))
    region_tip = float(np.max(unrotated_polygon(original)[:, 1]))
    yield "corrected-baseline", baseline, corrected, reynolds
    yield "blind-datum-only", baseline, blind, reynolds
    variants = [("tip-only", tip_only, False), ("oblique-only", legacy, True), ("tip-and-oblique", tip_only, True)]
    if sweep:
        # Place an otherwise collinear node at the true seam so a root chord
        # change cannot smear the triangle all the way to the original first rib.
        edge = rotate(np.array([[-.25*original.root, 0.]]), .13*original.root, sweep)[0]
        seam = float(edge[1]*FT)
        root_grid = legacy.copy()
        root_grid[1] = [np.interp(seam, yi, legacy[:, 0]), seam, np.interp(seam, yi, legacy[:, 2])]
        absent = root_grid.copy()
        new_root = cuts(unfilled, [0.], root)[0]*FT
        absent[0] = [new_root[1], 0., new_root[2]-new_root[1]]
        variants += [("filler-grid-control", root_grid, False), ("filler-omitted", absent, False)]
    for name, rows, oblique in variants:
        stations = []
        for x, y, chord in rows:
            shape = streamwise_foil(original, sweep, y, nominal, region_tip) if oblique else None
            stations.append(asb.WingXSec(xyz_le=[x, y, 0.], chord=chord,
                                         airfoil=asb.Airfoil("NACA64 streamwise",
                                                            coordinates=shape if shape is not None else legacy_foil)))
        plane = asb.Airplane(name=baseline.name, wings=[asb.Wing(name=baseline.name, symmetric=True, xsecs=stations)],
                             s_ref=baseline.s_ref, c_ref=baseline.c_ref, b_ref=baseline.b_ref)
        yield name, plane, corrected, reynolds


def build_points(runs, plane, speed, observations):
    n = len(runs)
    if n != len(ANGLES):
        return [None]*len(observations), None
    cl = np.array([run.summary["CL"] for run in runs])
    cm = np.array([run.summary["Cm"] for run in runs])
    x = np.asarray(ANGLES)
    lift_slope = float(np.polyfit(x, cl, 1)[0])
    moment_slope = float(np.polyfit(cl, cm, 1)[0])
    q = .5 * STANDARD_ATMOSPHERE.rho * speed**2
    edges = np.linspace(0., plane.b_ref/2, 51)
    centers = (edges[:-1]+edges[1:])/plane.b_ref
    width = np.diff(edges)
    residuals, distributed = [], []
    for run in runs:
        strip = run.strips
        loads = strip["lift_N"]
        residuals.append(abs(float(np.sum(loads))-run.summary["lift_N"]))
        force = bin_force(strip["left_m"], strip["right_m"], loads, edges)
        coverage = bin_force(strip["left_m"], strip["right_m"], strip["right_m"]-strip["left_m"], edges)
        density = force / (width*q*(plane.s_ref/plane.b_ref))
        distributed.append(np.where(np.isclose(coverage, width, rtol=1e-6, atol=1e-8), density, np.nan))
    cover = np.isfinite(distributed).all(axis=0)
    span = np.full(len(centers), np.nan)
    closure = max(residuals)
    if closure <= .002 and cover.any():
        span[cover] = np.polyfit(cl, np.asarray(distributed)[:, cover], 1)[0]

    predictions = []
    for row in observations:
        quantity = row["quantity"]
        val = None
        if quantity == "dCL_dalpha_per_deg":
            val = lift_slope
        elif quantity == "dCm_dCL":
            val = moment_slope
        elif quantity == "span-load slope":
            result = np.interp(float(row["eta"]), centers, span, left=np.nan, right=np.nan)
            val = float(result) if np.isfinite(result) else None
        elif quantity == "Cm at matched CL" and np.all(np.diff(cl) > 0.):
            result = np.interp(float(row["CL"]), cl, cm, left=np.nan, right=np.nan)
            val = float(result) if np.isfinite(result) else None
        predictions.append(val)
    return predictions, closure


def compare(points):
    lookup = {(r["case"], r["solver"], r["variant"], r["quantity"], r["eta"], r["CL"]): r["prediction"]
              for r in points}
    for row in points:
        case, solver, variant, quantity, eta, cl = (row[k] for k in ("case", "solver", "variant", "quantity", "eta", "CL"))
        def predicted(name):
            return lookup.get((case, solver, name, quantity, eta, cl))
        baseline, blind = predicted("corrected-baseline"), predicted("blind-datum-only")
        same_mesh = predicted("filler-grid-control") if variant == "filler-omitted" else baseline
        prediction = row["prediction"]
        row.update(baseline_error=baseline-row["measurement"] if baseline is not None else None,
                   blind_error=blind-row["measurement"] if blind is not None else None,
                   datum_only_delta=baseline-blind if None not in (baseline, blind) else None,
                   signed_variant_change=prediction-same_mesh if None not in (prediction, same_mesh) else None,
                   residual=prediction-row["measurement"] if prediction is not None else None)
    return points


def archived_points():
    path = TUNNEL / "naca-point-comparison.csv"
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def run(avl, out):
    start = perf_counter()
    out.mkdir(parents=True, exist_ok=False)
    raw = out / "raw"
    attempts, totals, points = [], [], []
    old_data = archived_points()
    for sweep, match in MATCH.items():
        for variant, plane, datum, reynolds in geometries(sweep):
            if reynolds != match.reynolds:
                raise ValueError("Reynolds basis changed")
            speed = reynolds*STANDARD_ATMOSPHERE.mu/(STANDARD_ATMOSPHERE.rho*plane.c_ref)
            for solver in ("AVL", "LL"):
                model_start = perf_counter()
                target = raw / plane.name / variant / solver
                details = None
                runs = []
                if solver == "AVL":
                    try:
                        runs = run_avl(None, plane, STANDARD_ATMOSPHERE, speed, ANGLES, 0., datum, avl, target,
                                       chordwise=12, spanwise=96)
                    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as error:
                        details = str(error)
                else:
                    target.mkdir(parents=True)
                    for angle in ANGLES:
                        try:
                            result = run_ll(plane, STANDARD_ATMOSPHERE, speed, angle, 0., datum, spanwise=16)
                            runs.append(result)
                        except (ValueError, RuntimeError, OSError) as error:
                            refused = f"{angle}°: {error}"
                            details = f"{details or ''} {refused}".strip()
                for run in runs:
                    write_strips(target / f"strips-{run.summary['alpha_deg']:g}.csv", run.strips)
                    totals.append(dict(case=plane.name, variant=variant, solver_history="independent",
                                       re_mac=reynolds, fixed_datum_x_m=datum[0], **run.summary))
                obs = [r for r in old_data if r["case"] == plane.name and r["solver"] == solver]
                estimated, closure = build_points(runs, plane, speed, obs)
                for observation, estimate in zip(obs, estimated, strict=True):
                    fields = {key: observation[key] for key in ("case", "solver", "quantity", "eta", "CL")}
                    points.append(dict(**fields, variant=variant, status="ok" if estimate is not None else "unsupported",
                                       prediction=estimate, measurement=float(observation["measurement"]),
                                       archived_prediction=float(observation["prediction"]),
                                       archived_residual=float(observation["error"]),
                                       extraction_estimate=EXTRACTION[observation["quantity"]]))
                attempts.append(dict(case=plane.name, variant=variant, solver=solver, attempted=len(ANGLES),
                                     supported=len(runs), worst_strip_closure_n=closure, failure=details,
                                     wall_s=perf_counter()-model_start))
                print(plane.name, variant, solver, len(runs), flush=True)
    assessed = compare(points)
    write_csv(out / "states.csv", totals)
    write_csv(out / "residuals.csv", assessed)
    _archive(raw, [p.relative_to(raw) for p in raw.rglob("*") if p.is_file()], out/"native-raw.tar.gz")
    write_json(out / "metadata.json", dict(attempts=attempts, workers=1, angles_deg=ANGLES, wall_s=perf_counter()-start,
               avl_sha256=sha256(avl), dependencies={name: version(name) for name in ("aerosandbox", "neuralfoil", "numpy")},
               process_rss_at_end_bytes=psutil.Process().memory_info().rss,
               fixed_reynolds_basis="published MAC at fixed standard atmosphere",
               archived_geometry_preserved=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--avl", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    run(args.avl.resolve(strict=True), args.out)


if __name__ == "__main__":
    main()
