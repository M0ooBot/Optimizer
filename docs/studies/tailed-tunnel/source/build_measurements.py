"""Write measurements.csv and the overlay images that check it.

Tabulated values were typed from the page images. Plotted symbols were read by eye (the pixel seeds below) and then
located again by template matching. reading_check_* is the difference between the two readings.

usage: build_measurements.py SCANS, where SCANS holds page images rendered from the NTRS PDFs:
  tr678-p007.png at 400 dpi; tn1478-p029.png, tn1478-p030.png, tn1478-p031.png at 300 dpi (PDF page numbers).
"""
import csv
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import map_coordinates

HERE = Path(__file__).resolve().parent
FIELDS = ["dataset", "configuration", "report_id", "source", "alpha_deg", "alpha_free_air_deg", "CL", "Cm", "CD", "CD_effective_profile",
          "page", "figure", "uncertainty_CL", "uncertainty_Cm", "reading_check_CL", "reading_check_Cm", "note"]

# ---------------------------------------------------------------- Report 678 tables I, II, III, IIIa and Report 540 table III
# (CL, CDe, Cm) at 0, 4 and 12 degrees. The report says to add I + III + IIIa.
WING = [(0, .0093, 0), (.305, .0099, .006), (.910, .0146, .013)]
BODY = {0: (0, .0041, 0), 4: (.001, .0042, .016), 8: (.005, .0049, .028), 12: (.011, .0062, .035), 16: (.019, .0085, .038)}
WITH_BODY = {"186": [(0, .0022, 0), (.018, .0024, .005), (.032, .0038, .020)],
             "187": [(.009, .0031, -.008), (.026, .0036, -.001), (.029, .0069, .010)],
             "321": [(-.020, .0028, -.022), (-.004, .0027, -.016), (.019, .0035, -.002)],
             "230": [(.003, .0024, -.003), (.023, .0024, .003), (.042, .0040, .012)],
             "306": [(.008, .0029, -.001), (.019, .0033, .003), (.044, .0059, .012)],
             "307": [(-.008, .0029, .001), (.013, .0028, .005), (.037, .0044, .011)]}
TAIL = {"312": ("306", [(-.003, .0007, .020), (.027, .0008, -.037), (.083, .0015, -.172)]),
        "313": ("307", [(.003, .0007, -.020), (.027, .0014, -.073), (.061, .0038, -.171)]),
        "314": ("230", [(.015, .0011, .003), (.033, .0015, -.043), (.097, .0046, -.167)]),
        "315": ("230", [(-.035, .0018, .107), (-.007, .0010, .063), (.046, .0006, -.052)]),
        "322": ("321", [(.006, .0012, -.016), (.031, .0016, -.067), (.074, .0041, -.164)]),
        "323": ("321", [(-.037, .0021, .091), (-.017, .0017, .035), (.022, .0027, -.058)]),
        "325": ("230", [(.019, .0010, .006), (.039, .0013, -.042), (.099, .0036, -.164)]),
        "326": ("306", [(-.056, .0015, .125), (-.032, .0008, .068), (.016, .0007, -.061)]),
        "327": ("306", [(.042, .0015, -.082), (.071, .0027, -.142), (.128, .0058, -.283)]),
        "328": ("307", [(-.042, .0015, .082), (-.021, .0009, .029), (.020, .0019, -.069)]),
        "329": ("187", [(-.038, .0015, .107), (-.017, .0008, .045), (.038, .0021, -.065)]),
        "330": ("307", [(.056, .0015, -.125), (.075, .0033, -.178), (.118, .0084, -.281)])}
