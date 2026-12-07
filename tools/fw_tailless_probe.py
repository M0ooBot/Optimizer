"""Tailless solver probe for the flying wing plan (2026-12-07).

A hand-made swept flying wing with tip fins modelled as part of one continuous
wing, run through AeroSandbox 4.2.10's LiftingLine and VortexLatticeMethod and
through AVL. The Optimizer mvp branch trims with the same LiftingLine via
aero._run_ll, which differs only in vortex core radius (1e-6 there, 1e-8 here)
and default spanwise resolution (4 there). It compares, fins on and off: the
neutral point and the lifting line's mesh sensitivity, Cn_beta and Cl_beta
about the CG, elevon pitch effectiveness, and the symmetric elevon needed to
trim at a cruise CL.

Fixture: 1.0 m span, 25 deg LE sweep, root chord 0.32 m, tip 0.16 m, 3 deg
washout, MH 45 throughout, a 22 % chord elevon (hinge at 78 % chord) from
0.2 m to the tip, 90 mm NACA 0008 fins canted about 84 deg. With --tip the
elevon is also attached to the tip section, so it covers the short tip-to-fin
panel too, and AVL then gets duplicate CONTROL cards at the tip (its elevon
slope moves about 3 %). CG at AVL's neutral point less 8 % MAC. Cruise CL is
for 0.70 kg at 12 m/s, at the density of the 150 m standard atmosphere used
for every run.

Run with the Optimizer mvp venv and AVL on PATH (or ~/.local/bin/avl):
    ~/repos/Optimizer-mvp/.venv/bin/python -I tools/fw_tailless_probe.py --tip
Add --cant-sweep for AVL Cn_beta and Cl_beta of the same fin at other cants
(a negative cant points the fin down), or --fin-variants for fin direction
and fin section at the cruise CL.
"""
import json
import math
import shutil
import sys
import tempfile
from pathlib import Path

import aerosandbox as asb
import numpy as np

ELEV_TIP = "--tip" in sys.argv
AVL_CMD = shutil.which("avl") or str(Path.home() / ".local/bin/avl")
TAN = math.tan(math.radians(25))
ATM = asb.Atmosphere(150)
MASS_KG, CRUISE_MS = 0.70, 12.0
LL_RESOLUTIONS = (1, 2, 4, 8, 16)


def xs(x, y, z, c, tw, af, elevon=False):
    cs = [asb.ControlSurface(name="elevon", symmetric=True, hinge_point=0.78, deflection=0.0)] if elevon else []
    return asb.WingXSec(xyz_le=[x, y, z], chord=c, twist=tw, airfoil=asb.Airfoil(af), control_surfaces=cs)


def build(fins=True, af="mh45", washout=3.0, elev=0.0):
    sec = [xs(0, 0, 0, 0.32, 0, af),
           xs(0.20 * TAN, 0.20, 0, 0.32 - 0.16 * 0.20 / 0.50, -washout * 0.4, af, elevon=True),
           xs(0.50 * TAN, 0.50, 0, 0.16, -washout, af, elevon=ELEV_TIP)]
    if fins:
        sec += [xs(0.50 * TAN + 0.02, 0.515, 0.012, 0.15, -washout, "naca0008"),
                xs(0.50 * TAN + 0.10, 0.525, 0.102, 0.08, -washout, "naca0008")]
    for s in sec:
        for cs in s.control_surfaces:
            cs.deflection = elev
    w = asb.Wing(name="wing", symmetric=True, xsecs=sec)
    # AVL needs strips on every interval, including the short fin blend.
    w.analysis_specific_options[asb.AVL] = dict(wing_level_spanwise_spacing=False, chordwise_resolution=12)
    edges = np.array([s.xyz_le for s in sec])
    lengths = np.linalg.norm(np.diff(edges[:, 1:], axis=0), axis=1)
    counts = np.maximum(3, np.round(40 * lengths / lengths.sum())).astype(int)
    for i, s in enumerate(sec[:-1]):
        s.analysis_specific_options[asb.AVL] = dict(spanwise_resolution=int(counts[i]), spanwise_spacing="uniform")
    return asb.Airplane(name="fw", wings=[w], xyz_ref=[0, 0, 0])


REF = build(fins=False).wings[0]
MAC, S, B = REF.mean_aerodynamic_chord(), REF.area(), REF.span()


def op(alpha, beta=0.0):
    return asb.OperatingPoint(atmosphere=ATM, velocity=CRUISE_MS, alpha=alpha, beta=beta)


def setref(ap, xref):
    ap.xyz_ref, ap.s_ref, ap.c_ref, ap.b_ref = [xref, 0, 0], S, MAC, B
    return ap


def scalar(r, k):
    return float(np.ravel(r[k])[0])


