"""Longitudinal loads for an installed, continuously latticed flying wing."""

from copy import copy
from functools import cache
from math import asin, cos, degrees, isfinite, radians, sin

import aerosandbox as asb
import aerosandbox.numpy as asb_np
import numpy as np
from scipy.optimize import least_squares

from . import aero
from .mvp_controls import ControlSolveError, _oriented_half_surface
from .mvp_flight import GRAVITY, _forward_up
from .mvp_fw_avl import AVL_ALPHA_LIMIT_DEG, AVL_CONTROL_LIMIT_DEG, AVLValidityError
from .mvp_runtime import active_runtime, stage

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


def _ll(airplane, speed, atmosphere, cg, alpha, pitch, strips=WING_LL_STRIPS, *, ruled=False):
    with stage("lifting_line", speed_ms=speed, strips=strips), np.errstate(divide="ignore", invalid="ignore"):
        if ruled:
            result = aero._run_ll_model(_ruled_ll_model(airplane, speed, atmosphere, cg, alpha, pitch, strips))
        else:
            result = aero._run_ll(
                airplane, speed, alpha, pitch, cg[0], "elevon", strips,
                y_cg=cg[1], z_cg=cg[2], atmosphere=atmosphere,
            )
    if not np.isfinite([result[key] for key in ("CL", "CD", "Cm")]).all():
        raise ValueError("Lifting line returned nonfinite coefficients")
    return result


class _RuledPlanform(asb.Wing):
    """Supply exact flat-planform coordinates to AeroSandbox's geometry mesher."""

    def __init__(self, wing, leading, trailing):
        super().__init__(name=wing.name, symmetric=wing.symmetric, xsecs=wing.xsecs,
                         analysis_specific_options=wing.analysis_specific_options)
        self.leading = leading
        self.trailing = trailing

    def mesh_line(self, x_nondim=.25, z_nondim=0, add_camber=True):
        if add_camber or np.any(np.asarray(z_nondim) != 0):
            return super().mesh_line(x_nondim, z_nondim, add_camber)
        return list(self.leading + np.asarray(x_nondim)[..., None] * (self.trailing - self.leading))


def _ruled_ll_model(airplane, speed, atmosphere, cg, alpha, pitch, strips, *,
                    vortex_core_radius=aero.LL_VORTEX_CORE_RADIUS):
    configured = aero.with_control_deflection(airplane, "elevon", float(pitch))
    if strips > 1:
        configured.wings = [_refine_planform(wing, strips) for wing in configured.wings]
    # AeroSandbox consumes the already refined geometry with its stock mesh
    # topology and stock lifting-line implementation.
    return aero._lifting_line_model(configured, speed, alpha, atmosphere=atmosphere,
                                    xyz_ref=cg, spanwise_resolution=1,
                                    vortex_core_radius=vortex_core_radius)


