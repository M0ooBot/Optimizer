"""Check the geometry that was solved against source/geometry.json. A comparison with measurements is only valid if this passes.

    check("geometry.json", "wing+tail", flow5=FOLDER, avl=FOLDER)      # raises GeometryMismatch, else returns the table

flow5 is read from the solved triangles (panels.csv) and result.json: each surface is turned back by its setting and cut by
planes square to its span, and the pitching moment is summed again from the panel pressures about the moment point in geometry.json.
AVL is read from its own strip and element listing and totals. Only CLAF and the thickness, which AVL does not print,
come from the deck.
Nothing here uses the loader or the deck writers. The expected shape is worked out again from the JSON.

command line: readback.py geometry.json CONFIGURATION [--flow5 FOLDER] [--avl FOLDER] [--claf CHOICE]
"""
import argparse
import json
import re
from pathlib import Path

import aerosandbox as asb
import numpy as np
import pandas as pd
from scipy.optimize import least_squares

CUTS = (.0317, .4983, .9683)  # across each span segment; odd numbers, to stay off the mesh rows
MITRE = .15                   # and this many chords x tan(bend) clear of a bend, where a square cut meets both sides
TOLERANCE = dict(position=5e-4, mean_angle=.05, angle=.1, size=3e-3, reference=1e-4, contour=1.5e-3,
                 camber=5e-3, moment=2e-4)
# position: of the reference chord. mean_angle, angle: degrees, over the surface and at the worst station. size, reference:
# relative. contour: of the local chord. moment: Cm.
# mean_angle is half the reports' assumed setting error. flow5 needs up to 0.04 of it on the tapered V-tails, where its
# mitred centre section skews the skin a little. Flat surfaces come out within 0.002.
# camber: AVL only, whose dozen slopes are integrated here to a camber line.


class GeometryMismatch(Exception):
    pass


def contour(name, folder):
    """Points from the upper trailing edge round the nose to the lower, nose (0, 0), middle of the trailing edge (1, 0)."""
    if name.endswith(".dat") or ".af" in name:
        rows = [line.split() for line in (folder / name).read_text().splitlines()]
        points = np.array([[float(a) for a in r] for r in rows if len(r) == 2 and all(re.fullmatch(r"[-+.\deE]+", a) for a in r)])
    else:
        points = asb.Airfoil(name).coordinates
    end = (points[0] + points[-1]) / 2
    along = end / np.linalg.norm(end)
    points = points @ np.array([along, [-along[1], along[0]]]).T / np.linalg.norm(end)
    nose = np.argmin(np.hypot(*points.T))
    sides = []
    for part in (points[:nose + 1], points[nose:]):  # by arc length, so that two contours can be averaged
        s = np.r_[0, np.cumsum(np.hypot(*np.diff(part, axis=0).T))]
        t = (1 - np.cos(np.linspace(0, np.pi, 201))) / 2 * s[-1]
        sides.append(np.column_stack([np.interp(t, s, part[:, k]) for k in (0, 1)]))
    return np.vstack([sides[0], sides[1][1:]])


GRID = np.linspace(.05, .9, 171)


def blend(a, b, w):
    """The contour a fraction w of the way from a to b, joining points of equal x as straight-line elements do."""
    if np.array_equal(a, b):
        return a
    nose, x = len(a) // 2, (1 - np.cos(np.linspace(0, np.pi, 201))) / 2
    sides = []
    for turn, part in ((-1, slice(None, nose + 1)), (1, slice(nose, None))):
        z = [np.interp(x, np.maximum.accumulate(c[part][::turn, 0]), c[part][::turn, 1]) for c in (a, b)]
        sides.append(np.column_stack([x, (1 - w) * z[0] + w * z[1]])[::turn])
    return np.vstack([sides[0], sides[1][1:]])


def split(points):
    """Upper minus lower, and their mean, on GRID, for points ordered round the section."""
    nose = np.argmin(points[:, 0])
    upper, lower = points[nose::-1], points[nose:]
    a, b = (np.interp(GRID, p[:, 0], p[:, 1]) for p in (upper, lower))
    return a - b, (a + b) / 2


