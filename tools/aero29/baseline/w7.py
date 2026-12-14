"""Compare B19's original W7 loading fit with experimental AVL strip limits."""

import argparse
import subprocess
from dataclasses import replace
from functools import cache
import json
from pathlib import Path

from .replay import _record
import aerosandbox.numpy as asb_np
import numpy as np
from scipy.optimize import brentq
from scipy.signal import find_peaks

from planeopt import aero
from planeopt.atmosphere import Atmosphere
from planeopt.mvp_candidate import read_candidate
from planeopt.mvp_fw_checks import GRAVITY, finish_wing_stall, prepare_wing_stall

from .freeze import MANIFEST, unpack, write_json
from .solvers import run_avl, write_strips


def local_inputs(wing, stations, pitch):
    """Blend the exported sections and apply active-interval elevons."""
    sections = wing.xsecs
    section_y = np.array([xsec.xyz_le[1] for xsec in sections])
    indices = np.searchsorted(section_y, stations, side="right") - 1
    if np.any(indices < 0) or np.any(indices >= len(sections) - 1):
        raise ValueError("Requested polar station lies beyond its wing section data")
    foils = []
    surfaces = []
    for y, index in zip(stations, indices, strict=True):
        a, b = sections[index:index + 2]
        fraction = (y - a.xyz_le[1]) / (b.xyz_le[1] - a.xyz_le[1])
        foils.append(a.airfoil.blend_with_another_airfoil(airfoil=b.airfoil, blend_fraction=fraction))
        controls = [surface.copy() for surface in a.control_surfaces]
        for surface in controls:
            surface.deflection = pitch
        surfaces.append(controls)
    return aero._SectionFoilPolars(foils, surfaces)


def _section_peaks(y, ratio):
    local = find_peaks(ratio)[0]
    indices = np.unique(np.r_[0, local, len(y) - 1])
    order = indices[np.argsort(ratio[indices])[::-1]]
    return [{"y_m": float(y[i]), "utilization": float(ratio[i])} for i in order[:5]]


def first_limit(stations, cl_samples, strip_cl, re_length_m, mach_projection, polars, air, mass_kg,
                s_ref, section_factor, hinge_mid, semispan, *, case, out):
    """Apply the 0°/4° W7 fit and production's NeuralFoil limit/speed bracket."""
    cl0, cl4 = cl_samples
    if cl4 <= cl0:
        raise ValueError("W7 needs increasing attached-flow lift across the two samples")
    slope = (strip_cl[1] - strip_cl[0]) / (cl4 - cl0)
    basic = strip_cl[0] - slope * cl0
    sound = float(air.asb().speed_of_sound())
    unit_speed = np.sqrt(2 * mass_kg * GRAVITY / (air.rho * s_ref))
    alpha_grid = np.arange(-20., 24.01, .25)

    @cache
    def state(speed):
        aircraft_cl = (unit_speed / speed)**2
        local = basic + slope * aircraft_cl
        re = air.reynolds(speed, re_length_m)
        limits = polars.lift(alpha_grid, re, speed / sound * mach_projection).max(axis=1)
        if not np.isfinite(limits).all() or np.any(limits <= 0):
            raise ValueError("NeuralFoil returned an invalid positive lift limit")
        return aircraft_cl, local, re, limits

    results = []
    for factor_scale in (.9, 1., 1.1):
        factor = section_factor * factor_scale

        def residual(speed):
            _, local, _, limits = state(speed)
            return float(np.max(local / (factor * limits))) - 1

        speed = brentq(residual, .3 * unit_speed, 3. * unit_speed, xtol=1e-5)
        aircraft_cl, local, re, limits = state(speed)
        ratio = local / (factor * limits)
        order = np.flatnonzero(ratio >= np.max(ratio) - 1e-10)
        critical = int(order[0])
        peak_y = float(stations[critical])
        eta = peak_y / semispan
        hinge_utilization = float(np.interp(hinge_mid, stations, ratio))
        path = out / f"{case}-factor{factor_scale:g}.csv"
        write_strips(path, dict(y_m=stations, cl_basic=basic, cl_slope=slope, cl_at_limit=local,
                               re_at_limit=re, cl_max=limits, utilization=ratio))
        results.append(dict(
            case=case, factor_scale=factor_scale, section_factor=factor, v_stall_m_s=speed,
            lift_coefficient_at_first_limit=aircraft_cl, critical_y_m=peak_y, critical_eta=eta,
            peaks=_section_peaks(stations, ratio), hinge_mid_utilization=hinge_utilization,
            hinge_mid_reserve=1 - hinge_utilization, launch_speed_m_s=1.2 * speed,
            strip_file=path.name,
        ))
    return results, basic, slope


