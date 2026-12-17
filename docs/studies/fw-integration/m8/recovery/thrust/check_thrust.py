"""Independent checks of compact installed-thrust rows and exact pitch comparisons."""

from math import cos, isfinite, radians, sin
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[6]))

from tools.fw_m3_balance_audit import add, body
from tools.fw_m8.physics import close, moment_at, require, vector
from tools.fw_m8.policy import REGISTERED_BALANCE_LIMITS, compare_registered_numerics
from tools.fw_m8.scoring import MetricKey, MetricValue


G = 9.80665
# Existing installed power lookup tolerance in fw_successor_direct.THRUST_TOL_N.
LOOKUP_TOL_N = .015


def historical_row(row, installation):
    """Replay stock-direct-v1, preserving its published scalar and channel loads."""
    requested = row["state"]["thrust_n"] if row["mode"] in ("level", "steady") else None
    return audit_row(row, installation, requested_n=requested, historical=True)


def _applied_power_source(state):
    if state.get("power"):
        return "power"
    if state.get("attempted_power") is not None:
        return "attempted_power"
    if state.get("insufficient_thrust"):
        return "available_power"
    return None


def corrected_row(row, installation):
    """Adapt the M7 v2 compact thrust fields introduced at e8dda648."""
    field = "requested_thrust_n"
    state = row["state"]
    prop = state["installed_propulsion"]
    power = prop["power"]
    requested = None
    if power is not None and row["mode"] in ("level", "steady", "full"):
        require(field in state and field in prop, "missing requested-thrust field")
        requested = state[field]
        require(requested == prop[field], "requested-thrust sources disagree")
        if _applied_power_source(state) == "available_power":
            available = state.get("available_power")
            require(available is not None and requested == available["thrust_n"],
                    "insufficient-thrust setpoint differs from saved maximum")
        else:
            require(field in power, "missing requested-thrust field")
        require(power.get(field, requested) == requested, "requested-thrust sources disagree")
        require(row["mode"] != "full" or requested is None, "full throttle has no requested lookup")
        attempts = [attempt for attempt in state["attempts"]
                    if "state_id" in attempt and attempt["state_id"] == state["state_id"]]
        require(len(attempts) == 1, "expected one returned attempt for the selected thrust observation")
        attempt, = attempts
        require(field in attempt and requested == attempt[field], "returned attempt used a different setpoint")
        require(state["thrust_n"] == attempt["thrust_n"], "returned attempt recorded a different applied thrust")
    return audit_row(row, installation, requested_n=requested)


