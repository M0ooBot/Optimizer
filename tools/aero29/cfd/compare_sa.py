"""Summarize comparable SA cases and compute the finned neutral pitch secant."""

import argparse
from csv import DictReader
import json
from pathlib import Path

import numpy as np


def read_case(folder, name):
    path = folder / f"{name}.json"
    return json.loads(path.read_text()) if path.exists() else None


def rows_by_edge(folder, name, column):
    path = folder / f"{name}-strips.csv"
    with path.open(newline="") as stream:
        return {(round(float(row["left_mm"]), 6), round(float(row["right_mm"]), 6)): float(row[column])
                for row in DictReader(stream)}


def inner(case, semispan_fraction):
    halfwidth = 1000 * semispan_fraction * case["reference"]["semispan_m"]
    return case["reintegration"]["band_lift_by_half_width_mm"][f"{halfwidth:.6f}"]


def fixed_c4_sweep_delta(original, swept):
    a = original["terminal"]
    b = swept["terminal"]
    inner_a = inner(original, .6)["lift_fraction"]
    inner_b = inner(swept, .6)["lift_fraction"]
    return {
        "original": original["case"], "swept": swept["case"],
        "delta_lift_n": b["lift_n"] - a["lift_n"],
        "delta_cd": b["cd"] - a["cd"], "delta_cm": b["cm"] - a["cm"],
        "delta_nose_up_pitch_nm": b["nose_up_pitch_nm"] - a["nose_up_pitch_nm"],
        "delta_centre_150mm_lift_n": (swept["reintegration"]["band_lift_by_half_width_mm"]["150.000000"]["lift_n"]
                                     - original["reintegration"]["band_lift_by_half_width_mm"]["150.000000"]["lift_n"]),
        "delta_inner_60pct_share_points": 100 * (inner_b - inner_a),
    }


def matched_cl(folder, pairs, *, target=None):
    """Use a midpoint in the common monotonic interval. Forbid extrapolation."""
    brackets = [pair for pair in pairs if all(pair)]
    if len(brackets) < 2:
        return None
    if any(high["terminal"]["cl"] <= low["terminal"]["cl"] for low, high in brackets):
        return {"status": "At least one pair does not have increasing lift"}
    low = max(case["terminal"]["cl"] for case, _ in brackets)
    high = min(case["terminal"]["cl"] for _, case in brackets)
    if high < low:
        return {"status": "The CFD aircraft CL intervals do not overlap", "bounds": [low, high]}
    if target is None:
        target = (low + high) / 2
    elif not low <= target <= high:
        return {"status": "Requested CL outside the common interval", "target": target, "bounds": [low, high]}
    curves = {}
    for a, b in brackets:
        z = a["terminal"]["cl"]
        t = (target - z) / (b["terminal"]["cl"] - z)
        lo = rows_by_edge(folder, a["case"], "strip_cl_contribution")
        hi = rows_by_edge(folder, b["case"], "strip_cl_contribution")
        edges = sorted(lo.keys() | hi.keys())
        shares = [[*edge, (lo.get(edge, 0) * (1 - t) + hi.get(edge, 0) * t) / target] for edge in edges]
        total_lo, total_hi = a["terminal"]["lift_n"], b["terminal"]["lift_n"]
        region_lo, region_hi = inner(a, .6)["lift_n"], inner(b, .6)["lift_n"]
        curves[a["case"]] = {
            "between": [a["case"], b["case"]], "linear_fraction": t,
            "alpha_deg": a["conditions"]["alpha_deg"] * (1 - t) + b["conditions"]["alpha_deg"] * t,
            "inner_60pct_share": (region_lo * (1 - t) + region_hi * t) / (total_lo * (1 - t) + total_hi * t),
            "strips_mm_and_lift_fraction_of_total": shares,
        }
    return {"cl": target, "common_interval": [low, high], "curves": curves}


def interpolate_model(states, target):
    ordered = sorted(states, key=lambda state: state["alpha_deg"])
    for a, b in zip(ordered, ordered[1:]):
        if any(state.get("section_incidence_guard", {}).get("status") == "outside_model_range"
               for state in (a, b)):
            continue
        if a["cl"] <= target <= b["cl"] and b["cl"] > a["cl"]:
            t = (target - a["cl"]) / (b["cl"] - a["cl"])
            alpha = (1 - t) * a["alpha_deg"] + t * b["alpha_deg"]
            lift = (1 - t) * a["lift_n"] + t * b["lift_n"]
            inner_lift = (1 - t) * a["inner_60pct_semispan_n"] + t * b["inner_60pct_semispan_n"]
            return {"bracket_alpha_deg": [a["alpha_deg"], b["alpha_deg"]],
                    "alpha_deg": alpha, "inner_60pct_share": inner_lift / lift}
    return {"status": "CL outside recorded increasing attached interval"}


def compare_fixed_model_brackets(folder, matched):
    if not matched or "cl" not in matched:
        return None
    targets = json.loads((folder.parent / "history/bare-matrix.json").read_text())
    targets += json.loads((folder / "historical-ll-avl-5-6.json").read_text())
    cl = matched["cl"]
    results = {"cl": cl, "curves": {}}
    for cfd_case, matched_curve in matched["curves"].items():
        geometry = cfd_case.removesuffix("-alpha-5")
        results["curves"][geometry] = {"CFD": {"alpha_deg": matched_curve["alpha_deg"],
                                              "inner_60pct_share": matched_curve["inner_60pct_share"]}}
        for solver in ("LL", "AVL"):
            states = {
                state["alpha_deg"]: state
                for run in targets
                if run["case"] == geometry and run["solver"] == solver and run["model"] == "bare"
                for state in run["fixed_angles"]
            }
            results["curves"][geometry][solver] = interpolate_model(states.values(), cl)
    return results

