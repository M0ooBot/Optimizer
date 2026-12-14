"""Check whether widening the polar sweep recovers rejected cruise strips."""

import argparse
import json
from pathlib import Path

import numpy as np

from planeopt.aero import NEURALFOIL_MODEL_SIZE

from ..baseline.freeze import write_json
from ..baseline.w7 import local_inputs
from .pitch import load_study
from .profiles import attached_drag


def audit_rejected(frozen, replay_directory):
    _, _, model = load_study(frozen)
    data = json.loads((replay_directory / "b19-cruise.json").read_text())
    alpha = np.arange(-20., 24.01, .25)
    sound = float(model.atmosphere.asb().speed_of_sound())
    output = []
    for case in data["cases"]:
        if not case["case"].endswith("fixed-power-on") or case["status"] != "ok":
            continue
        file = case["full_avl"]["profiles"]["perpendicular"]["profile_strips"]
        strips = np.genfromtxt(replay_directory / file, delimiter=",", names=True)
        rejected = strips[~np.isfinite(strips["section_cd"])]
        state = case["state"]
        rows = []
        if len(rejected):
            groups = local_inputs(model.airplane.wings[0], rejected["y_m"], state["elevon_deg"]).groups
            for foil, controls, indices in groups:
                for index in indices:
                    strip = rejected[index]
                    reynolds = float(strip["reynolds"])
                    target_cl = float(strip["section_cl"])
                    polar = foil.get_aero_from_neuralfoil(
                        alpha=alpha, Re=reynolds, mach=state["speed_m_s"] / sound * strip["speed_projection"],
                        model_size=NEURALFOIL_MODEL_SIZE, control_surfaces=controls,
                    )
                    angle, drag, confidence = attached_drag(target_cl, alpha, polar)
                    rows.append(dict(
                        y_m=float(strip["y_m"]), projected_reynolds=reynolds, target_cl=target_cl,
                        highest_sampled_cl=float(np.max(polar["CL"])), recovered=bool(np.isfinite(drag)),
                        matched_alpha_deg=angle if np.isfinite(angle) else None,
                        matched_CD=drag if np.isfinite(drag) else None,
                        matched_confidence=confidence if np.isfinite(confidence) else None,
                    ))
        output.append(dict(case=case["case"], originally_rejected_per_half=len(rejected),
                           recovered_per_half=sum(row["recovered"] for row in rows),
                           widened_alpha_range_deg=[float(alpha[0]), float(alpha[-1])], strips=rows))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frozen", type=Path)
    parser.add_argument("replay_directory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write_json(args.output, audit_rejected(args.frozen, args.replay_directory))
