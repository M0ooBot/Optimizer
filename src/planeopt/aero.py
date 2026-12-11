"""Aero & trim — MODEL_DETAILS.md section 3.

M1 implementation (numeric, fixed design):
- Lifting surfaces: asb.LiftingLine — nonlinear lifting line, viscous from
  NeuralFoil 2D data, handles sweep/dihedral/multiple wings, and respects
  ControlSurface deflections (explicit pitch-control trim, section 3.3; the
  trim surface's name is declared by the aircraft, `pitch_control_name`).
- Non-lifting bodies: flat-plate + form-factor buildup from
  aircraft.parasite_bodies(), plus an excrescence margin (section 3.1).
- Trim: 2-unknown root solve (alpha, symmetric pitch-control deflection) for
  L = W and Cm(CG) = 0.
- Stall: lifting-line critical-section loading and local NeuralFoil lift limits.
- Static margin: -dCm/dCL about the CG with the trim control held fixed.
- Tripped drag: station polars with natural and forced transition.
"""

from __future__ import annotations

from copy import copy
from contextvars import ContextVar
from functools import cache
from types import SimpleNamespace

import aerosandbox as asb
import numpy as np
from aerosandbox.aerodynamics.aero_3D.singularities.uniform_strength_horseshoe_singularities import (
    calculate_induced_velocity_horseshoe,
)
from scipy.optimize import brentq, least_squares, root

from . import geometry
from .atmosphere import Atmosphere, STANDARD_ATMOSPHERE
from .mvp_runtime import active_runtime, reserved_case_worker, stage
from .reference import NEURALFOIL_MODEL_SIZE, moment_reference

EXCRESCENCE = 1.08  # saddle, hatch lips, wires, hinge gaps (section 3.1)


def body_cd0(bodies: list[dict], V: float, s_ref: float, rho=None, mu=None, *,
             atmosphere: Atmosphere = STANDARD_ATMOSPHERE) -> float:
    """Flat-plate turbulent Cf x form factor x wetted area, referenced to s_ref.

    The body lengths are whatever the aircraft's `parasite_bodies` produced, so
    in the NLP they are expressions in the design variables and an infeasible
    iterate may hand this a non-positive one. `(-Re)**0.2` is NaN, and a NaN
    reaching a constraint row fails the SOLVE rather than the point — so the
    length is floored (geometry.smooth_floor) before it becomes a Reynolds
    number. Feasible designs are unaffected to within a micrometre; the
    constraint that owns the dimension still does the rejecting.

    A body may also declare `base_drag_area_m2` — a drag AREA (D/q, m^2) that is
    not a skin-friction term at all: afterbody separation and the base pressure
    behind it (`fuselage.afterbody_terms`, MODEL_DETAILS 7.3). It is added
    OUTSIDE the excrescence factor, which pays for saddle steps, hatch lips and
    wires on a wetted surface and has nothing to say about a base. Bodies
    without the key — every frozen dv=None fixture — contribute exactly zero, so
    the M1 validation baseline is bit-identical.

    This function is the one seam where the buildup meets the design variables,
    and `aero.py` imports PLAIN numpy: `.get` and addition are symbolic
    transparent, anything else here would not be. New afterbody arithmetic
    belongs in `fuselage.py`, which imports `aerosandbox.numpy`."""
    rho = atmosphere.rho if rho is None else rho
    mu = atmosphere.mu if mu is None else mu
    d = 0.0
    d_base = 0.0
    for b in bodies:
        re_l = rho * V * geometry.smooth_floor(b["length_m"]) / mu
        cf = 0.074 / re_l**0.2
        d += cf * b["form_factor"] * b["wetted_area_m2"]
        d_base += b.get("base_drag_area_m2", 0.0)
    return (EXCRESCENCE * d + d_base) / s_ref


# AeroSandbox uses this parameter in terms involving lengths and squared
# lengths. The measured sensitivity and choice are recorded in MVP_1_AERO.md.
LL_VORTEX_CORE_RADIUS = 1e-6
LL_REFERENCE_CORE_RADIUS = 1e-8
# The retired optimizer's highly canted winglets need stronger regularization
# to reproduce the FINDINGS §18 validation. Keep it explicit at its callers.
LEGACY_LL_VORTEX_CORE_RADIUS = 1e-4


def validate_control_surface(airplane, control_name: str) -> None:
    """Raise when a control name cannot affect any modeled spanwise interval."""
    names = {
        control.name
        for wing in airplane.wings
        for section in wing.xsecs[:-1]
        for control in section.control_surfaces
    }
    if control_name not in names:
        available = ", ".join(sorted(names)) or "(none)"
        raise ValueError(f"unknown control surface {control_name!r}; available: {available}")


def with_control_deflection(airplane, control_name: str, deflection):
    """Set a named control on numeric or symbolic geometry."""
    validate_control_surface(airplane, control_name)
    return airplane.with_control_deflections({control_name: deflection})


def _foil_key(foil):
    coordinates = np.asarray(foil.coordinates)
    return foil.name, coordinates.shape, coordinates.dtype.str, coordinates.tobytes()


_POLAR_BATCH = ContextVar("lifting_line_polar_batch", default=None)
LL_CENTER_CACHE_BYTES = 128 * 1024**2


def _panel_count(airplane, strips):
    return strips * sum((len(wing.xsecs) - 1) * (2 if wing.symmetric else 1)
                        for wing in airplane.wings)


def lifting_line_worker_memory(airplane, strips):
    # Dense work arrays and the private panel cache are in addition to the
    # interpreter and solver data. A 1,952-panel worker reached 1.29 GiB RSS.
    return 512 * 1024**2 + LL_CENTER_CACHE_BYTES + 36 * 8 * _panel_count(airplane, strips)**2


class _PolarCoefficient:
    def __init__(self, batch, query, coefficient):
        self.batch, self.query, self.coefficient = batch, query, coefficient

    def __array__(self, dtype=None, copy=None):
        self.batch.flush()
        value = self.query[self.coefficient]
        return np.array([value], dtype=dtype, copy=copy)


class _LiftingLinePolarBatch:
    """Collect a numeric LL polar pass until AeroSandbox assembles its coefficient array."""

    def __init__(self):
        self.pending = []

    def enqueue(self, foil, request):
        result = {}
        self.pending.append((foil, request, result))
        return {key: _PolarCoefficient(self, result, key) for key in ("CL", "CD", "CM")}

    def flush(self):
        if not self.pending:
            return
        pending, self.pending = self.pending, []
        for offset in range(0, len(pending), 1024):
            self.evaluate(pending[offset:offset + 1024])

    @staticmethod
    def evaluate(entries):
        foils, requests, output = zip(*entries, strict=True)
        normalization = [foil.normalize(return_dict=True) for foil in foils]
        fitted = [item["airfoil"].to_kulfan_airfoil(n_weights_per_side=8, normalize_coordinates=False)
                  for item in normalization]
        weights = np.asarray([np.r_[foil.lower_weights, foil.upper_weights, foil.leading_edge_weight,
                                    foil.TE_thickness] for foil in fitted]).T
        batch = asb.KulfanAirfoil(lower_weights=weights[:8], upper_weights=weights[8:16],
                                 leading_edge_weight=weights[16], TE_thickness=weights[17])
        batch.max_thickness = lambda: np.asarray([foil.max_thickness() for foil in fitted])
        rotation = np.asarray([item["rotation_angle"] for item in normalization])
        scale = np.asarray([item["scale_factor"] for item in normalization])
        controls = [request["control_surfaces"] for request in requests]
        flaps = []
        for index in range(max(map(len, controls))):
            values = [row[index] if index < len(row) else None for row in controls]
            flaps.append(SimpleNamespace(
                hinge_point=np.asarray([surface.hinge_point if surface is not None else 0. for surface in values]),
                deflection=np.asarray([surface.deflection if surface is not None else 0. for surface in values]),
            ))
        result = batch.get_aero_from_neuralfoil(
            alpha=np.asarray([np.asarray(request["alpha"]).item() for request in requests]) + rotation,
            Re=np.asarray([request["Re"] for request in requests]) / scale,
            mach=np.asarray([request["mach"] for request in requests]), control_surfaces=flaps,
            model_size=NEURALFOIL_MODEL_SIZE,
        )
        translation_x = np.asarray([item["x_translation"] for item in normalization])
        translation_y = np.asarray([item["y_translation"] for item in normalization])
        qc_x = -translation_x + .25 * (1 / scale * asb.numpy.cosd(rotation)) - .25
        qc_y = -translation_y + .25 * (1 / scale * asb.numpy.sind(-rotation))
        result["CM"] = result["CM"] + (-result["CL"] * qc_x + result["CD"] * qc_y)
        for index, point in enumerate(output):
            point.update({key: result[key][index] for key in ("CL", "CD", "CM")})


class _RuntimeLiftingLine(asb.LiftingLine):
    def run(self):
        token = _POLAR_BATCH.set(_LiftingLinePolarBatch())
        try:
            return super().run()
        finally:
            _POLAR_BATCH.reset(token)

    def get_induced_velocity_at_points(self, points, vortex_strengths=None):
        runtime = active_runtime()
        capacity = LL_CENTER_CACHE_BYTES
        size = 3 * np.dtype(float).itemsize * len(points)**2
        # Only the repeated force recovery on the solver's fixed panel centers
        # uses this cache. Other point queries and flow-aligned wakes use ASB.
        if (runtime is None or size > capacity or self.align_trailing_vortices_with_wind
                or not np.array_equal(points, getattr(self, "vortex_centers", None))):
            return super().get_induced_velocity_at_points(points, vortex_strengths)
        left, right = self.left_vortex_vertices, self.right_vortex_vertices
        key = points.shape, points.tobytes(), left.tobytes(), right.tobytes(), self.vortex_core_radius

        def unit_influence():
            return calculate_induced_velocity_horseshoe(
                x_field=points[:, 0, None], y_field=points[:, 1, None], z_field=points[:, 2, None],
                x_left=left[None, :, 0], y_left=left[None, :, 1], z_left=left[None, :, 2],
                x_right=right[None, :, 0], y_right=right[None, :, 1], z_right=right[None, :, 2],
                trailing_vortex_direction=np.array([1., 0., 0.]), gamma=1.,
                vortex_core_radius=self.vortex_core_radius,
            )

        unit = runtime.reuse_arrays("ll_center_horseshoe", key, unit_influence, size=size, capacity=capacity)
        strengths = np.ravel(self.vortex_strengths if vortex_strengths is None else vortex_strengths)
        return np.column_stack([component @ strengths for component in unit])


