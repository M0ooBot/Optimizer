"""Run and archive isolated, opt-in M2 VSM controls."""

import argparse
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import resource
from time import perf_counter
from types import SimpleNamespace

START = perf_counter()

import aerosandbox as asb
import numpy as np

from planeopt.fw_successor_native import prepare_native
from planeopt.fw_successor_vsm import (
    ANGLES_DEG, _NativeSweep, _solver_identity, _track, run_vsm,
)
from planeopt.fw_successor_vsm_events import qualify_events
from planeopt.fw_successor_vsm_polar import BareWing, PolarTable, neuralfoil


def fixture(airfoil, primary, *, chord=.27, span=2.4):
    wing = asb.Wing(symmetric=True, xsecs=[asb.WingXSec(xyz_le=[0, y, 0], chord=chord,
                                                          airfoil=asb.Airfoil(airfoil)) for y in (0, span / 2)])
    return SimpleNamespace(vsm_airplane=asb.Airplane(wings=[wing]), vsm_geometry=None, geometry=primary.geometry)


def study_native(prepared):
    wing = BareWing(prepared, 8.)
    return _NativeSweep(wing, PolarTable(wing, lambda: None), None)


def extra_rectangles(prepared, supplement):
    runs = {}
    for trial in supplement["fixtures"]:
        foil, chord, span = trial["foil"], trial["chord_m"], trial["span_m"]
        identifier = f"{foil}_{chord:g}_narrow"
        native = study_native(fixture(foil, prepared, chord=chord, span=span))
        samples = _track(native, tuple(map(float, trial["angles_deg"])), history=identifier)
        runs[identifier] = dict(condition=native.wing.condition, samples=samples, events=qualify_events(samples))
        print(identifier, runs[identifier]["events"], flush=True)
    return runs


def soft_peak_controls(prepared, protocol):
    screen = protocol["section_screen"]
    alpha = np.arange(screen["angles_deg"][0], screen["angles_deg"][1] + .01, screen["step_deg"])
    ranking = []
    for name in protocol["fixed_candidates"]:
        polar = neuralfoil(asb.Airfoil(name).coordinates, screen["Re"], alpha)
        index = int(np.argmax(polar[:, 0]))
        angle = float(alpha[index])
        mask = (alpha >= angle - 1.) & (alpha <= angle + screen["post_peak_margin_deg"])
        score = float(polar[mask, 3].min())
        ranking.append(dict(foil=name, section_peak_deg=angle, minimum_confidence=score,
                            eligible=0 < index < len(alpha) - 1 and score >= screen["minimum_confidence"]))
    eligible = sorted((row for row in ranking if row["eligible"]), key=lambda r: -r["minimum_confidence"])[:3]
    trials = []
    for row in eligible:
        angle = round(2 * row["section_peak_deg"]) / 2
        trials.append(dict(foil=row["foil"], **protocol["geometry"],
                           angles_deg=[angle + .5 * i for i in range(13)]))
    return ranking, extra_rectangles(prepared, {"fixtures": trials})


