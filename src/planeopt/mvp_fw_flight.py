"""Longitudinal loads for an installed, continuously latticed flying wing."""

from copy import copy
from functools import cache
from math import asin, cos, degrees, isfinite, radians, sin

import numpy as np
from scipy.optimize import least_squares

from . import aero
from .mvp_controls import _oriented_half_surface
from .mvp_flight import GRAVITY, _forward_up

FIT_TOL = 2e-5
WING_LL_STRIPS = 8
MESH_CHECK_STRIPS = 16


def _avl_root(load, guess, bounds):
    low, high = np.asarray(bounds)

    def jacobian(point):
        current = load(*point)
        return np.column_stack([
            (load(*(point + perturbation)) - current) / .1
            for perturbation in ((.1, 0), (0, .1))
        ])

    fit = least_squares(
        lambda point: load(*point), np.clip(guess, low + .1, high - .1),
        jac=jacobian, bounds=bounds, max_nfev=18, gtol=1e-9,
    )
    return fit.x, fit.fun


def _ll_root(load, guess, bounds):
    """Find a matched lifting-line equilibrium within the installed travel."""
    low, high = np.asarray(bounds)
    evaluate = cache(load)

    class Balanced(Exception):
        pass

    def residual(point):
        error = evaluate(*point)
        if np.max(np.abs(error)) <= FIT_TOL / 10:
            raise Balanced(point.copy(), error)
        return error

    def jacobian(point):
        current = residual(point)
        columns = []
        for axis in range(2):
            sample = point.copy()
            forward = high[axis] - point[axis]
            backward = point[axis] - low[axis]
            offset = min(.1, forward) if forward >= backward else -min(.1, backward)
            sample[axis] += offset
            columns.append((residual(sample) - current) / offset)
        return np.column_stack(columns)

    # Dogbox can take a full Newton step for this two-variable fit and can
    # reach an active travel limit directly. The reported residual is always
    # evaluated with the full model at the selected alpha and deflection.
    try:
        fit = least_squares(
            residual, np.clip(guess, low, high), jac=jacobian, bounds=bounds,
            method="dogbox", max_nfev=18, gtol=1e-9,
        )
    except Balanced as balanced:
        return balanced.args
    return fit.x, fit.fun


def _ll(airplane, speed, atmosphere, cg, alpha, pitch, strips=WING_LL_STRIPS):
    with np.errstate(divide="ignore", invalid="ignore"):
        result = aero._run_ll(
            airplane, speed, alpha, pitch, cg[0], "elevon", strips,
            y_cg=cg[1], z_cg=cg[2], atmosphere=atmosphere,
        )
    if not np.isfinite([result[key] for key in ("CL", "CD", "Cm")]).all():
        raise ValueError("Lifting line returned nonfinite coefficients")
    return result


def _ll_elevon_airplane(airplane, pitch, roll):
    """Split the bare wing into adjacent halves with one physical flap per interval."""
    wing, = airplane.wings
    if not wing.symmetric or not np.isclose(wing.xsecs[0].xyz_le[1], 0.):
        raise ValueError("LL roll needs a symmetric, centreline-rooted main wing")
    aero.validate_control_surface(airplane, "elevon")
    configured = copy(airplane)
    configured.wings = []
    for side, command in (("right", pitch + roll), ("left", pitch - roll)):
        surface = _oriented_half_surface(wing, f"{wing.name} {side}", side)
        # LL takes the controls from the first section of each interval.
        # On the reflected half the first section is at the outboard end.
        intervals = wing.xsecs[:-1]
        if side == "left":
            intervals = reversed(intervals)
        for section, source in zip(surface.xsecs[:-1], intervals, strict=True):
            section.control_surfaces = [copy(control) for control in source.control_surfaces]
            for control in section.control_surfaces:
                if control.name == "elevon":
                    control.deflection = command
        surface.xsecs[-1].control_surfaces = []
        configured.wings.append(surface)
    return configured


def ll_elevon_roll(airplane, atmosphere, sample, travel, *, strips=WING_LL_STRIPS):
    """Probe bare-wing roll effectiveness at held cruise alpha and pitch."""
    speed, cg = sample["speed_ms"], sample["cg_xyz_m"]
    alpha, pitch = sample["alpha_deg"], sample["deflection_deg"]
    if travel is None:
        raise ValueError("Installed elevon travel is unavailable for a two-sided LL roll probe")
    probe = min(1., *(min(pitch - limit["min"], limit["max"] - pitch)
                      for limit in travel.values()))
    if probe <= 0:
        raise ValueError("Too little travel around cruise pitch for a two-sided LL roll probe")

    samples = []
    for roll in (-probe, 0., probe):
        configured = _ll_elevon_airplane(airplane, pitch, roll)
        with np.errstate(divide="ignore", invalid="ignore"):
            result = aero._lifting_line_model(
                configured, speed, alpha, atmosphere=atmosphere,
                spanwise_resolution=strips, xyz_ref=cg,
            ).run()
        if (not np.isfinite([result[key] for key in ("Cl", "CL", "CD", "Cm")]).all()
                or result["CD"] <= 0 or result["CL"] > aero.MVP_LL_RELIABLE_CL):
            raise ValueError("Bare-wing LL roll coefficients are outside the reliable range")
        samples.append(dict(roll_deg=roll, right_elevon_deg=pitch + roll,
                            left_elevon_deg=pitch - roll, Cl=float(result["Cl"])))
    minus, neutral, plus = (point["Cl"] for point in samples)
    if not plus < neutral < minus or minus - plus < 1e-7:
        raise ValueError("Bare-wing LL did not resolve opposite roll responses to differential commands")
    return dict(status="resolved", geometry="bare main wing only", speed_ms=speed, cg_xyz_m=list(cg),
                alpha_deg=alpha, pitch_deg=pitch, helix=0., strips_per_interval=strips,
                command_convention="Positive roll adds trailing-edge-down deflection on the right and up on the left",
                moment_convention="Positive Cl is right-wing-down about the body x-axis",
                Cl_roll_per_deg=(plus - minus) / (2 * probe), samples=samples)


