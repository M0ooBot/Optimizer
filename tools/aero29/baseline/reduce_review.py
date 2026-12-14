"""Regenerate the W7 decision labels from the archived model evaluations."""

import argparse
from pathlib import Path
import json

from .downstream import downstream_scope
from .freeze import MANIFEST, write_json
from .w7 import experimental_results, with_prediction_evidence


def reduce_w7(raw, saved_launch, output):
    original = json.loads((raw / "w7-experimental.json").read_text())
    predictions = []
    legacy = ("speed_le_8", "first_eta_le_60_percent", "elevon_mid_le_90_percent",
              "launch_speed_le_10", "cruise_stall_guard")
    for row in original["predictions"]:
        sweep_name, *_ = row["case"].rsplit("-", 1)
        states = [json.loads((raw / f"{sweep_name}-alpha{angle}.json").read_text()) for angle in (0, 4, 2, 6, 8)]
        data = {key: val for key, val in row.items() if key not in legacy}
        predictions.append(with_prediction_evidence(data, states))
    write_json(output / "w7-experimental.json", experimental_results(predictions, original["holdout"]))

    nominal = {row["case"]: row for row in predictions if row["factor_scale"] == 1.}
    cruise_speed = json.loads(MANIFEST.read_text())["cruise_reference"]["forward_grid_power_off"]["speed_ms"]
    launches = []
    for row in json.loads(saved_launch.read_text()):
        data = {key: row[key] for key in
                ("case", "first_limit_m_s", "launch_speed_m_s", "launch_speed_max_m_s",
                 "launch_cg_xyz_m", "launch_mass_kg")}
        data.update(downstream_scope(row["case"], row["first_limit_m_s"], row["launch_speed_m_s"],
                                     row["launch_speed_max_m_s"], cruise_speed, row["grid_saved_counts"],
                                     row["climb_check"]))
        if row["case"] in nominal:
            data["source_load_coverage"] = nominal[row["case"]]["load_coverage"]
        launches.append(data)
    write_json(output / "w7-launch-and-cg.json", launches)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, required=True, help="Unpacked P08 raw archive")
    parser.add_argument("--saved-launch", type=Path, required=True, help="Original P08 numerical launch results")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    reduce_w7(args.raw, args.saved_launch, args.out)
