"""Replay the published rectangular and swept-wing tests with LL and AVL."""

import argparse
import csv
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess

for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "BLIS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[key] = "1"

import aerosandbox as asb
import numpy as np
from scipy.integrate import trapezoid

from planeopt.atmosphere import Atmosphere, STANDARD_ATMOSPHERE

from ..baseline.solvers import bin_force, run_avl, run_ll, write_strips


STUDY = Path("docs/studies/fw3-issue-28")
DATA = STUDY / "tunnel"
FOIL_NACA = DATA / "n64212.dat"
FOIL_FX = STUDY / "cfd" / "fx63137-ananda-coordinates.csv"
FT = 0.3048
# TN 2284 Fig. 2 and Table II: unswept model, nominal semispan, semi-area,
# streamwise root chord, tip chord, and MAC (feet and square feet), and MAC Re.
NACA = {
    0: ("E", 2.17, 2.73, 1.487, 1.078, 1.294, 1_490_000),
    35: ("D", 2.40, 3.39, 1.843, 1.281, 1.579, 1_820_000),
    45: ("C", 2.59, 3.96, 2.088, 1.300, 1.725, 1_990_000),
}
ORIGINAL = {"E": (2.17, 1.487, 1.078), "D": (2.71, 1.587, 1.078), "C": (3.33, 1.587, .949)}
ALPHAS_NACA = (-4., -2., 0., 2., 4., 6., 8., 10., 12., 14., 16.)
ALPHAS_FX = tuple(float(value) for value in range(-10, 24))


def file_hash(path):
    return sha256(path.read_bytes()).hexdigest()


def dat_foil():
    """Convert the UIUC Lednicer split surface to one TE–LE–TE path."""
    points = np.loadtxt(FOIL_NACA, skiprows=2)
    return np.concatenate((points[25::-1], points[27:]))


def rounded_planform(model):
    """Fig. 2 tip, with quadratic corners and an area-equivalent unswept tip station."""
    nominal_tip, root, tip = ORIGINAL[model]
    depth = .2 * tip
    rounding = .4 * tip
    span = nominal_tip + 2 * depth * rounding / (6 * tip)
    start = span - depth
    taper = (root - tip) / nominal_tip

    def side(y, fraction):
        return fraction * (root - taper * y)

    t = np.linspace(0, 1, 81)
    nodes = []
    for fraction, direction in ((-.25, 1.), (.75, -1.)):
        a = np.array([side(start, fraction), start])
        b = np.array([side(span, fraction), span])
        c = b + [direction * rounding, 0.]
        curve = (1-t[:, None])**2 * a + 2*t[:, None]*(1-t[:, None])*b + t[:, None]**2*c
        nodes.append(np.vstack(([side(-.9, fraction), -.9], curve)))
    return np.vstack((nodes[0], nodes[1][::-1]))


def streamwise_geometry(sweep):
    model = NACA[sweep][0]
    polygon = rounded_planform(model)
    # The floor cuts the rotated positive half along y=0. Extend the original
    # sides to cover the root filler in Fig. 2. The 0° E case is already shortened.
    pivot = .13 * (ORIGINAL[model][1])
    angle = np.radians(sweep)
    rotation = np.array([[np.cos(angle), np.sin(angle)], [-np.sin(angle), np.cos(angle)]])
    polygon = (polygon - [pivot, 0.]) @ rotation.T + [pivot, 0.]
    end = polygon[:, 1].max()
    y = np.r_[0., .55 * end, .74 * end, .84 * end, .90 * end, .94 * end,
              .97 * end, .985 * end, .995 * end, .9995 * end]
    first = polygon
    last = np.roll(polygon, -1, axis=0)
    chords = []
    for station in y:
        crossed = (first[:, 1] > station) != (last[:, 1] > station)
        start, stop = first[crossed], last[crossed]
        x = start[:, 0] + (station - start[:, 1]) * ((stop - start)[:, 0] / (stop - start)[:, 1])
        if len(x) != 2:
            raise ValueError(f"Planform is not two-sided at y={station:g} ft")
        chords.append([x.min(), station, x.max() - x.min()])
    sections = np.asarray(chords)
    sections[:, 0] -= sections[0, 0]
    return FT * sections


