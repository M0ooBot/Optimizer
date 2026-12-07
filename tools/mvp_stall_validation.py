"""Reproduce the design-record critical-section and high-lift checks."""

import argparse
import json
from importlib.metadata import version
from pathlib import Path

import aerosandbox as asb
import numpy as np
from scipy.optimize import brentq, root

from mvp_stall_sensitivity import ATMOSPHERE, WEIGHT_N, design_record_surfaces
from planeopt import aero


class EffectiveAngleWing:
    """Independent straight-wake lifting line on the projected trapezoid.

    The semi-infinite trailing legs define the strip downwash. The small
    dihedral and quarter-chord sweep are omitted in this reference. Reynolds
    and Mach use each strip's chord and freestream speed.
    """

    def __init__(self, wing, half_panels=30):
        inboard, tip = wing.xsecs
        right_edges = np.sin(np.linspace(0, np.pi / 2, half_panels + 1)) * tip.xyz_le[1]
        edges = np.concatenate((-right_edges[:0:-1], right_edges))
        self.y = (edges[:-1] + edges[1:]) / 2
        self.width = np.diff(edges)
        self.chord = np.interp(abs(self.y), [0, right_edges[-1]], [inboard.chord, tip.chord])
        self.area = float(self.chord @ self.width)
        self.airfoil = inboard.airfoil.to_kulfan_airfoil()
        self.sound_speed = float(ATMOSPHERE.asb().speed_of_sound())
        self.downwash = (
            1 / (edges[1:][None, :] - self.y[:, None])
            + 1 / (self.y[:, None] - edges[:-1][None, :])
        ) / (4 * np.pi)

    def section_cl(self, alpha, speed, reynolds):
        return np.array(self.airfoil.get_aero_from_neuralfoil(
            alpha=alpha, Re=reynolds, mach=speed / self.sound_speed,
            model_size=aero.NEURALFOIL_MODEL_SIZE,
        )["CL"])

    def peak_angles(self, speed):
        # Quadratic interpolation removes the angular grid quantization at
        # the cl peak, where testing a sign change in cl-cl_max would fail.
        alphas = np.linspace(0., 20., 401)
        reynolds = ATMOSPHERE.reynolds(speed, self.chord)
        polar = self.section_cl(np.repeat(alphas, len(reynolds)), speed,
                                np.tile(reynolds, len(alphas))).reshape(-1, len(reynolds))
        index = polar.argmax(axis=0)
        if np.any((index == 0) | (index == len(alphas) - 1)):
            raise RuntimeError("A reference section's lift peak is outside the polar sweep")
        strip = np.arange(len(reynolds))
        before, center, after = (polar[index + step, strip] for step in (-1, 0, 1))
        return alphas[index] + (alphas[1] - alphas[0]) * (before - after) / (
            2 * (before - 2 * center + after)
        )

    def solve(self, alpha, speed, guess):
        """Balance circulation using NeuralFoil at the induced effective angle."""
        reynolds = ATMOSPHERE.reynolds(speed, self.chord)

        def effective_alpha(gamma_over_speed):
            return alpha - np.degrees(self.downwash @ gamma_over_speed)

        def residual(gamma_over_speed):
            local_cl = self.section_cl(effective_alpha(gamma_over_speed), speed, reynolds)
            return gamma_over_speed - .5 * self.chord * local_cl

        def jacobian(gamma_over_speed):
            alpha = effective_alpha(gamma_over_speed)
            delta = .001
            slope = (
                self.section_cl(alpha + delta, speed, reynolds)
                - self.section_cl(alpha - delta, speed, reynolds)
            ) / (2 * delta)
            return np.eye(len(self.chord)) + .5 * (self.chord * slope)[:, None] * np.degrees(
                self.downwash
            )

        result = root(residual, guess, jac=jacobian, method="hybr", options={"xtol": 1e-9})
        if np.max(np.abs(residual(result.x))) > 1e-8:
            raise RuntimeError(f"Effective-angle circulation failed to converge at {alpha:g}°")
        return float(2 * result.x @ self.width / self.area), effective_alpha(result.x), result.x

    def onset(self, speed):
        """Continue from attached flow until one section reaches its polar peak."""
        local_peak = self.peak_angles(speed)
        guess = np.zeros_like(self.chord)
        lower_alpha = None
        for alpha in np.arange(0., 17., .25):
            _, effective, next_guess = self.solve(alpha, speed, guess)
            if max(effective - local_peak) >= 0:
                break
            lower_alpha, guess = alpha, next_guess
        else:
            raise RuntimeError("The reference did not reach first-section stall")
        if lower_alpha is None:
            raise RuntimeError("The reference starts outside attached flow")

        def excess(alpha):
            _, effective, _ = self.solve(alpha, speed, guess)
            return float(max(effective - local_peak))

        onset_alpha = brentq(excess, lower_alpha, alpha, xtol=1e-7)
        cl, effective, _ = self.solve(onset_alpha, speed, guess)
        index = int(np.argmax(effective - local_peak))
        return cl, onset_alpha, abs(float(self.y[index]))

    def stall(self):
        speed = 7.0
        for _ in range(12):
            cl, alpha, station = self.onset(speed)
            level_speed = np.sqrt(2 * WEIGHT_N / (ATMOSPHERE.rho * self.area * cl))
            if abs(level_speed - speed) <= 1e-5:
                return {
                    "v_stall_ms": float(level_speed),
                    "aircraft_cl": cl,
                    "alpha_deg": alpha,
                    "critical_abs_y_m": station,
                    "strips": len(self.chord),
                }
            speed = level_speed
        raise RuntimeError("The reference first-stall speed did not converge")


