"""Powered longitudinal analysis for fixed candidates.

Positions and vectors use AeroSandbox geometry axes (aft, right, up). The
positive pitching moment is nose-up. The longitudinal solution uses the
installed thrust vectors at zero sideslip. Roll and yaw trim are separate.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import cos, isfinite, radians, sin

import numpy as np
from scipy.optimize import least_squares

from . import aero
from .atmosphere import STANDARD_ATMOSPHERE
from .mvp_mission import MissionInfeasible, ground_roll, mission_energy

GRAVITY = 9.80665
NOT_CHECKED = (
    "Propeller slipstream and propeller-disc normal force",
    "Lateral and directional trim",
    "AVL matches lift with zero symmetric pitch deflection; pitch equilibrium is not imposed",
    "AVL sideslip balances yaw moment only; side force and roll moment are unbalanced",
    "R7 uses body-axis pb/2V; stability-axis roll rate is not checked",
    "Ground effect and rotation time and distance",
    "Deck wait and cold battery derating",
    "Sink and flare dynamics during the timed approach",
)


@dataclass(frozen=True)
class ThrustInstallation:
    axes: tuple
    points: tuple

    @classmethod
    def from_motors(cls, motors):
        pairs = [
            (motor.thrust_axis_xyz, motor.thrust_point_xyz_m)
            if hasattr(motor, "thrust_axis_xyz") else motor
            for motor in motors
        ]
        if not pairs or any(a is None or p is None for a, p in pairs):
            raise ValueError("Every motor requires a thrust axis and application point")
        axes, points = (np.asarray(values, dtype=float) for values in zip(*pairs))
        if axes.shape != (len(pairs), 3) or points.shape != (len(pairs), 3) or not (
            np.isfinite(axes).all() and np.isfinite(points).all()
        ):
            raise ValueError("Motor axes and thrust points must be finite XYZ triples")
        lengths = np.linalg.norm(axes, axis=1)
        if np.any(axes[:, 0] >= 0) or not np.allclose(lengths, 1, rtol=0, atol=1e-4):
            raise ValueError("Motor axes must be forward-pointing unit vectors")
        return cls(tuple(map(tuple, axes / lengths[:, None])), tuple(map(tuple, points)))

    def loads(self, total_thrust_n, xyz_ref_m):
        """Return each installed force and moment for a shared total or per-motor thrusts."""
        thrust = np.asarray(total_thrust_n, dtype=float)
        if thrust.ndim == 0:
            thrust = np.full(len(self.axes), thrust / len(self.axes))
        if thrust.shape != (len(self.axes),) or not np.isfinite(thrust).all():
            raise ValueError("Expected a finite thrust for each motor")
        forces = np.asarray(self.axes) * thrust[:, None]
        moments = np.cross(np.asarray(self.points) - _xyz(xyz_ref_m), forces)
        return forces, moments


def _xyz(values):
    xyz = np.asarray(values, dtype=float)
    if xyz.shape != (3,) or not np.isfinite(xyz).all():
        raise ValueError("A finite XYZ reference point is required")
    return xyz


def _forward_up(force, alpha_deg):
    fx, _, fz = force
    angle = radians(alpha_deg)
    return float(-fx * cos(angle) - fz * sin(angle)), float(-fx * sin(angle) + fz * cos(angle))


def _channel_thrusts(point):
    return point.get("motor_thrusts_n", point["thrust_n"])


def _thrust_projection(installation, alpha):
    return tuple(_forward_up(axis, alpha)[0] for axis in installation.axes)


def _wind_force_geometry(forward, up, alpha_deg):
    angle = radians(alpha_deg)
    return np.array([-forward * cos(angle) - up * sin(angle), 0.,
                     -forward * sin(angle) + up * cos(angle)])


def _positive(value, label):
    if value is None or not isfinite(value) or value <= 0:
        raise ValueError(f"{label} must be finite and positive")


def _pitch_limits(pitch_travel_deg):
    if np.isscalar(pitch_travel_deg):
        _positive(pitch_travel_deg, "Pitch travel")
        return -pitch_travel_deg, pitch_travel_deg
    low, high = pitch_travel_deg
    if not (isfinite(low) and isfinite(high) and low < 0 < high):
        raise ValueError("Common pitch travel must have a negative and a positive limit")
    return low, high


@dataclass
class LongitudinalModel:
    airplane: object
    installation: ThrustInstallation
    atmosphere: object = STANDARD_ATMOSPHERE
    bodies: tuple = ()
    control_name: str = "ruddervator"
    spanwise_resolution: int | None = None
    gear_drag_area_m2: float = 0.
    drag_factor: float = 1.

    def loads(self, speed_ms, alpha_deg, deflection_deg, xyz_ref_m, *, gear_drag_xyz_m=None):
        _positive(speed_ms, "Airspeed")
        point = _xyz(xyz_ref_m)
        result = aero._run_ll(
            self.airplane, speed_ms, alpha_deg, deflection_deg, point[0], self.control_name,
            self.spanwise_resolution, z_cg=point[2], y_cg=point[1], atmosphere=self.atmosphere,
        )
        q = .5 * self.atmosphere.rho * speed_ms**2
        s_ref, c_ref = float(self.airplane.s_ref), float(self.airplane.c_ref)
        lift, raw_drag = float(result["L"]), float(result["D"])
        gear_drag = q * self.gear_drag_area_m2 * self.drag_factor
        body_drag = q * s_ref * aero.body_cd0(self.bodies, speed_ms, s_ref, atmosphere=self.atmosphere)
        drag = (raw_drag + body_drag) * self.drag_factor + gear_drag
        surface_pitch = float(result["m_b"])
        body_pitch = q * s_ref * c_ref * aero.fuselage_cm_alpha(self.bodies, s_ref, c_ref) * radians(alpha_deg)
        # A uniform drag uncertainty varies drag magnitude; the LL pitching
        # moment is unchanged. Body drag acts at the reference (no station in
        # the body buildup), while fixed-gear drag can act at the contact.
        gear_pitch = 0. if gear_drag_xyz_m is None else float(np.cross(
            _xyz(gear_drag_xyz_m) - point, _wind_force_geometry(-gear_drag, 0., alpha_deg),
        )[1])
        incremental_drag = _wind_force_geometry(-raw_drag * (self.drag_factor-1), 0., alpha_deg)
        return {
            "incremental_surface_drag_xyz_n": incremental_drag.tolist(),
            "lift_n": lift, "drag_n": float(drag),
            "surface_pitch_nm": surface_pitch, "body_pitch_nm": float(body_pitch),
            "surface_force_xyz_n": (np.asarray(result["F_g"], dtype=float).reshape(3)
                                    + incremental_drag).tolist(),
            "body_drag_force_xyz_n": _wind_force_geometry(-body_drag*self.drag_factor, 0., alpha_deg).tolist(),
            "gear_drag_pitch_nm": gear_pitch,
            "pitch_nm": float(surface_pitch + body_pitch + gear_pitch),
        }


def _ll_limit_issue(cl):
    if cl > aero.MVP_LL_RELIABLE_CL:
        return (f"Aircraft CL {cl:.3f} exceeds the lifting-line reliability limit "
                f"of {aero.MVP_LL_RELIABLE_CL:.2f}")
    return None


def powered_trim(model, power, speed_ms, mass_kg, cg_xyz_m, *,
                 guess=(2., 0.), gear_drag_xyz_m=None, open_circuit_v=None, auxiliary_power_w=0.):
    """Solve lift, axial force and pitch together with required total thrust.

    Axial equilibrium eliminates the thrust variable during the root search.
    Mixed channels solve the shared command needed for the projected thrust.
    Search is bounded to alpha [-15, 18] and diagnostic deflection [-45, 45]
    degrees. A root outside the installed throw is retained for the R6 check.
    Held-trim static margin holds both motor thrust and control fixed.
    """
    _positive(speed_ms, "Airspeed")
    _positive(mass_kg, "Mass")
    cg = _xyz(cg_xyz_m)
    weight = mass_kg * GRAVITY
    q_s = .5 * model.atmosphere.rho * speed_ms**2 * float(model.airplane.s_ref)
    c_ref = float(model.airplane.c_ref)
    unit_forces, unit_moments = model.installation.loads(1., cg)
    force = unit_forces.sum(axis=0)
    moment = float(unit_moments.sum(axis=0)[1])
    options = {} if open_circuit_v is None else {"open_circuit_v": open_circuit_v}
    options["auxiliary_power_w"] = auxiliary_power_w
    mixed = bool(getattr(power, "channel_models", ()))

    def state(alpha, deflection, thrusts=None):
        air = model.loads(speed_ms, alpha, deflection, cg, gear_drag_xyz_m=gear_drag_xyz_m)
        forward, unit_up = _forward_up(force, alpha)
        if forward <= 0:
            raise ValueError("Installed thrust is not forward at the trim angle")
        power_point, issue = None, None
        if thrusts is None:
            thrusts = air["drag_n"] / forward
            if mixed:
                try:
                    power_point = power.operating_point(
                        speed_ms, model.atmosphere, required_thrust_n=air["drag_n"],
                        thrust_projection=_thrust_projection(model.installation, alpha), **options,
                    )
                    thrusts = _channel_thrusts(power_point)
                except ValueError as error:
                    # Preserve the theoretical root when a fit cannot assess power.
                    issue = str(error)
        if np.isscalar(thrusts):
            return air, thrusts, thrusts * unit_up, thrusts * moment, power_point, issue
        forces, moments = model.installation.loads(thrusts, cg)
        _, up = _forward_up(forces.sum(axis=0), alpha)
        return air, thrusts, up, float(moments.sum(axis=0)[1]), power_point, issue

    def residual(values):
        air, _, thrust_up, thrust_pitch, _, _ = state(*values)
        return [(air["lift_n"] + thrust_up - weight) / q_s,
                (air["pitch_nm"] + thrust_pitch) / (q_s * c_ref)]

    low, high = (-15., -45.), (18., 45.)
    for start in (guess, (5., -10.), (5., 10.)):
        fit = least_squares(residual, np.clip(start, low, high), bounds=(low, high),
                            max_nfev=28, ftol=1e-9, xtol=1e-9, gtol=1e-9)
        if max(abs(fit.fun)) <= 1e-5:
            break
    else:
        issue = _ll_limit_issue(weight / q_s)
        if issue:
            raise ValueError(f"{issue} on the level-flight lift demand; high-CL trim is conditional")
        raise RuntimeError(f"Powered trim did not converge at {speed_ms:.3g} m/s within the LL search bounds")

    alpha, deflection = map(float, fit.x)
    air, thrusts, thrust_up, thrust_pitch, power_point, power_issue = state(alpha, deflection)
    thrust = float(np.sum(thrusts))
    if thrust <= 0:
        raise ValueError("Trim needs a positive-thrust operating point")
    full_throttle, thrust_margin = None, None
    power_limit_confirmed = False
    if not mixed:
        try:
            power_point = power.operating_point(
                speed_ms, model.atmosphere, required_thrust_n=thrust, **options,
            )
        except ValueError as exc:
            power_issue = str(exc)
    if power_point is None:
        # Partial duty may fall outside a fit at either end. A valid full
        # throttle calculation can confirm the upper thrust limit, but does
        # not establish that a lower-thrust point lies inside the fit.
        try:
            full_throttle = power.operating_point(speed_ms, model.atmosphere, **options)
        except ValueError:
            pass
        else:
            available = full_throttle["thrust_n"]
            if mixed:
                full_forces, _ = model.installation.loads(_channel_thrusts(full_throttle), cg)
                available, _ = _forward_up(full_forces.sum(axis=0), alpha)
            demand = air["drag_n"] if mixed else thrust
            thrust_margin = available - demand
            if thrust_margin < -1e-7:
                power_limit_confirmed = True
                power_issue = f"Required thrust {demand:.3g} N exceeds full-throttle thrust {available:.3g} N"
    else:
        if power_point["violations"]:
            power_limit_confirmed = True
            power_issue = "Power limit: " + ", ".join(power_point["violations"])
    # The fitted thrust point may be outside the electrical limits. In that
    # case the theoretical aerodynamic root is still useful as a diagnostic.
    cls, cms, aerodynamic_cls = [], [], []
    for offset in aero.SM_ALPHA_OFFSETS:
        point, _, up, pitch, _, _ = (air, thrusts, thrust_up, thrust_pitch, None, None) if offset == 0 else state(
            alpha + offset, deflection, thrusts,
        )
        aerodynamic_cls.append(point["lift_n"] / q_s)
        cls.append((point["lift_n"] + up) / q_s)
        cms.append((point["pitch_nm"] + pitch) / (q_s * c_ref))
    margin = None
    if np.isfinite(cls).all() and np.isfinite(cms).all() and np.ptp(cls) > 1e-6:
        if aero._slope(aero.SM_ALPHA_OFFSETS, cls) > 0:
            margin = -float(aero._slope(cls, cms))
    motor_forces, motor_moments = model.installation.loads(thrusts, cg)
    thrust_forward, _ = _forward_up(motor_forces.sum(axis=0), alpha)
    return {
        **air, "aircraft_cl": air["lift_n"] / q_s, "ll_reliable_cl": aero.MVP_LL_RELIABLE_CL,
        "ll_reliability_issue": _ll_limit_issue(air["lift_n"] / q_s), "speed_ms": speed_ms, "alpha_deg": alpha, "deflection_deg": deflection,
        "static_margin_sample_cl": aerodynamic_cls,
        "static_margin_reliability_issue": _ll_limit_issue(max(aerodynamic_cls)),
        "static_margin": margin, "cg_xyz_m": cg.tolist(),
        "static_margin_alpha_window_deg": [alpha + d for d in aero.SM_ALPHA_OFFSETS],
        "thrust_n": thrust, "thrust_up_n": thrust_up, "thrust_forward_n": thrust_forward,
        "thrust_pitch_nm": thrust_pitch, "motor_forces_xyz_n": motor_forces.tolist(),
        "motor_moments_xyz_nm": motor_moments.tolist(), "power": power_point,
        "power_issue": power_issue, "power_limit_confirmed": power_limit_confirmed,
        "full_throttle": full_throttle, "thrust_margin_n": thrust_margin,
        "normal_force_residual_n": air["lift_n"] + thrust_up - weight,
        "pitch_residual_nm": air["pitch_nm"] + thrust_pitch,
        "axial_force_residual_n": thrust_forward - air["drag_n"],
    }


def rotation_check(model, mass_kg, cg_xyz_m, pivot_xyz_m, ground_pitch_deg, liftoff_ms,
                   full_thrust_n, pitch_travel_deg, *, liftoff_pitch_deg=None):
    """Sum moments about the main-wheel contact at the pre-rotation attitude."""
    _positive(mass_kg, "Mass")
    limits = _pitch_limits(pitch_travel_deg)
    cg, pivot = _xyz(cg_xyz_m), _xyz(pivot_xyz_m)
    thrust_forces, thrust_moments = model.installation.loads(full_thrust_n, pivot)

    q_s = .5 * model.atmosphere.rho * liftoff_ms**2 * float(model.airplane.s_ref)
    required_cl = None
    if liftoff_pitch_deg is not None:
        _, thrust_up = _forward_up(thrust_forces.sum(axis=0), liftoff_pitch_deg)
        required_cl = (mass_kg * GRAVITY - thrust_up) / q_s
    weight = _wind_force_geometry(0., -mass_kg * GRAVITY, ground_pitch_deg)
    weight_pitch = float(np.cross(cg - pivot, weight)[1])
    options = []
    forward_limits = []
    for deflection in limits:
        # The LL moment about CG plus the force arm gives the exact surface
        # moment about the wheel contact, and makes both terms inspectable.
        air = model.loads(liftoff_ms, ground_pitch_deg, deflection, cg, gear_drag_xyz_m=pivot)
        surface_force_pitch = np.cross(cg - pivot, air["surface_force_xyz_n"])[1]
        terms = {
            "wing and tail lift and drag about main-wheel contact": float(surface_force_pitch),
            "wing and tail pitching moment about CG": air["surface_pitch_nm"],
            "body pitching moment": air["body_pitch_nm"],
            "pod drag at CG about main-wheel contact": float(np.cross(cg - pivot, air["body_drag_force_xyz_n"])[1]),
            "gear drag": 0.,  # The gear drag force acts at the contact.
            "installed thrust": float(thrust_moments.sum(axis=0)[1]),
            "weight about main-wheel contact (forward CG)": weight_pitch,
        }
        moment = sum(terms.values())
        options.append((moment, deflection, terms, air["lift_n"] / q_s))
        # LL forces and moments transfer to the same pivot for every CG.
        # Weight and the two modeled drag increments act at the moving CG.
        slope = (mass_kg * GRAVITY * cos(radians(ground_pitch_deg))
                 - air["body_drag_force_xyz_n"][2] - air["incremental_surface_drag_xyz_n"][2])
        if slope > 1e-9:
            forward_limits.append(float(cg[0] - moment/slope))
    moment, deflection, terms, actual_cl = max(options, key=lambda result: result[0])
    # A failure to start rotation at a reliable ground load already decides R6.
    # If neither stop produces a positive moment, both loads must be reliable.
    issue = _ll_limit_issue(actual_cl if moment > 0 else max(option[3] for option in options))
    if not issue and moment > 0:
        issue = (_ll_limit_issue(required_cl) if required_cl is not None
                 else "Liftoff attitude missing for the high-lift reliability check")
    opposing = min(terms, key=terms.get)
    forward_limit = min(forward_limits) if len(forward_limits) == len(options) else None
    return {
        "required_aircraft_cl": required_cl, "ground_attitude_cl": actual_cl,
        "ll_reliable_cl": aero.MVP_LL_RELIABLE_CL,
        "ll_reliability_issue": issue, "liftoff_pitch_deg": liftoff_pitch_deg,
        "margin_nm": moment, "nose_up_deflection_deg": deflection,
        "pivot_xyz_m": pivot.tolist(), "liftoff_ms": liftoff_ms,
        "ground_pitch_deg": ground_pitch_deg, "terms_nm": terms,
        "governing_term": opposing, "can_rotate": moment > 0,
        "forward_cg_limit_x_m": forward_limit, "cg_xyz_m": cg.tolist(),
    }

def ground_departure(model, power, mass_kg, stall_ms, ground_pitch_deg, friction, *,
                     stations=25, open_circuit_v=None, auxiliary_power_w=0., liftoff_to_stall):
    """Run at the workbook ground attitude, neutral pitch control and full duty."""
    if not isfinite(ground_pitch_deg) or abs(ground_pitch_deg) >= 90:
        raise ValueError("Ground pitch must be within 90 degrees of the runway")
    power_points = []
    options = {} if open_circuit_v is None else {"open_circuit_v": open_circuit_v}

    peak_duration = power.esc_peak_duration_s
    options.update(auxiliary_power_w=auxiliary_power_w, segment_duration_s=peak_duration)
    def forces(speed):
        point = power.operating_point(speed, model.atmosphere, **options)
        power_points.append((speed, point))
        force, _ = model.installation.loads(_channel_thrusts(point), (0., 0., 0.))
        forward, up = _forward_up(force.sum(axis=0), ground_pitch_deg)
        lift, drag = 0., 0.
        if speed > 0:
            aero_point = model.loads(speed, ground_pitch_deg, 0., (0., 0., 0.))
            lift, drag = aero_point["lift_n"], aero_point["drag_n"]
        return forward, lift + up, drag, point["chemical_power_w"], point["pack_current_a"]

    def integrate():
        power_points.clear()
        return ground_roll(mass_kg, stall_ms, friction, forces, stations=stations, liftoff_to_stall=liftoff_to_stall)
    peak_trial = None
    if peak_duration is None:
        result = integrate()
    else:
        try:
            result = integrate()
            roll_time = result.get("time_s")
            peak_trial = dict(max_duration_s=peak_duration, modeled_time_s=roll_time,
                              qualified=roll_time is not None and roll_time <= peak_duration)
        except ValueError as exc:
            peak_trial = dict(max_duration_s=peak_duration, modeled_time_s=None,
                              qualified=False, reason=str(exc))
        if not peak_trial["qualified"]:
            options["segment_duration_s"] = None
            result = integrate()
    result.update({
        "ground_pitch_deg": ground_pitch_deg, "rolling_friction": friction,
        "esc_rating": power_points[-1][1]["esc_rating"], "peak_trial": peak_trial,
        "limiting_points": [{"speed_ms": speed, "limits": point["limiting_constraints"]}
                            for speed, point in power_points if point["limiting_constraints"]],
        "power_violations": [
            {"speed_ms": speed, "limits": list(point["violations"])}
            for speed, point in power_points if point["violations"]
        ],
        "full_thrust_at_liftoff_n": (
            power_points[-1][1]["thrust_n"] if result["reached_liftoff"] else None
        ),
    })
    return result


def _verdict(margin, reason, units, *, status=None, **detail):
    if margin is not None and not isfinite(margin):
        raise RuntimeError("Requirement margin must be finite")
    if status is None:
        status = "cannot assess" if margin is None else "passes" if margin >= 0 else "fails"
    return {"margin": margin, "units": units, "status": status, "reason": reason, **detail}


def _worst(components):
    rank = {"fails": 0, "did not converge": 1, "cannot assess": 2, "passes": 3}
    name, outcome = min(
        components.items(),
        key=lambda item: (rank[item[1]["status"]], item[1].get("fractional_margin", 0.)),
    )
    return {**outcome, "governing_component": name, "components": components}


def _departure_verdict(model, power, gear, mass_kg, v_stall, friction_level,
                       ground_stations, ground_roll_max_m, options):
    try:
        if gear.ground_pitch_deg is None or gear.rolling_friction is None:
            raise ValueError("Gear ground pitch and rolling friction are required")
        ground = ground_departure(
            model, power, mass_kg, v_stall, gear.ground_pitch_deg,
            gear.rolling_friction.at(friction_level), stations=ground_stations, **options,
        )
    except (ValueError, RuntimeError) as exc:
        status = "did not converge" if isinstance(exc, RuntimeError) else "cannot assess"
        return None, _verdict(None, str(exc), "m", status=status), str(exc)
    if ground["power_violations"]:
        first = ground["power_violations"][0]
        violations = ", ".join(first["limits"])
        row = _verdict(
            None, f"Power limit on the runway at {first['speed_ms']:.3g} m/s: {violations}", "m",
            status="fails",
        )
    elif not ground["reached_liftoff"]:
        row = _verdict(
            ground["net_force_n"], f"No acceleration at {ground['governing_speed_ms']:.3g} m/s", "N",
        )
    else:
        row = _verdict(ground_roll_max_m - ground["distance_m"], "Distance to liftoff", "m")
    return ground, row, None


def _memo(work, key, compute):
    if work is None:
        return compute()
    if key not in work:
        work[key] = compute()
    return work[key]


def evaluate_flight_case(
    airplane, mass_kg, cg_xyz_m, power, motors, gear, *,
    cruise_speed_ms=None, fast_speed_ms=None, pitch_travel_deg=None, approach_s=None, bodies=(),
    atmosphere=STANDARD_ATMOSPHERE, climb_speed_ms=None, friction_level="expected",
    gear_drag_level="expected", stall_section_factor=aero.MVP_SECTION_FACTOR,
    control_name="ruddervator", spanwise_resolution=None, ground_stations=25,
    ground_roll_max_m, stall_max_ms, mission_duration_s, climb_height_m,
    static_margin_window, trim_throw_fraction, drag_factor=1.,
    static_margin_offset=0., pitch_trim_offset_deg=0., electrical_power_factor=1.,
    open_circuit_v=None, checks=None, work=None, power_key=None, r6_components=None,
    liftoff_to_stall, approach_to_stall, approach_speed_max_ms,
    avionics_power_w, climb_angle_max_deg, liftoff_pitch_deg=None,
):
    """Evaluate the raw longitudinal checks at one mass/CG and atmosphere.

    Speeds and control travel are in m/s and degrees. Supply a positive scalar
    for symmetric travel or a (negative, positive) common installed envelope
    where positive is trailing edge down. The nominal climb uses
    available power and the powered level-trim drag at the declared climb
    speed, with climb rate estimated from excess thrust. Cruise and the timed
    approach draw the level-trim electrical power at their own speeds.
    Callers can select R5 speed and R6 components for the applicable aft and
    forward CG checks, and restrict R11 to design-day loaded mass.
    """
    checks = {"R3", "R4", "R5", "R6", "R11"} if checks is None else checks
    r6_components = {"slow", "fast", "rotation"} if r6_components is None else set(r6_components)
    _positive(mass_kg, "Mass")
    _positive(drag_factor, "Drag multiplier")
    _positive(electrical_power_factor, "Electrical power multiplier")
    _positive(stall_section_factor, "Section lift multiplier")
    _positive(trim_throw_fraction, "Allowed trim fraction")
    _positive(ground_roll_max_m, "Ground roll limit")
    _positive(stall_max_ms, "Stall speed limit")
    cg = _xyz(cg_xyz_m)
    state = (id(airplane), atmosphere, mass_kg)
    model_key = (
        state, id(motors), id(gear), repr(tuple(bodies)), gear_drag_level,
        drag_factor, control_name, spanwise_resolution,
    )
    power_key = id(power) if power_key is None else power_key
    requirements = {}
    errors = {}
    result = {
        "mass_kg": mass_kg, "cg_xyz_m": cg.tolist(), "stall": None, "trims": {},
        "rotation": None, "ground": None, "mission": None,
        "requirements": requirements, "errors": errors, "not_checked": list(NOT_CHECKED),
    }
    try:
        stall = _memo(work, ("stall", state, stall_section_factor, spanwise_resolution), lambda: aero.critical_stall_speed(
            airplane, mass_kg * GRAVITY, atmosphere=atmosphere, section_factor=stall_section_factor,
            spanwise_resolution=spanwise_resolution,
        ))
    except (RuntimeError, ValueError) as exc:
        reason = f"First-section stall solve failed: {exc}"
        requirements["R11"] = _verdict(None, reason, "m/s",
                                        status="did not converge" if isinstance(exc, RuntimeError) else "cannot assess")
        for name, units in (("R3", "m"), ("R4", "Wh"), ("R5", "MAC"), ("R6", "deg/Nm")):
            requirements[name] = _verdict(None, reason, units)
        return result
    v_stall = stall["v_stall_ms"]
    if min(liftoff_to_stall, approach_to_stall) < 1 or not 0 < climb_angle_max_deg < 90:
        raise ValueError("Invalid stall-speed multiple or climb angle")
    speed_slow = approach_to_stall * v_stall
    result["stall"] = {**stall, "approach_speed_ms": speed_slow}
    station = stall["critical_station"]
    stall_margin = stall_max_ms - v_stall
    approach_margin = approach_speed_max_ms - speed_slow
    requirements["R11"] = _verdict(
        min(stall_margin, approach_margin),
        f"Stall {v_stall:.3g} m/s, first at {station['surface']} station {station['index']} "
        f"(y={station['xyz_m'][1]:.3g} m); approach {speed_slow:.3g} m/s against {approach_speed_max_ms:g} m/s",
        "m/s", critical_station=station,
    )

    if stall.get("first_section_validated") is False:
        diagnostic = requirements["R11"]
        reason = "First-section lifting-line stall onset is unresolved. Schrenk diagnostic: " + diagnostic["reason"]
        requirements["R11"] = _verdict(None, reason, "m/s", diagnostic=diagnostic,
            speed_basis="Schrenk diagnostic estimate; lifting-line first-section onset unresolved")
        result["not_checked"].append(reason)
        result["speed_basis"] = "Departure, approach, control and mission diagnostics use an unvalidated Schrenk stall estimate"

    if not checks.intersection(("R3", "R4", "R5", "R6", "trims")):
        return result

    try:
        if power is None:
            raise ValueError("A twin power model is required")
        if motors is None:
            raise ValueError("Both installed motors are required")
        installation = ThrustInstallation.from_motors(motors)
        if gear is None or gear.drag_area_m2 is None:
            raise ValueError("Landing gear drag area is missing")
        model = LongitudinalModel(airplane, installation, atmosphere, tuple(bodies), control_name,
                                  spanwise_resolution, gear.drag_area_m2.at(gear_drag_level), drag_factor)
    except ValueError as exc:
        for name, units in (("R3", "m"), ("R4", "Wh"), ("R5", "MAC"), ("R6", "deg/Nm")):
            requirements[name] = _verdict(None, str(exc), units)
        return result

    options = {} if open_circuit_v is None else {"open_circuit_v": open_circuit_v}
    options["auxiliary_power_w"] = avionics_power_w
    ground = None
    if checks.intersection(("R3", "R4")):
        ground, requirements["R3"], issue = _memo(
            work, ("ground", model_key, v_stall, friction_level, ground_stations, ground_roll_max_m,
                   power_key, open_circuit_v, avionics_power_w, liftoff_to_stall),
            lambda: _departure_verdict(model, power, gear, mass_kg, v_stall, friction_level,
                                       ground_stations, ground_roll_max_m, {**options, "liftoff_to_stall": liftoff_to_stall}),
        )
        result["ground"] = ground
        if issue:
            errors["ground"] = issue
    if not checks.intersection(("R4", "R5", "R6", "trims")):
        return result

    pitch_error = None
    try:
        pitch_limits = _pitch_limits(pitch_travel_deg) if pitch_travel_deg is not None else None
    except ValueError as exc:
        pitch_limits, pitch_error = None, str(exc)
    if pitch_limits is None:
        pitch_error = pitch_error or "Installed symmetric pitch travel is missing"
    speeds = {"slow": speed_slow, "cruise": cruise_speed_ms, "fast": fast_speed_ms}
    needed_speeds = set(speeds) if "R5" in checks else set()
    if "R6" in checks:
        needed_speeds.update(r6_components - {"rotation"})
    if "trims" in checks:
        needed_speeds.add("slow")
    if "R4" in checks:
        needed_speeds.update(("slow", "cruise"))
    guess = (2., 0.)
    static_checks, pitch_checks = {}, {}
    low_margin, high_margin = static_margin_window
    if not isfinite(low_margin) or not isfinite(high_margin) or low_margin >= high_margin:
        raise ValueError("Static-margin window must be finite and increasing")
    if pitch_limits is not None:
        allowed_low, allowed_high = (bound * trim_throw_fraction for bound in pitch_limits)

    def trim_point(speed):
        return _memo(
            work, ("trim", model_key, tuple(cg), speed, power_key, open_circuit_v, avionics_power_w),
            lambda: powered_trim(model, power, speed, mass_kg, cg, guess=guess,
                                 gear_drag_xyz_m=gear.pivot_xyz_m, **options),
        )

    for name, speed in speeds.items():
        if name not in needed_speeds:
            continue
        try:
            _positive(speed, f"{name} study speed")
            if name != "slow" and speed < speed_slow:
                raise ValueError(f"{name} speed is below approach speed")
            if name == "fast" and cruise_speed_ms is not None and speed < cruise_speed_ms:
                raise ValueError("Fastest speed is below cruise speed")
            point = trim_point(speed)
        except (ValueError, RuntimeError) as exc:
            errors[name] = str(exc)
            status = "did not converge" if isinstance(exc, RuntimeError) else "cannot assess"
            static_checks[name] = _verdict(None, str(exc), "MAC", status=status)
            if name != "cruise":
                pitch_checks[name] = _verdict(None, str(exc), "deg", status=status)
            continue

        result["trims"][name] = point
        guess = point["alpha_deg"], point["deflection_deg"]
        static = point["static_margin"]
        problem = point["power_issue"]
        if issue := point.get("ll_reliability_issue"):
            errors[name] = issue
            static_checks[name] = _verdict(None, issue, "MAC")
            if name != "cruise":
                pitch_checks[name] = _verdict(None, issue, "deg")
            continue
        if problem:
            errors[name] = problem
        known_limits = point["power_limit_confirmed"]
        if point.get("static_margin_reliability_issue") and not known_limits:
            issue = point["static_margin_reliability_issue"]
            static_checks[name] = _verdict(None, f"Held-trim derivative sample: {issue}", "MAC")
        elif static is None or problem:
            static_checks[name] = _verdict(
                None, problem or "Held-trim lift slope unavailable", "MAC",
                status="fails" if known_limits else "cannot assess",
            )
        else:
            static += static_margin_offset
            margin = min(static - low_margin, high_margin - static)
            static_checks[name] = _verdict(
                margin, f"{name} held-trim static margin {static:.3g} MAC", "MAC",
                fractional_margin=margin / (high_margin - low_margin),
            )
        if name != "cruise" and pitch_limits is not None:
            deflection = point["deflection_deg"] + pitch_trim_offset_deg
            limit = allowed_low if deflection < 0 else allowed_high
            margin = abs(limit) - abs(deflection)
            pitch_checks[name] = _verdict(
                margin, f"{name} trim needs {deflection:.3g}° (directional limit {limit:.3g}°)",
                "deg", fractional_margin=margin / abs(limit),
            )
            if problem and margin >= 0:
                pitch_checks[name] = _verdict(
                    None, problem, "deg", status="fails" if known_limits else "cannot assess",
                )
        elif name != "cruise":
            pitch_checks[name] = _verdict(None, pitch_error, "deg")

    if "R5" in checks:
        requirements["R5"] = _worst(static_checks)

    if "R6" in checks and "rotation" in r6_components:
        try:
            if pitch_limits is None:
                raise ValueError(pitch_error)
            if gear.pivot_xyz_m is None or gear.ground_pitch_deg is None:
                raise ValueError("Main-wheel contact position and ground pitch are required for rotation")
            if ground is None and power.esc_peak_duration_s is not None:
                ground, _, _ = _departure_verdict(model, power, gear, mass_kg, v_stall, friction_level,
                    ground_stations, ground_roll_max_m, {**options, "liftoff_to_stall": liftoff_to_stall})
            burst_s = ground.get("time_s") if ground and ground.get("esc_rating") == "peak" else None
            full_point = power.operating_point(liftoff_to_stall * v_stall, atmosphere,
                                               segment_duration_s=burst_s, **options)
            rotation = _memo(
                work, ("rotation", model_key, tuple(cg), v_stall, power_key, open_circuit_v, pitch_limits, liftoff_to_stall, avionics_power_w, burst_s, liftoff_pitch_deg),
                lambda: rotation_check(
                    model, mass_kg, cg, gear.pivot_xyz_m, gear.ground_pitch_deg, liftoff_to_stall * v_stall,
                    _channel_thrusts(full_point), pitch_limits, liftoff_pitch_deg=liftoff_pitch_deg,
                ),
            )
            result["rotation"] = {**rotation, "limiting_constraints": full_point["limiting_constraints"]}
            margin = rotation["margin_nm"]
            limit = rotation["forward_cg_limit_x_m"]
            reason = f"Rotation about main-wheel contact: {rotation['governing_term']}"
            if limit is not None:
                reason += f"; CG x {cg[0]:.3g} m, forward limit x {limit:.3g} m"
            pitch_checks["rotation"] = _verdict(
                margin, reason, "Nm",
                status="passes" if rotation["can_rotate"] else "fails",
                fractional_margin=margin / (mass_kg * GRAVITY * float(airplane.c_ref)),
            )
            if full_point["violations"] and rotation["can_rotate"]:
                pitch_checks["rotation"] = _verdict(
                    None, "Power limit during rotation: " + ", ".join(full_point["violations"]), "Nm",
                    status="fails",
                )
            if issue := rotation["ll_reliability_issue"]:
                pitch_checks["rotation"] = _verdict(None, issue, "Nm", conditional_evidence=pitch_checks["rotation"])
        except (ValueError, RuntimeError) as exc:
            errors["rotation"] = str(exc)
            pitch_checks["rotation"] = _verdict(
                None, str(exc), "Nm",
                status="did not converge" if isinstance(exc, RuntimeError) else "cannot assess",
            )
    if "R6" in checks:
        applicable = {name: row for name, row in pitch_checks.items() if name in r6_components}
        if applicable:
            requirements["R6"] = _worst(applicable)

    if "R4" not in checks:
        return result

    try:
        points = result["trims"]
        ground_status = requirements["R3"]["status"]
        if ground_status == "fails" and (ground is None or not ground["reached_liftoff"] or ground["power_violations"]):
            raise MissionInfeasible("Takeoff segment unavailable: " + requirements["R3"]["reason"])
        for name in ("slow", "cruise"):
            point = points.get(name)
            if point and point.get("ll_reliability_issue"):
                raise ValueError(f"{name.capitalize()} trim: {point['ll_reliability_issue']}")
            if point and point["power_limit_confirmed"]:
                raise MissionInfeasible(f"{name.capitalize()} powered trim: {point['power_issue']}")

        climb_speed = cruise_speed_ms if climb_speed_ms is None else climb_speed_ms
        climb_full = None
        if climb_speed is not None and isfinite(climb_speed) and climb_speed >= speed_slow:
            climb_full = power.operating_point(climb_speed, atmosphere, **options)
            if climb_full["violations"]:
                raise MissionInfeasible("Climb power limit: " + ", ".join(climb_full["violations"]))
        if ground is None or not ground["reached_liftoff"] or ground["power_violations"]:
            error = RuntimeError if ground_status == "did not converge" else ValueError
            raise error("Takeoff segment unavailable: " + requirements["R3"]["reason"])
        for name in ("slow", "cruise"):
            if name not in points:
                check = static_checks[name]
                error = RuntimeError if check["status"] == "did not converge" else ValueError
                raise error(f"{name.capitalize()} powered trim unavailable: {check['reason']}")
            point = points[name]
            if point["power_issue"]:
                raise ValueError(f"{name.capitalize()} powered trim unavailable: {point['power_issue']}")
        if climb_full is None:
            raise ValueError("Climb study speed must be declared and at least the slowest flight speed")
        climb = next((pt for pt in points.values() if pt["speed_ms"] == climb_speed), None)
        if climb is None:
            climb = trim_point(climb_speed)
        if issue := climb.get("ll_reliability_issue"):
            raise ValueError(f"Climb trim: {issue}")
        force, _ = model.installation.loads(_channel_thrusts(climb_full), cg)
        climb_thrust, _ = _forward_up(force.sum(axis=0), climb["alpha_deg"])
        # The climb follows the shallow-path approximation at a commanded angle.
        # Reduce throttle when full power would demand a steeper path.
        max_forward = climb["drag_n"] + mass_kg * GRAVITY * sin(radians(climb_angle_max_deg))
        if climb_thrust > max_forward:
            if getattr(power, "channel_models", ()):
                climb_full = power.operating_point(
                    climb_speed, atmosphere, required_thrust_n=max_forward,
                    thrust_projection=_thrust_projection(model.installation, climb["alpha_deg"]), **options,
                )
            else:
                required = climb_full["thrust_n"] * max_forward / climb_thrust
                climb_full = power.operating_point(climb_speed, atmosphere, required_thrust_n=required, **options)
            if climb_full["violations"]:
                raise MissionInfeasible("Climb power limit: " + ", ".join(climb_full["violations"]))
            climb_thrust = max_forward
        def watts(point):
            return point["chemical_power_w"] * electrical_power_factor
        mission = mission_energy(
            {**ground, "energy_wh": ground["energy_wh"] * electrical_power_factor}, mass_kg,
            climb_speed_ms=climb_speed, climb_thrust_n=climb_thrust, climb_drag_n=climb["drag_n"],
            climb_power_w=watts(climb_full), cruise_power_w=watts(points["cruise"]["power"]),
            approach_power_w=watts(points["slow"]["power"]), approach_s=approach_s,
            duration_s=mission_duration_s, climb_height_m=climb_height_m, climb_angle_max_deg=climb_angle_max_deg,
        )
        result["mission"] = {
            **mission, "avionics_power_w": avionics_power_w, "pack_loss_included": True,
            "climb_power_point": climb_full, "available_wh": power.reserve_energy_wh, "climb_speed_ms": climb_speed,
            "approach_speed_ms": speed_slow, "cruise_speed_ms": cruise_speed_ms,
        }
        requirements["R4"] = _verdict(
            power.reserve_energy_wh - mission["energy_wh"], "Energy remaining above landing reserve", "Wh",
        )
    except (ValueError, RuntimeError) as exc:
        errors["mission"] = str(exc)
        status = ("fails" if isinstance(exc, MissionInfeasible) else
                  "did not converge" if isinstance(exc, RuntimeError) else "cannot assess")
        requirements["R4"] = _verdict(None, str(exc), "Wh", status=status)
    return result