def with_prediction_evidence(row, run_summaries):
    """Label the model threshold arithmetic separately from evidence for a decision."""
    speed = row["v_stall_m_s"]
    root_cl = row["lift_coefficient_at_first_limit"]
    fit_speeds = [sample["speed_m_s"] for sample in run_summaries[:2]]
    fit_cls = [sample["CL"] for sample in run_summaries[:2]]
    tested_cls = [sample["CL"] for sample in run_summaries]
    tested_speeds = [sample["speed_m_s"] for sample in run_summaries]
    cl_inside = min(tested_cls) <= root_cl <= max(tested_cls)
    speed_inside = min(tested_speeds) <= speed <= max(tested_speeds)
    return dict(
        row, evaluation_status="model_sensitivity_only", decision_status="insufficient_evidence",
        launch_approval_status="not_assessed", cg_approval_status="not_assessed",
        numerical_threshold_checks={
            "first_limit_m_s_le_8": speed <= 8.,
            "first_station_semispan_fraction_le_0_60": row["critical_eta"] <= .6,
            "elevon_mid_utilization_le_0_90": row["hinge_mid_utilization"] <= .9,
            "launch_model_m_s_le_10": row["launch_speed_m_s"] <= 10.,
            "cruise_12_m_s_above_model_first_limit": 12. > speed,
        },
        load_coverage={
            "fit_angles_deg": [sample["alpha_deg"] for sample in run_summaries[:2]],
            "fit_CL": fit_cls,
            "fit_speed_m_s": fit_speeds[0],
            "tested_angles_deg": sorted(sample["alpha_deg"] for sample in run_summaries),
            "tested_CL_bounds": [min(tested_cls), max(tested_cls)],
            "tested_speed_m_s_bounds": [min(tested_speeds), max(tested_speeds)],
            "root_CL_status": "within_tested_band" if cl_inside else "outside_tested_band",
            "root_speed_status": "within_tested_band" if speed_inside else "outside_tested_band",
            "root_speed_delta_from_fit_m_s": speed - fit_speeds[0],
        },
        section_polar_basis=(
            "native_AVL_FS_cl_norm_with_approximate_geometric_quarter_chord_Re_and_Mach"
            if row["case"].endswith("-cl_norm") else "native_AVL_FS_cl_with_streamwise_Re_and_Mach"
        ),
    )


def experimental_results(predictions, holdout):
    return dict(schema_version=2, scope="W7 model sensitivity and threshold arithmetic",
                predictions=predictions, holdout=holdout)


def _take_p03(p03, solver, alpha):
    name = f"b19-bare-{solver}-alpha{alpha:g}"
    return (json.loads((p03 / f"{name}.json").read_text()),
            np.genfromtxt(p03 / f"{name}-strips.csv", delimiter=",", names=True))


def check_production_load_fit(baseline, frozen):
    """Recover the native W7 linear fit from the physically same P03 samples."""
    (lo, strip_lo), (hi, strip_hi) = [_take_p03(baseline, "ll16", alpha) for alpha in (0, 4)]
    if np.max(np.abs(strip_lo["y_m"] - strip_hi["y_m"])) > 1e-11:
        raise ValueError("LL samples use different strip locations")
    slope = (strip_hi["section_cl"] - strip_lo["section_cl"]) / (hi["CL"] - lo["CL"])
    basic = strip_lo["section_cl"] - lo["CL"] * slope
    order = np.argsort(frozen["stations_y"])
    if not np.allclose(np.array(frozen["stations_y"])[order], strip_lo["y_m"], rtol=0., atol=1e-11):
        raise ValueError("Frozen W7 strips do not match the rebuilt LL mesh")
    return {
        "evidence_version": "P08-v1-load-fit-only",
        "saved_first_limit_m_s": frozen["v_stall_ms"],
        "saved_first_y_m": frozen["critical_y"],
        "saved_first_eta": frozen["critical_semispan_fraction"],
        "saved_mid_elevon_utilization": frozen["elevon_section_lift_fraction"],
        "max_abs_fit_additional_difference": float(np.max(np.abs(slope - np.array(frozen["stations_cl_additional"])[order]))),
        "max_abs_fit_basic_difference": float(np.max(np.abs(basic - np.array(frozen["stations_cl_basic"])[order]))),
        "fit_input_CL": [lo["CL"], hi["CL"]],
    }


