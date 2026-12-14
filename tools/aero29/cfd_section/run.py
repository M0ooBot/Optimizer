"""Replay the measured C. Fox MH45 section at its recorded drag-run conditions."""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import os
import re
import shutil
from pathlib import Path
import sys
import tarfile
import time


ROOT = Path(__file__).resolve().parents[3]
SECTIONS = ROOT / "docs/studies/fw3-issue-28/sections"
RAW = SECTIONS / "sources/mh45-as-built.dat"
CFD_REV = "ac096957368c1ebcfb6f4d2325e74c6019cc1897"
CFD_SOURCES = {
    "benchmarks/e387/benchmark.py": "2ecc95ad63987eeff57c3fa7741392776d0fe75de1f4755fb138820f9278876b",
    "benchmarks/e387/protocol.json": "1503d1b8f76e46a3893e1253d6a041dacd18bbabaf8a199788646169fe30cf54",
    "benchmarks/e387/transition/trial.py": "8b3d82080ed7900d1cad678c930e52fa0bc542951b42234901f8de12c2b2c72f",
    "cfd/__init__.py": "97429ce72c84a6f999063459a4eddb88eeeda2763c6e665cd11694a54b28bc9b",
    "cfd/foam_case.py": "8d9259a7bad4e3ac17e940e6ac9db3f601b921864bd77a75506befb55f041e0e",
    "cfd/foam_read.py": "2c11e021414f2403ba3b1c6359376df71da3d5c03491e72c0bfb0fc118cfb99f",
}
PROFILE = "mh45-as-built"
MESHES = ("coarse", "fine")
MODELS = ("SA", "SST", "SST-LM")
ANCHOR = 6
DRAG_SOURCE = ("drag-201900", "JG00116.DAT")