def validate():
    wing, _ = design_record_surfaces()
    airplane = asb.Airplane(wings=[wing], s_ref=.5)
    reference_wing = EffectiveAngleWing(wing)
    reference = reference_wing.stall()
    secondary_reference = EffectiveAngleWing(wing, half_panels=20).stall()
    schrenk = aero.schrenk_stall_speed(airplane, WEIGHT_N, atmosphere=ATMOSPHERE)
    critical_sections = []
    meshes = (4, 8, 16)
    for mesh in meshes:
        stall = aero.critical_stall_speed(
            airplane, WEIGHT_N, atmosphere=ATMOSPHERE, spanwise_resolution=mesh,
        )
        critical_sections.append({
            "panels_per_interval": mesh,
            "v_stall_ms": stall["v_stall_ms"],
            "aircraft_cl": stall["cl_at_first_section_stall"],
            "critical_abs_y_m": abs(stall["critical_y"]),
            "relative_speed_error": stall["v_stall_ms"] / reference["v_stall_ms"] - 1,
        })
    if any(abs(row["relative_speed_error"]) > .02 for row in critical_sections):
        raise RuntimeError("Critical-section stall differs from the nonlinear reference by over 2%")

    polar_speed = 8.0
    polar = []
    guess = np.zeros_like(reference_wing.chord)
    for alpha in np.arange(0., 14.01, .5):
        cl, _, guess = reference_wing.solve(alpha, polar_speed, guess)
        row = {"alpha_deg": float(alpha), "effective_angle_cl": cl, "aerosandbox_cl": {}}
        for mesh in meshes:
            lattice = aero._lifting_line_model(
                airplane, polar_speed, alpha,
                atmosphere=ATMOSPHERE, spanwise_resolution=mesh,
            )
            row["aerosandbox_cl"][str(mesh)] = float(lattice.run()["CL"])
        polar.append(row)

    return {
        "geometry": {
            "profile": wing.xsecs[0].airfoil.name,
            "projected_span_m": 2 * float(wing.xsecs[-1].xyz_le[1]),
            "root_chord_m": float(wing.xsecs[0].chord),
            "tip_chord_m": float(wing.xsecs[-1].chord),
            "dihedral_deg": 3.0,
            "s_ref_m2": airplane.s_ref,
            "mass_kg": WEIGHT_N / 9.80665,
        },
        "atmosphere": ATMOSPHERE.provenance(),
        "aerosandbox_version": version("aerosandbox"),
        "neuralfoil_version": version("neuralfoil"),
        "neuralfoil_model_size": aero.NEURALFOIL_MODEL_SIZE,
        "effective_angle_stall": reference,
        "effective_angle_mesh_check": secondary_reference,
        "critical_section_stall": critical_sections,
        "schrenk_cross_check": {
            "aircraft_cl": schrenk["cl_at_first_section_stall"],
            "v_stall_ms": schrenk["v_stall_ms"],
            "section_factor": aero.SECTION_FACTOR,
        },
        "polar_speed_ms": polar_speed,
        "polar": polar,
        "reliable_cl_limit": aero.MVP_LL_RELIABLE_CL,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write the validation dataset to this path")
    args = parser.parse_args()
    data = json.dumps(validate(), indent=2, allow_nan=False) + "\n"
    if args.output:
        args.output.write_text(data, encoding="utf-8")
    else:
        print(data, end="")


if __name__ == "__main__":
    main()
