"""Compare the triangles flow5 solved with the source geometry. Raises GeometryMismatch on any miss.

usage: readback.py            tries deliberately wrong aircraft and writes readback-proof.csv

Works from solved.bin, which the worker fills from flow5's own panel array after the solve, and from geometry.json. It
shares no code with mesh.py: surfaces are turned back by the printed setting and held against the contour files.
"""
import json
import sys
from pathlib import Path

import numpy as np

SOURCE = Path(__file__).resolve().parents[1] / "tailed-tunnel" / "source" / "geometry.json"
SKIN, EDGE, RADIUS, ANGLE = 5e-5, 2e-5, 1e-4, .01  # metres, metres, metres, degrees
FACET = 6e-4                                        # metres, how far flat triangles may cut inside the round body


class GeometryMismatch(Exception):
    pass


def triangles(folder):
    with (Path(folder) / "solved.bin").open("rb") as f:
        count, _ = np.fromfile(f, np.int32, 2)
        return np.fromfile(f, np.float64, 13 * count).reshape(count, 13)


def expected(name, source):
    data = json.loads(Path(source).read_text())
    setup, = [c for c in data["configurations"] if c["name"] == name]
    return data, setup, {s["name"]: s for s in data["surfaces"] if s["name"] in setup["surfaces"] and s["name"] != "fin"}


def heights(path):
    """Upper and lower height of a contour file at any chord fraction."""
    p = np.array([[float(v) for v in line.split()] for line in Path(path).read_text().splitlines()[1:]])
    nose = int(np.argmin(p[:, 0]))
    return lambda x: (np.interp(np.sqrt(x), np.sqrt(p[nose::-1, 0]), p[nose::-1, 1]), np.interp(np.sqrt(x), np.sqrt(p[nose:, 0]), p[nose:, 1]))


