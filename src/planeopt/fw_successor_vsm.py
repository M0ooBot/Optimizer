"""Direct native Vortex Step Method sweep for the successor development request."""

import hashlib
from importlib.metadata import version
from math import isfinite
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import numpy as np

from .fw_successor_native import NativeCutoff
from .fw_successor_vsm_events import CONFIDENCE, qualify_events, section_peak
from .fw_successor_vsm_polar import ANGLE_DEG, ANGLE_RAD, HALF_PANELS, REYNOLDS, BareWing, PolarTable
from .fw_successor_vsm_work import ACTIVE_VSM_WORK, VSMDispatch, VSMWork

ANGLES_DEG = ACTIVE_VSM_WORK.angles_deg
REFINEMENT_LIMIT = ACTIVE_VSM_WORK.refinements
VSM_COMMIT = "a2a91cb02c05cef4c0201dfe2a666eba8e941f0f"
VSM_SOURCE = "4f5203a6d8474d185fffd950db5a25fcb2e95caf696318142b2b8e937e6b441a"
REFRESH_LIMIT = ACTIVE_VSM_WORK.native_per_angle
RE_TOLERANCE = .002
CLOSURE_TOLERANCE = .001


def _check_cutoff(cutoff):
    if cutoff is not None and perf_counter() >= cutoff:
        raise NativeCutoff("Low-speed VSM work cutoff expired")


def _solver_identity():
    import VSM

    root = Path(VSM.__file__).parent
    if not (root / "core" / "Solver.py").is_file():
        raise ImportError("Pinned Vortex Step Method source is missing")
    manifest = b"".join(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  ./{path.relative_to(root).as_posix()}\n".encode()
        for path in sorted(root.rglob("*.py"), key=lambda path: path.relative_to(root).as_posix())
    )
    digest = hashlib.sha256(manifest).hexdigest()
    if digest != VSM_SOURCE:
        raise RuntimeError(f"Vortex Step Method source does not match required commit {VSM_COMMIT}: {digest}")
    return dict(method="nonlinear Vortex Step Method", upstream_commit=VSM_COMMIT, source_sha256=digest,
                packages={name: version(name) for name in ("VSM", "aerosandbox", "neuralfoil", "numpy", "scipy",
                                                            "numba", "llvmlite", "pandas", "PyYAML")})


