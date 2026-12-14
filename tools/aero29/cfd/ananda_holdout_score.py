"""Score the frozen FX 63-137 CFD cases against the two tabulated branches."""

import argparse
import csv
import json
import math
from pathlib import Path


FIELDS = ("CL", "CD", "CM")
TEST_CHORD_M = 0.0889
ILLUSTRATIVE_RE90K_A5_RELATIVE_UNCERTAINTY = {"CL": .0333, "CD": .0272, "CM": .0462}


def interpolate(low, high, alpha):
    if not low["alpha_deg"] <= alpha <= high["alpha_deg"]:
        raise ValueError("The measured angle must bracket the simulated angle")
    fraction = (alpha - low["alpha_deg"]) / (high["alpha_deg"] - low["alpha_deg"])
    return {field: (1 - fraction) * low[field] + fraction * high[field] for field in FIELDS}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("measurements", type=Path)
    parser.add_argument("cases", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with args.measurements.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    experiment_re = float(rows[0]["reynolds"])
    nominal_re = 1000 * round(experiment_re / 1000)
    checks = []
    for path in args.cases:
        case = json.loads(path.read_text())
        conditions = case["conditions"]
        chord = case["reference"]["chord_m"]
        terminal = case["terminal"]
        re_cfd = conditions["speed_m_s"] * chord / conditions["kinematic_viscosity_m2_s"]
        if abs(re_cfd - nominal_re) > 0.01 or conditions["alpha_deg"] != 4.:
            raise ValueError(f"Expected the nominal Re {nominal_re}, alpha 4 degree CFD condition")
        angle = math.radians(conditions["alpha_deg"])
        speed = conditions["speed_m_s"]
        run = {
            "case": case["case"], "chord_m": chord, "span_m": 4 * chord,
            "reference_area_m2": case["reference"]["area_m2"],
            "moment_reference_xyz_m": terminal["moment_reference_m"],
            "velocity_xyz_m_s": [0., speed * math.sin(angle), -speed * math.cos(angle)],
            "alpha_deg": conditions["alpha_deg"], "speed_of_sound_assumed_m_s": 343.2,
            "mach_for_scale_check": speed / 343.2, "inlet_nu_tilde_over_nu": 3.,
            "kinematic_viscosity_m2_s": conditions["kinematic_viscosity_m2_s"],
            "scale_relative_to_test": chord / TEST_CHORD_M, "reynolds": re_cfd,
            "base_cell_m": conditions["mesh"]["base_cell_m"], "cells": case["mesh_quality"]["cells"],
            "branches": {},
        }
        for branch in ("up", "down"):
            observations = sorted(
                [{k: float(row[k]) for k in ("alpha_deg", *FIELDS)} for row in rows if row["branch"] == branch],
                key=lambda row: row["alpha_deg"],
            )
            obs = interpolate(*observations, conditions["alpha_deg"])
            low, high = observations
            cl_slope = (high["CL"] - low["CL"]) / (high["alpha_deg"] - low["alpha_deg"])
            run["branches"][branch] = {
                field: {
                    "experiment": obs[field],
                    "illustrative_re90k_a5_abs_uncertainty_scale": (
                        abs(obs[field]) * ILLUSTRATIVE_RE90K_A5_RELATIVE_UNCERTAINTY[field]
                    ),
                    "cfd": terminal[field.lower()],
                    "signed_cfd_minus_experiment": terminal[field.lower()] - obs[field],
                }
                for field in FIELDS
            }
            run["branches"][branch]["local_measured_cl_per_degree"] = cl_slope
            run["branches"][branch]["local_linear_alpha_equivalent_of_cfd_lift_excess_deg"] = (
                (terminal["cl"] - obs["CL"]) / cl_slope
            )
        checks.append(run)
    output = {
        "run": rows[0]["run"], "re_experiment": experiment_re,
        "test_chord_m": TEST_CHORD_M, "test_span_m": 4 * TEST_CHORD_M,
        "illustrative_uncertainty_reference": "Thesis §3.9.2 worked example, Re 90,000 at 5 deg.",
        "illustrative_relative_uncertainty": ILLUSTRATIVE_RE90K_A5_RELATIVE_UNCERTAINTY,
        "cfd_comparisons": checks,
    }
    args.output.write_text(json.dumps(output, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
