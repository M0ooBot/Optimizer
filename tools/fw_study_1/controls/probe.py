"""Independent signed elevon section tables and VSM force/moment ledger."""

from dataclasses import dataclass
from time import perf_counter

import aerosandbox as asb
import numpy as np
from scipy.interpolate import RegularGridInterpolator

from common import ALPHA_POLAR, NU, RHO, polar, span_nodes, wind_vectors
from polars import A_GRID, COL, RE_GRID, PolarTable
from review_metrics import section_coverage, with_model_assessment
from vsm_probe import VsmProbe


WIDE_RE_GRID = np.r_[15_000., 18_000., 22_000., 27_000., RE_GRID]
COMMAND_GRID = np.arange(-20., 20.1, 2.5)
FORCE_CLOSURE_N = 1e-9
MOMENT_CLOSURE_NM = 1e-9


def commands_at(stations, flapped, left, right):
    """AeroSandbox +y is right, and a positive surface command moves the TE down."""
    return np.where(flapped, np.where(stations < 0, left, right), 0.)


class SignedTable:
    """Use absolute station for section geometry and an independent signed command."""

    def __init__(self, geometry, mode="effective-angle", re_grid=WIDE_RE_GRID):
        if mode not in {"effective-angle", "deflected-contour"}:
            raise ValueError(f"Unknown deflection model {mode}")
        self.geometry = geometry
        self.mode = mode
        self.re_grid = np.asarray(re_grid)
        self.neutral = PolarTable(geometry, re_grid=re_grid)
        inominal = np.flatnonzero((self.neutral.y >= geometry.control[0]) &
                                  (self.neutral.y <= geometry.control[1]))
        self.stations = self.neutral.y[inominal]
        profiles = geometry.sample(self.stations)[2]
        hinges = np.interp(self.stations, geometry.control, geometry.hinge)
        alpha, re = np.meshgrid(ALPHA_POLAR, self.re_grid)
        self.tables = []
        for command in COMMAND_GRID:
            if command == 0:
                self.tables.append(self.neutral.tables[0])
                continue
            table = []
            for profile, hinge in zip(profiles, hinges, strict=True):
                if mode == "effective-angle":
                    data = polar(profile, re.ravel(), alpha.ravel(), flap=command, hinge=hinge)
                else:
                    # Coordinates rotate about the section hinge in the frozen chord frame.
                    deflected = asb.Airfoil("B19 section", coordinates=profile).add_control_surface(
                        deflection=command, hinge_point_x=hinge, modify_polars=False)
                    data = deflected.get_aero_from_neuralfoil(alpha=alpha.ravel(), Re=re.ravel(), model_size="large")
                table.append(np.column_stack([data[k] for k in COL]).reshape(alpha.shape + (4,)))
            self.tables.append(RegularGridInterpolator(
                (self.stations, np.log(self.re_grid), A_GRID), np.asarray(table), bounds_error=True))
        self.query_clips = 0
        self.left = self.right = 0.

    def set_commands(self, left, right):
        controls = np.asarray([left, right])
        if not np.isfinite(controls).all() or np.any(np.abs(controls) > COMMAND_GRID[-1] + 1e-10):
            raise ValueError("Signed elevon command exceeds installed range")
        self.left, self.right = np.clip(controls, COMMAND_GRID[0], COMMAND_GRID[-1])

    def values(self, y, re, alpha, flapped):
        stations, re, alpha, flapped = np.broadcast_arrays(y, re, alpha, flapped)
        self.neutral.query_clips = 0
        points = self.neutral._points(stations, re, alpha)
        self.query_clips += self.neutral.query_clips
        commands = commands_at(stations, flapped, self.left, self.right)
        values = self.tables[len(COMMAND_GRID)//2](points)
        for command in np.unique(commands):
            if command == 0.:
                continue
            active = commands == command
            query = points[active]
            query[:, 0] = np.clip(query[:, 0], self.stations[0], self.stations[-1])
            hi = min(int(np.searchsorted(COMMAND_GRID, command, side="right")), len(COMMAND_GRID) - 1)
            lo = hi - 1
            f = (command - COMMAND_GRID[lo]) / (COMMAND_GRID[hi] - COMMAND_GRID[lo])
            if f == 0.:
                values[active] = self.tables[lo](query)
            elif f == 1.:
                values[active] = self.tables[hi](query)
            else:
                values[active] = (1 - f)*self.tables[lo](query) + f*self.tables[hi](query)
        return values

    def per_panel(self, y, re, flapped):
        return self.values(y[:, None], re[:, None], A_GRID[None, :], flapped[:, None])


def attached_over_panels(boundary_force):
    """Split boundary leg forces over neighbors, including unsplit endpoints."""
    shared = 0.5 * (boundary_force[:-1] + boundary_force[1:])
    shared[0] += 0.5 * boundary_force[0]
    shared[-1] += 0.5 * boundary_force[-1]
    return shared


@dataclass
class MomentProbe(VsmProbe):
    """Archive VSM nonlinear settings, with its complete signed dimensional output."""

    def __post_init__(self):
        super().__post_init__()
        self.width = np.array([panel.width for panel in self.body.panels])
        gamma_loop = self.solver.gamma_loop

        def capture_base_gamma(*args, **kwargs):
            outcome = gamma_loop(*args, **kwargs)
            self.force_alpha, self.force_speed = outcome[2:]
            return outcome

        self.solver.gamma_loop = capture_base_gamma

    def sample(self, alpha, speed, left, right, *, previous_gamma=False):
        start = perf_counter()
        if hasattr(self.polar, "set_commands"):
            self.polar.set_commands(left, right)
        elif left != right or left != self.polar.command:
            raise ValueError("The frozen polar table can only replay its saved symmetric command")
        initial = self.gamma if previous_gamma else None
        gamma = initial
        drag_axis, lift_axis = wind_vectors(alpha)
        self.body.va = speed * drag_axis
        table_re = np.linalg.norm(np.cross(self.body.va, self.tangent), axis=1) * self.chord / NU
        self.polar.query_clips = 0
        for iteration in range(1, 9):
            values = self.polar.per_panel(self.y, table_re, self.flapped)
            for panel, value in zip(self.body.panels, values, strict=True):
                panel._panel_polar_data = np.column_stack([A_GRID, value[:, :3]])
            native = self.solver.solve(self.body, gamma_distribution=gamma)
            gamma = native["gamma_distribution"]
            section_alpha, section_speed, section_cl = self.solver.compute_aerodynamic_quantities(gamma)
            final_re = section_speed * self.chord / NU
            re_delta = float(np.max(np.abs(final_re / table_re - 1)))
            if re_delta < 0.002 or not native["gamma_converged"] or iteration == 8:
                break
            table_re = final_re
        self.gamma = gamma if native["gamma_converged"] else None
        trial_clips = self.polar.query_clips
        confidence = self.polar.values(self.y, final_re, section_alpha, self.flapped)[:, 3]
        coverage, flags = section_coverage(final_re, np.rad2deg(section_alpha), confidence, self.polar.re_grid)

        force = np.asarray(native["F_distribution"])
        moment = np.asarray(native["M_distribution"])
        force_native = np.array([native[k] for k in ("Fx", "Fy", "Fz")])
        moment_native = np.array([native[k] for k in ("Mx", "My", "Mz")])
        boundary_force, boundary_xyz = self.body.compute_attached_trailed_vortex_forces(
            gamma, RHO, self.solver.core_radius_fraction, self.solver.va_array)
        force_qc = force - attached_over_panels(boundary_force)
        cm = np.array([p.compute_cd_cm(a)[1] for p, a in zip(self.body.panels, section_alpha, strict=True)])
        local_moment = (cm * 0.5 * RHO * section_speed**2 * self.chord**2 * self.width)[:, None] * self.tangent
        moment_arm = np.cross(self.qc - self.reference, force_qc)
        moment_at = np.cross(boundary_xyz - self.reference, boundary_force)
        distributed_at_moment = attached_over_panels(moment_at)
        reconstructed = moment_arm + local_moment + distributed_at_moment
        # The base loop computes these force inputs before its last gamma update.
        # Keep the independent last-gamma audit above and also reconstruct the
        # moment with precisely the arrays passed into the native force reducer.
        np.testing.assert_array_equal(self.force_alpha,np.ravel(native["alpha_uncorrected"]))
        force_cm = np.array([p.compute_cd_cm(a)[1] for p,a in zip(self.body.panels,self.force_alpha,strict=True)])
        force_local_moment = (force_cm*.5*RHO*self.force_speed**2*self.chord**2*self.width)[:,None]*self.tangent
        from_force_inputs = moment_arm + force_local_moment + distributed_at_moment
        native_input_moment_error = float(np.max(np.abs(from_force_inputs - moment)))
        force_error = float(np.max(np.abs(force.sum(axis=0) - force_native)))
        moment_error = float(np.max(np.abs(moment.sum(axis=0) - moment_native)))
        reconstructed_error = float(np.max(np.abs(reconstructed - moment)))
        wind_error = max(abs(force.sum(axis=0) @ lift_axis - native["lift"]),
                         abs(force.sum(axis=0) @ drag_axis - native["drag"]))
        closure = (max(force_error, wind_error) <= FORCE_CLOSURE_N and
                   max(moment_error, reconstructed_error) <= MOMENT_CLOSURE_NM)
        status = "ok" if native["gamma_converged"] and re_delta < 0.002 else (
            "Re_not_converged" if native["gamma_converged"] else "gamma_not_converged")
        row = dict(status=status, initialization="previous_gamma" if initial is not None else "zero_gamma",
                   geometry=self.geometry.name, half_panels=self.half_panels, speed_ms=speed, alpha_deg=alpha,
                   left_deg=left, right_deg=right, pitch_cmd_deg=(left + right) / 2, roll_cmd_deg=(left - right) / 2,
                   table_floor_re=self.polar.re_grid[0], re_iterations=iteration, re_relative_error=re_delta,
                   trial_lookup_rows_clamped=trial_clips, **coverage,
                   lift_n=native["lift"], drag_n=native["drag"], induced_trefftz_diagnostic_n=native["drag_induced_trefftz"],
                   fx_n=force_native[0], fy_n=force_native[1], fz_n=force_native[2],
                   roll_nm=moment_native[0], pitch_nm=moment_native[1], yaw_nm=moment_native[2],
                   force_closure_n=force_error, moment_closure_nm=moment_error, wind_projection_closure_n=wind_error,
                   cg_reconstruction_error_nm=reconstructed_error, closure_passes=closure,
                   cg_reconstruction_using_force_inputs_nm=native_input_moment_error,
                   force_input_vs_final_alpha_max_deg=float(np.max(np.abs(np.rad2deg(self.force_alpha-section_alpha)))),
                   force_input_vs_final_speed_max_ms=float(np.max(np.abs(self.force_speed-section_speed))),
                   gamma_relaxation=self.solver.relaxation_factor_used,
                   elapsed_s=perf_counter() - start)
        with_model_assessment(row)
        row["numerically_screened"] = row["final_polar_screen_passes"] and closure
        i = int(np.argmin(confidence))
        row.update(lowest_conf_y_m=self.y[i], lowest_conf_local_re=final_re[i],
                   lowest_conf_command_deg=commands_at(self.y, self.flapped, left, right)[i])
        strips = dict(y_m=self.y, bound_y_m=self.edges, qc_xyz_m=self.qc, span_axis=self.tangent,
                      section_chord_m=self.chord, section_width_m=self.width, alpha_section_deg=np.rad2deg(section_alpha),
                      alpha_qc_deg=np.rad2deg(np.ravel(native["alpha_at_ac"])), section_speed_ms=section_speed,
                      final_re=final_re, table_re=table_re, cl_section=section_cl, cm_section=cm,
                      confidence=confidence, gamma=gamma, command_deg=commands_at(self.y, self.flapped, left, right),
                      force_xyz_n=force, section_force_xyz_n=force_qc, moment_cg_xyz_nm=moment,
                      reconstructed_moment_cg_xyz_nm=reconstructed, local_moment_xyz_nm=local_moment,
                      reconstructed_at_force_inputs_xyz_nm=from_force_inputs,
                      force_law_section_alpha_deg=np.rad2deg(self.force_alpha), force_law_section_speed_ms=self.force_speed,
                      at_force_xyz_n=boundary_force, at_force_at_xyz_m=boundary_xyz, **flags)
        return row, strips