class _RuntimeAirfoil(asb.Airfoil):
    """Reuse only the invariant geometry work from AeroSandbox's polar wrapper."""

    def get_aero_from_neuralfoil(self, *args, **kwargs):
        batch = _POLAR_BATCH.get()
        if (batch is None or args or kwargs.keys() != {"alpha", "Re", "mach", "control_surfaces", "model_size"}
                or kwargs["model_size"] != NEURALFOIL_MODEL_SIZE):
            return super().get_aero_from_neuralfoil(*args, **kwargs)
        return batch.enqueue(self, kwargs)

    def normalize(self, return_dict=False):
        runtime = active_runtime()
        if not runtime or not return_dict:
            return super().normalize(return_dict)
        original = super().normalize

        def prepare():
            normalization = original(return_dict=True)
            normalization["airfoil"] = _runtime_foil(normalization["airfoil"])
            return normalization

        return runtime.reuse("ll_foil_normalization", _foil_key(self), prepare)

    def to_kulfan_airfoil(self, n_weights_per_side=8, N1=.5, N2=1.,
                         normalize_coordinates=True, use_leading_edge_modification=True):
        original = super().to_kulfan_airfoil
        arguments = n_weights_per_side, N1, N2, normalize_coordinates, use_leading_edge_modification

        def prepare():
            foil = original(*arguments)
            thickness = foil.max_thickness()
            foil.max_thickness = lambda: thickness
            return foil

        runtime = active_runtime()
        if not runtime:
            return original(*arguments)
        return runtime.reuse("ll_kulfan_fit", (_foil_key(self), arguments), prepare)

    def blend_with_another_airfoil(self, airfoil, blend_fraction=.5, n_points_per_side=100):
        original = super().blend_with_another_airfoil
        runtime = active_runtime()
        if not runtime or type(airfoil) not in (asb.Airfoil, _RuntimeAirfoil):
            return original(airfoil, blend_fraction, n_points_per_side)
        key = _foil_key(self), _foil_key(airfoil), blend_fraction, n_points_per_side
        return runtime.reuse("ll_foil_blend", key,
                             lambda: _runtime_foil(original(airfoil, blend_fraction, n_points_per_side)))


def _runtime_foil(foil):
    return _RuntimeAirfoil(name=foil.name, coordinates=foil.coordinates) if type(foil) is asb.Airfoil else foil


def cache_lifting_line_polars(airplane):
    if not active_runtime():
        return airplane
    configured = copy(airplane)
    configured.wings = []
    for source in airplane.wings:
        wing = copy(source)
        wing.xsecs = []
        for original in source.xsecs:
            section = copy(original)
            section.airfoil = _runtime_foil(original.airfoil)
            wing.xsecs.append(section)
        configured.wings.append(wing)
    return configured


def _lifting_line_model(
    airplane, V, alpha, *, spanwise_resolution=None, xyz_ref=None,
    atmosphere=STANDARD_ATMOSPHERE, vortex_core_radius=LL_VORTEX_CORE_RADIUS,
):
    mesh = {} if spanwise_resolution is None else {"spanwise_resolution": spanwise_resolution}
    runtime = active_runtime()
    if runtime and not reserved_case_worker():
        panels = _panel_count(airplane, spanwise_resolution if spanwise_resolution is not None else 4)
        # The current interpreter is already resident. Estimate additional
        # dense arrays and the full optional velocity cache for this solve.
        required = 36 * 8 * panels**2 + LL_CENTER_CACHE_BYTES
        available = runtime.available_worker_memory()
        if required > available:
            raise ValueError(f"Lifting-line mesh of {panels} panels needs about {required / 1024**2:.0f} MiB "
                             f"of free solver memory; {available / 1024**2:.0f} MiB is available after the system "
                             "reserve. Free memory and rerun this mesh.")
    solver = _RuntimeLiftingLine if runtime else asb.LiftingLine
    return solver(
        airplane=cache_lifting_line_polars(airplane),
        op_point=asb.OperatingPoint(atmosphere=atmosphere.asb(), velocity=V, alpha=float(alpha)),
        xyz_ref=xyz_ref,
        model_size=NEURALFOIL_MODEL_SIZE,
        vortex_core_radius=vortex_core_radius,
        **mesh,
    )


def _run_ll(
    airplane, V, alpha, deflection, x_cg, control_name="ruddervator",
    spanwise_resolution=None, *, z_cg=0.0, y_cg=0.0,
    atmosphere: Atmosphere = STANDARD_ATMOSPHERE,
    vortex_core_radius=LL_VORTEX_CORE_RADIUS,
):
    plane = with_control_deflection(airplane, control_name, float(deflection))
    return _lifting_line_model(
        plane, V, alpha, spanwise_resolution=spanwise_resolution, atmosphere=atmosphere,
        xyz_ref=moment_reference(x_cg, z_cg, y_cg=y_cg), vortex_core_radius=vortex_core_radius,
    ).run()

#: Resolution the champion's drag is re-checked at, and how far the in-loop
#: answer may sit from it. The NLP runs LiftingLine at AeroSandbox's default 4
#: panels per section because it builds four of those graphs and each solve
#: already peaks near 12 GB — this is the cheap second opinion on that economy.
LL_CHECK_RESOLUTION = 16
LL_CHECK_TOL = 0.10


#: How far the static margin may move between the in-loop mesh and the fine one
#: before the reported margin is the DISCRETIZATION's rather than the
#: aeroplane's. Absolute, not fractional: SM is already a small dimensionless
#: number and a champion can sit near zero, where a ratio means nothing.
#: Set to the magnitude ALREADY KNOWN to change verdicts on this project rather
#: than to a round number: HANDOFF issue 5 records a ~0.002 estimator difference
#: reading, for four champions running, as the design missing its own floor. A
#: mesh that moves the margin by that much has moved the answer.
#: See MVP_1_AERO.md for the measured held-trim sensitivities.
LL_SM_MESH_TOL = 0.002


def mesh_convergence_check(
    airplane, V: float, alpha: float, deflection: float, x_cg: float,
    control_name: str = "ruddervator",
    c_ref: float | None = None, bodies: list[dict] | None = None, *,
    z_cg=0.0, atmosphere: Atmosphere = STANDARD_ATMOSPHERE,
    vortex_core_radius=LL_VORTEX_CORE_RADIUS,
) -> dict:
    """Is the champion's drag a property of the aircraft or of the panel count?

    The in-loop model is a discretization, and a discretization can be WRONG in
    a way that flatters a design — which is not hypothetical here. On
    2026-08-01 a span-3.0 m solve reported 0.0275 N of total drag, an L/D of
    889 and 222 minutes of endurance, because at 4 panels per section a
    high-cant winglet contributed about -0.93 N: the optimizer had found a
    corner where the mesh, not the aeroplane, produced thrust (FINDINGS §18).

    Nothing catches that except asking a finer mesh. It costs two lifting-line
    runs at one operating point, against a battery measured in hours, and it
    turns "the model was wrong here" from something a person has to notice in a
    number into something the run says about itself. Both meshes are also
    sampled with the low-smoothing reference core at the same operating point.

    Given `c_ref` it also asks the same question of the STATIC MARGIN, which is
    a different question and a more important one. Drag is compared at a single
    operating point; the margin is a SLOPE over an alpha window, and a slope can
    be mesh-dependent while every individual point looks fine. Cm at the trim
    point is not the quantity to compare — trim drives it to ~0 by construction,
    so a delta there is noise about nothing. `dCm/dCL` is the quantity, and the
    verdict that matters is whether a sign change inside the window SURVIVES
    refinement: one that vanishes is a discretization artefact, one that
    persists is the model telling you something about the aeroplane. The
    margin sweep holds the control at trim for both meshes and radii.
    """
    def evaluate(res, radius):
        r = _run_ll(
            airplane, V, alpha, deflection, x_cg, control_name, res,
            z_cg=z_cg, atmosphere=atmosphere, vortex_core_radius=radius,
        )
        return {
            "spanwise_resolution": res, "vortex_core_radius": radius,
            "D_n": float(r["D"]), "L_n": float(r["L"]),
            "CL": float(r["CL"]), "Cm": float(r["Cm"]),
        }

    meshes = (("in_loop", 4), ("fine", LL_CHECK_RESOLUTION))
    out = {label: evaluate(res, vortex_core_radius) for label, res in meshes}
    out["core_sensitivity"] = {
        label: evaluate(res, LL_REFERENCE_CORE_RADIUS) for label, res in meshes
    }
    d_loop, d_fine = out["in_loop"]["D_n"], out["fine"]["D_n"]
    out["delta_frac"] = (d_loop - d_fine) / d_fine if d_fine else None
    # Both conditions matter: a NEGATIVE in-loop drag is impossible whatever the
    # fine mesh says, and a large disagreement means the number is the mesh's.
    out["converged"] = bool(
        d_loop > 0 and d_fine > 0 and abs(out["delta_frac"]) <= LL_CHECK_TOL
    )

    if c_ref is not None:
        sm = {}
        def margin(res, radius):
            return static_margin(
                airplane, V, x_cg, c_ref, deflection, control_name,
                alpha0=alpha, bodies=bodies, spanwise_resolution=res,
                z_cg=z_cg, atmosphere=atmosphere, vortex_core_radius=radius,
            )

        for label, res in meshes:
            s = margin(res, vortex_core_radius)
            local = [p["sm_local"] for p in s["sm_local_slopes"]]
            sm[label] = {
                "spanwise_resolution": res,
                "static_margin": s["static_margin"],
                "sm_local_slopes": s["sm_local_slopes"],
                # same rule as `solve.sm_sign_flip`: an already-negative margin
                # is not a hidden sign change, it is an obvious one
                "sign_consistent": bool(
                    s["static_margin"] <= 0 or all(v >= 0 for v in local)
                ),
            }
        delta = sm["fine"]["static_margin"] - sm["in_loop"]["static_margin"]
        sm["delta"] = float(delta)
        sm["converged"] = bool(abs(delta) <= LL_SM_MESH_TOL)
        # The diagnosis, and the reason this exists: does the pathology survive
        # a 4x finer mesh? If both meshes agree it is there, refinement is not
        # the explanation and the nonlinearity is the model's — for this project
        # that points at the viscous Cm, since the inviscid VLM sweep over the
        # same window is monotone (`vlm_static_margin_check`).
        sm["sign_flip_survives_refinement"] = bool(
            not sm["in_loop"]["sign_consistent"] and not sm["fine"]["sign_consistent"]
        )
        sm["sign_flip_is_mesh_artefact"] = bool(
            not sm["in_loop"]["sign_consistent"] and sm["fine"]["sign_consistent"]
        )
        out["static_margin"] = sm
        sensitivity = out["core_sensitivity"]
        for label, res in meshes:
            alternate = margin(res, LL_REFERENCE_CORE_RADIUS)["static_margin"]
            sensitivity[label]["static_margin"] = alternate
            sensitivity[label]["delta_static_margin"] = alternate - sm[label]["static_margin"]
        sensitivity["margin_within_tolerance"] = all(
            abs(sensitivity[label]["delta_static_margin"]) <= LL_SM_MESH_TOL
            for label, _ in meshes
        )
    for label, _ in meshes:
        out["core_sensitivity"][label]["delta_Cm"] = (
            out["core_sensitivity"][label]["Cm"] - out[label]["Cm"]
        )
    return out


