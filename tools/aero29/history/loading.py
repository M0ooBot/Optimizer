"""Compare fixed-angle and matched-lift loading on the historical wing shapes."""

import argparse
import csv
from dataclasses import dataclass, replace
import json
from pathlib import Path
from types import MethodType

import numpy as np

from planeopt import aero
from planeopt.atmosphere import Atmosphere
from planeopt.mvp_candidate import read_candidate
from planeopt.mvp_fw_checks import GRAVITY

from tools.aero29.history.replay_w7 import audit_stations, hinge_interval
from tools.aero29.baseline.solvers import _instrumented_ll, run_avl
from tools.aero29.history.sweep_sections import swept_candidate


@dataclass(frozen=True)
class Case:
    name: str
    candidate: object
    mass_kg: float
    atmosphere: Atmosphere
    cg_xyz_m: tuple
    archive: dict


def load_case(name, archive):
    result = json.loads((archive / "result.json").read_bytes())
    path = archive / "inputs" / "designs" / "flying-wing-1" / "geometry" / result["revision"]
    candidate = read_candidate(path)
    if candidate is None:
        raise ValueError(f"Cannot load frozen candidate at {path}")
    if name in ("c4", "c5"):
        launch = result["flight_evidence"]["warm"]["cases"]["pack_forward launch"]["off"]
        mass_kg = launch["mass_kg"]
        cg = launch["cg_xyz_m"]
        atmosphere = result["comparison_conditions"]["atmospheres"]["warm_day"]
    else:
        guard = result["cg_screen"]["stall_guard"]
        mass_kg, atmosphere = guard["mass_kg"], guard["atmosphere"]
        cg = (0., 0., 0.)
    return Case(name, candidate, mass_kg, Atmosphere.from_provenance(atmosphere), tuple(cg), result)


def planned(historical_c4, historical_c5, current_b19):
    c4 = load_case("c4", historical_c4)
    c5 = load_case("c5", historical_c5)
    b19 = load_case("b19", current_b19)
    for case in (c4, c5, b19):
        yield case
        if case.name != "c5":
            yield Case(case.name + "-sweep-only", swept_candidate(case.candidate, -0.14),
                       case.mass_kg, case.atmosphere, case.cg_xyz_m, case.archive)


def geometry(case, fins):
    candidate = case.candidate
    return candidate.airplane if fins else candidate.bare_airplane


def ll_state(plane, speed, atmosphere, alpha, pitch, strips):
    deflected = plane.with_control_deflections({"elevon": pitch})
    model = aero._lifting_line_model(
        deflected, speed, alpha, atmosphere=atmosphere, spanwise_resolution=strips,
    )
    model.wing_aerodynamics = MethodType(_instrumented_ll(), model)
    output = aero._run_ll_model(model)
    wind_lift = np.array([-np.sin(np.deg2rad(alpha)), 0, np.cos(np.deg2rad(alpha))])
    inviscid, profile, *_ = model.study_trace
    force_n = (inviscid + profile) @ wind_lift
    projected_error = float(force_n.sum() - output["L"])
    if abs(projected_error) > 1e-7:
        raise ValueError(f"LL panel forces do not close to aircraft wind-axis lift: {projected_error}")
    foils = np.empty(len(model.airfoils), dtype=object)
    foils[:] = model.airfoils
    controls = np.empty(len(model.control_surfaces), dtype=object)
    controls[:] = model.control_surfaces
    sample = aero._SectionLoadSample(
        foils, controls, model.normal_directions, model.chords,
        model.op_point.mach(), model.steady_freestream_velocity, model.steady_freestream_direction,
        model.local_forward_direction, model.vortex_bound_leg, np.ravel(model.vortex_strengths), model.areas,
    )
    left = model.front_left_vertices[:, 1]
    right = model.front_right_vertices[:, 1]
    if np.any(right <= left):
        raise ValueError("LL strips need positive projected span")
    return {
        "alpha_deg": alpha,
        "pitch_deg": pitch,
        "cl": float(output["CL"]),
        "lift_n": float(output["L"]),
        "lt": left,
        "rt": right,
        "f": force_n,
        "section_q_normal_projection": -sample.forward_directions @ sample.freestream_direction,
        "section_cl": sample.section_lift(slice(None)),
        "section_chord_m": sample.chords,
        "incidence_deg": np.degrees(np.arcsin(np.clip(sample.normals @ sample.freestream_direction, -1., 1.))),
        "closure_n": projected_error,
    }, sample


