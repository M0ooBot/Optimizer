"""Archived MVP-0 probe for AVL controls and loads.

Reproduce the published numbers from commit 2e9b134. See docs/MVP_SPIKE.md.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
from importlib.metadata import version
from pathlib import Path
import shutil
import tempfile
from time import perf_counter

import aerosandbox as asb
import numpy as np
from scipy.optimize import brentq

from planeopt import aero
from planeopt.cli import load_aircraft

FIXTURE = Path(__file__).resolve().parents[1] / "aircraft" / "vtail_sample"
SPEED = 9.1  # m/s
X_CG = 0.445  # m aft of the fixture's nose datum; y = z = 0
TARGET_CL = 0.65
AILERON_DEG = 20.0
PITCH_DEG = 10.0
P_BAR = 0.05
BETA_DEG = 10.0
LL_STRIPS_PER_INTERVAL = 12
AVL_WING_STRIPS = 24


def controls(wing, start, stop, *, name, gain, hinge, symmetric=True):
    for section in wing.xsecs[start:stop]:
        section.control_surfaces = [
            asb.ControlSurface(
                name=name, deflection=gain, hinge_point=hinge, symmetric=symmetric
            )
        ]


def build_fixture():
    aircraft, _ = load_aircraft(FIXTURE)
    airplane = aircraft.geometry()
    wing, tail = airplane.wings
    airplane.c_ref = wing.mean_aerodynamic_chord()
    airplane.xyz_ref = [X_CG, 0, 0]
    # Coalesce the two outer, collinear panels into one panel. The AVL
    # exporter repeats a CONTROL card at the shared section of adjacent
    # controlled panels. The dropped station's rounded chord is within
    # 0.5 micrometers of the chord interpolated between its neighbors.
    del wing.xsecs[3]
    controls(wing, 2, 4, name="aileron", gain=0, hinge=0.75, symmetric=False)
    controls(tail, 0, 2, name="ruddervator", gain=0, hinge=0.73)
    return airplane


def avl_fixture(airplane, *, aileron=0.0, pitch=0.0, yaw=0.0):
    airplane = deepcopy(airplane)
    wing, right = airplane.wings
    wing.analysis_specific_options[asb.AVL] = {
        "spanwise_resolution": AVL_WING_STRIPS, "chordwise_resolution": 12
    }
    # The AVL writer expands the inboard control to both endpoints.
    controls(wing, 2, 3, name="aileron", gain=aileron, hinge=0.75, symmetric=False)
    wing.xsecs[-1].control_surfaces = []
    # Explicit left/right halves encode opposite gains under the same d1.
    left = deepcopy(right)
    right.name, left.name = "right vtail", "left vtail"
    right.symmetric = left.symmetric = False
    for section in left.xsecs:
        section.xyz_le[1] *= -1
    left.xsecs.reverse()
    for tail, gain in [(right, pitch + yaw), (left, pitch - yaw)]:
        tail.analysis_specific_options[asb.AVL] = {
            "spanwise_resolution": 16, "chordwise_resolution": 12
        }
        controls(tail, 0, 1, name="ruddervator", gain=gain, hinge=0.73)
        tail.xsecs[-1].control_surfaces = []
    airplane.wings = [wing, right, left]
    return airplane


def avl_analysis(airplane, executable, *, alpha=0.0, beta=0.0, p_bar=0.0, directory=None):
    point = asb.OperatingPoint(
        velocity=SPEED, alpha=alpha, beta=beta,
        p=p_bar * 2 * SPEED / airplane.b_ref,
    )
    return asb.AVL(
        airplane=airplane, op_point=point, avl_command=executable,
        working_directory=directory,
    )


def parse_wing_strips(path):
    strips = []
    global_cl = {}
    surface = ""
    for line in path.read_text().splitlines():
        columns = line.split()
        if columns[:2] == ["Surface", "#"]:
            surface = " ".join(columns[3:])
        elif surface in ("wing", "wing (YDUP)"):
            # The first CLsurf line uses stability-axis lift and aircraft Sref.
            if columns[:2] == ["CLsurf", "="] and surface not in global_cl:
                global_cl[surface] = float(columns[2])
            if surface == "wing" and len(columns) == 15 and columns[0].isdigit():
                # J, Xle, Yle, Zle, chord, area, c_cl, ai, cl_norm, cl, ...
                _, _, y, _, chord, area, _, _, _, cl, *_ = map(float, columns)
                strips.append((y, chord, area, cl))
    if len(strips) != AVL_WING_STRIPS or len(global_cl) != 2:
        raise RuntimeError(f"Incomplete AVL wing strip output in {path}")
    return np.asarray(strips), sum(global_cl.values())


def strip_dihedral(wing, station_y):
    edges = np.array([section.xyz_le for section in wing.xsecs])
    intervals = np.diff(edges, axis=0)
    dihedral = np.arctan2(intervals[:, 2], intervals[:, 1])
    index = np.searchsorted(edges[1:, 1], np.abs(station_y))
    return np.sign(station_y) * dihedral[index]


def compare_loads(airplane, avl_plane, executable):
    # Set neutral controls in both solvers and match whole-aircraft CL.
    # This isolates the lift-distribution comparison from pitch-trim differences.
    def run_ll(alpha):
        ll = asb.LiftingLine(
            airplane=airplane,
            op_point=asb.OperatingPoint(velocity=SPEED, alpha=alpha),
            vortex_core_radius=aero.LL_VORTEX_CORE_RADIUS,
            spanwise_resolution=LL_STRIPS_PER_INTERVAL,
        )
        return ll, ll.run()

    ll_alpha = brentq(lambda alpha: run_ll(alpha)[1]["CL"] - TARGET_CL, -5, 12)
    ll, ll_result = run_ll(ll_alpha)
    wing = airplane.wings[0]
    size = (len(wing.xsecs) - 1) * LL_STRIPS_PER_INTERVAL * 2
    ll_y = ll.vortex_centers[:size, 1]
    span_vectors = ll.vortex_bound_leg[:size]
    alpha_rad = np.deg2rad(ll_alpha)
    stream = np.array([np.cos(alpha_rad), 0, np.sin(alpha_rad)])
    cant = strip_dihedral(wing, ll_y)
    # AVL aero.f defines FS cl along the unit cross product of the
    # stability-axis stream and the strip's span direction in the YZ plane.
    span_directions = np.column_stack((np.zeros(size), np.cos(cant), np.sin(cant)))
    local_lift = np.cross(stream, span_directions)
    local_lift /= np.linalg.norm(local_lift, axis=1)[:, None]
    global_lift = np.cross(stream, [0, 1, 0])

    velocity = ll.get_velocity_at_points(ll.vortex_centers)[:size]
    gamma = np.asarray(ll.vortex_strengths).ravel()[:size]
    q = ll.op_point.dynamic_pressure()
    force = ll.op_point.atmosphere.density() * np.cross(velocity, span_vectors) * gamma[:, None]
    ll_density = np.sum(force * local_lift, axis=1) / (np.abs(span_vectors[:, 1]) * q)
    ll_global_cl = (force @ global_lift).sum() / (q * airplane.s_ref)

    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        avl = avl_analysis(avl_plane, executable, directory=directory)
        # Set alpha free to meet CL in OPER, execute, then request strip forces.
        avl_result = avl.run(f"a c {TARGET_CL}\nx\nfs\nstrips.txt")
        avl_strips, avl_global_cl = parse_wing_strips(directory / "strips.txt")

    avl_y, avl_chord, avl_area, avl_cl = avl_strips.T
    # Convert FS local lift times strip area to lift per projected span.
    avl_width = avl_area / avl_chord * np.cos(strip_dihedral(wing, avl_y))
    avl_density = avl_area * avl_cl / avl_width
    b_half = airplane.b_ref / 2
    print("Neutral load comparison, matched whole-aircraft CL")
    print(f"  LL alpha {ll_alpha:.5f} deg, CL {ll_result['CL']:.7f}")
    print(f"  AVL alpha {avl_result['alpha']:.5f} deg, CL {avl_result['CL']:.7f}")
    print(
        f"  global wing-only CL: LL vortex forces {ll_global_cl:.6f}, "
        f"AVL CLsurf {avl_global_cl:.6f}"
    )
    if abs(ll_result["CL"] - avl_result["CL"]) > 2e-5:
        raise RuntimeError("Neutral load runs did not achieve matched lift")
    print("  y/(b/2)   LL local L' / q [m]   AVL local L' / q [m]  delta [m]")
    ll_order, avl_order = np.argsort(ll_y), np.argsort(avl_y)
    stations = np.arange(0.05, 1.0, 0.10)
    ll_at = np.interp(stations * b_half, ll_y[ll_order], ll_density[ll_order])
    avl_at = np.interp(stations * b_half, avl_y[avl_order], avl_density[avl_order])
    for eta, ll_value, avl_value in zip(stations, ll_at, avl_at, strict=True):
        print(f"  {eta:7.2f}     {ll_value:12.6f}      {avl_value:12.6f}  {ll_value - avl_value:+.6f}")
    print(f"  relative station RMS difference {np.linalg.norm(ll_at - avl_at) / np.linalg.norm(avl_at):.2%}")
    return avl_result["alpha"]


def check_controls(airplane, executable, alpha):
    def run(*, beta=0.0, p_bar=0.0, aileron=0.0, pitch=0.0, yaw=0.0):
        plane = avl_fixture(airplane, aileron=aileron, pitch=pitch, yaw=yaw)
        return avl_analysis(
            plane, executable, alpha=alpha, beta=beta, p_bar=p_bar
        ).run()

    left = run(aileron=AILERON_DEG)
    right = run(aileron=-AILERON_DEG)
    roll_up, roll_down = run(p_bar=P_BAR), run(p_bar=-P_BAR)
    roll_damping = (roll_up["Cl"] - roll_down["Cl"]) / (2 * P_BAR)
    aileron_effect = (left["Cl"] - right["Cl"]) / 2
    helix = -aileron_effect / roll_damping
    helix_check = run(aileron=AILERON_DEG, p_bar=helix)["Cl"]
    print("Roll")
    print(f"  Cl at aileron +/-{AILERON_DEG:g} deg: {left['Cl']:+.6f}, {right['Cl']:+.6f}")
    print(f"  body-axis finite-difference Clp: {roll_damping:+.6f}; AVL stability-axis Clp: {left['Clp']:+.6f}")
    print(f"  equilibrium pb/(2V): {helix:+.6f}; direct Cl residual {helix_check:+.6f}")
    if (
        not left["Cl"] < 0 < right["Cl"]
        or abs(left["Cl"] + right["Cl"]) > 5e-5
        or roll_damping >= 0
        or abs(helix_check) > 5e-5
    ):
        raise RuntimeError("Roll command or helix check failed")

    pitch_up, pitch_down = run(pitch=-PITCH_DEG), run(pitch=PITCH_DEG)
    print("Symmetric ruddervator, trailing edges up/down")
    print(f"  Cm: {pitch_up['Cm']:+.6f}, {pitch_down['Cm']:+.6f}")
    print(f"  Cn: {pitch_up['Cn']:+.6f}, {pitch_down['Cn']:+.6f}")
    if not pitch_up["Cm"] > pitch_down["Cm"] or max(abs(pitch_up["Cn"]), abs(pitch_down["Cn"])) > 5e-5:
        raise RuntimeError("Symmetric ruddervator check failed")

    for beta in (BETA_DEG, -BETA_DEG):
        sweep = [(-30, run(beta=beta, yaw=-30)), (0, run(beta=beta)), (30, run(beta=beta, yaw=30))]
        print(f"Differential ruddervator, beta {beta:+g} deg")
        print(f"  neutral CY {sweep[1][1]['CY']:+.6f}; AVL Cnb {sweep[1][1]['Cnb']:+.6f}")
        for gain, result in sweep:
            print(f"  right/left {gain:+g}/{-gain:+g} deg, Cn {result['Cn']:+.6f}")
        a, b = next(
            ((a, b) for a, b in zip(sweep, sweep[1:]) if a[1]["Cn"] * b[1]["Cn"] <= 0),
            (None, None),
        )
        if a is None:
            raise RuntimeError(f"Differential sweep does not bracket Cn=0 at beta={beta}")
        gain = a[0] - a[1]["Cn"] * (b[0] - a[0]) / (b[1]["Cn"] - a[1]["Cn"])
        direct = run(beta=beta, yaw=gain)
        print(f"  interpolated gains {gain:+.5f}/{-gain:+.5f} deg; direct Cn {direct['Cn']:+.6f}")
        if (
            sweep[1][1]["Cn"] * beta <= 0
            or sweep[2][1]["Cn"] <= sweep[0][1]["Cn"]
            or sweep[1][1]["CY"] * beta >= 0
            or abs(sweep[1][1]["beta"] - beta) > 1e-5
            or abs(direct["Cn"]) > 1e-4
        ):
            raise RuntimeError("Differential yaw sign or interpolation check failed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--avl", default="avl", help="AVL executable on PATH or its path")
    args = parser.parse_args()
    executable = shutil.which(args.avl)
    if executable is None:
        parser.error(f"could not find AVL executable {args.avl!r}")
    executable = str(Path(executable).resolve())
    airplane = build_fixture()
    avl_plane = avl_fixture(airplane)
    print(f"AeroSandbox {version('aerosandbox')}, NeuralFoil {version('neuralfoil')}, AVL {executable}")
    print(f"S={airplane.s_ref:.6f} m², MAC={airplane.c_ref:.6f} m, b={airplane.b_ref:.6f} m, V={SPEED} m/s")
    alpha = compare_loads(airplane, avl_plane, executable)
    check_controls(airplane, executable, alpha)

    density = asb.Atmosphere().density()
    weight = TARGET_CL * 0.5 * density * SPEED**2 * airplane.s_ref
    started = perf_counter()
    trim = aero.trim(airplane, SPEED, weight, X_CG, bodies=[], rho=density)
    ll_seconds = perf_counter() - started
    started = perf_counter()
    result = avl_analysis(avl_plane, executable, alpha=alpha).run()
    avl_seconds = perf_counter() - started
    print("Timing, one warm-process call each")
    trim_check = aero._run_ll(
        airplane, SPEED, trim["alpha_deg"], trim["deflection_deg"], X_CG
    )
    if abs(trim["CL"] - TARGET_CL) > 1e-6 or abs(trim_check["Cm"]) > 1e-6:
        raise RuntimeError("Timing trim did not satisfy lift and pitching moment")
    print(
        f"  lifting line full trim: {ll_seconds:.6f} s, alpha {trim['alpha_deg']:.5f} deg, "
        f"ruddervator {trim['deflection_deg']:+.5f} deg, CL {trim['CL']:.7f}, "
        f"Cm {trim_check['Cm']:+.7f}, CD {trim['CD_total']:.7f}"
    )
    print(f"  AVL wrapper run: {avl_seconds:.6f} s, CL {result['CL']:.7f}")


if __name__ == "__main__":
    main()
