"""Targeted exact-section XFOIL sensitivity on directly solved B19 states."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
from time import perf_counter

import aerosandbox as asb
import numpy as np

from tools.aero29.baseline.freeze import _archive, sha256, write_json
from tools.aero29.sections.benchmark import write_csv
from tools.aero29.sections.contour import kulfan_in_original_frame
from tools.aero29.sections.solvers import Case, xfoil

from tools.fw_study_1b.geometry.fixtures import asb_plane, load_fixture
from .polars import ALPHAS, FINE, PEAK_TIE

TARGETS = (.08436749425015752, .13984375, .304, .346315)
XFOIL_SHA256 = "28cb7ffa81ba30fe372d6f6a83f35a0c95df0b9ea119d4ba22d55d5f4da042bd"
ROOT = Path(__file__).resolve().parents[3]


def extract(states):
    with gzip.open(states, "rt", encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            case = row["case"]
            if (not case["numerical_state_valid"] or case["speed_ms"] != 8. or
                    case["variant"] != "base" or case["resolution"] != "primary"):
                continue
            if case.get("demand_target") == "cl_0.10" and case["algebraic_demand_matched"]:
                yield "direct-cl-0.10", row
            if case["alpha_deg"] in (4., 8.) and not case.get("demand_target"):
                yield f"fixed-{case['alpha_deg']:g}-degrees", row


def exported_profile(plane, station):
    sections = plane.wings[0].xsecs
    y = np.array([section.xyz_le[1] for section in sections])
    shapes = np.array([section.airfoil.coordinates for section in sections])
    hi = int(np.searchsorted(y, station))
    lo = hi-1
    fraction = (station-y[lo])/(y[hi]-y[lo])
    coordinates = (1.-fraction)*shapes[lo]+fraction*shapes[hi]
    return asb.Airfoil("B19 exported section", coordinates=coordinates)


def xfoil_peak(angles, values):
    valid = np.isfinite(values)
    if not valid.any():
        return None, "no_supported_point"
    i = int(np.argmax(np.where(valid, values, -np.inf)))
    if i in (0, len(angles)-1) or values[i] <= 0.:
        return i, "endpoint_or_nonpositive"
    if np.count_nonzero(valid & (abs(values-values[i]) <= PEAK_TIE)) != 1:
        return i, "ambiguous_sampled_peak"
    if not valid[i-1:i+2].all():
        return i, "missing_adjacent_sample"
    return i, "supported_sampled_peak"


def one(exe, out, item):
    label, case, strip, foil = item
    ident = f"{case['method']}-{label}-{strip['y_m']*1000:.3f}mm"
    reynolds = int(round(strip["reynolds"]))
    specification = Case("B19", ident, "Kulfan", reynolds, mach=0., ncrit=9.)
    fitted, _ = kulfan_in_original_frame(foil)
    actual_query = round(strip["alpha_section_deg"], 3)
    angles = np.unique(np.r_[ALPHAS, actual_query])
    raw = out/"raw"/ident
    raw.mkdir(parents=True, exist_ok=False)
    primary, diagnostic = xfoil(exe, raw/"coarse", specification, fitted, angles,
                                 paneling_commands=("PANE", "PSAV {direction}-panels.dat"))
    values = {row["alpha_deg"]: row.get("cl", np.nan) for row in primary}
    coarse = np.array([values[a] for a in ALPHAS])
    selected, status = xfoil_peak(ALPHAS, coarse)
    fine_peak = None
    fine_alpha = None
    finer = {}
    reduced = list(primary)
    if status == "supported_sampled_peak":
        refined_angles = np.round(ALPHAS[selected]+FINE, 3)
        # Run a single continuation from zero through the local refinement.
        # Preserve both the coarse and the finer native runs.
        requested = np.unique(np.r_[ALPHAS, refined_angles, actual_query])
        fine, refinement_status = xfoil(exe, raw/"refined", specification, fitted, requested,
                                        paneling_commands=("PANE", "PSAV {direction}-panels.dat"))
        diagnostic.update({f"fine_{k}": v for k,v in refinement_status.items()})
        finer = {row["alpha_deg"]: row.get("cl", np.nan) for row in fine}
        cl = np.array([finer[a] for a in refined_angles])
        i, status = xfoil_peak(refined_angles, cl)
        if status == "supported_sampled_peak":
            fine_peak = float(cl[i])
            fine_alpha = float(refined_angles[i])
        reduced.extend(fine)
    write_csv(raw/"points.csv", reduced)
    neural = foil.get_aero_from_neuralfoil(
        alpha=actual_query, Re=reynolds, mach=0., model_size="large", n_crit=9., xtr_upper=1., xtr_lower=1.,
    )
    same_query = values.get(actual_query, np.nan)
    path = ({a: value for a, value in finer.items() if actual_query <= a <= fine_alpha}
            if fine_alpha is not None and actual_query < fine_alpha else {})
    operating_supported = bool(np.isfinite(same_query))
    path_missing = sum(not np.isfinite(value) for value in path.values())
    path_complete = bool(operating_supported and path and path_missing == 0)
    return dict(method=case["method"], record_id=case["record_id"], case=label, y_m=strip["y_m"], reynolds=reynolds,
                angle_basis=strip["angle_basis"], angle_deg=actual_query, section_demand_cl=strip["cl_local"],
                recorded_neuralfoil_peak=strip["cl_peak"], xfoil_sampled_peak=float(coarse[selected]) if selected is not None else None,
                xfoil_sampled_peak_alpha_deg=float(ALPHAS[selected]) if selected is not None else None,
                xfoil_refined_peak=fine_peak, xfoil_peak_status=status,
                xfoil_refined_peak_alpha_deg=fine_alpha,
                xfoil_sampled_margin_cl=fine_peak-strip["cl_local"] if fine_peak is not None else None,
                xfoil_operating_sample_returned=operating_supported, xfoil_operating_to_peak_path_complete=path_complete,
                xfoil_path_samples_attempted=len(path), xfoil_path_samples_missing=path_missing,
                neuralfoil_rounded_re_operating_cl=float(neural["CL"][0]), low_confidence=bool(neural["analysis_confidence"][0] < .50),
                xfoil_operating_cl=float(same_query) if np.isfinite(same_query) else None,
                attempted_coarse=len(primary), returned_coarse=sum("cl" in row for row in primary),
                conclusive_physical_validation=False, **diagnostic)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--states", type=Path, nargs="+", required=True)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--xfoil", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    start = perf_counter()
    if sha256(args.xfoil) != XFOIL_SHA256:
        raise ValueError("Expected Study 1's archived XFOIL 6.99 binary")
    plane = asb_plane(load_fixture(args.fixtures, "base"))
    items = []
    for path in args.states:
        for label, record in extract(path):
            half = [row for row in record["strips"] if row["y_m"] > 0.]
            for y in TARGETS:
                strip = min(half, key=lambda row: abs(row["y_m"]-y))
                items.append((label, record["case"], strip, exported_profile(plane, strip["y_m"])))
    args.out.mkdir(parents=True, exist_ok=False)
    with ThreadPoolExecutor(max_workers=4) as workers:
        points = list(workers.map(lambda item: one(args.xfoil, args.out, item), items))
    write_csv(args.out/"targeted-xfoil.csv", points)
    raw = args.out/"raw"
    paths = [path.relative_to(raw) for path in raw.rglob("*") if path.is_file()]
    _archive(raw, paths, args.out/"targeted-xfoil-raw.tar.gz")
    legacy = ROOT/"docs/studies/fw-study-1/sections/mh45-physical-scores.json"
    geometry = ROOT/"docs/studies/fw-study-1/mh45/geometry-sensitivity.json"
    write_json(args.out/"source-sensitivity.json", dict(
        xfoil_sha256=XFOIL_SHA256, matched_rows=len(points), workers=4, wall_s=perf_counter()-start,
        mh45_scope="Study 1 clean as-built section observation; separate from fitted B19 specimens",
        mh45_physical_scores_sha256=sha256(legacy), mh45_contour_sensitivity_sha256=sha256(geometry),
        caveat="Same-contour numerical comparison isolates source at sampled conditions, with no independent B19 section data.",
    ))


if __name__ == "__main__":
    main()
