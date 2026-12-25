"""Compare geometry.json and geometry-vtail.json with every redundant number the reports print. Writes geometry-checks.csv.

Everything is measured from the JSON and .dat files, not from the inputs in build_geometry.py.
usage: check_geometry.py [SCANS]. With SCANS it also redraws overlay-geometry-*.png:
  tr678-p006.png, tr540-p007.png and tn1478-p022.png, rendered at 400 dpi (PDF page numbers).
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np
from scipy.integrate import quad
from scipy.special import ivp, kvp

HERE = Path(__file__).resolve().parent
INCH = 0.0254
rows = []


def check(case, item, printed, rebuilt, unit, source, note="", absolute=None):
    """absolute replaces the percentage scale for angles and positions near zero."""
    diff = rebuilt - printed
    scale = absolute or abs(printed)
    rows.append({"case": case, "item": item, "printed": printed, "rebuilt": round(rebuilt, 4), "unit": unit, "difference": round(diff, 4),
                 "difference_percent": round(100 * diff / scale, 2), "percent_of": "printed value" if absolute is None else f"{absolute:g} {unit}", "source": source, "note": note})


def load(name):
    data = json.loads((HERE / name).read_text(encoding="utf-8"))
    return data, {s["name"]: s for s in data["surfaces"]}


def arrays(surface):
    s = surface["sections"]
    return np.array([x["le_m"] for x in s]) / INCH, np.array([x["chord_m"] for x in s]) / INCH, np.array([x["twist_deg"] for x in s])


def planform(surface):
    """Area, mean aerodynamic chord and its leading edge, measured along the panel. Both sides if symmetric. Inches."""
    le, c, _ = arrays(surface)
    ds = np.hypot(np.diff(le[:, 1]), np.diff(le[:, 2]))
    c0, c1, x0, x1 = c[:-1], c[1:], le[:-1, 0], le[1:, 0]
    area = (ds * (c0 + c1) / 2).sum()
    mac = (ds * (c0**2 + c0 * c1 + c1**2) / 3).sum() / area
    x_mac = (ds * (x0 * (2 * c0 + c1) + x1 * (c0 + 2 * c1)) / 6).sum() / area
    sides = 2 if surface["symmetric"] else 1
    return area * sides, mac, x_mac, ds.sum() * sides


def section(name):
    xy = np.loadtxt(HERE / "airfoils" / f"{name}.dat", skiprows=1)
    k = int(np.argmin(xy[:, 0]))
    return xy[:k + 1][::-1], xy[k:]


def thickness_camber(name):
    up, lo = section(name)
    x = np.linspace(0.001, 0.999, 1999)
    zu, zl = np.interp(x, *up.T), np.interp(x, *lo.T)
    return 100 * (zu - zl).max(), 100 * ((zu + zl) / 2).max()


def inside_body(surface, body):
    """Planform area hidden by the body outline, both sides, square inches."""
    le, c, _ = arrays(surface)
    r = np.array([[s["x_m"], s["width_m"] / 2] for s in body["stations"]]) / INCH
    y = np.linspace(0, le[-1, 1], 2001)
    x_le, chord = np.interp(y, le[:, 1], le[:, 0]), np.interp(y, le[:, 1], c)
    x = x_le + chord * np.linspace(0, 1, 801)[:, None]
    hidden = (np.interp(x, r[:, 0], r[:, 1], right=0) > y).mean(0) * chord
    return 2 * np.trapezoid(hidden, y)


# ---------------------------------------------------------------- Report 678
g, s = load("geometry.json")
C = "report-678"
area, mac, x_mac, span = planform(s["wing_mid"])
le, c, twist = arrays(s["wing_mid"])
body = np.array([[b["x_m"], b["width_m"]] for b in g["body"]["stations"]]) / INCH
qc = le[:, 0] + c / 4
check(C, "wing area", 150, area, "sq in", "678 p. 1")
check(C, "wing span", 30.00, span, "in", "540 fig. 18")
check(C, "wing aspect ratio", 6, span**2 / area, "", "678 p. 1")
check(C, "wing taper, root to tip", 2, c[0] / c[-1], "", "678 p. 1")
check(C, "wing mean chord S/b, the moment reference", 5, area / span, "in", "678 p. 3")
check(C, "reference chord in the JSON", 5, g["reference"]["chord_m"] / INCH, "in", "678 p. 3", f"the aerodynamic mean chord is {mac:.3f} in; do not use it for the coefficients")
check(C, "quarter-chord line sweep", 0, np.degrees(np.arctan2(qc[-1] - qc[0], le[-1, 1])), "deg", "540 fig. 18", "drawn straight and normal to the axis", 1)
check(C, "root leading edge ahead of the quarter-chord line", 1.667, qc[0] - le[0, 0], "in", "540 fig. 18")
check(C, "tip leading edge ahead of the quarter-chord line", 0.833, qc[-1] - le[-1, 0], "in", "540 fig. 18")
check(C, "wing twist, root to tip", 0, twist[-1] - twist[0], "deg", "627 table I", "", 1)
for sec in s["wing_mid"]["sections"][1:-1]:
    y, chord, name = sec["le_m"][1] / INCH, sec["chord_m"] / INCH, Path(sec["airfoil"]).stem
    f = y / 15
    lofted = 100 * ((1 - f) * 0.18 * 6.667 + f * 0.09 * 3.333) / chord
    check(C, f"chord at {f:g} semispan", round(6.667 + f * (3.333 - 6.667), 4), chord, "in", "540 fig. 18, straight edges")
    check(C, f"thickness at {f:g} semispan", round(lofted, 3), thickness_camber(name)[0], "percent chord", "627 p. 2, straight-line elements",
          f"linear t/c would give {18 - 9 * f:.2f} and is ruled out")
for name in ("wing_high", "wing_low"):
    same = all(a["chord_m"] == b["chord_m"] and a["airfoil"] == b["airfoil"] and a["le_m"][:2] == b["le_m"][:2] for a, b in zip(s[name]["sections"], s["wing_mid"]["sections"]))
    check(C, f"{name} sections equal to wing_mid apart from height", 1, float(same), "", "one wing model")
check(C, "moment point behind station 0", 5.000, g["reference"]["moment_point_m"][0] / INCH, "in", "540 p. 7, 0.25 x 20.000")
check(C, "moment point on the wing quarter-chord line", 0, (g["reference"]["moment_point_m"][0] / INCH - qc[0]) / 5, "chord", "678 p. 4, d/c = 0", "", 1)
scaled = (568 - 262) / (1459 - 262) * 20.156 - 0.156
check(C, "moment point station scaled from the drawing", round(scaled, 3), g["reference"]["moment_point_m"][0] / INCH, "in", "540 fig. 1", "rules out 4.883, a quarter of the overall length from the nose")
for name, k in (("wing_high", 0.22), ("wing_low", -0.22)):
    z = arrays(s[name])[0][0, 2]
    check(C, f"{name} height k/c", k, z / 5, "chord", "678 table V")
r_wing = np.interp(le[0, 0] + 0.3 * c[0], *body.T) / 2
tangent = r_wing - 0.09 * c[0]
check(C, "height that makes the low wing tangent inside the body", round(tangent, 3), abs(arrays(s["wing_low"])[0][0, 2]), "in", "TN 642 p. 2, 'internally tangent'",
      "k/c is printed to 0.01, which is 0.05 in; confirms root thickness, chord and height together")
check(C, "body length", 20.156, body[-1, 0] - body[0, 0], "in", "540 p. 4")
check(C, "body fineness ratio", 5.86, (body[-1, 0] - body[0, 0]) / body[:, 1].max(), "", "540 p. 4")
check(C, "body maximum cross section", 9.29, np.pi / 4 * body[:, 1].max()**2, "sq in", "540 p. 4")
H = s["htail"]
area_t, mac_t, x_t, span_t = planform(H)
tle, tc, _ = arrays(H)
check(C, "tail area", 27.00, area_t, "sq in", "678 fig. 4", "straight segments inside an ellipse, stopped at 5.46 in")
check(C, "tail area over wing area", 0.18, area_t / area, "", "678 fig. 4")
check(C, "tail semispan", 5.51, span_t / 2, "in", "678 fig. 4", "the last 0.05 in is left out so that no chord is zero")
check(C, "fin area outside the body", 11.46, (area_t - inside_body(H, g["body"])) / 2, "sq in", "678 fig. 4", "one tail panel")
check(C, "tail area inside the body", 4.08, inside_body(H, g["body"]), "sq in", "678 fig. 4",
      "tests the fore-and-aft position of the tail on the body: 0.03 in of tail travel is worth about 2 percent here")
for y, y1, y2 in ((0, 1.403, None), (1, 1.381, None), (2, 1.308, 1.598), (3, 1.177, 1.439)):
    k = int(np.argmin(abs(tle[:, 1] - y)))
    line = 20 - 1.403
    check(C, f"tail trailing edge at {y} in", y1, tle[k, 0] + tc[k] - line, "in", "678 fig. 4")
    if y2:
        check(C, f"tail leading edge at {y} in", y2, line - tle[k, 0], "in", "678 fig. 4")
for y, total in ((4, .965 + 1.179), (5, .588 + .718)):
    check(C, f"tail chord at {y} in", round(total, 3), np.interp(y, tle[:, 1], tc), "in", "678 fig. 4", "between model sections")
check(C, "pivot ahead of the body tail tip", 2.323, body[-1, 0] - H["incidence_pivot_m"][0] / INCH, "in", "678 fig. 4")
check(C, "tail trailing edge at the body tail tip", 20.000, tle[0, 0] + tc[0], "in", "678 fig. 4; TN 642 fig. 4")
scale = 5.51 / (872 - 409)
check(C, "pivot distance scaled from the drawing", round((473 - 279) * scale, 3), 2.323, "in", "678 fig. 4(a)", "1 px is 0.012 in")
arm = x_t + mac_t / 4 - g["reference"]["moment_point_m"][0] / INCH
rows.append({"case": C, "item": "tail arm, moment point to tail quarter mean chord", "printed": "", "rebuilt": round(arm, 3), "unit": "in", "source": "not printed", "note": f"{arm / 5:.4f} mean chords"})
rows.append({"case": C, "item": "tail volume on S and the 5 in chord", "printed": "", "rebuilt": round(area_t * arm / (area * 5), 4), "unit": "", "source": "not printed", "note": ""})


def extra_wall_upwash(x):
    """Upwash x inches behind a small lifting element on the axis of a 60 in closed circular tunnel, less that at the element. Deg per CL.

    The element's streamwise velocity is a dipole field. Its Fourier integral over exp(ikx) K1(kr) is cancelled at the wall by I1(kr).
    """
    integral = quad(lambda t: -t * kvp(1, t) / ivp(1, t) * np.sin(t * x / 30), 1e-9, 40, limit=400)[0]
    return np.degrees(150 / (2 * np.pi * 60**2)) * integral / np.pi


wall = g["wall_interference"]
low, high = wall["extra_upwash_at_tail_range"]
for x, where, review in ((arm, "tail quarter chord", 0.152), (arm + mac_t / 2, "tail three-quarter chord", 0.166), (2.5, "wing three-quarter chord", 0.032)):
    check(C, f"extra wall upwash at the {where}", review, extra_wall_upwash(x), "deg per CL", "geometry-review/wall_upwash.py", "closed form for a small wing against wall sources for the full span")
check(C, "extra wall upwash at the tail in the JSON", round((extra_wall_upwash(arm) + extra_wall_upwash(arm + mac_t / 2)) / 2, 4), wall["extra_upwash_at_tail_deg_per_CL"], "deg per CL", "closed form, mean of the two",
      f"rounded; range {low} to {high}")

# ---------------------------------------------------------------- TN 1478
g2, v = load("geometry-vtail.json")
C = "tn-1478"
area, mac, x_mac, span = planform(v["wing"])
le, c, twist = arrays(v["wing"])
t = np.radians(twist)
x40 = le[:, 0] + 0.4 * c * np.cos(t)
cg = np.array(g2["reference"]["moment_point_m"]) / INCH
check(C, "wing area", 8.125, area / 144, "sq ft", "fig. 4")
check(C, "reference area in the JSON", 8.125, g2["reference"]["area_m2"] / 0.3048**2, "sq ft", "fig. 4")
check(C, "wing span", 84.00, span, "in", "fig. 4")
check(C, "wing aspect ratio", 6, span**2 / area, "", "fig. 4", "the report prints a whole number; 84.00^2 over 8.125 sq ft is 6.03")
check(C, "wing mean aerodynamic chord", 14.43, mac, "in", "fig. 4")
check(C, "leading edge of the mean chord behind the root leading edge", 1.70, x_mac - le[0, 0], "in", "fig. 4",
      "0.05 in or 0.3 percent chord; the printed chords, span and straight 40 percent line give 1.65 whatever the model")
check(C, "moment point as a fraction of the mean chord", 0.25, (cg[0] - x_mac) / mac, "", "p. 8")
check(C, "moment point ahead of the 40 percent line", 2.17, x40[0] - cg[0], "in", "fig. 4")
check(C, "40 percent line behind the nose", 45.42, x40[0], "in", "fig. 4")
check(C, "40 percent line sweep", 0, np.degrees(np.arctan2(x40[-1] - x40[0], le[-1, 1])), "deg", "fig. 4", "", 1)
check(C, "root setting", 2.5, twist[0], "deg", "fig. 4")
check(C, "tip setting", 1.5, twist[-1], "deg", "fig. 4")
for d in (35, 47, 55):
    area_t, mac_t, x_t, length = planform(v[f"vtail_{d}"])
    tle, tc, _ = arrays(v[f"vtail_{d}"])
    check(C, f"tail dihedral, {d} deg model", d, np.degrees(np.arctan2(tle[-1, 2] - tle[0, 2], tle[-1, 1])), "deg", "text")
check(C, "vee-tail area along the panels", 3.31, area_t / 144, "sq ft", "figs. 4 and 5", "the printed chords and panel length give 3.297")
check(C, "vee-tail aspect ratio", 5.0, length**2 / area_t, "", "fig. 5")
tle, tc, _ = arrays(v["vtail_47"])
check(C, "hinge line behind the wing 40 percent line", 42.48, tle[0, 0] + 0.8 * tc[0] - x40[0], "in", "fig. 4")
check(C, "tail root, leading edge to hinge", 10.40, 0.8 * tc[0], "in", "fig. 5")
check(C, "tail tip, leading edge to hinge", 5.20, 0.8 * tc[1], "in", "fig. 5")
b2 = np.array([[b["x_m"], b["width_m"], b["height_m"], b["z_m"]] for b in g2["body"]["stations"]]) / INCH
check(C, "body length", 93.00, b2[-1, 0], "in", "fig. 4")
check(C, "body maximum width", 13.75, b2[:, 1].max(), "in", "fig. 4")
check(C, "body maximum height without fairings", 13.75, b2[:, 2].max(), "in", "fig. 4, one printed diameter", "the side view scales to 14.0, so it is capped at the printed value")
px = 84.00 / (1211 - 126)
check(C, "apex height scaled from the front view", round((541 - 462) * px, 2), tle[0, 2], "in", "fig. 4", "1 px is 0.08 in; 6.25 is the printed value")
check(C, "tail tip height scaled from the front view", round((541 - 235) * px, 2), tle[1, 2], "in", "fig. 4", "drawn tip is rounded")
px = 93.00 / (1296 - 96)
check(C, "hinge line scaled from the side view", round((1230 - 96) * px, 2), tle[0, 0] + 0.8 * tc[0], "in", "fig. 4")
check(C, "wing 40 percent line scaled from the side view", round((686 - 96) * px, 2), x40[0], "in", "fig. 4", "1 px is 0.08 in")
check(C, "wing 40 percent line scaled from the plan view", round((1292 - 733) / 0.9 / 14.397, 2), x40[0], "in", "fig. 4",
      "RESOLVED: the plan view is misdrawn. MR L6D12 fig. 4 prints 45.42 for the same model; RM L8G29a fig. 2 prints the c.g. at 43.25")
check(C, "40 percent line, same model with its first tail", 45.42, x40[0], "in", "MR L6D12 fig. 4")
check(C, "moment point behind the nose, another quarter-scale model", 43.25, cg[0], "in", "RM L8G29a fig. 2")
check(C, "moment point scaled from the side view", round((656 - 96) * px, 2), cg[0], "in", "fig. 4")
arm = x_t + mac_t / 4 - cg[0]
rows.append({"case": C, "item": "tail arm, moment point to tail quarter mean chord", "printed": "", "rebuilt": round(arm, 3), "unit": "in", "source": "not printed", "note": f"{arm / 14.43:.4f} mean chords"})

# ---------------------------------------------------------------- sections
X4 = [1.25, 2.5, 5, 7.5, 10, 15, 20, 25, 30, 40, 50, 60, 70, 80, 90, 95, 100]
PRINTED_4 = {"naca0009": [1.420, 1.961, 2.666, 3.150, 3.512, 4.009, 4.303, 4.456, 4.501, 4.352, 3.971, 3.423, 2.748, 1.967, 1.086, .605, .095],
             "naca0018": [2.841, 3.922, 5.332, 6.300, 7.024, 8.018, 8.606, 8.912, 9.003, 8.705, 7.941, 6.845, 5.496, 3.935, 2.172, 1.210, .189]}
for name, printed in PRINTED_4.items():
    up, _ = section(name)
    worst = np.abs(100 * np.interp(np.array(X4) / 100, *up.T) - printed).max()
    check("sections", f"{name}: largest ordinate error", 0, worst, "percent chord", "460 figs. 5 and 8", "17 printed stations; linear interpolation in the .dat", 100)
sys.dont_write_bytecode = True
from build_geometry import X_65, Y_65_008  # noqa: E402  the printed table itself
up, _ = section("naca65-008")
check("sections", "naca65-008: largest ordinate error", 0, np.abs(100 * np.interp(np.array(X_65) / 100, *up.T) - Y_65_008).max(), "percent chord", "824 p. 82", "26 printed stations", 100)
for name, tc_, camber in (("naca0018", 18, 0), ("naca0009", 9, 0), ("naca65-008", 8, 0), ("naca65-008-flat80", 8, 0), ("naca65-110", 10, .5516), ("naca65-110-flat80", 10, .5516), ("naca65-110-flat85", 10, .5516)):
    thick, camb = thickness_camber(name)
    check("sections", f"{name}: thickness", tc_, thick, "percent chord", "designation")
    check("sections", f"{name}: camber", camber, camb, "percent chord", "a = 1.0 mean line, c_li = 0.1" if camber else "symmetrical", "", 100)

with open(HERE / "geometry-checks.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, ["case", "item", "printed", "rebuilt", "unit", "difference", "difference_percent", "percent_of", "source", "note"], lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
large = [r for r in rows if r.get("difference_percent") not in ("", None) and abs(r["difference_percent"]) > 0.5]
print(len(rows), "checks;", len(large), "differ by more than 0.5 percent")
for r in large:
    print(" ", r["case"], "|", r["item"], "|", r["printed"], r["rebuilt"], r["unit"], "|", r["difference_percent"], "|", r["note"])


# ---------------------------------------------------------------- overlays on the printed drawings
def overlays(scans):
    from PIL import Image, ImageDraw

    def draw(page, box, name, lines):
        im = Image.open(scans / page).convert("RGB")
        d = ImageDraw.Draw(im)
        for points, colour in lines:
            d.line([tuple(p) for p in points], fill=colour, width=3)
        im = im.crop(box)
        im.thumbnail((1000, 1000))
        im.save(HERE / name, quality=80)

    red, blue, green = (214, 39, 40), (31, 119, 180), (44, 160, 44)
    # Report 678 fig. 4(a). Two anchors: the centre line and the tip of the panel.
    w, h = Image.open(scans / "tr678-p006.png").size
    ox, oy, k = int(.5 * w), int(.24 * h), 0.8
    cx, te, tip = ox + 872 / k, oy + 473 / k, ox + 409 / k
    q = (cx - tip) / 5.51
    place = lambda x, y: np.c_[cx - np.asarray(y) * q, te - (20 - np.asarray(x)) * q]
    le, c, _ = arrays(s["htail"])
    outline = np.vstack([place(le[:, 0], le[:, 1]), place(le[:, 0] + c, le[:, 1])[::-1]])
    aft = body[body[:, 0] >= 16]
    pivot = np.full(2, s["htail"]["incidence_pivot_m"][0] / INCH)
    draw("tr678-p006.png", (ox + 350, oy + 80, ox + 1250, oy + 760), "overlay-geometry-678-tail.jpg",
         [(outline, red), (place(aft[:, 0], aft[:, 1] / 2), blue), (place(pivot, [0, 2]), green)])
    # TN 1478 fig. 4, three views. Anchors: nose, tail and centre line of each view.
    w, h = Image.open(scans / "tn1478-p022.png").size
    a = lambda X, Y, fx, fy: np.array([int(fx * w) + X / .9, int(fy * h) + Y / .9])
    lines = []
    nose, tail = a(670, 1292, .1, .1), a(676, 87, .1, .1)
    ux = (tail - nose) / 93
    uy = np.array([ux[1], -ux[0]])
    plan = lambda x, y: nose + np.outer(x, ux) + np.outer(y, uy)
    side0, side1 = a(96, 628, .48, .52), a(1296, 628, .48, .52)
    vx = (side1 - side0) / 93
    side = lambda x, z: side0 + np.outer(x, vx) + np.outer(z, [0, -vx[0]])
    front0, fpx = a(670, 540, .1, .55), (1211 - 126) / .9 / 84
    front = lambda y, z: front0 + np.c_[np.asarray(y) * fpx, -np.asarray(z) * fpx]
    for name, colour in (("wing", red), ("vtail_47", red)):
        le, c, tw = arrays(v[name])
        xt = le[:, 0] + c * np.cos(np.radians(tw))
        for sign in (1, -1):
            lines.append((plan(np.r_[le[:, 0], xt[::-1]], sign * np.r_[le[:, 1], le[::-1, 1]]), colour))
            lines.append((front(sign * le[:, 1], le[:, 2] - .4 * c * np.sin(np.radians(tw))), colour))
        if name != "wing":
            lines.append((side(np.r_[le[:, 0], xt[::-1]], np.r_[le[:, 2], le[::-1, 2]]), colour))
    for sign in (1, -1):
        lines.append((plan(b2[:, 0], sign * b2[:, 1] / 2), blue))
        lines.append((side(b2[:, 0], b2[:, 3] + sign * b2[:, 2] / 2), blue))
    m0 = np.array([cg[0] - 1.5, cg[0] + 1.5])
    lines += [(plan(m0, [0, 0]), green), (side(m0, [0, 0]), green)]
    draw("tn1478-p022.png", (450, 350, 3700, 2600), "overlay-geometry-1478.jpg", lines)


if len(sys.argv) > 1:
    overlays(Path(sys.argv[1]))
