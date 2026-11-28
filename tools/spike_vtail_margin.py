"""Reproduce the MVP-0 vtail_sample static-margin measurements.

Reproduce the published numbers from commit 2e9b134. See docs/MVP_SPIKE.md.
"""

from importlib.metadata import version
from math import radians
from pathlib import Path

import aerosandbox as asb
import numpy as np

from planeopt import aero
from planeopt.cli import load_aircraft

HISTORICAL_SPEED = 10.5
HISTORICAL_ALPHA = 6.0784982825928315
HISTORICAL_CG = 0.4766442793775463
HISTORICAL_CHORD = 0.19861110279967192
SPEC_WEIGHT_N = 1.8 * 9.80665
MESHES = (4, 8, 16)


def held_margin(plane, speed, alpha, deflection, x_cg, c_ref, bodies, control, mesh):
    offsets = sorted(aero.SM_ALPHA_OFFSETS + aero.SM_DIAGNOSTIC_OFFSETS)
    polar = {
        offset: aero._run_ll(
            plane, speed, alpha + offset, deflection, x_cg,
            control_name=control, spanwise_resolution=mesh,
        )
        for offset in offsets
    }
    fit_offsets = aero.SM_ALPHA_OFFSETS
    margin = aero.static_margin_from_polar(
        [float(polar[d]["CL"]) for d in fit_offsets],
        [float(polar[d]["Cm"]) for d in fit_offsets],
        fit_offsets, bodies, float(plane.s_ref), c_ref,
    )
    # Match the production diagnostic's surface-only local slopes. The Munk
    # correction is applied to the fitted margin by static_margin_from_polar.
    surface_local = []
    body_corrected_local = []
    body_gradient = aero.fuselage_cm_alpha(bodies, float(plane.s_ref), c_ref)
    for lo, hi in zip(offsets, offsets[1:]):
        d_cl = float(polar[hi]["CL"]) - float(polar[lo]["CL"])
        d_cm = float(polar[hi]["Cm"]) - float(polar[lo]["Cm"])
        surface_local.append(-d_cm / d_cl)
        body_corrected_local.append(-(d_cm + body_gradient * radians(hi - lo)) / d_cl)
    surface_text = " ".join(f"{s:+.6f}" for s in surface_local)
    corrected_text = " ".join(f"{s:+.6f}" for s in body_corrected_local)
    print(f"  {mesh:2d} panels: SM {margin:+.6f}, local surface {surface_text}, "
          f"local with Munk {corrected_text}")


def run_trimmed(plane, speed, weight, x_cg, c_ref, bodies, control, atmosphere):
    rho = float(atmosphere.density())
    required_cl = weight / (0.5 * rho * speed**2 * float(plane.s_ref))
    print(f"  lift target {weight:.4f} N, CL {required_cl:.4f}")
    trim = aero.trim(plane, speed, weight, x_cg, bodies, rho=rho, control_name=control)
    alpha, deflection = trim["alpha_deg"], trim["deflection_deg"]
    center = aero._run_ll(plane, speed, alpha, deflection, x_cg, control)
    print(f"  alpha {alpha:.6f} deg, deflection {deflection:.6f} deg, "
          f"lift residual {float(center['L']) - weight:+.2e} N, Cm {float(center['Cm']):+.2e}")
    for mesh in MESHES:
        held_margin(plane, speed, alpha, deflection, x_cg, c_ref, bodies, control, mesh)


def historical_stall_speed(plane, rho):
    """Replay the root-section, 0.90-factor estimate at commit 2e9b134."""
    wing = plane.wings[0]
    chord = wing.area() / wing.span()
    speed = 8.0
    for _ in range(2):
        polar = wing.xsecs[0].airfoil.get_aero_from_neuralfoil(
            alpha=np.arange(0, 16, .25), Re=rho * speed * chord / 1.81e-5,
            model_size="large",
        )
        speed = np.sqrt(2 * SPEC_WEIGHT_N / (rho * plane.s_ref * .90 * np.max(polar["CL"])))
    return float(speed)


def main():
    repo = Path(__file__).resolve().parents[1]
    aircraft, _ = load_aircraft(repo / "aircraft" / "vtail_sample")
    dv = dict(aircraft.DV_DEFAULTS)
    bodies = aircraft.parasite_bodies(dv)
    control = aircraft.pitch_control_name
    atmosphere = asb.Atmosphere()
    nu = float(atmosphere.kinematic_viscosity())

    print(f"AeroSandbox {version('aerosandbox')}, NeuralFoil {version('neuralfoil')}, "
          f"LiftingLine core {aero.LL_VORTEX_CORE_RADIUS:g}")
    historical = aircraft.geometry(dv)
    print("Historical FINDINGS 22.1 geometry and inputs, control at zero:")
    for mesh in MESHES:
        held_margin(
            historical, HISTORICAL_SPEED, HISTORICAL_ALPHA, 0.0,
            HISTORICAL_CG, HISTORICAL_CHORD, bodies, control, mesh,
        )
    reference = aero._run_ll(
        historical, HISTORICAL_SPEED, HISTORICAL_ALPHA, 0.0, HISTORICAL_CG, control,
    )
    print("Historical geometry re-trimmed at matched lift:")
    run_trimmed(
        historical, HISTORICAL_SPEED, float(reference["L"]),
        HISTORICAL_CG, HISTORICAL_CHORD, bodies, control, atmosphere,
    )

    spec = aircraft.geometry()
    spec_bodies = aircraft.parasite_bodies()
    tail = next(wing for wing in spec.wings if wing.name == "vtail")
    tip_chord = float(tail.xsecs[-1].chord)
    root_chord = float(tail.xsecs[0].chord)
    # Re labels use freestream speed and physical chord, before sweep projection.
    print("Frozen spec geometry at 1.8 kg and the historical CG:")
    rho = float(atmosphere.density())
    historical_stall = historical_stall_speed(spec, rho)
    print(f"  Historical root-airfoil estimate (0.90 factor, large NeuralFoil): {historical_stall:.4f} m/s")
    schrenk = aero.critical_stall_speed(spec, SPEC_WEIGHT_N, rho=rho)
    print(f"  Schrenk station estimate (0.95 factor, medium NeuralFoil): {schrenk['v_stall_ms']:.4f} m/s")
    speeds = [HISTORICAL_SPEED, *(re * nu / tip_chord for re in (50_000, 46_000, 42_000))]
    for speed in speeds:
        print(f"  V {speed:.4f} m/s, freestream tail Re tip {speed * tip_chord / nu:.0f}, "
              f"root {speed * root_chord / nu:.0f}")
        if speed < historical_stall:
            dynamic_pressure = 0.5 * float(atmosphere.density()) * speed**2
            required_cl = SPEC_WEIGHT_N / (dynamic_pressure * float(spec.s_ref))
            print(f"  Spec weight needs CL {required_cl:.4f}; below modeled stall.")
            # Hold lift coefficient to sample the low-Re dependence.
            weight = SPEC_WEIGHT_N * (speed / HISTORICAL_SPEED)**2
            print("  Reduced lift target for a matched-CL sensitivity run:")
        else:
            weight = SPEC_WEIGHT_N
        run_trimmed(
            spec, speed, weight, HISTORICAL_CG, float(spec.c_ref),
            spec_bodies, control, atmosphere,
        )


if __name__ == "__main__":
    main()
