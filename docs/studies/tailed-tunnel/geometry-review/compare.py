"""Compare the builder's geometry, contours and measurements with the reviewer's own readings.

Reads independent.csv and independent-points.csv (written before source/ was opened) and writes comparison.csv.
usage, from the repository root: .venv/bin/python docs/studies/tailed-tunnel/geometry-review/compare.py
"""
import csv
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "source"
IN = 0.0254
rows = []


def add(case, item, mine, theirs, unit, tolerance, note=""):
    if isinstance(mine, str) or isinstance(theirs, str):
        ok, diff = str(mine) == str(theirs), ""
    else:
        diff = round(float(theirs) - float(mine), 5)
        ok = abs(diff) <= tolerance + 1e-9
        mine, theirs = round(float(mine), 5), round(float(theirs), 5)
    rows.append([case, item, mine, theirs, unit, diff, tolerance, "ok" if ok else "DIFFERS", note])


mine = {(r["case"], r["item"]): r for r in csv.DictReader(open(HERE / "independent.csv", encoding="utf-8"))}
val = lambda c, k: float(mine[c, k]["value"])
unc = lambda c, k: float(mine[c, k]["uncertainty"] or 0)


def simple(case, key, theirs, unit, extra=0.0, note=""):
    add(case, key, val(case, key), theirs, unit, max(unc(case, key), extra), note)


def load(name):
    return json.loads((SRC / name).read_text())


def surf(g, name):
    s = next(x for x in g["surfaces"] if x["name"] == name)
    le = np.array([q["le_m"] for q in s["sections"]]) / IN
    c = np.array([q["chord_m"] for q in s["sections"]]) / IN
    t = np.array([q["twist_deg"] for q in s["sections"]])
    return s, le, c, t


def rotate(points, pivot, deg):
    """Nose up is positive: x aft, z up."""
    a, p = np.radians(deg), np.asarray(points, float) - pivot
    return np.c_[p[:, 0] * np.cos(a) + p[:, 2] * np.sin(a), p[:, 1], -p[:, 0] * np.sin(a) + p[:, 2] * np.cos(a)] + pivot


def span_of(le):
    return np.r_[0, np.cumsum(np.hypot(np.diff(le[:, 1]), np.diff(le[:, 2])))]


# ------------------------------------------------------------------ Report 678
g = load("geometry.json")
S, C = g["reference"]["area_m2"] / IN**2, g["reference"]["chord_m"] / IN
simple("678", "wing_area", S, "in^2")
simple("678", "wing_span", g["reference"]["span_m"] / IN, "in")
simple("678", "ref_chord", C, "in")
_, le, c, tw = surf(g, "wing_mid")
simple("678", "wing_root_chord", c[0], "in")
simple("678", "wing_tip_chord", c[-1], "in")
add("678", "planform area from chords", 150, 2 * np.trapezoid(c, span_of(le)), "in^2", .05)
qc = le[:, 0] + c / 4
simple("678", "wing_root_le_ahead_of_qc_line", qc[0] - le[0, 0], "in")
simple("678", "wing_tip_le_ahead_of_qc_line", qc[-1] - le[-1, 0], "in")
simple("678", "wing_sweep_quarter_chord", np.degrees(np.arctan2(qc[-1] - qc[0], 15)), "deg")
add("678", "wing_dihedral", 0, np.degrees(np.arctan2(le[-1, 2] - le[0, 2], 15)), "deg", .5, "not stated; 0 scaled from the table V sketches")
add("678", "wing twist", 0, tw[-1] - tw[0], "deg", .1, "Report 627 table I: aerodynamic twist 0 for this wing")
simple("678", "moment_point_x_station", g["reference"]["moment_point_m"][0] / IN, "in")
_, le, c, tw = surf(g, "htail")
simple("678", "tail_span", 2 * le[-1, 1], "in", note="builder stops the ellipse at 5.46 in to avoid a zero chord")
simple("678", "tail_area", 2 * np.trapezoid(c, le[:, 1]), "in^2", note="straight segments inside the ellipse; 0.5 percent low")
simple("678", "tail_line_d_station", np.mean(le[:, 0] + .55 * c), "in")
add("678", "tail line spread along the span", 0, np.ptp(le[:, 0] + .55 * c), "in", .002)
piv = np.array(next(s for s in g["surfaces"] if s["name"] == "htail")["incidence_pivot_m"]) / IN
simple("678", "tail_pivot_ahead_of_tail_end", 20 - piv[0], "in")
simple("678", "tail_pivot_z", piv[2], "in")
simple("678", "tail_arm_moment_point_to_pivot", piv[0] - g["reference"]["moment_point_m"][0] / IN, "in")
b = np.array([[q["x_m"], q["width_m"], q["height_m"]] for q in g["body"]["stations"]]) / IN
body = {-.156: 0, 0: .772, .25: 1.242, .5: 1.572, 1: 2.044, 2: 2.65, 4: 3.238, 6: 3.41, 8: 3.44, 10: 3.406, 12: 3.268, 14: 2.99, 16: 2.516, 17: 2.17,
        18: 1.698, 19: 1.0, 19.5: .548, 20: 0}
