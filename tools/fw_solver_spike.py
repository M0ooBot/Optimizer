"""Reproduce the FW-0 tailless solver investigation. Run with AVL 3.52 and the locked project environment."""

import argparse
import json
import math
import shutil
import warnings
from pathlib import Path

import aerosandbox as asb
import numpy as np
from scipy.optimize import brentq, least_squares

from planeopt import aero
from planeopt.atmosphere import Atmosphere

WEIGHT = 0.70 * 9.81
SEMISPAN = 0.52
ELEVON_START = 0.4 * SEMISPAN
HINGE = 0.78
TRAVEL = 20.0
BASE_CANT = 75
MESHES = (4, 8, 16)
CORES = (aero.LL_VORTEX_CORE_RADIUS, aero.LEGACY_LL_VORTEX_CORE_RADIUS)
CANTS = (60, 75, 84, 89)
CTRL = "elevon"


def fixture(cant=BASE_CANT, *, washout=3.0, taper=0.5):
    """One continuous wing. None removes both the fin and its blend."""
    slope = math.tan(math.radians(25))
    wing_sections = [(y * slope, y, 0, 0.32 * (1 - (1 - taper) * y / SEMISPAN),
                      -washout * y / SEMISPAN, "mh45")
                     for y in (0.0, ELEVON_START, SEMISPAN)]
    sections = wing_sections.copy()
    if cant is not None:
        c = math.radians(cant)
        blend_y, blend_z = SEMISPAN + 0.007, 0.012
        sections += [
            (SEMISPAN * slope + 0.020, blend_y, blend_z, 0.15, -washout, "naca0008"),
            (SEMISPAN * slope + 0.100, blend_y + 0.09 * math.cos(c),
             blend_z + 0.09 * math.sin(c), 0.08, -washout, "naca0008"),
        ]

    def make_wing(data):
        return asb.Wing(
            name="Main wing", symmetric=True,
            xsecs=[asb.WingXSec(xyz_le=[x, y, z], chord=chord, twist=twist,
                               airfoil=asb.Airfoil(foil))
                   for x, y, z, chord, twist, foil in data],
        )

    bare, full = make_wing(wing_sections), make_wing(sections)
    # Stock AeroSandbox emits this one interval's cards on its two endpoints.
    full.xsecs[1].control_surfaces = [
        asb.ControlSurface(name=CTRL, hinge_point=HINGE, symmetric=True),
    ]
    full.analysis_specific_options[asb.AVL] = dict(
        wing_level_spanwise_spacing=False, chordwise_resolution=12,
    )
    edges = np.array([s.xyz_le for s in full.xsecs])
    lengths = np.linalg.norm(np.diff(edges[:, 1:], axis=0), axis=1)
    for s, n in zip(full.xsecs[:-1], np.maximum(3, np.round(40 * lengths / lengths.sum())), strict=True):
        s.analysis_specific_options[asb.AVL] = dict(spanwise_resolution=int(n), spanwise_spacing="uniform")
    return asb.Airplane(name="FW-0", wings=[full], s_ref=bare.area(),
                        c_ref=bare.mean_aerodynamic_chord(), b_ref=bare.span())


class ElevonAVL(asb.AVL):
    """Retain AeroSandbox's single-interval indexing, with two real AVL modes."""

    def __init__(self, *, pitch=0.0, roll=0.0, **kwargs):
        super().__init__(**kwargs)
        self.pitch_deg = pitch
        self.roll_deg = roll
        # AeroSandbox looks up options by the concrete analysis class.
        for wing in self.airplane.wings:
            for item in (wing, *wing.xsecs):
                if asb.AVL in item.analysis_specific_options:
                    item.analysis_specific_options[type(self)] = item.analysis_specific_options[asb.AVL]

    def write_avl(self, filepath=None):
        lines = []
        cards = []
        section = -1
        for raw in super().write_avl().splitlines():
            stripped = raw.strip()
            if stripped == "SECTION":
                section += 1
            if stripped.startswith("all_deflections "):
                cards.append(section)
                lines += [f"pitch 1 {HINGE} 0 0 0 1", "CONTROL", f"roll 1 {HINGE} 0 0 0 -1"]
            else:
                lines.append(raw)
        if cards != [1, 2]:
            raise ValueError(f"AVL elevon cards should bracket only the elevon interval, got {cards}")
        content = "\n".join(lines) + "\n"
        if filepath is not None:
            Path(filepath).write_text(content, encoding="utf-8")
        return content

    def _default_keystroke_file_contents(self):
        commands = super()._default_keystroke_file_contents()
        return commands[:-1] + [
            f"d1 d1 {self.pitch_deg:.12g}",
            f"d2 d2 {self.roll_deg:.12g}",
        ]