def withheld_checks(prepared, run):
    wing = BareWing(prepared, 8.)
    table = PolarTable(wing, lambda: None)
    checks = []
    for state in run["samples"]:
        for panel in state["strips"][len(state["strips"]) // 2:]:
            station = abs(panel["y_m"] - wing.origin_y)
            if not panel["operating_supported"] or float(np.min(abs(table.y - station))) < 1e-6:
                continue
            re, angle = panel["re"], panel["alpha_section_deg"]
            direct = neuralfoil(wing.profile(station), re, angle)[0]
            interpolated = table(station, re, np.deg2rad(angle))
            checks.append(dict(sample=state["id"], strip=panel["strip_id"], abs_y_m=station, re=re, alpha_deg=angle,
                               interpolated=interpolated.tolist(), direct=direct.tolist(),
                               difference=(interpolated - direct).tolist()))
    return checks


def branch_checks(primary, first):
    native = study_native(primary)
    fresh = _track(native, (4.,), history="fresh_at_four")
    descending = _track(native, (8., 6., 4.), history="descending")
    ascending_four = first["samples"][2]
    histories = [ascending_four, *fresh, descending[-1]]
    differences = [dict(history=other["history"], delta_cl=other["cl"] - ascending_four["cl"],
                        delta_lift_n=other["lift_n"] - ascending_four["lift_n"],
                        max_effective_angle_delta_deg=max(
                            abs(a["alpha_section_deg"] - b["alpha_section_deg"])
                            for a, b in zip(ascending_four["strips"], other["strips"], strict=True)))
                   for other in histories[1:]]
    mixed = [*first["samples"][:2], fresh[0], *first["samples"][3:]]
    return dict(fresh=fresh, descending=descending, differences=differences, mixed_events=qualify_events(mixed))


def policy_controls(rectangles):
    references = sorted(rectangles.values(), key=lambda r: r["events"]["wing"]["status"] != "bracketed")
    for reference in references:
        samples = reference["samples"]
        event = reference["events"]["wing"]
        peak = event.get("peak_sample") or event.get("candidate")
        if peak is None:
            continue
        i = next(i for i, s in enumerate(samples) if s["id"] == peak)
        if 0 < i < len(samples) - 1:
            endpoint = samples[:i + 1]
            missing = [*samples]
            missing[i + 1] = dict(missing[i + 1], operating_supported=False, failure_reason="fixture_missing_flank",
                                  strips=[], cl=None)
            return dict(endpoint=qualify_events(endpoint), missing_flank=qualify_events(missing),
                        source_peak=peak, source_angles=[s["alpha_deg"] for s in samples])
    return dict(status="no_held_out_interior_maximum")


def injected_gap(primary):
    native = study_native(primary)
    evaluate = native.evaluate

    def fail(row, seed):
        if row["alpha_deg"] == 2.:
            raise ArithmeticError("Injected VSM state failure")
        return evaluate(row, seed)

    native.evaluate = fail
    samples = _track(native, (0., 2., 4.), history="injected_failure")
    return dict(samples=samples, events=qualify_events(samples))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--avl", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--passes", type=int, default=4)
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--no-broad-controls", action="store_true")
    parser.add_argument("--peak-controls", type=Path)
    parser.add_argument("--soft-peak-controls", type=Path)
    args = parser.parse_args()
    prepared = prepare_native(args.inputs / "designs/flying-wing-1", "b19",
                              catalog_dir=args.inputs / "catalog", avl_command=args.avl)
    runs = []
    for i in range(args.passes):
        run = run_vsm(prepared, 8.)
        runs.append(run)
        print(i, run["timing_s"], run["status"],
              [(s["alpha_deg"], s.get("cl"), s.get("coverage", {}).get("supported_panels"))
               for s in run["samples"]], flush=True)
    rectangles = {}
    for foil in (() if args.no_broad_controls else ("naca0012", "naca4412")):
        native = study_native(fixture(foil, prepared))
        samples = _track(native, tuple(float(i) for i in range(0, 25, 2)), history=foil)
        rectangles[foil] = dict(condition=native.wing.condition, samples=samples, events=qualify_events(samples))
        print(foil, rectangles[foil]["events"], flush=True)
    if args.peak_controls:
        rectangles.update(extra_rectangles(prepared, json.loads(args.peak_controls.read_text())))
    ranking = None
    if args.soft_peak_controls:
        ranking, matches = soft_peak_controls(prepared, json.loads(args.soft_peak_controls.read_text()))
        rectangles.update(matches)
    data = dict(schema="fw-m2-vsm-evidence-v1", solver=_solver_identity(), platform=platform.platform(),
                python=platform.python_version(), affinity=sorted(os.sched_getaffinity(0)), input_bindings=prepared.bindings,
                math_threads={name: os.getenv(name) for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS",
                                                                 "MKL_NUM_THREADS", "NUMBA_NUM_THREADS")},
                requested_angles_deg=ANGLES_DEG, runs=runs, held_out=rectangles, controls=policy_controls(rectangles),
                section_candidate_ranking=ranking)
    if not args.pilot:
        data.update(held_out_sections=withheld_checks(prepared, runs[0]),
                    branch_checks=branch_checks(prepared, runs[0]), injected_gap=injected_gap(prepared))
    data["peak_rss_bytes"] = 1024 * resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    data["wall_before_write_s"] = perf_counter() - START
    payload = json.dumps(data, allow_nan=False, separators=(",", ":")).encode()
    args.output.write_bytes(gzip.compress(payload, mtime=0))
    print(args.output, sha256(args.output.read_bytes()).hexdigest(), len(payload), flush=True)


if __name__ == "__main__":
    main()