add("678", "body diameters, largest error over 18 stations", 0, max(abs(b[i, 1] - d) + abs(b[i, 0] - x) for i, (x, d) in enumerate(body.items())), "in", .001)
simple("678", "reynolds", g["flow"]["reynolds_mac"], "-")
add("678", "mach from 69.7 ft/s (Report 627 fig. 18, this wing)", 69.7 * .3048 / 345, g["flow"]["mach"], "-", .005)

for cfg in g["configurations"]:
    rid = cfg["report_id"]
    if not rid.isdigit():
        continue
    known = mine.get(("678", "combination_" + rid))
    if known is None:
        known = {"value": "k/c=0; iw=0; fillet=none; tail=none"}  # 186, Report 540 p. 33
    d = dict(x.strip().split("=", 1) for x in known["value"].split(";"))
    k, iw, tail = float(d["k/c"]), float(d["iw"]), d["tail"]
    wing_name = next(s for s in cfg["surfaces"] if s.startswith("wing"))
    _, wle, wc, _ = surf(g, wing_name)
    wp = np.array(next(s for s in g["surfaces"] if s["name"] == wing_name)["incidence_pivot_m"]) / IN
    wq = rotate(np.c_[wle[:, 0] + wc / 4, wle[:, 1:]], wp, cfg["incidence_deg"].get(wing_name, 0))
    mp = np.array(cfg["moment_point_m"]) / IN
    add("678", f"{rid} wing height k", 5 * k, wq[0, 2], "in", .001)
    add("678", f"{rid} moment point to wing quarter-chord axis, x and z", 0, np.hypot(*(wq[0] - mp)[[0, 2]]), "in", .001)
    add("678", f"{rid} wing setting to body", iw, cfg["incidence_deg"].get(wing_name, 0), "deg", 0)
    add("678", f"{rid} report alpha minus body alpha", iw, cfg["report_alpha_minus_body_alpha_deg"], "deg", 0)
    add("678", f"{rid} has horizontal tail", str(tail != "none"), str("htail" in cfg["surfaces"]), "", 0)
    add("678", f"{rid} has fin", str("V" in tail), str("fin" in cfg["surfaces"]), "", 0)
    add("678", f"{rid} fillet flagged", str(d["fillet"] != "none"), str(any("wing-root fillets" in s for s in cfg["report_features_not_modelled"])), "", 0)
    if tail != "none":
        i_s = float(tail.split()[-1])
        add("678", f"{rid} tail setting to body = i_s + i_w", i_s + iw, cfg["incidence_deg"]["htail"], "deg", 0)
        _, hle, hc, _ = surf(g, "htail")
        te = rotate(np.c_[hle[:, 0] + hc, hle[:, 1:]], piv, cfg["incidence_deg"]["htail"])
        nose = rotate(hle, piv, cfg["incidence_deg"]["htail"])
        # The tail angle to the wing chord must come back as i_s.
        ang = np.degrees(np.arctan2(nose[0, 2] - te[0, 2], te[0, 0] - nose[0, 0])) - cfg["incidence_deg"].get(wing_name, 0)
        add("678", f"{rid} tail chord to wing chord, from 3D points", i_s, ang, "deg", 1e-6)