def pitch_secant(low, high):
    """Secant neutral point expressed as positive aft from the common datum."""
    p0, p1 = low["terminal"], high["terminal"]
    low_ref = p0["moment_reference_m"]
    if p1["moment_reference_m"] != low_ref or high["reference"]["chord_m"] != low["reference"]["chord_m"]:
        raise ValueError("Expected identical reference point and chord for a pitch secant")
    a0, a1 = low["conditions"]["alpha_deg"], high["conditions"]["alpha_deg"]
    dx_body = (p1["nose_up_pitch_nm"] - p0["nose_up_pitch_nm"]) / (p1["force_xyz_n"][1] - p0["force_xyz_n"][1])
    dcm_dcl = (p1["cm"] - p0["cm"]) / (p1["cl"] - p0["cl"])
    chord = low["reference"]["chord_m"]
    cg_aft = -low_ref[2]
    return {
        "cases": [low["case"], high["case"]],
        "alpha_deg": [a0, a1],
        "cg_aft_m": cg_aft,
        "cg_up_m": low_ref[1],
        "cm_per_degree": (p1["cm"] - p0["cm"]) / (a1 - a0),
        "cl_per_degree": (p1["cl"] - p0["cl"]) / (a1 - a0),
        "dcm_dcl": dcm_dcl,
        "neutral_point_body_normal_force_aft_m": cg_aft - dx_body,
        "neutral_point_cl_projection_aft_m": cg_aft - chord * dcm_dcl,
        "static_margin_body_normal_force": -dx_body / chord,
    }


def b19_surface_matrix(folder):
    names = ("b19-coarse-4", "b19-fine-4", "b19-finned-4")
    columns = ("CFD_coarse_N", "CFD_finer_N", "CFD_with_fins_N")
    observed = folder.parent / "b19-4deg-strips.csv"
    with observed.open(newline="") as stream:
        source = list(DictReader(stream))
    results = {}
    for case, column in zip(names, columns):
        pressures = rows_by_edge(folder, case, "lift_n")
        pairs = [(pressures[(float(row["left_mm"]), float(row["right_mm"]))], float(row[column])) for row in source]
        measured, published = np.asarray(pairs).T
        total = read_case(folder, case)["terminal"]["lift_n"]
        results[case] = {
            "max_abs_strip_difference_n": float(np.max(np.abs(measured - published))),
            "published_span_strips_sum_n": float(measured.sum()),
            "remaining_lift_outside_published_bands_n": float(total - measured.sum()),
        }
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    folder = args.folder
    result = {"replay_original_issue_strip_comparison": b19_surface_matrix(folder)}
    pair_names = [
        ["c4-alpha-5", "c4-sweep-only-alpha-5"],
        ["c4-alpha-6", "c4-sweep-only-alpha-6"],
        ["coarse-c4-alpha-5", "coarse-c4-sweep-only-alpha-5"],
        ["continued-c4-alpha-5", "continued-c4-sweep-only-alpha-5"],
    ]
    result["matched_angle_c4_sweep"] = [fixed_c4_sweep_delta(a, b) for a, b in
                                       [[read_case(folder, label) for label in pair] for pair in pair_names] if a and b]
    angle_names = [[f"{label}-alpha-{a}" for a in (5, 6)] for label in ("c4", "c4-sweep-only", "c5")]
    angle_brackets = [[read_case(folder, label) for label in pair] for pair in angle_names]
    c4_matched = matched_cl(folder, angle_brackets[:2])
    result["matched_cl_c4_sweep_pair"] = c4_matched
    continued_five = [read_case(folder, f"continued-{names[0]}") for names in angle_names[:2]]
    if c4_matched and "cl" in c4_matched and all(continued_five):
        continued_pairs = [[continued, original[1]] for continued, original in zip(continued_five, angle_brackets[:2])]
        result["matched_cl_using_continued_five_degree_cases"] = matched_cl(
            folder, continued_pairs, target=c4_matched["cl"],
        )
    result["matched_cl_all_historical"] = matched_cl(folder, angle_brackets) if all(angle_brackets[2]) else None
    result["attached_ll_avl_at_matched_cfd_cl"] = compare_fixed_model_brackets(folder, c4_matched)
    angles = (0, 4, 8, 12)
    bare = [read_case(folder, f"b19-fine-{alpha}") for alpha in angles]
    result["bare_b19_neutral_pitch_secants"] = [
        pitch_secant(low, high) for low, high in zip(bare, bare[1:]) if low and high
    ]
    finned = [read_case(folder, f"b19-finned-12ms-a{alpha}") for alpha in ("3.39444", "8.39444")]
    result["finned_b19_neutral_pitch_secant"] = pitch_secant(*finned) if all(finned) else None
    coarse = [read_case(folder, f"coarse-b19-finned-12ms-a{alpha}") for alpha in ("3.39444", "8.39444")]
    result["finned_b19_coarse_neutral_pitch_secant"] = pitch_secant(*coarse) if all(coarse) else None
    (folder / "comparison.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
