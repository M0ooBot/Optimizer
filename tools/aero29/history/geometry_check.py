"""Check raw section orientation, AeroSandbox geometry and stock AVL cards."""

import argparse
import json
from pathlib import Path
import re

import numpy as np

from planeopt.wingbuilder import study_to_geometry

from tools.aero29.history.loading import planned
from tools.aero29.history.replay_w7 import digest


def check_case(case, data_dir):
    deck = data_dir / f"{case.name}-bare-avl" / "wing.avl"
    wing = case.candidate.bare_airplane.wings[0]
    sections = case.candidate.fw_geometry.main_rows
    entries = re.split(r"^SECTION$", deck.read_text(), flags=re.MULTILINE)
    header, entries = entries[0], entries[1:]
    if len(entries) != 2 * len(sections):
        raise ValueError(f"{case.name} AVL deck does not contain both matching mirrored section rosters")
    if re.search(r"^\s*(ANGLE|TRANSLATE|SCALE)\s*$", deck.read_text(), flags=re.MULTILINE):
        raise ValueError(f"Unexpected global geometry transform in the {case.name} deck")
    expected = []
    expected_af = []
    raw_axis_error = []
    for index, (xsec, (_, section)) in enumerate(zip(wing.xsecs, sections, strict=True)):
        q_c = study_to_geometry(section.chord_axis)
        q_c /= np.linalg.norm(q_c)
        model_c = wing._compute_xyz_of_WingXSec(index, 1., 0.) - xsec.xyz_le
        model_c /= np.linalg.norm(model_c)
        raw_axis_error.append(np.degrees(np.arccos(np.clip(q_c @ model_c, -1, 1))))
        expected.append([*xsec.xyz_le, xsec.chord, xsec.twist])
        expected_af.append(xsec.airfoil.repanel(50).coordinates)

    expected_left = (np.asarray(expected) * [1., -1., 1., 1., 1.])[::-1].tolist()
    expected = np.asarray(expected + expected_left)
    expected_af += expected_af[::-1]
    observed = []
    airfoil_difference = []
    lift_curve_factor = []
    for card, af in zip(entries, expected_af, strict=True):
        lines = [line.strip() for line in card.splitlines() if line.strip() and not line.startswith("#")]
        observed.append([float(cell) for cell in lines[0].split()[:5]])
        path = Path(lines[lines.index("AFIL") + 1])
        contour = np.loadtxt(deck.parent / path.name, skiprows=1)
        airfoil_difference.append(np.max(np.abs(contour - af)))
        lift_curve_factor.append(float(lines[lines.index("CLAF") + 1].split()[0]))
    error = np.max(np.abs(np.asarray(observed) - expected), axis=0)
    if np.max(error[:4]) > 1e-7 or error[4] > 1e-6 or max(airfoil_difference) > 5.01e-7:
        raise ValueError(f"{case.name} AVL deck differs from the LL source sections")

    runs = np.load(data_dir / f"{case.name}-bare-ll4.npz")
    y = (runs["lt"][0] + runs["rt"][0]) / 2
    geom_twist = np.asarray([xsec.twist for xsec in wing.xsecs])
    centres = np.array([float(wing.xsecs[0].xyz_le[1]), .15, float(wing.xsecs[-1].xyz_le[1])])
    checkpoints = [int(np.abs(y - position).argmin()) for position in centres]
    return {
        "case": case.name,
        "deck_sha256": digest(deck),
        "deck_commands_sha256": digest(deck.parent / "commands.txt"),
        "neutral_mach_and_elevon_commands": [
            line for line in (deck.parent / "commands.txt").read_text().splitlines()
            if line.startswith(("mn", "d1", "d2"))
        ],
        "ordered_sections_per_half": len(sections),
        "max_raw_vs_ll_section_chord_direction_deg": float(max(raw_axis_error)),
        "max_avl_vs_ll_le_and_chord_error_m": float(max(error[:4])),
        "max_avl_vs_ll_twist_error_deg": float(error[4]),
        "max_avl_airfoil_file_vs_ll_repanelled_coordinate_difference": float(max(airfoil_difference)),
        "avl_claf_range": [min(lift_curve_factor), max(lift_curve_factor)],
        "ll_section_twist_range_deg": [float(geom_twist.min()), float(geom_twist.max())],
        "ll_incidence_checkpoints_at_0_and_4_deg": [
            {"y_m": float(y[i]), "incidence_deg": runs["incidence_deg"][:2, i].tolist()} for i in checkpoints
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for label in ("c4", "c5", "b19"):
        parser.add_argument("--" + label, type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = [check_case(case, args.data) for case in planned(args.c4, args.c5, args.b19)
            if (args.data / f"{case.name}-bare-avl" / "wing.avl").is_file()
            and (args.data / f"{case.name}-bare-ll4.npz").is_file()]
    args.output.write_text(json.dumps(rows, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
