"""Propagate the B19 nominal W7 speeds through the unchanged launch and CG models."""

import argparse
import json
from pathlib import Path

from planeopt.mvp_evaluate import prepare_flying_wing_screen
from planeopt.mvp_fw_avl import avl_session_scope
from planeopt.mvp_fw_study import _Study

from .freeze import write_json


def downstream_scope(label, speed, launch_speed, launch_speed_max, design_speed, saved_grid, screens):
    """Expose counterfactual numerical checks without a flight or CG decision."""
    cruise_eligible = design_speed > speed
    is_native = label == "production-ll"
    return {
        "evaluation_status": "production_model_baseline" if is_native else "model_sensitivity_only",
        "decision_status": "still_open" if is_native else "insufficient_evidence",
        "launch_approval_status": "not_assessed",
        "cg_approval_status": "not_assessed",
        "numerical_threshold_checks": {
            "launch_model_speed_within_screen_ceiling": launch_speed <= launch_speed_max,
            "declared_cruise_above_model_first_limit": cruise_eligible,
            "declared_cruise_m_s": design_speed,
        },
        "model_launch_screens": screens,
        "model_cruise_grid_effect": (
            "would_retain_saved_classifications" if cruise_eligible else "would_skip_grid_under_assumed_limit"
        ),
        "grid_saved_counts": saved_grid,
        "cg_feasibility_status": "unresolved",
    }


def main(frozen, w7, output):
    design = frozen / "inputs/designs/flying-wing-1"
    prepared = prepare_flying_wing_screen(design, "b19", frozen / "inputs/catalog")
    original = json.loads((frozen / "result.json").read_text())
    saved_grid = original["cg_screen"]
    design_speed = original["cg_screen"]["stall_guard"]["cruise_speed_ms"]
    native = json.loads((w7 / "w7-native-fit-check.json").read_text())
    experimental = json.loads((w7 / "w7-experimental.json").read_text())["predictions"]
    speeds = {"production-ll": native["saved_first_limit_m_s"]}
    nominal = {row["case"]: row for row in experimental
               if row["factor_scale"] == 1 and row["case"].startswith("bare-neutral-")}
    speeds.update((label, row["v_stall_m_s"]) for label, row in nominal.items())

    study = _Study(prepared.setup, avl_command=prepared.avl_command)
    day = "warm"
    atmosphere = study.atmospheres()[day]
    model = study.trim_model(atmosphere)
    launch_case, = study.pitch_cases["launch"]
    mass = study.setup.mass(launch_case, 0, "expected", None)
    rows = []
    for label, speed in speeds.items():
        launch_speed = speed * study.setup.launch_to_stall
        cruise_eligible = design_speed > speed
        if cruise_eligible:
            with avl_session_scope():
                study.hand_launch(day, model, mass, launch_speed)
            launch = study.rows["hand_launch_screen"][-1]["screens"]
        else:
            launch = None
        launch_speed_max = study.thresholds("hand_launch_screen")["launch_speed_max"]
        rows.append({
            "case": label, "first_limit_m_s": speed, "launch_speed_m_s": launch_speed,
            "launch_speed_max_m_s": launch_speed_max,
            "launch_cg_xyz_m": mass.cg_xyz_m, "launch_mass_kg": mass.mass_kg,
            **downstream_scope(label, speed, launch_speed, launch_speed_max, design_speed,
                               saved_grid["grid_counts"], launch),
        })
        if label in nominal:
            rows[-1]["source_load_coverage"] = nominal[label]["load_coverage"]
        write_json(output, rows)
        print(label, f"launch {launch_speed:.4f} m/s, cruise prerequisite {cruise_eligible}", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--frozen", type=Path, required=True)
    p.add_argument("--w7", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    main(args.frozen, args.w7, args.out)
