"""Run the native nonlinear VSM solver with Reynolds-updated panel polars."""

from dataclasses import dataclass

import numpy as np
from VSM.core.BodyAerodynamics import BodyAerodynamics
from VSM.core.Solver import Solver
from VSM.core.WingGeometry import Wing

from common import NU, RHO, force_metrics, mirror, span_nodes, wind_vectors
from polars import A_GRID


@dataclass
class VsmProbe:
    geometry: object
    polar: object
    half_panels: int
    reference: tuple
    leg_direction: str = "rib"

    def __post_init__(self):
        stations = span_nodes(self.geometry, self.half_panels)
        le, te, _ = self.geometry.sample(stations)
        # VSM expects the positive-span tip first for a positive z normal.
        le, te = mirror(le)[::-1], mirror(te)[::-1]
        aero = Wing(n_panels=2 * self.half_panels, spanwise_panel_distribution="unchanged",
                    preserve_section_order=True)
        placeholder = np.column_stack([A_GRID, 2 * np.pi * A_GRID,
                                       np.full_like(A_GRID, 0.01), np.zeros_like(A_GRID)])
        for a, b in zip(le, te, strict=True):
            aero.add_section(a, b, placeholder)
        self.body = BodyAerodynamics([aero], leg_direction=self.leg_direction)
        self.solver = Solver(reference_point=self.reference, rho=RHO, mu=RHO*NU,
                             gamma_loop_type="base", max_iterations=2000, allowed_error=1e-7,
                             is_with_artificial_viscosity=False)
        self.edges = np.array([[panel.bound_point_1[1], panel.bound_point_2[1]]
                               for panel in self.body.panels])
        self.y = self.edges.mean(axis=1)
        self.chord = np.array([panel.chord for panel in self.body.panels])
        self.chord_geometric = np.linalg.norm(((te-le)[:-1]+(te-le)[1:])/2, axis=1)
        self.tangent = np.array([panel.z_airf for panel in self.body.panels])
        self.qc = np.array([panel.aerodynamic_center for panel in self.body.panels])
        self.flapped = self.flapped_at(self.y)
        self.gamma = None

    def flapped_at(self, stations):
        if self.geometry.control is None:
            return np.zeros_like(stations, dtype=bool)
        low, high = self.geometry.control
        return (abs(stations) >= low) & (abs(stations) <= high)

    def solve(self, alpha, speed):
        drag_dir, lift_dir = wind_vectors(alpha)
        self.body.va = speed * drag_dir
        re = np.linalg.norm(np.cross(self.body.va, self.tangent), axis=1) * self.chord / NU
        self.polar.query_clips = 0
        gamma = self.gamma
        for iteration in range(1, 9):
            table = self.polar.per_panel(self.y, re, self.flapped)
            for panel, values in zip(self.body.panels, table, strict=True):
                # Pinned VSM exposes one table per rib and averages it to a panel.
                # Supply the per-panel Reynolds and deflection table at that stage.
                panel._panel_polar_data = np.column_stack([A_GRID, values[:, :3]])
            result = self.solver.solve(self.body, gamma_distribution=gamma)
            gamma = result["gamma_distribution"]
            section_alpha, crossflow_speed, cl = self.solver.compute_aerodynamic_quantities(gamma)
            computed_re = crossflow_speed * self.chord / NU
            re_error = float(np.max(np.abs(computed_re/re - 1)))
            if re_error < 0.002 or not result["gamma_converged"]:
                break
            re = computed_re
        self.gamma = gamma if result["gamma_converged"] else None
        q = 0.5 * RHO * speed**2
        lift = np.asarray(result["F_distribution"]) @ lift_dir
        drag = np.asarray(result["F_distribution"]) @ drag_dir
        summary = force_metrics(self.edges, lift, float(result["lift"]))
        summary.update(
            status="ok" if result["gamma_converged"] and re_error < 0.002 else
            ("gamma_not_converged" if not result["gamma_converged"] else "Re_not_converged"),
            gamma_converged=result["gamma_converged"], polar_queries_clipped=self.polar.query_clips,
            relaxed_factor=self.solver.relaxation_factor_used, re_iterations=iteration, re_error=re_error,
            gamma_relative_error=float(np.max(np.abs(gamma - 0.5 * crossflow_speed * self.chord * cl)) /
                                       max(np.max(np.abs(gamma)), 1e-9)),
            native_area_m2=result["projected_area"], native_cl=result["cl"],
            cl=result["lift"]/(q*self.geometry.area), cd=result["drag"]/(q*self.geometry.area),
            cm=result["My"]/(q*self.geometry.area*self.geometry.mac),
            drag_n=result["drag"], drag_trefftz_n=result["drag_induced_trefftz"],
            pitch_nm=result["My"],
        )
        strips = dict(edge_lo=np.min(self.edges, axis=1), edge_hi=np.max(self.edges, axis=1),
                      y=self.y, x_qc=self.qc[:, 0], z_qc=self.qc[:, 2], lift_n=lift, drag_n=drag,
                      cl_section=cl, alpha_section_deg=np.rad2deg(section_alpha),
                      alpha_quarter_chord_deg=np.rad2deg(np.ravel(result["alpha_at_ac"])),
                      re=computed_re, chord_geom_m=self.chord_geometric,
                      chord_eff_m=self.chord, speed_eff_ms=crossflow_speed,
                      sweep_deg=np.rad2deg(np.arctan2(np.abs(self.tangent[:, 0]),
                                                    np.abs(self.tangent[:, 1]))),
                      gamma=gamma, force_body=result["F_distribution"],
                      attached_trailing_force_body=result["F_attached_trailed_distribution"])
        return summary, strips
