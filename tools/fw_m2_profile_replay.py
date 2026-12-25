"""Replay frozen B19 and measured MH45 against the M2 profile implementation."""

import argparse
import csv
from hashlib import sha256
from importlib.metadata import version
import json
import os
import platform
from math import fsum, radians, sin
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

import aerosandbox as asb
import numpy as np

from planeopt import fw_successor_profile as profile
from planeopt.fw_successor_native import NativeResult, _loads, prepare_native
from planeopt.mvp_controls import AVL_CLAF_THICKNESS


ROOT = Path(__file__).resolve().parents[1] / "docs/studies"
CD_TOLERANCE = 2e-9
INVENTORY_SHA256 = "57cfeb4a89277b092addcae9148b850a3089530c2f45c0659032281daca9ad96"
CAPTURE = ("airplane.avl", "body.txt", "commands.txt", "cpoml.dat", "stability.txt", "strips.txt", "totals.txt")


def _read(path):
    return json.loads(path.read_text())


def _digest(path):
    return sha256(path.read_bytes()).hexdigest()


def _table(prepared, strips, *, pitch, q, window=profile.PRIMARY_WINDOW):
    geometry = profile._wing_geometry(prepared, True)
    _, sections, _, _, _ = geometry
    demands = []
    meta = {}
    for strip in strips:
        identifier, side, xyz, chord, area, re, lift = strip
        index, fraction, controls = profile._strip_geometry(geometry, side, xyz, chord, pitch, 0., legacy_hinge=True)
        foil, digest = profile._effective_section(sections, index, fraction, controls)
        demands.append((identifier, foil, digest, round(re), 0., lift))
        meta[identifier] = dict(area_m2=area, reynolds=re, target_cl=lift, side=side, y_m=xyz[1],
                                deflected=any(abs(c["deflection_deg"]) > 1e-8 for c in controls))
    policy = profile._policy(window, legacy_hinge=True)
    matches, counts = profile._match_sections(demands, window=window)
    rows = []
    for identifier, inputs in meta.items():
        row = dict(strip_id=identifier, **inputs, **matches[identifier])
        cd = row.get("section_cd")
        row["profile_drag_n"] = None if cd is None else q * row["area_m2"] * cd
        rows.append(row)
    right = [row for row in rows if row["side"] == "right"]
    known = [row for row in rows if row["profile_drag_n"] is not None]
    return dict(policy=policy, counts=counts, rows=rows, supported=len(known), total=len(rows),
                right_supported=sum(row["profile_drag_n"] is not None for row in right), right_total=len(right),
                total_profile_n=fsum(row["profile_drag_n"] for row in known) if len(known) == len(rows) else None,
                area_fraction=fsum(row["area_m2"] for row in known)/fsum(row["area_m2"] for row in rows))


def _capture(prepared, folder):
    contents = {name: (folder / name).read_bytes() for name in CAPTURE}
    record = _read(folder / "record.json")["loads"]
    s = record["state"]
    fresh = _loads(prepared, contents, s["q_pa"], s["weight_n"], s["target_cl"])
    return NativeResult(fresh, contents, {})