def trim(
    airplane, V: float, weight_n: float, x_cg: float, bodies: list[dict], rho=None,
    control_name: str = "ruddervator",
    guess: tuple[float, float] | None = None, *,
    z_cg=0.0, atmosphere: Atmosphere = STANDARD_ATMOSPHERE,
    vortex_core_radius=LL_VORTEX_CORE_RADIUS,
) -> dict:
    """Solve (alpha, pitch-control deflection) for L = W and Cm = 0 at speed V.

    The pitch-trim surface is declared by the aircraft (`pitch_control_name`,
    e.g. "ruddervator" or "elevator") — the framework assumes no tail type.

    `guess` seeds the root-find with (alpha_deg, deflection_deg). It matters more
    than it looks: the default (2 deg, 0 deg) is near the answer for a loiter
    design and nowhere near it for an airframe that trims at 20+ deg of
    elevator, where the solver simply stops making progress. Callers sweeping a
    speed range should pass the previous point's solution (continuation).
    """
    s_ref = airplane.s_ref
    atmosphere = atmosphere.with_density(rho)
    q = 0.5 * atmosphere.rho * V**2
    cl_req = weight_n / (q * s_ref)

    def aerodynamic_point(alpha, deflection):
        return _run_ll(
            airplane, V, alpha, deflection, x_cg, control_name,
            z_cg=z_cg, atmosphere=atmosphere, vortex_core_radius=vortex_core_radius,
        )

    def residuals(x):
        r = aerodynamic_point(*x)
        return [float(r["CL"]) - cl_req, float(r["Cm"])]

    # Trim is a stiff 2-D root-find and `hybr` from a single start is brittle:
    # it converges instantly for a loiter design and stalls out ("not making good
    # progress") for an airframe trimming at large deflection. So: try the seeded
    # start, then a bounded least-squares from the same point (far more tolerant
    # of a poor start), then a small spread of starts covering nose-up and
    # nose-down trim. First success wins; the physics is identical in each case.
    starts = [tuple(guess)] if guess is not None else []
    starts += [(2.0, 0.0), (4.0, -10.0), (4.0, 10.0), (1.0, -20.0), (6.0, 20.0)]

    alpha = deflection = None
    last_message = "no attempt made"
    for x0 in starts:
        sol = root(residuals, x0=list(x0), method="hybr", tol=1e-8)
        if sol.success:
            alpha, deflection = sol.x
            break
        last_message = sol.message
        ls = least_squares(residuals, x0=list(x0), xtol=1e-10, ftol=1e-10)
        if ls.success and max(abs(r) for r in residuals(ls.x)) < 1e-6:
            alpha, deflection = ls.x
            break
        last_message = f"{sol.message} / least-squares residual too large"
    if alpha is None:
        raise RuntimeError(f"trim failed at V={V}: {last_message}")
    r = aerodynamic_point(alpha, deflection)

    cd_bodies = body_cd0(bodies, V, s_ref, atmosphere=atmosphere)
    cd_total = float(r["CD"]) + cd_bodies
    drag = q * s_ref * cd_total
    return {
        "V_ms": V,
        "alpha_deg": float(alpha),
        "deflection_deg": float(deflection),
        "CL": float(r["CL"]),
        "CD_surfaces": float(r["CD"]),
        "CD_bodies": cd_bodies,
        "CD_total": cd_total,
        "L_over_D": float(r["CL"]) / cd_total,
        "drag_n": drag,
    }


def stall_speed(
    airplane, weight_n: float, rho=None, knockdown=0.90, *,
    atmosphere: Atmosphere = STANDARD_ATMOSPHERE,
) -> dict:
    """Estimate stall using Schrenk loading and the local section lift limits."""
    return schrenk_stall_speed(
        airplane, weight_n, rho=rho, atmosphere=atmosphere, section_factor=knockdown,
    )


def fuselage_cm_alpha(bodies: list[dict], s_ref, c_ref) -> float:
    """Munk slender-body destabilizing moment: dCm/dalpha (per rad, about any
    point — it is a pure moment) = 2*k*Volume / (S_ref*c_ref). Bodies without a
    volume_m3 entry contribute nothing. k ~0.85-0.95 for high fineness."""
    total = 0.0
    for b in bodies:
        vol = b.get("volume_m3")
        if vol is not None:  # structural check — volume may be an Opti symbolic
            total += 2 * b.get("munk_factor", 0.9) * vol
    return total / (s_ref * c_ref)


#: THE static-margin estimator's alpha window (deg, relative to the trim point).
#: SM here is a REGRESSION SLOPE, not a derivative — LiftingLine's Cm(CL) is
#: nonlinear enough over a few degrees that the window is part of the estimator's
#: definition, so two callers sampling different windows measure different
#: quantities and disagree by ~0.002 on the same airplane. That is a quarter of
#: this project's SM window and it read, for four champions running, as the
#: design missing its own floor (HANDOFF issue 5). The NLP and the numeric
#: re-evaluation therefore share this constant rather than each choosing.
SM_ALPHA_OFFSETS = (-2.0, 0.0, 2.0)
#: Extra alphas the NUMERIC path samples for the nonlinearity diagnostic only —
#: they never enter the regression above, so they cost the NLP nothing.
SM_DIAGNOSTIC_OFFSETS = (-1.0, 1.0)


def _slope(xs, ys):
    """Least-squares slope dy/dx, written as plain arithmetic so it is
    symbolic-safe (the NLP builds this out of CasADi expressions)."""
    n = len(xs)
    x_bar = sum(xs) / n
    y_bar = sum(ys) / n
    cov = sum((xs[i] - x_bar) * (ys[i] - y_bar) for i in range(n))
    var = sum((xs[i] - x_bar) ** 2 for i in range(n))
    return cov / var


def static_margin_from_polar(cls, cms, offsets_deg, bodies, s_ref, c_ref):
    """SM = -dCm/dCL, from surface runs already made at `offsets_deg`.

    The single estimator, shared by the NLP and by the numeric re-evaluation.
    `offsets_deg` are relative to the trim alpha; only differences matter, so
    the absolute alpha may be symbolic without entering here. The Munk fuselage
    term is converted to CL-space via the lift slope measured on the same runs.
    """
    sm = -_slope(cls, cms)
    if bodies:
        cl_alpha_rad = _slope(offsets_deg, cls) * 180 / np.pi
        sm = sm - fuselage_cm_alpha(bodies, s_ref, c_ref) / cl_alpha_rad
    return sm