def distance(points, line):
    """Signed distance from points to a polyline that runs anticlockwise from the upper trailing edge, outside positive."""
    a, d = line[:-1], np.diff(line, axis=0)
    t = np.clip(np.einsum("pij,ij->pi", points[:, None] - a, d) / np.einsum("ij,ij->i", d, d), 0, 1)
    away = points[:, None] - a - t[..., None] * d
    k = np.arange(len(points)), np.einsum("pij,pij->pi", away, away).argmin(1)
    size = np.linalg.norm(away[k], axis=1)
    side = d[k[1], 1] * away[k][:, 0] - d[k[1], 0] * away[k][:, 1]
    return np.where(side >= 0, size, -size)


def place(points, line):
    """Best shift, turn (nose up) and scale that lay the wanted contour on the solved points, and what is left over."""
    def lay(q):
        c, s = np.cos(q[2]), np.sin(q[2])
        return line @ np.array([[c, s], [-s, c]]).T * (1 + q[3]) + q[:2]
    fit = least_squares(lambda q: distance(points, lay(q)), np.zeros(4), x_scale=[.01, .01, .01, .01])
    return fit.x, fit.fun


def turn(points, pivot, degrees):
    """Turn points nose up about a spanwise axis through the pivot."""
    c, s = np.cos(np.radians(degrees)), np.sin(np.radians(degrees))
    return (points - np.array(pivot)) @ np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]).T + np.array(pivot)


def expected(data, configuration, folder, turned=True):
    """{surface: [half, ...]}, a half being its sections' leading and trailing edges and contours.

    turned=False leaves out the tail and wing settings.
    """
    setup, = [c for c in data["configurations"] if c["name"] == configuration]
    out = {}
    for s in data["surfaces"]:
        if s["name"] not in setup["surfaces"]:
            continue
        le = np.array([k["le_m"] for k in s["sections"]], dtype=float)
        step = np.diff(le[:, 1:], axis=0)
        step /= np.linalg.norm(step, axis=1)[:, None]
        after, before = np.vstack([step, step[-1]]), np.vstack([step[0], step])
        if s["symmetric"] and le[0, 1] == 0:  # the halves meet in the plane of symmetry
            before[0] *= [1, -1]
        d = (after + before) / np.linalg.norm(after + before, axis=1)[:, None]
        up = np.column_stack([np.zeros(len(d)), -d[:, 1], d[:, 0]]) / np.einsum("ij,ij->i", d, after)[:, None]
        t, c = np.radians([k["twist_deg"] for k in s["sections"]]), np.array([k["chord_m"] for k in s["sections"]])
        te = le + c[:, None] * (np.cos(t)[:, None] * [1, 0, 0] - np.sin(t)[:, None] * up)
        angle = (setup.get("incidence_deg") or {}).get(s["name"]) or 0.
        if angle and turned:
            le, te = (turn(p, s["incidence_pivot_m"], angle) for p in (le, te))
        foils = [contour(k["airfoil"], folder) for k in s["sections"]]
        out[s["name"]] = [(le * [1, side, 1], te * [1, side, 1], foils) for side in ((1, -1) if s["symmetric"] else (1,))]
    return out


def frame(a, b):
    """Unit span axis of the segment from a to b, and its upper normal (upper side as on the starboard half)."""
    d = np.array([0, b[1] - a[1], b[2] - a[2]])
    d /= np.linalg.norm(d)
    return d, np.array([0, -d[2], d[1]])


def incidence(chord, span):
    """Angle in degrees, nose up positive, between the x axis and the plane of a chord line and a leading edge."""
    n = np.cross(chord, span)
    return np.degrees(np.arcsin(n[0] / np.linalg.norm(n)))