class _NativeSweep:
    def __init__(self, wing, table, cutoff):
        from VSM.core.BodyAerodynamics import BodyAerodynamics
        from VSM.core.Solver import Solver
        from VSM.core.WingGeometry import Wing

        self.wing, self.table, self.cutoff = wing, table, cutoff
        mesh = Wing(n_panels=2 * HALF_PANELS, spanwise_panel_distribution="unchanged", preserve_section_order=True)
        placeholder = np.column_stack([ANGLE_RAD, 2 * np.pi * ANGLE_RAD,
                                       np.full_like(ANGLE_RAD, .01), np.zeros_like(ANGLE_RAD)])
        for le, te in zip(wing.leading, wing.trailing, strict=True):
            mesh.add_section(le, te, placeholder)
        self.body = BodyAerodynamics([mesh], leg_direction="rib")
        self.solver = Solver(reference_point=wing.reference, rho=wing.rho, mu=wing.mu, gamma_loop_type="base",
                             max_iterations=2000, allowed_error=1e-7, is_with_artificial_viscosity=False,
                             gamma_initial_distribution_type="zero")
        self.edges = np.array([[p.bound_point_1, p.bound_point_2] for p in self.body.panels])
        self.centers = np.array([p.aerodynamic_center for p in self.body.panels])
        self.y = self.edges[:, :, 1].mean(axis=1)
        self.station = np.abs(self.y - wing.origin_y)
        self.chord = np.array([p.chord for p in self.body.panels])
        self.tangent = np.array([p.z_airf for p in self.body.panels])
        self.area = np.array([p.width * p.chord for p in self.body.panels])

    def _lookup(self, re):
        return self.table(self.station[:, None], np.clip(re, *REYNOLDS[[0, -1]])[:, None], ANGLE_RAD)

    def evaluate(self, row, seed, *, dispatch=None):
        if dispatch is None:
            dispatch = VSMDispatch(VSMWork((row["alpha_deg"],), 0, REFRESH_LIMIT,
                                           ACTIVE_VSM_WORK.retries_per_angle))
            dispatch.begin_angle(row["alpha_deg"])
        start = perf_counter()
        angle = np.deg2rad(row["alpha_deg"])
        drag_dir = np.array([np.cos(angle), 0., np.sin(angle)])
        lift_dir = np.array([-np.sin(angle), 0., np.cos(angle)])
        wing = self.wing
        self.body.va = wing.speed * drag_dir
        re = np.linalg.norm(np.cross(self.body.va, self.tangent), axis=1) * self.chord * wing.rho / wing.mu
        clamped = np.zeros(len(self.y), dtype=bool)
        angle_outside = np.zeros(len(self.y), dtype=bool)
        audit = dict(native_calls=0, retries=0, reynolds_updates=0,
                     matrix_builds=0, picard_loops=0, picard_updates=0, trial_angle_queries=0,
                     trial_angle_clips=0, re_refresh_row_clips=0, min_trial_alpha_deg=None, max_trial_alpha_deg=None)
        row["native_work"] = audit
        compute = self.solver.compute_aerodynamic_quantities
        loop = self.solver.gamma_loop

        def observe(gamma):
            alpha, velocity, cl = compute(gamma)
            audit["picard_updates"] += 1
            audit["trial_angle_queries"] += len(alpha)
            outside = (alpha < ANGLE_RAD[0]) | (alpha > ANGLE_RAD[-1]) | ~np.isfinite(alpha)
            angle_outside[:] |= outside
            audit["trial_angle_clips"] += int(outside.sum())
            finite = alpha[np.isfinite(alpha)]
            if finite.size:
                lo, hi = np.rad2deg([finite.min(), finite.max()]).tolist()
                audit["min_trial_alpha_deg"] = min(lo, audit.get("min_trial_alpha_deg") if audit["min_trial_alpha_deg"] is not None else lo)
                audit["max_trial_alpha_deg"] = max(hi, audit.get("max_trial_alpha_deg") if audit["max_trial_alpha_deg"] is not None else hi)
            return alpha, velocity, cl

        def observe_loop(*args, **kwargs):
            audit["picard_loops"] += 1
            with patch.object(self.solver, "compute_aerodynamic_quantities", observe):
                return loop(*args, **kwargs)

        def solve(gamma, *, retry=False):
            _check_cutoff(self.cutoff)
            dispatch.invoke(retry=retry)
            audit["native_calls"] += 1
            audit["retries"] += int(retry)
            audit["matrix_builds"] += 1
            with patch.object(self.solver, "gamma_loop", observe_loop):
                return self.solver.solve(self.body, gamma_distribution=gamma)

        gamma = seed
        while dispatch.available():
            _check_cutoff(self.cutoff)
            if not np.isfinite(re).all() or np.any(re <= 0):
                raise ArithmeticError("VSM returned invalid Reynolds number")
            outside = (re < REYNOLDS[0]) | (re > REYNOLDS[-1])
            clamped |= outside
            audit["re_refresh_row_clips"] += int(outside.sum())
            table_re = re
            tables = self._lookup(table_re)
            for panel, values in zip(self.body.panels, tables, strict=True):
                panel._panel_polar_data = np.column_stack((ANGLE_RAD, values[:, :3]))
            if audit["native_calls"]:
                audit["reynolds_updates"] += 1
            try:
                result = solve(gamma)
            except (ArithmeticError, np.linalg.LinAlgError):
                if not dispatch.available(retry=True):
                    raise
                result = solve(None, retry=True)
            gamma = np.asarray(result["gamma_distribution"])
            effective, speed, cl = compute(gamma)
            next_re = speed * self.chord * wing.rho / wing.mu
            residual = float(np.max(np.abs(next_re / re - 1.)))
            if residual < RE_TOLERANCE or not result["gamma_converged"]:
                break
            re = next_re
        _check_cutoff(self.cutoff)
        if not all(np.isfinite(values).all() for values in (effective, speed, cl, gamma, next_re, residual)):
            raise ArithmeticError("VSM returned nonfinite circulation or section state")
        row.update(re_relative_error=residual, gamma_converged=bool(result["gamma_converged"]),
                   gamma_relative_residual=float(np.max(np.abs(gamma - .5 * speed * self.chord * cl)) /
                                                 max(np.max(np.abs(gamma)), 1e-9)))
        self._evidence(row, result, drag_dir, lift_dir, effective, next_re, cl, gamma, table_re, clamped, angle_outside)
        row["wall_seconds"] = perf_counter() - start
        return gamma if row["numerical_status"] == "converged" else None

    def _evidence(self, row, result, drag_dir, lift_dir, effective, re, cl, gamma, table_re, re_clips, angle_clips):
        wing = self.wing
        force = np.asarray(result["F_distribution"])
        moment = np.asarray(result["M_distribution"])
        totals_f = np.array([result[name] for name in ("Fx", "Fy", "Fz")])
        totals_m = np.array([result[name] for name in ("Mx", "My", "Mz")])
        lift = float(result["lift"])
        drag = float(result["drag"])
        trefftz = float(result["drag_induced_trefftz"])
        quarter = np.asarray(result["alpha_at_ac"]).ravel()
        area = float(result["projected_area"])
        if not all(np.isfinite(v).all() for v in (force, moment, totals_f, totals_m, lift, drag, trefftz, quarter, area)):
            raise ArithmeticError("VSM returned nonfinite forces, moments or axes")
        force_err = np.r_[force.sum(axis=0) - totals_f, totals_f @ lift_dir - lift, totals_f @ drag_dir - drag]
        moment_err = moment.sum(axis=0) - totals_m
        numerical_status = "converged"
        if not row["gamma_converged"]:
            numerical_status = "gamma_not_converged"
        elif row["re_relative_error"] >= RE_TOLERANCE:
            numerical_status = "reynolds_not_converged"
        elif max(abs(force_err)) > CLOSURE_TOLERANCE or max(abs(moment_err)) > CLOSURE_TOLERANCE:
            numerical_status = "strip_closure_failed"
        lookup_ok = ((re >= REYNOLDS[0]) & (re <= REYNOLDS[-1]) & (effective >= ANGLE_RAD[0])
                     & (effective <= ANGLE_RAD[-1]))
        aero = self.table(self.station, np.clip(re, *REYNOLDS[[0, -1]]),
                          np.clip(effective, *ANGLE_RAD[[0, -1]]))
        supported = lookup_ok & (aero[:, 3] >= CONFIDENCE) & ~re_clips & ~angle_clips
        curves = self._lookup(re)
        strips = []
        span_lift = force @ lift_dir
        span_drag = force @ drag_dir
        for i in range(len(self.y)):
            peak, reason = (section_peak(curves[i, :, 0], curves[i, :, 3], ANGLE_DEG, np.rad2deg(effective[i]))
                            if supported[i] else (None, "unsupported_operating_point"))
            section_angle = float(np.rad2deg(effective[i]))
            strips.append(dict(strip_id=i, y_m=float(self.y[i]), edge_xyz_m=self.edges[i].tolist(),
                               quarter_chord_xyz_m=self.centers[i].tolist(), area_m2=float(self.area[i]),
                               effective_chord_m=float(self.chord[i]), alpha_section_deg=section_angle,
                               alpha_quarter_chord_deg=float(np.rad2deg(quarter[i])), re=float(re[i]),
                               table_re=float(table_re[i]), cl_section=float(cl[i]), gamma_m2_s=float(gamma[i]),
                               confidence=float(aero[i, 3]) if lookup_ok[i] else None,
                               final_lookup_supported=bool(lookup_ok[i]), operating_supported=bool(supported[i]),
                               trial_alpha_clipped=bool(angle_clips[i]), refresh_re_clipped=bool(re_clips[i]),
                               peak=peak, peak_status=reason, angle_margin_deg=peak["alpha_deg"] - section_angle
                               if peak else None, lift_n=float(span_lift[i]), drag_n=float(span_drag[i]),
                               force_geometry_n=force[i].tolist(), moment_about_cg_geometry_nm=moment[i].tolist()))
        row.update(numerical_status=numerical_status,
                   operating_supported=numerical_status == "converged" and bool(supported.all()),
                   failure_reason=(numerical_status if numerical_status != "converged" else
                                   "section_polar_support_gap" if not supported.all() else None),
                   coverage=dict(panels=len(strips), supported_panels=int(supported.sum()),
                                 supported_area_fraction=float(self.area[supported].sum() / self.area.sum()),
                                 interior_peak_panels=sum(s["peak"] is not None for s in strips),
                                 final_lookup_outside_panels=int((~lookup_ok).sum()),
                                 low_confidence_panels=int((lookup_ok & (aero[:, 3] < CONFIDENCE)).sum())),
                   native_area_m2=area, force_geometry_n=totals_f.tolist(), moment_about_cg_geometry_nm=totals_m.tolist(),
                   force_residual_n=force_err.tolist(), moment_residual_nm=moment_err.tolist(),
                   lift_n=lift, drag_n=drag, trefftz_induced_drag_n=trefftz, pitch_nm=float(totals_m[1]),
                   cl=lift / (wing.q * wing.area), cd=drag / (wing.q * wing.area),
                   cm=float(totals_m[1]) / (wing.q * wing.area * wing.chord), lift_to_weight=lift / wing.weight,
                   lift_minus_weight_n=lift - wing.weight, strips=strips)


