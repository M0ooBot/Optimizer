"""Verify the native NeuralFoil inputs against the archived XFOIL input geometry."""

import argparse
from pathlib import Path
from unittest.mock import patch

import aerosandbox as asb
import neuralfoil as nf
import numpy as np

from planeopt.reference import NEURALFOIL_MODEL_SIZE
from tools.aero29.baseline.freeze import sha256, write_json
from tools.aero29.sections.sources import GEOMETRIES, SOURCES
from tools.aero29.sections.score import errors

from .frames import FoilFrame
from .run import GRID, installed_geometry, installed_input


def verify_one(foil, directory, reynolds, label):
    frame = FoilFrame.from_foil(foil)
    captured = {}
    method = nf.get_aero_from_kulfan_parameters
    def record(**args):
        captured.update(args)
        return method(**args)
    with patch.object(nf, "get_aero_from_kulfan_parameters", side_effect=record):
        foil.get_aero_from_neuralfoil(alpha=GRID, Re=reynolds, mach=0., n_crit=9,
                                     xtr_upper=1., xtr_lower=1., model_size=NEURALFOIL_MODEL_SIZE)
    terms = dict(lower_weights=frame.kulfan.lower_weights, upper_weights=frame.kulfan.upper_weights,
                 leading_edge_weight=frame.kulfan.leading_edge_weight, TE_thickness=frame.kulfan.TE_thickness)
    native = captured["kulfan_parameters"]
    parameter_deltas = {key: float(np.max(np.abs(np.asarray(value) - np.asarray(native[key]))))
                        for key, value in terms.items()}
    xfoil = np.loadtxt(directory / "section.dat", skiprows=1)
    coordinate_delta = float(np.max(abs(xfoil - frame.nominal_fit().coordinates)))
    panel = np.loadtxt(directory / "positive-panels.dat")
    raw_command = (directory / "positive.in").read_text()
    expected_xfoil_re = f"VISC {reynolds}"
    polarity = {}
    for name in ("positive", "negative"):
        commands = (directory / f"{name}.in").read_text().splitlines()
        first = next(line for line in commands if line.startswith("ALFA "))
        polarity[name] = float(first.split()[1])
    normalized_seed = float(frame.angles(np.array([0.]))[0])
    audit = dict(label=label, native_nf_inputs={key: np.asarray(value).tolist() for key, value in native.items()},
                 expected_weight_deltas=parameter_deltas, rotation_deg=frame.rotation, scale=frame.scale,
                 translation=frame.translation, nominal_re=reynolds, native_re=float(captured["Re"]),
                 transformed_xfoil_re=frame.reynolds(reynolds), native_zero_alpha=float(captured["alpha"][28]),
                 common_frame_first_positive_deg=normalized_seed, common_frame_first_negative_deg=normalized_seed,
                 unnormalized_first_angles_deg=polarity,
                 native_alpha_delta_deg=float(np.max(abs(captured["alpha"] - (GRID + frame.rotation)))),
                 native_re_error=float(abs(captured["Re"] - reynolds / frame.scale)),
                 legacy_A_expected_VISC_command=expected_xfoil_re in raw_command.splitlines(),
                 archived_input_coordinate_delta=coordinate_delta, chords_nominal_per_unit_normalized=1/frame.scale,
                 legacy_A_section_sha256=sha256(directory / "section.dat"),
                 legacy_A_positive_panels_sha256=sha256(directory / "positive-panels.dat"), panels=len(panel))
    if (max(parameter_deltas.values()) > 1e-12 or coordinate_delta > 1e-12 or len(panel) != 160
            or audit["native_alpha_delta_deg"] > 1e-12 or audit["native_re_error"] > 1e-9
            or any(polarity.values()) or not audit["legacy_A_expected_VISC_command"]):
        raise ValueError(f"Geometry or solver input identity failed at {label}")
    return audit


def summarize(rows):
    return dict(count=len(rows), max_rotation_deg=max(abs(item["rotation_deg"]) for item in rows),
                max_abs_unit_chord_coefficient_fraction=max(abs(item["chords_nominal_per_unit_normalized"] - 1)
                                                           for item in rows),
                max_A_fit_coordinate_delta=max(item["archived_input_coordinate_delta"] for item in rows),
                max_NF_parameter_delta=max(max(item["expected_weight_deltas"].values()) for item in rows),
                max_abs_NF_alpha_delta=max(item["native_alpha_delta_deg"] for item in rows),
                max_abs_NF_Re_delta=max(item["native_re_error"] for item in rows),
                input_seed_deg_difference=errors([item["common_frame_first_positive_deg"]
                                                  for item in rows]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("--frozen", "--strips", "--installation", "--original-measured", "--original-installed", "--out"):
        parser.add_argument(option, type=Path, required=True)
    args = parser.parse_args()
    study, _, details, strips = installed_input(args.frozen, args.strips, args.installation)
    geometry = installed_geometry(study, details, strips)
    basis = (args.original_installed / "trial-0-A/native")
    installed = []
    for index, physical in enumerate(strips):
        label = f"b19-starboard-{int(physical['strip_index']):03d}"
        foil, _, controls = geometry[index]
        row = verify_one(foil, basis / label, int(np.rint(physical["reynolds"])), label)
        row.update(station_y_m=float(physical["y_m"]), target_cl=float(physical["section_cl"]), controls=controls,
                   tip_blend_or_fin=bool(physical["tip_blend_or_fin"]))
        installed.append(row)
    measured_foil = asb.Airfoil("MH45 Fox as built", coordinates=np.loadtxt(SOURCES / GEOMETRIES["as-built"], skiprows=1))
    measured = []
    for root in sorted((args.original_measured / "trial-0-A/native").glob("drag-*")):
        measured.append(verify_one(measured_foil, root, int(root.name.split("-")[-1]), root.name))
    write_json(args.out, dict(geometry_identity="analytic Kulfan vector to NF and one coordinate sampling to XFOIL",
               raw_coordinates_refit_by_nf=False, solver_panels="XFOIL PANE interpolation on the shared fitted contour",
               installed_strips_sha256=sha256(args.strips), installation_sha256=sha256(args.installation),
               measured_details=measured, measured_summary=summarize(measured),
               installed_details=installed, installed_summary=summarize(installed)))


if __name__ == "__main__":
    main()

