"""Study 2 measured MH45 and matched-state installed profile comparison."""

import argparse
from dataclasses import replace
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
from time import perf_counter

import aerosandbox as asb
import numpy as np

from tools.aero29.baseline.freeze import sha256, write_json
from tools.aero29.baseline.w7 import local_inputs
from tools.aero29.cruise.pitch import load_study
from tools.aero29.cruise.replay import thrust_for_drag
from tools.aero29.sections.contour import geometry_delta, kulfan_in_original_frame
from tools.aero29.sections.score import DRAG_WINDOW, attached_branch, errors, match_drag, measured_repeats, observation
from tools.aero29.sections.solvers import Case, XFOIL_SOURCE_SHA256, neuralfoil, write_coordinates, xfoil_pass
from tools.aero29.sections.sources import GEOMETRIES, SOURCES, SOURCE_HASHES, load_sources
from tools.fw_study_1.sections.score_mh45 import DRAG_GRID
from .frames import FoilFrame

GRID = DRAG_GRID
BIN_SHA = "28cb7ffa81ba30fe372d6f6a83f35a0c95df0b9ea119d4ba22d55d5f4da042bd"
BRANCHES = ("positive", "negative")


class PolarRun:
    def __init__(self, executable, root):
        self.exe, self.root = executable, root
        self.records = []

    def xfoil(self, case, coordinates, directions=BRANCHES, *, frame=None):
        directory = self.root / case.identifier
        directory.mkdir(parents=True)
        write_coordinates(directory / "section.dat", case.identifier, coordinates)
        all_rows = {}
        for direction in directions:
            if len(self.records) >= 1024:
                raise RuntimeError("Finite per-strategy XFOIL path allowance exhausted")
            angles = GRID[GRID >= 0] if direction == "positive" else GRID[GRID <= 0][::-1]
            started = perf_counter()
            solver_angles = frame.angles(angles) if frame else angles
            solver_case = replace(case, reynolds=frame.reynolds(case.reynolds)) if frame else case
            rows, status, recovered = xfoil_pass(self.exe, directory, solver_case, solver_angles, direction,
                                                 ("PANE", "PSAV {direction}-panels.dat"))
            if frame:
                rows = {a: frame.to_nominal(rows[normalized])
                        for a, normalized in zip(angles, solver_angles, strict=True) if normalized in rows}
            try:
                panels = np.loadtxt(directory / f"{direction}-panels.dat")
                count = len(panels)
            except (ValueError, OSError):
                count = None
            if count != 160:
                status += " / wrong or missing panel count"
                rows = {}
            all_rows.update({a: row for a, row in rows.items() if a not in all_rows or a != 0})
            self.records.append(dict(case=case.identifier, reynolds=case.reynolds,
                                     solver_reynolds=solver_case.reynolds, solver_angles=solver_angles.tolist(),
                                     direction=direction,
                                     elapsed_s=perf_counter()-started, angles=angles.tolist(), supported=len(rows),
                                     panel_count=count, console_recovered=recovered, status=status,
                                     angles_missing=[a for a in angles if a not in rows]))
        return all_rows


def neural_table(case, foil, stats, *, frame=None):
    started = perf_counter()
    if frame:
        result = frame.solve_neural(GRID, case.reynolds, case.mach, case.ncrit)
        info = "direct_analytic_kulfan"
    else:
        points, info = neuralfoil(case, foil, GRID)
        result = {p["alpha_deg"]: p for p in points if p["status"] == "ok" and p["confidence"] >= .5}
    stats.append(dict(case=case.identifier, reynolds=case.reynolds, elapsed_s=perf_counter()-started,
                      batch=info, usable=len(result), requested=len(GRID)))
    return result


def matched(cl, polar):
    rows = [polar.get(a) for a in GRID]
    return match_drag(cl, GRID, rows, attached_branch(GRID, rows))


def selection(cl, n, deflected=False):
    if deflected:
        return "deflected"
    if .30 <= cl <= .50:
        return "target_band"
    if "predicted_cd" not in n:
        return "missing_confidence_qualified_bracket"
    return "neuralfoil"


