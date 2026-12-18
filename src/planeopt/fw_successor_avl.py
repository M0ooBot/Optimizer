"""Direct attached-flow AVL evidence and fixed-command reference cases."""

from copy import copy, deepcopy
from dataclasses import dataclass, replace
from hashlib import sha256
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from .mvp_fw_avl import AVL_ALPHA_LIMIT_DEG, AVL_CONTROL_LIMIT_DEG
from .fw_successor_native import (
    _body_strips, _budget, _native_strips, _run, _total_counts, _totals, _validate_stability,
)


def _vector3(value):
    vector = np.asarray(value, dtype=float)
    if vector.shape != (3,) or not np.isfinite(vector).all():
        raise ValueError("Expected a finite XYZ vector")
    return vector


def transfer_body_moment(moment_nm, force_n, from_geometry_m, to_geometry_m):
    """Translate a body-axis moment between references given in geometry axes."""
    arm = (_vector3(from_geometry_m) - _vector3(to_geometry_m)) * [-1, 1, -1]
    return (_vector3(moment_nm) + np.cross(arm, _vector3(force_n))).tolist()


@dataclass(frozen=True)
class FixedAVLState:
    alpha_deg: float
    pitch_deg: float = 0.
    roll_deg: float = 0.
    reference_xyz_m: tuple[float, float, float] | None = None
    chordwise_panels: int | None = None


def run_fixed_avl(prepared, state, work_dir, *, cutoff=None):
    """Capture one fresh, zero-sideslip, zero-rate attached-flow reference state."""
    if not isfinite(state.alpha_deg) or abs(state.alpha_deg) > AVL_ALPHA_LIMIT_DEG:
        raise ValueError("Fixed alpha is outside the attached-flow study range")
    pitch_roll = (state.pitch_deg, state.roll_deg)
    if not all(isfinite(value) for value in pitch_roll) or sum(map(abs, pitch_roll)) > AVL_CONTROL_LIMIT_DEG:
        raise ValueError("Fixed combined control command is outside the attached-flow study range")
    analysis = copy(prepared.avl)
    analysis.op_point = copy(analysis.op_point)
    analysis.op_point.alpha = state.alpha_deg
    analysis.pitch, analysis.roll = pitch_roll
    if state.reference_xyz_m is not None:
        analysis.xyz_ref = _vector3(state.reference_xyz_m).tolist()
    if state.chordwise_panels is not None:
        if type(state.chordwise_panels) is not int or not 2 <= state.chordwise_panels <= 40:
            raise ValueError("Fixed-case chordwise panel count must be an integer from 2 to 40")
        analysis.airplane = deepcopy(analysis.airplane)
        for wing in analysis.airplane.wings:
            wing.analysis_specific_options[type(analysis)]["chordwise_resolution"] = state.chordwise_panels
    geometry = dict(prepared.geometry, condition=dict(prepared.geometry["condition"], basis="fixed controls and alpha"))
    bound = replace(prepared, avl=analysis, geometry=geometry)
    expected = dict(Alpha=state.alpha_deg, pitch=state.pitch_deg, roll=state.roll_deg)
    _budget(cutoff)
    with TemporaryDirectory(prefix="native-avl-fixed-", dir=work_dir) as folder:
        return _run(bound, Path(folder), cutoff, None, None, fixed_state=expected)


