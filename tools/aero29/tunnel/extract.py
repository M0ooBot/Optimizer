"""Extract published Ananda vectors and calibrated TN 2284 scan coordinates."""

import argparse
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from .predict import write_csv

import numpy as np


SVG_NS = "{http://www.w3.org/2000/svg}"
NUMBER = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
# Zero-based indices in SVG document order from Poppler pdftocairo 26.01.0.
# Axes are ((x0, input0), (x1, input1)), ((y0, output0), (y1, output1)).
FX_CALIBRATION = (
    ("5a", "CL", 80000, 7, "stroke", 12982, 79, ((106.0312, -20), (294.3984, 30)),
     ((409.3984, -.5), (237.4961, 2.))),
    ("5b", "CL", 100000, 7, "stroke", 26288, 78, ((341.1289, -20), (530.4414, 30)),
     ((409.7461, -.5), (236.9805, 2.))),
    ("6", "CD", 80000, 7, "stroke", 39571, 79, ((222.2383, -20), (409.7539, 30)),
     ((673.4062, 0.), (502.2852, .5))),
    ("6", "CD", 100000, 7, "stroke", 39651, 79, ((222.2383, -20), (409.7539, 30)),
     ((673.4062, 0.), (502.2852, .5))),
    ("7a", "Cm", 100000, 8, "stroke", 12942, 79, ((106.4180, -20), (295.6289, 30)),
     ((255.3047, .1), (82.6289, -.4))),
    ("9b", "CL", 80000, 10, "stroke", 8361, 79, ((302.3125, -20), (493.6641, 30)),
     ((652.9922, -.5), (432.582, 2.5))),
    ("9b", "CL", 100000, 10, "stroke", 8363, 78, ((302.3125, -20), (493.6641, 30)),
     ((652.9922, -.5), (432.582, 2.5))),
    ("9b", "Cm", 80000, 10, "marker", 11835, 79, ((302.3125, -20), (493.6641, 30)),
     ((652.9922, .3), (432.582, -.3))),
    ("9b", "Cm", 100000, 10, "marker", 12309, 79, ((302.3125, -20), (493.6641, 30)),
     ((652.9922, .3), (432.582, -.3))),
)

# Figure 5 and Figure 6 use page previews of width 1350 after rotating 270°.
# Horizontal scale at each diamond is corrected for the visible scan skew.
NACA_SLOPES = {
    0: (((929.2, 206.6), (286.5, 122.9)), ((840.2, 470.1), (489.7, 413.6))),
    35: (((1074.1, 234.2), (287.3, 123.7)), ((974.7, 447.8), (490.4, 414.2))),
    45: (((1115.2, 243.6), (287.4, 123.6)), ((1012.6, 420.3), (490.8, 414.7))),
}
# Figure 8 four grid corners (upper left/right, lower left/right) and open-circle marks.
NACA_SPAN = {
    0: (28, ((747,411), (1165,412), (746,660), (1164,661)),
        ((777,464), (831,460), (906,465), (987,482), (1075,520))),
    35: (29, ((752,398), (1167,396), (752,644), (1167,645)),
         ((843,465), (885,464), (932,465), (992,466), (1083,492), (1132,525))),
    45: (30, ((740,403), (1174,404), (740,659), (1172,661)),
         ((826,465), (862,468), (897,465), (949,473), (1004,478), (1066,495), (1140,538))),
}
# Figure 4(d) moment panels, cropped from the full-resolution rotated page at
# preview bounds (805,438) to (1026,710). Each panel has C_m=0 and -0.1 grid lines.
NACA_MOMENT = {
    0: ((13, 90), ((50,436), (29,390), (45,344), (29,299), (29,252), (24,206))),
    35: ((166, 243), ((188,432), (177,389), (182,348), (186,304), (185,262), (181,221))),
    45: ((320, 397), ((333,435), (337,390), (343,351), (347,314), (345,273), (353,229), (357,190))),
}


def paths(svg):
    return [p.attrib for p in ET.parse(svg).getroot().iter(SVG_NS + "path")]


def path_points(path):
    d = path["d"]
    matrix = path.get("transform", "matrix(1, 0, 0, 1, 0, 0)")
    a, b, c, e, tx, ty = map(float, re.search(r"matrix\((.*)\)", matrix)[1].split(","))
    coords = np.asarray(re.findall(NUMBER, d), dtype=float).reshape(-1, 2)
    return coords @ [[a, b], [c, e]] + [tx, ty]


