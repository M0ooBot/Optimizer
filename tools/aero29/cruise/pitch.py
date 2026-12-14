"""Neutral-elevon pitch verification about the frozen B19 forward CG."""

import argparse
import json
from pathlib import Path

from planeopt.mvp_evaluate import prepare_flying_wing_screen
from planeopt.mvp_fw_avl import avl_session_scope
from planeopt.mvp_fw_study import _Study

from ..baseline.freeze import MANIFEST, write_json
from ..baseline.solvers import run_avl


def load_study(frozen):
    manifest = json.loads(MANIFEST.read_text())
    prepared = prepare_flying_wing_screen(
        frozen / "inputs/designs/flying-wing-1", "b19", frozen / "inputs/catalog",
    )
    if prepared.provenance["avl_executable_sha256"] != manifest["bindings"]["avl_sha256"]:
        raise ValueError("B19 pitch and cruise require the original AVL executable")
    study = _Study(prepared.setup, avl_command=prepared.avl_command)
    return manifest, study, study.trim_model(study.atmospheres()["warm"])


def pitch_triplet(frozen, output):
    manifest, study, model = load_study(frozen)
    reference = manifest["cruise_reference"]["forward_grid_power_off"]
    speed, cg, center = (reference[key] for key in ("speed_ms", "cg_xyz_m", "alpha_deg"))
    angles = (center - 2.5, center, center + 2.5)
    runs = run_avl(study.setup.candidate, model.airplane, model.atmosphere, speed, angles, 0., cg,
                   study.avl.executable, output / "avl-pitch")
    states = []
    with avl_session_scope():
        for run in runs:
            row = run.summary
            native = model.coefficients(speed, cg, row["alpha_deg"], 0.)
            states.append({
                **row, "neutral_point_x_m": native["Xnp"],
                "CL_per_rad": native["CLa"], "Cm_per_rad": native["Cma"],
                "static_margin": -native["Cma"] / native["CLa"],
            })
    first, _, last = states
    cl_slope = (last["CL"] - first["CL"]) / (angles[-1] - angles[0])
    cm_slope = (last["Cm"] - first["Cm"]) / (angles[-1] - angles[0])
    neutral_point = cg[0] - model.chord * cm_slope / cl_slope
    report = dict(
        reference="Full finned frozen B19, zero sideslip, neutral elevon, zero thrust, no cutout",
        positive_moment="nose up", states=states,
        finite_difference=dict(CL_per_deg=cl_slope, Cm_per_deg=cm_slope, neutral_point_x_m=neutral_point),
    )
    write_json(output / "b19-neutral-pitch.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    pitch_triplet(args.frozen, args.out)
