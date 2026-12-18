"""Bounded local powered prediction with direct force and moment verification."""

from math import cos, isfinite, radians, sin

import numpy as np

from .fw_successor_direct import (
    ANGLE_LIMIT_DEG, AXIAL_TOL_N, GRAVITY, NORMAL_TOL_N, PITCH_TOL_NM, SIGNED_PITCH_STOP_GAP,
    THRUST_TOL_N, signed_pitch_travel_margins,
)
from .fw_successor_mission_roll import coefficients
from .mvp_flight import _forward_up


DIRECT_CHECK_LIMIT = 3
LOCAL_ITERATION_LIMIT = 8
POWER_LOOKUP_LIMIT = 1 + DIRECT_CHECK_LIMIT
# A steady check can predict cap thrust, then path at maximum thrust,
# then re-trim normal force and pitch at a clamped path.
TOTAL_LOCAL_ITERATION_LIMIT = 3 * DIRECT_CHECK_LIMIT * LOCAL_ITERATION_LIMIT
SEED_GAP = "Compatible mission seed with supported aerodynamic loads unavailable"
PREDICTION_ERRORS = (AttributeError, KeyError, TypeError, ValueError, np.linalg.LinAlgError)


def _support(state):
    if not state or state.get("aero_status") != "supported":
        return False
    drag = state.get("modeled_drag_n")
    return drag is not None and isfinite(drag) and drag > 0


def _local_state(evaluator, reference, weight, cg, channels, variable, fixed, initial, iteration):
    """Solve the predicted balances with fixed drag at the last supported point."""
    dims = reference["avl"]["reference"]["dimensions"]
    qs = reference["loads"]["state"]["q_pa"] * dims["area_m2"]
    qsc = qs * dims["chord_m"]
    d = coefficients(reference)
    matrix = np.array([[radians(qs * d["CLa"]), qs * d["CLd01"]],
                       [radians(qsc * d["Cma"]), qsc * d["Cmd01"]]])
    if not np.isfinite(matrix).all() or d["CLa"] <= 0:
        raise ValueError("Local powered derivatives unavailable")
    commands = np.array([reference["alpha_deg"], reference["elevator_deg"]])
    lift = reference["lift_n"]
    moment = reference["pitch_residual_nm"] - reference["thrust_moment_body_nm"][1]
    drag = reference.get("modeled_drag_n")
    forces, moments = evaluator.installation.loads(channels, cg)
    unit_force = forces.sum(axis=0)
    unit_moment = moments[:, 1].sum()

    def residual(vector):
        alpha, pitch = vector[:2]
        thrust = vector[2] if variable == "thrust" else fixed[0]
        gamma = radians(vector[2] if variable == "path" else fixed[1])
        forward, up = _forward_up(unit_force, alpha)
        aero_lift, aero_moment = np.array([lift, moment]) + matrix @ (vector[:2] - commands)
        values = [aero_lift + thrust * up - weight * cos(gamma),
                  aero_moment + thrust * unit_moment]
        jacobian = matrix.copy()
        jacobian[0, 0] += radians(thrust * forward)
        if variable == "path":
            jacobian = np.column_stack((jacobian, [radians(weight * sin(gamma)), 0.]))
            jacobian = np.vstack((jacobian, [-radians(thrust * up), 0., -radians(weight * cos(gamma))]))
        elif variable == "thrust":
            jacobian = np.column_stack((jacobian, [up, unit_moment]))
            jacobian = np.vstack((jacobian, [-radians(thrust * up), 0., forward]))
        if variable:
            values.append(thrust * forward - drag - weight * sin(gamma))
        return np.array(values), jacobian

    vector = np.array([*initial[:2], initial[2 if variable == "thrust" else 3]] if variable else initial[:2])
    for _ in range(LOCAL_ITERATION_LIMIT):
        iteration()
        values, jacobian = residual(vector)
        if np.linalg.norm(values, ord=np.inf) <= 1e-7:
            break
        vector -= np.linalg.solve(jacobian, values)
        if not np.isfinite(vector).all():
            raise ValueError("Local powered prediction diverged")
    else:
        raise ValueError("Local powered prediction exhausted")
    alpha, pitch = map(float, vector[:2])
    return (alpha, pitch, float(vector[2]) if variable == "thrust" else fixed[0],
            float(vector[2]) if variable == "path" else fixed[1])


