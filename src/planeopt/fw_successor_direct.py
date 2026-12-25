"""Bounded direct flying-wing force, moment, and installed propulsion reference."""

from copy import copy
from dataclasses import replace
from math import atan2, cos, degrees, isfinite, radians, sin
from pathlib import Path

import numpy as np

from .atmosphere import Atmosphere
from .fw_successor_avl import enrich_avl
from .fw_successor_derivatives import derivative_policy
from .fw_successor_direct_avl import DirectAVLSession
from .fw_successor_native import _budget, prepare_native
from .fw_successor_profile import PRIMARY_WINDOW, SENSITIVITY_WINDOW, _policy, body_to_stability, run_profile
from .mvp_evaluate import _mass_setup, _power_installation, _read_bound_inputs, hand_launch_policy
from .mvp_flight import GRAVITY, ThrustInstallation, _forward_up


NORMAL_TOL_N = .003
PITCH_TOL_NM = .0003
AXIAL_TOL_N = .01
THRUST_TOL_N = .015
MAX_TRIM_STATES = 12
ANGLE_LIMIT_DEG = 20.
SIGNED_PITCH_STOP_GAP = "Installed signed control stop exceeded"
_MODE_ALIASES = {"power-off": "off", "steady-cap": "steady", "steady-level": "level"}


def signed_pitch_travel_margins(command, travel):
    return {side: min(command - stops["min"], stops["max"] - command) for side, stops in travel.items()}


