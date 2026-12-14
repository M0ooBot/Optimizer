"""Express the neutral CFD/AVL pitch offset using AVL's local control derivative."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from planeopt.mvp_fw_avl import FlyingWingAVL
from tools.aero29.history.loading import load_case


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--avl", type=Path, required=True)
    parser.add_argument("--avl-neutral", type=Path, required=True, help="Machine-precision P09 neutral pitch states")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--cfd-centre", type=Path)
    source.add_argument("--cfd-endpoints", nargs=2, type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    case = load_case("b19", args.run)
    manifest = json.loads(args.manifest.read_text())
    saved = manifest["cruise_reference"]["forward_grid_power_off"]
    speed = saved["speed_ms"]
    alpha = saved["alpha_deg"]
    cg = saved["cg_xyz_m"]
    analysis = FlyingWingAVL(case.candidate, executable=str(args.avl.resolve()))
    native = analysis.run(speed, case.atmosphere.asb(), cg, alpha=alpha, pitch=0.)
    derivative = float(native["Cmd01"])

    exact_avl = next(state for state in json.loads(args.avl_neutral.read_text())["states"]
                     if state["alpha_deg"] == alpha and state["pitch_deg"] == 0.)
    if not np.isclose(native["Cm"], exact_avl["Cm"], rtol=0., atol=2e-5):
        raise ValueError("Native derivative analysis does not reproduce the exact centre-state moment")
    avl_cm = exact_avl["Cm"]

    if args.cfd_centre:
        cfd = json.loads(args.cfd_centre.read_text())
        if cfd["conditions"]["alpha_deg"] != alpha:
            raise ValueError("Expected the common centre angle")
        cfd_cm = cfd["terminal"]["cm"]
        cfd_source = {"case": cfd["case"], "method": "direct common-angle CFD"}
    else:
        states = [json.loads(p.read_text()) for p in args.cfd_endpoints]
        angles = [state["conditions"]["alpha_deg"] for state in states]
        if not angles[0] < alpha < angles[1]:
            raise ValueError("Expected ordered CFD endpoints bracketing the centre angle")
        cm_values = [state["terminal"]["cm"] for state in states]
        cfd_cm = float(np.interp(alpha, angles, cm_values))
        cfd_source = {"cases": [state["case"] for state in states], "method": "angle secant interpolation"}

    output = {
        "study": "Fixed alpha, fixed CG and lift free to change. Uses a local AVL derivative.",
        "alpha_deg": alpha,
        "speed_m_s": speed,
        "reference_cg_asb_m": cg,
        "baseline_symmetric_command_deg": 0.,
        "avl_sha256": sha256(args.avl.read_bytes()).hexdigest(),
        "avl_neutral_cl": exact_avl["CL"],
        "avl_neutral_cm": avl_cm,
        "native_avl_Cmd01_per_degree": derivative,
        "native_avl_CLd01_per_degree": float(native["CLd01"]),
        "cfd_neutral_cm": cfd_cm,
        "cfd_source": cfd_source,
        "cfd_minus_avl_neutral_cm": cfd_cm - avl_cm,
        "avl_command_equivalent_to_neutral_cfd_offset_deg": (cfd_cm - avl_cm) / derivative,
        "avl_linear_command_for_zero_cm_deg": -avl_cm / derivative,
        "conditional_linear_command_for_zero_cm_with_cfd_neutral_intercept_deg": -cfd_cm / derivative,
    }
    args.output.write_text(json.dumps(output, allow_nan=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