class AVLTrimModel:
    """Use full-geometry AVL lift and pitch and stripped-main-wing LL drag."""

    def __init__(self, avl, airplane, atmosphere, installation, *, drag_airplane=None):
        self.avl = avl
        self.airplane = airplane
        self.atmosphere = atmosphere
        self.installation = installation
        self.drag_airplane = drag_airplane
        self.chord = float(airplane.c_ref)
        self._stationary_coefficients = {}
        self._atmosphere_asb = atmosphere.asb()

    def coefficients(self, speed, cg, alpha, pitch, *, roll=0., helix=0., cl=None):
        if roll or helix or cl is not None:
            return self.avl.run(speed, self._atmosphere_asb, cg, alpha=alpha, pitch=pitch,
                                roll=roll, helix=helix, cl=cl)
        key = (speed, tuple(cg), alpha, pitch)
        if key not in self._stationary_coefficients:
            self._stationary_coefficients[key] = self.avl.run(
                speed, self._atmosphere_asb, cg, alpha=alpha, pitch=pitch,
            )
        return self._stationary_coefficients[key]

    def drag(self, speed, cg, alpha, pitch, q_s):
        if self.drag_airplane is None:
            raise ValueError("A viscous drag model is required for axial force")
        result = _ll(self.drag_airplane, speed, self.atmosphere, cg, alpha, pitch)
        if result["CD"] <= 0 or result["CL"] > aero.MVP_LL_RELIABLE_CL:
            raise ValueError("Main-wing LL drag is outside its reliable range")
        return float(result["CD"]) * q_s

    def trim(self, speed, mass_kg, cg, thrust_n, *, climb=False, guess=(5., -3.)):
        """Balance lift and moment at fixed thrust, including the thrust line."""
        weight = mass_kg * GRAVITY
        q_s = .5 * self.atmosphere.rho * speed**2 * float(self.airplane.s_ref)
        if self.installation is None:
            if np.any(thrust_n):
                raise ValueError("Installed thrust needs an axis and application point")
            forces = moments = np.zeros((0, 3))
        else:
            forces, moments = self.installation.loads(thrust_n, cg)
        force = forces.sum(axis=0)
        pitch_nm = float(moments.sum(axis=0)[1])
        cache = {}

        def state(alpha, pitch):
            key = (float(alpha), float(pitch))
            if key not in cache:
                air = self.coefficients(speed, cg, alpha, pitch)
                forward, up = _forward_up(force, alpha)
                drag = self.drag(speed, cg, alpha, pitch, q_s) if climb else None
                sin_gamma = (forward - drag) / weight if climb else 0.
                gamma = asin(float(np.clip(sin_gamma, -.999, .999)))
                cache[key] = air, forward, up, drag, gamma, sin_gamma
            return cache[key]

        def residual(alpha, pitch):
            air, _, up, _, gamma, _ = state(alpha, pitch)
            return np.array([air["CL"] + (up - weight * cos(gamma)) / q_s,
                             air["Cm"] + pitch_nm / (q_s * self.chord)])

        low, high = np.array((-15., -45.)), np.array((18., 45.))
        point = np.clip(guess, low, high)
        if not climb:
            for _ in range(7):
                alpha, pitch = point
                air, _, _, _, _, _ = state(alpha, pitch)
                error = residual(alpha, pitch)
                if max(abs(error)) <= FIT_TOL:
                    break
                inclined_up = _forward_up(force, alpha + 90)[1] / q_s
                derivatives = np.array([
                    [radians(air["CLa"] + inclined_up), air.get("CLd01", 0.)],
                    [radians(air["Cma"]), air.get("Cmd01", 0.)],
                ])
                if abs(np.linalg.det(derivatives)) <= 1e-9:
                    break
                next_point = np.clip(point - np.linalg.solve(derivatives, error), low, high)
                if np.linalg.norm(next_point - point) < 1e-5:
                    break
                point = next_point
        error = residual(*point)
        if max(abs(error)) > FIT_TOL:
            point, error = _avl_root(residual, point, (low, high))
        if max(abs(error)) > FIT_TOL:
            raise ValueError(f"AVL trim unresolved at {speed:.2f} m/s: "
                             f"CL residual {error[0]:+.5f}, Cm residual {error[1]:+.5f}, "
                             f"elevon {point[1]:+.2f}°")
        alpha, pitch = map(float, point)
        air, forward, up, drag, gamma, sin_gamma = state(alpha, pitch)
        if not abs(sin_gamma) < 1:
            raise ValueError("No steady axial/normal force equilibrium at the given climb speed")
        cla = air["CLa"] + _forward_up(force, alpha + 90)[1] / q_s
        static_margin = -air["Cma"] / cla if cla > 1e-6 else None
        avl = {key: float(value) for key, value in air.items()
               if np.isscalar(value) and isinstance(value, (float, int, np.number)) and isfinite(value)}
        for key in ("apparent_mass_per_density", "apparent_inertia_per_density"):
            if key in air:
                avl[key] = np.asarray(air[key], dtype=float).tolist()
        return dict(speed_ms=speed, mass_kg=mass_kg, cg_xyz_m=list(cg), alpha_deg=alpha,
                    deflection_deg=pitch, lift_n=air["CL"] * q_s, aircraft_cl=air["CL"],
                    static_margin=static_margin, neutral_point_x_m=air.get("Xnp"),
                    thrust_forward_n=forward, thrust_up_n=up, thrust_pitch_nm=pitch_nm,
                    motor_forces_xyz_n=forces.tolist(), motor_moments_xyz_nm=moments.tolist(),
                    normal_force_residual_n=float(q_s * error[0]),
                    pitch_residual_nm=float(q_s * self.chord * error[1]),
                    drag_n=drag, climb_angle_deg=degrees(gamma), climb_rate_ms=speed * sin_gamma,
                    avl=avl)


