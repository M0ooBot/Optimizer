"""Study-only access to production LL and AVL strip data."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
import inspect
from pathlib import Path
import re
import subprocess
import textwrap
import time
import types

import aerosandbox as asb
from aerosandbox.aerodynamics.aero_3D import lifting_line
import numpy as np

from planeopt import aero
from planeopt.mvp_controls import avl_strip_counts
from planeopt.mvp_fw_avl import FlyingWingAVL, _ElevonAVL, _STRIPS_PER_HALF


@dataclass
class StripRun:
    summary: dict
    strips: dict[str, np.ndarray]


def _projection(alpha):
    angle = np.radians(alpha)
    return np.array([-np.sin(angle), 0., np.cos(angle)])


def _checked_run(summary, strips, tolerance):
    lift = strips["lift_N"]
    summary["strip_lift_N"] = float(lift.sum())
    summary["closure_N"] = float(lift.sum() - summary["lift_N"])
    if abs(summary["closure_N"]) > tolerance:
        raise ValueError(f"Lift of all strips differs from the solver result by {summary['closure_N']:.6g} N")
    if not all(np.isfinite(column).all() for column in strips.values()):
        raise ValueError("Solver returned nonfinite strip data")
    summary["max_mirror_lift_difference_N"] = float(np.max(np.abs(lift - lift[::-1])))
    return StripRun(summary, strips)


def _avl_analysis(candidate, plane, speed, atmosphere, alpha, pitch, xyz_ref, avl_path):
    options = dict(alpha=alpha, pitch=pitch)
    if candidate is not None:
        fins = len(plane.wings[0].xsecs) > len(candidate.bare_airplane.wings[0].xsecs)
        solver = FlyingWingAVL(candidate, executable=str(avl_path), fins=fins)
        solver.airplane = plane
        return solver.analysis(speed, atmosphere.asb(), xyz_ref, **options)
    if pitch != 0:
        raise ValueError("A synthetic wing without candidate hinges cannot accept an elevon command")
    return _ElevonAVL(
        airplane=plane, op_point=asb.OperatingPoint(velocity=speed, atmosphere=atmosphere.asb(), alpha=alpha),
        xyz_ref=xyz_ref, hinges=[None] * len(plane.wings[0].xsecs), direction=(0., 1., 0.),
        pitch=0., roll=0., avl_command=str(avl_path), timeout=95,
    )


def _avl_geometry(analysis, chordwise, spanwise):
    """Return strip edges in AVL's surface order, with the LE and quarter-chord tangents."""
    edges = []
    tangents = []
    for surface in analysis.airplane.wings:
        options = surface.analysis_specific_options[type(analysis)]
        options["chordwise_resolution"] = chordwise
        le = np.array([section.xyz_le for section in surface.xsecs])
        counts = avl_strip_counts(le, spanwise) if spanwise != _STRIPS_PER_HALF else [
            section.analysis_specific_options[type(analysis)]["spanwise_resolution"]
            for section in surface.xsecs[:-1]
        ]
        for index, count in enumerate(counts):
            left, right = le[index:index + 2]
            chord_inner = surface.xsecs[index].chord
            chord_outer = surface.xsecs[index + 1].chord
            edge = np.linspace(left, right, int(count) + 1, axis=0)
            edges.extend(zip(edge[:-1], edge[1:], strict=True))
            quarter_chord_direction = right - left + [(chord_outer - chord_inner) / 4, 0, 0]
            tangents.extend([quarter_chord_direction / np.linalg.norm(quarter_chord_direction)] * count)
            surface.xsecs[index].analysis_specific_options[type(analysis)]["spanwise_resolution"] = int(count)
    return np.asarray(edges), np.asarray(tangents)


def _fs_rows(text, machine=False, body=False):
    columns = []
    for line in text.splitlines():
        cells = line.split()
        if len(cells) == (16 if body else 15) and cells[0].isdigit():
            columns.append([float(cell) for cell in cells])
    rows = np.asarray(columns, dtype=float)
    if len(rows) == 0 or not np.array_equal(rows[:, 0], np.arange(1, len(rows) + 1)):
        raise ValueError(f"Invalid AVL {'MRF FS' if machine else 'FS'} strip file")
    return rows


