"""Run MachUpX at exact B19 quarter-chord coordinates with shared section data."""

from contextlib import redirect_stdout
from dataclasses import dataclass
from io import StringIO

import numpy as np
from machupX import Scene

from common import MASS, NU, RHO, force_metrics, span_nodes, wind_vectors

# MachUpX body axes are x forward, y right, z down.
TO_BODY = np.array([-1.0, 1.0, -1.0])


@dataclass
class MachProbe:
    geometry: object
    polar: object
    half_panels: int
    reference: tuple
    mode: str
    swept: bool = True
    conventional_control: bool = False

    def __post_init__(self):
        geo = self.geometry
        self.scene = Scene(dict(units="SI", solver=dict(type=self.mode, use_swept_sections=self.swept),
                                scene=dict(atmosphere=dict(rho=RHO, viscosity=NU))))
        qc = geo.qc * TO_BODY
        yz_distance = np.r_[0, np.cumsum(np.linalg.norm(np.diff(qc[:, 1:], axis=0), axis=1))]
        fraction = yz_distance / yz_distance[-1]

        def frac(y):
            return np.interp(y, qc[:, 1], fraction)

        def dependent(values):
            return np.column_stack([fraction, values]).tolist()

        # Projected y nodes and control stations are shared with VSM.
        y_nodes = span_nodes(geo, self.half_panels)
        y_mid = 0.5 * (y_nodes[:-1] + y_nodes[1:])
        grid = np.empty(2*self.half_panels + 1)
        grid[::2], grid[1::2] = frac(y_nodes), frac(y_mid)
        airfoil_names = [f"section{i:02d}" for i in range(len(self.polar.y))]
        wing = dict(ID=1, side="both", is_main=True, quarter_chord_locs=(qc[1:]-qc[0]).tolist(),
                    connect_to=dict(ID=0, dx=qc[0, 0], dy=qc[0, 1], dz=qc[0, 2]),
                    chord=dependent(geo.chord), twist=dependent(geo.twist),
                    grid=dict(N=self.half_panels, distribution=grid.tolist(), reid_corrections=True))
        if self.conventional_control:
            if geo.name != "control":
                raise ValueError("Conventional geometry is the rectangular control cross-check only")
            wing.pop("quarter_chord_locs")
            wing["semispan"] = geo.span / 2
        wing["airfoil"] = [[float(frac(y)), name]
                           for y, name in zip(self.polar.y, airfoil_names, strict=True)]
        if geo.control:
            low, high = frac(geo.control)
            wing["control_surface"] = dict(root_span=low, tip_span=high,
                                           chord_fraction=1-np.mean(geo.hinge),
                                           control_mixing={"elevon": 1.0})
        airplane = dict(CG=(np.asarray(self.reference)*TO_BODY).tolist(), weight=MASS*9.80665,
                        reference=dict(area=geo.area, longitudinal_length=geo.mac,
                                       lateral_length=geo.b_ref),
                        airfoils={name: self.polar.mach_airfoil(y) for name, y in
                                  zip(airfoil_names, self.polar.y, strict=True)},
                        wings=dict(wing=wing))
        if geo.control:
            airplane["controls"] = dict(elevon=dict(is_symmetric=True))
        self.scene.add_aircraft("probe", airplane, state=dict(velocity=9.6494354162),
                                control_state={"elevon": self.polar.command} if geo.control else {})
        # The public distributions method supplies force stations. The physical
        # node bounds come from the airplane's pinned internal P0/P1 arrays.
        obj = self.scene._airplane_objects[0]
        self.edges = np.c_[obj.P0[:, 1], obj.P1[:, 1]]
        expected = np.sort(np.r_[-y_mid, y_mid])
        actual = np.sort((obj.P0[:, 1]+obj.P1[:, 1])/2)
        if np.max(np.abs(expected-actual)) > 5e-8:
            raise ValueError("Built MachUpX strip bounds failed the projected-y check")

    def solve(self, alpha, speed, continuation=False):
        self.scene.set_aircraft_state(state=dict(velocity=speed, alpha=alpha))
        self.polar.query_clips = 0
        log = StringIO()
        with redirect_stdout(log):
            try:
                force = self.scene.solve_forces(
                    body_frame=True, wind_frame=True, verbose=True,
                    initial_guess="previous" if continuation else "linear",
                )["probe"]
            except Exception as exc:
                raise RuntimeError(f"{exc}\n{log.getvalue()}") from exc
        diagnostics = log.getvalue()
        columns = self.scene.distributions(radians=False)["probe"]
        data = {key: np.concatenate([wing[key] for wing in columns.values()])
                for key in next(iter(columns.values()))}
        drag_dir, lift_dir = wind_vectors(alpha)
        vector = np.c_[data["Fx"], data["Fy"], data["Fz"]] * TO_BODY
        lift = vector @ lift_dir
        total = force["total"]
        summary = force_metrics(self.edges, lift, total["FL"])
        summary.update(status="ok", polar_queries_clipped=self.polar.query_clips,
                       cl=total["CL"], cd=total["CD"], cm=total["Cm_w"],
                       drag_n=total["FD"], drag_induced_n=force["inviscid"]["FD"]["total"],
                       drag_profile_n=force["viscous"]["FD"]["total"], pitch_nm=total["My"],
                       native_area_m2=self.geometry.area)
        strips = dict(edge_lo=np.min(self.edges, axis=1), edge_hi=np.max(self.edges, axis=1),
                      y=data["cpy"], x_qc=-data["cpx"], z_qc=-data["cpz"], lift_n=lift,
                      drag_n=vector @ drag_dir, cl_section=data["section_CL"],
                      alpha_section_deg=data["alpha"], re=data["Re"], chord_geom_m=data["chord"],
                      chord_eff_m=data["swept_chord"], speed_eff_ms=data["Re"]*NU/data["swept_chord"],
                      sweep_deg=data["sweep"], gamma=data["circ"], flap_deg=data["delta_flap"],
                      cd_section=data["section_parasitic_CD"], force_body=vector)
        return summary, strips, diagnostics