def static_margin(
    airplane, V: float, x_cg: float, c_ref: float, deflection: float,
    control_name: str, alpha0=2.0, bodies: list[dict] | None = None,
    spanwise_resolution: int | None = None, *, z_cg=0.0,
    atmosphere: Atmosphere = STANDARD_ATMOSPHERE,
    vortex_core_radius=LL_VORTEX_CORE_RADIUS,
) -> dict:
    """SM = -dCm/dCL about the CG; x_np = x_cg + SM * c_ref.

    A regression over an alpha window centered on alpha0 rather than a +/-1 deg
    finite difference: LiftingLine's Cm(alpha) is nonlinear enough that the local
    derivative varies strongly with alpha (see FINDINGS.md — the SM model's
    dominant fidelity issue, along with the missing fuselage moment). The
    per-alpha local slopes are returned so that nonlinearity stays visible.

    The reported margin comes from SM_ALPHA_OFFSETS, the same window the NLP
    constrains; the intermediate alphas feed only the diagnostic."""
    offsets = sorted(SM_ALPHA_OFFSETS + SM_DIAGNOSTIC_OFFSETS)
    alphas = np.array([alpha0 + d for d in offsets])
    runs = {
        d: _run_ll(
            airplane, V, alpha0 + d, deflection, x_cg, control_name,
            spanwise_resolution, z_cg=z_cg, atmosphere=atmosphere,
            vortex_core_radius=vortex_core_radius,
        )
        for d in offsets
    }
    cls = {d: float(r["CL"]) for d, r in runs.items()}
    cms = {d: float(r["Cm"]) for d, r in runs.items()}
    sm = float(
        static_margin_from_polar(
            [cls[d] for d in SM_ALPHA_OFFSETS],
            [cms[d] for d in SM_ALPHA_OFFSETS],
            list(SM_ALPHA_OFFSETS),
            bodies,
            float(airplane.s_ref),
            c_ref,
        )
    )
    local = [
        {
            "alpha": float(alphas[i]),
            "sm_local": -float(
                (cms[offsets[i + 1]] - cms[offsets[i]])
                / (cls[offsets[i + 1]] - cls[offsets[i]])
            ),
        }
        for i in range(len(offsets) - 1)
    ]
    return {
        "static_margin": sm,
        "x_np_m": x_cg + sm * c_ref,
        "sm_local_slopes": local,
        "sm_alpha_window_deg": [float(alpha0 + d) for d in SM_ALPHA_OFFSETS],
        "deflection_deg": float(deflection), "control_name": control_name,
        "neuralfoil_model_size": NEURALFOIL_MODEL_SIZE,
    }


def clmax_3d(airfoil, re: float, knockdown: float = 0.90) -> float:
    """Numeric wing-level CL_max used as a constant in the M2 NLP (weak Re
    dependence; the critical-section method replaces this at M3)."""
    aero = airfoil.get_aero_from_neuralfoil(
        alpha=np.arange(0, 16.0, 0.25), Re=re, model_size=NEURALFOIL_MODEL_SIZE
    )
    return knockdown * float(np.max(aero["CL"]))


def _section_airfoil(first, second):
    if first is second or np.array_equal(first.coordinates, second.coordinates):
        return first
    return first.blend_with_another_airfoil(second, blend_fraction=0.5)


def tripped_cd_delta(
    airplane, V: float, CL: float, rho=None, mu=None, *,
    atmosphere: Atmosphere = STANDARD_ATMOSPHERE,
) -> dict:
    """Area-weighted profile-drag increment at 5% forced transition.

    Each interval uses its blended midpoint airfoil and chord Reynolds number.
    The main wing uses the aircraft CL and auxiliary surfaces use zero section
    lift, as in the original approximation.
    """
    rho = atmosphere.rho if rho is None else rho
    mu = atmosphere.mu if mu is None else mu
    mach = float(V / atmosphere.asb().speed_of_sound())
    main_wing = max(airplane.wings, key=lambda wing: float(wing.area("xy")))
    alphas = np.arange(-2, 10, 0.25)
    detail = {}
    for wing in airplane.wings:
        stations = []
        areas = wing.area(_sectional=True)
        for i, (first, second) in enumerate(zip(wing.xsecs, wing.xsecs[1:])):
            re = float(rho * V * (first.chord + second.chord) / (2 * mu))
            af = _section_airfoil(first.airfoil, second.airfoil)
            cl_local = CL if wing is main_wing else 0.0
            polar = af.get_aero_from_neuralfoil(
                alpha=alphas, Re=re, mach=mach, model_size=NEURALFOIL_MODEL_SIZE,
            )
            match = int(np.argmin(np.abs(np.asarray(polar["CL"]) - cl_local)))
            alpha = float(alphas[match])
            tripped = af.get_aero_from_neuralfoil(
                alpha=alpha, Re=re, mach=mach, model_size=NEURALFOIL_MODEL_SIZE,
                xtr_upper=0.05, xtr_lower=0.05,
            )
            area = float(areas[i]) * (2 if wing.symmetric else 1)
            dcd = float((np.ravel(tripped["CD"])[0] - polar["CD"][match])
                        * area / airplane.s_ref)
            stations.append({
                "interval": i, "re": re, "alpha_used": alpha, "dcd": dcd,
                "area_m2": area,
            })
        total_area = sum(station["area_m2"] for station in stations)
        detail[wing.name] = {
            "dcd": sum(station["dcd"] for station in stations),
            "re": sum(station["area_m2"] * station["re"] for station in stations) / total_area,
            "alpha_used": (
                sum(station["area_m2"] * station["alpha_used"] for station in stations)
                / total_area
            ),
            "stations": stations,
        }
    return {
        "dcd_total": sum(surface["dcd"] for surface in detail.values()),
        "per_surface": detail,
        "neuralfoil_model_size": NEURALFOIL_MODEL_SIZE,
    }


# --- the induced-drag cross-check runs an ENSEMBLE of meshes, not one --------
#
# HANDOFF issue 0a: this check reported `k_induced = -0.50` on the 2026-07-31
# champion — an inviscid wing whose drag FALLS as CL^2 rises, with CD = -0.54 in
# the raw sweep. Two things were wrong, and only the first is a clean fix.
#
# 1. Spanwise spacing. AeroSandbox's default is cosspace applied WITHIN each
#    wing section, so panels bunch against every section boundary. This project's
#    wing has four sections of unequal width (eta 0 / 0.16 / 0.31 / 0.80 / 1.0),
#    which leaves near-coincident horseshoes at those joints, a near-singular
#    AIC, and a circulation that is simply wrong. Uniform spanwise panels remove
#    the clustering and fix the champion outright. Chordwise cosspace is kept:
#    it is the ordinary way to resolve the leading edge, and it is not the
#    trigger.
#
# 2. It is still a fragile solve. With uniform spacing, INDIVIDUAL meshes on
#    high-cant geometries continue to blow up sporadically — a 2026-07-31
#    winglet plane returns k = 0.0226 / 0.0842 / 0.0219 at three neighbouring
#    resolutions, and a polyhedral one returns CL = 113 at (24, 12). The blow-ups
#    look perfectly physical in isolation (positive k, positive CD), so no
#    single-mesh sanity test can catch them.
#
# Hence a small ensemble and a MAJORITY rule: the reported k is the consensus of
# the meshes that agree with the median, and a configuration whose meshes cannot
# agree is reported as unreliable rather than silently shipped. Cost is ~40 s per
# configuration, once per run, against a winglet phase measured in minutes.
VLM_MESHES = ((8, 8), (12, 10), (16, 10))  # (spanwise per section, chordwise)
VLM_MESH_TOL = 0.15  # a mesh joins the consensus within this fraction of median
VLM_MIN_CONSENSUS = 2  # ... and this many must, out of len(VLM_MESHES)
#: How negative CD may go before a polar stops being a polar, as a fraction of
#: its own largest CD. Not zero: the lowest-alpha point carries the least drag
#: and the most truncation noise, and a mesh that returns CD = -9e-5 at CL 0.28
#: while being clean everywhere else is a good solve with a rounding error, not
#: a broken one. The failure this must still catch returned CD = -0.54.
VLM_CD_NOISE_FRAC = 0.02


def _vlm_polar(plane, V: float, alphas, mesh, atmosphere) -> tuple[list[float], list[float]]:
    """Inviscid CL/CD at each alpha on a uniformly-spanwise-panelled mesh."""
    spanwise, chordwise = mesh
    cls, cds = [], []
    for a in alphas:
        r = asb.VortexLatticeMethod(
            airplane=plane,
            op_point=asb.OperatingPoint(atmosphere=atmosphere.asb(), velocity=V, alpha=float(a)),
            xyz_ref=[0.0, 0.0, 0.0],
            spanwise_resolution=spanwise,
            spanwise_spacing_function=np.linspace,
            chordwise_resolution=chordwise,
        ).run()
        cls.append(float(r["CL"]))
        cds.append(float(r["CD"]))
    return cls, cds