def audit_row(row, installation, *, requested_n, historical=False):
    """Check a saved longitudinal observation against independently bound installation data.

    Pass the serialized request from the corrected schema's adapter. For full,
    static or off, None denotes the absence of a separate requested lookup.
    A partial row with compact loads can establish these identities too.
    """
    state, condition = row["state"], row["condition"]
    prop = state["installed_propulsion"]
    mode = row["mode"]
    supported = state["status"] == "supported"
    require(mode == prop["mode"], "installed mode differs from case role")
    axis, point = installation["thrust_axis"], installation["thrust_point_xyz_m"]
    vector(prop["thrust_axis_geometry"], axis, "installation axis")
    vector(prop["thrust_point_geometry_m"], point, "thrust application point")
    cg = condition["cg_xyz_m"]
    weight = condition["mass_kg"] * G

    operating_point = prop["power"]
    source = _applied_power_source(state)
    expected_power = state.get(source) if source else None
    require(operating_point == expected_power, f"installed power differs from saved source ({source})")
    require(state.get("thrust_n") is not None and prop.get("thrust_n") is not None,
            "missing observed installed thrust")
    if requested_n is not None:
        require(type(requested_n) in (int, float) and isfinite(requested_n) and requested_n >= 0,
                "invalid requested thrust")
    if mode == "off":
        require(operating_point is None and requested_n in (None, 0)
                and state.get("power") is None and state.get("electrical_power_w") is None,
                "power-off thrust evidence")
    if mode != "off" and supported:
        require(operating_point is not None and not operating_point["violations"],
                "supported point lacks a valid installed operating point")
    delivered = 0.0
    if operating_point is not None:
        channels = operating_point.get("motor_thrusts_n")
        require(isinstance(channels, list) and len(channels) == 1, "missing single-channel delivered thrust")
        delivered, = channels
        require(type(delivered) in (float, int) and isfinite(delivered) and delivered >= 0
                and operating_point["thrust_n"] == delivered, "delivered channel and power scalars disagree")
        if mode in ("level", "steady"):
            require(requested_n is not None, "powered lookup has no requested thrust")
        if requested_n is not None:
            close(delivered, requested_n, "requested/delivered lookup tolerance", LOOKUP_TOL_N)
            if available := state.get("available_power"):
                require(requested_n <= available["thrust_n"], "requested thrust exceeds saved availability")
        close(operating_point["speed_ms"], condition["speed_m_s"], "installed power airspeed")
        # A fitted state retains its applied operating point even when equilibrium is unresolved.
        electrical = operating_point["pack_current_a"] * operating_point["pack_voltage_v"]
        chemical = operating_point["pack_current_a"] * operating_point["open_circuit_v"]
        close(operating_point["electrical_power_w"], electrical, "terminal power")
        close(operating_point["chemical_power_w"], chemical, "chemical power")
        close(prop["electrical_power_w"], electrical, "installed terminal power")
        if supported:
            require(source == "power", "supported state lacks a released power point")
            close(state["electrical_power_w"], electrical, "published terminal power")
    historical_setpoint = historical and requested_n is not None
    scalar = requested_n if historical_setpoint else delivered
    require(state["thrust_n"] == prop["thrust_n"] == scalar,
            f"published thrust scalar differs from {'request' if historical_setpoint else 'delivered channel'}")
    force = tuple(delivered * component for component in body(axis))
    moment = moment_at((0., 0., 0.), force, point, cg)
    for published in (state, prop):
        vector(published["thrust_body_n"], force, "delivered thrust body vector")
        vector(published["thrust_moment_body_nm"], moment, "delivered thrust moment about CG")

    result = {"requested_n": requested_n, "delivered_n": delivered, "force_body_n": force,
              "thrust_moment_body_nm": moment, "applied_power_source": source if operating_point else None}
    if row["phase"] == "static":
        close(state["forward_thrust_n"], force[0], "static forward thrust")
        close(prop["forward_n"], force[0], "installed static forward thrust")
        close(state["thrust_to_weight"], force[0] / weight, "static thrust to weight")
        return result
    if state.get("loads") is None:
        require(not supported, "supported airborne state lacks compact loads")
        return result
    return result | _audit_airborne(row, force, moment, weight)