def enrich_avl(prepared, native_result):
    """Recover direct derivatives and moment closure from one captured native case."""
    loads = native_result.loads
    artifacts = native_result.artifacts
    totals_text = artifacts["totals.txt"].decode("ascii")
    coefficients = _totals(totals_text)
    bound_coefficients = loads["totals"]["coefficients"]
    legacy_optional = {"CDvis", "CDind"}
    if ({*coefficients} - {*bound_coefficients} - legacy_optional
            or any(coefficients.get(name) != value for name, value in bound_coefficients.items())):
        raise ValueError("Direct AVL evidence refers to inconsistent state totals")
    derivatives = _validate_stability(artifacts["stability.txt"].decode("ascii"), coefficients,
                                      _total_counts(totals_text))
    strips = _native_strips(artifacts["strips.txt"].decode("ascii"))
    body = _body_strips(artifacts["body.txt"].decode("ascii"))
    reference = loads["totals"].get("reference_xyz_m", loads["state"]["cg_xyz_m"])
    q = loads["state"]["q_pa"]
    dimensions = prepared.geometry["reference_dimensions"]
    q_area = q * dimensions["area_m2"]
    strip_moments = []
    moment_sum = np.zeros(3)
    for strip in loads["strips"]:
        identifier = strip["strip_id"]
        body_row = body.pop(identifier)
        quarter_chord = body_row[1:4]
        force = q * strip["area_m2"] * np.asarray(body_row[8:11])
        local = q * strip["area_m2"] * strip["chord_m"] * np.asarray(body_row[11:14])
        about_reference = transfer_body_moment(local, force, quarter_chord, reference)
        strip_moments.append(dict(strip_id=identifier, quarter_chord_xyz_m=quarter_chord,
                                  moment_body_about_quarter_chord_nm=local.tolist(),
                                  moment_body_about_reference_nm=about_reference))
        moment_sum += about_reference
    if body:
        raise ValueError("Unmatched FSB strip moments")
    totals = loads["totals"]
    direct = totals.get("moment_body_about_reference_nm", totals.get("moment_body_about_cg_nm"))
    moment_error = (moment_sum - direct).tolist()
    tolerance = loads["closure"]["tolerance_n"] * max(dimensions["span_m"], dimensions["chord_m"])
    if any(abs(value) > tolerance for value in moment_error):
        raise ValueError(f"AVL strip moment closure exceeded {tolerance:g} N m: {moment_error}")
    cg = loads["state"]["cg_xyz_m"]
    lattice = {name: sha256(raw).hexdigest() for name, raw in sorted(artifacts.items())
               if name == "airplane.avl" or name.startswith("airplane.avl.af")}
    if "airplane.avl" not in lattice:
        raise ValueError("Missing AVL mesh identity")
    if not isfinite(q_area) or q_area <= 0:
        raise ValueError("Invalid AVL dynamic pressure or reference area")
    return dict(
        schema="fw-successor-avl-reference-v1",
        source_sha256={name: sha256(artifacts[name]).hexdigest()
                       for name in ("commands.txt", "totals.txt", "stability.txt", "body.txt", "strips.txt", "cpoml.dat")},
        condition=loads["condition"], support=loads["support"], state=loads["state"],
        solver=loads["solver"], counts=native_result.counts,
        reference=dict(dimensions=dimensions, point_geometry_m=reference, actual_cg_geometry_m=cg),
        axes=loads["axes"],
        mesh=dict(lattice_sha256=lattice, surfaces=[
            dict(name=name, chordwise_panels=chordwise, strips=len(rows)) for name, chordwise, rows in strips
        ]),
        stability=dict(
            axes="AVL stability axes (body rotated about Y by solved alpha)",
            incidence_units="coefficient per radian of alpha (a) or beta (b)",
            rate_units="coefficient per p′b/(2V), q′c/(2V), or r′b/(2V)",
            control_units="coefficient per degree of commanded deflection",
            controls=dict(d01="pitch, both trailing edges down for positive", d02="roll, right down and left up for positive"),
            coefficients={name: value for name, value in derivatives.items() if name != "Xnp"},
            neutral_point_x_geometry_m=derivatives["Xnp"],
        ),
        force=dict(body_n=totals["force_body_n"], wind_n=totals["force_wind_n"], closure=loads["closure"]),
        moment=dict(body_about_reference_nm=direct,
                    body_about_cg_nm=transfer_body_moment(direct, totals["force_body_n"], reference, cg),
                    strip_sum_body_about_reference_nm=moment_sum.tolist(),
                    strip_residual_body_nm=moment_error, tolerance_nm=tolerance, strips=strip_moments),
        induced_drag=dict(method="AVL Trefftz plane CDff", coefficient=coefficients["CDff"],
                          force_n=totals["trefftz_induced_drag_n"], q_area_n=q_area),
    )