def _cruise_replay(prepared, reference, study2):
    strip_file = study2 / "docs/studies/fw-study-2/trim/cruise-level-strips.csv"
    input_file = strip_file.with_name("cruise-level-installation.json")
    metadata_file = study2 / "docs/studies/fw-study-2/drag/b19-installed.json"
    proven = _read(metadata_file)["provenance"]
    assert _digest(strip_file) == proven["installed_strip_sha256"]
    assert _digest(input_file) == proven["installation_sha256"]
    condition = prepared.geometry["condition"]
    q = .5 * condition["density_kg_m3"] * condition["speed_ms"]**2
    pitch = _read(input_file)["equilibrium"]["pitch_deg"]
    section_y = [s.xyz_le[1] for s in prepared.full_airplane.wings[0].xsecs]
    section_x = [s.xyz_le[0] for s in prepared.full_airplane.wings[0].xsecs]
    section_z = [s.xyz_le[2] for s in prepared.full_airplane.wings[0].xsecs]
    section_chord = [s.chord for s in prepared.full_airplane.wings[0].xsecs]
    strips = []
    with strip_file.open(newline="") as stream:
        for row in csv.DictReader(stream):
            y = float(row["y_m"])
            chord = float(np.interp(y, section_y, section_chord))
            xyz = [float(np.interp(y, section_y, section_x)), y, float(np.interp(y, section_y, section_z))]
            strips.append((int(float(row["strip_index"])), "right", xyz, chord, float(row["area_m2"]),
                           float(row["reynolds"]), float(row["section_cl"])))
    result = _table(prepared, strips, pitch=pitch, q=q)
    error = []
    for row, expected in zip(result["rows"], reference["points"], strict=True):
        assert row["y_m"] == expected["station_y_m"] and row["target_cl"] == expected["target_cl"]
        assert row["deflected"] == expected["deflected"]
        error.append(abs(row["section_cd"] - expected["section_cd"]))
    assert max(error) <= CD_TOLERANCE
    result["parity"] = dict(max_abs_cd=max(error), source_sha256=_digest(strip_file),
                            condition_sha256=_digest(input_file), archived_profile_n=reference["profile_drag_n"],
                            mirrored_reference_profile_n=2 * result["total_profile_n"],
                            signed_profile_delta_n=2 * result["total_profile_n"] - reference["profile_drag_n"])
    return result


def _mh45_replay(reference, study2):
    foil_file = study2 / "docs/studies/fw3-issue-28/sections/sources/mh45-as-built.dat"
    foil = asb.Airfoil("MH45 Fox as built", coordinates=np.loadtxt(foil_file, skiprows=1))
    digest = profile._contour_digest(foil)
    points = reference["points"]
    rows, counts = profile._match_sections((i, foil, digest, row["reynolds"], 0., row["observed_cl"])
                                           for i, row in enumerate(points))
    displayed = []
    for index, obs in enumerate(points):
        row = rows[index]
        cd = row["section_cd"]
        delta = cd - obs["predicted_cd"]
        assert abs(delta) <= CD_TOLERANCE
        err = (cd - obs["observed_cd"]) / obs["observed_cd"]
        assert (abs(err) <= .15) == obs["within_15_percent"]
        displayed.append(dict(**{key: obs[key] for key in ("block", "source_sample", "reynolds",
                                                           "observed_cl", "observed_cd", "primary_cruise")},
                              section_cd=cd, signed_relative_error=err, parity_delta_cd=delta))
    return dict(counts=counts, contour_file=foil_file.name, contour_file_sha256=_digest(foil_file),
                contour_sha256=digest, rows=displayed)