NAMES = {"186": "mid_tail_off_no_fillet", "321": "mid_set4_tail_off_no_fillet", "322": "mid_set4_tail_fin_0_no_fillet",
         "323": "mid_set4_tail_fin_-4_no_fillet", "230": "mid_tail_off", "325": "mid_tail_0", "314": "mid_tail_fin_0", "315": "mid_tail_fin_-4",
         "306": "high_tail_off", "312": "high_tail_0", "326": "high_tail_-4", "327": "high_tail_+4", "307": "low_tail_off", "313": "low_tail_0",
         "328": "low_tail_-4", "330": "low_tail_+4", "187": "low_tail_off_no_fillet", "329": "low_tail_-4_no_fillet"}
WALL = 57.3 * 150 / (2 * np.pi * 60**2)   # Report 416 p. 312: alpha = alpha_T + 57.3 CL S / (2 pi D^2), D = 60 in


def tabulated():
    rows = []

    def add(name, report_id, alpha, values, page, where, terms):
        cl, cde, cm = values
        rows.append({"dataset": "report-678", "configuration": name, "report_id": report_id, "source": "tabulated", "alpha_deg": alpha,
                     "alpha_free_air_deg": round(alpha + WALL * cl, 3), "CL": round(cl, 3), "Cm": round(cm, 3), "CD_effective_profile": round(cde, 4),
                     "page": page, "figure": where, "uncertainty_CL": round(0.0005 * terms, 4), "uncertainty_Cm": round(0.0005 * terms, 4),
                     "note": "uncertainty is printed rounding only"})

    for i, alpha in enumerate((0, 4, 12)):
        add("wing_alone", "wing alone", alpha, WING[i], "678 p. 8", "table I", 1)
        for key, body in WITH_BODY.items():
            page, where = ("540 p. 25 and 27", "tables I + III") if key in ("186", "187") else ("678 p. 8", "tables I + III")
            add(NAMES[key], key, alpha, np.add(WING[i], body[i]), page, where, 2)
        for key, (base, tail) in TAIL.items():
            add(NAMES[key], key, alpha, np.add(np.add(WING[i], WITH_BODY[base][i]), tail[i]), "678 p. 8", "tables I + III + IIIa", 3)
    for alpha, values in BODY.items():
        add("body_alone", "round fuselage", alpha, values, "678 p. 8", "table II, about station 5.000", 1)
        rows[-1]["CD_effective_profile"], rows[-1]["CD"] = None, values[1]
    return rows


# ---------------------------------------------------------------- plotted points
# corners: (CL, ordinate) -> pixel in the crop. Seeds are crop pixels. crop = (x offset, y offset, zoom).
def panel(page, figure, crop, corners, steps, curves):
    return {"page": page, "figure": figure, "crop": crop, "corners": corners, "steps": steps, "curves": curves}


F5 = panel("tr678-p007.png", "fig. 5", (287, 819, 1.0), {(0, 0): (281, 714), (1.6, 0): (1124, 709), (0, -.3): (281, 1028), (1.6, -.3): (1124, 1022)}, (.2, .05), {
    "230": ("circle", [-4, -2, 0, 2, 4, 8, 12], [(115, 731), (200, 723), (281, 716), (366, 708), (452, 702), (619, 692), (780, 683)]),
    "314": ("triangle", [-4, -2, 0, 2, 4, 6, 8, 10, 12], [(111, 680), (200, 698), (289, 713), (383, 731), (472, 747), (561, 772), (650, 798), (741, 826), (832, 862)]),
    "315": ("square", [-2, 0, 2, 4, 6, 8, 10, 12], [(170, 584), (263, 604), (355, 620), (449, 636), (535, 659), (628, 683), (712, 712), (804, 742)])})
F6 = panel("tr678-p007.png", "fig. 6", (1722, 819, 1.0), {(0, 0): (238, 705), (1.6, 0): (1082, 699), (0, -.3): (238, 1020), (1.6, -.3): (1082, 1014)}, (.2, .05), {
    "306": ("circle", [-4, -2, 0, 2, 4, 6, 8, 10, 12], [(69, 720), (153, 715), (241, 707), (323, 700), (408, 694), (492, 689), (577, 683), (655, 680), (740, 676)]),
    "312": ("plus", [-4, -2, 0, 2, 4, 12], [(55, 641), (145, 661), (241, 685), (331, 712), (423, 737), (785, 858)]),
    "326": ("cross", [2, 4, 6, 8, 10, 12], [(299, 599), (391, 623), (481, 652), (574, 684), (664, 711), (749, 744)]),
    "327": ("triangle", [-4, -2, 0, 2, 4, 8, 12], [(82, 752), (171, 772), (264, 791), (356, 818), (447, 844), (629, 908), (809, 975)])})