def cut(corners, a0, a1, b0, b1, f, axis):
    """Where the plane at fraction f of a segment meets the mesh lines that run along the span.

    Each triangle that is cut has one edge along the span and one diagonal across a panel. The diagonal's crossing
    lies inside the curved skin, so only the edge that keeps its place on the chord is used.
    """
    length = (a1 - a0) @ axis
    s = (corners - a0) @ axis / length
    a, chord = a0 + s[..., None] * (a1 - a0), np.linalg.norm(b0 - a0) * (1 - s) + np.linalg.norm(b1 - a1) * s
    place_on_chord = (corners - a) / chord[..., None]
    found = []
    side = s > f
    for k in np.flatnonzero(side.any(1) & ~side.all(1)):
        edges = [(i, j) for i, j in ((0, 1), (1, 2), (2, 0)) if side[k, i] != side[k, j]]
        moves = {(i, j): np.linalg.norm(place_on_chord[k, i] - place_on_chord[k, j]) for i, j in ((0, 1), (1, 2), (2, 0))}
        i, j = min(edges, key=moves.get)
        if moves[i, j] > .35 * max(moves.values()):
            continue  # a skewed row next to a bend: the plane met only a chordwise edge and a diagonal
        t = (f - s[k, i]) / (s[k, j] - s[k, i])
        found.append(corners[k, i] + t * (corners[k, j] - corners[k, i]))
    return np.array(found)


def cuts(le, te, i, symmetric):
    """The cut fractions of segment i, moved clear of a bend at either end."""
    axes = [frame(a, b)[0] for a, b in zip(le, le[1:])]
    before = axes[i - 1] if i else axes[0] * [1, 1, -1] if symmetric and le[0, 1] == 0 else axes[0]
    after = axes[min(i + 1, len(axes) - 1)]
    length = np.linalg.norm((le[i + 1] - le[i])[1:])
    clear = [MITRE * np.linalg.norm(te[k] - le[k]) * np.sqrt(max(1 / max(d @ axes[i], .1) ** 2 - 1, 0)) / length
             for k, d in ((i, before), (i + 1, after))]
    return max(CUTS[0], clear[0]), CUTS[1], min(CUTS[2], 1 - clear[1])


class Table:
    def __init__(self, scale):
        self.rows, self.scale = [], scale

    def add(self, code, surface, quantity, want, got, kind):
        limit = TOLERANCE[kind] * (self.scale if kind == "position"
                                   else abs(want) if kind in ("size", "reference") else 1)
        self.rows.append(dict(code=code, surface=surface, quantity=quantity, expected=want, solved=got,
                              difference=got - want, tolerance=limit, ok=bool(abs(got - want) <= limit)))

    def worst(self, code, surface, quantity, pairs, kind):
        """One row for a list of (expected, solved): the pair that is furthest off."""
        self.add(code, surface, quantity, *max(pairs, key=lambda p: abs(p[1] - p[0]) if np.isfinite(p[1]) else np.inf), kind)


def integrals(segments):
    """Area and mean aerodynamic chord from (length, chord, chord) per segment."""
    area = sum(s * (a + b) / 2 for s, a, b in segments)
    return area, sum(s * (a * a + a * b + b * b) / 3 for s, a, b in segments) / area