def avl_case(ap, v, cg, atm, executable, *, alpha=0.0, pitch=0.0, roll=0.0,
             cl=None, helix=0.0):
    ref = [cg, 0, 0]
    model = ElevonAVL(
        airplane=ap, op_point=asb.OperatingPoint(atmosphere=atm.asb(), velocity=v, alpha=alpha,
                                                    p=helix * 2 * v / ap.b_ref),
        xyz_ref=ref, avl_command=executable, timeout=20, pitch=pitch, roll=roll,
    )
    commands = ["m", "mn 0", ""]
    if cl is not None:
        commands += [f"a c {cl:.12g}"]
    result = model.run("\n".join(commands))
    if cl is not None and abs(result["CL"] - cl) > 2e-5:
        raise ValueError("AVL did not match CL")
    if abs(result["pb/2V"] - helix) > 1e-5:
        raise ValueError("AVL did not match pb/2V")
    return result


def matched_avl(ap, speed, cg, atm, executable):
    kwargs = ap, speed, cg, atm, executable
    required = required_cl(ap, speed, atm)
    neutral = avl_case(*kwargs, cl=required)
    pitch = brentq(lambda d: avl_case(*kwargs, cl=required, pitch=d)["Cm"], -TRAVEL, TRAVEL, xtol=0.001)
    trimmed = avl_case(*kwargs, cl=required, pitch=pitch)
    slopes = slope(avl_case(*kwargs, cl=required, pitch=pitch - 1)["Cm"],
                   avl_case(*kwargs, cl=required, pitch=pitch + 1)["Cm"])
    zero_lift = avl_case(*kwargs, cl=0.0)
    output = {k: trimmed[k] for k in ("alpha", "CL", "Cm", "Xnp", "Cnb", "Clb", "Clp", "Cnr", "Clr", "Cnp")}
    output.update(trim_deg=pitch, Cm_CL0=zero_lift["Cm"], Cm_neutral=neutral["Cm"],
                  Cm_per_pitch_deg=slopes, static_margin=(trimmed["Xnp"] - cg) / ap.c_ref)
    return output


def roll_evidence(ap, v, cg, atm, executable, pitch):
    args = ap, v, cg, atm, executable
    cl = required_cl(ap, v, atm)
    roll_limit = TRAVEL - abs(pitch)
    cases = {}
    for command in (-roll_limit, roll_limit):
        def rolling(helix):
            return avl_case(*args, pitch=pitch, roll=command, cl=cl, helix=helix)

        static = rolling(0.0)
        helix = brentq(lambda h: rolling(h)["Cl"], -0.4, 0.4, xtol=1e-5)
        balanced = rolling(helix)
        if abs(balanced["Cl"]) > 2e-5:
            raise ValueError("AVL did not balance rolling moment")
        cases[str(command)] = dict(right_deg=pitch + command, left_deg=pitch - command,
                                   Cl_at_zero_rate=static["Cl"], helix=balanced["pb/2V"], Cl_residual=balanced["Cl"])
    plus = avl_case(*args, pitch=pitch, roll=1, cl=cl)
    minus = avl_case(*args, pitch=pitch, roll=-1, cl=cl)
    return dict(available_roll_deg=roll_limit, cases=cases,
                Cl_per_roll_deg=slope(minus["Cl"], plus["Cl"]),
                Cn_per_roll_deg=slope(minus["Cn"], plus["Cn"]))