F7 = panel("tr678-p007.png", "fig. 7", (287, 2184, 1.0), {(0, 0): (593, 728), (1.4, 0): (1331, 722), (0, -.3): (593, 1045), (1.4, -.3): (1331, 1038)}, (.2, .05), {
    "307": ("circle", [-4, -2, 0, 2, 4, 6, 8, 10, 12], [(426, 738), (510, 732), (593, 726), (679, 719), (765, 714), (847, 711), (932, 707), (1012, 703), (1095, 700)]),
    "313": ("plus", [-4, -2, 2, 4, 8, 12], [(410, 701), (503, 721), (687, 770), (777, 791), (956, 838), (1126, 878)]),
    "328": ("cross", [-2, 0, 2, 4, 8, 10, 12], [(476, 617), (568, 641), (663, 663), (752, 685), (931, 729), (1022, 752), (1103, 770)]),
    "330": ("triangle", [-6, -4, -2, 0, 2, 4, 6, 8, 10, 12], [(354, 782), (443, 810), (533, 836), (623, 858), (715, 881), (803, 901), (893, 923), (979, 944), (1067, 969), (1157, 995)])})


def tn(page, figure, off_cm, off_a, cm_corners, a_corners, cm_steps, curves):
    """Two panels sharing the lift axis: Cm against CL and alpha against CL, seven attached points per curve."""
    first = {k: (shape, [None] * len(cm), cm) for k, (shape, cm, _) in curves.items()}
    second = {k: (shape, [None] * len(a), a) for k, (shape, _, a) in curves.items()}
    return (panel(page, figure, (*off_cm, 1.6), cm_corners, (.2, cm_steps), first), panel(page, figure, (*off_a, 1.6), a_corners, (.2, 4), second))


TN12 = tn("tn1478-p030.png", "fig. 12(a)", (283, 92), (283, 1950),
          {(0, 0): (587, 979), (.8, 0): (1241, 974), (0, .4): (586, 335), (.8, .4): (1238, 330)}, {(0, 0): (601, 767), (.8, 0): (1253, 761), (0, 8): (600, 444), (.8, 8): (1251, 438)}, .1, {
    "vtail47_it+4.5": ("square", [(453, 1090), (600, 1160), (748, 1220), (890, 1264), (1061, 1320), (1214, 1379), (1284, 1397)], [(461, 936), (591, 847), (762, 758), (902, 668), (1068, 579), (1220, 490), (1294, 443)]),
    "vtail47_it+0": ("circle", [(411, 810), (565, 869), (714, 934), (867, 991), (1032, 1049), (1183, 1101), (1260, 1124)], [(424, 934), (577, 848), (728, 762), (879, 669), (1045, 580), (1192, 492), (1268, 450)]),
    "vtail47_it-5": ("diamond", [(361, 508), (518, 551), (656, 603), (812, 665), (982, 733), (1129, 776), (1202, 799)], [(382, 937), (532, 851), (671, 763), (824, 674), (992, 581), (1141, 493), (1214, 448)]),
    "vtail47_it-9.5": ("triangle", [(322, 262), (464, 303), (608, 357), (762, 393), (927, 438), (1095, 488), (1168, 513)], [(338, 937), (483, 851), (625, 763), (776, 674), (940, 585), (1106, 494), (1178, 450)]),
    "tail_off": ("right", [(408, 1088), (574, 1048), (714, 1006), (850, 964), (1004, 911), (1149, 864), (1208, 842)], [(424, 932), (587, 843), (729, 756), (864, 670), (1008, 579), (1157, 490), (1216, 445)])})