def check_production_peak_polars(candidate, baseline, air, frozen):
    """Freshly evaluate the archived production root at its leading load regions."""
    _, sample = _take_p03(baseline, "ll16", 0)
    wing = candidate.bare_airplane.wings[0].subdivide_sections(16, asb_np.cosspace)
    section_y = np.array([sec.xyz_le[1] for sec in wing.xsecs])
    y = np.asarray(frozen["stations_y"])
    utilization = np.asarray(frozen["ratios_at_stall"])
    first = int(np.argmax(utilization + np.where(y > 0, 0., -2.)))
    outer = int(np.argmax(utilization + np.where(y > .15, 0., -2.)))
    hinge = int(np.argmin(np.abs(y - frozen["elevon_mid_y_m"])))
    rows = []
    for i in (first, outer, hinge):
        k = np.searchsorted(section_y, y[i], side="right") - 1
        first_section, second_section = wing.xsecs[k:k + 2]
        foil = first_section.airfoil.blend_with_another_airfoil(
            airfoil=second_section.airfoil, blend_fraction=.5,
        )
        j = int(np.argmin(np.abs(sample["y_m"] - y[i])))
        effective_c = sample["effective_chord_m"][j]
        speed = frozen["v_stall_ms"]
        mach = speed / air.asb().speed_of_sound() * sample["projected_speed_fraction"][j]
        re = air.reynolds(speed, effective_c)
        polar = foil.get_aero_from_neuralfoil(
            alpha=np.arange(-20., 24.01, .25), Re=re, mach=mach, model_size=aero.NEURALFOIL_MODEL_SIZE,
            control_surfaces=first_section.control_surfaces,
        )
        cl_max = float(np.max(polar["CL"])) * frozen["section_factor"]
        expected_limit = frozen["stations_cl_max"][i]
        rows.append(dict(y_m=float(y[i]), reynolds=float(re),
                         reproduced_cl_max=cl_max, saved_cl_max=expected_limit,
                         section_limit_abs_difference=abs(cl_max - expected_limit),
                         archived_utilization=float(utilization[i]),
                         verified_utilization=frozen["stations_cl_at_stall"][i] / cl_max))
    return rows


def _working_arrays(runs, tip):
    # Mask both the opposite half and the fins. Their induction still contributes
    # to the fit, and the oncoming wing force uses total aircraft CL.
    right = (runs[0].strips["y_m"] > 0) & (runs[0].strips["y_m"] < tip)
    columns = [{key: values[right] for key, values in run.strips.items()} for run in runs]
    for run in columns[1:]:
        if not np.array_equal(columns[0]["y_m"], run["y_m"]):
            raise ValueError("AVL sweep used different strip grids")
    return columns


def evaluate_avl(name, candidate, plane, air, run_states, *, mass_kg, factor, hinge_mid, tip, pitch, output,
                 section_results, holdout_results):
    samples = _working_arrays(run_states, tip)
    s0, s4 = samples[:2]
    y = s0["y_m"]
    polar = local_inputs(plane.wings[0], y, pitch)
    CL0, CL4 = [run.summary["CL"] for run in run_states[:2]]
    for key in ("cl", "cl_norm"):
        if key == "cl":
            re_length = s0["chord_m"]
            mach_projection = np.ones(len(y))
        else:
            mach_projection = s0["v_perp_ratio"]
            re_length = s0["chord_perp_m"] * mach_projection
        limits, basic, slope = first_limit(
            y, (CL0, CL4), (s0[key], s4[key]), re_length, mach_projection, polar, air, mass_kg,
            plane.s_ref, factor, hinge_mid, tip, case=f"{name}-{key}", out=output,
        )
        summaries = [run.summary for run in run_states]
        section_results.extend(with_prediction_evidence(row, summaries) for row in limits)
        for state, measured in zip(run_states[2:], samples[2:], strict=True):
            predicted = basic + slope * state.summary["CL"]
            error = predicted - measured[key]
            widths = measured["right_m"] - measured["left_m"]
            holdout_results.append(dict(
                case=f"{name}-{key}", angle_deg=state.summary["alpha_deg"], aircraft_CL=state.summary["CL"],
                strip_mae=float(np.average(np.abs(error), weights=widths)),
                strip_max_abs_error=float(np.max(np.abs(error))),
                strip_signed_bias=float(np.average(error, weights=widths)),
                scope="Prediction of an excluded native AVL state; physical separation is unresolved.",
            ))
        write_json(output / "w7-experimental.json", experimental_results(section_results, holdout_results))


