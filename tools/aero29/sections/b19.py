"""Compare B19 exported and deflected section models at common Re and Mach."""

import argparse
from collections import defaultdict
import json
from pathlib import Path

import aerosandbox as asb
import numpy as np

from planeopt.atmosphere import Atmosphere
from planeopt.mvp_candidate import read_candidate
from ..baseline.freeze import MANIFEST, STUDY, _archive, unpack, write_json
from ..baseline.w7 import local_inputs
from .benchmark import environment, execute, write_csv
from .score import attached_branch, match_drag, peak, samples
from .solvers import Case, GRID
from .sources import GEOMETRIES, REYNOLDS_RANGE, SOURCES, SOURCE_HASHES


ANGLES = np.arange(-7.5, 24.01, .25)
TARGET_CL = (0.2, 0.5, 0.8)


def get_section(wing, station, command):
    (foil, controls, _), = local_inputs(wing, np.asarray([station]), command).groups
    y = [xsec.xyz_le[1] for xsec in wing.xsecs]
    chord = float(np.interp(station, y, [xsec.chord for xsec in wing.xsecs]))
    twist = float(np.interp(station, y, [xsec.twist for xsec in wing.xsecs]))
    return foil, controls, chord, twist


def summarize(predictions):
    groups = defaultdict(list)
    for row in predictions:
        groups[(row["identifier"], row["geometry"], row["solver"])].append(row)
    summary = []
    for (case_id, geometry, solver), rows in groups.items():
        polar = {row["alpha_deg"]: row for row in rows}
        grid = [polar[a] for a in GRID]
        branch = attached_branch(GRID, grid)
        lift_peak = peak(ANGLES[ANGLES >= 0.], samples([row for row in rows if row["alpha_deg"] >= 0.], "cl"))
        at_peak = polar.get(lift_peak.get("alpha_deg"), {})
        comparisons = {str(cl): match_drag(cl, GRID, grid, branch) for cl in TARGET_CL}
        summary.append({
            "case": case_id, "geometry": geometry, "solver": solver, "reynolds": rows[0]["reynolds"],
            "at_alpha_0_deg": {key: polar[0.][key] for key in ("cl", "cd", "cm", "confidence") if key in polar[0.]},
            "positive_sampled_peak": lift_peak, "confidence_at_sampled_peak": at_peak.get("confidence"),
            "at_matched_cl": comparisons,
        })
    return summary


def main(args):
    exe = args.xfoil.expanduser().resolve(strict=True)
    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    raw = out / "raw"
    bundle = unpack(out / "frozen")
    candidate = read_candidate(bundle)
    manifest = json.loads(MANIFEST.read_text())
    native_w7 = json.loads((STUDY / "baseline" / "w7-native-fit-check.json").read_text())
    definition = json.loads((bundle / "definition.json").read_text())
    thickness_inputs = {"centre": definition["centre"]["profile"], **{
        f"outer_fraction_{profile['fraction']:g}": profile for profile in definition["wing"]["profiles"]
    }}
    if any(profile["profile"]["sha256"] != SOURCE_HASHES["mh45-nominal.dat"] for profile in thickness_inputs.values()):
        raise ValueError("Original B19 nominal foil differs from the P01 profile")
    air = Atmosphere.from_provenance(manifest["issue_baseline"]["atmosphere"])
    cruise = manifest["cruise_reference"]["forward_grid_power_off"]
    speed, pitch = cruise["speed_ms"], cruise["deflection_deg"]
    centre_join = manifest["geometry"]["centre_end_guide_mm"] / 1000.
    inboard = native_w7["saved_first_y_m"]
    left_end, right_end = candidate.manifest["elevons"]["elevon_right"]["guide_interval_mm"]
    elevon_mid = (left_end + right_end) / 2000.
    station_speed = [
        ("centre-12", 0., speed),
        ("critical-inboard-12", inboard, speed),
        ("centre-joint-12", centre_join, speed),
        ("elevon-mid-12", elevon_mid, speed),
        ("centre-16", 0., 16.),
        ("elevon-mid-16", elevon_mid, 16.),
    ]
    nominal = asb.Airfoil("nominal MH45", coordinates=np.loadtxt(SOURCES / GEOMETRIES["nominal"], skiprows=1))
    wave_speed = float(air.asb().speed_of_sound())
    predictions, geometry, status = [], [], []
    for case_id, station, v in station_speed:
        foil, controls, chord, twist = get_section(candidate.bare_airplane.wings[0], station, pitch)
        reynolds = round(float(air.reynolds(v, chord)))
        mach = v / wave_speed
        geometry.append({
            "case": case_id, "station_span_m": station, "speed_m_s": v, "chord_m": chord, "twist_deg": twist,
            "reynolds_streamwise": reynolds, "mach": mach, "neutral_vertical_t_over_c": float(foil.max_thickness()),
            "mh45_re_coverage": {kind: "above_measured" if reynolds > hi else
                                      ("below_measured" if reynolds < lo else "within_measured")
                                 for kind, (lo, hi) in REYNOLDS_RANGE.items()},
            "hinge_fraction": controls[0].hinge_point if controls else None,
            "cruise_deflection_deg": pitch if controls else 0.,
        })
        forms = [("nominal", nominal, None), ("exported-neutral", foil, None)]
        if controls:
            surface, = controls
            deflected = foil.add_control_surface(deflection=float(surface.deflection),
                                                 hinge_point_x=float(surface.hinge_point), modify_polars=False)
            if deflected.coordinates[[0, -1], 1].mean() >= foil.coordinates[[0, -1], 1].mean():
                raise ValueError("The positive-down elevon input did not move the trailing edge down")
            forms.append(("exported-cruise-command", deflected, (foil, controls)))
        for form, shape, native in forms:
            case = Case("b19", case_id, form, reynolds, mach)
            rows, scores = execute(case, exe, raw, shape, ANGLES, native_controls=native)
            predictions.extend(rows)
            status.extend(scores)
        print(f"{case_id} complete", flush=True)
        write_csv(out / "b19-section-points.csv", predictions)
        write_json(out / "b19-section-solves.json", status)
    write_json(out / "b19-section-summary.json", {
        "geometry": geometry, "sampled_polars": summarize(predictions),
        "environment": environment(exe, raw),
        "archive_sha256": manifest["archive_sha256"],
        "sections_json_sha256": manifest["geometry"]["sections_sha256"],
        "nominal_mh45_sha256": SOURCE_HASHES["mh45-nominal.dat"],
        "definition_thickness_scales": {name: profile["thickness_scale"] for name, profile in thickness_inputs.items()},
        "scope": "2D section sensitivity with free stream and streamwise physical chord, "
                 "using original bare wing stations. No sweep velocity projection, induction, gap or seal model.",
        "control_geometry": "AeroSandbox rotates the aft contour about the lower surface hinge for positive command. "
                            "The explicit contour feeds XFOIL and NeuralFoil. A separately labelled production "
                            "NeuralFoil method uses its angle shift and drag multiplier on the neutral contour.",
    })
    _archive(raw, [path.relative_to(raw) for path in raw.rglob("*") if path.is_file()],
             out / "b19-section-xfoil-raw.tar.gz")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xfoil", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    main(parser.parse_args())