def vlm_induced_check(
    planes: dict, V: float, alphas=(0.0, 1.5, 3.0, 4.5, 6.0, 7.5), meshes=VLM_MESHES,
    *, atmosphere: Atmosphere = STANDARD_ATMOSPHERE,
) -> dict:
    """Numeric second opinion on nonplanar induced drag (winglet study,
    MODEL_DETAILS 3.6): fit CD = CD0 + k*CL^2 to an inviscid VLM alpha sweep per
    configuration. LL is the in-loop model; comparing k across {winglet_on,
    winglet_off} checks the induced-drag delta with an independent method.
    (LL was the conservative of the two in the feasibility test.)

    Every configuration carries `reliable` and, when False, `unreliable_reason`.
    The failure mode this guards is not a crash but a plausible-looking number
    (see the ensemble note above), so the guard is the load-bearing part: the
    result is the consensus of `meshes`, per-mesh values are kept under
    `per_mesh` for audit, and an ensemble that cannot agree ships flagged.

    An inviscid solve has no viscous drag, so a mesh is admitted only if its
    polar has the right SHAPE: a positive fit slope, and drag rising with lift
    to within `VLM_CD_NOISE_FRAC`. `cd0_inviscid` is the fit intercept and
    should be ~0 — its magnitude is the residual of a straight line through a
    mildly nonlinear CD(CL^2), and a few 1e-4 is fit noise, not drag.
    """
    out = {}
    for label, plane in planes.items():
        ar = float(plane.b_ref**2 / plane.s_ref)
        per_mesh = []
        for mesh in meshes:
            cls, cds = _vlm_polar(plane, V, alphas, mesh, atmosphere)
            k, cd0 = np.polyfit(np.array(cls) ** 2, np.array(cds), 1)
            per_mesh.append({
                "mesh": list(mesh), "k_induced": float(k), "cd0_inviscid": float(cd0),
                # an inviscid polar that loses drag as it gains lift is not a
                # result to average in — it is a broken solve, so it is dropped.
                # The test is about the SHAPE of the polar (rising slope, drag
                # rising with lift) rather than any single point, so that noise
                # at the lowest-CL point cannot condemn an otherwise clean mesh.
                "physical": bool(
                    k > 0
                    and cds == sorted(cds)
                    and min(cds) > -VLM_CD_NOISE_FRAC * max(cds)
                ),
                "cl": cls, "cd": cds,
            })

        # Consensus: the median is the reference because it survives a single
        # blow-up, which is exactly the failure this ensemble exists for.
        # Everything within TOL of it votes, and the answer is the mean of the
        # votes. A dropped or outvoted mesh is NOT by itself a failure — being
        # outvoted is how the ensemble is supposed to absorb one bad solve.
        usable = [m for m in per_mesh if m["physical"]]
        agree = []
        if usable:
            median = float(np.median([m["k_induced"] for m in usable]))
            agree = [m for m in usable
                     if abs(m["k_induced"] - median) <= VLM_MESH_TOL * abs(median)]
        reasons = []
        averaged = agree
        if len(agree) < VLM_MIN_CONSENSUS:
            reasons.append(
                f"fewer than {VLM_MIN_CONSENSUS} of {len(per_mesh)} meshes agree on "
                "k_induced: " + ", ".join(
                    f"{m['k_induced']:+.4g} at {tuple(m['mesh'])}"
                    f"{'' if m['physical'] else ' (unphysical)'}" for m in per_mesh
                )
            )
            # still report a best guess, so the flagged number can be argued
            # with — but from everything usable, not from a "consensus" of one
            averaged = usable or per_mesh

        k = float(np.mean([m["k_induced"] for m in averaged]))
        entry = {
            "k_induced": k,
            "cd0_inviscid": float(np.mean([m["cd0_inviscid"] for m in averaged])),
            # span efficiency wrt PROJECTED span — e > 1 is the nonplanar payoff
            "e_projected_span": float(1 / (np.pi * ar * k)) if k else None,
            "meshes_in_consensus": [tuple(m["mesh"]) for m in agree],
            "meshes_averaged": [tuple(m["mesh"]) for m in averaged],
            "meshes_dropped_unphysical": [
                tuple(m["mesh"]) for m in per_mesh if not m["physical"]
            ],
            "alphas_deg": [float(a) for a in alphas],
            "per_mesh": per_mesh,
            "reliable": not reasons,
        }
        if reasons:
            entry["unreliable_reason"] = "; ".join(reasons)
        out[label] = entry
    return out


# --- lateral-directional: the yaw axis LL was believed not to have -----------
#
# MODEL_DETAILS 8.4 built the whole directional floor on "LL has no yaw axis".
# On asb 4.2.10 that is measurably false: LiftingLine answers sideslip with the
# right sign and a clean monotonic trend in V-angle. What it does NOT get right
# is the MAGNITUDE — on the 2026-08-05 champion geometry it over-predicts
# Cn_beta by 2.15x at t_dihedral 20 deg, easing to 1.34x at 55 deg. So LL's yaw
# axis is a usable SHAPE and an unusable NUMBER, and this check supplies the
# number the in-loop constraint is calibrated against.
#
# The guard cannot be the induced check's. That one leans on an inviscid polar
# having a shape — drag rising with lift — and a sideslip sweep has no such
# curve to lean on. It leans on SYMMETRY instead, which is both stronger and
# free: an aircraft symmetric about y = 0 must return Cn(-beta) = -Cn(beta)
# exactly, and a healthy VLM does. The champion returns +-0.006482 at +-4 deg to
# every digit it prints. A mesh that breaks antisymmetry has a broken AIC no
# matter how plausible its slope looks — which is the failure mode HANDOFF 0a
# is about, and it is still live: the DV_DEFAULTS geometry at (8, 8) returns
# CL = +123.1 against LiftingLine's 0.52 on the same aeroplane.
#: Sideslip stations. Zero is omitted deliberately — it is identically zero by
#: symmetry, so it costs a solve and constrains nothing.
LAT_BETAS = (-4.0, -2.0, 2.0, 4.0)
#: How far Cn(-b) + Cn(+b) may drift from zero, as a fraction of the sweep's
#: own largest |Cn|. Not zero: the far field is truncated slightly differently
#: on either side of a swept panel. The champion sits at ~1e-9 of this.
LAT_ASYM_TOL = 0.02
#: An inviscid CL above this at cruise alpha is a collapsed AIC, not an
#: aeroplane. Blunt on purpose — the failure it must catch returned 123.1.
LAT_CL_SANE_MAX = 3.0


def _vlm_lateral(plane, V: float, alpha: float, betas, mesh, xyz_ref, atmosphere) -> list[dict]:
    """Inviscid lateral coefficients at each sideslip angle, on one mesh."""
    spanwise, chordwise = mesh
    out = []
    for b in betas:
        r = asb.VortexLatticeMethod(
            airplane=plane,
            op_point=asb.OperatingPoint(
                atmosphere=atmosphere.asb(), velocity=V, alpha=float(alpha), beta=float(b),
            ),
            xyz_ref=xyz_ref,
            spanwise_resolution=spanwise,
            spanwise_spacing_function=np.linspace,
            chordwise_resolution=chordwise,
        ).run()
        out.append({k: float(r[k]) for k in ("CL", "CY", "Cl", "Cn")})
    return out


def vlm_directional_check(
    planes: dict, V: float, alpha: float, x_cg: float,
    betas=LAT_BETAS, meshes=VLM_MESHES, *, z_cg=0.0,
    atmosphere: Atmosphere = STANDARD_ATMOSPHERE,
) -> dict:
    """Numeric second opinion on directional stability (MODEL_DETAILS 8.4).

    Per configuration, sweep sideslip and fit the three lateral derivatives per
    degree: `cn_beta` (weathercock — positive is stable), `cl_beta` (dihedral
    effect — negative is stable) and `cy_beta` (side force, negative).

    Same ensemble/majority posture as `vlm_induced_check`, and for the same
    reason: the failure mode is a plausible number rather than a crash. The
    reported value is the consensus of `meshes`, per-mesh values are kept under
    `per_mesh` for audit, and an ensemble that cannot agree ships flagged with
    `reliable = False` rather than silently.

    A mesh is admitted only if it is SYMMETRIC — antisymmetric Cn about zero
    sideslip to `LAT_ASYM_TOL`, with a sane CL. Note that Cn_beta > 0 is NOT an
    admission test: an aircraft that is directionally unstable is a finding this
    must be able to report, not a solve it should throw away.
    """
    # Pair each -b with its +b, ONCE. Without at least one pair the symmetry
    # guard silently degrades to "everything passes", and a guard that quietly
    # stops guarding is worse than one that was never there — so this refuses
    # the sweep rather than returning numbers it cannot vouch for.
    pairs = [
        (i, j) for i, bi in enumerate(betas) for j, bj in enumerate(betas)
        if bi == -bj and bi < 0
    ]
    if not pairs:
        raise ValueError(
            f"betas={tuple(betas)} contains no +/- pair, so the antisymmetry "
            "guard cannot run. Pass symmetric sideslip stations (see LAT_BETAS)."
        )

    out = {}
    for label, plane in planes.items():
        per_mesh = []
        for mesh in meshes:
            rows = _vlm_lateral(plane, V, alpha, betas, mesh, moment_reference(x_cg, z_cg), atmosphere)
            cn = [r["Cn"] for r in rows]
            slopes = {
                f"{k.lower()}_beta": float(np.polyfit(betas, [r[k] for r in rows], 1)[0])
                for k in ("Cn", "Cl", "CY")
            }
            # Symmetry: broken antisymmetry means the two halves of a symmetric
            # aeroplane did not solve to the same answer, which no amount of
            # slope-fitting can repair.
            scale = max(abs(c) for c in cn) or 1.0
            worst_asym = max(abs(cn[i] + cn[j]) / scale for i, j in pairs)
            per_mesh.append({
                "mesh": list(mesh), **slopes,
                "worst_antisymmetry": float(worst_asym),
                "physical": bool(
                    worst_asym <= LAT_ASYM_TOL
                    and all(abs(r["CL"]) < LAT_CL_SANE_MAX for r in rows)
                ),
                "cn": cn, "cl": [r["Cl"] for r in rows],
                "cy": [r["CY"] for r in rows], "cl_lift": [r["CL"] for r in rows],
            })

        # Consensus on cn_beta — the derivative the floor exists to protect.
        # Median as reference, for the same reason as the induced check: it
        # survives exactly one blow-up, which is the case this guards.
        usable = [m for m in per_mesh if m["physical"]]
        agree = []
        if usable:
            median = float(np.median([m["cn_beta"] for m in usable]))
            agree = [m for m in usable
                     if abs(m["cn_beta"] - median) <= VLM_MESH_TOL * abs(median)]
        reasons = []
        averaged = agree
        if len(agree) < VLM_MIN_CONSENSUS:
            reasons.append(
                f"fewer than {VLM_MIN_CONSENSUS} of {len(per_mesh)} meshes agree on "
                "cn_beta: " + ", ".join(
                    f"{m['cn_beta']:+.4g} at {tuple(m['mesh'])}"
                    f"{'' if m['physical'] else ' (unphysical)'}" for m in per_mesh
                )
            )
            averaged = usable or per_mesh

        entry = {
            k: float(np.mean([m[k] for m in averaged]))
            for k in ("cn_beta", "cl_beta", "cy_beta")
        }
        entry |= {
            # the verdict the declared floor is a stand-in for
            "directionally_stable": bool(entry["cn_beta"] > 0),
            "roll_stable": bool(entry["cl_beta"] < 0),
            "meshes_in_consensus": [tuple(m["mesh"]) for m in agree],
            "meshes_averaged": [tuple(m["mesh"]) for m in averaged],
            "meshes_dropped_unphysical": [
                tuple(m["mesh"]) for m in per_mesh if not m["physical"]
            ],
            "betas_deg": [float(b) for b in betas],
            "alpha_deg": float(alpha),
            "per_mesh": per_mesh,
            "reliable": not reasons,
        }
        if reasons:
            entry["unreliable_reason"] = "; ".join(reasons)
        out[label] = entry
    return out


