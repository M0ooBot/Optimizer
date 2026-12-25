"""Compare the frozen predictions with the tunnel measurements.

    python docs/studies/tailed-tunnel/compare.py

Reads saved results only. Writes comparison.csv beside this file.
Predictions are evaluated at the measured free-air incidence. For Report 678 the extra wall upwash at the tail
is added through upwash.csv; TN 1478 applied its own wall corrections, and the predictions get a Mach factor.
"""
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
UPWASH = (.13, .16, .17)  # deg per unit CL at the tail, low, nominal and high, from source/geometry.json
MACH_FACTOR = 1.05  # TN 1478 at Mach 0.35: AVL's own correction on lift slope, applied to every method
FIT = (-4, 8)  # deg, the interval of solve/slopes.csv
MUNK_FACTOR = .9  # planeopt.aero.fuselage_cm_alpha, the evaluator's body term for aircraft with a tail

METHODS = {
    "AVL, CLAF as written": ("AVL", "written", "body axis", "12x60 aligned"),
    "AVL, CLAF 1": ("AVL", "one", "body axis", "12x60 aligned"),
    "AVL, CLAF as written, AeroSandbox strips": ("AVL", "written", "body axis", "12x30 AeroSandbox"),
    "AVL, CLAF 1, AeroSandbox strips": ("AVL", "one", "body axis", "12x30 AeroSandbox"),
    "flow5, body-axis wake": ("flow5", "", "body axis", "extrapolated"),
    "flow5, settled wake": ("flow5", "", "settled", "extrapolated"),
}
# tail on, tail off: same wing position, setting and fillet state
PAIRS = {"mid_set4_tail_fin_0_no_fillet": "mid_set4_tail_off_no_fillet",
         "mid_set4_tail_fin_-4_no_fillet": "mid_set4_tail_off_no_fillet",
         "low_tail_-4_no_fillet": "low_tail_off_no_fillet",
         "mid_tail_0": "mid_tail_off", "mid_tail_fin_0": "mid_tail_off", "mid_tail_fin_-4": "mid_tail_off",
         "high_tail_0": "high_tail_off", "high_tail_-4": "high_tail_off", "high_tail_+4": "high_tail_off",
         "low_tail_0": "low_tail_off", "low_tail_-4": "low_tail_off", "low_tail_+4": "low_tail_off",
         "vtail35_it+0": "tail_off", "vtail35_it-5": "tail_off", "vtail47_it+4.5": "tail_off",
         "vtail47_it+0": "tail_off", "vtail47_it-5": "tail_off", "vtail47_it-9.5": "tail_off",
         "vtail55_it+0": "tail_off", "vtail55_it-5": "tail_off"}
# same tail at two settings: the pair isolates tail lift slope and arm
SETTINGS = [("mid_set4_tail_fin_-4_no_fillet", "mid_set4_tail_fin_0_no_fillet", 4), ("mid_tail_fin_-4", "mid_tail_fin_0", 4),
            ("high_tail_-4", "high_tail_0", 4), ("high_tail_0", "high_tail_+4", 4),
            ("low_tail_-4", "low_tail_0", 4), ("low_tail_0", "low_tail_+4", 4),
            ("vtail35_it-5", "vtail35_it+0", 5), ("vtail47_it-5", "vtail47_it+0", 5),
            ("vtail47_it-9.5", "vtail47_it-5", 4.5), ("vtail47_it+0", "vtail47_it+4.5", 4.5), ("vtail55_it-5", "vtail55_it+0", 5)]


def read(name):
    return list(csv.DictReader((HERE / name).open()))


def check_frozen():
    record = json.loads((HERE / "solve/predictions.json").read_text())
    for group, folder in (("frozen", "solve"), ("source", "source")):
        for name, digest in record[group].items():
            assert hashlib.sha256((HERE / folder / name).read_bytes()).hexdigest() == digest, name


def measured():
    """configuration -> nominal incidence -> (free-air incidence, CL, Cm). A table value replaces a plotted one."""
    data = defaultdict(dict)
    for row in sorted(read("source/measurements.csv"), key=lambda r: r["source"] == "tabulated"):
        if not row["CL"] or not row["Cm"]:
            continue
        a = float(row["alpha_deg"])
        free = float(row["alpha_free_air_deg"]) if row["alpha_free_air_deg"] else a
        data[row["configuration"]][2 * round(a / 2)] = (free, float(row["CL"]), float(row["Cm"]))
    return data


def predicted():
    table = defaultdict(list)
    for r in read("solve/predictions.csv"):
        table[r["configuration"], r["code"], r["claf"], r["body"] == "True", r["wake"], r["mesh"]].append(
            (float(r["report_alpha_deg"]), float(r["CL"]), float(r["Cm"])))
    return {k: np.array(sorted(v)).T for k, v in table.items()}


def line(x, a, y):
    """Linear interpolation that continues the first segment, for points up to 0.3 deg below the lowest solve."""
    return np.where(x < a[0], y[0] + (x - a[0]) * (y[1] - y[0]) / (a[1] - a[0]), np.interp(x, a, y))


def slope(x, y):
    return np.polyfit(x, y, 1)[0]


def munk(source):
    """dCm/dalpha per degree of the body as the evaluator adds it: 2 k volume / (S c)."""
    g = json.loads((HERE / "source" / source).read_text())
    x, width, height = np.array([[s["x_m"], s["width_m"], s["height_m"]] for s in g["body"]["stations"]]).T
    area = np.pi / 4 * width * height
    volume = np.sum(np.diff(x) * (area[1:] + area[:-1] + np.sqrt(area[1:] * area[:-1])) / 3)
    return np.radians(2 * MUNK_FACTOR * volume / (g["reference"]["area_m2"] * g["reference"]["chord_m"]))