def read_flow5(table, halves, folder, data, settings):
    """halves are the surfaces before their settings. The solved mesh is turned back by each setting before it is cut, so
    the cuts are square to the sections. A wrong setting is what is left over."""
    panels = pd.read_csv(folder / "panels.csv")
    owners = np.array(json.loads((folder / "request.json").read_text())["owners"])
    result = json.loads((folder / "result.json").read_text())
    corners = panels[[f"{a}{k}" for k in "123" for a in "xyz"]].to_numpy().reshape(-1, 3, 3)
    owner = np.where(panels.part >= 0, owners[panels.part], "body")
    for name in sorted(set(owner) ^ set(halves)):
        table.add("flow5", name, "surface present in both", float(name in halves), float(name in owner), "moment")
    skin = panels.side.isin(["top", "bottom", "mid"]).to_numpy()
    for name, sides in halves.items():
        mine = corners[(owner == name) & skin]
        if not len(mine):
            continue
        setting, pivot = settings.get(name, (0., None))
        if setting:
            mine = turn(mine, pivot, -setting)
        segments, want_segments, checks, turns = [], [], {}, []
        for le, te, foils in sides:
            part = mine
            if len(sides) == 2:
                part = mine[mine[:, :, 1].mean(1) * np.sign(le[-1, 1]) > 0]
            nodes = part.reshape(-1, 3)
            # How far the mesh reaches along the span, at the leading edge, past the first and last section.
            for label, p, q, c in (("root", le[0], le[1], te[0] - le[0]), ("tip", le[-1], le[-2], te[-1] - le[-1])):
                near = nodes[np.linalg.norm(nodes - p, axis=1) < .1 * np.linalg.norm(c)]
                reach = ((near - p) @ frame(q, p)[0]).max() if len(near) else np.nan
                # In a V the thick centre section reaches across; the plane of symmetry is checked by the cuts.
                if label == "tip" or len(sides) == 1:
                    checks.setdefault(f"{label} leading edge, along the span", []).append((0., reach))
            for i in range(len(le) - 1):
                axis, up = frame(le[i], le[i + 1])
                if len(sides) == 2 and le[-1, 1] < 0:
                    up = -up
                length = (le[i + 1] - le[i]) @ axis
                chords, wanted = [], []
                for f in cuts(le, te, i, len(sides) == 2):
                    a = le[i] + f * (le[i + 1] - le[i])
                    t = ((a - te[i]) @ axis) / ((te[i + 1] - te[i]) @ axis)
                    b = te[i] + t * (te[i + 1] - te[i])
                    points = cut(part, le[i], le[i + 1], te[i], te[i + 1], f, axis)
                    if len(points) < 10:
                        checks.setdefault("surface found at every station", []).append((0., np.nan))
                        continue
                    chord = np.linalg.norm(b - a)
                    along = (b - a) / chord
                    normal = up - (up @ along) * along
                    normal /= np.linalg.norm(normal)
                    w = f * np.linalg.norm(te[i + 1] - le[i + 1]) / chord
                    line = blend(foils[i], foils[i + 1], w)
                    flat = np.unique(np.column_stack([(points - a) @ along, (points - a) @ normal]).round(10) / chord, axis=0)
                    # flow5 closes a blunt trailing edge over its last panel, so that panel is left out of the fit.
                    (dx, dn, leftover, grow), rest = place(flat[flat[:, 0] < .97], line)
                    want = incidence(b - a, le[i + 1] - le[i]) * (np.sign(le[-1, 1]) if len(sides) == 2 else 1)
                    turns.append((length * chord, np.degrees(leftover), abs(axis[1])))
                    nose = a + (dx * along + dn * normal) * chord
                    tail = points[points[:, 0].argmax()]
                    chords.append((f, chord * (1 + grow)))
                    wanted.append((f, chord))
                    pairs = {"LE x": (a[0], nose[0]), "LE offset normal to the surface": (0., (nose - a) @ up),
                             "TE x": (b[0], tail[0]), "TE offset normal to the surface": (0., (tail - b) @ up),
                             "incidence, worst": (want, want + np.degrees(leftover))}
                    where = "inner" if i == 0 and f < .3 else "outer" if i == len(le) - 2 and f > .7 else None
                    if where:
                        pairs |= {f"LE x, {where} end": (a[0], nose[0]), f"LE z, {where} end": (a[2], nose[2]),
                                  f"incidence, {where} end": (want, want + np.degrees(leftover))}
                    # The solved section itself: its points in order round the section, against the wanted contour.
                    middle = np.interp(flat[:, 0], np.r_[0, GRID, 1], np.r_[0, split(line)[1], 0])
                    top = flat[:, 1] > middle
                    ring = np.vstack([flat[top][::-1], flat[~top]])
                    (thick, bend), (want_thick, want_bend) = split(ring), split(line)
                    k = np.abs(want_bend).argmax()
                    pairs |= {"contour, largest error": (0., rest[np.abs(rest).argmax()]),
                              "thickness ratio": (want_thick.max(), thick.max()), "camber ratio": (want_bend[k], bend[k])}
                    for key, pair in pairs.items():
                        checks.setdefault(key, []).append(pair)
                for out, rows in ((segments, chords), (want_segments, wanted)):
                    if len(rows) == len(CUTS):
                        (f0, c0), _, (f1, c1) = rows
                        slope = (c1 - c0) / (f1 - f0)
                        out.append((length, c0 - f0 * slope, c0 + (1 - f0) * slope))
        for key, pairs in checks.items():
            kind = ("angle" if "incidence" in key else "contour" if "contour" in key or "ratio" in key else "position")
            table.worst("flow5", name, key, pairs, kind)
        weight, over, upright = np.array(turns).T
        mean = weight @ over / (weight @ upright if setting else weight.sum())
        table.add("flow5", name, "setting" if setting else "incidence error, mean over the surface", setting, setting + mean, "mean_angle")
        if segments:
            for key, want, got in zip(("area", "mean aerodynamic chord"), integrals(want_segments), integrals(segments)):
                table.add("flow5", name, key, want, got, "size")
    ref, flow = data["reference"], data["flow"]
    q_sum = -panels[["nx", "ny", "nz"]].to_numpy() * panels.area.to_numpy()[:, None] * skin[:, None]
    centre = corners.mean(1) - ref["moment_point_m"]
    for k, p in enumerate(result["points"]):
        moment = np.cross(centre, q_sum * panels[f"cp{k}"].to_numpy()[:, None])[:, 1].sum()
        table.add("flow5", "all", f"Cm at {p['alpha_deg']:g} deg, summed again about the source moment point",
                  moment / ref["area_m2"] / ref["chord_m"], p["Cm"], "moment")
    p = result["points"][0]
    references(table, "flow5", ref, p["reference"], p["cog_m"])
    table.add("flow5", "all", "speed", flow["speed_m_s"], p["speed_m_s"], "size")


