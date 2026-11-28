"""Replay the design-record lifting-line stall investigation (review H1)."""

import aerosandbox as asb
import numpy as np
from scipy.optimize import brentq

from planeopt import aero
from planeopt.atmosphere import STANDARD_ATMOSPHERE
from planeopt.liveframe import strip_loads

WEIGHT_N = 1.588 * 9.80665
ATMOSPHERE = STANDARD_ATMOSPHERE
SECTION_ALPHAS = np.arange(0, 16, .25)


def design_record_surfaces():
    """Approximate the pre-trial geometry from its stated dimensions."""
    wing_foil = asb.Airfoil("sd7037")
    tail_foil = asb.Airfoil("naca0009")
    main = asb.Wing(name="main", symmetric=True, xsecs=[
        asb.WingXSec(chord=.3, airfoil=wing_foil),
        asb.WingXSec(xyz_le=[0., 1., np.tan(np.radians(3))], chord=.2, airfoil=wing_foil),
    ])
    cant = np.radians(40)
    tail = asb.Wing(name="vtail", symmetric=True, xsecs=[
        asb.WingXSec(xyz_le=[.81, 0., 0.], chord=.15, airfoil=tail_foil),
        asb.WingXSec(xyz_le=[.91, .5 * np.cos(cant), .5 * np.sin(cant)], chord=.11,
                     airfoil=tail_foil),
    ])
    return main, tail


def level_lift(plane, alpha, mesh):
    """Find the speed that supports weight at this fixed angle of attack."""
    def solve(speed):
        lattice = asb.LiftingLine(
            airplane=plane,
            op_point=asb.OperatingPoint(
                alpha=alpha, velocity=speed, atmosphere=ATMOSPHERE.asb(),
            ),
            spanwise_resolution=mesh,
            vortex_core_radius=aero.LL_VORTEX_CORE_RADIUS,
            model_size=aero.NEURALFOIL_MODEL_SIZE,
        )
        return lattice, lattice.run()

    speed = brentq(lambda speed: solve(speed)[1]["L"] - WEIGHT_N, 5., 15., xtol=.002)
    lattice, result = solve(speed)
    return speed, lattice, float(result["CL"])


def wing_ratios(lattice, alpha, speed, strip_count):
    # AeroSandbox places the main wing first and models its symmetric half on
    # each side. Match its chord-normal Re and Mach for the limiting polars.
    wing = slice(0, strip_count)
    freestream = lattice.steady_freestream_velocity
    cos_sweep = -lattice.local_forward_direction[wing] @ lattice.steady_freestream_direction
    reynolds = ATMOSPHERE.reynolds(speed, lattice.chords[wing]) * cos_sweep
    mach = lattice.op_point.mach() * cos_sweep
    limits = np.array([
        np.max(foil.get_aero_from_neuralfoil(
            alpha=SECTION_ALPHAS, Re=re, mach=m, model_size=aero.NEURALFOIL_MODEL_SIZE,
        )["CL"])
        for foil, re, m in zip(lattice.airfoils[wing], reynolds, mach, strict=True)
    ])
    strip_cl = np.array(strip_loads(lattice, alpha, speed)["cl"])[wing]
    cross_speed = np.linalg.norm(np.cross(freestream, lattice.vortex_bound_leg[wing]), axis=1)
    circulation = lattice.vortex_strengths.ravel()[wing]
    # Also recover the section coefficient implied by LiftingLine's
    # circulation solve, using its freestream and sweep normalization.
    circulation_cl = (
        2 * cross_speed * circulation / ((speed * cos_sweep)**2 * lattice.areas[wing])
    )
    return float(max(strip_cl / limits)), float(max(circulation_cl / limits))


def main():
    main, tail = design_record_surfaces()
    for label, wings in (("wing", [main]), ("wing and neutral V-tail", [main, tail])):
        plane = asb.Airplane(wings=wings, s_ref=.5)
        schrenk = aero.critical_stall_speed(plane, WEIGHT_N)
        print(f"{label}. Schrenk {schrenk['v_stall_ms']:.3f} m/s, "
              f"CL {schrenk['cl_at_first_section_stall']:.3f}")
        print("mesh  alpha_deg  speed_ms    CL   strip_CL_ratio  circulation_CL_ratio")
        for mesh in (4, 8, 16):
            for alpha in (8, 10, 11, 12, 13, 14, 16, 20, 24):
                speed, lattice, cl = level_lift(plane, alpha, mesh)
                strip_ratio, circulation_ratio = wing_ratios(lattice, alpha, speed, 2 * mesh)
                print(f"{mesh:4d}  {alpha:9.1f}  {speed:8.3f}  {cl:5.3f}"
                      f"     {strip_ratio:7.3f}             {circulation_ratio:7.3f}")


if __name__ == "__main__":
    main()