def main(work):
    def avl(ap, alpha=3.0, beta=0.0):
        return asb.AVL(airplane=ap, op_point=op(alpha, beta), xyz_ref=ap.xyz_ref, timeout=20,
                       avl_command=AVL_CMD, working_directory=tempfile.mkdtemp(dir=work)).run()

    def ll(ap, alpha, beta=0.0, res=2):
        return asb.LiftingLine(airplane=ap, op_point=op(alpha, beta), spanwise_resolution=res).run()

    def vlm(ap, alpha, beta=0.0):
        return asb.VortexLatticeMethod(airplane=ap, op_point=op(alpha, beta),
                                       spanwise_resolution=6, chordwise_resolution=8).run()

    out = dict(MAC=MAC, S=S, b=B)
    # Neutral points (independent of the reference point).
    for fins in (True, False):
        out[f"avl_Xnp_fins_{fins}"] = float(avl(setref(build(fins=fins), 0.10))["Xnp"])

    def np_from(run):
        (cl1, cm1), (cl3, cm3) = [(scalar(r, "CL"), scalar(r, "Cm")) for r in (run(1.0), run(5.0))]
        if not all(map(math.isfinite, (cl1, cm1, cl3, cm3))):
            return "non-finite result"
        return dict(xnp=-(cm3 - cm1) / (cl3 - cl1) * MAC, CL_1=cl1, CL_5=cl3)

    for fins in (True, False):
        ap = setref(build(fins=fins), 0.0)
        for res in LL_RESOLUTIONS:
            try:
                out[f"LL_np_fins_{fins}_res{res}"] = np_from(lambda a: ll(ap, a, res=res))
            except Exception as e:  # noqa: BLE001 - record solver failures
                out[f"LL_np_fins_{fins}_res{res}"] = repr(e)[:200]
        out[f"VLM_np_fins_{fins}"] = np_from(lambda a: vlm(ap, a))

    xcg = out["avl_Xnp_fins_True"] - 0.08 * MAC
    out["xcg"] = xcg
    # Lateral-directional derivatives about the CG, all three solvers.
    for fins in (True, False):
        ap = setref(build(fins=fins), xcg)
        r = avl(ap)
        out[f"AVL_beta_fins_{fins}"] = dict(Cnb=float(r["Cnb"]), Clb=float(r["Clb"]))
        for name, run in (("LL", lambda a, b: ll(ap, a, b)), ("VLM", lambda a, b: vlm(ap, a, b))):
            r0, r1 = run(3, 0), run(3, 2)
            out[f"{name}_beta_fins_{fins}"] = dict(
                Cnb=(scalar(r1, "Cn") - scalar(r0, "Cn")) / math.radians(2),
                Clb=(scalar(r1, "Cl") - scalar(r0, "Cl")) / math.radians(2))

    # Fins-off lifting-line elevon slope across meshes (fins on breaks above 4).
    for res in (4, 16):
        cms = [scalar(ll(setref(build(fins=False, elev=d), xcg), 3.0, res=res), "Cm") for d in (-5.0, 5.0)]
        out[f"LL_fins_False_res{res}_Cm_per_elevon_deg"] = (cms[1] - cms[0]) / 10.0

    # Elevon effectiveness and trim at cruise CL, CG at 8 % margin.
    cl_cruise = MASS_KG * 9.81 / (0.5 * float(ATM.density()) * CRUISE_MS**2 * S)
    out["CL_cruise"] = cl_cruise
    for name in ("AVL", "LL"):
        pts = []
        for d in (-6.0, 0.0, 6.0):
            ap = setref(build(elev=d), xcg)
            for a in (2.0, 5.0):
                r = avl(ap, a) if name == "AVL" else ll(ap, a)
                pts.append((a, d, scalar(r, "CL"), scalar(r, "Cm")))
        p = np.array(pts)
        design = np.c_[np.ones(len(p)), p[:, 0], p[:, 1]]
        kcl = np.linalg.lstsq(design, p[:, 2], rcond=None)[0]
        kcm = np.linalg.lstsq(design, p[:, 3], rcond=None)[0]
        a_t, d_t = np.linalg.solve([[kcl[1], kcl[2]], [kcm[1], kcm[2]]], [cl_cruise - kcl[0], -kcm[0]])
        out["trim_" + name] = dict(alpha=float(a_t), elevon_deg=float(d_t), CLa=float(kcl[1]),
                                   CLd=float(kcl[2]), Cma=float(kcm[1]), Cmd=float(kcm[2]),
                                   Cm0=float(kcm[0]), fit_alpha=[2.0, 5.0], fit_elevon=[-6.0, 6.0])
    return out