TN11 = tn("tn1478-p029.png", "fig. 11(a)", (284, 154), (284, 1981),
          {(0, 0): (433, 735), (.8, 0): (1088, 732), (0, .3): (432, 247), (.8, .3): (1087, 245)}, {(0, 0): (461, 738), (.8, 0): (1113, 731), (0, 8): (457, 415), (.8, 8): (1108, 409)}, .1, {
    "vtail35_it+0": ("circle", [(270, 491), (412, 552), (568, 630), (713, 713), (881, 779), (1024, 866), (1087, 895)], [(300, 906), (441, 820), (595, 731), (738, 642), (904, 550), (1046, 460), (1106, 418)]),
    "vtail35_it-5": ("square", [(203, 137), (330, 201), (479, 290), (624, 361), (780, 435), (922, 517), (983, 552)], [(235, 912), (361, 825), (507, 737), (648, 645), (803, 559), (941, 469), (1007, 425)])})
TN13 = tn("tn1478-p031.png", "fig. 13(a)", (118, 340), (118, 1764),
          {(0, -.1): (525, 619), (.8, -.1): (1231, 607), (0, .1): (519, 270), (.8, .1): (1225, 260)}, {(0, 0): (562, 793), (.8, 0): (1267, 783), (0, 8): (558, 441), (.8, 8): (1260, 432)}, .1, {
    "vtail55_it+0": ("circle", [(345, 341), (506, 367), (665, 394), (819, 421), (996, 442), (1146, 476), (1216, 482)], [(387, 971), (547, 879), (707, 781), (853, 686), (1030, 587), (1180, 490), (1249, 444)]),
    "vtail55_it-5": ("square", [(316, 120), (497, 156), (624, 178), (780, 198), (940, 223), (1105, 241), (1170, 241)], [(367, 977), (523, 881), (671, 784), (818, 690), (978, 591), (1145, 496), (1208, 444)])})


def apply(h, points):
    q = np.c_[points, np.ones(len(points))] @ h.T
    return q[:, :2] / q[:, 2:]


def homography(src, dst):
    a = []
    for (x, y), (u, v) in zip(src, dst):
        a += [[x, y, 1, 0, 0, 0, -u * x, -u * y, -u], [0, 0, 0, x, y, 1, -v * x, -v * y, -v]]
    return np.linalg.svd(np.array(a, float))[2][-1].reshape(3, 3)


def refine_grid(dark, p):
    """Find every grid crossing near its predicted place and refit. Returns the value-to-pixel map and the residual."""
    ox, oy, zoom = p["crop"]
    values = np.array(list(p["corners"]), float)
    pixels = np.array([(ox + x / zoom, oy + y / zoom) for x, y in p["corners"].values()])
    h = homography(values, pixels)
    lo, hi = values.min(0), values.max(0)
    grid = np.array([(a, b) for a in np.arange(lo[0], hi[0] + 1e-9, p["steps"][0]) for b in np.arange(lo[1], hi[1] + 1e-9, p["steps"][1])])
    for _ in range(2):
        found = []
        for x, y in apply(h, grid):
            cx, cy, r, half = int(round(x)), int(round(y)), 7, 25
            col = dark[cy - half:cy + half + 1, cx - r:cx + r + 1].mean(0)
            row = dark[cy - r:cy + r + 1, cx - half:cx + half + 1].mean(1)
            peak = lambda s: (np.clip(s - np.median(s) - 0.4 * (s.max() - np.median(s)), 0, None) @ np.arange(-r, r + 1)) / np.clip(s - np.median(s) - 0.4 * (s.max() - np.median(s)), 0, None).sum()
            found.append((cx + peak(col), cy + peak(row)))
        found = np.array(found)
        keep = np.ones(len(grid), bool)
        for _ in range(4):
            h = homography(grid[keep], found[keep])
            error = np.hypot(*(apply(h, grid) - found).T)
            keep = error < max(1.0, 2.5 * np.median(error))
    return h, float(np.sqrt(np.mean(error[keep]**2))), int(keep.sum()), len(grid)