def ll_comparison(airplane, atmosphere, installation, sample, *, same_geometry=True, travel=None):
    """Match normal force and pitch independently and check LL local slopes by mesh."""
    speed, cg = sample["speed_ms"], sample["cg_xyz_m"]
    q_s = .5 * atmosphere.rho * speed**2 * float(airplane.s_ref)
    force = np.asarray(sample["motor_forces_xyz_n"], dtype=float).reshape(-1, 3).sum(axis=0)
    weight = sample["mass_kg"] * GRAVITY * cos(radians(sample["climb_angle_deg"]))
    pitch_term = sample["thrust_pitch_nm"] / (q_s * float(airplane.c_ref))
    guess = sample["alpha_deg"], sample["deflection_deg"]
    bounds = ((-15., -45.), (18., 45.)) if travel is None else (
        (-15., max(limit["min"] for limit in travel.values())),
        (18., min(limit["max"] for limit in travel.values())),
    )
    report = {"geometry": "full continuous wing and fins" if same_geometry else "bare main wing only",
              "same_geometry": same_geometry, "meshes": []}
    strips_to_test = (WING_LL_STRIPS, MESH_CHECK_STRIPS) if same_geometry else (WING_LL_STRIPS,)
    for strips in strips_to_test:
        evidence = {"strips_per_interval": strips, "valid": False}
        report["meshes"].append(evidence)
        try:
            if weight / q_s > aero.MVP_LL_RELIABLE_CL:
                raise ValueError("The comparison exceeds the reliable LL lift range")
            if strips == MESH_CHECK_STRIPS and not report["meshes"][0]["valid"]:
                raise ValueError("Finer mesh omitted because the coarse mesh did not resolve the comparison")

            def load(alpha, pitch):
                point = _ll(airplane, speed, atmosphere, cg, alpha, pitch, strips)
                cl = float(point["CL"]) + _forward_up(force, alpha)[1] / q_s
                return np.array([cl - weight / q_s, float(point["Cm"]) + pitch_term])

            if same_geometry:
                point, residual = _ll_root(load, guess, bounds)
                alpha, pitch = map(float, point)
            else:
                alpha, pitch = guess
                residual = load(alpha, pitch)
                evidence["basis"] = "AVL alpha and command held for same-CG stripped-wing sensitivity"
            derivatives = load(alpha + .5, pitch) - load(alpha - .5, pitch)
            margin = -derivatives[1] / derivatives[0] if derivatives[0] > 1e-6 else None
            evidence.update(alpha_deg=alpha, deflection_deg=pitch, static_margin=margin,
                            normal_coefficient_residual=float(residual[0]),
                            pitch_coefficient_residual=float(residual[1]))
            if margin is None or (same_geometry and np.max(np.abs(residual)) > FIT_TOL):
                raise ValueError("LL force/moment equilibrium or positive lift slope is unresolved")
            evidence["valid"] = True
        except (ValueError, RuntimeError, np.linalg.LinAlgError) as error:
            evidence["reason"] = str(error)
    report["valid"] = same_geometry and all(mesh["valid"] for mesh in report["meshes"])
    return report