# ------------------------------------------------------------------ TN 1478
v = load("geometry-vtail.json")
simple("1478", "wing_area", v["reference"]["area_m2"] / IN**2, "in^2")
simple("1478", "wing_span", v["reference"]["span_m"] / IN, "in")
simple("1478", "wing_mac", v["reference"]["chord_m"] / IN, "in")
_, le, c, tw = surf(v, "wing")
simple("1478", "wing_root_chord", c[0], "in")
simple("1478", "wing_tip_chord", c[-1], "in")
simple("1478", "wing_incidence_root", tw[0], "deg")
simple("1478", "wing_incidence_tip", tw[-1], "deg")
p40 = np.c_[le[:, 0] + .4 * c * np.cos(np.radians(tw)), le[:, 1], le[:, 2] - .4 * c * np.sin(np.radians(tw))]
simple("1478", "wing_40pct_line_station", p40[0, 0], "in")
simple("1478", "wing_sweep_40pct", np.degrees(np.arctan2(np.ptp(p40[:, 0]), 42)), "deg")
simple("1478", "wing_z", p40[0, 2], "in")
simple("1478", "wing_dihedral", np.degrees(np.arctan2(p40[-1, 2] - p40[0, 2], 42)), "deg", note="Report RM L7L12 table I prints 0 for the airplane")
mp = np.array(v["reference"]["moment_point_m"]) / IN
simple("1478", "cg_ahead_of_40pct", p40[0, 0] - mp[0], "in")
simple("1478", "cg_z", mp[2], "in")
b = np.array([[q["x_m"], q["width_m"], q["height_m"]] for q in v["body"]["stations"]]) / IN
simple("1478", "body_length", b[-1, 0], "in")
simple("1478", "body_max_diameter", b[:, 1].max(), "in")
# Plan-view widths and side-view heights, reviewer's trace of fig. 4 at 400 dpi: (station, inches)
plan = [(6.0, 6.15), (11.6, 10.14), (16.2, 12.05), (20.8, 13.13), (25.5, 13.65), (30.1, 13.71), (56.0, 12.56), (63.4, 11.43), (67.1, 10.73), (70.8, 9.82), (76.4, 8.17),
        (77.3, 7.91), (92.1, 3.44)]
side = [(7.4, 6.73), (11.2, 9.21), (14.9, 11.06), (20.5, 12.56), (25.2, 13.36), (29.8, 13.85), (50.2, 13.33), (55.8, 12.77), (59.5, 12.34), (65.1, 11.37), (70.7, 10.30),
        (74.4, 9.59), (77.2, 8.96), (81.9, 8.03), (85.6, 7.14), (89.3, 6.32), (92.8, 5.50)]
for name, pts in (("plan-view width", plan), ("side-view height", side)):
    for x, d in pts:
        add("1478", f"body {name} at station {x}", d, np.interp(x, b[:, 0], b[:, 2 if "height" in name else 1]), "in", .3, "scaled from fig. 4")
for gam in (35, 47, 55):
    s, le, c, tw = surf(v, f"vtail_{gam}")
    L = span_of(le)
    simple("1478", "vtail_panel_span", L[-1], "in", note=f"{gam} deg")
    simple("1478", "vtail_root_chord", c[0], "in", note=f"{gam} deg")
    simple("1478", "vtail_tip_chord", c[-1], "in", note=f"{gam} deg")
    simple("1478", "vtail_root_le_station", le[0, 0], "in", note=f"{gam} deg")
    simple("1478", "vtail_vertex_z", le[0, 2], "in", note=f"{gam} deg")
    add("1478", f"dihedral {gam}", gam, np.degrees(np.arctan2(le[-1, 2] - le[0, 2], le[-1, 1] - le[0, 1])), "deg", .01)
    add("1478", f"hinge line unswept {gam}", 0, np.ptp(le[:, 0] + .8 * c), "in", .002)
    add("1478", f"tail hinge behind wing 40 percent line {gam}", 42.48, le[0, 0] + .8 * c[0] - p40[0, 0], "in", .01)
    simple("1478", "vtail_area", 2 * np.trapezoid(c, L), "in^2", note=f"{gam} deg; printed chords and span give 474.8")
simple("1478", "mach_main", v["flow"]["mach"], "-")
simple("1478", "reynolds_main", v["flow"]["reynolds_mac"], "-")
for cfg in v["configurations"]:
    if cfg["name"] == "tail_off":
        continue
    gam, it = int(cfg["name"][5:7]), float(cfg["name"].split("it")[1])
    add("1478", f"{cfg['name']} setting", it, cfg["incidence_deg"][f"vtail_{gam}"], "deg", 0)

# ------------------------------------------------------------------ contours against the NACA definitions
X65 = np.array([.5, .75, 1.25, 2.5, 5, 7.5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95])
Y08 = np.array([.627, .756, .945, 1.267, 1.745, 2.118, 2.432, 2.931, 3.312, 3.599, 3.805, 3.938, 3.998, 3.974, 3.857, 3.638, 3.337, 2.971, 2.553, 2.096, 1.617, 1.131, .664, .252])
Y10 = np.array([.772, .932, 1.169, 1.574, 2.177, 2.647, 3.040, 3.666, 4.143, 4.503, 4.760, 4.924, 4.996, 4.963, 4.812, 4.530, 4.146, 3.682, 3.156, 2.584, 1.987, 1.385, .810, .306])