def _ft_coefficients(text):
    names = ["Alpha", "Beta", "CLtot", "Cmtot", "CDtot", "CDind", "CDvis", "CDff", "Cltot", "Cntot"]
    if "VERSION 1.0" not in text:
        return {name: float(re.search(rf"\b{name}\s*=\s*([-+\d.eE]+)", text)[1]) for name in names}
    values = {}
    for line in text.splitlines():
        data, separator, description = line.partition("|")
        if not separator:
            continue
        columns = description.strip().removeprefix("Trefftz Plane: ").split(", ")
        for label, value in zip(columns, data.split()):
            if label in names:
                values[label] = float(value)
    if not all(name in values for name in names):
        raise ValueError("AVL MRF FT does not contain every required coefficient")
    return values


def _avl_strips(legacy, precise, body, edges, tangents, speed, alpha, atmosphere):
    mid = (edges[:, 0, :] + edges[:, 1, :]) / 2
    if (len(legacy) != len(edges) or len(precise) != len(edges)
            or len(body) != len(edges) or np.max(np.abs(body[:, 2] - mid[:, 1])) > 5.1e-6
            or np.max(np.abs(precise[:, 2] - mid[:, 1])) > 1e-7
            or np.max(np.abs(legacy[:, 2] - mid[:, 1])) > 5.1e-5):
        raise ValueError("AVL strip rows do not match the ordered lattice geometry")
    width_3d = np.linalg.norm(edges[:, 1, 1:] - edges[:, 0, 1:], axis=1)
    alpha_r = np.radians(alpha)
    wind_direction = [np.cos(alpha_r), 0., np.sin(alpha_r)]
    v_perp_ratio = np.sqrt(1 - (tangents @ wind_direction)**2)
    # The geometric quarter-chord tangent approximates the local direction.
    # AVL's native axis interpolates the first and last bound-vortex directions.
    # Use raw FS cl_norm, and use the geometric projection only for polar inputs.
    chord = precise[:, 4]
    chord_perp = chord * np.sqrt(1 - tangents[:, 0]**2)
    q = .5 * atmosphere.rho * speed**2
    area = precise[:, 5]
    cl = precise[:, 9]
    cd = precise[:, 10]
    # The local FS axes bank with each strip. Recover global lift from FSB.
    geometry_force = body[:, 8:11] * [-1., 1., -1.] * (q * area)[:, None]
    columns = dict(
        strip_index=precise[:, 0], left_m=edges[:, 0, 1], right_m=edges[:, 1, 1],
        x_le_m=precise[:, 1], y_m=mid[:, 1], z_le_m=precise[:, 3],
        chord_m=chord, area_m2=area, width_3d_m=width_3d,
        lift_N=geometry_force @ _projection(alpha), drag_N=geometry_force @ wind_direction,
        local_lift_N=q * area * cl, local_drag_N=q * area * cd,
        force_x_N=geometry_force[:, 0], force_y_N=geometry_force[:, 1], force_z_N=geometry_force[:, 2],
        legacy_cl=legacy[:, 9], legacy_cl_norm=legacy[:, 8],
        legacy_area_m2=legacy[:, 5], legacy_lift_N=q * width_3d * legacy[:, 4] * legacy[:, 9],
        cl=cl, cl_norm=precise[:, 8], c_cl_m=precise[:, 6], downwash_rad=precise[:, 7],
        cdp=precise[:, 11], cm_c4=precise[:, 12],
        chord_perp_m=chord_perp, speed_perp_m_s=speed * v_perp_ratio,
        re_streamwise=atmosphere.reynolds(speed, chord),
        re_perp=atmosphere.reynolds(speed * v_perp_ratio, chord_perp),
        v_perp_ratio=v_perp_ratio,
        cl_norm_projected=cl / v_perp_ratio**2,
        sweep_quarter_chord_deg=np.degrees(np.arcsin(tangents[:, 0])),
    )
    order = np.argsort(mid[:, 1], kind="stable")
    return {key: arr[order] for key, arr in columns.items()}


