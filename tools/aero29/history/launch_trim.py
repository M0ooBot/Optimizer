"""Re-evaluate historical full-wing power-off launch trim with native AVL."""

import argparse
import json
from pathlib import Path

from planeopt.atmosphere import Atmosphere
from planeopt.mvp_fw_avl import FlyingWingAVL, avl_session_scope
from planeopt.mvp_fw_checks import GRAVITY

from tools.aero29.history.loading import load_case
from tools.aero29.history.replay_w7 import digest


def trim_state(model, temperature, mass, cg, speed):
    target_cl = 2 * mass * GRAVITY / (temperature.rho * model.airplane.s_ref * speed**2)
    result = model.trim_coefficients(speed, temperature.asb(), cg, cl=target_cl, cm=0.)
    return {
        "speed_ms": speed, "cg_xyz_m": cg, "mass_kg": mass,
        "target_cl": target_cl, "solved_cl": result["CL"], "cm": result["Cm"],
        "alpha_deg": result["alpha"], "deflection_deg": result["pitch"],
        "chordwise": result["Vortices"] / result["Strips"], "strip_count": result["Strips"],
    }


def launch_off(case, day):
    return case.archive["flight_evidence"][day]["cases"]["pack_forward launch"]["off"]


def paired_trim(c4, c5, avl):
    rows = {}
    # Use the original C4 launch speed as the fixed historical warm comparison.
    warm_c4_speed = launch_off(c4, "warm")["speed_ms"]
    for case in (c4, c5):
        model = FlyingWingAVL(case.candidate, str(avl), fins=True)
        rows[case.name] = {}
        days = ("warm", "cold") if case.name == "c5" else ("warm",)
        for day in days:
            saved = launch_off(case, day)
            atmosphere = Atmosphere.from_provenance(
                case.archive["comparison_conditions"]["atmospheres"]["warm_day" if day == "warm" else "design_day"],
            )
            speeds = {"saved_launch_basis": saved["speed_ms"]}
            if case.name == "c5":
                if day == "warm":
                    speeds["original_c4_warm_launch_speed"] = warm_c4_speed
                else:
                    speeds["estimator_c5_cold_assumed_speed"] = 9.9
            with avl_session_scope():
                rows[case.name][day] = {
                    "atmosphere": atmosphere.provenance(),
                    "archived_alpha_deg": saved["alpha_deg"],
                    "archived_deflection_deg": saved["deflection_deg"],
                    "states": {
                        basis: trim_state(model, atmosphere, saved["mass_kg"], saved["cg_xyz_m"], speed)
                        for basis, speed in speeds.items()
                    },
                }
            own = rows[case.name][day]["states"]["saved_launch_basis"]
            if (abs(own["alpha_deg"] - saved["alpha_deg"]) > 1e-4
                    or abs(own["deflection_deg"] - saved["deflection_deg"]) > 1e-4):
                raise ValueError(f"{case.name} {day} native trim differs from the recorded launch duty point")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--c4", type=Path, required=True)
    parser.add_argument("--c5", type=Path, required=True)
    parser.add_argument("--avl", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    c4, c5 = load_case("c4", args.c4), load_case("c5", args.c5)
    output = {"avl_binary_sha256": digest(args.avl), "power_state": "off",
              "basis": "archived CG and mass, target level lift and zero pitch moment",
              "results": paired_trim(c4, c5, args.avl)}
    args.output.write_text(json.dumps(output, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