def trim_powered(evaluator, row, seed, *, fallback=None, travel=None, recover_seedless=False):
    """Verify the local prediction or recover directly within the same work allowance."""
    condition, mode = row["condition"], row["mode"]
    attempts, predictions = [], []
    result = {}
    direct_checks = power_lookups = local_iterations = 0
    prediction_solves = []
    initialization = "mission parent"
    recovery_reason = None
    recovery_from = None
    if not _support(seed) and _support(fallback):
        seed, initialization = fallback, "power-off ancestor"
    power_points = {}

    def lookup_power(condition, required=None):
        nonlocal power_lookups
        if power_lookups >= POWER_LOOKUP_LIMIT:
            raise ValueError("Bounded powered electrical lookup allowance exhausted")
        power_lookups += 1
        return evaluator._power(condition) if required is None else evaluator._power(condition, required=required)

    def predict(variable, fixed):
        solve = dict(variable=variable or "fixed", iterations=0)
        prediction_solves.append(solve)

        def iteration():
            nonlocal local_iterations
            if local_iterations >= TOTAL_LOCAL_ITERATION_LIMIT:
                raise ValueError("Bounded total powered prediction allowance exhausted")
            local_iterations += 1
            solve["iterations"] += 1

        return _local_state(evaluator, reference, weight, cg, unit_channels, variable, fixed, initial, iteration)

    def predict_next(check):
        fixed = (maximum, cap)
        if mode == "full":
            predicted = predict(None, fixed)
        elif reference.get("modeled_drag_n") is None and check == 0:
            # Use the ordinary initial thrust to check aerodynamic support across a drag gap.
            support_thrust = min(maximum, .8 + weight * sin(radians(cap)))
            predicted = predict(None, (support_thrust, cap))
        else:
            predicted = predict("thrust", fixed)
            if predicted[2] > maximum:
                if mode == "steady" and cap > 0:
                    predicted = predict("path", fixed)
                    fixed = (maximum, max(0., min(cap, predicted[3])))
                if mode == "level" or not 0. <= predicted[3] <= cap:
                    predicted = predict(None, fixed)
        alpha, pitch, thrust, gamma = predicted
        if max(abs(alpha), abs(pitch)) > ANGLE_LIMIT_DEG or not 0 < thrust <= maximum:
            raise ValueError("Local powered command or thrust outside supported bounds")
        return predicted

    def outcome(status, gap=None, **fields):
        output = dict(result, mode=mode, status=status, gap=gap, attempts=attempts,
                      direct_evaluation_allowance=DIRECT_CHECK_LIMIT, direct_evaluations=direct_checks,
                      powered_prediction=dict(initialization=initialization, predictions=predictions,
                                              outcome=fields.pop("outcome"),
                                              power_lookups=power_lookups, power_lookup_allowance=POWER_LOOKUP_LIMIT,
                                              local_iterations=local_iterations,
                                              local_iteration_allowance=TOTAL_LOCAL_ITERATION_LIMIT,
                                              local_iteration_allowance_per_solve=LOCAL_ITERATION_LIMIT,
                                              prediction_solves=prediction_solves),
                      **fields)
        if recovery_reason:
            output["powered_prediction"].update(recovery_reason=recovery_reason, recovery_from=recovery_from)
        if status != "supported" and mode in ("level", "steady") and output.get("power") is not None:
            output.update(attempted_power=output["power"], power=None, electrical_power_w=None, throttle=None)
        return output

    def recover(reason, available=None):
        nonlocal result, attempts, direct_checks, initialization, recovery_reason, recovery_from
        recovery_from = initialization
        initialization = "bounded direct recovery"
        recovery_reason = reason

        def recovery_lookup(condition, required=None):
            if required is None and available is not None:
                return available
            return lookup_power(condition, required)

        result = evaluator.trim(condition, mode=mode, max_states=DIRECT_CHECK_LIMIT,
                                power_lookup=recovery_lookup, travel=travel, delivered_thrust=True)
        attempts = result["attempts"]
        direct_checks = len(attempts)
        gap = result["gap"]
        return outcome(result["status"], gap, outcome="control-limit" if gap == SIGNED_PITCH_STOP_GAP
                       else "direct-recovery")

    try:
        speed, mass, cg, _ = evaluator._inputs(condition)
        cap = condition.get("climb_path_limit_deg") if mode in ("full", "steady") else 0.
        if speed <= 0 or cap is None or not isfinite(cap) or not 0 <= cap < 90:
            raise ValueError("Missing or invalid path angle or speed")
        seed_supported = bool(seed and seed.get("aero_status") == "supported")
        if recover_seedless and not seed_supported:
            return recover(SEED_GAP)
        available = lookup_power(condition)
        maximum = available["thrust_n"]
        if available["violations"] or not isfinite(maximum) or maximum <= 0:
            raise ValueError("Installed full-power operating point invalid")
        power_points[maximum] = available
        if not seed_supported:
            raise ValueError(SEED_GAP)
        if not _support(seed):
            initialization += " with incomplete drag"
        reference = seed
        try:
            initial = [seed["alpha_deg"], seed["elevator_deg"], maximum, cap]
        except PREDICTION_ERRORS as error:
            if recover_seedless:
                return recover(str(error), available)
            raise
        weight = mass * GRAVITY
        channels = available.get("motor_thrusts_n", maximum)

        for check in range(DIRECT_CHECK_LIMIT):
            try:
                unit_channels = np.asarray(channels, dtype=float) / np.sum(channels)
                alpha, pitch, thrust, gamma = predict_next(check)
            except PREDICTION_ERRORS as error:
                if recover_seedless and check == 0:
                    return recover(str(error), available)
                raise
            if thrust not in power_points:
                power_points[thrust] = lookup_power(condition, thrust)
            power = power_points[thrust]
            applied = power["thrust_n"]
            if (power["violations"] or abs(applied - thrust) > THRUST_TOL_N
                    or recover_seedless and (not isfinite(applied) or applied <= 0)):
                raise ValueError("Installed electrical or requested thrust limit violated")
            requested = {"requested_thrust_n": None if mode == "full" else thrust} if recover_seedless else {}
            if requested:
                power = dict(power, **requested)
            thrust = applied
            predictions.append(dict(alpha_deg=alpha, elevator_deg=pitch, thrust_n=thrust, gamma_deg=gamma,
                                    purpose="support" if reference.get("modeled_drag_n") is None and mode != "full"
                                    else "verification" if check == 0 else "correction", **requested))
            direct_checks += 1
            captured = evaluator._capture(condition, alpha, pitch, 0., 0., 0., 0., 0., None, None)
            result = evaluator._forces(condition, captured, gamma, thrust, power, True)
            attempt = {name: result[name] for name in (
                "state_id", "alpha_deg", "elevator_deg", "gamma_deg", "thrust_n", "normal_residual_n",
                "pitch_residual_nm", "axial_excess_n", "counts",
            )}
            attempts.append(dict(attempt, **requested))
            if result["axial_excess_n"] is None:
                result["aero_status"] = "unresolved"
                return outcome("unresolved", "Incomplete matched strip profile drag", outcome="support-gap")
            balanced = (abs(result["normal_residual_n"]) <= NORMAL_TOL_N
                        and abs(result["pitch_residual_nm"]) <= PITCH_TOL_NM)
            result["aero_status"] = "supported" if balanced else "unresolved"
            axial = result["axial_excess_n"]
            if balanced and travel:
                margins = signed_pitch_travel_margins(result["elevator_deg"], travel)
                result["signed_pitch_travel_margin_deg"] = margins
                if min(margins.values()) < -1e-12:
                    return outcome("unresolved", SIGNED_PITCH_STOP_GAP, outcome="control-limit")
            if balanced and (mode == "full" or abs(axial) <= AXIAL_TOL_N):
                fields = {} if mode == "full" else dict(available_power=available,
                                                       climb_rate_m_s=speed * sin(radians(gamma)))
                return outcome("supported", outcome="first-pass" if len(attempts) == 1 else "corrected", **fields)
            if balanced and axial < -AXIAL_TOL_N and thrust == maximum and gamma == 0.:
                return outcome("unresolved", "Insufficient available thrust", outcome="insufficient-thrust",
                               insufficient_thrust=True, available_power=available)
            # Center the next prediction on measured forces, moments, drag and motor split.
            reference = result
            initial = [result["alpha_deg"], result["elevator_deg"], thrust, gamma]
            channels = power.get("motor_thrusts_n", thrust)
        return outcome("unresolved", "Bounded local powered allowance exhausted", outcome="exhausted")
    except (*PREDICTION_ERRORS, RuntimeError, OSError) as error:
        if direct_checks > len(attempts):
            result["aero_status"] = "unresolved"
            attempts.append(dict(predictions[-1], gap=str(error)))
            return outcome("unresolved", str(error), outcome="direct-check-gap")
        return outcome("unresolved", str(error), outcome="initialization-gap" if not attempts else "correction-gap")