def target_directions(alpha):
    if alpha is None or abs(alpha) <= .25:
        return BRANCHES
    return ("positive",) if alpha > 0 else ("negative",)


def classify(measured_cd, fitted_cd, raw_cd, *, solver="XFOIL"):
    if fitted_cd is None or raw_cd is None or measured_cd <= 0:
        return "unresolved_missing_support"
    fit_pass = abs(fitted_cd - measured_cd) <= .15 * measured_cd
    raw_pass = abs(raw_cd - measured_cd) <= .15 * measured_cd
    if fit_pass != raw_pass:
        return ("unresolved_geometry_sensitive" if solver == "XFOIL"
                else "unresolved_model_and_representation_contrast")
    return "pass" if fit_pass else "fail"


def run_mh45(strategy, exe, out, foil, blocks, *, normalized=False):
    started = perf_counter()
    run = PolarRun(exe, out / "native")
    points, batches = [], []
    fit, normalization = kulfan_in_original_frame(foil)
    frame = FoilFrame.from_foil(foil) if normalized else None
    ready = perf_counter()
    for block in blocks:
        case = Case("mh45-drag", block.key, "C. Fox MH45", block.reynolds)
        observations = [observation(block, "ascending", i) for i in block.branches()["ascending"]
                        if DRAG_WINDOW[0] <= block.readings[i, 0] <= DRAG_WINDOW[1]]
        normals, selectors = {}, {}
        if strategy == "C":
            nfoil = neural_table(case, foil, batches, frame=frame)
            for obs in observations:
                index = obs["source_sample"]
                normal = matched(obs["observed_cl"], nfoil)
                normals[index] = normal
                selectors[index] = selection(obs["observed_cl"], normal)
            directions = set(dirn for index, chosen in selectors.items() if chosen != "neuralfoil"
                             for dirn in target_directions(normals[index].get("predicted_alpha_deg")))
        else:
            directions = set(BRANCHES)
        if directions:
            geometry = foil if strategy == "raw" else fit
            if frame:
                geometry = frame.raw if strategy == "raw" else frame.fitted_unit_chord()
            native = run.xfoil(case, geometry.coordinates, tuple(b for b in BRANCHES if b in directions), frame=frame)
        else:
            native = {}
        for obs in observations:
            index, cl = obs["source_sample"], obs["observed_cl"]
            chosen = selectors.get(index, "all_xfoil" if strategy == "A" else "raw_geometry_control")
            result = normals[index] if chosen == "neuralfoil" else matched(cl, native)
            points.append(dict(obs, **result, selection=chosen,
                               solver="NeuralFoil" if chosen == "neuralfoil" else "XFOIL",
                               status="matched" if "predicted_cd" in result else "unresolved",
                               primary_cruise=bool(.20 <= cl <= .6 and obs["observed_cd"] > 0)))
    report = dict(points=points, native_paths=run.records, neuralfoil_batches=batches,
                  measured_wake={block.key: measured_repeats(block) for block in blocks},
                  native_unique_paths=len(run.records), all_native_attempts=len(run.records),
                  normalization=normalization, geometry_delta=geometry_delta(foil, fit),
                  prepare_s=ready-started, numerical_s=perf_counter()-ready)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "result.json", report)
    return dict(strategy=strategy, wall_s=perf_counter()-started, numeric=report)