def cant_sweep(work, cants=(30, 45, 60, 75, 84, 89), length=0.0905):
    """AVL Cn_beta and Cl_beta about the baseline CG for the same fin at other cants.

    The fin keeps its blend section and its length; only the top section moves
    round the blend, so a lower cant gives a shorter, wider fin. Cant is from
    the horizontal (90 deg is vertical)."""
    def avl(ap, xref):
        setref(ap, xref)
        return asb.AVL(airplane=ap, op_point=op(3.0), xyz_ref=ap.xyz_ref, timeout=20,
                       avl_command=AVL_CMD, working_directory=tempfile.mkdtemp(dir=work)).run()

    def with_cant(cant):
        return _fin_at(build(fins=True), cant, length)

    xcg = float(avl(build(fins=True), 0.10)["Xnp"]) - 0.08 * MAC
    out = {"xcg": xcg}
    for cant in cants:
        r = avl(with_cant(cant), xcg)
        span = 2 * max(x.xyz_le[1] for x in with_cant(cant).wings[0].xsecs)
        out[f"cant_{cant}"] = dict(Cnb=float(r["Cnb"]), Clb=float(r["Clb"]), projected_span_m=span)
    out["fins_off"] = dict(Cnb=float(avl(build(fins=False), xcg)["Cnb"]))
    return out


def _fin_at(ap, cant, length=0.0905):
    """Move the fin's top section round its blend section to the given cant (from the
    horizontal; negative points the fin down), keeping the fin's length."""
    blend, top = ap.wings[0].xsecs[-2], ap.wings[0].xsecs[-1]
    top.xyz_le = [top.xyz_le[0], blend.xyz_le[1] + length * math.cos(math.radians(cant)),
                  blend.xyz_le[2] + length * math.sin(math.radians(cant))]
    return ap


def fin_variants(work, cant=75.0):
    """AVL derivatives about the baseline CG at the cruise CL, for fin direction and section.

    The fin is the same 90 mm fin at the given cant: pointing up or down, and with a
    symmetric NACA 0008 or a NACA 4408 whose camber faces inboard or outboard. Each case
    runs at the elevon-neutral angle that gives the cruise CL. spiral_criterion is
    Cl_beta * Cn_r - Cn_beta * Cl_r: positive means a stable spiral."""
    def avl(ap, xref, alpha):
        setref(ap, xref)
        return asb.AVL(airplane=ap, op_point=op(alpha), xyz_ref=ap.xyz_ref, timeout=20,
                       avl_command=AVL_CMD, working_directory=tempfile.mkdtemp(dir=work)).run()

    def flipped(name):
        coordinates = asb.Airfoil(name).coordinates.copy()
        coordinates[:, 1] *= -1
        return asb.Airfoil(name=name + "-flipped", coordinates=coordinates[::-1])

    cl_cruise = MASS_KG * 9.81 / (0.5 * float(ATM.density()) * CRUISE_MS**2 * S)
    xcg = float(avl(build(fins=True), 0.10, 3.0)["Xnp"]) - 0.08 * MAC
    out = {"xcg": xcg, "CL_cruise": cl_cruise, "fin_cant_deg": cant}
    cases = {"up_symmetric": (cant, asb.Airfoil("naca0008")),
             "down_symmetric": (-cant, asb.Airfoil("naca0008")),
             "up_camber_inboard": (cant, asb.Airfoil("naca4408")),
             "up_camber_outboard": (cant, flipped("naca4408"))}
    for label, (fin_cant, airfoil) in cases.items():
        def make():
            ap = _fin_at(build(fins=True), fin_cant)
            for section in ap.wings[0].xsecs[-2:]:
                section.airfoil = airfoil
            return ap
        lo, hi = avl(make(), xcg, 2.0), avl(make(), xcg, 8.0)
        alpha = 2.0 + 6.0 * (cl_cruise - float(lo["CL"])) / (float(hi["CL"]) - float(lo["CL"]))
        r = avl(make(), xcg, alpha)
        r_lo, r_hi = avl(make(), xcg, alpha - 2.5), avl(make(), xcg, alpha + 2.5)
        d = {k: float(r[k]) for k in ("CL", "Cm", "Cnb", "Clb", "Cnr", "Clr", "Clp", "Cnp")}
        d["alpha_deg"] = alpha
        d["dCm_dCL"] = (float(r_hi["Cm"]) - float(r_lo["Cm"])) / (float(r_hi["CL"]) - float(r_lo["CL"]))
        d["Clb_over_Cnb"] = d["Clb"] / d["Cnb"]
        d["spiral_criterion"] = d["Clb"] * d["Cnr"] - d["Cnb"] * d["Clr"]
        out[label] = d
    return out


if __name__ == "__main__":
    work = tempfile.mkdtemp(prefix="fw-probe-", dir=str(Path.home()))
    try:
        run = cant_sweep if "--cant-sweep" in sys.argv else fin_variants if "--fin-variants" in sys.argv else main
        print(json.dumps(run(work), indent=1))
    finally:
        shutil.rmtree(work, ignore_errors=True)