def helix_threshold(ap, v, cg, atm, executable, pitch):
    """Solve at the W5 threshold within AVL's 0.10 quasi-steady range."""
    args = ap, v, cg, atm, executable
    cl = required_cl(ap, v, atm)
    cases = {}
    for allowance in (0.0, 2.0):
        pitch_used = pitch + math.copysign(allowance, pitch)
        travel_left = TRAVEL - abs(pitch_used)
        rolls = {}
        for helix in (-0.07, 0.07):
            def at_roll(command):
                return avl_case(*args, pitch=pitch_used, roll=command, cl=cl, helix=helix)["Cl"]

            needed = brentq(at_roll, -travel_left, travel_left, xtol=1e-4)
            rolls[str(helix)] = dict(needed_roll_deg=needed, Cl_residual=at_roll(needed),
                                    right_deg=pitch_used + needed, left_deg=pitch_used - needed)
        cases[str(allowance)] = dict(pitch_deg=pitch_used, available_deg=travel_left, directions=rolls)
    return cases


def slope(minus, plus):
    return (plus - minus) / 2


def required_cl(ap, speed, atm):
    return WEIGHT / (0.5 * atm.rho * speed**2 * ap.s_ref)


def ll_point(ap, speed, cg, atm, mesh, core, alpha, pitch, viscous=False):
    plane = aero.with_control_deflection(ap, CTRL, float(pitch))
    lattice = aero._lifting_line_model(
        plane, speed, alpha, spanwise_resolution=mesh, atmosphere=atm,
        xyz_ref=[cg, 0, 0], vortex_core_radius=core,
    )
    result = lattice.run()
    cl, cm = float(result["CL"]), float(result["Cm"])
    if viscous:
        # Isolate the missing intrinsic flap moment by comparing section polars
        # at the same local lift, preserving the original LL circulation.
        direction = lattice.steady_freestream_direction
        projection = -lattice.local_forward_direction @ direction
        gamma = np.ravel(lattice.vortex_strengths)
        deflected_cache = {}
        for i, controls in enumerate(lattice.control_surfaces):
            if not controls or abs(pitch) < 1e-8:
                continue
            foil = lattice.airfoils[i]
            re = atm.reynolds(speed, lattice.chords[i] * projection[i])
            kwargs = dict(Re=re, mach=lattice.op_point.mach() * projection[i],
                          model_size=aero.NEURALFOIL_MODEL_SIZE)
            if foil.name not in deflected_cache:
                deflected_cache[foil.name] = foil.add_control_surface(
                    deflection=pitch, hinge_point_x=HINGE,
                )
            deflected = deflected_cache[foil.name]
            # Probe the attached polar near the *circulation* load. Convert
            # exactly as MVP's first-section stall calculation does.
            cross_speed = np.linalg.norm(np.cross(lattice.steady_freestream_velocity,
                                                  lattice.vortex_bound_leg[i]))
            v_normal = speed * projection[i]
            local_cl = (2 * cross_speed * gamma[i]
                        / (v_normal**2 * lattice.areas[i]))
            angles = np.arange(-12.0, 12.01)
            moments = []
            for section, surfaces in ((foil, controls), (deflected, [])):
                polar = section.get_aero_from_neuralfoil(alpha=angles, control_surfaces=surfaces, **kwargs)
                # Select the monotone attached segment containing zero incidence.
                below, above = polar["CL"][:13], polar["CL"][12:]
                bad_lower = np.flatnonzero(np.diff(below) <= 0)
                bad_upper = np.flatnonzero(np.diff(above) <= 0)
                lo = int(bad_lower[-1] + 1) if len(bad_lower) else 0
                hi = int(bad_upper[0] + 13) if len(bad_upper) else len(angles)
                if not polar["CL"][lo] <= local_cl <= polar["CL"][hi - 1]:
                    raise ValueError("Local lift outside the attached deflected polar")
                moments.append(np.interp(local_cl, polar["CL"][lo:hi], polar["CM"][lo:hi]))
            weight = (projection[i]**2 * lattice.areas[i] * lattice.chords[i]
                      / (ap.s_ref * ap.c_ref))
            cm += (moments[1] - moments[0]) * weight
    if not np.isfinite([cl, cm]).all():
        projection = -lattice.local_forward_direction @ lattice.steady_freestream_direction
        raise ValueError(f"Nonfinite lifting-line coefficients, minimum chordwise projection {projection.min():.4g}")
    return cl, cm


