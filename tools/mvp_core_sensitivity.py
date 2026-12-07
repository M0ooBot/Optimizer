"""Measure the lifting-line regularization on the frozen plain V-tail fixture.

Run with `uv run --locked python tools/mvp_core_sensitivity.py`.
"""

from pathlib import Path

from planeopt import aero
from planeopt.atmosphere import STANDARD_ATMOSPHERE
from planeopt.cli import load_aircraft

SPEED = 10.5
WEIGHT_N = 1.8 * 9.80665
X_CG = 0.4766442793775463


def main():
    repo = Path(__file__).resolve().parents[1]
    aircraft, _ = load_aircraft(repo / "aircraft" / "vtail_sample")
    plane = aircraft.geometry()
    bodies = aircraft.parasite_bodies()
    control = aircraft.pitch_control_name
    trim = aero.trim(plane, SPEED, WEIGHT_N, X_CG, bodies, control_name=control)
    alpha = trim["alpha_deg"]
    deflection = trim["deflection_deg"]
    print(f"V={SPEED:g} m/s, alpha={alpha:.6f} deg, {control}={deflection:.6f} deg, "
          f"xCG={X_CG:.6f} m, MAC={plane.c_ref:.6f} m, "
          f"density={STANDARD_ATMOSPHERE.rho:.6f} kg/m³")
    print("panels  radius       D (N)        Cm             SM (incl. Munk)")
    for mesh in (4, 8, 16):
        for radius in (1e-8, 1e-6, 1e-5, 1e-4):
            center = aero._run_ll(
                plane, SPEED, alpha, deflection, X_CG, control, mesh,
                vortex_core_radius=radius,
            )
            sm = aero.static_margin(
                plane, SPEED, X_CG, plane.c_ref, deflection, control, alpha0=alpha,
                bodies=bodies, spanwise_resolution=mesh, vortex_core_radius=radius,
            )
            print(f"{mesh:>6}  {radius:>8.0e}  {float(center['D']):>11.7f}  "
                  f"{float(center['Cm']):>+13.7f}  {sm['static_margin']:>13.7f}")


if __name__ == "__main__":
    main()