def reduce_mh45(a, c, raw):
    rows = []
    for point, hybrid, closed in zip(a["points"], c["points"], raw["points"], strict=True):
        identity = (point["block"], point["source_sample"])
        if any((row["block"], row["source_sample"]) != identity for row in (hybrid, closed)):
            raise ValueError("Physical score rows do not share the same original source identity")
        measured = point["observed_cd"]
        items = {}
        for name, row in (("A", point), ("C", hybrid), ("raw", closed)):
            error = None if "predicted_cd" not in row else row["predicted_cd"] - measured
            items[name] = dict(prediction=row.get("predicted_cd"), matched_alpha_deg=row.get("predicted_alpha_deg"),
                               Cd_error=error, relative_error=error / measured if error is not None else None,
                               selection=row["selection"], supported=error is not None,
                               geometry_guarded_score=classify(measured, row.get("predicted_cd"),
                                                               closed.get("predicted_cd"), solver=row["solver"]) if name != "raw" else None,
                               numerical_15_percent_pass=bool(abs(error) <= .15 * measured) if error is not None else None)
        rows.append(dict(measured_cl=point["observed_cl"], measured_alpha=point["alpha_deg"],
                         observed_cd=measured, cruise=point["primary_cruise"], block=point["block"],
                         source=point["source_run"], source_sample=point["source_sample"],
                         wakes=[point[f"wake{i}_cd"] for i in range(1, 5)],
                         wake_range_cd=point["wake_cd_range"],
                         paired=items["A"]["supported"] and items["C"]["supported"], **items))
    blocks = {}
    for block in dict.fromkeys(row["block"] for row in rows):
        eligible = [row for row in rows if row["block"] == block]
        paired = [row for row in eligible if row["paired"]]
        cruise = [row for row in eligible if row["cruise"]]
        blocks[block] = dict(eligible=len(eligible), paired=len(paired), meets_paired_coverage=len(paired) >= .8 * len(eligible),
                             cruise_cases=len(cruise), per_strategy={
             name: dict(common_errors=errors([row[name]["Cd_error"] for row in paired if row[name]["supported"]]),
                        within_15_percent=sum(row[name]["geometry_guarded_score"] == "pass" for row in cruise),
                        primary_errors_missing=sum(not row[name]["supported"] for row in cruise),
                        geometry_changes=sum(row[name]["geometry_guarded_score"] == "unresolved_geometry_sensitive"
                                             for row in eligible),
                        joint_model_and_representation_changes=sum(
                            row[name]["geometry_guarded_score"] == "unresolved_model_and_representation_contrast"
                            for row in eligible),
                        geometry_missing=sum(row[name]["geometry_guarded_score"] == "unresolved_missing_support"
                                             for row in eligible),
                        raw_support_differs=sum(row[name]["supported"] != row["raw"]["supported"] for row in eligible))
             for name in ("A", "C")
        })
    return dict(rows=rows, blocks=blocks)


def installed_input(frozen, strip_csv, details_json):
    manifest, study, model = load_study(frozen)
    details = json.loads(details_json.read_text())
    if details["archive_sha256"] != manifest["archive_sha256"]:
        raise ValueError("B19 installed strip geometry does not match the prepared archive")
    return study, model, details, np.genfromtxt(strip_csv, delimiter=",", names=True)


def installed_geometry(study, details, strips):
    wing = study.avl.airplane.wings[0]
    controls = local_inputs(wing, strips["y_m"], details["equilibrium"]["pitch_deg"])
    result = {}
    for foil, surfaces, indices in controls.groups:
        effective = foil
        for surface in surfaces:
            effective = effective.add_control_surface(surface.deflection, surface.hinge_point,
                                                      modify_polars=False)
        fit, _ = kulfan_in_original_frame(effective)
        for index in indices:
            result[int(index)] = (effective, fit, tuple((surf.deflection, surf.hinge_point) for surf in surfaces))
    return result