def contour(name):
    p = np.loadtxt(SRC / "airfoils" / f"{name}.dat", skiprows=1)
    k = int(np.argmin(p[:, 0]))
    return p[:k + 1][::-1], p[k:]


def four_digit(x, t):
    return t / .2 * (.2969 * np.sqrt(x) - .126 * x - .3516 * x**2 + .2843 * x**3 - .1015 * x**4)


for name, t in (("naca0018", .18), ("naca0009", .09)):
    u, w = contour(name)
    e = max(abs(u[:, 1] - four_digit(u[:, 0], t)).max(), abs(w[:, 1] + four_digit(w[:, 0], t)).max())
    add("airfoil", f"{name} against the four-digit equation, every point", 0, 100 * e, "percent chord", .001)


def cambered(yt, cl):
    x = X65 / 100
    slope = cl / (4 * np.pi) * (np.log(1 - x) - np.log(x))
    zc = -cl / (4 * np.pi) * ((1 - x) * np.log(1 - x) + x * np.log(x))
    th = np.arctan(slope)
    return np.c_[x - yt * np.sin(th), zc + yt * np.cos(th)], np.c_[x + yt * np.sin(th), zc - yt * np.cos(th)]


for name, y, cl, flat in (("naca65-008", Y08, 0, 1), ("naca65-008-flat80", Y08, 0, .8), ("naca65-110", Y10, .1, 1), ("naca65-110-flat80", Y10, .1, .8), ("naca65-110-flat85", Y10, .1, .85)):
    up, lo = cambered(y / 100, cl)
    u, w = contour(name)
    # The printed ordinates start at 0.5 percent; interpolate the .dat in sqrt(x).
    e = 0
    for ref, got in ((up, u), (lo, w)):
        got = got[np.argsort(got[:, 0])]
        keep = (ref[:, 0] <= flat + .001) & (ref[:, 0] > 0)
        e = max(e, abs(np.interp(np.sqrt(ref[keep, 0]), np.sqrt(np.clip(got[:, 0], 0, None)), got[:, 1]) - ref[keep, 1]).max())
    add("airfoil", f"{name} against Report 824 p. 82 ahead of the hinge", 0, 100 * e, "percent chord", .02, "linear interpolation in the .dat included")
    if flat < 1:
        for got, side_name in ((u, "upper"), (w, "lower")):
            q = got[got[:, 0] >= flat - 1e-3]
            line = np.interp(q[:, 0], [q[0, 0], q[-1, 0]], [q[0, 1], q[-1, 1]])
            add("airfoil", f"{name} straight aft of the hinge, {side_name}", 0, 100 * abs(line - q[:, 1]).max(), "percent chord", .001)

# ------------------------------------------------------------------ measurements
m = list(csv.DictReader(open(SRC / "measurements.csv", encoding="utf-8")))
WING = [(0, .0093, 0), (.305, .0099, .006), (.910, .0146, .013)]
III = {"230": [(.003, .0024, -.003), (.023, .0024, .003), (.042, .0040, .012)], "321": [(-.020, .0028, -.022), (-.004, .0027, -.016), (.019, .0035, -.002)],
       "306": [(.008, .0029, -.001), (.019, .0033, .003), (.044, .0059, .012)], "307": [(-.008, .0029, .001), (.013, .0028, .005), (.037, .0044, .011)],
       "187": [(.009, .0031, -.008), (.026, .0036, -.001), (.029, .0069, .010)], "186": [(0, .0022, 0), (.018, .0024, .005), (.032, .0038, .020)]}
IIIA = {"312": ("306", [(-.003, .0007, .020), (.027, .0008, -.037), (.083, .0015, -.172)]), "313": ("307", [(.003, .0007, -.020), (.027, .0014, -.073), (.061, .0038, -.171)]),
        "314": ("230", [(.015, .0011, .003), (.033, .0015, -.043), (.097, .0046, -.167)]), "315": ("230", [(-.035, .0018, .107), (-.007, .0010, .063), (.046, .0006, -.052)]),
        "322": ("321", [(.006, .0012, -.016), (.031, .0016, -.067), (.074, .0041, -.164)]), "323": ("321", [(-.037, .0021, .091), (-.017, .0017, .035), (.022, .0027, -.058)]),
        "325": ("230", [(.019, .0010, .006), (.039, .0013, -.042), (.099, .0036, -.164)]), "326": ("306", [(-.056, .0015, .125), (-.032, .0008, .068), (.016, .0007, -.061)]),
        "327": ("306", [(.042, .0015, -.082), (.071, .0027, -.142), (.128, .0058, -.283)]), "328": ("307", [(-.042, .0015, .082), (-.021, .0009, .029), (.020, .0019, -.069)]),
        "329": ("187", [(-.038, .0015, .107), (-.017, .0008, .045), (.038, .0021, -.065)]), "330": ("307", [(.056, .0015, -.125), (.075, .0033, -.178), (.118, .0084, -.281)])}