def _track(native, angles, *, history, seed=None, dispatch=None, refinement=False):
    """Run one distinct circulation history, preserving numerical refusals."""
    samples = []
    for i, angle in enumerate(angles):
        cutoff = native.cutoff
        _check_cutoff(cutoff)
        if dispatch is not None:
            dispatch.begin_angle(angle, refinement=refinement)
        parent = samples[-1]["id"] if samples and seed is not None else None
        row = dict(id=f"{history}:{i}", history=history, continuation_parent=parent, alpha_deg=angle,
                   initialization="previous_gamma" if seed is not None else "zero_gamma", speed_ms=native.wing.speed)
        start = perf_counter()
        try:
            seed = (native.evaluate(row, seed) if dispatch is None
                    else native.evaluate(row, seed, dispatch=dispatch))
        except (ArithmeticError, np.linalg.LinAlgError) as error:
            row.update(numerical_status="solver_numerical_error", failure_reason="solver_numerical_error",
                       detail=str(error), operating_supported=False, strips=[], wall_seconds=perf_counter() - start)
            seed = None
        samples.append(row)
    return samples


def run_vsm(prepared, speed_ms, *, cutoff=None, on_progress=None):
    """Run the frozen rising-angle bare neutral diagnostic, independent of fixed-speed cases."""
    if not isfinite(speed_ms) or speed_ms <= 0:
        raise ValueError("VSM requires a positive finite diagnostic speed")
    start = perf_counter()
    dispatch = VSMDispatch(ACTIVE_VSM_WORK, on_progress)
    _check_cutoff(cutoff)
    identity = _solver_identity()
    wing = BareWing(prepared, float(speed_ms))
    polar_start = perf_counter()
    table = PolarTable(wing, lambda: _check_cutoff(cutoff))
    solve_start = perf_counter()
    native = _NativeSweep(wing, table, cutoff)
    samples = _track(native, dispatch.work.angles_deg, history="primary_ascending", dispatch=dispatch)
    events = qualify_events(samples)
    finished = perf_counter()
    status = ("complete" if all(s["operating_supported"] for s in samples)
              else "operating_support_gap" if any(s["operating_supported"] for s in samples)
              else "unresolved")
    counts = dict(requested_states=len(dispatch.work.angles_deg), attempted_states=len(samples),
                  refinements=dispatch.refinements, refinement_allowance=dispatch.work.refinements,
                  supported_states=sum(s["operating_supported"] for s in samples),
                  polar_calls=table.calls, polar_operating_points=table.samples, xfoil_calls=0, lifting_line_calls=0)
    for counter in ("native_calls", "retries", "reynolds_updates", "matrix_builds", "picard_loops", "picard_updates", "trial_angle_queries",
                    "trial_angle_clips", "re_refresh_row_clips"):
        counts[counter] = sum(s.get("native_work", {}).get(counter, 0) for s in samples)
    return dict(schema="fw-successor-vsm-v2", status=status, solver=identity, condition=wing.condition,
                polar=table.metadata, counts=counts, dispatch=dispatch.record(), events=events, samples=samples,
                timing_s=dict(preparation=solve_start - start, polar_preparation=solve_start - polar_start,
                              sweep=finished - solve_start, total=finished - start))