def references(table, code, ref, solved, moment_point):
    for key, got in zip(("area_m2", "chord_m", "span_m"), solved):
        table.add(code, "all", f"reference {key}", ref[key], got, "reference")
    for axis, want, got in zip("xyz", ref["moment_point_m"], moment_point):
        table.add(code, "all", f"moment point {axis}", want, got, "position")


def read_claf(table, halves, folder, claf):
    """Thickness and CLAF along each surface as the deck gives them, joined between sections as AVL's amake.f does."""
    for block in re.split(r"(?m)^SURFACE$", (folder / "airplane.avl").read_text())[1:]:
        name = block.split("\n")[1].strip()
        if name not in halves:
            continue
        number = r"[-+.\dEe]+"
        deck = [(np.array(re.findall(number, s.split("\n")[2]), dtype=float), folder / re.search(r"AFIL\n(\S+)", s)[1],
                 float(re.search(rf"CLAF\n({number})", s)[1])) for s in re.split(r"(?m)^SECTION$", block)[1:]]
        place = np.r_[0, np.cumsum([np.linalg.norm((b[0] - a[0])[1:3]) for a, b in zip(deck, deck[1:])])]
        chord = np.array([d[0][3] for d in deck])
        thick = np.array([split(contour(d[1].name, folder))[0].max() for d in deck])
        le, te, foils = halves[name][0]
        want_place = np.r_[0, np.cumsum(np.linalg.norm(np.diff(le[:, 1:], axis=0), axis=1))]
        want_chord = np.linalg.norm(te - le, axis=1)
        for f in (0, .25, .5, .75, 1):
            i = min(np.searchsorted(want_place, f * want_place[-1], side="right") - 1, len(le) - 2)
            g = (f * want_place[-1] - want_place[i]) / (want_place[i + 1] - want_place[i])
            local = (1 - g) * want_chord[i] + g * want_chord[i + 1]
            want = split(blend(foils[i], foils[i + 1], g * want_chord[i + 1] / local))[0].max()
            at = f * place[-1]
            got = [np.interp(at, place, chord * v) / np.interp(at, place, chord) for v in (thick, [d[2] for d in deck])]
            table.add("AVL", name, f"thickness ratio at {f:g} of the span", want, got[0], "contour")
            one = claf == "one" or claf == f"one on {name}"
            table.add("AVL", name, f"CLAF at {f:g} of the span", 1. if one else 1 + .77 * want, got[1], "contour")


