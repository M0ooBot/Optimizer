"""Numbers behind the open items: TN 1478 wing station, pivot, tail-off correction, body width.

usage, from the repository root: .venv/bin/python docs/studies/tailed-tunnel/geometry-review/open_items.py
"""
import csv
import json
from pathlib import Path

import numpy as np

SRC = Path(__file__).resolve().parent.parent / "source"
m = [r for r in csv.DictReader(open(SRC / "measurements.csv", encoding="utf-8")) if r["dataset"] == "tn-1478"]
get = lambda k: np.array([[float(r["alpha_deg"]), float(r["CL"]), float(r["Cm"])] for r in m if r["report_id"] == k])
S, C = 1170.0, 14.43

print("(a) full-size airplane, RM L7L12: 13.313 ft from c.g. at 25.3 percent to the tail quarter chord = %.2f in at 1/4 scale" % (13.313 * 12 / 4))
for w in (45.42, 43.1):
    cg = w - 2.17 + .003 * C
    print(f"    wing 40 percent line at {w}: conventional tail hinge 88.25, root quarter chord {88.25 - .55 * 9.125:.2f}, arm {88.25 - .55 * 9.125 - cg:.2f} in")

off = get("tail_off")
its = {4.5: "vtail47_it+4.5", 0.0: "vtail47_it+0", -5.0: "vtail47_it-5", -9.5: "vtail47_it-9.5"}
print("(e) effective downwash at the 47 deg tail from the plotted moments, against fig. 14 read by eye (0.70, 1.38, 2.97 at -3, 0, 7 deg)")
for label, k in (("tail-off as plotted", 0.0), ("tail-off with 0.0222 CL taken out", .0222)):
    out = []
    for a in (-3, 0, 4, 6.5):
        cm0 = np.interp(a, off[:, 0], off[:, 2] - k * off[:, 1])
        i = np.array(sorted(its))
        on = np.array([np.interp(a, get(its[q])[:, 0], get(its[q])[:, 2]) for q in i])
        out.append(a + np.interp(-cm0, -on, i))
    print("   ", label, np.round(out, 2), "at -3, 0, 4, 6.5 deg")

print("(d) tail quarter mean chord at x = 82.34, z = 14.0; shift for a 5 deg setting, by pivot")
for x, z in ((77.5, 6.25), (87.9, 6.25), (93.0, 6.25), (87.9, 0.0)):
    t = np.radians(-5)
    dx, dz = 82.34 - x, 14.0 - z
    print(f"    pivot ({x}, {z}): dx {dx * np.cos(t) + dz * np.sin(t) - dx:+.2f} in, dz {-dx * np.sin(t) + dz * np.cos(t) - dz:+.2f} in")

b = np.array([[q["x_m"], q["width_m"]] for q in json.loads((SRC / "geometry-vtail.json").read_text())["body"]["stations"]]) / .0254
x = np.linspace(77.3, 93, 200)
w = np.interp(x, b[:, 0], b[:, 1])
narrow = np.interp(x, [77.3, 92.1, 93], [7.91, 3.44, 3.4])
print("body width aft of station 77, slender-body moment slope error, upper bound: %.5f per deg" % (np.pi / 2 / (S * C) * np.trapezoid(w**2 - narrow**2, x) * np.pi / 180))
