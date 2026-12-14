"""Reproduce the native LL16 W7 and direct AVL fits from the verified B19 archive."""

import argparse
import json
from pathlib import Path
from time import perf_counter

from tools.aero29.baseline.freeze import MANIFEST, BUNDLE, _archive, unpack, verify_inputs, write_json
from tools.aero29.baseline.solvers import write_strips
from tools.aero29.baseline.w7 import evaluate_avl
from planeopt.atmosphere import Atmosphere
from planeopt.mvp_candidate import read_candidate
from planeopt.mvp_fw_avl import _STRIPS_PER_HALF
from planeopt.mvp_fw_checks import prepare_wing_stall, finish_wing_stall

from .run import PeakMemory, environment, clean
from .solvers import Loader
import numpy as np


def reproduce(args, manifest, candidate, destination):
    atmosphere = Atmosphere.from_provenance(manifest["issue_baseline"]["atmosphere"])
    condition = manifest["issue_baseline"]
    mass = float(condition["mass_kg"])
    hinge_mm = candidate.manifest["elevons"]["elevon_right"]["guide_interval_mm"]
    hinge = np.array(hinge_mm)/1000.
    if args.method == "A":
        start = perf_counter()
        prepared = prepare_wing_stall(candidate.bare_airplane, mass, atmosphere, hinge,
                                      section_factor=condition["section_factor"])
        prep = perf_counter()-start
        result = finish_wing_stall(prepared)
        write_json(destination/"native-w7-fresh.json", clean(result))
        return dict(method="A", stock=True, preparation_s=prep, polar_root_wall_s=perf_counter()-start-prep,
                    fit_CL=result["linear_load_sample_cl"], fit_alpha_deg=result["linear_load_sample_alpha_deg"],
                    root_speed_ms=result["v_stall_ms"], critical_station_m=result["critical_y"])
    reference = tuple(manifest["cruise_reference"]["forward_grid_power_off"]["cg_xyz_m"])
    solver = Loader("B", candidate.bare_airplane, atmosphere, reference, destination,
                    "primary", args.avl, candidate=candidate)
    solver.parameter = _STRIPS_PER_HALF
    speed = condition["speed_m_s"]
    schedule = [0., 4., 2., 6., 8.]
    rows = solver.solve_many(speed, schedule)
    if not all(not isinstance(rows[a], str) for a in schedule):
        return dict(method="B", stock=True, calls=solver.calls, failures=[rows[a] for a in schedule if isinstance(rows[a], str)])
    runs = [rows[a] for a in schedule]
    for run in runs:
        angle = run.summary["alpha_deg"]
        write_json(destination/f"native-avl-{angle:g}deg.json", clean(run.summary))
        write_strips(destination/f"native-avl-{angle:g}deg.csv", run.strips)
    predictions, excluded = [], []
    evaluate_avl("bare-neutral", candidate, candidate.bare_airplane, atmosphere, runs, mass_kg=mass,
                 factor=condition["section_factor"], hinge_mid=float(np.mean(hinge)), pitch=0.,
                 tip=manifest["geometry"]["bare_semispan_m"], output=destination,
                 section_results=predictions, holdout_results=excluded)
    paths = [p.relative_to(destination) for p in destination.glob("native-avl-*/*") if p.is_file()]
    _archive(destination, paths, destination/"avl-native.tar.gz")
    return dict(method="B", stock=True, fit_CL=[runs[0].summary["CL"], runs[1].summary["CL"]],
                fit_alpha_deg=schedule[:2], solve_states=len(runs), calls=solver.calls, fitted=predictions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--frozen-root", type=Path)
    parser.add_argument("--avl", type=Path, default=Path("/home/m0obot/.local/bin/avl"))
    parser.add_argument("--method", required=True, choices=("A","B"))
    args=parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    start=perf_counter()
    manifest=json.loads(MANIFEST.read_text(encoding="utf-8"))
    if args.frozen_root:
        verify_inputs(args.frozen_root, manifest)
        bundle=args.frozen_root/BUNDLE
    else:
        bundle=unpack(args.out/"frozen")
    with PeakMemory() as memory:
        details=reproduce(args, manifest, read_candidate(bundle), args.out)
    write_json(args.out/"native-baseline.json", clean(dict(**details, environment=environment(),
               sampled_peak_rss_bytes=memory.peak, cold_run_since_input_preparation_elapsed_s=perf_counter()-start,
               decision_eligible=False)))
    print(args.method, details.get("root_speed_ms"), details.get("fit_CL"), flush=True)


if __name__ == "__main__":
    main()