def read_avl(table, halves, folder, data):
    text = (folder / "elements.txt").read_text()
    numbers = {k: float(v) for k, v in re.findall(r"(\w+)\s*=\s*([-+.\dE]+)", (folder / "totals.txt").read_text())}
    references(table, "AVL", data["reference"], [numbers[k] for k in ("Sref", "Cref", "Bref")], [numbers[k] for k in ("Xref", "Yref", "Zref")])
    solved = {}
    for block in re.split(r"Surface #\s*\d+", text)[1:]:
        title = block.splitlines()[0].strip()
        strips = []
        for strip in re.split(r"Strip #\s*\d+", block)[1:]:
            values = {k.strip(): float(v) for k, v in re.findall(
                r"(Xle|Yle|Zle|Ave. Chord|Incidence|Strip Width|Strip Area|Strip Dihed\.)\s*=\s*([-+.\dE]+)", strip)}
            rows = [line.split() for line in strip.splitlines()]
            values["elements"] = np.array([[float(v) for v in r] for r in rows if len(r) == 7 and r[0].isdigit()])
            strips.append(values)
        solved.setdefault(title.removesuffix("(YDUP)").strip(), []).extend(strips)
    for name in sorted(set(solved) ^ set(halves)):
        table.add("AVL", name, "surface present in both", float(name in halves), float(name in solved), "moment")
    for name in set(solved) & set(halves):
        checks, area, square, want_segments, lines, turns = {}, 0., 0., [], [], []
        for le, te, foils in halves[name]:
            for i in range(len(le) - 1):
                axis, up = frame(le[i], le[i + 1])
                if len(halves[name]) == 2 and le[-1, 1] < 0:
                    up = -up
                lines.append((le[i], le[i + 1], te[i], te[i + 1], foils[i], foils[i + 1], axis, up))
                want_segments.append((np.linalg.norm((le[i + 1] - le[i])[1:]), *(np.linalg.norm(te[k] - le[k]) for k in (i, i + 1))))
        for strip in solved[name]:
            p = np.array([strip["Xle"], strip["Yle"], strip["Zle"]])
            best = []
            for line in lines:
                length = np.linalg.norm((line[1] - line[0])[1:])
                f = np.clip((p - line[0]) @ line[6] / length, 0, 1)
                best.append((np.linalg.norm((line[0] + f * (line[1] - line[0]) - p)[1:]), f, line))
            _, f, (a0, a1, b0, b1, foil0, foil1, axis, up) = min(best, key=lambda b: b[0])
            a, b = a0 + f * (a1 - a0), b0 + f * (b1 - b0)
            chord = b - a - ((b - a) @ axis) * axis
            want = incidence(b - a, a1 - a0) * (np.sign(a1[1]) if len(halves[name]) == 2 else 1)
            turns.append((strip["Strip Area"], strip["Incidence"] - want))
            c0, c1 = np.linalg.norm(b0 - a0), np.linalg.norm(b1 - a1)
            w = f * c1 / ((1 - f) * c0 + f * c1)
            camber = split(blend(foil0, foil1, w))[1]
            e = strip["elements"]
            shape = np.r_[0, np.cumsum(e[:, 5] * e[:, 4])] / e[:, 4].sum()
            x = np.r_[0, np.cumsum(e[:, 4])] / e[:, 4].sum()
            shape = shape - x * shape[-1]
            off = shape - np.interp(x, np.r_[0, GRID, 1], np.r_[0, camber, 0])
            for key, pair in {"LE x": (a[0], p[0]), "LE y": (a[1], p[1]), "LE z": (a[2], p[2]),
                              "chord": (np.linalg.norm(b - a), strip["Ave. Chord"]), "incidence, worst": (want, strip["Incidence"]),
                              "dihedral": (np.degrees(np.arctan2(up[1] * -1, up[2])), strip["Strip Dihed."]),
                              "camber line, largest error": (0., off[np.abs(off).argmax()])}.items():
                checks.setdefault(key, []).append(pair)
            area += strip["Strip Area"]
            square += strip["Strip Area"] * strip["Ave. Chord"]
        weight, over = np.array(turns).T
        table.add("AVL", name, "incidence error, mean over the surface", 0., weight @ over / weight.sum(), "mean_angle")
        for key, pairs in checks.items():
            table.worst("AVL", name, key, pairs, "angle" if key.startswith(("inc", "dih")) else "camber" if "camber" in key else "position")
        for key, want, got in zip(("area", "mean aerodynamic chord"), integrals(want_segments), (area, square / area)):
            table.add("AVL", name, key, want, got, "size")
    table.add("AVL", "all", "Mach", 0., numbers["Mach"], "moment")