def exact_quarter_chord_x(x_le, y, chord):
    """Area-weighted quarter-chord for a piecewise-linear planform."""
    qc = x_le + .25 * chord
    q0, q1 = qc[:-1], qc[1:]
    c0, c1 = chord[:-1], chord[1:]
    integral = np.sum(np.diff(y) * (2*q0*c0 + q0*c1 + q1*c0 + 2*q1*c1) / 6)
    return float(integral / trapezoid(chord, y))


def naca_wing(sweep, *, frozen_datum=False):
    model, semispan, semi_area, _, _, mac, re = NACA[sweep]
    geom = streamwise_geometry(sweep)
    x_le, y, chord = geom.T
    # Surface approximations use streamwise sections for both methods. The
    # section depth comes from the normal chord and is projected to x/c.
    profile = dat_foil() * [1., np.cos(np.radians(sweep))]
    foil = asb.Airfoil("NACA 64(1)-212 streamwise approximation", coordinates=profile)
    reference_x = (float(trapezoid((x_le + .25 * chord) * chord, y) / trapezoid(chord, y))
                   if frozen_datum else exact_quarter_chord_x(x_le, y, chord))
    ref = [reference_x, 0., 0.]
    plane = make_plane(f"TN2284-{sweep:02d}", geom, foil, 2 * semi_area * FT**2, mac * FT, 2 * semispan * FT)
    return plane, re, ref, geom, model


def ananda_wing(re, *, full_size=False):
    chord = .0889 if full_size else .0762
    geom = np.array([[0., 0., chord], [0., 2 * chord, chord]])
    profile = np.loadtxt(FOIL_FX, delimiter=",", skiprows=1)
    foil = asb.Airfoil("FX 63-137 Appendix A as tested", coordinates=profile)
    suffix = "-full-size" if full_size else ""
    plane = make_plane(f"Ananda-{re}{suffix}", geom, foil, 4 * chord**2, chord, 4 * chord)
    return plane, re, [.25 * chord, 0., 0.], geom, "CHK-STD-1"


def make_plane(name, geom, foil, area, chord, span):
    sections = [asb.WingXSec(xyz_le=[x, y, 0.], chord=c, airfoil=foil) for x, y, c in geom]
    wing = asb.Wing(name=name, symmetric=True, xsecs=sections)
    return asb.Airplane(name=name, wings=[wing], s_ref=area, c_ref=chord, b_ref=span)


def slope_records(case, runs, atmosphere, speed, span, area):
    attached = [run for run in runs if -2 <= run.summary["alpha_deg"] <= 6]
    alpha = np.array([run.summary["alpha_deg"] for run in attached])
    cl = np.array([run.summary["CL"] for run in attached])
    # Differentiate each signed strip and integrate on common physical bins.
    q = .5 * atmosphere.rho * speed**2
    bins = np.linspace(0., span / 2, 51)
    geometry_centres = .5 * (bins[:-1] + bins[1:])
    strip_values = []
    for run in attached:
        strip = run.strips
        strip_values.append(bin_force(strip["left_m"], strip["right_m"], strip["lift_N"], bins))
    slope = np.polyfit(cl, np.asarray(strip_values), 1)[0] / (q * (area / span) * np.diff(bins))
    slope_cl_alpha = np.polyfit(alpha, cl, 1)[0]
    cm = [run.summary["Cm"] for run in attached]
    fields = dict(case=case, solver=runs[0].summary["solver"])
    span_rows = [
        dict(**fields, eta_left=left, eta_right=right, eta_mid=mid, dcl_chord_over_dCL_cavg=value)
        for left, right, mid, value in zip(*(2 * np.array(a) / span for a in (bins[:-1], bins[1:], geometry_centres)), slope)
    ]
    integrated_share = float(np.sum(slope * np.diff(bins)) * 2 / span)
    if case.startswith("TN2284"):
        sweep = int(case.split("-")[1])
        # Fig. 3 stations in the unswept original; apply the geometry rotation
        # to the quarter line only. Fig. 8 digitization ultimately uses plotted eta.
        eq_model = NACA[sweep][0]
        fields["model"] = eq_model
    return dict(**fields, dCL_dalpha_per_deg=slope_cl_alpha, dCm_dCL=np.polyfit(cl, cm, 1)[0],
                n_slope_points=len(alpha), integrated_nominal_span_fraction=integrated_share), span_rows