class DirectEvaluator:
    """Assess matching states within one bound lattice and installed power model."""

    def __init__(self, prepared, power=None, installation=None, *, auxiliary_power_w=0., power_gap=None,
                 chords=12, cutoff=None, work_dir=None, artifact_sink=None, fresh=True,
                 profile_window=PRIMARY_WINDOW, legacy_hinge=False, max_trim_states=MAX_TRIM_STATES):
        if type(chords) is not int or not 2 <= chords <= 40:
            raise ValueError("Chordwise panel count must be an integer from 2 to 40")
        if profile_window not in (PRIMARY_WINDOW, SENSITIVITY_WINDOW):
            raise ValueError("Unknown profile lookup window")
        if type(max_trim_states) is not int or not 1 <= max_trim_states <= MAX_TRIM_STATES:
            raise ValueError("Invalid direct trim allowance")
        self.prepared = prepared
        self.power = power
        self.installation = installation
        self.auxiliary_power_w = auxiliary_power_w
        self.power_gap = power_gap
        self.profile_window = profile_window
        self.legacy_hinge = legacy_hinge
        self.quantities = {}
        self.mission_bindings = dict(
            prepared.bindings, chordwise_panels=chords,
            profile=_policy(profile_window, legacy_hinge=legacy_hinge),
            profile_derivatives=derivative_policy(),
            installation=prepared.geometry["installation"], auxiliary_power_w=auxiliary_power_w,
            max_trim_states=max_trim_states,
            native_session_policy="fresh per state" if fresh else "unsafe CPOML reuse diagnostic",
        )
        self.cutoff = cutoff
        self.artifact_sink = artifact_sink
        self.fresh = fresh
        self.max_trim_states = max_trim_states
        self.session = DirectAVLSession(prepared, chords, work_dir, cutoff)
        self.power_calls = 0
        self._available = {}
        self.available_power_cache = None
        self._mass_at = None

    @classmethod
    def from_revision(cls, design_folder, revision, *, catalog_dir=None, avl_command=None, fins=True,
                      native_speed_ms=None, claf=None, **options):
        design = Path(design_folder)
        catalog = Path(catalog_dir) if catalog_dir else design.parent.parent / "catalog"
        template = ({} if native_speed_ms is None else
                    dict(speed_ms=native_speed_ms, allow_static_template=native_speed_ms == 0.))
        prepared = prepare_native(design, revision, catalog_dir=catalog, avl_command=avl_command, fins=fins,
                                 claf=claf, **template)
        bound = _read_bound_inputs(design, revision, None, None, catalog, "auto")
        reserve = bound.quantities.get("cruise_endurance", {}).get("usable_energy_multiplier", 1.)
        factory, _, gap, motors = _power_installation(bound.inputs, bound.catalog, reserve, bound.table_policy)
        watts = hand_launch_policy(bound.intent["flight_cases"])[-1].expected
        try:
            installation = ThrustInstallation.from_motors(motors)
        except ValueError as error:
            installation = None
            gap = str(error)
        evaluator = cls(prepared, factory({}) if factory else None, installation,
                        auxiliary_power_w=watts, power_gap=gap, **options)
        evaluator._mass_at, _ = _mass_setup(bound.candidate, bound.inputs, bound.catalog, bound.hashes,
                                          hand_launch=True)
        evaluator.quantities = bound.quantities
        evaluator.mission_bindings["installed_power"] = dict(
            power_channels=[[bound.inputs.parts[key].catalog_id for key in channel]
                            for channel in bound.inputs.power_channels],
            battery=bound.inputs.parts["battery"].catalog_id, table_policy=bound.table_policy,
            usable_energy_multiplier=reserve,
        )
        return evaluator

    def mass_at(self, placement, level="expected"):
        """Resolve mass and inertia at one named workbook placement."""
        if self._mass_at is None:
            raise ValueError("No installed mass model is bound")
        try:
            return self._mass_at(placement, 0., level=level)
        except KeyError:
            return None

    def __enter__(self):
        return self

    def close(self):
        self.session.close()

    def __exit__(self, *_):
        self.close()

    @property
    def counts(self):
        return dict(native_invocations=self.session.operating_points, operating_points=self.session.operating_points,
                    process_starts=self.session.process_starts, native_s=self.session.native_s,
                    electrical_solves=self.power_calls, lifting_line_attempts=0, retries=0)

    def _air(self, condition):
        air = condition["atmosphere"]
        if isinstance(air, Atmosphere):
            return air
        state = Atmosphere.from_provenance(air)
        if "density_kg_m3" in air and not np.isclose(state.rho, air["density_kg_m3"], rtol=1e-8, atol=0.):
            raise ValueError("Declared density disagrees with pressure and temperature")
        return state

    def _inputs(self, condition):
        speed, mass = condition["speed_m_s"], condition["mass_kg"]
        cg = np.asarray(condition["cg_xyz_m"], dtype=float)
        if not (cg.shape == (3,) and np.isfinite(cg).all() and isfinite(speed) and speed >= 0
                and isfinite(mass) and mass > 0):
            raise ValueError("Direct condition requires nonnegative speed and finite installed mass and XYZ CG")
        return speed, mass, cg.tolist(), self._air(condition)

    def _power(self, condition, required=None):
        if self.power is None or self.installation is None:
            raise ValueError(self.power_gap or "Installed power or thrust geometry unavailable")
        speed, _, _, air = self._inputs(condition)
        auxiliary = condition.get("auxiliary_power_w", self.auxiliary_power_w)
        duration = condition.get("segment_duration_s")
        voltage = condition.get("open_circuit_v")
        key = speed, air.pressure_pa, air.temperature_k, auxiliary, duration, voltage
        if required is None and self.available_power_cache is None and key in self._available:
            return self._available[key]
        def solve():
            _budget(self.cutoff)
            self.power_calls += 1
            return self.power.operating_point(speed, air, required_thrust_n=required,
                                              auxiliary_power_w=auxiliary, segment_duration_s=duration,
                                              open_circuit_v=voltage)

        if self.available_power_cache is None:
            result = solve()
        elif required is None:
            result = self.available_power_cache.lookup(key, solve)
        else:
            self.available_power_cache.trace("power_call", mode="required")
            result = solve()
        if required is None and self.available_power_cache is None:
            self._available[key] = result
        return result

    def _capture(self, condition, alpha, pitch, roll, p, q, beta, r, target_cl, target_cm):
        speed, mass, cg, air = self._inputs(condition)
        if speed <= 0 or not all(map(isfinite, (alpha, pitch, roll, p, q, beta, r))):
            raise ValueError("Direct aerodynamic states require positive speed and finite controls and rates")
        if max(abs(alpha), abs(beta), abs(pitch) + abs(roll)) > ANGLE_LIMIT_DEG:
            raise ValueError("State outside attached-flow angle or combined command bounds")
        reference = condition.get("native_reference_xyz_m", cg)
        if list(reference) != cg and any((p, q, r)):
            raise ValueError("Direct rotary state requires the actual CG as native reference")
        geometry = self.prepared.geometry
        native_condition = dict(geometry["condition"], **air.provenance())
        native_condition.update(phase=condition.get("phase", "direct"), day=condition.get("day"),
                                mass_level=condition.get("mass_case"), workbook_case=condition.get("placement"),
                                speed_ms=speed, basis="direct attached-flow state")
        bound_geometry = dict(geometry, condition=native_condition,
                              mass=dict(geometry["mass"], mass_kg=mass, cg_xyz_m=cg))
        analysis = copy(self.session.template)
        analysis.xyz_ref = list(reference)
        analysis.pitch, analysis.roll = pitch, roll
        analysis.op_point = copy(analysis.op_point)
        analysis.op_point.velocity, analysis.op_point.atmosphere = speed, air.asb()
        analysis.op_point.alpha, analysis.op_point.beta = alpha, beta
        analysis.op_point.p, analysis.op_point.q, analysis.op_point.r = p, q, r
        span, chord = float(analysis.airplane.b_ref), float(analysis.airplane.c_ref)
        expected = {"Beta": beta, "pb/2V": p * span / (2 * speed), "qc/2V": q * chord / (2 * speed),
                    "rb/2V": r * span / (2 * speed), "roll": roll}
        expected.update({"Alpha": alpha} if target_cl is None else {"CLtot": target_cl})
        expected.update({"pitch": pitch} if target_cm is None else {"Cmtot": target_cm})
        prepared = replace(self.prepared, geometry=bound_geometry, avl=analysis)
        try:
            native = self.session.run(prepared, expected, lift_constraint=target_cl, pitch_constraint=target_cm,
                                      artifact_sink=self.artifact_sink)
        finally:
            if self.fresh:
                self.session.close()
        avl = enrich_avl(prepared, native)
        state = native.loads["state"]
        if max(abs(state["alpha_deg"]), abs(state["pitch_deg"]) + abs(roll)) > ANGLE_LIMIT_DEG:
            raise ValueError("Native solution outside attached-flow angle or combined command bounds")
        return prepared, native, avl

    def _forces(self, condition, captured, gamma, thrust, power, with_profile):
        prepared, native, avl = captured
        loads = native.loads
        alpha, elevator, aileron = (loads["state"][k] for k in ("alpha_deg", "pitch_deg", "roll_deg"))
        cg, weight = loads["state"]["cg_xyz_m"], loads["state"]["weight_n"]
        force = np.zeros(3)
        motor_moment = np.zeros(3)
        if thrust:
            if self.installation is None:
                raise ValueError("Installed thrust axis and application point are required")
            channel_thrust = power.get("motor_thrusts_n", thrust) if power else thrust
            forces, moments = self.installation.loads(channel_thrust, cg)
            force, motor_moment = forces.sum(axis=0), moments.sum(axis=0)
        sign = np.array([-1, 1, -1])
        motor_forward, motor_up = _forward_up(force, alpha)
        total_moment = np.asarray(avl["moment"]["body_about_cg_nm"]) + motor_moment * sign
        avl_force = np.asarray(loads["totals"]["force_body_n"])
        total_force = avl_force + force * sign
        profile = run_profile(prepared, native, cutoff=self.cutoff, window=self.profile_window,
                              legacy_hinge=self.legacy_hinge) if with_profile else None
        modeled_force = drag = axial = gap = None
        omissions = ["Installation drag moments, propeller torque and slipstream"]
        lift = loads["totals"]["lift_n"]
        normal = lift + motor_up - weight * cos(radians(gamma))
        if profile is None:
            omissions.append("Profile loads excluded for inviscid diagnostic")
        elif profile["status"] != "complete":
            gap = "Incomplete matched strip profile drag"
            normal = lift = total_moment = None
        else:
            rotation = body_to_stability(alpha)
            # Remove exactly the near-field axial component present in the body
            # vector. AVL's independently rounded CDtot can differ by a few ulps
            # of the printed coefficients.
            near_drag = -float(rotation[0] @ avl_force)
            induced = loads["totals"]["trefftz_induced_drag_n"]
            aero_force = avl_force + (near_drag - induced) * rotation[0] + profile["force_body_n"]
            total_moment += profile["moment_body_about_cg_nm"]
            modeled = aero_force + force * sign
            modeled_force = modeled.tolist()
            drag = -float(rotation[0] @ aero_force)
            lift = -float(rotation[2] @ aero_force)
            normal = -float(rotation[2] @ modeled) - weight * cos(radians(gamma))
            axial = float(rotation[0] @ modeled) - weight * sin(radians(gamma))
        return dict(condition=dict(prepared.geometry["condition"]), status="unresolved" if gap else "supported", gap=gap,
                    loads=loads, avl=avl, profile=profile, counts=native.counts, state_id=self.session.operating_points,
                    alpha_deg=alpha, elevator_deg=elevator, aileron_deg=aileron, gamma_deg=gamma,
                    power=power, throttle=power.get("duty_fraction") if power else None,
                    electrical_power_w=power.get("electrical_power_w") if power else None,
                    thrust_n=thrust, thrust_body_n=(force * sign).tolist(),
                    thrust_moment_body_nm=(motor_moment * sign).tolist(),
                    motor_forward_n=motor_forward, motor_up_n=motor_up,
                    force_body_n=total_force.tolist(), modeled_force_body_n=modeled_force,
                    moment_body_nm=total_moment.tolist() if total_moment is not None else None,
                    moment_omissions=omissions,
                    modeled_drag_n=drag, lift_n=lift, normal_residual_n=normal,
                    pitch_residual_nm=float(total_moment[1]) if total_moment is not None else None, axial_excess_n=axial,
                    climb_rate_m_s=None,
                    **({"requested_thrust_n": power["requested_thrust_n"]}
                       if power and "requested_thrust_n" in power else {}))

    def evaluate(self, condition, alpha_deg, elevator_deg, aileron_deg=0., throttle=0.,
                 p_rad_s=0., q_rad_s=0., beta_deg=0., r_rad_s=0., gamma_deg=0.,
                 with_profile=True, *, target_cl=None, thrust_n=None):
        """Capture a fixed signed command (optionally with native CL matching)."""
        if throttle not in (0., 1.) or thrust_n is not None and (not isfinite(thrust_n) or thrust_n < 0 or throttle):
            raise ValueError("Select power off, full available, or an explicit nonnegative thrust")
        power = self._power(condition) if throttle == 1. else None
        thrust = power["thrust_n"] if power else thrust_n or 0.
        captured = self._capture(condition, alpha_deg, elevator_deg, aileron_deg, p_rad_s, q_rad_s, beta_deg,
                                 r_rad_s, target_cl, None)
        result = self._forces(condition, captured, gamma_deg, thrust, power, with_profile)
        if power and power["violations"]:
            return dict(result, status="unresolved", gap="Installed electrical limit violation")
        return result

    def static(self, condition):
        """Resolve full available thrust and installed electrical state with zero airspeed."""
        condition = dict(condition, speed_m_s=0.)
        _, mass, cg, _ = self._inputs(condition)
        try:
            power = self._power(condition)
        except ValueError as error:
            return dict(mode="static", status="unresolved", gap=str(error), attempts=[])
        forces, moments = self.installation.loads(power.get("motor_thrusts_n", power["thrust_n"]), cg)
        forward = -float(forces[:, 0].sum())
        return dict(mode="static", status="unresolved" if power["violations"] else "supported",
                    gap="Installed electrical limit violation" if power["violations"] else None,
                    condition=condition, power=power, thrust_n=power["thrust_n"], forward_thrust_n=forward,
                    thrust_to_weight=forward / (mass * GRAVITY),
                    electrical_power_w=power["electrical_power_w"], attempts=[],
                    thrust_body_n=(forces.sum(axis=0) * [-1, 1, -1]).tolist(),
                    thrust_moment_body_nm=(moments.sum(axis=0) * [-1, 1, -1]).tolist(),
                    counts=dict(native_invocations=0, operating_points=0, lifting_line_attempts=0))

    def trim(self, condition, mode="level", initial=None, gamma_deg=None, *,
             max_states=None, power_lookup=None, travel=None, delivered_thrust=False):
        """Solve every longitudinal iteration using direct attached-flow loads."""
        mode = _MODE_ALIASES.get(mode, mode)
        if mode == "static":
            return self.static(condition)
        if mode not in ("off", "full", "level", "steady"):
            raise ValueError(f"Unknown direct trim mode {mode}")
        if max_states is not None and (type(max_states) is not int or not 1 <= max_states <= MAX_TRIM_STATES):
            raise ValueError("Invalid direct trim allowance")
        state_limit = self.max_trim_states if max_states is None else min(self.max_trim_states, max_states)
        lookup_power = self._power if power_lookup is None else power_lookup
        speed, mass, cg, _ = self._inputs(condition)
        weight = mass * GRAVITY
        cap = condition.get("climb_path_limit_deg")
        gamma = (cap if mode in ("full", "steady") else 0.) if gamma_deg is None else gamma_deg
        result, attempts = {}, []
        pending = None
        initial = {} if initial is None else initial
        alpha = initial.get("alpha_deg", 5. if speed >= 12. else 10.)
        pitch = initial.get("elevator_deg", 5.)
        if (gamma is None or not isfinite(gamma) or not 0. <= gamma < 90.
                or mode in ("full", "steady") and cap is not None and gamma > cap):
            return dict(mode=mode, status="unresolved", gap="Missing or invalid path angle", attempts=[])
        try:
            if speed <= 0:
                raise ValueError("Airborne trim requires positive speed")
            if not all(map(isfinite, (alpha, pitch))) or max(abs(alpha), abs(pitch)) > ANGLE_LIMIT_DEG:
                raise ValueError("Initial command outside attached-flow bounds")
            available = lookup_power(condition) if mode != "off" else None
            maximum = available["thrust_n"] if available else 0.
            if available and (available["violations"] or maximum <= 0
                              or delivered_thrust and not isfinite(maximum)):
                raise ValueError("Installed full-power operating point invalid")
            guess = min(maximum, .8 + weight * sin(radians(gamma))) if available else 0.
            thrust = (maximum if mode in ("off", "full") else guess if initial.get("mode") in ("off", "full")
                      else initial.get("thrust_n", guess))
            if not isfinite(thrust) or not 0 <= thrust <= maximum:
                raise ValueError("Initial thrust outside supported bounds")
            powered_at_thrust = {}
            for _ in range(state_limit):
                if thrust and thrust not in powered_at_thrust:
                    powered_at_thrust[thrust] = available if thrust == maximum else lookup_power(condition, required=thrust)
                power = powered_at_thrust.get(thrust)
                applied = power["thrust_n"] if delivered_thrust and power else thrust
                if power and (power["violations"] or abs(power["thrust_n"] - thrust) > THRUST_TOL_N
                              or delivered_thrust and (not isfinite(applied) or applied <= 0)):
                    raise ValueError("Installed electrical or requested thrust limit violated")
                if delivered_thrust and power:
                    power = dict(power, requested_thrust_n=None if mode == "full" else thrust)
                pending = dict(alpha_deg=alpha, elevator_deg=pitch, gamma_deg=gamma, thrust_n=applied)
                if delivered_thrust and power:
                    pending["requested_thrust_n"] = power["requested_thrust_n"]
                native_before = self.session.operating_points
                result, alpha, pitch = self._trim_state(condition, mode, alpha, pitch, gamma, applied, power,
                                                        seed=not attempts)
                attempt = {name: result[name] for name in (
                    "state_id", "alpha_deg", "elevator_deg", "gamma_deg", "thrust_n", "normal_residual_n",
                    "pitch_residual_nm", "axial_excess_n", "counts",
                )}
                if delivered_thrust and power:
                    attempt["requested_thrust_n"] = power["requested_thrust_n"]
                attempts.append(attempt)
                pending = None
                if result["axial_excess_n"] is None:
                    raise ValueError(result.get("gap") or "Incomplete matched strip profile drag")
                normal, moment = result["normal_residual_n"], result["pitch_residual_nm"]
                if abs(normal) > NORMAL_TOL_N or abs(moment) > PITCH_TOL_NM:
                    alpha, pitch = self._correct_angles(result)
                    continue
                if travel:
                    margins = signed_pitch_travel_margins(result["elevator_deg"], travel)
                    result["signed_pitch_travel_margin_deg"] = margins
                    if min(margins.values()) < -1e-12:
                        raise ValueError(SIGNED_PITCH_STOP_GAP)
                axial = result["axial_excess_n"]
                if mode in ("off", "full"):
                    return dict(result, mode=mode, attempts=attempts)
                if abs(axial) <= AXIAL_TOL_N:
                    if power is None:
                        raise ValueError("Steady zero-thrust point has no supported electrical state")
                    return dict(result, mode=mode, attempts=attempts, available_power=available,
                                climb_rate_m_s=speed * sin(radians(gamma)))
                projection = self._projection(result, cg, available)
                required = applied - axial / projection
                if required < 0:
                    raise ValueError("Steady balance requires negative thrust")
                if required > maximum and thrust == maximum:
                    if mode == "level" or gamma <= 0.:
                        return dict(result, mode=mode, status="unresolved", gap="Insufficient available thrust",
                                    insufficient_thrust=True, available_power=available, power=None,
                                    electrical_power_w=None, throttle=None, attempts=attempts)
                    # At full thrust, adjust path using the axial residual and recheck all balances.
                    gamma = max(0., gamma + degrees(axial / (weight * cos(radians(gamma)))))
                thrust = min(maximum, required)
            raise ValueError("Bounded direct trim allowance exhausted")
        except (ValueError, np.linalg.LinAlgError, RuntimeError, OSError) as error:
            if pending is not None:
                result["aero_status"] = "unresolved"
                pending["gap"] = str(error)
                if self.session.operating_points > native_before:
                    # A rejected point can have saved native files without an accepted load state.
                    pending["native_operating_point"] = self.session.operating_points
                attempts.append(pending)
            if mode in ("steady", "level") and result.get("power") is not None:
                result = dict(result, attempted_power=result["power"], power=None, electrical_power_w=None,
                              throttle=None)
            return dict(result, mode=mode, status="unresolved", gap=str(error), attempts=attempts)

    def _trim_state(self, condition, mode, alpha, pitch, gamma, thrust, power, *, seed):
        speed, mass, _, air = self._inputs(condition)
        target_cl = (mass * GRAVITY * cos(radians(gamma))
                     / (.5 * air.rho * speed**2 * self.prepared.geometry["reference_dimensions"]["area_m2"]))
        reference = condition.get("native_reference_xyz_m", condition["cg_xyz_m"])
        use_native_trim = seed and mode == "off" and list(reference) == list(condition["cg_xyz_m"])
        captured = self._capture(condition, alpha, pitch, 0., 0., 0., 0., 0.,
                                 target_cl if use_native_trim else None, 0. if use_native_trim else None)
        result = self._forces(condition, captured, gamma, thrust, power, True)
        balanced = (result["axial_excess_n"] is not None and abs(result["normal_residual_n"]) <= NORMAL_TOL_N
                    and abs(result["pitch_residual_nm"]) <= PITCH_TOL_NM)
        result["aero_status"] = "supported" if balanced else "unresolved"
        return result, result["alpha_deg"], result["elevator_deg"]

    def _correct_angles(self, result):
        dims = result["avl"]["reference"]["dimensions"]
        qs = result["loads"]["state"]["q_pa"] * dims["area_m2"]
        qsc = qs * dims["chord_m"]
        d = result["avl"]["stability"]["coefficients"]
        jacobian = [[radians(qs * d["CLa"] + result["motor_forward_n"]), qs * d["CLd01"]],
                    [radians(qsc * d["Cma"]), qsc * d["Cmd01"]]]
        change = np.linalg.solve(jacobian, [result["normal_residual_n"], result["pitch_residual_nm"]])
        return float(result["alpha_deg"] - change[0]), float(result["elevator_deg"] - change[1])

    def _projection(self, result, cg, available):
        thrust = result["thrust_n"]
        if thrust:
            projection = result["motor_forward_n"] / thrust
        else:
            motors = available.get("motor_thrusts_n", available["thrust_n"])
            forces, _ = self.installation.loads(motors, cg)
            projection = _forward_up(forces.sum(axis=0), result["alpha_deg"])[0] / available["thrust_n"]
        if not isfinite(projection) or projection <= 0.:
            raise ValueError("Installed thrust lacks a positive path projection")
        return projection