def run_avl(candidate, plane, atmosphere, speed, alphas, pitch, xyz_ref, avl_path, directory, *,
            chordwise=12, spanwise=_STRIPS_PER_HALF, timeout=360, capture_legacy=False):
    """Run one symmetric AVL deck across angles, retaining legacy and full-precision FS."""
    alphas = tuple(alphas)
    avl_path = Path(avl_path).resolve(strict=True)
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=False)
    start = time.perf_counter()
    analysis = _avl_analysis(candidate, plane, speed, atmosphere, alphas[0], pitch, xyz_ref, avl_path)
    edges, tangents = _avl_geometry(analysis, chordwise, spanwise)
    deck = directory / "wing.avl"
    content = analysis.write_avl(deck)
    # Retain a deck whose airfoil references also work after unpacking.
    deck.write_text(content.replace(deck.as_posix() + ".af", deck.name + ".af"))

    initial = analysis._default_keystroke_file_contents()
    if candidate is None:
        initial = [line for line in initial if not line.startswith(("d1 ", "d2 "))]
    commands = list(initial)
    if capture_legacy:
        for index, alpha in enumerate(alphas):
            commands.extend([f"a a {alpha:.12g}", "x", f"fs strips-{index}.txt"])
    commands.append("mrf")
    for index, alpha in enumerate(alphas):
        commands.extend([f"a a {alpha:.12g}", "x", f"fs precise-{index}.txt",
                         f"ft forces-{index}.txt", f"fsb body-{index}.txt"])
    commands.extend(["", "quit", ""])
    keystrokes = "\n".join(commands)
    (directory / "commands.txt").write_text(keystrokes)
    with (directory / "stdout.log").open("w") as log:
        subprocess.run([str(avl_path), "wing.avl"], input=keystrokes, text=True, cwd=directory,
                       stdout=log, stderr=subprocess.STDOUT, timeout=timeout, check=True)
    elapsed = time.perf_counter() - start

    runs = []
    for index, alpha in enumerate(alphas):
        total = _ft_coefficients((directory / f"forces-{index}.txt").read_text())
        if abs(total["Alpha"] - alpha) > 5.1e-6 or abs(total["Beta"]) > 5.1e-6:
            raise ValueError("AVL did not solve the requested angle")
        precise = _fs_rows((directory / f"precise-{index}.txt").read_text(), machine=True)
        legacy = (_fs_rows((directory / f"strips-{index}.txt").read_text())
                  if capture_legacy else np.round(precise, 4))
        body = _fs_rows((directory / f"body-{index}.txt").read_text(), body=True)
        strips = _avl_strips(legacy, precise, body, edges, tangents, speed, alpha, atmosphere)
        q_area = .5 * atmosphere.rho * speed**2 * plane.s_ref
        summary = dict(
            solver="AVL", alpha_deg=alpha, pitch_deg=pitch, speed_m_s=speed,
            s_ref_m2=plane.s_ref, c_ref_m=plane.c_ref, b_ref_m=plane.b_ref, xyz_ref_m=list(xyz_ref),
            CL=total["CLtot"], Cm=total["Cmtot"], CD=total["CDtot"],
            Cl=total["Cltot"], Cn=total["Cntot"],
            CD_induced=total["CDind"], CD_viscous=total["CDvis"], CD_trefftz=total["CDff"],
            lift_N=q_area * total["CLtot"], drag_N=q_area * total["CDtot"],
            pitch_Nm=q_area * plane.c_ref * total["Cmtot"],
            legacy_strip_lift_N=float(strips["legacy_lift_N"].sum()),
            strip_count=len(edges), chordwise_count=chordwise, nominal_spanwise_per_half=spanwise,
            legacy_fs_actual=capture_legacy,
            perpendicular_polar_basis="approximate geometric quarter-chord tangent",
            batch_elapsed_s=elapsed, batch_angles=len(alphas),
        )
        runs.append(_checked_run(summary, strips, tolerance=.001))
    return runs


@cache
def _instrumented_ll():
    """Insert an observation point in ASB 4.2.10 immediately before summing forces."""
    source = textwrap.dedent(inspect.getsource(lifting_line.LiftingLine.wing_aerodynamics))
    marker = "force_total_geometry = np.add("
    if source.count(marker) != 1:
        raise RuntimeError("AeroSandbox's wing force aggregation changed")
    diagnostics = (
        "self.study_trace = (forces_inviscid_geometry, forces_profile_geometry, velocities,\n"
        "                    alpha_geometrics, alpha_induced, CLs_at_alpha_geometric, CLas,\n"
        "                    cos_sweeps, Res, aero_unused_cl)\n"
        "    "
    )
    diagnostics = diagnostics.replace(
        "aero_unused_cl", "np.array([aerodynamic_result['CL'] for aerodynamic_result in aeros])",
    )
    local = dict(vars(lifting_line))
    exec("from __future__ import annotations\n" + source.replace(marker, diagnostics + marker), local)
    return local["wing_aerodynamics"]