def _refine_planform(wing, strips):
    # Keep the original chord endpoints. Rebuilding the local section frames
    # at the new cosine stations can fold a strip at the fin junction.
    leading = np.array(wing.mesh_line(0, add_camber=False))
    trailing = np.array(wing.mesh_line(1, add_camber=False))
    old_stations = np.arange(len(leading))
    fractions = asb_np.cosspace(0, 1, strips + 1)
    stations = (old_stations[:-1, None] + fractions[:-1]).ravel()
    stations = np.append(stations, old_stations[-1])

    def refine(edge):
        return np.column_stack([np.interp(stations, old_stations, axis) for axis in edge.T])

    subdivided = wing.subdivide_sections(strips, spacing_function=asb_np.cosspace)
    return _RuledPlanform(subdivided, refine(leading), refine(trailing))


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
        with (stage("lifting_line", speed_ms=speed, strips=strips, basis="bare_wing_roll"),
              np.errstate(divide="ignore", invalid="ignore")):
            lattice = aero._lifting_line_model(
                configured, speed, alpha, atmosphere=atmosphere,
                spanwise_resolution=strips, xyz_ref=cg,
            )
            result = aero._run_ll_model(lattice)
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

    def __getstate__(self):
        # The AeroSandbox atmosphere for a measured state is a local class.
        # A case worker process rebuilds it from the picklable measured state.
        return {**self.__dict__, "_atmosphere_asb": None}

    def __setstate__(self, state):
        self.__dict__.update(state, _atmosphere_asb=state["atmosphere"].asb())

    def coefficients(self, speed, cg, alpha, pitch, *, roll=0., helix=0., cl=None):
        if roll or helix or cl is not None:
            return self.avl.run(speed, self._atmosphere_asb, cg, alpha=alpha, pitch=pitch,
                                roll=roll, helix=helix, cl=cl)
        key = (speed, tuple(cg), alpha, pitch)
        if key not in self._stationary_coefficients:
            self._stationary_coefficients[key] = self.avl.run(
                speed, self._atmosphere_asb, cg, alpha=alpha, pitch=pitch,
            )
        elif runtime := active_runtime():
            runtime.hit("avl_stationary_state")
        return self._stationary_coefficients[key]

    def drag(self, speed, cg, alpha, pitch, q_s):
        if self.drag_airplane is None:
            raise ValueError("A viscous drag model is required for axial force")
        result = _ll(self.drag_airplane, speed, self.atmosphere, cg, alpha, pitch)
        if result["CD"] <= 0 or result["CL"] > aero.MVP_LL_RELIABLE_CL:
            raise ValueError("Main-wing LL drag is outside its reliable range")
        return float(result["CD"]) * q_s

    def trim(self, speed, mass_kg, cg, thrust_n, *, climb=False, path_angle_deg=None, guess=(5., -3.)):
        """Balance lift and moment at fixed thrust, including the thrust line.

        Flight is level unless climb solves the path angle from the axial balance,
        or path_angle_deg holds it. A held path leaves the axial forces free and
        reports the thrust left over as excess_thrust_n.
        """
        if climb and path_angle_deg is not None:
            raise ValueError("A climb trim solves its path angle")
        held_gamma = radians(path_angle_deg or 0.)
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

        def state(alpha, pitch, air=None):
            key = (float(alpha), float(pitch))
            if key not in cache:
                if air is None:
                    air = self.coefficients(speed, cg, alpha, pitch)
                forward, up = _forward_up(force, alpha)
                drag = self.drag(speed, cg, alpha, pitch, q_s) if climb else None
                sin_gamma = (forward - drag) / weight if climb else sin(held_gamma)
                gamma = asin(float(np.clip(sin_gamma, -.999, .999))) if climb else held_gamma
                cache[key] = air, forward, up, drag, gamma, sin_gamma
            return cache[key]

        def residual(alpha, pitch):
            air, _, up, _, gamma, _ = state(alpha, pitch)
            return np.array([air["CL"] + (up - weight * cos(gamma)) / q_s,
                             air["Cm"] + pitch_nm / (q_s * self.chord)])

        # Native acceptance and the bounded search both cover AVL's validity
        # range, so a converged trim is never beyond it. Installed travel is
        # not a bound: W3 and W4 judge a believable trim against it.
        high = np.array((AVL_ALPHA_LIMIT_DEG, AVL_CONTROL_LIMIT_DEG))
        low = -high
        point = np.clip(guess, low, high)
        native = getattr(self.avl, "trim_coefficients", None)
        validity = None
        if native is not None and not climb and not np.any(force):
            # With no net thrust the normal force target is independent of
            # attitude. An installation moment can still provide a Cm target.
            try:
                air = native(speed, self._atmosphere_asb, cg, cl=weight * cos(held_gamma) / q_s,
                             cm=-pitch_nm / (q_s * self.chord))
                solved = np.array([air["alpha"], air["pitch"]])
                if np.all((low <= solved) & (solved <= high)):
                    state(*solved, air=air)
                    if max(abs(residual(*solved))) <= FIT_TOL:
                        point = solved
                    else:
                        del cache[tuple(solved)]
            except AVLValidityError as error:
                # The bounded search below can still find a believable trim.
                validity = error
            except ControlSolveError:
                pass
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
                             f"elevon {point[1]:+.2f}°" + ("" if validity is None else f". Native {validity}"))
        alpha, pitch = map(float, point)
        air, forward, up, drag, gamma, sin_gamma = state(alpha, pitch)
        if not abs(sin_gamma) < 1:
            raise ValueError("No steady axial/normal force equilibrium at the given climb speed")
        held_path = {}
        if path_angle_deg is not None:
            drag = self.drag(speed, cg, alpha, pitch, q_s)
            held_path["excess_thrust_n"] = float(forward - drag - weight * sin_gamma)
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
                    avl=avl, **held_path)