def ll_trim(point, cl_target, *, offset=0.0, gain=0.0, guess=(5.0, -5.0)):
    def residual(ab):
        alpha, pitch = ab
        cl, cm = point(alpha, pitch)
        return cl - cl_target, cm + offset + gain * pitch

    solved = least_squares(residual, guess, bounds=([-8, -TRAVEL], [20, TRAVEL]),
                           diff_step=1e-4, xtol=1e-8, ftol=1e-8, gtol=1e-8)
    a, d = solved.x
    lo, hi = point(a - 0.5, d), point(a + 0.5, d)
    lift_slope = hi[0] - lo[0]
    return dict(alpha_deg=a, pitch_deg=d, CL_residual=solved.fun[0], Cm_residual=solved.fun[1],
                matched=bool(max(abs(solved.fun)) < 1e-5 and lift_slope > 0),
                static_margin=(lo[1] - hi[1]) / lift_slope if lift_slope > 1e-6 else None)


def ll_signature(point, target, *, lift_point=None):
    if lift_point is None:
        lift_point = point

    def at_lift(cl, d):
        a = brentq(lambda trial: lift_point(trial, d)[0] - cl, -8.0, 14.0)
        return point(a, d)[1]

    return dict(Cm_CL0=at_lift(0.0, 0.0), Cm_neutral=at_lift(target, 0.0),
                Cm_per_pitch_deg=slope(at_lift(target, -1.0), at_lift(target, 1.0)))


def stall(ap, atm, mesh, pitch, *, section_factor=aero.MVP_SECTION_FACTOR):
    result = aero.critical_stall_speed(ap, WEIGHT, atmosphere=atm, spanwise_resolution=mesh,
                                       control_deflections={CTRL: pitch}, section_factor=section_factor)
    y = np.array(result["stations_y"])
    mid = (SEMISPAN + ELEVON_START) / 2
    right = np.argsort(y[y >= 0])
    ratios = np.array(result["ratios_at_stall"])[y >= 0][right]
    mid_ratio = np.interp(mid, y[y >= 0][right], ratios)
    station = result["critical_station"]
    return dict(speed_ms=result["v_stall_ms"], first_cl=result["cl_at_first_section_stall"],
                y_m=abs(result["critical_y"]), station_fraction=abs(result["critical_y"]) / SEMISPAN,
                elevon_mid_y_m=mid, elevon_mid_ratio=mid_ratio, station=station)


def attempt(function, *args, **kwargs):
    with warnings.catch_warnings(record=True) as recorded:
        try:
            result = function(*args, **kwargs)
        except (ValueError, ArithmeticError, np.linalg.LinAlgError) as exc:
            result = {"error": str(exc)}
    if recorded:
        result["warnings"] = sorted({str(w.message) for w in recorded})
    return result