# --- the pitching moment, which nothing else in this app looks at twice ------
#
# Drag has two cross-checks (`mesh_convergence_check`, `vlm_induced_check`) and
# the lateral derivatives now have one. Cm — and therefore the static margin —
# had NONE, which is backwards: it is the quantity this project already knows is
# its weakest, and the only one that decides whether the aeroplane is flyable.
#
# The 2026-08-05 champions report `static_margin = 0.0646` against a required
# window of [0.08, 0.15], with the local dCm/dCL running -0.0114 → +0.1805 over
# four degrees. The reported margin is a least-squares slope through points
# whose slope changes SIGN. Two very different things produce that, and no
# number from LiftingLine can separate them:
#
#   (a) Cm(alpha) really is that nonlinear on this airframe, or
#   (b) LiftingLine's Cm is noisy at 4 panels per section.
#
# (b) is not hypothetical. FINDINGS §18 is a 4-panel artefact that produced a
# winglet contributing -0.93 N and an L/D of 889. So this asks an independent
# METHOD — the VLM, which shares the library but not the discretization or the
# solution scheme — the same question over the same alpha window, and reports
# whether it sees the sign flip too.
#
# What it is NOT: a verdict. The VLM here is inviscid, so its Cm omits the
# viscous contribution LiftingLine gets from NeuralFoil, and the two will not
# agree in absolute value. The comparable quantity is the SHAPE — whether the
# local slope changes sign inside the window — which is what `sign_consistent`
# reports on each side.


def _vlm_pitch(plane, V: float, alphas, mesh, xyz_ref, atmosphere) -> list[dict]:
    """Inviscid CL/Cm at each alpha, on one mesh."""
    spanwise, chordwise = mesh
    out = []
    for a in alphas:
        r = asb.VortexLatticeMethod(
            airplane=plane,
            op_point=asb.OperatingPoint(atmosphere=atmosphere.asb(), velocity=V, alpha=float(a)),
            xyz_ref=xyz_ref,
            spanwise_resolution=spanwise,
            spanwise_spacing_function=np.linspace,
            chordwise_resolution=chordwise,
        ).run()
        out.append({"CL": float(r["CL"]), "Cm": float(r["Cm"])})
    return out


def vlm_static_margin_check(
    planes: dict, V: float, alpha_trim: float, x_cg: float, c_ref: float,
    bodies: list[dict] | None = None, meshes=VLM_MESHES, *, z_cg=0.0,
    atmosphere: Atmosphere = STANDARD_ATMOSPHERE,
) -> dict:
    """Second opinion on SM = -dCm/dCL, by an independent method.

    Samples the SAME window the in-loop estimator uses (`SM_ALPHA_OFFSETS`,
    plus `SM_DIAGNOSTIC_OFFSETS` for the nonlinearity diagnostic) and runs it
    through the SAME estimator (`static_margin_from_polar`, including the Munk
    fuselage term when `bodies` is given), so the only difference between this
    number and LiftingLine's is the aerodynamic method.

    Reports `sign_consistent`: False when a local dCm/dCL goes negative inside a
    positive reported margin — the exact pathology `solve.sm_sign_flip` finds on
    the LL side. Agreement between the two is evidence the nonlinearity is the
    AIRFRAME's; disagreement points at the discretization.

    Same ensemble/majority guard as the other VLM checks, admitting a mesh only
    if CL is sane and RISES with alpha. A lifting surface whose lift falls with
    incidence has not solved.
    """
    offsets = sorted(SM_ALPHA_OFFSETS + SM_DIAGNOSTIC_OFFSETS)
    alphas = [alpha_trim + d for d in offsets]
    out = {}
    for label, plane in planes.items():
        per_mesh = []
        for mesh in meshes:
            rows = _vlm_pitch(plane, V, alphas, mesh, moment_reference(x_cg, z_cg), atmosphere)
            cls = {d: rows[i]["CL"] for i, d in enumerate(offsets)}
            cms = {d: rows[i]["Cm"] for i, d in enumerate(offsets)}
            sm = float(static_margin_from_polar(
                [cls[d] for d in SM_ALPHA_OFFSETS],
                [cms[d] for d in SM_ALPHA_OFFSETS],
                list(SM_ALPHA_OFFSETS), bodies,
                float(plane.s_ref), c_ref,
            ))
            local = [
                {"alpha": float(alphas[i]),
                 "sm_local": -float((cms[offsets[i + 1]] - cms[offsets[i]])
                                    / (cls[offsets[i + 1]] - cls[offsets[i]]))}
                for i in range(len(offsets) - 1)
                # a zero CL step would divide by zero; that mesh is caught by
                # the monotonicity guard below rather than crashing here
                if cls[offsets[i + 1]] != cls[offsets[i]]
            ]
            lifts = [r["CL"] for r in rows]
            per_mesh.append({
                "mesh": list(mesh), "static_margin": sm,
                "sm_local_slopes": local,
                "sign_consistent": bool(
                    sm <= 0 or all(p["sm_local"] >= 0 for p in local)
                ),
                "physical": bool(
                    lifts == sorted(lifts)
                    and len(set(lifts)) == len(lifts)
                    and all(abs(c) < LAT_CL_SANE_MAX for c in lifts)
                ),
                "cl": lifts, "cm": [r["Cm"] for r in rows],
            })

        usable = [m for m in per_mesh if m["physical"]]
        agree = []
        if usable:
            median = float(np.median([m["static_margin"] for m in usable]))
            agree = [m for m in usable
                     if abs(m["static_margin"] - median) <= VLM_MESH_TOL * abs(median)]
        reasons = []
        averaged = agree
        if len(agree) < VLM_MIN_CONSENSUS:
            reasons.append(
                f"fewer than {VLM_MIN_CONSENSUS} of {len(per_mesh)} meshes agree on "
                "static_margin: " + ", ".join(
                    f"{m['static_margin']:+.4g} at {tuple(m['mesh'])}"
                    f"{'' if m['physical'] else ' (unphysical)'}" for m in per_mesh
                )
            )
            averaged = usable or per_mesh

        sm = float(np.mean([m["static_margin"] for m in averaged]))
        entry = {
            "static_margin": sm,
            "x_np_m": x_cg + sm * c_ref,
            # the SHAPE question, which is the comparable one across methods
            "sign_consistent": bool(all(m["sign_consistent"] for m in averaged)),
            "sm_local_slopes": averaged[0]["sm_local_slopes"] if averaged else [],
            "alpha_window_deg": [float(alpha_trim + d) for d in SM_ALPHA_OFFSETS],
            "meshes_in_consensus": [tuple(m["mesh"]) for m in agree],
            "meshes_averaged": [tuple(m["mesh"]) for m in averaged],
            "meshes_dropped_unphysical": [
                tuple(m["mesh"]) for m in per_mesh if not m["physical"]
            ],
            "per_mesh": per_mesh,
            "reliable": not reasons,
        }
        if reasons:
            entry["unreliable_reason"] = "; ".join(reasons)
        out[label] = entry
    return out


# Schrenk, the washout increment, and the 0.95 factor remain in the
# retired optimizer and its diagnostic. The MVP scales lifting-line loads
# with aircraft CL and checks local, unscaled NeuralFoil limits.

A2D_PER_RAD = 5.7
SECTION_FACTOR = 0.95  # Retired optimizer and labelled Schrenk cross-check.
MVP_SECTION_FACTOR = 1.0  # The maximum-lift model band is applied around this value.
MVP_LL_RELIABLE_CL = 0.85  # Design-record comparison in MVP_1_AERO.md.
_STALL_LOAD_ALPHA_SAMPLES = (0., 4.)


def clmax_log_fit(airfoil, re_lo=6e4, re_hi=3e5, n=5) -> tuple[float, float]:
    """Numeric precompute: cl_max(Re) ~ A + B*ln(Re) over the class's Re range."""
    res = np.geomspace(re_lo, re_hi, n)
    clm = []
    for re in res:
        aero = airfoil.get_aero_from_neuralfoil(
            alpha=np.arange(0, 16.0, 0.25), Re=re, model_size=NEURALFOIL_MODEL_SIZE
        )
        clm.append(float(np.max(aero["CL"])))
    B, A = np.polyfit(np.log(res), clm, 1)
    return float(A), float(B)


def wing_stations(wing) -> list[dict]:
    """Analysis stations from a Wing's xsec breakpoints + panel midpoints.

    Pure attribute arithmetic — works with floats or Opti symbolics, any
    architecture built from xsecs. Root station excluded (never critical)."""
    xs = wing.xsecs
    st = []
    for i in range(len(xs) - 1):
        y0, y1 = xs[i].xyz_le[1], xs[i + 1].xyz_le[1]
        c0, c1 = xs[i].chord, xs[i + 1].chord
        t0, t1 = xs[i].twist, xs[i + 1].twist
        st.append({"y": (y0 + y1) / 2, "c": (c0 + c1) / 2, "twist": (t0 + t1) / 2})
        st.append({"y": y1, "c": c1, "twist": t1})
    return st