def read_body(table, folder, data, wanted):
    """The round body AVL was given, against circles of the same area as the source stations."""
    files = list(folder.glob("airplane.avl.fuse*"))
    table.add("AVL", "body", "body present", float(wanted), float(len(files)), "moment")
    if not (wanted and files):
        return
    points = np.array([[float(v) for v in line.split()] for line in files[0].read_text().splitlines()[1:]])
    stations = np.array([[s["x_m"], s["z_m"], np.sqrt(s["width_m"] * s["height_m"]) / 2] for s in data["body"]["stations"]])
    n = len(stations)
    top, bottom = points[:n][::-1], np.vstack([points[n - 1], points[n:]])
    for key, want, got in (("x", stations[:, 0], top[:, 0]), ("centre height", stations[:, 1], (top[:, 1] + bottom[:, 1]) / 2),
                           ("radius", stations[:, 2], (top[:, 1] - bottom[:, 1]) / 2)):
        table.worst("AVL", "body", f"{key} of the stations", list(zip(want, got)), "position")


def compare(source, configuration, flow5=None, avl=None, claf="written", body=False, leave_out=()):
    """body: the AVL deck should hold the body. leave_out: surfaces that were left out on purpose."""
    source = Path(source)
    data = json.loads(source.read_text())
    setup, = [c for c in data["configurations"] if c["name"] == configuration]
    data["reference"]["moment_point_m"] = setup.get("moment_point_m", data["reference"]["moment_point_m"])
    setup["surfaces"] = [name for name in setup["surfaces"] if name not in leave_out]
    halves = expected(data, configuration, source.parent)
    table = Table(data["reference"]["chord_m"])
    if flow5:
        pivots = {s["name"]: s.get("incidence_pivot_m") for s in data["surfaces"]}
        settings = {k: (v, pivots[k]) for k, v in (setup.get("incidence_deg") or {}).items() if v}
        read_flow5(table, expected(data, configuration, source.parent, turned=False), Path(flow5), data, settings)
    if avl:
        read_avl(table, halves, Path(avl), data)
        read_claf(table, halves, Path(avl), claf)
        read_body(table, Path(avl), data, body)
    return pd.DataFrame(table.rows)


def check(source, configuration, **where):
    table = compare(source, configuration, **where)
    bad = table[~table.ok]
    if len(bad) or table.empty:
        raise GeometryMismatch(f"{configuration}: {len(bad)} of {len(table)} checks failed\n" + bad.to_string(index=False))
    return table


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source")
    parser.add_argument("configuration")
    parser.add_argument("--flow5")
    parser.add_argument("--avl")
    parser.add_argument("--claf", default="written", help='"written", "one" or "one on SURFACE", as the deck should have it')
    parser.add_argument("--body", action="store_true", help="the AVL deck should hold the body")
    parser.add_argument("--leave-out", nargs="*", default=(), help="surfaces left out on purpose")
    args = parser.parse_args()
    print(check(args.source, args.configuration, flow5=args.flow5, avl=args.avl, claf=args.claf, body=args.body,
                leave_out=args.leave_out).to_string(index=False))