def _audit_airborne(row, thrust, thrust_moment, weight):
    state, condition = row["state"], row["condition"]
    loads, cg = state["loads"], condition["cg_xyz_m"]
    totals = loads["totals"]
    coefficients = totals["coefficients"]
    dimensions = condition["reference"]
    area, chord, span = (dimensions[key] for key in ("area_m2", "chord_m", "span_m"))
    q = .5 * condition["atmosphere"]["density_kg_m3"] * condition["speed_m_s"]**2
    close(loads["state"]["q_pa"], q, "dynamic pressure")
    qa = q * area
    aero_force = tuple(qa * coefficients[key] for key in ("CXtot", "CYtot", "CZtot"))
    native_moment = tuple(qa * length * coefficients[key] for length, key in (
        (span, "Cltot"), (chord, "Cmtot"), (span, "Cntot")))
    native_reference = totals["reference_xyz_m"]
    ref = state["avl"]["reference"]
    vector(ref["point_geometry_m"], native_reference, "AVL moment reference")
    vector(ref["actual_cg_geometry_m"], cg, "AVL actual CG")
    vector((ref["dimensions"][key] for key in ("area_m2", "chord_m", "span_m")),
           (area, chord, span), "AVL reference dimensions")
    vector(loads["state"]["cg_xyz_m"], cg, "loads actual CG")
    vector(totals["force_body_n"], aero_force, "compact aerodynamic body force")
    vector(totals["moment_body_about_reference_nm"], native_moment, "compact aerodynamic native moment")
    aero_at_cg = moment_at(native_moment, aero_force, native_reference, cg)
    vector(state["avl"]["moment"]["body_about_cg_nm"], aero_at_cg, "re-referenced aerodynamic moment")
    vector(state["force_body_n"], add(aero_force, thrust), "assembled body force")
    combined = add(aero_at_cg, thrust_moment)
    vector(state["moment_body_nm"], combined, "assembled body moment about CG")
    saved_moment = _paired_moment(state)

    close(state["alpha_deg"], coefficients["Alpha"], "AVL angle of attack")
    alpha, gamma = map(radians, (state["alpha_deg"], state["gamma_deg"]))
    forward = cos(alpha)*thrust[0] + sin(alpha)*thrust[2]
    up = sin(alpha)*thrust[0] - cos(alpha)*thrust[2]
    close(state["motor_forward_n"], forward, "forward thrust projection")
    close(state["motor_up_n"], up, "upward thrust projection")
    close(state["installed_propulsion"]["forward_n"], forward, "installed forward projection")
    close(state["installed_propulsion"]["up_n"], up, "installed upward projection")
    lift = qa * coefficients["CLtot"]
    close(totals["lift_n"], lift, "compact aerodynamic wind lift")
    close(state["lift_n"], lift, "published wind lift")
    normal = lift + up - weight*cos(gamma)
    close(state["normal_residual_n"], normal, "normal balance")
    drag = state.get("modeled_drag_n")
    saved_axial = state.get("axial_excess_n")
    axial = None if drag is None else forward - drag - weight*sin(gamma)
    if drag is None:
        require(saved_axial is None, "axial value without modeled drag")
    else:
        require(saved_axial is not None, "missing axial value for modeled drag")
        close(saved_axial, axial, "axial balance")

    if state["status"] == "supported":
        limits = REGISTERED_BALANCE_LIMITS
        require(abs(normal) <= limits["normal_force_n"] and abs(combined[1]) <= limits["pitch_moment_n_m"],
                "supported state exceeds registered trim limits")
        if row["mode"] == "full":
            require(axial is not None, "supported FULL state lacks modeled drag or axial balance")
        if row["mode"] in ("level", "steady"):
            require(axial is not None and abs(axial) <= limits["axial_force_n"],
                    "supported powered state exceeds registered axial limit")
    return {"q_pa": q, "normal_residual_n": normal, "axial_excess_n": axial, "body_moment_nm": saved_moment}


def _paired_moment(state):
    moment = state.get("moment_body_nm")
    require(isinstance(moment, (list, tuple)) and len(moment) == 3
            and all(type(v) in (float, int) and isfinite(v) for v in moment), "missing or invalid body moment")
    require(state.get("pitch_residual_nm") == moment[1], "pitch residual and body Y disagree")
    return tuple(moment)


def matched_moment(case_id, first, second):
    """Compare independently bound matching rows with one observation per moment component."""
    key = MetricKey(case_id, "moment")

    def observation(row):
        require(row["id"] == case_id, "mismatched signed comparison role")
        state = row["state"]
        if state.get("moment_body_nm") is None and state.get("pitch_residual_nm") is None:
            return {}
        return {key: MetricValue(_paired_moment(state), "N m", "body about installed CG",
                                 "aerodynamic plus thrust moment")}

    require(first["condition"] == second["condition"], "mismatched signed comparison condition")
    left, right = observation(first), observation(second)
    comparison, = compare_registered_numerics([key], left, right)
    pitch_sign_change = False
    if left and right:
        a, b = left[key].value[1], right[key].value[1]
        pitch_sign_change = (a > 0, a < 0) != (b > 0, b < 0)
    return comparison, int(pitch_sign_change)
