"""Write geometry.json (NACA Report 678), geometry-vtail.json (NACA TN 1478) and airfoils/*.dat.

Every number typed here is a printed value in inches or degrees unless its provenance says otherwise.
Run from the repository root: .venv/bin/python docs/studies/tailed-tunnel/source/build_geometry.py
"""
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
INCH = 0.0254

# ---------------------------------------------------------------- airfoils

# NACA Report 824, p. 82: x and half thickness, percent chord.
X_65 = [0, .5, .75, 1.25, 2.5, 5, 7.5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100]
Y_65_008 = [0, .627, .756, .945, 1.267, 1.745, 2.118, 2.432, 2.931, 3.312, 3.599, 3.805, 3.938, 3.998, 3.974, 3.857,
            3.638, 3.337, 2.971, 2.553, 2.096, 1.617, 1.131, .664, .252, 0]
Y_65_010 = [0, .772, .932, 1.169, 1.574, 2.177, 2.647, 3.040, 3.666, 4.143, 4.503, 4.760, 4.924, 4.996, 4.963, 4.812,
            4.530, 4.146, 3.682, 3.156, 2.584, 1.987, 1.385, .810, .306, 0]
LE_RADIUS = {"65-008": 0.434, "65-010": 0.687}


def naca4_half_thickness(x, t):
    """NACA Report 460 equation. The trailing edge is open by 0.0021 t/0.2 per side."""
    return t / 0.2 * (0.2969 * np.sqrt(x) - 0.1260 * x - 0.3516 * x**2 + 0.2843 * x**3 - 0.1015 * x**4)


def tabulated_half_thickness(x, y_percent):
    """Interpolate in sqrt(x), where a round nose is smooth."""
    from scipy.interpolate import CubicSpline
    s = np.sqrt(np.array(X_65) / 100)
    return CubicSpline(s, np.array(y_percent) / 100)(np.sqrt(x))


def contour(half_thickness, camber_cl=0.0, flat_from=None, n=81):
    """TE-upper-LE-lower-TE. camber_cl is the design lift of a NACA a = 1.0 mean line.

    flat_from replaces both surfaces aft of that chord fraction by straight lines to the trailing edge.
    """
    x = 0.5 * (1 - np.cos(np.linspace(0, np.pi, n)))
    if flat_from is not None:
        x[np.argmin(abs(x - flat_from))] = flat_from
    y = half_thickness(x)
    inner = np.clip(x, 1e-9, 1 - 1e-9)
    zc = -camber_cl / (4 * np.pi) * ((1 - inner) * np.log(1 - inner) + inner * np.log(inner))
    zc[[0, -1]] = 0
    # Report 824 caps the slope at the nose by the value at 0.5 percent chord.
    slope_x = np.clip(x, 0.005, 0.995)
    theta = np.arctan(camber_cl / (4 * np.pi) * (np.log(1 - slope_x) - np.log(slope_x)))
    upper = np.c_[x - y * np.sin(theta), zc + y * np.cos(theta)]
    lower = np.c_[x + y * np.sin(theta), zc - y * np.cos(theta)]
    if flat_from is not None:
        for side in (upper, lower):
            k = int(np.argmin(abs(x - flat_from)))
            side[k:, 1] = np.interp(side[k:, 0], [side[k, 0], side[-1, 0]], [side[k, 1], side[-1, 1]])
    return np.vstack([upper[::-1], lower[1:]])


def loft(root, tip, eta):
    """Contour part way out when straight lines join equal chord fractions of the 678 root and tip sections."""
    a, b = (1 - eta) * ROOT_C, eta * TIP_C
    return (a * root + b * tip) / (a + b)