for r in m:
    if r["source"] != "tabulated" or "fuselage" in r["report_id"]:
        continue
    i = [0, 4, 12].index(int(float(r["alpha_deg"])))
    total = np.array(WING[i], float)
    k = r["report_id"]
    if k in III:
        total = total + III[k][i]
    elif k in IIIA:
        total = total + III[IIIA[k][0]][i] + IIIA[k][1][i]
    for j, q, tol in ((0, "CL", .0001), (2, "Cm", .0001), (1, "CD_effective_profile", .00001)):
        add("measurements", f"678 {k} alpha {[0, 4, 12][i]} {q}", total[j], float(r[q]), "-", tol, "tables I + III + IIIa")
    add("measurements", f"678 {k} alpha {[0, 4, 12][i]} free-air alpha", [0, 4, 12][i] + .37993 * total[0], float(r["alpha_free_air_deg"]), "deg", .001)
BODY = {0: (0, .0041, 0), 4: (.001, .0042, .016), 8: (.005, .0049, .028), 12: (.011, .0062, .035), 16: (.019, .0085, .038)}
for r in m:
    if r["source"] == "tabulated" and "fuselage" in r["report_id"]:
        t = BODY[int(float(r["alpha_deg"]))]
        for j, q in ((0, "CL"), (1, "CD"), (2, "Cm")):
            add("measurements", f"678 body alone alpha {r['alpha_deg']} {q}", t[j], float(r[q]), "-", 1e-6, "table II")
names = {"0": "+0", "-5": "-5", "-9.5": "-9.5", "4.5": "+4.5"}
d = {"Cm": [], "CL on Cm plot": [], "alpha": [], "CL on alpha plot": []}
for p in csv.DictReader(open(HERE / "independent-points.csv", encoding="utf-8")):
    key = "tail_off" if p["i_t"] == "off" else f"vtail{p['gamma_t']}_it{names[p['i_t']]}"
    cand = [r for r in m if r["report_id"] == key]
    r = min(cand, key=lambda r: abs(float(r["CL"]) - float(p["CL"])))
    half = float(r["reading_check_CL"]) / 2
    if p["quantity"] == "Cm":
        add("measurements", f"1478 {key} Cm near CL {p['CL']}", float(p["value"]), float(r["Cm"]), "-", .004)
        d["Cm"].append(float(r["Cm"]) - float(p["value"]))
        d["CL on Cm plot"].append(float(r["CL"]) + half - float(p["CL"]))
    else:
        add("measurements", f"1478 {key} alpha near CL {p['CL']}", float(p["value"]), float(r["alpha_deg"]), "deg", .2)
        d["alpha"].append(float(r["alpha_deg"]) - float(p["value"]))
        d["CL on alpha plot"].append(float(r["CL"]) - half - float(p["CL"]))

# Report 678 fig. 7, read by the reviewer after source/ was opened, at angles the tables do not cover
for p in csv.DictReader(open(HERE / "independent-points-678.csv", encoding="utf-8")):
    r = next(r for r in m if r["source"] == "digitised" and r["report_id"] == p["report_id"] and float(r["alpha_deg"]) == float(p["alpha_deg"]))
    add("measurements", f"678 {p['report_id']} fig. 7 alpha {p['alpha_deg']} CL", float(p["CL"]), float(r["CL"]), "-", .006, "not blind")
    add("measurements", f"678 {p['report_id']} fig. 7 alpha {p['alpha_deg']} Cm", float(p["Cm"]), float(r["Cm"]), "-", .003, "not blind")

with open(HERE / "comparison.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["case", "item", "reviewer", "builder", "unit", "builder_minus_reviewer", "tolerance", "result", "note"])
    w.writerows(rows)
bad = [r for r in rows if r[7] != "ok"]
print(len(rows), "items,", len(bad), "outside tolerance")
for r in bad:
    print(r)
for k, x in d.items():
    print("1478 digitised,", k, len(x), "points: mean", round(np.mean(x), 4), "rms", round(np.sqrt(np.mean(np.square(x))), 4), "largest", round(np.max(np.abs(x)), 4))