def run_ll(plane, atmosphere, speed, alpha, pitch, xyz_ref, *, spanwise=16, core=1e-6):
    """Use production LL and capture observables without changing its equations."""
    start = time.perf_counter()
    if pitch:
        plane = aero.with_control_deflection(plane, "elevon", pitch)
    lattice = aero._lifting_line_model(
        plane, speed, alpha, atmosphere=atmosphere, xyz_ref=xyz_ref,
        spanwise_resolution=spanwise, vortex_core_radius=core,
    )
    lattice.wing_aerodynamics = types.MethodType(_instrumented_ll(), lattice)
    result = aero._run_ll_model(lattice)
    inviscid, profile, velocity, geometric, induced, geometric_cl, lift_slope, cos_sweeps, re, final_cl = lattice.study_trace
    vx = np.ravel(np.asarray(lattice.vortex_strengths))
    fs = np.asarray(lattice.steady_freestream_velocity)
    q = .5 * atmosphere.rho * speed**2
    wind_lift = _projection(alpha)
    wind_drag = fs / speed
    chord = lattice.chords
    widths = np.linalg.norm(lattice.vortex_bound_leg[:, 1:], axis=1)
    section_cl = 2 * np.linalg.norm(np.cross(fs, lattice.vortex_bound_leg), axis=1) * vx / (
        (speed * cos_sweeps)**2 * lattice.areas
    )
    from_uniform_flow = atmosphere.rho * np.cross(fs, lattice.vortex_bound_leg) * vx[:, None]
    start_y = lattice.front_left_vertices[:, 1]
    stop_y = lattice.front_right_vertices[:, 1]
    columns = dict(
        left_m=start_y, right_m=stop_y, y_m=(start_y + stop_y) / 2,
        x_qc_m=lattice.vortex_centers[:, 0], z_qc_m=lattice.vortex_centers[:, 2],
        chord_m=chord, area_m2=lattice.areas, bound_leg_projected_m=widths,
        lift_N=(inviscid + profile) @ wind_lift, drag_N=(inviscid + profile) @ wind_drag,
        inviscid_lift_N=inviscid @ wind_lift, profile_lift_N=profile @ wind_lift,
        inviscid_drag_N=inviscid @ wind_drag, profile_drag_N=profile @ wind_drag,
        inviscid_uniform_lift_N=from_uniform_flow @ wind_lift,
        velocity_x_m_s=velocity[:, 0], velocity_y_m_s=velocity[:, 1], velocity_z_m_s=velocity[:, 2],
        gamma_m2_s=vx, incidence_deg=np.ravel(geometric), induced_deg=np.ravel(induced),
        projected_speed_fraction=cos_sweeps, effective_chord_m=chord * cos_sweeps, re=re,
        geometric_neuralfoil_cl=np.ravel(geometric_cl), neuralfoil_cl=np.ravel(final_cl),
        lift_slope_per_rad=lift_slope, section_cl=section_cl,
        planform_cl=(inviscid + profile) @ wind_lift / (q * lattice.areas),
    )
    order = np.argsort(columns["y_m"], kind="stable")
    strips = {key: arr[order] for key, arr in columns.items()}
    summary = dict(
        solver="LL", alpha_deg=alpha, pitch_deg=pitch, speed_m_s=speed, s_ref_m2=plane.s_ref,
        c_ref_m=plane.c_ref, b_ref_m=plane.b_ref, xyz_ref_m=list(xyz_ref), strip_count=len(order),
        subdivisions=spanwise, core_m=core, elapsed_s=time.perf_counter() - start,
        CL=float(result["CL"]), Cm=float(result["Cm"]), CD=float(result["CD"]),
        Cl=float(result["Cl"]), Cn=float(result["Cn"]), lift_N=float(result["L"]),
        drag_N=float(result["D"]), pitch_Nm=float(result["m_b"]),
    )
    return _checked_run(summary, strips, tolerance=1e-7)


def write_strips(path, columns):
    np.savetxt(path, np.column_stack(tuple(columns.values())), delimiter=",", fmt="%.12g",
               header=",".join(columns), comments="")


def bin_force(left, right, lift, edges):
    """Integrate piecewise-constant load density using physical interval overlap."""
    left, right, lift = (np.asarray(a) for a in (left, right, lift))
    width = right - left
    if not np.all(width > 0):
        raise ValueError("Each strip requires positive projected width")
    edges = np.asarray(edges)
    overlap = np.maximum(0, np.minimum(edges[1:, None], right) - np.maximum(edges[:-1, None], left))
    return overlap @ (lift / width)