def write_airfoils():
    out = HERE / "airfoils"
    out.mkdir(exist_ok=True)
    f008 = lambda x: tabulated_half_thickness(x, Y_65_008)
    f010 = lambda x: tabulated_half_thickness(x, Y_65_010)
    contours = {
        "naca0018": contour(lambda x: naca4_half_thickness(x, 0.18)),
        "naca0009": contour(lambda x: naca4_half_thickness(x, 0.09)),
        "naca65-008": contour(f008),
        "naca65-008-flat80": contour(f008, flat_from=0.80),
        "naca65-110": contour(f010, camber_cl=0.1),
        "naca65-110-flat80": contour(f010, camber_cl=0.1, flat_from=0.80),
        "naca65-110-flat85": contour(f010, camber_cl=0.1, flat_from=0.85),
    }
    for eta in WING_ETA[1:-1]:
        contours[lofted_name(eta)] = loft(contours["naca0018"], contours["naca0009"], eta)
    for name, xy in contours.items():
        np.savetxt(out / f"{name}.dat", xy, fmt="%.6f", header=name, comments="")
    return contours


# ---------------------------------------------------------------- helpers

def m(values_in):
    return [round(float(v) * INCH, 7) for v in values_in]


def section(x_le, y, z, chord, airfoil, twist=0.0):
    return {"le_m": m([x_le, y, z]), "chord_m": round(chord * INCH, 7), "twist_deg": twist, "airfoil": f"airfoils/{airfoil}.dat"}


def prov(value, units, page, where, how, uncertainty):
    return {"value_as_printed": value, "units": units, "page": page, "figure_or_table": where, "how": how, "uncertainty": uncertainty}


# ---------------------------------------------------------------- Report 678, conventional tail
# Origin: fuselage station 0 on the fuselage axis. The nose is at station -0.156 in.

ROOT_C, TIP_C, SPAN = 6.667, 3.333, 30.0
C_REF, S_REF = 5.0, 150.0
WING_ETA = (0, 0.25, 0.5, 0.75, 1)
X_QC = 5.0                     # one quarter of the 20.000 in from station 0 to the tail
TAIL_END = 20.0
TAIL_SEMISPAN, TAIL_Y1_ROOT = 5.51, 1.403
PIVOT_X = TAIL_END - 2.323
BODY = [(-0.156, 0), (0, .772), (.25, 1.242), (.5, 1.572), (1, 2.044), (2, 2.650), (4, 3.238), (6, 3.410), (8, 3.440),
        (10, 3.406), (12, 3.268), (14, 2.990), (16, 2.516), (17, 2.170), (18, 1.698), (19, 1.000), (19.5, .548), (20, 0)]


def ellipse_tail_sections(fin=False):
    """Chord 0.45c behind and 0.55c ahead of a straight line normal to the axis. Finite chord at the last station."""
    span = [0, 1, 2, 3, 3.6, 4.1, 4.5, 4.8, 5.05, 5.25, 5.38, 5.46]
    line = TAIL_END - TAIL_Y1_ROOT
    rows = []
    for s in span:
        c = TAIL_Y1_ROOT / 0.45 * np.sqrt(1 - (s / TAIL_SEMISPAN) ** 2)
        rows.append(section(line - 0.55 * c, 0 if fin else s, s if fin else 0, c, "naca0009"))
    return rows


def lofted_name(eta):
    return f"wing678-eta{round(100 * eta):03d}"


def wing(name, z):
    """The inner sections carry the true thickness, so a code that interpolates t/c linearly stays close to the wing."""
    rows = []
    for eta in WING_ETA:
        c = ROOT_C + eta * (TIP_C - ROOT_C)
        rows.append(section(X_QC - c / 4, eta * SPAN / 2, z, c, {0: "naca0018", 1: "naca0009"}.get(eta) or lofted_name(eta)))
    return {"name": name, "symmetric": True, "sections": rows,
            "incidence_pivot_m": m([X_QC, 0, z]), "tip": "not stated; drawn square in plan", "control": None}


