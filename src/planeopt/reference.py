"""Shared aerodynamic reference conventions and model settings."""

import aerosandbox.numpy as np

NEURALFOIL_MODEL_SIZE = "medium"


def wing_reference(wing) -> dict:
    """Reference dimensions from the main wing.

    The span is the horizontal extent of the leading edge, mirrored when symmetric.
    The chord uses AeroSandbox's panel-area-weighted mean aerodynamic chord.
    """
    y = [section.xyz_le[1] for section in wing.xsecs]
    if wing.symmetric:
        span = 2 * np.max(np.abs(np.array(y)))
    else:
        span = np.max(np.array(y)) - np.min(np.array(y))
    return {
        "s_ref": wing.area(),
        "c_ref": wing.mean_aerodynamic_chord(),
        "b_ref": span,
    }


def moment_reference(x_cg, z_cg=0.0, *, y_cg=0.0) -> list:
    """Centre of gravity in AeroSandbox geometry axes (aft, right, up)."""
    return [x_cg, y_cg, z_cg]


def reference_provenance(airplane, x_cg, z_cg=0.0) -> dict:
    return {
        "area_convention": "main wing planform area",
        "chord_convention": "main wing mean aerodynamic chord",
        "span_convention": "main wing horizontally projected span",
        "area_m2": float(airplane.s_ref),
        "chord_m": float(airplane.c_ref),
        "span_m": float(airplane.b_ref),
        "moment_reference_xyz_m": [float(v) for v in moment_reference(x_cg, z_cg)],
    }