def overlap(left, right, force, band_left, band_right):
    length = np.maximum(0., np.minimum(right, band_right) - np.maximum(left, band_left))
    return float((length / (right - left)) @ force)


def state_totals(left, right, force, lift, semispan):
    bounds = (0.05, 0.15, 0.6 * semispan)
    pair = [overlap(left, right, force, -edge, edge) for edge in bounds]
    outer_core = overlap(left, right, force, -semispan, semispan)
    lhs = overlap(left, right, force, float(min(left)), 0.)
    rhs = overlap(left, right, force, 0., float(max(right)))
    denominator = lift if abs(lift) >= .05 else None
    return {
        "within_50_mm_n": pair[0],
        "within_150_mm_n": pair[1],
        "inner_60pct_semispan_n": pair[2],
        "outer_40pct_main_n": outer_core - pair[2],
        "outside_main_semispan_n": lift - outer_core,
        "within_150_mm_share": pair[1] / denominator if denominator else None,
        "inner_60pct_semispan_share": pair[2] / denominator if denominator else None,
        "mirror_right_minus_left_lift_n": rhs - lhs,
    }


def matched_lift(states, target):
    """Interpolate between bracketing samples on a monotonic CL sweep."""
    cls = np.asarray([state["cl"] for state in states])
    if not np.all(np.diff(cls) > 0):
        raise ValueError("CL does not increase strictly through the attached sweep")
    if not cls[0] <= target <= cls[-1]:
        return None
    i = min(np.searchsorted(cls, target, side="right") - 1, len(cls) - 2)
    first, second = states[i:i + 2]
    if not np.allclose(first["lt"], second["lt"], rtol=0, atol=1e-12) or not np.allclose(
            first["rt"], second["rt"], rtol=0, atol=1e-12):
        raise ValueError("Cannot interpolate loads for states on different lattices")
    fraction = (target - first["cl"]) / (second["cl"] - first["cl"])
    blend = {
        key: first[key] + fraction * (second[key] - first[key])
        for key in ("alpha_deg", "pitch_deg", "lift_n", "f", "section_cl")
    }
    return {**first, **blend, "cl": target, "bracket_alpha_deg": [first["alpha_deg"], second["alpha_deg"]]}


def first_guarded_curve(states, details):
    """Keep one contiguous interval that passes the incidence guard."""
    accepted = []
    for state, detail in zip(states, details, strict=True):
        failed = detail.get("section_incidence_guard", {}).get("status") == "outside_model_range"
        if failed:
            if accepted:
                break
            continue
        accepted.append(state)
    return accepted


def summary(state, semispan, *, guard=None):
    return {
        **{key: state[key] for key in ("alpha_deg", "pitch_deg", "cl", "lift_n", "closure_n")},
        **state_totals(state["lt"], state["rt"], state["f"], state["lift_n"], semispan),
        **({"bracket_alpha_deg": state["bracket_alpha_deg"]} if "bracket_alpha_deg" in state else {}),
        **({"section_incidence_guard": guard} if guard is not None else {}),
    }