def check(folder, name, moment_point, reference, source=SOURCE):
    """Every check as (what, expected, found, tolerance)."""
    data, setup, surfaces = expected(name, source)
    solved, folder = triangles(folder), Path(source).parent
    corners, normals, areas = solved[:, :9].reshape(-1, 3, 3), solved[:, 9:12], solved[:, 12]
    rows = []

    def add(what, want, got, tolerance):
        rows.append((what, float(want), float(got), float(tolerance)))

    # A closed skin with outward normals.
    ids = {}
    tri = np.array([[ids.setdefault(tuple(np.round(p, 9)), len(ids)) for p in t] for t in corners])
    edges = [(int(t[k]), int(t[(k + 1) % 3])) for t in tri for k in range(3)]
    add("edges used twice in the same direction", 0, len(edges) - len(set(edges)), 0)
    add("edges without a partner", 0, len(set(edges) - {e[::-1] for e in edges}), 0)
    cross = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    add("normals along the corner order", 1, (cross * normals).sum(1).min() / np.linalg.norm(cross, axis=1)[(cross * normals).sum(1).argmin()], 1e-6)
    add("areas", 0, np.abs(np.linalg.norm(cross, axis=1) / 2 - areas).max(), 1e-12)
    volume = (corners.mean(1) * cross).sum() / 6

    points = np.unique(corners.reshape(-1, 3).round(12), axis=0)
    left = np.ones(len(points), bool)     # points not yet claimed by a surface
    enclosed = 0.
    for key, s in surfaces.items():
        pivot, angle = np.array(s["incidence_pivot_m"]), np.radians(setup["incidence_deg"].get(key, 0))
        c, n = np.cos(angle), np.sin(angle)
        d = points - pivot
        back = pivot + np.column_stack([d[:, 0] * c - d[:, 2] * n, d[:, 1], d[:, 0] * n + d[:, 2] * c])
        y, le = np.array([q["le_m"][1] for q in s["sections"]]), np.array([q["le_m"] for q in s["sections"]])
        chord, foils = np.array([q["chord_m"] for q in s["sections"]]), [heights(folder / q["airfoil"]) for q in s["sections"]]
        span = np.abs(back[:, 1])
        size = np.interp(span, y, chord)
        x = (back[:, 0] - np.interp(span, y, le[:, 0])) / size
        z = back[:, 2] - np.interp(span, y, le[:, 2])
        near = (span <= y[-1] + 1e-6) & (x > -.01) & (x < 1.01) & (np.abs(z) < .12 * size)
        x = np.clip(x, 0, 1)
        up, down = (np.stack([f(x)[k] * q for f, q in zip(foils, chord)]) for k in (0, 1))
        across = np.arange(len(points))
        j = np.clip(np.searchsorted(y, span) - 1, 0, len(y) - 2)
        f = np.clip((span - y[j]) / (y[j + 1] - y[j]), 0, 1)
        up, down = (h[j, across] * (1 - f) + h[j + 1, across] * f for h in (up, down))
        closed = x > 1 - 1e-6          # flow5's convention: the blunt end is closed to a line
        miss = np.where(closed, np.abs(z), np.minimum(np.abs(z - up), np.abs(z - down)))
        on = near & (miss < SKIN)
        left &= ~on
        for sign, side in ((1, "starboard"), (-1, "port")):
            mine = on & (sign * back[:, 1] > 1e-6)
            edge = mine & (x > 1 - 1e-6)
            nose = mine & (x < 1e-6)
            add(f"{key} {side} tip", y[-1], span[mine].max(), EDGE)
            add(f"{key} {side} points on the skin", 1, mine.sum() > 300, 0)
            if edge.sum() <= 15 or nose.sum() <= 15:
                raise GeometryMismatch(f"{key} {side}: {nose.sum()} points on the leading edge and {edge.sum()} on the trailing edge")
            for label, line, want in (("trailing", edge, chord), ("leading", nose, 0 * chord)):
                add(f"{key} {side} {label} edge position", 0, np.abs(back[line, 0] - np.interp(span[line], y, le[:, 0] + want)).max(), EDGE)
            # Setting from the solved points alone: chord line through nose and trailing edge at the tip.
            a, b = points[nose][span[nose].argmax()], points[edge][span[edge].argmax()]
            add(f"{key} {side} setting", np.degrees(angle), np.degrees(np.arctan2(a[2] - b[2], b[0] - a[0])), ANGLE)
            add(f"{key} {side} tip nose x", pivot[0] + (le[-1, 0] - pivot[0]) * c + (le[-1, 2] - pivot[2]) * n, a[0], EDGE)
            add(f"{key} {side} tip nose z", pivot[2] - (le[-1, 0] - pivot[0]) * n + (le[-1, 2] - pivot[2]) * c, a[2], EDGE)
            for q, station in zip(s["sections"][1:], y[1:]):    # thickness of the solved skin at the printed sections
                if key == "htail" and station > .034:
                    here = mine & (np.abs(span - station) < 1e-9)
                    add(f"{key} {side} stations at y {station}", 1, here.sum() >= 30, 0)
                    add(f"{key} {side} chord at y {station}", q["chord_m"], np.ptp(back[here, 0]), EDGE)

    stations = data["body"]["stations"]
    if setup["body"]:
        x, r = np.array([[q["x_m"], q["width_m"] / 2] for q in stations]).T
        body = points[left]
        add("body nose", x[0], body[:, 0].min(), 1e-6)
        if "htail" not in surfaces:
            add("body point", x[-1], body[:, 0].max(), 1e-6)
        for at, want in list(zip(x, r))[1:-1]:      # cut the solved skin at each printed station
            cut = []
            for t in corners:
                low, high = t[:, 0] < at, t[:, 0] >= at
                if low.any() and high.any():
                    for k in range(3):
                        p, q = t[k], t[(k + 1) % 3]
                        if (p[0] < at) != (q[0] < at):
                            cut.append(p + (at - p[0]) / (q[0] - p[0]) * (q - p))
            cut = np.array(cut)
            away = np.hypot(cut[:, 1], cut[:, 2])
            skin = away < want + 1e-4               # the rest belongs to the wing or the tail
            if not skin.any():
                raise GeometryMismatch(f"body radius at {at}: expected {want:.6g}, solved {away.min():.6g}")
            if not surfaces or not (.084 < at < .255 or at > .428):
                add(f"body section at {at}: nothing outside", 0, (~skin).sum(), 0)
            add(f"body facets at {at}", 0, want - away[skin].min(), max(FACET, .15 * want))
            # The corners of the triangles lie on the skin: a parabola through the nearest ones gives the radius here.
            power = 2 if at < x[r.argmax()] else 1
            close = np.argsort(np.abs(body[:, 0] - at))[:14]
            fit = np.polyfit(body[close, 0] - at, np.hypot(body[close, 1], body[close, 2]) ** power, 2)
            add(f"body radius at {at}", want, max(fit[-1], 0) ** (1 / power), RADIUS)
        inside = np.pi / 3 * np.sum(np.diff(x) * (r[1:] ** 2 + r[1:] * r[:-1] + r[:-1] ** 2))
        if not surfaces:
            add("body volume over that of straight cones", 1, volume / inside, .02)
        # Points that no surface claimed must lie on the body.
        smooth = np.interp(body[:, 0], x, r)
        off = np.hypot(body[:, 1], body[:, 2]) - smooth
        middle = (body[:, 0] > .0254)
        add("body points against straight lines between stations", 0, np.abs(off[middle]).max(), 1e-3)
        add("body points on the nose, outside the straight line", 0, max(0, -off[~middle].min()), 1e-4)
        if surfaces:
            add("wing and tail points inside the body", 0, max(0., (np.interp(points[~left][:, 0], x, r, left=0, right=0)
                - np.hypot(points[~left][:, 1], points[~left][:, 2])).max()), 1e-3)
    else:
        add("points on no surface", 0, left.sum(), 0)
    for k, axis in enumerate("xyz"):
        add(f"moment point {axis}", setup["moment_point_m"][k], moment_point[k], 1e-9)
    for k, key in enumerate(("area_m2", "chord_m")):
        add(f"reference {key}", data["reference"][key], reference[k], 1e-9)
    bad = [r for r in rows if not abs(r[2] - r[1]) <= r[3]]
    if bad:
        raise GeometryMismatch("; ".join(f"{w}: expected {a:.6g}, solved {b:.6g}, allowed {t:.2g}" for w, a, b, t in bad[:6]))
    return rows