def run_installed(strategy, exe, out, study, model, details, strips, *, normalized=False):
    started = perf_counter()
    geometry = installed_geometry(study, details, strips)
    run = PolarRun(exe, out / "native")
    points, batches = [], []
    baseline = details["equilibrium"]
    condition = details["case"]
    speed, cg, alpha = condition["speed"], condition["cg"], baseline["alpha_deg"]
    q = .5 * model.atmosphere.rho * speed**2
    ready = perf_counter()
    for idx, strip in enumerate(strips):
        cl, area, re = map(float, [strip["section_cl"], strip["area_m2"], strip["reynolds"]])
        geometry_id = f"b19-starboard-{int(strip['strip_index']):03d}"
        effective, fit, controls = geometry[idx]
        deflected = any(abs(surface[0]) > 1e-8 for surface in controls)
        frame = FoilFrame.from_foil(effective) if normalized else None
        case = Case("installed-cruise", geometry_id, "b19-finned", re if frame else int(np.rint(re)))
        reason = "all_xfoil"
        if strategy == "C":
            matched_nf = matched(cl, neural_table(case, effective, batches, frame=frame))
            reason = selection(cl, matched_nf, deflected)
        if reason == "neuralfoil":
            prediction = matched_nf
        else:
            directions = BRANCHES if strategy == "A" else target_directions(matched_nf.get("predicted_alpha_deg"))
            panel_input = frame.fitted_unit_chord() if frame else fit
            prediction = matched(cl, run.xfoil(case, panel_input.coordinates, directions, frame=frame))
        cd = prediction.get("predicted_cd")
        points.append(dict(station_y_m=float(strip["y_m"]), area_m2=area, reynolds=re,
                           command=controls, deflected=bool(deflected), fit_trailing_edge=fit.TE_thickness(),
                           tip_blend_or_fin=bool(strip["tip_blend_or_fin"]), target_cl=cl,
                           geometry_id=geometry_id, section_cd=cd, prior_effective_angle_cd=float(strip["section_cd"]),
                           known_drag_n=None if cd is None else 2 * q * area * cd,
                           selection=reason, **prediction))
    out.mkdir(parents=True, exist_ok=True)
    report = dict(points=points, native_paths=run.records, neuralfoil_batches=batches,
                  preparation_s=ready-started, numerical_s=perf_counter()-ready,
                  native_unique_paths=len(run.records), all_native_attempts=len(run.records))
    write_json(out / "result.json", report)
    return dict(strategy=strategy, wall_s=perf_counter()-started, numeric=report)