def write_csv(path, rows):
    columns = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="") as stream:
        out = csv.DictWriter(stream, columns, lineterminator="\n")
        out.writeheader()
        out.writerows(rows)


def solve(args):
    args.output.mkdir(parents=True, exist_ok=False)
    is_ananda = args.case.startswith("ananda")
    full_size = args.case == "ananda-full-size"
    if is_ananda:
        models = [ananda_wing(re, full_size=full_size) for re in (80_000, 100_000)]
        atmosphere = Atmosphere.from_pressure_temperature(101325., 293.15)
        alphas, foil = ((4.,) if full_size else ALPHAS_FX), FOIL_FX
    else:
        models = [naca_wing(sweep, frozen_datum=args.frozen_naca_datum) for sweep in (0, 35, 45)]
        atmosphere, alphas, foil = STANDARD_ATMOSPHERE, ALPHAS_NACA, FOIL_NACA

    totals, slopes, distributions, geometries = [], [], [], []
    for plane, reynolds, ref, geom, model in models:
        speed = reynolds * atmosphere.mu / (atmosphere.rho * plane.c_ref)
        geometries.extend(dict(case=plane.name, x_le_m=x, y_m=y, chord_m=chord) for x, y, chord in geom)
        print(f"{plane.name} {model}: Re={reynolds}, V={speed:.3f} m/s, "
              f"Sgeom/Spub={2 * trapezoid(geom[:, 2], geom[:, 1]) / plane.s_ref:.4f}", flush=True)
        for solver in ("LL", "AVL"):
            try:
                arguments = plane, atmosphere, speed
                if solver == "LL":
                    native_ll = 32 if is_ananda else 16
                    runs = [run_ll(*arguments, alpha, 0., ref, spanwise=native_ll) for alpha in alphas]
                else:
                    runs = run_avl(None, *arguments, alphas, 0., ref, args.avl, args.output / (plane.name + "-avl"),
                                   chordwise=12, spanwise=96)
            except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as error:
                totals.extend(dict(case=plane.name, model=model, Re_MAC=reynolds, solver=solver, alpha_deg=alpha,
                                   status="failed", reason=str(error), CL=None, CD=None, Cm=None) for alpha in alphas)
                print(solver, error, flush=True)
                continue
            for run in runs:
                if args.full_strips:
                    slug = f"{plane.name}-{solver}-{run.summary['alpha_deg']:g}-strips.csv"
                    write_strips(args.output / slug, run.strips)
                totals.append(dict(case=plane.name, model=model, Re_MAC=reynolds, status="ok", **run.summary))
            if not full_size:
                slope, density = slope_records(plane.name, runs, atmosphere, speed, plane.b_ref, plane.s_ref)
                slopes.append(slope)
                distributions.extend(density)
    for name, rows in (("predictions", totals), ("geometry", geometries), ("slopes", slopes),
                       ("span-slopes", distributions)):
        if rows:
            write_csv(args.output / f"{args.case}-{name}.csv", rows)
    provenance = dict(
        AeroSandbox=version("aerosandbox"), NeuralFoil=version("neuralfoil"), numpy=version("numpy"),
        avl_sha256=file_hash(args.avl), foil_path=foil.as_posix(), foil_sha256=file_hash(foil),
        atmosphere=atmosphere.provenance(), alpha_deg=alphas,
        frozen_naca_datum=args.frozen_naca_datum if not is_ananda else None,
        scale_relative_to_tunnel=1. if full_size else 6 / 7 if is_ananda else None,
        slope_alpha_min_deg=-2., slope_alpha_max_deg=6., mach_avl=0.,
        solver_adapter_sha256=file_hash(Path("tools/aero29/baseline/solvers.py")),
    )
    (args.output / f"{args.case}-provenance.json").write_text(json.dumps(provenance, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=("ananda", "ananda-full-size", "naca"))
    parser.add_argument("--frozen-naca-datum", action="store_true", help="Replay the blind TN 2284 datum")
    parser.add_argument("--avl", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--full-strips", action="store_true")
    solve(parser.parse_args())


if __name__ == "__main__":
    main()
