"""Generate the matched section matrix and retain native XFOIL attempts."""

from time import perf_counter

STARTED = perf_counter()

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from importlib.metadata import version
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from threading import Event, Thread

THREAD_VARIABLES = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS",
                    "NUMBA_NUM_THREADS", "BLIS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")
for name in THREAD_VARIABLES:
    os.environ[name] = "1"

import aerosandbox as asb
import numpy as np
import psutil

from tools.aero29.baseline.freeze import _archive, sha256, unpack, write_json
from tools.aero29.sections.benchmark import write_csv
from tools.aero29.sections.contour import geometry_delta, kulfan_in_original_frame
from tools.aero29.sections.solvers import (
    parse_xfoil_log, parse_xfoil_polar, write_coordinates, XFOIL_SOURCE_SHA256,
)
from tools.aero29.sections.sources import GEOMETRIES, SOURCE_HASHES, SOURCES, load_sources

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/aero29/adapters"))

from common import NU, b19_geometry  # noqa: E402
from vsm_probe import VsmProbe  # noqa: E402

GRID = np.arange(-22., 32.01, 0.5)
RE_FACTORS = np.array([0.65, 0.82, 1., 1.22, 1.50])
HALF_PANELS = 32
SPEED = 8.
PEAK_WINDOWS = {"diagnostic": (-2., 24.), "wide": (-22., 32.)}
WING_INCIDENCES = [*np.arange(7.), 6.25, 6.5, 6.75, 7., 8., 9., 10.]
NCRIT = 9
MACH = 0.
TIMEOUT_S = 30
ITERATIONS = 160
VSM_COMMIT = "a2a91cb02c05cef4c0201dfe2a666eba8e941f0f"