def _launch(prepared):
    folder = ROOT / "fw-launch-b"
    primary = _read(folder / "combined.json")
    window = _read(folder / "window-results.json")
    roll = _read(folder / "window-roll.json")["local_roll"]
    frozen_primary_sha = _digest(folder / "combined.json")
    upper_sha = _digest(folder / "window-results.json")
    raw = {}
    with (folder / "strip-loads.csv").open(newline="") as stream:
        for row in csv.DictReader(stream):
            xyz = [float(row[key]) for key in ("x_le_m", "y_m", "z_le_m")]
            side = "right" if xyz[1] > 0 else "left"
            raw.setdefault(row["source"], []).append(
                (int(float(row["strip_index"])), side, xyz, *map(float, (row[key] for key in
                    ("chord_m", "area_m2", "re_streamwise", "cl"))))
            )
    q = .5 * primary["rho"] * 8**2
    reports = {}
    cases = {case["mode"]: case for case in primary["cases"] if case["speed_ms"] == 8}
    for label in ("full", "steady-cap"):
        case = cases[label]
        state = case["state"]
        for grid in (profile.PRIMARY_WINDOW, profile.SENSITIVITY_WINDOW) if label == "full" else (profile.PRIMARY_WINDOW,):
            result = _table(prepared, raw[state["id"]], pitch=state["pitch_deg"], q=q, window=grid)
            right = result["right_supported"]
            total = result["total_profile_n"]
            use = "primary" if grid == profile.PRIMARY_WINDOW else "sensitivity"
            misses = [row for row in result["rows"] if row["profile_drag_n"] is None]
            fixed_source = [row for row in window["recovered"] if row["id"] == state["id"]]
            excess = (state["forward_n"] - state["induced_n"] - total
                      - primary["weight_n"] * sin(radians(case["path_deg"]))) if total is not None else None
            if label == "full" and use == "primary":
                assert right == 189 and result["supported"] == 378 and excess is None
                assert state.get("axial_error_n") is None and state["profile"]["profile_n"] is None
            elif label == "full":
                assert right == 190 and result["supported"] == 380
                assert abs(excess - fixed_source[0]["axial_error_n"]) < 2e-8
            else:
                assert right == 190 and result["supported"] == 380
                assert abs(state["normal_error_n"]) <= .003 and abs(state["pitch_error_nm"]) <= .0003
                assert abs(excess) <= .01 and abs(excess - state["axial_error_n"]) <= 2e-8
            del result["rows"]
            reports[f"{label}-{use}"] = dict(**result, state_id=state["id"], axial_error_n=excess,
                                             pitch_error_nm=state["pitch_error_nm"],
                                             normal_error_n=state["normal_error_n"], thrust_n=state["thrust_n"],
                                             missing=misses, source_sha256=frozen_primary_sha)
    # A fresh primary lookup after the wider table still must withhold the gap.
    state = cases["full"]["state"]
    repeated = _table(prepared, raw[state["id"]], pitch=state["pitch_deg"], q=q)
    assert repeated["right_supported"] == 189 and repeated["total_profile_n"] is None
    assert repeated["policy"]["sha256"] == reports["full-primary"]["policy"]["sha256"]
    original, corrected = cases["steady-level"], window["steady_level"]
    assert original["status"] == "unresolved" and "axial_error_n" not in original["state"]
    assert "roll_calls" not in corrected and corrected["state"]["id"] != original["state"]["id"]
    assert abs(corrected["state"]["axial_error_n"]) <= .01 and len(roll) == 6
    assert all(item["available"] and abs(item["result"]["roll_residual"]) <= 2e-5 for item in roll)
    reports["level-primary"] = dict(state_id=original["state"]["id"], total_profile_n=None,
                                    axial_error_n=None, source_sha256=frozen_primary_sha,
                                    policy=profile._policy(profile.PRIMARY_WINDOW, legacy_hinge=True),
                                    original_roll_rows=len(original["local_roll"]))
    reports["level-sensitivity"] = dict(state_id=corrected["state"]["id"], source_sha256=upper_sha,
                                        policy=profile._policy(profile.SENSITIVITY_WINDOW, legacy_hinge=True),
                                        axial_error_n=corrected["state"]["axial_error_n"],
                                        thrust_n=corrected["state"]["thrust_n"],
                                        pitch_deg=corrected["state"]["pitch_deg"],
                                        roll_source_sha256=_digest(folder / "window-roll.json"), roll=roll)
    assert reports["full-primary"]["policy"]["sha256"] != reports["full-sensitivity"]["policy"]["sha256"]
    assert reports["level-primary"]["policy"]["sha256"] != reports["level-sensitivity"]["policy"]["sha256"]
    return dict(cases=reports, strip_loads_sha256=_digest(folder / "strip-loads.csv"),
                tolerances=dict(normal_n=.003, pitch_nm=.0003, axial_n=.01))