def configuration(name, report_id, surfaces, body, z_wing, incidence=None, omitted=(), wing_setting=0):
    """The report measures alpha from the wing chord, which differs from the body axis when the wing is set at an angle."""
    return {"name": name, "report_id": report_id, "surfaces": surfaces, "body": body,
            "incidence_deg": incidence or {}, "report_alpha_minus_body_alpha_deg": wing_setting, "moment_point_m": m([X_QC, 0, z_wing]), "report_features_not_modelled": list(omitted)}


def report_678():
    z = 0.22 * C_REF
    fillet = "tapered plaster wing-root fillets"
    small = "very small fillets at the tail root"
    struts = "two support struts and a sting under the wing"
    H, F = "htail", "fin"
    configs = [
        configuration("wing_alone", "wing alone", ["wing_mid"], False, 0, omitted=[struts]),
        configuration("body_alone", "round fuselage alone", [], True, 0, omitted=["fuselage mounting"]),
        configuration("mid_tail_off_no_fillet", "186", ["wing_mid"], True, 0, omitted=[struts]),
        configuration("mid_set4_tail_off_no_fillet", "321", ["wing_mid"], True, 0, {"wing_mid": 4}, [struts], 4),
        configuration("mid_set4_tail_fin_0_no_fillet", "322", ["wing_mid", H, F], True, 0, {"wing_mid": 4, H: 4}, [small, struts], 4),
        configuration("mid_set4_tail_fin_-4_no_fillet", "323", ["wing_mid", H, F], True, 0, {"wing_mid": 4, H: 0}, [small, struts], 4),
        configuration("mid_tail_off", "230", ["wing_mid"], True, 0, omitted=[fillet, struts]),
        configuration("mid_tail_0", "325", ["wing_mid", H], True, 0, {H: 0}, [fillet, small, struts]),
        configuration("mid_tail_fin_0", "314", ["wing_mid", H, F], True, 0, {H: 0}, [fillet, small, struts]),
        configuration("mid_tail_fin_-4", "315", ["wing_mid", H, F], True, 0, {H: -4}, [fillet, small, struts]),
        configuration("high_tail_off", "306", ["wing_high"], True, z, omitted=[fillet, struts]),
        configuration("high_tail_0", "312", ["wing_high", H], True, z, {H: 0}, [fillet, small, struts]),
        configuration("high_tail_-4", "326", ["wing_high", H], True, z, {H: -4}, [fillet, small, struts]),
        configuration("high_tail_+4", "327", ["wing_high", H], True, z, {H: 4}, [fillet, small, struts]),
        configuration("low_tail_off", "307", ["wing_low"], True, -z, omitted=[fillet, struts]),
        configuration("low_tail_0", "313", ["wing_low", H], True, -z, {H: 0}, [fillet, small, struts]),
        configuration("low_tail_-4", "328", ["wing_low", H], True, -z, {H: -4}, [fillet, small, struts]),
        configuration("low_tail_+4", "330", ["wing_low", H], True, -z, {H: 4}, [fillet, small, struts]),
        configuration("low_tail_off_no_fillet", "187", ["wing_low"], True, -z, omitted=[struts]),
        configuration("low_tail_-4_no_fillet", "329", ["wing_low", H], True, -z, {H: -4}, [small, struts]),
    ]
    reynolds, speed = 3.1e6, 21.3
    nu = speed * C_REF * INCH / reynolds
    return {
        "case": "NACA Report 678: tapered wing, round fuselage, elliptical tail, three tail settings",
        "report": "NACA Report 678 (Sherman, 1939). Wing and fuselage from NACA Report 540 (Jacobs and Ward, 1935).",
        "axes": "x aft from fuselage station 0, y starboard, z up. Station 0 is 0.156 in behind the nose.",
        "reference": {"area_m2": round(S_REF * INCH**2, 8), "chord_m": C_REF * INCH, "span_m": SPAN * INCH, "moment_point_m": m([X_QC, 0, 0])},
        "flow": {"speed_m_s": speed, "density_kg_m3": 22.3, "kinematic_viscosity_m2_s": float(f"{nu:.4g}"), "reynolds_mac": reynolds,
                 "reynolds_chord_m": C_REF * INCH, "mach": 0.06},
        "wall_interference": {
            "tunnel": "closed circular throat, 60 in diameter; no correction applied to any published lift, angle or moment",
            "wing_upwash_deg_per_CL": 0.380, "wing_source": "Report 416 p. 312: alpha = alpha_T + 57.3 CL S / (2 pi D^2)",
            "extra_upwash_at_tail_deg_per_CL": 0.16, "extra_upwash_at_tail_range": [0.13, 0.17],
            "tail_source": "Computed for a circular tunnel two ways, by ../geometry-review/wall_upwash.py and by the closed form in check_geometry.py: 0.15 at the tail quarter chord, 0.17 at three-quarter chord. The low end is the square-tunnel chart, Report 547 fig. 15",
            "extra_upwash_at_wing_three_quarter_chord_deg_per_CL": 0.03},
        "zero_lift_offset_deg": {"value": 0.25, "basis": "The symmetrical combinations 314 and 325 lift at zero angle, by about this much. Compare slopes and increments, or fit an intercept"},
        "surfaces": [
            wing("wing_mid", 0.0), wing("wing_high", z), wing("wing_low", -z),
            {"name": H, "symmetric": True, "sections": ellipse_tail_sections(), "incidence_pivot_m": m([PIVOT_X, 0, 0]),
             "tip": "elliptical planform, chord goes to zero at 5.51 in; model stops at 5.46 in", "control": None},
            {"name": F, "symmetric": False, "sections": ellipse_tail_sections(fin=True), "incidence_pivot_m": None,
             "tip": "same panel as one side of the horizontal tail", "control": None}],
        "body": {"stations": [{"x_m": m([x])[0], "z_m": 0.0, "width_m": m([d])[0], "height_m": m([d])[0]} for x, d in BODY]},
        "configurations": configs,
        "sensitivities": [
            {"what": "wing quarter-chord station", "nominal_in": 5.0, "low_in": 4.95, "high_in": 5.05,
             "basis": "Report 540 measures the quarter point from station 0, and its fig. 1 scales to 5.00. Report 678 says 'quarter-length point', which from the nose would be 4.883; the drawing rules that out. Move the wing and the moment point together, the tail stays put."},
            {"what": "wing dihedral", "nominal_deg": 0.0, "low_deg": -0.5, "high_deg": 0.5, "basis": "never stated; the front-view sketches in Report 678 table V are straight"},
            {"what": "horizontal tail x", "nominal_in": 0.0, "low_in": -0.03, "high_in": 0.03, "basis": "assumed model tolerance; both drawings put the trailing edge at the fuselage tip"},
            {"what": "tail setting", "nominal_deg": 0.0, "low_deg": -0.1, "high_deg": 0.1, "basis": "assumed; the report gives no setting tolerance"},
            {"what": "high and low wing height k/c", "nominal": 0.22, "low": 0.215, "high": 0.225, "basis": "printed rounding"}],
        "provenance": {
            "reference.area_m2": prov("150", "sq in", "678 p. 1 and 3; 540 p. 3", "text", "printed", "exact by definition"),
            "reference.chord_m": prov("5", "in", "678 p. 3", "text: 'the mean chord of 5 inches'", "printed", "exact by definition. This is S/b, not the 5.185 in aerodynamic mean chord"),
            "reference.span_m": prov("30.00", "in", "540 p. 19", "fig. 18", "printed", "0.005 in"),
            "reference.moment_point_m": prov("quarter-chord axis of the wing", "", "540 p. 8; 678 p. 4", "text", "derived", "x: 0.05 in. Moves with the wing, so every configuration carries its own moment_point_m"),
            "flow.reynolds_mac": prov("approximately 3,100,000", "", "678 p. 2", "text", "printed", "about 3 percent; based on the 5 in chord"),
            "flow.speed_m_s": prov("69.7 ft/s at 3,090,000 and 20.5 atm", "", "627 p. 9", "fig. 18", "derived", "3 percent; an earlier test of this wing alone, scaled to 3,100,000"),
            "flow.density_kg_m3": prov("20.5 atm", "", "627 p. 9", "fig. 18", "assumed", "10 percent; tank temperature near 45 C assumed to match Re. No effect on inviscid coefficients"),
            "flow.mach": prov("", "", "", "", "derived", "0.005"),
            "surfaces.wing_*.sections.chord_m": prov("6.667 and 3.333", "in", "540 p. 19", "fig. 18", "printed", "0.0005 in"),
            "surfaces.wing_*.sections.le_m.x": prov("1.667 and 0.833 ahead of the line of quarter-chord points", "in", "540 p. 19", "fig. 18", "printed", "0.0005 in relative to the quarter-chord line"),
            "surfaces.wing_*.sections.le_m.x origin": prov("d/c = 0; quarter point is 'one-quarter of the distance from the zero station to the tail'", "", "678 table V; 540 p. 7", "text", "derived", "0.05 in, scaled from 540 fig. 1"),
            "surfaces.wing_high.sections.le_m.z": prov("k/c = 0.22", "of 5 in", "678 p. 9 and 10", "table V", "printed", "0.025 in"),
            "surfaces.wing_low.sections.le_m.z": prov("k/c = -0.22", "of 5 in", "678 p. 9 and 10", "table V", "printed", "0.025 in"),
            "surfaces.wing_*.sections.airfoil": prov("N.A.C.A. 0018 root, 0009 tip; 'straight-line elements were used between corresponding points'", "", "678 p. 1; 540 p. 3; 627 p. 2", "text", "printed", "15.0 percent thick at mid semispan. Linear t/c, 13.5 percent there, is ruled out"),
            "surfaces.wing_*.sections.twist_deg": prov("0", "deg", "627 p. 17", "table I, wing 0018-09", "printed", ""),
            "surfaces.wing_*.dihedral": prov("", "", "", "", "assumed", "0.5 deg, see sensitivities"),
            "surfaces.htail.sections.le_m": prov("y1, y2 table; line of points 0.45c from the trailing edge", "in", "678 p. 2", "fig. 4", "printed", "0.001 in. Built from the ellipse 3.118 sqrt(1 - (x/5.51)^2), which reproduces every printed ordinate"),
            "surfaces.htail.sections.le_m.x origin": prov("trailing edge at the fuselage tail tip", "", "678 p. 2; TN 642 fig. 4", "fig. 4", "derived", "0.03 in"),
            "surfaces.htail.sections.le_m.z": prov("'their location on the fuselage axis'", "", "678 p. 2", "text", "printed", "0.02 in assumed"),
            "surfaces.htail.sections.airfoil": prov("N.A.C.A. 0009", "", "678 p. 2", "fig. 4", "printed", ""),
            "surfaces.htail.incidence_pivot_m": prov("2.323 ahead of the fuselage tail tip", "in", "678 p. 2", "fig. 4", "printed", "0.001 in"),
            "surfaces.fin.sections": prov("'the vertical surface is identical with each of the horizontal surfaces'", "", "678 p. 2", "text", "printed", ""),
            "body.stations": prov("round fuselage diameters", "in", "540 p. 3", "fuselage dimensions table", "printed", "0.001 in"),
            "configurations.incidence_deg": prov("i_s relative to the wing; i_w relative to the body axis", "deg", "678 p. 4, 9, 10", "table V", "printed", "0.1 deg assumed. JSON values are relative to the body axis, so with i_w = 4 the tail value is i_s + 4. No fillets on 186, 187, 321 to 323 and 329: read from the missing remark and the table V diagrams")}}