def prove(out):
    """Wrong aircraft must be refused."""
    import csv

    import mesh as M
    import run as R
    data = json.loads(SOURCE.read_text())
    size = M.Size(body_m=.012)

    def variant(label, change):
        copy = json.loads(json.dumps(data))
        change(copy)
        folder = out / "variants" / label
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "geometry.json").write_text(json.dumps(copy))
        if not (folder / "airfoils").exists():
            (folder / "airfoils").symlink_to(SOURCE.parent / "airfoils")
        return folder / "geometry.json"

    def setting(name, surface, value):
        return lambda g: next(c for c in g["configurations"] if c["name"] == name)["incidence_deg"].update({surface: value})

    def surface(name, change):
        return lambda g: [change(s) for s in g["surfaces"] if s["name"] == name]

    def shift(s):
        for q in s["sections"]:
            q["le_m"][0] += .0005

    def thin(s):
        s["sections"][0]["airfoil"] = "airfoils/naca0009.dat"

    def body(factor=1., at=None):
        def change(g):
            for k, q in enumerate(g["body"]["stations"]):
                if at is None or k == at:
                    q["width_m"] *= factor
        return change
    both, off = "mid_set4_tail_fin_-4_no_fillet", "mid_set4_tail_off_no_fillet"
    cases = [("right aircraft, tail on", both, None), ("right aircraft, tail off", off, None),
             ("tail setting 0.1 deg out", both, setting(both, "htail", -.1)), ("wing setting 0.1 deg out", off, setting(off, "wing_mid", 4.1)),
             ("tail 0.5 mm aft", both, surface("htail", shift)), ("wing root section 9% thick", off, surface("wing_mid", thin)),
             ("body 1% too wide", off, body(1.01)), ("one body station 2% too wide", off, body(1.02, 12))]
    rows = []
    for label, name, change in cases:
        source = variant(label.replace(" ", "-").replace("%", "pc"), change) if change else SOURCE
        mesh = M.build(name, size, source=source)
        folder = R.solve(out / label.replace(" ", "-").replace("%", "pc"), mesh, [(0., 0.)])
        rows.append((label, change is not None, verdict(folder, name, (.127, 0, 0))))
    rows.append(("moment point 1 mm out", True, verdict(folder.with_name("right-aircraft,-tail-off"), off, (.128, 0, 0))))
    with Path(__file__).with_name("readback-proof.csv").open("w", newline="") as f:
        table = csv.writer(f, lineterminator="\n")
        table.writerow(["aircraft", "wrong", "refused", "first reasons"])
        for label, wrong, reason in rows:
            table.writerow([label, wrong, bool(reason), reason])
            print(label, "| refused:", reason or "no")
    if any(wrong != bool(reason) for _, wrong, reason in rows):
        raise SystemExit("the read-back missed a wrong aircraft or refused a right one")


def verdict(folder, name, moment_point):
    try:
        check(folder, name, moment_point, (.096774, .127))
        return ""
    except GeometryMismatch as error:
        return str(error)[:300]


if __name__ == "__main__":
    prove(Path(sys.argv[1]).resolve())