def plot_utilization(output, frozen, records):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(9.5, 4.8), constrained_layout=True)
    y = np.array(frozen["stations_y"])
    ratio = np.array(frozen["ratios_at_stall"])
    right = np.argsort(y)[-len(y)//2:]
    ax.plot(y[right] * 1000, ratio[right], label="Production LL / original W7")
    for row in records:
        if row["factor_scale"] != 1 or "bare-neutral" not in row["case"]:
            continue
        data = np.genfromtxt(output / row["strip_file"], delimiter=",", names=True)
        ax.plot(data["y_m"] * 1000, data["utilization"], label=row["case"].replace("bare-neutral-", "AVL "))
    ax.axhline(1, color="#252525", linewidth=.8)
    ax.axvline(frozen["elevon_mid_y_m"] * 1000, color="#74666d", linestyle=":", linewidth=1, label="Elevon midpoint")
    ax.set(xlabel="Starboard span station (mm)", ylabel="Section lift / modelled section limit",
           title="B19 operating at each method's predicted first-section limit")
    ax.grid(alpha=.2)
    ax.legend()
    fig.savefig(output / "b19-w7-utilization.png", dpi=160)
    plt.close(fig)


def main(args):
    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    manifest = json.loads(MANIFEST.read_text())
    condition = manifest["issue_baseline"]
    bundle = args.bundle or unpack(out / "frozen")
    candidate = read_candidate(bundle)
    frozen = json.loads((bundle.parents[4] / "result.json").read_text())
    frozen = next(row for row in frozen["categories"] if row["id"] == "stall")["evidence"][0]["detail"]
    mass_kg = condition["mass_kg"]
    air = Atmosphere.from_provenance(condition["atmosphere"])
    tip = manifest["geometry"]["bare_semispan_m"]
    half_control = candidate.manifest["elevons"]["elevon_right"]["guide_interval_mm"]
    hinge_mid = sum(half_control) / 2000
    cg = manifest["cruise_reference"]["forward_grid_power_off"]["cg_xyz_m"]
    pitch = manifest["cruise_reference"]["forward_grid_power_off"]["deflection_deg"]
    native = check_production_load_fit(args.p03, frozen)
    native["evidence_version"] = "P08-v2-load-fit-and-three-peak-polar-checks"
    native["fresh_peak_polars_at_saved_root"] = check_production_peak_polars(candidate, args.p03, air, frozen)
    write_json(out / "w7-native-fit-check.json", native)
    if args.native_check_only:
        return False
    if args.native_replay:
        prepared = prepare_wing_stall(candidate.bare_airplane, mass_kg, air, np.array(half_control) / 1000,
                                      section_factor=condition["section_factor"])
        results = []
        for factor in (.9, 1., 1.1):
            modified = replace(prepared, loading=replace(prepared.loading, section_factor=factor))
            results.append(finish_wing_stall(modified))
            write_json(out / "w7-native-replay.json", results)
    section_results, holdout_results, failures = [], [], []
    for name, plane, command in [
        ("bare-neutral", candidate.bare_airplane, 0.),
        ("bare-cruise-command", candidate.bare_airplane, pitch),
        ("finned-neutral", candidate.airplane, 0.),
        ("finned-cruise-command", candidate.airplane, pitch),
    ]:
        if args.bare_neutral_only and name != "bare-neutral":
            continue
        try:
            runs = run_avl(candidate, plane, air, condition["speed_m_s"], (0., 4., 2., 6., 8.),
                           command, cg, args.avl, out / name)
            for run in runs:
                _record(out, f"{name}-alpha{run.summary['alpha_deg']:g}", run)
            evaluate_avl(name, candidate, plane, air, runs, mass_kg=mass_kg, factor=condition["section_factor"],
                         hinge_mid=hinge_mid, tip=tip, pitch=command, output=out,
                         section_results=section_results, holdout_results=holdout_results)
        except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
            failures.append(dict(case=name, reason=str(error)))
            write_json(out / "w7-failures.json", failures)
            print(f"{name} failed: {error}", flush=True)
    plot_utilization(out, frozen, section_results)
    return bool(failures)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--avl", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--p03", type=Path, required=True)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--native-replay", action="store_true")
    parser.add_argument("--native-check-only", action="store_true")
    parser.add_argument("--bare-neutral-only", action="store_true")
    raise SystemExit(main(parser.parse_args()))