# ---------------------------------------------------------------- TN 1478, vee tail
# Origin: fuselage nose on the fuselage centre line.

V_ROOT, V_TIP, V_SPAN, V_MAC = 18.56, 9.28, 84.0, 14.43
V_X40 = 45.42
V_HINGE = V_X40 + 42.48
VT_ROOT, VT_TIP, VT_PANEL, VT_APEX_Z = 13.0, 6.5, 24.35, 6.25
FLAP_END = 24.13
# Scaled from fig. 4: station, half width in plan view (mean of both sides), top and bottom in side view without the fairings.
# The tail hides the plan view from station 77 to 91. The 13.75 in maximum diameter is printed and caps the height.
V_BODY = [(0, 0, 0, 0), (2, 1.11, 1.00, -1.06), (4, 2.19, 1.90, -1.86), (6, 3.14, 2.77, -2.74), (8, 3.94, 3.61, -3.50), (10, 4.61, 4.34, -4.17),
          (12.5, 5.30, 5.04, -4.90), (15, 5.84, 5.63, -5.46), (17.5, 6.22, 6.05, -5.98), (20, 6.48, 6.19, -6.30), (25, 6.81, 6.65, -6.64),
          (30, 6.84, 6.85, -6.90), (35, 6.875, 6.83, -6.92), (40, 6.82, 6.86, -6.89), (45, 6.71, 6.80, -6.87), (50, 6.54, 6.61, -6.75),
          (55, 6.32, 6.37, -6.47), (60, 6.01, 6.05, -6.19), (65, 5.57, 5.53, -5.87), (70, 5.00, 5.11, -5.32), (75, 4.29, 4.73, -4.72),
          (77, 3.98, 4.55, -4.48), (85, 2.79, 3.79, -3.50), (92, 1.74, 3.16, -2.56), (93, 1.66, 3.07, -2.48)]