def save_loading(case_path, states, semispan):
    """Retain all strip columns used in the summaries and later W7 fit."""
    keys = ("lt", "rt", "f", "section_cl", "section_q_normal_projection", "section_chord_m", "incidence_deg", "avl_induced_angle_deg")
    np.savez_compressed(case_path.with_suffix(".npz"), **{
        key: np.array([state[key] for state in states]) for key in keys if key in states[0]
    })
    with case_path.with_suffix(".csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("alpha_deg", "left_mm", "right_mm", "lift_n"))
        edges = np.arange(-np.ceil(semispan / .025), np.ceil(semispan / .025) + 1) * .025
        for state in states:
            for low, high in zip(edges[:-1], edges[1:], strict=True):
                writer.writerow((state["alpha_deg"], round(low * 1000), round(high * 1000),
                                 overlap(state["lt"], state["rt"], state["f"], low, high)))


def get_guard(sample, atmosphere, speed):
    try:
        sample.check_attached_flow(np.arange(-25., 26.), atmosphere, speed)
    except ValueError as error:
        return {"status": "outside_model_range", "reason": str(error)}
    return {"status": "within_section_polar_incidence_range"}


def first_limit_fit(case, label, states, samples, speed, strips, mass):
    plane = geometry(case, label == "finned")
    bare = case.candidate.bare_airplane
    tip = float(bare.wings[0].xsecs[-1].xyz_le[1])
    controls = {"elevon": float(states[0]["pitch_deg"])}
    interval = hinge_interval(case.candidate)
    midpoint = sum(interval) / 2
    # A single continuous mirrored surface has all panels in the same order.
    # Restrict the limit to the original main wing. The finned fit still uses
    # whole-aircraft CL and includes fin induction in its main wing strips.
    y = (states[0]["lt"] + states[0]["rt"]) / 2
    panel_mask = np.abs(y) < tip
    locations = np.column_stack([np.zeros(len(y)), y, np.zeros(len(y))])
    v_unit = np.sqrt(2 * mass * GRAVITY / (case.atmosphere.rho * plane.s_ref))
    loading = aero._StallLoading(
        case.atmosphere, plane.s_ref, 1., controls, v_unit, speed, plane.wings[0].name,
        strips, [state["cl"] for state in states], tuple(samples), panel_mask, locations[panel_mask],
    )
    try:
        result = aero._stall_from_loading(loading)
    except ValueError as error:
        return {"status": "unresolved", "reason": str(error), "mass_kg": mass}
    return {
        "status": "modelled_first_section_limit", "mass_kg": mass,
        "speed_ms": result["v_stall_ms"], "launch_times_1_2_ms": 1.2 * result["v_stall_ms"],
        "aircraft_cl": result["cl_at_first_section_stall"],
        "first_eta": abs(result["critical_y"]) / tip,
        "first_y_m": abs(result["critical_y"]),
        **audit_stations(result["stations_y"], result["ratios_at_stall"], tip, midpoint),
    }

def avl_rows(args, case, label, plane, speed, tip, ll_states, ll_samples, mass):
    run_path = args.output / f"{case.name}-{label}-avl"
    results = run_avl(
        case.candidate, plane, case.atmosphere, speed, args.alphas, 0., case.cg_xyz_m,
        args.avl, run_path, chordwise=args.avl_chordwise, spanwise=args.avl_spanwise,
    )
    states = [{
        "alpha_deg": run.summary["alpha_deg"], "pitch_deg": run.summary["pitch_deg"],
        "cl": run.summary["CL"], "lift_n": run.summary["lift_N"], "closure_n": run.summary["closure_N"],
        "lt": run.strips["left_m"], "rt": run.strips["right_m"], "f": run.strips["lift_N"],
        "section_cl": run.strips["cl_norm"], "section_q_normal_projection": run.strips["v_perp_ratio"],
        "section_chord_m": run.strips["chord_m"],
        "avl_induced_angle_deg": np.degrees(run.strips["downwash_rad"]),
    } for run in results]
    save_loading(run_path, states, max(tip, float(np.max(states[0]["rt"]))))
    row = {
        "case": case.name, "model": label, "solver": "AVL",
        "chordwise": args.avl_chordwise, "nominal_spanwise": args.avl_spanwise,
        "semispan_m": tip, "area_m2": float(plane.s_ref), "speed_ms": speed,
        "mass_kg": case.mass_kg, "atmosphere": case.atmosphere.provenance(),
        "source_sections_sha256": case.candidate.manifest["sections_sha256"],
        "fixed_angles": [summary(state, tip) for state in states],
        "matched_lift": {},
    }
    for target in args.match_cl:
        state = matched_lift(states, target)
        row["matched_lift"][f"{target:.3f}"] = summary(state, tip) if state else None
    if (not args.no_limit_fit and len(ll_samples) >= 2
            and [state["alpha_deg"] for state in states[:2]] == [0., 4.]):
        # Project both models onto the same LL strip geometry and polar
        # definitions to hold Re, geometry, aerofoils and factor fixed.
        # Keep the raw AVL-normalized coefficient as a second interpretation.
        fits = {}
        for convention in ("cl_at_common_q_perp", "native_cl_norm"):
            loading = [impose_avl_load(result.strips, state, sample, convention)
                       for result, state, sample in zip(results[:2], ll_states[:2], ll_samples[:2], strict=True)]
            fit_inputs = [{**state, "cl": original["cl"]}
                          for state, original in zip(ll_states[:2], states[:2], strict=True)]
            fits[convention] = first_limit_fit(case, label, fit_inputs, loading, speed, args.ll_strips, mass)
        row["first_limit_fit"] = fits
    return row


def impose_avl_load(avl_strips, ll_state, ll_sample, convention):
    """Use linear interpolation in span for section cl, not for strip force."""
    y = (ll_state["lt"] + ll_state["rt"]) / 2
    coefficient = "cl" if convention == "cl_at_common_q_perp" else "cl_norm"
    section_cl = np.interp(y, avl_strips["y_m"], avl_strips[coefficient])
    if convention == "cl_at_common_q_perp":
        section_cl /= ll_state["section_q_normal_projection"]**2
    normal_speed = -ll_sample.forward_directions @ ll_sample.freestream
    cross_speed = np.linalg.norm(np.cross(ll_sample.freestream, ll_sample.bound_legs), axis=1)
    # Invert the production section coefficient normalization to inject the
    # substitute coefficient while retaining the production polar method.
    gamma = section_cl * normal_speed**2 * ll_sample.areas / (2 * cross_speed)
    return replace(ll_sample, strengths=gamma)


def write_output(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def setup_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    for label in ("c4", "c5", "b19"):
        parser.add_argument("--" + label, type=Path, required=True, help="Frozen run path")
    parser.add_argument("--output", type=Path, required=True, help="Raw strip directory")
    parser.add_argument("--summary", type=Path, required=True, help="Summary JSON")
    parser.add_argument("--ll-strips", type=int, default=4)
    parser.add_argument("--avl", type=Path, help="Also run stock AVL with sectional limits")
    parser.add_argument("--avl-chordwise", type=int, default=8)
    parser.add_argument("--avl-spanwise", type=int, default=40)
    parser.add_argument("--no-limit-fit", action="store_true")
    parser.add_argument("--only-avl", action="store_true", help="Skip LL on a separate fixed-angle audit")
    parser.add_argument("--cases", nargs="+")
    parser.add_argument("--models", nargs="+", choices=("bare", "finned"), default=("bare", "finned"))
    parser.add_argument("--alphas", nargs="+", type=float, default=(0., 4., 6., 8.))
    parser.add_argument("--match-cl", nargs="+", type=float, default=(.20, .25, .30, .35))
    return parser


def main():
    args = setup_parser().parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    records = []
    if args.only_avl and args.avl is None:
        raise ValueError("--only-avl needs --avl")
    historical_mass = load_case("c4", args.c4).mass_kg
    for case in planned(args.c4, args.c5, args.b19):
        if args.cases and case.name not in args.cases:
            continue
        for label in args.models:
            plane = geometry(case, label == "finned")
            tip = float(case.candidate.bare_airplane.wings[0].xsecs[-1].xyz_le[1])
            speed = 9.6494354162 if case.name.startswith("b19") else 8.45
            states = []
            samples = []
            row = {
                "case": case.name, "model": label, "solver": "LL", "resolution": args.ll_strips,
                "semispan_m": tip, "area_m2": float(plane.s_ref), "speed_ms": speed,
                "mass_kg": case.mass_kg, "atmosphere": case.atmosphere.provenance(),
                "source_sections_sha256": case.candidate.manifest["sections_sha256"],
                "fixed_angles": [], "matched_lift": {},
            }
            mass = historical_mass if case.name.startswith("c") else case.mass_kg
            if args.only_avl:
                row = avl_rows(args, case, label, plane, speed, tip, states, samples, mass)
                records.append(row)
                write_output(args.summary, records)
                print(f"{case.name} {label} AVL complete", flush=True)
                continue
            for alpha in args.alphas:
                state, sample = ll_state(plane, speed, case.atmosphere, alpha, 0., args.ll_strips)
                states.append(state)
                samples.append(sample)
                guard = get_guard(sample, case.atmosphere, speed) if alpha or label == "finned" else None
                row["fixed_angles"].append(summary(state, tip, guard=guard))
            accepted = first_guarded_curve(states, row["fixed_angles"])
            for target in args.match_cl:
                state = matched_lift(accepted, target) if len(accepted) >= 2 else None
                row["matched_lift"][f"{target:.3f}"] = summary(state, tip) if state else None
            save_loading(args.output / (f"{case.name}-{label}-ll{args.ll_strips}"), states,
                         max(tip, float(np.max(states[0]["rt"]))))
            records.append(row)
            write_output(args.summary, records)
            if (not args.no_limit_fit and len(states) >= 2
                    and [state["alpha_deg"] for state in states[:2]] == [0., 4.]):
                row["first_limit_fit"] = first_limit_fit(
                    case, label, states[:2], samples[:2], speed, args.ll_strips, mass,
                )
                write_output(args.summary, records)
            print(f"{case.name} {label} LL complete", flush=True)
            if args.avl is not None:
                records.append(avl_rows(args, case, label, plane, speed, tip, states, samples, mass))
                write_output(args.summary, records)
                print(f"{case.name} {label} AVL complete", flush=True)


if __name__ == "__main__":
    main()