"""Direct M3 launch roll reference, using native matched-lift evaluations."""

from math import cos, isfinite, radians, sin

from .fw_successor_direct import NORMAL_TOL_N, PITCH_TOL_NM
from .mvp_fw_checks import roll_settings


ROLL_CALL_LIMIT = 9
ROLL_TOLERANCE = 2e-5
LIFT_TOLERANCE_N = .002


def coefficients(state):
    return state.get("avl", {}).get("stability", {}).get("coefficients", {})


def solve_roll(evaluator, condition, parent, pitch_offset, sign, travel, band, target, common):
    loads = parent.get("loads") or {}
    totals = loads.get("totals", {})
    parent_lift = totals.get("lift_n")
    target_cl = totals.get("coefficients", {}).get("CLtot")
    alpha = parent.get("alpha_deg")
    parent_pitch = parent.get("elevator_deg")
    dimensions = (parent.get("avl", {}).get("reference", {}).get("dimensions")
                  or parent.get("reference_dimensions") or getattr(evaluator, "reference_dimensions", {}))
    span = dimensions.get("span_m")
    area = dimensions.get("area_m2")
    attempts = []
    result = dict(status="unresolved", assessment="unresolved", attempts=attempts,
                  parent_supported=parent.get("status") == "supported", band_offset_deg=pitch_offset,
                  sign=sign)
    residuals = (("normal_residual_n", NORMAL_TOL_N), ("pitch_residual_nm", PITCH_TOL_NM))
    for key, limit in residuals:
        value = parent.get(key)
        if value is None or not isfinite(value) or abs(value) > limit:
            return result | {"gap": "Parent trim did not demonstrate normal and pitch balance"}
    if any(value is None or not isfinite(value) for value in
           (parent_lift, target_cl, alpha, parent_pitch, span, area)) or min(span, area) <= 0:
        return result | {"gap": "Parent matched lift, pitch, or AVL dimensions unavailable"}
    if not travel or band is None or target is None or common is None or not 0 < target < .10:
        return result | {"gap": "Signed travel, model band, helix target or common command unavailable"}
    helix = sign * target
    _, pitch, _, low, high = next(
        setting for setting in roll_settings({"deflection_deg": parent_pitch},
                                             {"wingtip_helix_min": target}, travel, band, full_roll=common)
        if setting[0] == pitch_offset and setting[2] == helix)
    bounds = low, high
    result.update(helix=helix, pitch_deg=pitch, available_roll_range_deg=[low, high],
                  target_cl=target_cl, parent_lift_n=parent_lift)

    def finish(**fields):
        if not result["parent_supported"] and fields.get("status") == "supported":
            fields["assessment"] = "unresolved"
            fields["authority_gap"] = "Parent trim has unresolved propulsion or aerodynamic support"
        return result | fields

    if low > high:
        return finish(status="supported", assessment="fail", travel_margin_deg=high-low,
                      gap="No signed differential travel interval at this pitch")
    speed = condition["speed_m_s"]
    rate = 2 * speed * helix / span
    moment_scale = .5 * condition["atmosphere"]["density_kg_m3"] * speed**2 * area * span
    evaluated = {}

    def probe(command):
        if command in evaluated:
            return evaluated[command]
        if len(attempts) == ROLL_CALL_LIMIT:
            raise ValueError("Direct roll allowance exhausted")
        row = evaluator.evaluate(condition, alpha, pitch, aileron_deg=command, p_rad_s=rate,
                                 target_cl=target_cl, with_profile=False)
        attempts.append(row)
        data = row.get("loads", {}).get("totals", {})
        lift = data.get("lift_n")
        moment = data.get("moment_body_about_cg_nm")
        if moment is None:
            moment = row.get("avl", {}).get("moment", {}).get("body_about_cg_nm")
        if (row.get("status") != "supported" or lift is None or moment is None
                or not isfinite(lift) or not isfinite(moment[0])):
            raise ValueError(row.get("gap") or "Native matched-lift rolling moment unavailable")
        if abs(lift-parent_lift) > LIFT_TOLERANCE_N:
            raise ValueError("Native roll setting missed the matched-lift tolerance")
        evaluated[command] = moment[0] / moment_scale, row
        return evaluated[command]

    def balanced(command, residual):
        return finish(status="supported", assessment="pass", required_roll_deg=command,
                      roll_residual=residual, travel_margin_deg=min(command-bounds[0], bounds[1]-command))

    try:
        neutral, direct = probe(0.)
        if neutral * helix >= 0:
            raise ValueError("Direct neutral response did not show restoring roll damping")
        slope = coefficients(direct)
        angle = radians(direct.get("alpha_deg", alpha))
        control = cos(angle)*slope.get("Cld02", 0.) - sin(angle)*slope.get("Cnd02", 0.)
        if not isfinite(control) or abs(control) < 1e-8:
            raise ValueError("Direct roll control effectiveness unresolved")
        command = -neutral / control
        for _ in range(2):
            if not low-1e-12 <= command <= high+1e-12:
                break
            command = min(max(command, low), high)
            residual, _ = probe(command)
            if abs(residual) <= ROLL_TOLERANCE:
                return balanced(command, residual)
            command -= residual/control
        lo, _ = probe(low)
        hi, _ = probe(high)
        if abs(lo) <= ROLL_TOLERANCE:
            return balanced(low, lo)
        if abs(hi) <= ROLL_TOLERANCE:
            return balanced(high, hi)
        if lo * hi > 0:
            return finish(status="supported", assessment="fail", travel_margin_deg=-min(abs(lo), abs(hi))/abs(control),
                          endpoint_residuals=[lo, hi], gap="Signed roll travel does not bracket a balanced command")
        while len(attempts) < ROLL_CALL_LIMIT:
            command = low - lo*(high-low)/(hi-lo)
            if command in evaluated:
                command = (low + high)/2
            if command in evaluated:
                break
            residual, _ = probe(command)
            if abs(residual) <= ROLL_TOLERANCE:
                return balanced(command, residual)
            if residual*lo > 0:
                low, lo = command, residual
            else:
                high, hi = command, residual
            if high-low <= 1e-12:
                break
        return finish(gap="Direct roll allowance exhausted")
    except ValueError as error:
        return finish(gap=str(error))
