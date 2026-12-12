"""Flying-wing directional stability and lateral dynamics from cruise AVL data."""

import math

import numpy as np

from .mvp_controls import AVL_AUTHORITY_BAND


_LATERAL_TERMS = ("CYb", "CYp", "CYr", "Clb", "Clp", "Clr", "Cnb", "Cnp", "Cnr")
_VARIED_TERMS = ("Cnb", "Clb", "Cnr", "Clp")
# The lateral model drops the workbook's Ixy and Iyz, which couple roll and yaw to pitch.
# Each is judged as |Iij| / sqrt(Iii Ijj), the share of the two axes' inertia it couples.
# Roll and yaw reach themselves only through pitch and back, so the modes move with the
# square of this ratio. At 0.01 on both products, a coupled lateral and short-period model
# of the probe wing keeps the Dutch roll damping ratio within 1e-4 and the roll and spiral
# roots within 0.1%, even with the short period tuned onto the Dutch roll
# (test_neglected_inertia_products_barely_move_the_lateral_modes).
# An off-centre receiver or ESC stays well below it. A heavy part far off centre does not.
INERTIA_ASYMMETRY_MAX = .01


def _number(values, key):
    try:
        value = float(values[key])
    except (KeyError, TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def lateral_directional(result, cnb_min=.04, *, band=AVL_AUTHORITY_BAND):
    """Check AVL yaw stiffness and dihedral effect at the evaluated cruise state."""
    cnb, clb = (_number(result, key) for key in ("Cnb", "Clb"))
    if cnb is None or clb is None:
        return None, "AVL cruise Cn_beta and Cl_beta are required", {}
    cnb_band = sorted((cnb * (1 - band), cnb * (1 + band)))
    clb_band = sorted((clb * (1 - band), clb * (1 + band)))
    nominal_failures = [name for name, failed in (
        ("Cn_beta", cnb < cnb_min), ("Cl_beta", clb >= 0),
    ) if failed]
    band_failures = [name for name, failed in (
        ("Cn_beta", cnb_band[0] < cnb_min), ("Cl_beta", clb_band[-1] >= 0),
    ) if failed]
    passed = False if nominal_failures else None if band_failures else True
    message = f"AVL Cn_beta {cnb:+.4f}/rad (minimum {cnb_min:.4f}/rad), Cl_beta {clb:+.4f}/rad (must be negative)"
    if nominal_failures:
        message += f". Cruise limit missed by {', '.join(nominal_failures)}"
    elif band_failures:
        message += f". AVL band limit missed by {', '.join(band_failures)}"
    return passed, message, dict(
        solver="AVL", Cn_beta_per_rad=cnb, Cl_beta_per_rad=clb, Cn_beta_min_per_rad=cnb_min,
        avl_band=band, Cn_beta_band_per_rad=cnb_band, Cl_beta_band_per_rad=clb_band,
        expected_status="fail" if nominal_failures else "pass",
        worst_status="fail" if band_failures else "pass",
        nominal_failures=nominal_failures, band_failures=band_failures,
    )


def elevon_yaw(result):
    """Report AVL differential-elevon yaw for CHARTER I24."""
    cl, cn = (_number(result, key) for key in ("Cl_roll", "Cn_roll"))
    sense = None
    if cl is not None and cn is not None:
        sense = "proverse" if cl * cn > 0 else "adverse" if cl * cn < 0 else "neutral"
    return dict(solver="AVL", Cl_delta_a_per_deg=cl, Cn_delta_a_per_deg=cn, yaw_sense=sense)


def _lateral_matrix(derivatives, *, speed, density, mass, inertia, area, span, alpha, apparent_mass, apparent_inertia):
    """Linearize symmetric level cruise about stability axes [beta, p, r, bank]."""
    # Input is a physical inertia tensor about the CG in model geometry axes.
    # Both x and z reverse going into body axes, so the x/z block is unchanged.
    # Rotate that block through the operating alpha to match AVL ST derivatives.
    sine, cosine = math.sin(alpha), math.cos(alpha)
    rotation = np.array([[cosine, sine], [-sine, cosine]])
    lateral_inertia = rotation @ (inertia + density * apparent_inertia)[np.ix_((0, 2), (0, 2))] @ rotation.T
    rate_scale = span / (2 * speed)
    pressure_area = .5 * density * speed**2 * area
    y, l, n = (np.array([derivatives[f"{coefficient}{axis}"] for axis in "bpr"])
               * [1, rate_scale, rate_scale] for coefficient in ("CY", "Cl", "Cn"))
    lateral_mass = mass + density * apparent_mass[1, 1]
    y *= pressure_area / (lateral_mass * speed)
    # Angular rates act on the apparent as well as rigid-body linear momentum.
    stability_mass = rotation @ (density * apparent_mass)[np.ix_((0, 2), (0, 2))] @ rotation.T
    y[1] += stability_mass[1, 0] / lateral_mass
    y[2] -= (mass + stability_mass[0, 0]) / lateral_mass
    moment_rows = np.linalg.solve(lateral_inertia, pressure_area * span * np.array([l, n]))
    return np.array([
        [*y, 9.81 / speed],
        [*moment_rows[0], 0],
        [*moment_rows[1], 0],
        [0, 1, 0, 0],
    ])


def _mode_metrics(roots, damping_min, spiral_min, references):
    oscillating = [root for root in roots if root.imag > 1e-7]
    real = sorted(root.real for root in roots if abs(root.imag) <= 1e-7)
    values = dict(roots_per_s=[dict(real=float(root.real), imag=float(root.imag)) for root in roots])
    if len(oscillating) != 1 or len(real) != 2:
        return values | dict(status="fail", failures=["distinct Dutch roll, roll and spiral modes"])
    dutch, = oscillating
    roll, spiral = sorted(real, key=abs, reverse=True)
    frequency = float(abs(dutch))
    damping = float(-dutch.real / frequency)
    roll_time = -1 / float(roll) if roll < 0 else None
    spiral_double = math.log(2) / float(spiral) if spiral > 0 else None
    failures = [label for label, failed in (
        ("Dutch roll damping", damping < damping_min),
        ("roll stability", roll >= 0),
        ("spiral time to double", spiral_double is not None and spiral_double < spiral_min),
    ) if failed]
    return values | dict(
        status="fail" if failures else "pass", failures=failures,
        dutch_roll_frequency_rad_s=frequency, dutch_roll_damping_ratio=damping,
        dutch_roll_damped_frequency_rad_s=float(dutch.imag),
        dutch_roll_damping_rate_per_s=float(-dutch.real),
        roll_eigenvalue_per_s=float(roll), roll_time_constant_s=roll_time, roll_stable=bool(roll < 0),
        spiral_eigenvalue_per_s=float(spiral), spiral_stable=bool(spiral < 0),
        spiral_time_constant_s=-1 / float(spiral) if spiral != 0 else None,
        spiral_time_to_double_s=spiral_double,
        reference_comparisons=dict(
            dutch_roll_frequency=frequency >= references[0],
            dutch_roll_damping_rate=float(-dutch.real) >= references[1],
            roll_time_constant=roll_time is not None and roll_time <= references[2],
        ),
    )


def lateral_modes(result, *, speed, density, mass, inertia, area, chord, span,
                  dutch_damping_min=.08, spiral_time_to_double_min=20, band=AVL_AUTHORITY_BAND,
                  frequency_reference=.4, damping_rate_reference=.15, roll_time_reference=1.4):
    """Apply W12 at one cruise state, including all eight one-at-a-time AVL perturbations."""
    derivatives = {key: _number(result, key) for key in _LATERAL_TERMS}
    alpha_deg = _number(result, "alpha")
    if alpha_deg is None or any(value is None for value in derivatives.values()):
        return None, "AVL cruise stability-axis derivatives and angle of attack are required", {}
    inertia = np.asarray(inertia, dtype=float)
    conditions = (speed, density, mass, area, chord, span)
    if any(value is None or not math.isfinite(value) or value <= 0 for value in conditions):
        return None, "Mass, cruise conditions and AVL reference dimensions are required", {}
    if (inertia.shape != (3, 3) or not np.all(np.isfinite(inertia))
            or not np.allclose(inertia, inertia.T) or np.min(np.linalg.eigvalsh(inertia)) <= 0):
        return None, "A positive-definite workbook inertia tensor about the CG is required", {}
    asymmetry = dict(
        Ixy_ratio=float(abs(inertia[0, 1]) / math.sqrt(inertia[0, 0] * inertia[1, 1])),
        Iyz_ratio=float(abs(inertia[1, 2]) / math.sqrt(inertia[1, 1] * inertia[2, 2])),
        limit=INERTIA_ASYMMETRY_MAX,
    )
    worst_ratio = max(asymmetry["Ixy_ratio"], asymmetry["Iyz_ratio"])
    if worst_ratio > INERTIA_ASYMMETRY_MAX:
        return None, (f"The lateral model neglects roll-pitch and pitch-yaw inertia coupling, and the workbook's "
                      f"reaches {worst_ratio:.3g} of the axes' inertia (limit {INERTIA_ASYMMETRY_MAX:g}). "
                      "Move the off-centre mass toward the centreline"), dict(inertia_asymmetry=asymmetry)
    asymmetry["treatment"] = "Ixy and Iyz neglected"
    apparent_mass = np.asarray(result.get("apparent_mass_per_density", np.zeros((3, 3))), dtype=float)
    apparent_inertia = np.asarray(result.get("apparent_inertia_per_density", np.zeros((3, 3))), dtype=float)
    if any(matrix.shape != (3, 3) or not np.all(np.isfinite(matrix))
           for matrix in (apparent_mass, apparent_inertia)):
        return None, "AVL apparent mass or inertia is invalid", {}
    matrix_args = dict(speed=speed, density=density, mass=mass, inertia=inertia, area=area,
                       span=span, alpha=math.radians(alpha_deg),
                       apparent_mass=apparent_mass, apparent_inertia=apparent_inertia)
    references = (frequency_reference, damping_rate_reference, roll_time_reference)

    def solve(values):
        matrix = _lateral_matrix(values, **matrix_args)
        return _mode_metrics(np.linalg.eigvals(matrix), dutch_damping_min, spiral_time_to_double_min, references)

    expected = solve(derivatives)
    sensitivity = []
    for key in _VARIED_TERMS:
        for fraction in (-band, band):
            perturbed = derivatives[key] * (1 + fraction)
            sensitivity.append(dict(derivative=key, relative_change=fraction, value=perturbed,
                                    **solve(derivatives | {key: perturbed})))
    failed_edges = [f"{row['derivative']} {row['relative_change']:+.0%}" for row in sensitivity
                    if row["status"] == "fail"]
    detail = dict(
        solver="AVL", mass_kg=mass, inertia_kg_m2=inertia.tolist(),
        inertia_asymmetry=asymmetry, speed_m_s=speed, density_kg_m3=density,
        apparent_mass_per_density=apparent_mass.tolist(), apparent_inertia_per_density=apparent_inertia.tolist(),
        alpha_deg=alpha_deg, area_m2=area, chord_m=chord, span_m=span, derivatives=derivatives,
        Cl_beta_over_Cn_beta=derivatives["Clb"] / derivatives["Cnb"] if derivatives["Cnb"] != 0 else None,
        dutch_roll_damping_min=dutch_damping_min, spiral_time_to_double_min_s=spiral_time_to_double_min,
        dutch_roll_frequency_reference_rad_s=frequency_reference,
        dutch_roll_damping_rate_reference_per_s=damping_rate_reference,
        roll_time_constant_reference_s=roll_time_reference, avl_band=band, expected=expected,
        sensitivity=sensitivity, expected_status=expected["status"],
        worst_status="fail" if failed_edges or expected["status"] == "fail" else "pass",
    )
    if expected["status"] == "fail":
        return False, f"AVL cruise modes miss: {', '.join(expected['failures'])}", detail
    if failed_edges:
        return None, f"AVL cruise modes meet limits at expected values. AVL band limit missed at {', '.join(failed_edges)}", detail
    return True, "AVL cruise modes meet limits at expected values and all band edges", detail