def marker_center(path):
    coordinates = path_points(path)
    low, high = coordinates.min(axis=0), coordinates.max(axis=0)
    if not (np.allclose(high - low, .567, atol=.02) and " C " in path["d"] and "stroke" not in path):
        raise ValueError("Expected solid center dot on an experimental marker")
    return (low + high) / 2


def affine(value, axis):
    (a, u), (b, v) = axis
    return u + (v-u) * (value-a) / (b-a)


def ananda_curves(directory):
    full_paths = {page: paths(directory / f"ananda-{page}.svg") for page in (7, 8, 10)}
    stroke_paths = {
        page: [p for p in records if "transform" in p and "stroke" in p]
        for page, records in full_paths.items()
    }
    for figure, quantity, reynolds, page, mode, first, count, xcal, ycal in FX_CALIBRATION:
        if mode == "marker":
            points = np.array([marker_center(p) for p in full_paths[page][first:first+count]])
        else:
            curve = stroke_paths[page][first]
            if " C " in curve["d"] or curve["d"].count("M ") != 1:
                raise ValueError("Expected one continuous measured polyline")
            points = path_points(curve)
        alpha = affine(points[:, 0], xcal)
        values = affine(points[:, 1], ycal)
        turn = int(np.argmax(alpha))
        if len(points) != count or not (36 <= turn <= 41) or not (-15.5 < alpha[0] < -14.5):
            raise ValueError(f"Unexpected path shape for Ananda Figure {figure} {quantity} Re {reynolds}")
        for i, (a, v) in enumerate(zip(alpha, values, strict=True)):
            yield dict(
                case=f"Ananda-{reynolds}", Re_MAC=reynolds, pdf_page=page, figure=figure,
                quantity=quantity, branch="up" if i <= turn else "down", sequence=i,
                alpha_deg=round(float(a), 3), value=round(float(v), 5),
                x_svg_pt=round(float(points[i, 0]), 4), y_svg_pt=round(float(points[i, 1]), 4),
            )


def naca_observations():
    for sweep, (lift, center) in NACA_SLOPES.items():
        case = f"TN2284-{sweep:02d}"
        (x, y), (y_lo, y_hi) = lift
        yield dict(case=case, pdf_page=19, figure="5", quantity="dCL_dalpha_per_deg",
                   x_px=x, y_px=y, value=round(affine(y, ((y_lo, .04), (y_hi, .08))), 5))
        (x, y), (y_lo, y_hi) = center
        mac = affine(y, ((y_lo, 20), (y_hi, 30)))
        yield dict(case=case, pdf_page=20, figure="6", quantity="dCm_dCL", x_px=x, y_px=y,
                   x_ac_percent_mac=round(mac, 3), value=round(.25 - mac / 100, 5))
        page, corners, markers = NACA_SPAN[sweep]
        (lt, top_l), (rt, top_r), (lb, bot_l), (rb, bot_r) = corners
        for x, y in markers:
            top = affine(x, ((lt, top_l), (rt, top_r)))
            bottom = affine(x, ((lb, bot_l), (rb, bot_r)))
            left = affine(y, ((top_l, lt), (bot_l, lb)))
            right = affine(y, ((top_r, rt), (bot_r, rb)))
            eta = affine(x, ((left, 0.), (right, 1.)))
            loading = affine(y, ((top, 1.5), (bottom, 0.)))
            yield dict(case=case, pdf_page=page, figure="8", quantity="dcl_chord_over_dCL_cavg",
                       x_px=x, y_px=y, eta=round(eta, 4), value=round(loading, 4))
        (x_origin, x_neg_01), markers = NACA_MOMENT[sweep]
        for x, y in markers:
            yield dict(case=case, pdf_page=17, figure="4d", quantity="Cm", x_px=x, y_px=y,
                       CL=round(affine(y, ((464, 0.), (6, 1.2))), 4),
                       value=round(affine(x, ((x_origin, 0.), (x_neg_01, -.1))), 5))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ananda_svg_directory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True)
    write_csv(args.output / "ananda-observations.csv", list(ananda_curves(args.ananda_svg_directory)))
    write_csv(args.output / "naca-observations.csv", list(naca_observations()))
    calibration = dict(Ananda=FX_CALIBRATION, TN2284_slopes=NACA_SLOPES, TN2284_span=NACA_SPAN, TN2284_4d=NACA_MOMENT)
    (args.output / "digitization-calibration.json").write_text(json.dumps(calibration, indent=2) + "\n")


if __name__ == "__main__":
    main()

