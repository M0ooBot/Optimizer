"""Run P01 against the frozen clean C. Fox MH45 observations."""

import argparse
import csv
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
import platform
import re
from time import perf_counter

import aerosandbox as asb
import numpy as np

from planeopt.reference import NEURALFOIL_MODEL_SIZE
from ..baseline.freeze import _archive, sha256, write_json
from .solvers import GRID, ITERATIONS, Case, XFOIL_SOURCE_SHA256, case_status, neuralfoil, xfoil
from .sources import GEOMETRIES, SOURCES, load_sources, source_metadata


def write_csv(path, rows):
    columns = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def environment(executable, raw):
    log = next(raw.glob("*/*/positive.log"))
    release = re.search(r"XFOIL Version\s+([\d.]+)", log.read_text(encoding="ascii", errors="replace"))
    return {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "bindings": {k: version(k) for k in ("aerosandbox", "neuralfoil", "numpy", "scipy", "matplotlib")},
        "xfoil_version": release[1] if release else "not identified",
        "xfoil_binary_sha256": sha256(executable),
        "xfoil_upstream_6_99_source_sha256": XFOIL_SOURCE_SHA256,
        "xfoil_panels": 160,
        "xfoil_iteration_cap": ITERATIONS,
        "neuralfoil_model_size": NEURALFOIL_MODEL_SIZE,
        "upper_and_lower_forced_transition_xc": [1., 1.],
    }


def execute(case, exe, raw, foil, alphas, native_controls=None):
    prefix = asdict(case)
    native_dir = raw / case.group / f"{case.identifier}-{case.geometry}-n{case.ncrit:g}"
    rows, scores = [], []

    def capture(solver, response, elapsed):
        points, status = response
        rows.extend(dict(**prefix, solver=solver, **point) for point in points)
        scores.append(dict(**prefix, solver=solver, wall_s=elapsed, **status, **case_status(points)))

    start = perf_counter()
    capture("XFOIL", xfoil(exe, native_dir, case, foil, alphas), perf_counter() - start)
    start = perf_counter()
    capture("NeuralFoil", neuralfoil(case, foil, alphas), perf_counter() - start)
    if native_controls is not None:
        original, controls = native_controls
        start = perf_counter()
        capture("NeuralFoil production control", neuralfoil(case, original, alphas, controls), perf_counter() - start)
    return rows, scores


def main(args):
    blocks = load_sources()
    exe = args.xfoil.expanduser().resolve(strict=True)
    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    raw = out / "raw"
    models = [(form, ncrit) for form in GEOMETRIES for ncrit in ((9., 7., 11.) if form == "as-built" else (9.,))]
    foils = {form: asb.Airfoil(form, coordinates=np.loadtxt(SOURCES / source, skiprows=1))
             for form, source in GEOMETRIES.items()}
    predictions, scorecard = [], []
    for block in blocks:
        alphas = np.unique(np.r_[GRID, block.readings[:, 0]]) if block.kind == "lift" else GRID[(GRID >= -7.) & (GRID <= 8.)]
        for form, ncrit in models:
            case = Case("stock-mh45", block.key, form, block.reynolds, ncrit=ncrit)
            rows, scores = execute(case, exe, raw, foils[form], alphas)
            predictions.extend(rows)
            scorecard.extend(scores)
        print(f"{block.key} complete", flush=True)
        write_csv(out / "mh45-polar-points.csv", predictions)
        write_json(out / "mh45-solves.json", scorecard)

    write_json(out / "mh45-provenance.json", {
        **source_metadata(), "environment": environment(exe, raw),
        "geometry_records": {form: {"points": len(foils[form].coordinates),
                                    "vertical_thickness_max_c": float(foils[form].max_thickness()),
                                    "vertical_camber_max_c": float(foils[form].max_camber())}
                             for form in foils},
        "xfoil_status": "PWRT rows or explicitly stored converged points recovered from interrupted console logs. Missing rows are kept as failures.",
    })
    _archive(raw, [path.relative_to(raw) for path in raw.rglob("*") if path.is_file()],
             out / "mh45-xfoil-raw.tar.gz")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xfoil", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    main(parser.parse_args())