class PeakMemory:
    """Sample maximum summed RSS of this process and its running XFOIL children."""

    def __enter__(self):
        self.done = Event()
        self.peak = 0
        self.process = psutil.Process()
        self.thread = Thread(target=self._sample, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.done.set()
        self.thread.join()

    def _sample(self):
        while not self.done.is_set():
            total = 0
            for process in (self.process, *self.process.children(recursive=True)):
                try:
                    total += process.memory_info().rss
                except psutil.NoSuchProcess:
                    pass
            self.peak = max(self.peak, total)
            self.done.wait(0.025)


@dataclass(frozen=True)
class Task:
    group: str
    key: str
    foil_id: str
    reynolds: int
    branch: str
    alphas: np.ndarray
    warmup: np.ndarray


def xfoil_attempt(executable, raw_dir, task, coordinates):
    start = perf_counter()
    root = raw_dir / task.group / f"{task.key}-{task.branch}"
    root.mkdir(parents=True)
    write_coordinates(root / "section.dat", task.foil_id, coordinates)
    commands = "\n".join([
        "PLOP", "G F", "", "LOAD section.dat", "PANE", "PSAV panel.dat", "OPER",
        f"MACH {MACH:g}", f"VISC {task.reynolds}", f"ITER {ITERATIONS}", "VPAR",
        f"N {NCRIT:g}", "XTR 1 1", "",
        *(f"ALFA {alpha:.3f}" for alpha in task.warmup),
        "PACC", "", "", *(f"ALFA {alpha:.3f}" for alpha in task.alphas),
        "PACC", "PWRT 1", "result.pol", "", "QUIT", "",
    ])
    (root / "commands.in").write_bytes(commands.encode("ascii"))
    status = "ok"
    try:
        result = subprocess.run([str(executable)], cwd=root, input=commands.encode("ascii"),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=TIMEOUT_S)
        if result.returncode:
            status = f"process_status_{result.returncode}"
        log = result.stdout
    except subprocess.TimeoutExpired as error:
        log = error.stdout or b""
        status = "timeout"
    (root / "stdout.log").write_bytes(log)
    build = re.search(rb"XFOIL Version\s+([\d.]+)", log)
    try:
        native = parse_xfoil_polar(root / "result.pol")
    except (ValueError, StopIteration):
        status += "_polar_parse_error"
        native = {}
    recovered = parse_xfoil_log(log) if status != "ok" or not native else {}
    if status == "ok" and not native:
        status = "empty_native_polar"
    positions = root / "panel.dat"
    nodes = len(positions.read_bytes().splitlines()) if positions.is_file() else None
    values = {**recovered, **native}
    rows = []
    for angle in map(float, task.alphas):
        point = values.get(angle, {})
        source = "native" if angle in native else "console_recovered" if point else "unavailable"
        rows.append(dict(alpha_deg=angle, point_status=source, **point))
    timing = dict(pass_status=status, xfoil_release=build[1].decode("ascii") if build else None,
                  wall_s=perf_counter()-start, panel_nodes=nodes, requested=len(rows),
                  supported=sum("cl" in row for row in rows),
                  recovered=sum(row["point_status"] == "console_recovered" for row in rows),
                  section_dat_sha256=sha256(root / "section.dat"))
    if nodes != 160:
        timing["pass_status"] += "_unexpected_panel_count"
        for row in rows:
            for field in ("cl", "cd", "cm", "top_xtr", "bottom_xtr"):
                row.pop(field, None)
            row["point_status"] = "unexpected_panel_count"
        timing["supported"] = 0
    return rows, timing


def metadata(task):
    return dict(group=task.group, key=task.key, foil=task.foil_id,
                reynolds=task.reynolds, branch=task.branch)


def neuralfoil_attempt(task, foil):
    start = perf_counter()
    columns = ("cl", "cd", "cm", "top_xtr", "bottom_xtr", "confidence")
    native = ("CL", "CD", "CM", "Top_Xtr", "Bot_Xtr", "analysis_confidence")
    try:
        result = foil.get_aero_from_neuralfoil(
            alpha=task.alphas, Re=task.reynolds, mach=MACH, n_crit=NCRIT, xtr_upper=1., xtr_lower=1.,
            model_size="large" if task.group == "b19" else "medium",
        )
        rows = []
        for angle, values in zip(task.alphas, zip(*(result[key] for key in native), strict=True), strict=True):
            valid = np.isfinite(values).all() and values[1] > 0.
            rows.append(dict(alpha_deg=float(angle), point_status="finite" if valid else "invalid",
                             **(dict(zip(columns, map(float, values), strict=True)) if valid else {})))
        status = "ok"
    except (TypeError, KeyError, ValueError, RuntimeError, FloatingPointError, NotImplementedError) as error:
        status = str(error)
        rows = [dict(alpha_deg=float(angle), point_status="batch_failed") for angle in task.alphas]
    return rows, dict(pass_status=status, wall_s=perf_counter()-start, requested=len(rows),
                      supported=sum("cl" in row for row in rows))


def split_zero_paths(group, key, foil_id, reynolds, grid):
    return [Task(group, key, foil_id, reynolds, branch, angles, np.array([]))
            for branch, angles in (("positive", grid[grid >= 0.]), ("negative", grid[grid <= 0.][::-1]))]


def physical_tasks(blocks):
    tasks = []
    for block in blocks:
        if block.kind == "drag":
            tasks.extend(split_zero_paths("mh45-drag", block.key, "mh45-as-built",
                                         block.reynolds, np.arange(-7., 8.01, 0.25)))
            continue
        paths = {}
        for direction, indices in block.branches().items():
            angles = block.readings[indices, 0]
            lo, hi = np.min(angles), np.max(angles)
            grid = np.arange(np.ceil(lo*4)/4, np.floor(hi*4)/4+0.01, 0.25)
            union = np.unique(np.r_[angles, grid])
            paths[direction] = union if direction == "ascending" else union[::-1]
        # Return from the observed reversal, after warming up on the same ascent.
        warmup = paths["ascending"]
        negative_setup = np.arange(0., warmup[0], -0.25)
        for direction, angles in paths.items():
            lead_in = negative_setup if direction == "ascending" else np.r_[negative_setup, warmup]
            tasks.append(Task("mh45-lift", block.key, "mh45-as-built", block.reynolds,
                              direction, angles, lead_in))
    return tasks


def prepare(output):
    bundle = unpack(output / "bundle")
    geometry = b19_geometry(bundle)
    mesh = VsmProbe(geometry, None, HALF_PANELS, (0, 0, 0))
    positive = np.argsort(mesh.y[mesh.y > 0.])
    indices = np.flatnonzero(mesh.y > 0.)[positive]
    stations = mesh.y[indices]
    contours = geometry.sample(stations)[2]
    foils = {"mh45-as-built": asb.Airfoil("as-built",
             coordinates=np.loadtxt(SOURCES / GEOMETRIES["as-built"], skiprows=1))}
    conditions = []
    tasks = physical_tasks(load_sources())
    for ordinal, (index, station, contour) in enumerate(zip(indices, stations, contours, strict=True)):
        name = f"panel-{ordinal:02d}"
        foils[name] = asb.Airfoil(name, coordinates=contour)
        cos_sweep = np.linalg.norm(np.cross([1., 0., 0.], mesh.tangent[index]))
        reynolds = np.rint(RE_FACTORS * SPEED * cos_sweep * mesh.chord[index] / NU).astype(int)
        conditions.append(dict(foil=name, station_m=float(station), chord_eff_m=float(mesh.chord[index]),
                               chord_geom_m=float(mesh.chord_geometric[index]), cos_sweep=float(cos_sweep),
                               reynolds=reynolds.tolist()))
        for i, value in enumerate(reynolds):
            tasks.extend(split_zero_paths("b19", f"{name}-re{i}", name, int(value), GRID))
    matched = {}
    for name, foil in foils.items():
        fit, normalization = kulfan_in_original_frame(foil)
        matched[name] = fit.coordinates
        record = next((item for item in conditions if item["foil"] == name), None)
        geometry_record = dict(normalization=normalization, fit_offsets=geometry_delta(foil, fit))
        if record is None:
            conditions.append(dict(foil=name, **geometry_record))
        else:
            record.update(geometry_record)
    return tasks, foils, matched, conditions, bundle.relative_to(output).as_posix()


def run(executable, output, workers, archive):
    imported = perf_counter()
    output.mkdir(parents=True, exist_ok=False)
    raw = output / "raw"
    with PeakMemory() as memory:
        tasks, foils, matched, conditions, bundle = prepare(output)
        prepared = perf_counter()
        rows, solves = [], []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = pool.map(lambda task: xfoil_attempt(executable, raw, task, matched[task.foil_id]), tasks)
            for index, (task, (values, status)) in enumerate(zip(tasks, results, strict=True), 1):
                fields = dict(**metadata(task), solver="XFOIL")
                rows.extend(dict(**fields, **row) for row in values)
                solves.append(dict(**fields, **status))
                if index % 40 == 0:
                    print(f"XFOIL {index}/{len(tasks)} passes collected", flush=True)
        xfoil_done = perf_counter()
        for task in tasks:
            values, status = neuralfoil_attempt(task, foils[task.foil_id])
            fields = dict(**metadata(task), solver="NeuralFoil")
            rows.extend(dict(**fields, **row) for row in values)
            solves.append(dict(**fields, **status))
        neural_done = perf_counter()
        write_csv(output / "polar-points.csv", rows)
        write_json(output / "polar-solves.json", solves)
        if archive:
            for group in ("b19", "mh45-lift", "mh45-drag"):
                paths = [p.relative_to(raw) for p in (raw / group).rglob("*") if p.is_file()]
                _archive(raw, paths, output / f"{group}-xfoil-raw.tar.gz")
    source = Path(sys.modules["VSM"].__file__).resolve().parents[2]
    commit = subprocess.run(["git", "-C", str(source), "rev-parse", "HEAD"],
                            capture_output=True, text=True).stdout.strip()
    compiler = subprocess.run(["readelf", "-p", ".comment", str(executable)],
                              capture_output=True, text=True).stdout.strip()
    notes = dict(workers=workers, math_threads={name: os.environ[name] for name in THREAD_VARIABLES},
                 process_start_includes_imports_s=imported-STARTED, preparation_s=prepared-imported,
                 xfoil_s=xfoil_done-prepared, neuralfoil_s=neural_done-xfoil_done,
                 output_and_archive_s=perf_counter()-neural_done, total_s=perf_counter()-STARTED,
                 sampled_process_tree_peak_rss_bytes=memory.peak, platform=platform.platform(),
                 cpu_logical=os.cpu_count(), python=platform.python_version(),
                 dependencies={key: version(key) for key in
                               ("AeroSandbox", "NeuralFoil", "numpy", "scipy", "numba", "matplotlib", "psutil")},
                 xfoil_binary_sha256=sha256(executable), xfoil_compiler_comment=compiler,
                 xfoil_source_sha256=XFOIL_SOURCE_SHA256, vsm_git_commit=commit or None,
                 vsm_expected_commit=VSM_COMMIT, mh45_source_sha256=SOURCE_HASHES,
                 frozen_bundle=bundle, half_panels=HALF_PANELS, speed_ms=SPEED,
                 alpha_grid_deg=GRID.tolist(), positive_peak_windows_deg=PEAK_WINDOWS,
                 reynolds_factors=RE_FACTORS.tolist(), xfoil_iteration_cap=ITERATIONS,
                 xfoil_timeout_s_per_pass=TIMEOUT_S, xfoil_nodes=160,
                 mach=MACH, ncrit=NCRIT, transition_trip_xc=[1., 1.], cases=conditions)
    write_json(output / "polar-run.json", notes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xfoil", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=8)
    parser.add_argument("--no-archive", action="store_true", help="Retain native files without making tarballs.")
    args = parser.parse_args()
    run(args.xfoil.resolve(strict=True), args.out, args.workers, not args.no_archive)


if __name__ == "__main__":
    main()