def main():
    check_frozen()
    seen, table = measured(), predicted()
    tail = {(r["configuration"], r["code"], r["claf"], r["body"] == "True"): (float(r["dCL_per_deg"]), float(r["dCm_per_deg"]))
            for r in read("solve/upwash.csv")}

    def solve(method, body, name, points, upwash):
        """CL and Cm of one method at the measured incidences, with wall upwash at the tail."""
        code, claf, wake, mesh = METHODS[method]
        key = (name, code, claf, body, wake, mesh)
        if key not in table and wake == "settled":
            key = (name, code, claf, body, "body axis", mesh)  # no tail, so no settled run
        if key not in table:
            return None
        a, cl, cm = table[key]
        free, lift = points[:, 0], points[:, 1]
        assert a[0] - .3 <= free.min() and free.max() <= a[-1], (name, free, a)
        out = np.array([line(free, a, cl), line(free, a, cm)])
        if name.startswith(("vtail", "tail_off")):
            return out * MACH_FACTOR
        if name in PAIRS:
            out += np.outer(tail[name, code, claf, body], upwash * lift)
        return out

    rows = []

    def add(kind, name, body, method, value, reference, spread=""):
        rows.append(dict(quantity=kind, configuration=name, method=method, body=body, value=round(float(value), 5),
                         measured=round(float(reference), 5), error=round(float(value - reference), 5),
                         error_percent=round(100 * float(value / reference - 1), 1), wall_spread=spread))

    def points(name, shared=None):
        return np.array([seen[name][a] for a in sorted(seen[name]) if FIT[0] <= a <= FIT[1] and (shared is None or a in shared)])

    bodies = {"678": munk("geometry.json"), "1478": munk("geometry-vtail.json")}
    alone = np.array([seen["body_alone"][a] for a in sorted(seen["body_alone"]) if a <= FIT[1]])
    add("dCm per degree, body alone", "body_alone", "Munk", "evaluator's body term", bodies["678"], slope(alone[:, 0], alone[:, 2]))

    for name in seen:
        p = points(name)
        if name == "body_alone" or len(p) < 2:
            continue
        for method in METHODS:
            for body in (False, True):
                q = solve(method, body, name, p, UPWASH[1])
                if q is None:
                    continue
                add("CL per degree", name, body, method, slope(p[:, 0], q[0]), slope(p[:, 0], p[:, 1]))
                add("dCm/dCL", name, body, method, slope(q[0], q[1]), slope(p[:, 1], p[:, 2]))
                if not body and name != "wing_alone":  # added after the predictions were frozen; nothing is fitted
                    term = bodies["1478" if name.startswith(("vtail", "tail_off")) else "678"]
                    add("dCm/dCL", name, "Munk", method, slope(q[0], q[1] + term * p[:, 0]), slope(p[:, 1], p[:, 2]))

    for on, off in PAIRS.items():
        shared = [a for a in seen[on] if a in seen[off] and FIT[0] <= a <= FIT[1]]
        if len(shared) < 2:
            continue
        p, z = points(on, shared), points(off, shared)
        share = lambda q, w: slope(p[:, 0], q) - slope(z[:, 0], w)
        for method in METHODS:
            for body in (False, True):
                got = []
                for upwash in UPWASH:
                    q, w = solve(method, body, on, p, upwash), solve(method, body, off, z, upwash)
                    if q is None or w is None:
                        break
                    got.append(share(q[1], w[1]))
                if got:
                    add("tail share of dCm/dalpha", on, body, method, got[1], share(p[:, 2], z[:, 2]),
                        round(abs(got[2] - got[0]), 5))

    for low, high, step in SETTINGS:
        shared = [a for a in seen[low] if a in seen[high] and FIT[0] <= a <= FIT[1]]
        p, z = points(high, shared), points(low, shared)
        middle = .5 * (p[:, 0].mean() + z[:, 0].mean())
        change = lambda q, w: (np.polyval(np.polyfit(p[:, 0], q, 1), middle) - np.polyval(np.polyfit(z[:, 0], w, 1), middle)) / step
        for method in METHODS:
            for body in (False, True):
                q, w = solve(method, body, high, p, UPWASH[1]), solve(method, body, low, z, UPWASH[1])
                if q is not None and w is not None:
                    add("dCm per degree of tail setting", high + " less " + low, body, method,
                        change(q[1], w[1]), change(p[:, 2], z[:, 2]))

    with (HERE / "comparison.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print("mean error, mean absolute error, percent; n")
    for data in ("678", "1478"):
        for kind in dict.fromkeys(r["quantity"] for r in rows):
            for method in METHODS:
                for body in (False, True, "Munk"):
                    e = [r for r in rows if (r["quantity"], r["method"], r["body"]) == (kind, method, body)
                         and (data == "1478") == r["configuration"].startswith(("vtail", "tail_off"))]
                    if e:
                        err = np.array([r["error"] for r in e])
                        pct = np.array([r["error_percent"] for r in e])
                        print(f"{data:5}{kind:32}{method:42}{ {False: 'none', True: 'AVL', 'Munk': 'Munk'}[body]:5}"
                              f"{err.mean():+.4f} {np.abs(err).mean():.4f} {pct.mean():+7.1f}%  {len(e)}")


if __name__ == "__main__":
    main()