def report(executable):
    pressure = Atmosphere.from_density_altitude(150).pressure_pa
    warm = Atmosphere.from_pressure_temperature(pressure, 293.15)
    cold = Atmosphere.from_pressure_temperature(pressure, 273.15)
    full, bare = fixture(), fixture(None)
    xnp = avl_case(full, 12.0, 0.1, warm, executable, alpha=3.0)["Xnp"]
    cg = xnp - 0.08 * full.c_ref
    day_atmospheres = {"warm": warm, "cold": cold}
    output = dict(asb_version=asb.__version__, cg_m=cg, xnp_avl_m=xnp,
                  main_span_m=full.b_ref, projected_span_m=2 * full.wings[0].xsecs[-1].xyz_le[1],
                  area_m2=full.s_ref, mac_m=full.c_ref, mesh_screen={}, days={})

    def point(ap, speed, atmosphere, mesh, core, viscous=False):
        return lambda a, d: ll_point(ap, speed, cg, atmosphere, mesh, core, a, d, viscous=viscous)

    def screen(ap, mesh, core):
        p = point(ap, 12.0, warm, mesh, core)
        lo, hi = p(1.0, 0.0), p(5.0, 0.0)
        lc_diff = hi[0] - lo[0]
        return dict(CL_1=lo[0], CL_5=hi[0], margin=(lo[1] - hi[1]) / lc_diff if lc_diff else None,
                    usable=bool(lc_diff > 0 and 0 < hi[0] < 1.5 and abs(lo[0]) < 1.5))

    for cant in (None, *CANTS):
        ap = fixture(cant)
        avl = avl_case(ap, 12, cg, warm, executable, alpha=3)
        fin = dict(avl={k: avl[k] for k in ("Xnp", "Cnb", "Clb")})
        for core in CORES:
            fin[str(core)] = {str(n): attempt(screen, ap, n, core) for n in MESHES}
        output["mesh_screen"][str(cant)] = fin

    warm_target = required_cl(full, 12, warm)
    calibration_avl = matched_avl(full, 12, cg, warm, executable)
    calibration_ll = ll_signature(point(bare, 12, warm, 8, CORES[0]), warm_target)
    offset = calibration_avl["Cm_neutral"] - calibration_ll["Cm_neutral"]
    gain = calibration_avl["Cm_per_pitch_deg"] - calibration_ll["Cm_per_pitch_deg"]
    output["calibration"] = dict(speed_ms=12, day="warm", Cm_offset=offset, Cm_per_deg_offset=gain,
                                 avl=calibration_avl, ll=calibration_ll)
    for name, atm in day_atmospheres.items():
        stall_mesh = {str(n): attempt(stall, bare, atm, n, 0.0) for n in MESHES}
        launch = 1.2 * stall_mesh["16"]["speed_ms"]
        day = dict(atmosphere=atm.provenance(), neutral_stall=stall_mesh, flight={})
        for label, speed in (("launch", launch), ("cruise", 12.0), ("fast", 18.0)):
            target = required_cl(full, speed, atm)
            avl = matched_avl(full, speed, cg, atm, executable)
            p = point(bare, speed, atm, 8, CORES[0])
            v = point(bare, speed, atm, 8, CORES[0], viscous=True)
            full_point = point(full, speed, atm, 4, CORES[0])
            day["flight"][label] = dict(
                speed_ms=speed, target_CL=target, avl=avl,
                ll_full_r4=attempt(ll_trim, full_point, target),
                ll_full_r8_legacy=attempt(ll_trim, point(full, speed, atm, 8, CORES[1]), target),
                ll_bare={str(n): attempt(ll_trim, point(bare, speed, atm, n, CORES[0]), target)
                         for n in MESHES},
                ll_bare_signature=attempt(ll_signature, p, target),
                ll_viscous=attempt(ll_trim, v, target, guess=(avl["alpha"], avl["trim_deg"])),
                ll_viscous_signature=attempt(ll_signature, v, target, lift_point=p),
                ll_calibrated=attempt(ll_trim, p, target, offset=offset, gain=gain),
            )
        launch_pitch = day["flight"]["launch"]["avl"]["trim_deg"]
        day["launch_roll"] = roll_evidence(full, launch, cg, atm, executable, launch_pitch)
        day["launch_helix_threshold"] = attempt(helix_threshold, full, launch, cg, atm, executable, launch_pitch)
        day["stall_at_launch_avl_trim"] = attempt(stall, bare, atm, 16, launch_pitch)
        day["neutral_stall_clmax_sensitivity"] = {
            str(factor): attempt(stall, bare, atm, 16, 0.0, section_factor=factor)
            for factor in (0.9, 1.1)
        }
        day["stall_taper_03"] = {str(w): attempt(stall, fixture(None, washout=w, taper=0.3), atm, 16, 0.0)
                                for w in (0.0, 3.0)}
        output["days"][name] = day
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--avl", default=shutil.which("avl") or str(Path.home() / ".local/bin/avl"))
    args = parser.parse_args()
    print(json.dumps(report(args.avl), indent=2, allow_nan=False))