def import_file(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def source_hash(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def load_benchmark(path):
    path = path.resolve()
    for relative, expected in CFD_SOURCES.items():
        if source_hash(path / relative) != expected:
            raise ValueError(f"{relative} differs from CFD revision {CFD_REV}")
    external = path / "benchmarks/e387"
    base = import_file("benchmark", external / "benchmark.py")
    sys.modules["benchmark"] = base
    transition = import_file("transition", external / "transition/trial.py")
    return base, transition


def foam_build(log):
    return re.search(r"^Build\s+: (.+)$", log.read_text(encoding="ascii", errors="replace"), re.M)[1]


def drag_row(sample):
    with (SECTIONS / "mh45-observations.csv").open(newline="") as file:
        return next(row for row in csv.DictReader(file)
                    if (row["block"], row["source_run"]) == DRAG_SOURCE
                    and int(row["source_sample"]) == sample)


def contour_text(geometry):
    """Use the measured contour or downsample the archived eight-weight Kulfan fit."""
    if geometry == "kulfan":
        with tarfile.open(SECTIONS / "mh45-contour-xfoil-raw.tar.gz") as archive:
            member = "contour/lift-102100-kulfan-160/section.dat"
            lines = archive.extractfile(member).read().decode("ascii").splitlines()
        original = [tuple(map(float, line.split())) for line in lines[1:]]
        if len(original) != 399:
            raise ValueError("Unexpected P01 contour length")
        indices = [round(i * (len(original) - 1) / 84) for i in range(85)]
        coords = [original[index] for index in indices]
        coords[0] = (1., coords[0][1])
        coords[-1] = (1., coords[-1][1])
        return "MH45 C. Fox as-built P01 Kulfan fit\n" + "".join(f"{x:.12f} {y:.12f}\n" for x, y in coords)
    lines = RAW.read_text(encoding="ascii").splitlines()
    coords = [tuple(map(float, line.split())) for line in lines[1:] if line.strip()]
    if len(coords) != 86 or coords[0] != coords[-1] or coords[0][0] != 1:
        raise ValueError("The frozen as-built contour has unexpected endpoints or length")
    shift = coords[0][1]
    return lines[0] + "\n" + "".join(f"{x:.5f} {y-shift:.5f}\n" for x, y in coords)


def append_wall_diagnostics(case, final):
    with (case / "system/functions").open("a", encoding="ascii") as file:
        file.write(f"""
wallUnits
{{
    type yPlus;
    libs ("libfieldFunctionObjects.so");
    writeControl runTimes;
    writeTimes ({final});
}}
shear
{{
    type wallShearStress;
    libs ("libfieldFunctionObjects.so");
    patches (section);
    writeControl runTimes;
    writeTimes ({final});
}}
""")


def configure_sa(base, case, setup, final):
    base.make_solver_dicts(case, setup, ["section"])
    for name in ("U", "p", "nuTilda", "nut"):
        path = case / "0" / name
        contents = path.read_text(encoding="ascii")
        path.write_text(contents.replace("    outer ", "    sides {type empty;}\n    outer "), encoding="ascii")
    append_wall_diagnostics(case, final)
    return {"model": "SpalartAllmaras", "inlet_nuTilda_to_nu": 3}


def setup_case(base, sample, iterations):
    observed = drag_row(sample)
    setup = base.settings()
    setup["alpha_deg"] = float(observed["alpha_deg"])
    setup["speed_m_s"] = float(observed["reynolds"]) * setup["kinematic_viscosity_m2_s"] / base.CHORD
    setup["stopping"] = {"iteration_limit": iterations, "checkpoint_interval": iterations}
    return observed, setup


def run_case(base, transition, args):
    if os.environ.get("WM_PROJECT_VERSION") != "14":
        raise RuntimeError("Source the Foundation OpenFOAM 14 environment before solving")
    observed, setup = setup_case(base, args.sample, args.iterations)
    case = args.case.resolve()
    case.mkdir(parents=True)
    contour = case / "mh45-c-grid-input.dat"
    contour.write_text(contour_text(args.geometry), encoding="ascii")
    base.COORDINATES[PROFILE] = contour
    started = time.monotonic()
    cells = base.make_mesh(case, args.mesh, airfoil=PROFILE)
    for directory in ("system", "0"):
        (case / directory).mkdir()
    if args.model == "SA":
        closure = configure_sa(base, case, setup, args.iterations)
    else:
        transition.ITERATIONS = args.iterations
        variant = {"SST": "control", "SST-LM": "primary"}[args.model]
        closure = transition.configure(case, variant, setup)
    run = {**closure, "setup": setup, "cfd_benchmark_revision": CFD_REV,
           "grid": args.mesh, "geometry": args.geometry, "mesh_cells": cells, "span_m": base.SPAN,
           "chord_m": base.CHORD, "farfield_radius_chord": base.RADIUS,
           "grid_parameters": dict(zip(("surface_subdivisions", "radial_cells", "wake_cells"),
                                       base.RESOLUTIONS[args.mesh], strict=True)),
           "tunnel_row": observed, "source_contour_sha256_lf": source_hash(RAW),
           "mesh_input_sha256_lf": source_hash(contour)}
    run_json = case / "run.json"
    run_json.write_text(json.dumps(run, indent=2) + "\n")
    base.run_tool(case, "checkMesh")
    if "Mesh OK." not in (case / "log.checkMesh").read_text():
        raise RuntimeError(f"Mesh quality checks failed. See {case / 'log.checkMesh'}")
    meshed = time.monotonic()
    if not args.mesh_only:
        base.run_tool(case, "foamRun")
    run.update(mesh_seconds=round(meshed - started, 2), solve_seconds=round(time.monotonic() - meshed, 2),
               cfd_source_sha256_lf=CFD_SOURCES)
    if not args.mesh_only:
        run["foam_build"] = foam_build(case / "log.foamRun")
    run_json.write_text(json.dumps(run, indent=2) + "\n")


def continue_case(base, source, case, final, relaxation):
    source, case = source.resolve(), case.resolve()
    run = json.loads((source / "run.json").read_text())
    setup = run["setup"]
    stop = setup["stopping"]
    last = stop["iteration_limit"]
    if run["model"] != "SpalartAllmaras" or not 0 < last < final:
        raise ValueError("Expected a completed SA case and a larger iteration limit")
    existing_segments = source / "run-segments.json"
    previous = json.loads(existing_segments.read_text()) if existing_segments.exists() else [
        {"start": 0, "log": "log.foamRun"}]
    started = time.monotonic()
    case.mkdir(parents=True)
    for directory in ("0", "constant", "system", "postProcessing", str(last)):
        shutil.copytree(source / directory, case / directory)
    for name in ("mh45-c-grid-input.dat", "log.checkMesh"):
        shutil.copy2(source / name, case / name)
    segments = []
    for index, segment in enumerate(previous):
        target = f"log.foamRun.{index}"
        shutil.copy2(source / segment["log"], case / target)
        segments.append({"start": segment["start"], "log": target})
    for directory in source.glob("initial-system*"):
        shutil.copytree(directory, case / directory.name)
    # Preserve the predecessor dictionaries for the native evidence archive.
    shutil.copytree(source / "system", case / f"initial-system-{last}")
    for name, old, new in (
            ("controlDict", f"startTime {previous[-1]['start']};", f"startTime {last};"),
            ("controlDict", f"endTime {last};", f"endTime {final};"),
            ("controlDict", f"writeInterval {last};", f"writeInterval {final};"),
            ("functions", f"writeTimes ({last});", f"writeTimes ({final});")):
        path = case / "system" / name
        contents = path.read_text(encoding="ascii")
        if old not in contents:
            raise ValueError(f"Missing {old!r} in {path}")
        path.write_text(contents.replace(old, new), encoding="ascii")
    if relaxation == "stronger":
        path = case / "system/fvSolution"
        contents = path.read_text(encoding="ascii")
        contents = contents.replace("p 0.3;", "p 0.2;").replace(" 0.5;", " 0.25;")
        path.write_text(contents, encoding="ascii")
    current_log = f"log.foamRun.{len(segments)}"
    segments.append({"start": last, "log": current_log})
    (case / "run-segments.json").write_text(json.dumps(segments, indent=2) + "\n", encoding="ascii")
    base.run_tool(case, "foamRun")
    (case / "log.foamRun").rename(case / current_log)
    build = foam_build(case / current_log)
    if any(foam_build(case / segment["log"]) != build for segment in segments[:-1]):
        raise ValueError("Continuation used a different OpenFOAM build")
    stop.update(iteration_limit=final, checkpoint_interval=final)
    applied_relaxation = run.get("relaxation", "original") if relaxation == "keep" else relaxation
    run.update(restart_iteration=last, relaxation=applied_relaxation, restart_cfd_source_sha256_lf=CFD_SOURCES,
               foam_build=build, restart_solve_seconds=round(time.monotonic() - started, 2))
    (case / "run.json").write_text(json.dumps(run, indent=2) + "\n", encoding="ascii")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cfd", type=Path, help=f"Source tree at CFD revision {CFD_REV}")
    parser.add_argument("case", type=Path, help="Fresh native Linux case directory")
    parser.add_argument("--mesh", choices=MESHES, default="coarse")
    parser.add_argument("--model", choices=MODELS, default="SA")
    parser.add_argument("--sample", choices=(5, 6, 7), type=int, default=ANCHOR)
    parser.add_argument("--iterations", type=int, default=1800)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--mesh-only", action="store_true")
    action.add_argument("--continue-sa", type=Path, help="Completed initial SA case on the same geometry and grid")
    parser.add_argument("--relaxation", choices=("keep", "stronger"), default="keep")
    parser.add_argument("--geometry", choices=("raw", "kulfan"), default="kulfan")
    args = parser.parse_args()
    if args.iterations < 200:
        parser.error("Allow at least 200 iterations for the current and preceding force windows")
    base, transition = load_benchmark(args.cfd)
    if args.continue_sa:
        continue_case(base, args.continue_sa, args.case, args.iterations, args.relaxation)
    else:
        run_case(base, transition, args)


if __name__ == "__main__":
    main()