def _withheld(prepared, native, complete):
    default = profile._strip_geometry
    selected = next(row for row in complete["strips"] if row["side"] == "right" and row["deflected"])
    station = selected["leading_edge_xyz_m"]

    def withhold(geometry, side, xyz, chord, pitch, roll):
        if xyz == station:
            raise ValueError("withheld deflected section geometry")
        return default(geometry, side, xyz, chord, pitch, roll)

    with patch.object(profile, "_strip_geometry", side_effect=withhold):
        result = profile.run_profile(prepared, native)
    budget, coverage = result["drag_budget"], result["coverage"]
    assert result["status"] == "unsupported" and coverage["supported_strips"] == 379
    assert coverage["missing_strip_ids"] == [selected["strip_id"]]
    assert abs(coverage["total_area_m2"] - coverage["supported_area_m2"] - selected["area_m2"]) <= 1e-14
    assert budget["total_drag_n"] is None and budget["profile_drag_n"] is None
    assert not budget["supports_dependent_power"]
    assert abs(complete["drag_budget"]["profile_drag_n"] - budget["known_profile_drag_n"]
               - selected["profile_drag_n"]) <= 1e-14
    assert all(new == old for old, new in zip(complete["strips"], result["strips"], strict=True)
               if old["strip_id"] != selected["strip_id"])
    return dict(coverage=coverage, drag_budget=budget, counts=result["counts"], timing_s=result["timing_s"],
                row=selected)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("design", "capture", "study2", "output"):
        cli.add_argument(key, type=Path)
    options = cli.parse_args()
    setup = perf_counter()
    prepared = prepare_native(options.design, "b19", claf=AVL_CLAF_THICKNESS)
    native = _capture(prepared, options.capture)
    reference_file = ROOT / "fw-drag-b/results.json"
    reference = _read(reference_file)["results"]
    inventory = options.study2 / "docs/studies/fw-study-2/evidence.sha256"
    assert _digest(inventory) == INVENTORY_SHA256
    package_versions = {name: version(name) for name in ("aerosandbox", "neuralfoil", "numpy", "scipy")}
    assert all(package_versions[name] == value for name, value in _read(reference_file)["packages"].items())
    setup_s = perf_counter() - setup
    reports = {}
    for key, trial in [
        ("direct_b19", lambda: profile.run_profile(prepared, native)),
        ("frozen_b19", lambda: _cruise_replay(prepared, reference["b19"], options.study2)),
        ("mh45", lambda: _mh45_replay(reference["mh45"], options.study2)),
    ]:
        timings, first = [], None
        for _ in range(4):
            started = perf_counter()
            current = trial()
            timings.append(dict(wall_s=perf_counter() - started, **current.pop("timing_s", {})))
            assert first is None or first == current
            first = current
        reports[key] = dict(**first, trial_s=timings, warm_median_s=median(t["wall_s"] for t in timings[1:]))
    direct = reports["direct_b19"]
    assert direct["status"] == "complete" and direct["coverage"]["supported_strips"] == 380
    reports["withheld"] = _withheld(prepared, native, direct)
    reports["launch"] = _launch(prepared)
    payload = dict(schema="fw-successor-profile-replay-v1", setup_s=setup_s, fixture=prepared.bindings["input_hashes"],
                   script_sha256=_digest(Path(__file__)), original_reference_sha256=_digest(reference_file),
                   capture_sha256={name: _digest(options.capture / name) for name in CAPTURE},
                   study2_inventory_sha256=INVENTORY_SHA256, profile_script_sha256=_digest(Path(profile.__file__)),
                   machine=dict(python=platform.python_version(), platform=platform.platform(),
                                affinity=sorted(os.sched_getaffinity(0)),
                                threads={key: os.environ.get(key) for key in
                                         ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")}),
                   packages=package_versions,
                   results=reports)
    options.output.write_text(json.dumps(payload, allow_nan=False, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