def installation_summary(a, c, study, model, trim, strips):
    baseline = trim["equilibrium"]
    condition = trim["case"]
    source_drag = 2 * float(strips["profile_drag_per_strip_N"].sum())
    trefftz = baseline["drag_n"] - source_drag
    common = [i for i, (pa, pc) in enumerate(zip(a["points"], c["points"], strict=True))
              if pa["known_drag_n"] is not None and pc["known_drag_n"] is not None]
    methods = {}
    for method, data in (("A", a), ("C", c)):
        points = data["points"]
        areas = np.asarray([p["area_m2"] for p in points])
        good = [j for j, p in enumerate(points) if p["section_cd"] is not None]
        partial_drag = sum(points[k]["known_drag_n"] for k in good)
        answer = dict(complete_strip_count=len(good), total_strips=len(points), complete_area_fraction=areas[good].sum()/areas.sum(),
                      common_strip_count=len(common), common_area_fraction=areas[common].sum()/areas.sum(),
                      common_profile_drag_n=sum(points[k]["known_drag_n"] for k in common),
                      supported_partial_profile_drag_n=partial_drag, power_status="unresolved",
                      groups={group: dict(supported=sum(p["section_cd"] is not None for p in points if matches(p)),
                                          count=sum(matches(p) for p in points))
                              for group, matches in (("deflected", lambda p: p["deflected"]),
                                                     ("tip_blend_fin", lambda p: p["tip_blend_or_fin"]))})
        methods[method] = answer
        if len(good) == len(points):
            total = trefftz + partial_drag
            speed, cg, alpha = condition["speed"], condition["cg"], baseline["alpha_deg"]
            try:
                answer.update(total_drag_n=total, power_status="resolved",
                              power=thrust_for_drag(study, model, speed, cg, alpha, total))
            except (ValueError, RuntimeError) as error:
                answer.update(total_drag_n=total, power_status="unresolved", power_error=str(error))
    speed, cg, alpha = condition["speed"], condition["cg"], baseline["alpha_deg"]
    change = methods["C"]["common_profile_drag_n"] - methods["A"]["common_profile_drag_n"]
    sensitivity = dict(classification="post_hoc_fixed_state_common_subset_only", delta_drag_n=change,
                       common_strip_count=len(common), held_outside_support=True,
                       support="Common profile-drag delta applied to the supported streamwise NeuralFoil budget")
    try:
        nominal = thrust_for_drag(study, model, speed, cg, alpha, baseline["drag_n"])
        shifted = thrust_for_drag(study, model, speed, cg, alpha, baseline["drag_n"] + change)
        sensitivity.update(baseline=nominal, shifted=shifted, changes={
            key: shifted[key] - nominal[key] for key in ("thrust_N", "electrical_power_W", "chemical_power_W",
                                                        "endurance_min")})
    except (ValueError, RuntimeError) as error:
        sensitivity.update(reason=str(error), status="unresolved")
    return dict(methods=methods, induced_trefftz_n=trefftz, prior_streamwise_profile_n=source_drag,
                prior_streamwise_total_n=baseline["drag_n"], prior_operating_point=baseline["power"],
                common_subset_sensitivity=sensitivity)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--profile", choices=("mh45", "installed"), required=True)
    cli.add_argument("--xfoil", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--frozen", type=Path)
    cli.add_argument("--strips", type=Path)
    cli.add_argument("--installation", type=Path)
    cli.add_argument("--normalized-check", action="store_true",
                     help="Run one corrected common-frame pair, preserving original timing comparisons")
    args = cli.parse_args()
    exe = args.xfoil.resolve(strict=True)
    if sha256(exe) != BIN_SHA:
        raise ValueError("XFOIL executable differs from the Study 1 pinned build")
    args.out.mkdir(parents=True)
    setup_started = perf_counter()
    if args.profile == "mh45":
        blocks = [block for block in load_sources() if block.kind == "drag"]
        foil = asb.Airfoil("MH45 Fox as built", coordinates=np.loadtxt(SOURCES / GEOMETRIES["as-built"], skiprows=1))
        setup = (foil, blocks)
        solve = run_mh45
    else:
        setup = installed_input(args.frozen, args.strips, args.installation)
        solve = run_installed
    input_s = perf_counter() - setup_started
    raw = (solve("raw", exe, args.out / "raw-control", *setup, normalized=args.normalized_check)
           if args.profile == "mh45" else None)
    timings = []
    for trial in range(1 if args.normalized_check else 4):
        data = {}
        for strategy in (("A", "C") if trial % 2 == 0 else ("C", "A")):
            results = solve(strategy, exe, args.out / f"trial-{trial}-{strategy}", *setup,
                            normalized=args.normalized_check)
            data[strategy] = results
            print(f"{args.profile} {trial} {strategy} {results['wall_s']:.3f}s "
                  f"({results['numeric']['native_unique_paths']} paths)", flush=True)
        a, c = (data[method]["numeric"] for method in ("A", "C"))
        score = reduce_mh45(a, c, raw["numeric"]) if args.profile == "mh45" else installation_summary(a, c, *setup)
        timings.append(dict(trial=trial, order=list(data), stage="cold" if trial == 0 else "warm",
                            seconds={method: result["wall_s"] for method, result in data.items()},
                            attempts={method: result["numeric"]["all_native_attempts"] for method, result in data.items()},
                            A_to_C_fraction_saved=1 - data["C"]["wall_s"] / data["A"]["wall_s"]))
        write_json(args.out / "study.json", dict(profile=args.profile, scores=score, timings=timings,
                   normalization_mode="common_unit_chord" if args.normalized_check else "original_coordinates",
                   provenance=dict(xfoil_sha256=BIN_SHA, xfoil_source_sha256=XFOIL_SOURCE_SHA256,
                                   input_setup_s=input_s, affinities=sorted(os.sched_getaffinity(0)),
                                   kernel=platform.release(), python=platform.python_version(),
                                   packages={name: version(name) for name in ("aerosandbox", "neuralfoil", "numpy", "scipy")},
                                   measured_input_sha256=SOURCE_HASHES if args.profile == "mh45" else None,
                                   installed_strip_sha256=sha256(args.strips) if args.strips else None,
                                   installation_sha256=sha256(args.installation) if args.installation else None)))


if __name__ == "__main__":
    main()