def critical_section_ratios(
    stations, S, b, CL, V, clmax_ab, rho=None, mu=None, *,
    atmosphere: Atmosphere = STANDARD_ATMOSPHERE,
):
    """cl_local/cl_max_local per station at (CL, V). Symbolic-safe.

    Schrenk: c_S = (c + c_ell)/2; cl = CL*c_S/c + a_2d*(twist - twist_bar) with
    the loading-weighted mean twist. sqrt is regularized at the tip."""
    rho = atmosphere.rho if rho is None else rho
    mu = atmosphere.mu if mu is None else mu
    A, B = clmax_ab
    c_s = []
    for st in stations:
        eta = 2 * st["y"] / b
        c_ell = (4 * S / (np.pi * b)) * (1 - eta**2 + 1e-4) ** 0.5
        c_s.append((st["c"] + c_ell) / 2)
    w_sum = sum(c_s)
    t_bar = sum(c_s[i] * stations[i]["twist"] for i in range(len(stations))) / w_sum
    out = []
    for i, st in enumerate(stations):
        cl = CL * c_s[i] / st["c"] + A2D_PER_RAD * (st["twist"] - t_bar) * np.pi / 180
        re = rho * V * st["c"] / mu
        clmax = SECTION_FACTOR * (A + B * np.log(re))
        out.append(cl / clmax)
    return out


def smooth_max(vals, sharpness=20.0):
    """Log-sum-exp upper bound on max(vals); symbolic-safe, differentiable."""
    return np.log(sum(np.exp(sharpness * v) for v in vals)) / sharpness


def critical_stall_speed(
    airplane, weight_n, clmax_ab=None, rho=None, *,
    atmosphere: Atmosphere = STANDARD_ATMOSPHERE, section_factor=MVP_SECTION_FACTOR,
    spanwise_resolution=None, control_deflections=None,
) -> dict:
    """Find the aircraft CL at which a main-wing strip first reaches cl_max.

    The first surface is the primary wing. The method scales the attached-flow
    loading from the trim mesh
    with the controls held at the supplied deflections in degrees. The
    aircraft reference area defines CL. Each strip uses its own airfoil,
    controls and chord-normal Reynolds number. A supplied log fit selects
    the retired optimizer's shared-airfoil Schrenk calculation.
    """
    if clmax_ab is None:
        return _lifting_line_stall_speed(
            airplane, weight_n, atmosphere.with_density(rho), section_factor,
            spanwise_resolution, control_deflections,
        )
    rho = atmosphere.rho if rho is None else rho
    wing = airplane.wings[0]
    stations = wing_stations(wing)
    S, b = float(wing.area()), float(wing.span())

    def worst(V):
        CL = weight_n / (0.5 * rho * V**2 * S)
        r = critical_section_ratios(stations, S, b, CL, V, clmax_ab, rho, atmosphere=atmosphere)
        return max(float(x) for x in r)

    lo, hi = 5.0, 20.0
    for _ in range(40):
        mid = (lo + hi) / 2
        if worst(mid) > 1:
            lo = mid
        else:
            hi = mid
    v_stall = (lo + hi) / 2
    CL = weight_n / (0.5 * rho * v_stall**2 * S)
    ratios = [float(x) for x in critical_section_ratios(stations, S, b, CL, v_stall, clmax_ab, rho, atmosphere=atmosphere)]
    return {
        "v_stall_ms": v_stall,
        "stations_y": [float(s["y"]) for s in stations],
        "ratios_at_stall": ratios,
        "critical_y": float(stations[int(np.argmax(ratios))]["y"]),
        "clmax_ab": clmax_ab,
    }