def tn_1478():
    def wing_section(y, airfoil):
        f = y / (V_SPAN / 2)
        c = V_ROOT + f * (V_TIP - V_ROOT)
        return c, airfoil, 2.5 - f * 1.0

    rows = []
    for y, airfoil in ((0, "naca65-110-flat80"), (FLAP_END, "naca65-110-flat80"), (V_SPAN / 2, "naca65-110-flat85")):
        c, name, twist = wing_section(y, airfoil)
        # Twist is about the 40 percent line, so the leading edge rises by 0.4 c sin(twist).
        t = np.radians(twist)
        rows.append(section(V_X40 - 0.4 * c * np.cos(t), y, 0.4 * c * np.sin(t), c, name, round(twist, 5)))

    def panel(dihedral):
        g = np.radians(dihedral)
        return [section(V_HINGE - 0.8 * c, s * np.cos(g), VT_APEX_Z + s * np.sin(g), c, "naca65-008-flat80")
                for s, c in ((0, VT_ROOT), (VT_PANEL, VT_TIP))]

    tails = [{"name": f"vtail_{d}", "symmetric": True, "sections": panel(d), "incidence_pivot_m": m([V_HINGE, 0, VT_APEX_Z]),
              "tip": "rounded within the printed span", "control": {"hinge_fraction": 0.80, "span_fractions": [round(2 / VT_PANEL, 4), 1.0]}}
             for d in (35, 47, 55)]
    omitted = ["dorsal trunk, 0.32 sq ft", "small canopy and belly fairings", "2.00 in panel cut-out at the trunk", "rounded tips", "two wing support struts"]
    configs = [{"name": "tail_off", "report_id": "tail off", "surfaces": ["wing"], "body": True, "incidence_deg": {}, "report_features_not_modelled": omitted[1:]}]
    for d, settings in ((47, (4.5, 0, -5, -9.5)), (35, (0, -5)), (55, (0, -5))):
        for i in settings:
            configs.append({"name": f"vtail{d}_it{i:+g}", "report_id": f"{d} deg vee tail, i_t = {i:g}", "surfaces": ["wing", f"vtail_{d}"], "body": True,
                            "incidence_deg": {f"vtail_{d}": i}, "report_features_not_modelled": omitted})
    speed, nu = 0.35 * 340.3, 0.35 * 340.3 * V_MAC * INCH / 2.82e6
    x_cg = V_X40 - 2.17
    return {
        "case": "NACA TN 1478: complete model with a vee tail at 35, 47 and 55 degrees",
        "report": "NACA TN 1478 (Polhamus and Moss, 1947). Section ordinates from NACA Report 824.",
        "axes": "x aft from the fuselage nose, y starboard, z up from the fuselage centre line.",
        "reference": {"area_m2": round(8.125 * 0.3048**2, 7), "chord_m": round(V_MAC * INCH, 6), "span_m": V_SPAN * INCH, "moment_point_m": m([x_cg, 0, 0])},
        "flow": {"speed_m_s": round(speed, 1), "density_kg_m3": 1.12, "kinematic_viscosity_m2_s": float(f"{nu:.4g}"), "reynolds_mac": 2.82e6, "mach": 0.35},
        "surfaces": [{"name": "wing", "symmetric": True, "sections": rows, "incidence_pivot_m": m([V_X40, 0, 0]), "tip": "slightly rounded within the printed span",
                      "control": None}] + tails,
        "body": {"stations": [{"x_m": m([x])[0], "z_m": m([(top + bottom) / 2])[0], "width_m": m([2 * r])[0], "height_m": m([top - bottom])[0]}
                              for x, r, top, bottom in V_BODY]},
        "not_safe_to_compare": ["Absolute zero-lift angle: MR L6D12 fig. 6(a) reads about 0.07 more lift than TN 1478 with the tail off at the same angle, about 0.8 deg, on the same wing and body"],
        "tail_off_wall_correction": {
            "status": "unproven, probably not applied", "readings": ["Cm as plotted", "Cm as plotted, less 0.0222 CL"],
            "basis": "TN 1478 p. 5 prints Cm = Cm_m + 0.0222 CL_m with no exception for tail-off data. The method it cites, ARR L5G31 equation 6, is proportional to stabilizer effectiveness, so it should be zero without a tail"},
        "configurations": configs,
        "sensitivities": [
            {"what": "stabilizer pivot x", "nominal_in": V_HINGE, "low_in": 77.5, "high_in": 93.0, "basis": "not stated in TN 1478 or MR L6D12"},
            {"what": "stabilizer pivot z", "nominal_in": VT_APEX_Z, "low_in": 0.0, "high_in": VT_APEX_Z, "basis": "not stated"},
            {"what": "vee-tail apex height", "nominal_in": 6.25, "low_in": 6.0, "high_in": 6.5, "basis": "printed for the 47 degree tail only; drawing scales within 0.1 in"},
            {"what": "wing height", "nominal_in": 0.0, "low_in": -0.3, "high_in": 0.3, "basis": "no printed dimension; both views draw the wing on the centre line"},
            {"what": "wing twist law", "nominal": "linear, 2.5 to 1.5 deg", "alternative": "straight-line elements between the end sections", "basis": "only the end settings are printed"},
            {"what": "section aft of the hinge lines", "nominal": "flat-sided", "alternative": "true 65-series cusp", "basis": "printed as flat-sided; the .dat files without -flat are the alternative"},
            {"what": "tail setting", "nominal_deg": 0.0, "low_deg": -0.1, "high_deg": 0.1, "basis": "assumed"},
            {"what": "body half width and half height", "nominal_in": 0.0, "low_in": -0.45, "high_in": 0.45, "basis": "scaled from fig. 4, whose plan and side views disagree by up to this much"}],
        "provenance": {
            "reference.area_m2": prov("8.125", "sq ft", "21", "fig. 4", "printed", ""),
            "reference.chord_m": prov("14.43 (1.202 ft)", "in", "21; 5", "fig. 4; text", "printed", ""),
            "reference.span_m": prov("84.00", "in", "21", "fig. 4", "printed", ""),
            "reference.moment_point_m": prov("2.17 ahead of the 40 percent chord line, 25 percent M.A.C.", "in", "21; 8", "fig. 4; text", "printed", "0.01 in in x. Height is drawn on the centre line, not dimensioned: 0.2 in"),
            "flow.mach": prov("0.35 at 165.2 lb/sq ft", "", "5", "table", "printed", "above the 0.3 asked for; the flap-neutral runs exist only at this speed"),
            "flow.reynolds_mac": prov("2.82 x 10^6", "", "5", "table", "printed", ""),
            "flow.speed_m_s": prov("", "", "", "", "derived", "3 percent, sea-level speed of sound assumed"),
            "flow.density_kg_m3": prov("165.2 lb/sq ft", "", "5", "table", "derived", "4 percent"),
            "surfaces.wing.sections.chord_m": prov("18.56 and 9.28", "in", "21", "fig. 4", "printed", "0.005 in"),
            "surfaces.wing.sections.le_m.x": prov("45.42 to the straight, unswept 40 percent chord line", "in", "21", "fig. 4", "printed", "0.005 in. MR L6D12 fig. 4 prints the same for this model, and RM L8G29a fig. 2 puts the c.g. of another quarter-scale model at 43.25. The plan view, drawn 2.3 in further forward, is wrong"),
            "surfaces.wing.sections.le_m.z": prov("", "", "21", "fig. 4", "scaled from drawing", "0.3 in"),
            "surfaces.wing.sections.twist_deg": prov("2.5 root chord, 1.5 tip chord", "deg", "21", "fig. 4", "printed", "0.05 deg; linear variation assumed"),
            "surfaces.wing.sections.airfoil": prov("NACA 65-110 (a = 1.0), root and tip", "", "21", "fig. 4", "printed", "flat-sided aft of 80 percent (flaps) and 85 percent (ailerons), p. 4"),
            "surfaces.wing.dihedral": prov("", "", "21", "fig. 4", "assumed", "none printed; the front view is straight"),
            "surfaces.vtail_*.sections.chord_m": prov("13.00 and 6.50", "in", "22", "fig. 5", "printed", "0.005 in"),
            "surfaces.vtail_*.sections.le_m.x": prov("hinge line 42.48 behind the wing 40 percent line; 10.40 and 5.20 from hinge to leading edge", "in", "21; 22", "figs. 4 and 5", "printed", "0.005 in"),
            "surfaces.vtail_*.sections.le_m.yz": prov("panel length 24.35 from the apex; apex 6.25 above the centre line; dihedral 35, 47, 55", "in, deg", "21; 22", "figs. 4 and 5", "printed", "same apex assumed for 35 and 55 degrees"),
            "surfaces.vtail_*.sections.airfoil": prov("NACA 65-008, flat-sided aft of the hinge", "", "4; 22", "text; fig. 5", "printed", ""),
            "surfaces.vtail_*.incidence_pivot_m": prov("", "", "", "", "assumed", "see sensitivities"),
            "surfaces.vtail_*.control": prov("20 percent chord, sealed gap", "", "4; 22", "text; fig. 5", "printed", ""),
            "body.stations": prov("length 93.00, diameter 13.75", "in", "21", "fig. 4", "scaled from drawing", "0.45 in in half width and half height; width from the plan view, height from the side view"),
            "configurations.incidence_deg": prov("i_t of the line of intersection of the panels, relative to the fuselage centre line", "deg", "3; 28 to 30", "figs. 11 to 13", "printed", "0.1 deg assumed")}}


if __name__ == "__main__":
    write_airfoils()
    for name, data in (("geometry.json", report_678()), ("geometry-vtail.json", tn_1478())):
        (HERE / name).write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