def template(shape, size, half=13, k=8):
    n = (2 * half + 1) * k
    im = Image.new("L", (n, n), 0)
    d, c, r, w = ImageDraw.Draw(im), n / 2, size * k / 2, 2 * k
    line = lambda pts: d.line([(c + a * r, c + b * r) for a, b in pts], fill=255, width=w)
    if shape == "circle":
        d.ellipse([c - r, c - r, c + r, c + r], outline=255, width=w)
    elif shape == "square":
        line([(-.9, -.9), (.9, -.9), (.9, .9), (-.9, .9), (-.9, -.9)])
    elif shape == "diamond":
        line([(0, -1.1), (1.1, 0), (0, 1.1), (-1.1, 0), (0, -1.1)])
    elif shape == "triangle":
        line([(0, -1.15), (1, .58), (-1, .58), (0, -1.15)])
    elif shape == "right":
        line([(-.67, -1.2), (1.33, .6), (-.67, .6), (-.67, -1.2)])
    elif shape == "plus":
        line([(-1, 0), (1, 0)]), line([(0, -1), (0, 1)])
    elif shape == "cross":
        line([(-.8, -.8), (.8, .8)]), line([(-.8, .8), (.8, -.8)])
    return np.array(im.resize((2 * half + 1,) * 2, Image.LANCZOS)).astype(float) / 255


def locate(dark, seed, shape, size, reach=6):
    best = (-1, seed)
    for s in (size - 1, size, size + 1):
        t = template(shape, s)
        t = t - t.mean()
        half = t.shape[0] // 2
        yy, xx = np.mgrid[-half:half + 1, -half:half + 1]
        for dy in np.arange(-reach, reach + .1, .5):
            for dx in np.arange(-reach, reach + .1, .5):
                w = map_coordinates(dark, [yy + seed[1] + dy, xx + seed[0] + dx], order=1)
                w = w - w.mean()
                score = (w * t).sum() / np.sqrt((w**2).sum() * (t**2).sum() + 1e-9)
                if score > best[0]:
                    best = (score, (seed[0] + dx, seed[1] + dy))
    return best


def digitise(scans, p, size):
    grey = np.array(Image.open(scans / p["page"]).convert("L")).astype(float)
    dark = np.clip((np.median(grey) - grey) / np.median(grey), 0, 1)
    h, rms, used, total = refine_grid(dark, p)
    print(f"{p['page']} {p['figure']}: grid residual {rms:.2f} px rms, {used} of {total} crossings")
    inverse, (ox, oy, zoom) = np.linalg.inv(h), p["crop"]
    out = {}
    for key, (shape, alphas, seeds) in p["curves"].items():
        seeds = np.array([(ox + x / zoom, oy + y / zoom) for x, y in seeds])
        hits = [locate(dark, s, shape, size) for s in seeds]
        # A jump of more than 3.5 px means the template locked onto a grid line, so the reading by eye stands.
        pixels = np.array([hit[1] if np.hypot(*(np.array(hit[1]) - s)) <= 3.5 else s for hit, s in zip(hits, seeds)])
        score = [hit[0] if np.hypot(*(np.array(hit[1]) - s)) <= 3.5 else 0.0 for hit, s in zip(hits, seeds)]
        out[key] = {"alpha": alphas, "value": apply(inverse, pixels), "eye": apply(inverse, seeds), "score": score, "pixel": pixels}
    return out, h