class _StallSectionPolars:
    """Batch the AeroSandbox polar, including heterogeneous strip airfoils."""

    def __init__(self, foils, controls, normalized):
        self.groups, self.fallback = {}, []
        for index, (foil, surfaces) in enumerate(zip(foils, controls, strict=True)):
            if type(foil) not in (asb.Airfoil, _RuntimeAirfoil):
                # Preserve any custom polar method verbatim.
                self.fallback.append((index, foil, surfaces))
                continue
            coordinates = np.asarray(foil.coordinates)
            geometry = (coordinates.shape, coordinates.dtype.str, coordinates.tobytes())
            if geometry not in normalized:
                definition = foil.normalize(return_dict=True)
                kulfan = definition["airfoil"].to_kulfan_airfoil(
                    n_weights_per_side=8, normalize_coordinates=False,
                )
                coefficients = np.r_[kulfan.lower_weights, kulfan.upper_weights,
                                     kulfan.leading_edge_weight, kulfan.TE_thickness]
                normalized[geometry] = (coefficients, definition["rotation_angle"],
                                        definition["scale_factor"], kulfan.max_thickness())
            surfaces = [surface for surface in surfaces if surface.deflection != 0.]
            key = tuple((surface.hinge_point, surface.deflection) for surface in surfaces)
            if key not in self.groups:
                self.groups[key] = ([], [], surfaces)
            self.groups[key][0].append(index)
            self.groups[key][1].append(normalized[geometry])
        self.count = len(foils)

    def lift(self, angles, reynolds, mach):
        common_angles = angles.ndim == 1
        angles = np.broadcast_to(angles, (self.count, angles.shape[-1]))
        result = np.empty(angles.shape)
        width = angles.shape[1]
        # Keep NeuralFoil's hidden-layer and polar output arrays small enough
        # to reuse CPU cache across a batch, even with several active cases.
        batch_size = max(1, 2048 // width)
        for index, foil, surfaces in self.fallback:
            result[index] = foil.get_aero_from_neuralfoil(
                alpha=angles[index], Re=reynolds[index], mach=mach[index], control_surfaces=surfaces,
                model_size=NEURALFOIL_MODEL_SIZE,
            )["CL"]
        for indices, geometry, surfaces in self.groups.values():
            weights, rotation, scale, thickness = map(np.asarray, zip(*geometry, strict=True))
            requests = np.column_stack([weights, rotation, scale, thickness, reynolds[indices], mach[indices]])
            if not common_angles:
                requests = np.column_stack([requests, angles[indices]])
            _, unique, inverse = np.unique(requests, axis=0, return_index=True, return_inverse=True)
            coefficients = np.empty((len(unique), width))
            for offset in range(0, len(unique), batch_size):
                take = unique[offset:offset + batch_size]
                rows = np.asarray(indices)[take]
                parameters = np.repeat(weights[take].T, width, axis=1)
                # NeuralFoil accepts one set of Kulfan weights per input.
                # ASB's polar corrections also vectorize with Mach, alpha and
                # the precomputed thickness. The origin correction only affects CM.
                foil = asb.KulfanAirfoil(lower_weights=parameters[:8], upper_weights=parameters[8:16],
                                        leading_edge_weight=parameters[16], TE_thickness=parameters[17])
                foil.max_thickness = lambda: np.repeat(thickness[take], width)
                polar = foil.get_aero_from_neuralfoil(
                    alpha=(angles[rows] + rotation[take, None]).ravel(),
                    Re=np.repeat(reynolds[rows] / scale[take], width),
                    mach=np.repeat(mach[rows], width), control_surfaces=surfaces,
                    model_size=NEURALFOIL_MODEL_SIZE,
                )
                coefficients[offset:offset + len(take)] = np.asarray(polar["CL"]).reshape(len(take), width)
            result[indices] = coefficients[inverse]
        return result


def _lifting_line_section_load(airplane, speed, atmosphere, spanwise_resolution, normalized=None):
    """Fit local cl = basic + additional * aircraft CL on the trim mesh."""
    mesh = [
        _lifting_line_model(
            airplane, speed, alpha, atmosphere=atmosphere, spanwise_resolution=spanwise_resolution,
        )
        for alpha in _STALL_LOAD_ALPHA_SAMPLES
    ]
    aircraft_cl = [float(lattice.run()["CL"]) for lattice in mesh]
    if not np.isfinite(aircraft_cl).all() or aircraft_cl[1] - aircraft_cl[0] <= 1e-6:
        raise ValueError("The attached-flow lifting-line samples have no positive aircraft lift slope")

    # The candidate adapter puts the declared primary wing first, as does
    # the legacy aircraft geometry convention. Other surfaces still contribute
    # to aircraft CL and the induced flow over these panels.
    main_wing = airplane.wings[0]
    count = (len(main_wing.xsecs) - 1) * mesh[0].spanwise_resolution
    main_panels = slice(0, count * (2 if main_wing.symmetric else 1))

    # The installed solver samples the section polar at geometric incidence.
    # A positive aircraft lift slope can hide a locally separated, twisted
    # or deflected strip. Check both unit-load solves against each local polar.
    probe = np.arange(-25., 26.)
    normalized = {} if normalized is None else normalized
    for lattice in mesh:
        direction = lattice.steady_freestream_direction
        incidence = np.degrees(np.arcsin(np.clip(lattice.normal_directions @ direction, -1., 1.)))
        projection = -lattice.local_forward_direction @ direction
        reynolds = atmosphere.reynolds(speed, lattice.chords * projection)
        mach = lattice.op_point.mach() * projection
        angles = np.column_stack([np.broadcast_to(probe, (len(incidence), len(probe))),
                                  incidence[:, None] + [-1., 0., 1.]])
        with stage("attached_flow_polars"):
            cl = _StallSectionPolars(lattice.airfoils, lattice.control_surfaces, normalized).lift(
                angles, reynolds, mach,
            )
        polar = cl[:, :len(probe)]
        attached = (np.isfinite(cl).all(axis=1) & (np.diff(cl[:, -3:], axis=1) > 0).all(axis=1)
                    & (probe[polar.argmin(axis=1)] + 1 < incidence)
                    & (incidence < probe[polar.argmax(axis=1)] - 1))
        if not attached.all():
            index = np.flatnonzero(~attached)[0]
            raise ValueError(f"Panel {index} at {incidence[index]:.2f}° is outside the attached-flow "
                             "range for the linear loading samples")

    def panel_load(lattice):
        # Invert the Kutta–Joukowski normalization used in the circulation
        # solve. Wing-axis lift divided by freestream q would instead include
        # dihedral projection and would not match the section polar.
        freestream = lattice.steady_freestream_velocity
        normal_speed = -lattice.local_forward_direction[main_panels] @ freestream
        cross_speed = np.linalg.norm(np.cross(freestream, lattice.vortex_bound_leg[main_panels]), axis=1)
        gamma = np.ravel(lattice.vortex_strengths)[main_panels]
        if np.any(normal_speed <= 0):
            raise ValueError("A main-wing panel has no forward chord-normal airflow")
        return 2 * cross_speed * gamma / (normal_speed**2 * lattice.areas[main_panels])

    sample_lo, sample_hi = [panel_load(lattice) for lattice in mesh]
    additional = (sample_hi - sample_lo) / (aircraft_cl[1] - aircraft_cl[0])
    basic = sample_lo - additional * aircraft_cl[0]
    if not np.isfinite([basic, additional]).all() or not np.any(additional > 0):
        raise ValueError("The attached-flow lifting-line samples yield no usable wing section load")

    return main_wing, mesh[0], main_panels, basic, additional, aircraft_cl


def _lifting_line_stall_speed(
    airplane, weight_n, atmosphere, section_factor, spanwise_resolution, control_deflections,
):
    area = float(airplane.s_ref)
    for name, value in (("Aircraft reference area", area), ("Weight", weight_n),
                        ("Section lift multiplier", section_factor)):
        if not np.isfinite(value) or value <= 0:
            raise ValueError(f"{name} must be finite and positive")
    deflections = dict(control_deflections or {})
    for name, deflection in deflections.items():
        validate_control_surface(airplane, name)
        if not np.isfinite(deflection):
            raise ValueError(f"Control deflection {name!r} must be finite")
    if deflections:
        airplane = airplane.with_control_deflections(deflections)

    speed_at_unit_cl = np.sqrt(2 * weight_n / (atmosphere.rho * area))
    sample_speed = 1.25 * speed_at_unit_cl
    normalized = {}
    with stage("section_load", speed_ms=float(sample_speed), strips=spanwise_resolution):
        wing, lattice, panels, basic, additional, aircraft_cl = _lifting_line_section_load(
            airplane, sample_speed, atmosphere, spanwise_resolution, normalized,
        )
    locations = (lattice.front_left_vertices[panels] + lattice.front_right_vertices[panels]) / 2
    # Hold the chord-normal projection of the first attached sample while
    # varying speed, local Reynolds number and Mach for the section polars.
    chord_normal_fraction = -lattice.local_forward_direction[panels] @ lattice.steady_freestream_direction
    chord_normal_chords = lattice.chords[panels] * chord_normal_fraction
    foils = lattice.airfoils[panels]
    controls = lattice.control_surfaces[panels]
    polars = _StallSectionPolars(foils, controls, normalized)
    alphas = np.arange(-20., 24.01, .25)
    sound_speed = float(atmosphere.asb().speed_of_sound())

    @cache
    def conditions(speed):
        cl = (speed_at_unit_cl / speed)**2
        local_cl = basic + additional * cl
        reynolds = atmosphere.reynolds(speed, chord_normal_chords)
        mach = speed / sound_speed * chord_normal_fraction
        with stage("section_stall_polars"):
            limits = polars.lift(alphas, reynolds, mach).max(axis=1)
        if not np.isfinite(limits).all() or np.any(limits <= 0):
            raise ValueError("A wing section has no finite positive NeuralFoil lift limit")
        return cl, local_cl, reynolds, limits, local_cl / (section_factor * limits)

    def excess(speed):
        return float(np.max(conditions(speed)[-1])) - 1

    v_stall = brentq(excess, .3 * speed_at_unit_cl, 3. * speed_at_unit_cl, xtol=1e-5)
    cl, local_cl, reynolds, limits, ratios = conditions(v_stall)
    # Mirrored strips can tie. Prefer the first station and avoid changing
    # the reported side as the solver's last few digits change.
    index = int(np.flatnonzero(ratios >= np.max(ratios) - 1e-10)[0])
    location = locations[index]
    return {
        "v_stall_ms": float(v_stall),
        "stations_y": locations[:, 1].tolist(),
        "ratios_at_stall": ratios.tolist(),
        "stations_cl_basic": basic.tolist(),
        "stations_cl_additional": additional.tolist(),
        "stations_cl_at_stall": local_cl.tolist(),
        "stations_cl_max": (section_factor * limits).tolist(),
        "stations_re": reynolds.tolist(),
        "critical_y": float(location[1]),
        "critical_station": {
            "surface": wing.name, "index": index, "xyz_m": location.tolist(),
            "airfoil": foils[index].name, "re": float(reynolds[index]),
            "chord_normal_chord_m": float(chord_normal_chords[index]),
        },
        "re": float(reynolds[index]),
        "cl_max_2d": float(limits[index]),
        "cl_at_first_section_stall": float(cl),
        "s_ref_m2": area,
        "section_factor": float(section_factor),
        "control_deflections_deg": deflections,
        "spanwise_resolution": lattice.spanwise_resolution,
        "linear_load_sample_alpha_deg": list(_STALL_LOAD_ALPHA_SAMPLES),
        "linear_load_sample_cl": aircraft_cl,
        "linear_load_sample_speed_ms": float(sample_speed),
        "method": "lifting_line_critical_section",
        "first_section_validated": True,
        "neuralfoil_model_size": NEURALFOIL_MODEL_SIZE,
    }


def schrenk_stall_speed(
    airplane, weight_n, rho=None, *, atmosphere=STANDARD_ATMOSPHERE, section_factor=SECTION_FACTOR,
):
    """Return the labelled Schrenk cross-check with its historical knockdown."""
    rho = atmosphere.rho if rho is None else rho
    # Schrenk's procedure applies to the main lifting wing. Use the projected
    # span and projected area for the ellipse, with signed spanwise position
    # relative to the projected wing's center.
    wing = max(airplane.wings, key=lambda surface: float(surface.area("xy")))
    xsecs = wing.xsecs
    stations = [(np.asarray(xsecs[0].xyz_le), xsecs[0].chord, xsecs[0].twist, xsecs[0].airfoil)]
    for a, b in zip(xsecs, xsecs[1:]):
        stations.extend([
            ((np.asarray(a.xyz_le) + b.xyz_le) / 2, (a.chord + b.chord) / 2,
             (a.twist + b.twist) / 2, _section_airfoil(a.airfoil, b.airfoil)),
            (np.asarray(b.xyz_le), b.chord, b.twist, b.airfoil),
        ])

    ys = np.asarray([location[1] for location, _, _, _ in stations])
    root_y, tip_y = ys[0], ys[-1]
    span = float(wing.span(type="y"))
    center = root_y if wing.symmetric else (root_y + tip_y) / 2
    area = float(wing.area("xy"))
    chords = np.asarray([c for _, c, _, _ in stations])
    twists = np.asarray([twist for _, _, twist, _ in stations])
    eta = 2 * (ys - center) / span
    elliptical = 4 * area / (np.pi * span) * np.sqrt(np.maximum(0, 1 - eta**2))
    loading = (chords + elliptical) / 2
    mean_twist = np.average(twists, weights=loading)
    cl_twist = A2D_PER_RAD * np.radians(twists - mean_twist)
    alphas = np.arange(0, 16.0, 0.25)
    sound_speed = float(atmosphere.asb().speed_of_sound())

    def conditions(V):
        wing_cl = 2 * weight_n / (rho * V**2 * area)
        local_cl = wing_cl * loading / chords + cl_twist
        reynolds = rho * V * chords / atmosphere.mu
        limits = np.array([
            np.max(af.get_aero_from_neuralfoil(
                alpha=alphas, Re=re, mach=V / sound_speed, model_size=NEURALFOIL_MODEL_SIZE,
            )["CL"])
            for (_, _, _, af), re in zip(stations, reynolds)
        ])
        return local_cl / (section_factor * limits), reynolds, limits, local_cl

    def excess(V):
        return float(np.max(conditions(V)[0])) - 1

    # Center the bracket at the unit-CL speed, so fixed absolute endpoints
    # cannot silently clip the answer for a lighter or heavier candidate.
    speed_at_unit_cl = np.sqrt(2 * weight_n / (rho * area))
    v_stall = brentq(excess, 0.3 * speed_at_unit_cl, 3.0 * speed_at_unit_cl, xtol=1e-4)
    ratios, reynolds, limits, local_cl = conditions(v_stall)
    i = int(np.argmax(ratios))
    location, _, _, af = stations[i]
    return {
        "v_stall_ms": float(v_stall),
        "stations_y": ys.tolist(), "ratios_at_stall": ratios.tolist(),
        "stations_cl_at_stall": local_cl.tolist(),
        "stations_cl_max": (section_factor * limits).tolist(),
        "critical_y": float(location[1]),
        "critical_station": {
            "surface": wing.name, "index": i, "xyz_m": location.tolist(),
            "airfoil": af.name, "re": float(reynolds[i]),
        },
        "re": float(reynolds[i]), "cl_max_2d": float(limits[i]),
        "cl_at_first_section_stall": float(2 * weight_n / (rho * v_stall**2 * area)),
        "method": "schrenk_neuralfoil_estimate",
        "first_section_validated": False,
        "neuralfoil_model_size": NEURALFOIL_MODEL_SIZE,
    }
