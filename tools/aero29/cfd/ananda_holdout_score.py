"""Score the frozen FX 63-137 CFD cases against the two tabulated branches."""

import argparse
import csv
import json
from pathlib import Path


FIELDS = ("CL", "CD", "CM")
RELATIVE_EXPERIMENT_UNCERTAINTY = {"CL": .033, "CD": .027, "CM": .046}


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
    checks = []
    for path in args.cases:
        case = json.loads(path.read_text())
        conditions = case["conditions"]
        chord = case["reference"]["chord_m"]
        terminal = case["terminal"]
        re_cfd = conditions["speed_m_s"] * chord / conditions["kinematic_viscosity_m2_s"]
        if abs(re_cfd - 100000) > 0.01 or conditions["alpha_deg"] != 4.:
            raise ValueError("Expected the frozen Re 100,000, alpha 4 degree CFD condition")
        run = {"case": case["case"], "chord_m": chord, "span_m": 4 * chord, "reynolds": re_cfd, "branches": {}}
        for branch in ("up", "down"):
            observations = sorted(
                [{k: float(row[k]) for k in ("alpha_deg", *FIELDS)} for row in rows if row["branch"] == branch],
                key=lambda row: row["alpha_deg"],
            )
            obs = interpolate(*observations, conditions["alpha_deg"])
            run["branches"][branch] = {
                field: {
                    "experiment": obs[field],
                    "quoted_abs_experiment_uncertainty": abs(obs[field]) * RELATIVE_EXPERIMENT_UNCERTAINTY[field],
                    "cfd": terminal[field.lower()],
                    "signed_cfd_minus_experiment": terminal[field.lower()] - obs[field],
                }
                for field in FIELDS
            }
        checks.append(run)
    output = {"run": rows[0]["run"], "re_experiment": float(rows[0]["reynolds"]), "cfd_comparisons": checks}
    args.output.write_text(json.dumps(output, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