def overlay(scans, items, name, box):
    """items: (page, list of pixel arrays). Draws the accepted readings back on the scan."""
    page = items[0][0]
    im = Image.open(scans / page).convert("RGB")
    d = ImageDraw.Draw(im)
    colours = ["#d62728", "#1f77b4", "#2ca02c", "#9467bd", "#ff7f0e"]
    for _, result, h in items:
        for k, curve in enumerate(result.values()):
            for x, y in curve["pixel"]:
                d.line([x - 13, y, x + 13, y], fill=colours[k], width=2)
                d.line([x, y - 13, x, y + 13], fill=colours[k], width=2)
        for a in np.arange(0, .81, .4):
            x, y = apply(h, np.array([[a, 0]]))[0]
            d.ellipse([x - 5, y - 5, x + 5, y + 5], outline="#ff00ff", width=2)
    im = im.crop(box)
    im.thumbnail((1400, 1400))
    im.save(HERE / name, quality=75)


def main():
    scans = Path(sys.argv[1])
    rows = tabulated()
    items = []
    for p, page in ((F5, "678 p. 3"), (F6, "678 p. 3"), (F7, "678 p. 3")):
        result, h = digitise(scans, p, 15)
        items.append((p["page"], result, h))
        for key, r in result.items():
            for alpha, (cl, cm), (ecl, ecm), score in zip(r["alpha"], r["value"], r["eye"], r["score"]):
                rows.append({"dataset": "report-678", "configuration": NAMES[key], "report_id": key, "source": "digitised", "alpha_deg": alpha,
                             "alpha_free_air_deg": round(alpha + WALL * cl, 3), "CL": round(cl, 4), "Cm": round(cm, 4), "page": page, "figure": p["figure"],
                             "uncertainty_CL": .006, "uncertainty_Cm": .003, "reading_check_CL": round(cl - ecl, 4), "reading_check_Cm": round(cm - ecm, 4),
                             "note": "alpha inferred from the 2 degree spacing of the symbols" + ("" if score else "; read by eye only")})
    overlay(scans, items, "overlay-report-678.jpg", (250, 1350, 3250, 3400))
    for (cm_panel, a_panel), page in ((TN12, "1478 p. 29"), (TN11, "1478 p. 28"), (TN13, "1478 p. 30")):
        cm, h1 = digitise(scans, cm_panel, 15)
        al, h2 = digitise(scans, a_panel, 15)
        for key in cm:
            for (cl, c), (_, ec), (cl2, a) in zip(cm[key]["value"], cm[key]["eye"], al[key]["value"]):
                split = abs(cl - cl2) > 0.012
                rows.append({"dataset": "tn-1478", "configuration": key, "report_id": key, "source": "digitised", "alpha_deg": round(a, 2), "alpha_free_air_deg": round(a, 2),
                             "CL": round((cl + cl2) / 2, 4), "Cm": round(c, 4), "page": page, "figure": cm_panel["figure"], "uncertainty_CL": .015 if split else .006, "uncertainty_Cm": .003,
                             "reading_check_CL": round(cl - cl2, 4), "reading_check_Cm": round(c - ec, 4),
                             "note": "CL is the mean of the Cm and alpha plots, reading_check_CL their difference" + ("; the two printed plots disagree here" if split else "")})
        if cm_panel["figure"].startswith("fig. 12"):
            overlay(scans, [(cm_panel["page"], cm, h1), (cm_panel["page"], al, h2)], "overlay-tn-1478.jpg", (300, 150, 1200, 2700))
    with open(HERE / "measurements.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    table = {(r["report_id"], r["alpha_deg"]): r for r in rows if r["source"] == "tabulated"}
    pairs = [(r, table[r["report_id"], r["alpha_deg"]]) for r in rows if r["source"] == "digitised" and (r["report_id"], r["alpha_deg"]) in table]
    for k in ("CL", "Cm"):
        d = np.array([a[k] - b[k] for a, b in pairs])
        print(f"digitised minus tabulated {k}: {len(d)} points, mean {d.mean():+.4f}, rms {np.sqrt((d**2).mean()):.4f}, largest {abs(d).max():.4f}")
    print(len(rows), "rows")


if __name__ == "__main__":
    main()