def ll_comparison(airplane, atmosphere, installation, sample, *, same_geometry=True, travel=None, ruled=False,
                  meshes=None):
    """Match normal force and pitch independently and check LL local slopes by mesh.

    `meshes` selects strip counts from the default roster. Each mesh is solved independently.
    """
    speed, cg = sample["speed_ms"], sample["cg_xyz_m"]
    q_s = .5 * atmosphere.rho * speed**2 * float(airplane.s_ref)
    force = np.asarray(sample["motor_forces_xyz_n"], dtype=float).reshape(-1, 3).sum(axis=0)
    weight = sample["mass_kg"] * GRAVITY * cos(radians(sample["climb_angle_deg"]))
    pitch_term = sample["thrust_pitch_nm"] / (q_s * float(airplane.c_ref))
    guess = sample["alpha_deg"], sample["deflection_deg"]
    avl_margin = sample.get("static_margin")
    avl_neutral_point = sample.get("neutral_point_x_m")
    bounds = ((-15., -45.), (18., 45.)) if travel is None else (
        (-15., max(limit["min"] for limit in travel.values())),
        (18., min(limit["max"] for limit in travel.values())),
    )
    geometry = "bare main wing only"
    if same_geometry:
        geometry = "full continuous wing and fins" if ruled else "full wing"
    report = {"geometry": geometry, "same_geometry": same_geometry, "meshes": []}
    strips_to_test = (WING_LL_STRIPS, MESH_CHECK_STRIPS) if same_geometry else (WING_LL_STRIPS,)
    if meshes is not None:
        strips_to_test = tuple(strips for strips in strips_to_test if strips in meshes)
    for strips in strips_to_test:
        evidence = {"strips_per_interval": strips, "valid": False}
        report["meshes"].append(evidence)
        try:
            if weight / q_s > aero.MVP_LL_RELIABLE_CL:
                raise ValueError("The comparison exceeds the reliable LL lift range")
            def load(alpha, pitch):
                point = _ll(airplane, speed, atmosphere, cg, alpha, pitch, strips, ruled=ruled)
                cl = float(point["CL"]) + _forward_up(force, alpha)[1] / q_s
                return np.array([cl - weight / q_s, float(point["Cm"]) + pitch_term])

            if same_geometry:
                point, residual = _ll_root(load, guess, bounds)
                alpha, pitch = map(float, point)
            else:
                alpha, pitch = guess
                residual = load(alpha, pitch)
                evidence["basis"] = "AVL alpha and command held for same-CG stripped-wing sensitivity"
            evidence.update(alpha_deg=alpha, deflection_deg=pitch,
                            normal_coefficient_residual=float(residual[0]),
                            pitch_coefficient_residual=float(residual[1]),
                            normal_force_residual_n=float(residual[0] * q_s),
                            pitch_residual_nm=float(residual[1] * q_s * airplane.c_ref))
            if same_geometry and np.max(np.abs(residual)) > FIT_TOL:
                limit = min(abs(pitch - bounds[0][1]), abs(pitch - bounds[1][1]))
                suffix = f" at the {pitch:+.2f}° elevon stop" if limit < 1e-5 else ""
                raise ValueError(f"LL force/moment equilibrium is unresolved{suffix}")
            derivatives = load(alpha + .5, pitch) - load(alpha - .5, pitch)
            if derivatives[0] <= 1e-6:
                raise ValueError("LL positive lift slope is unresolved")
            margin = float(-derivatives[1] / derivatives[0])
            evidence["static_margin"] = margin
            if same_geometry:
                root_le = airplane.wings[0].xsecs[0].xyz_le[0]
                thrust_derivative = (_forward_up(force, alpha + .5)[1]
                                     - _forward_up(force, alpha - .5)[1]) / q_s
                lift_derivative = derivatives[0] - thrust_derivative
                evidence.update(
                    deflection_delta_vs_avl_deg=pitch - guess[1],
                    static_margin_delta_vs_avl=None if avl_margin is None else margin - avl_margin,
                )
                if lift_derivative > 1e-6:
                    neutral = float(cg[0] - derivatives[1] / lift_derivative * airplane.c_ref)
                    evidence.update(
                        neutral_point_x_m=neutral, neutral_point_from_root_le_mm=1000 * (neutral - root_le),
                        neutral_point_delta_vs_avl_pct_mac=None if avl_neutral_point is None else
                        100 * (neutral - avl_neutral_point) / airplane.c_ref,
                    )
            evidence["valid"] = True
        except (ValueError, RuntimeError, np.linalg.LinAlgError) as error:
            evidence["reason"] = str(error)
    report["valid"] = same_geometry and all(mesh["valid"] for mesh in report["meshes"])
    return report
