"""Generate the matching fixed-angle AVL reference for the neutral finned CFD."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from tools.aero29.baseline.solvers import run_avl, write_strips
from tools.aero29.cfd.compare_sa import pitch_secant
from tools.aero29.history.loading import load_case


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--avl", type=Path, required=True)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    saved = manifest["cruise_reference"]["forward_grid_power_off"]
    cg = saved["cg_xyz_m"]
    cruise = saved["alpha_deg"]
    speed = saved["speed_ms"]
    angles = (round(cruise - 2.5, 8), round(cruise + 2.5, 8))
    case = load_case("b19", args.run)
    plane = case.candidate.airplane
    if not np.isclose(plane.s_ref, manifest["geometry"]["main_wing_reference_area_m2"], atol=1e-12, rtol=0.):
        raise ValueError("AVL reference area differs from the frozen CFD reference")
    run_results = run_avl(case.candidate, plane, case.atmosphere, speed, angles, 0., cg, args.avl, args.raw)
    as_cfd = []
    for result in run_results:
        data = result.summary
        write_strips(args.raw / f"alpha-{data['alpha_deg']:g}-strips.csv", result.strips)
        alpha = np.deg2rad(data["alpha_deg"])
        normal = float(data["lift_N"] * np.cos(alpha) + data["drag_N"] * np.sin(alpha))
        as_cfd.append({
            "case": f"avl-b19-finned-12ms-a{data['alpha_deg']}",
            "conditions": {"alpha_deg": data["alpha_deg"]},
            "reference": {"chord_m": data["c_ref_m"]},
            "terminal": {
                "force_xyz_n": [0., normal, 0.],
                "nose_up_pitch_nm": data["pitch_Nm"],
                "cm": data["Cm"], "cl": data["CL"],
                "moment_reference_m": [-cg[1], cg[2], -cg[0]],
            },
        })
    summary = {
        "avl_sha256": sha256(args.avl.read_bytes()).hexdigest(),
        "source_sections_sha256": case.candidate.manifest["sections_sha256"],
        "saved_deflected_cruise_neutral_point_aft_m": saved["neutral_point_x_m"],
        "states": [result.summary for result in run_results],
        "neutral_pitch_secant": pitch_secant(*as_cfd),
    }
    args.summary.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
