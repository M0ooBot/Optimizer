"""Check what the lifting line solved against the source geometry. Raises GeometryMismatch on any miss.

Reads the four corners of every solved panel, the section contours, the reference values and the flow state, as saved by
model.record(). The expected shape comes from tailed-tunnel/solve/readback.py, which works it out from the JSON for the
earlier study. Nothing here uses model.py's loader.
"""
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd

TAILED = Path(__file__).resolve().parents[1] / "tailed-tunnel"
_spec = importlib.util.spec_from_file_location("tailed_readback", TAILED / "solve/readback.py")
shape = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(shape)
GeometryMismatch = shape.GeometryMismatch
SLIDE_LIMIT = .005
# of the reference chord. build_wing turns each section in the plane square to the span, so a chord line that also leans
# along the span loses that part. Turning a V-tail about a level pivot needs it. The trailing edge then slides along the
# span with the right incidence, chord and height. The earlier read-back did not look at this.

# What a turned V-tail may miss by and still be run, as an approximation that is reported apart from the rest.
# (limit, True if it is a fraction of the reference chord)
APPROXIMATE = {"TE slide along the span": (.12, True), "TE x": (.01, True), "TE offset normal to the surface": (.001, True),
               "incidence error, mean over the surface": (.1, False)}


def volume(stations):
    x, w, h = np.array([[s["x_m"], s["width_m"], s["height_m"]] for s in stations]).T
    a = np.pi / 4 * w * h
    return np.sum(np.diff(x) * (a[1:] + a[:-1] + np.sqrt(a[1:] * a[:-1])) / 3)


def compare(source, configuration, solved, loads, mach):
    source = Path(source)
    data = json.loads(source.read_text())
    setup, = [c for c in data["configurations"] if c["name"] == configuration]
    ref, flow = data["reference"], data["flow"]
    ref["moment_point_m"] = setup.get("moment_point_m", ref["moment_point_m"])
    setup["surfaces"] = [n for n in setup["surfaces"] if n != "fin"]
    table = shape.Table(ref["chord_m"])
    code = "lifting line"
    halves = {f"{name} {'starboard' if k == 0 else 'port'}": h for name, sides in shape.expected(data, configuration, source.parent).items()
              for k, h in enumerate(sides)}
    front, back = solved["front"], solved["back"]
    middle = (front.mean(1) + back.mean(1)) / 2
    # A panel belongs to the half whose own middle line, on the same side, is nearest.
    owner = []
    for m, side in zip(middle, np.sign(front.mean(1)[:, 1])):
        gaps = {}
        for name, (le, te, _) in halves.items():
            if side == np.sign(le[-1, 1]):
                line = (le + te) / 2
                d = np.diff(line, axis=0)
                f = np.clip(np.einsum("ij,ij->i", m - line[:-1], d) / np.einsum("ij,ij->i", d, d), 0, 1)
                gaps[name] = np.linalg.norm(line[:-1] + f[:, None] * d - m, axis=1).min()
        owner.append(min(gaps, key=gaps.get))
    owner = np.array(owner)
    for name, (le, te, foils) in halves.items():
        mine = np.flatnonzero(owner == name)
        table.add(code, name, "surface present", 1., float(len(mine) > 0), "moment")
        if not len(mine):
            continue
        axes = [shape.frame(a, b)[0] for a, b in zip(le, le[1:])]
        length = np.array([(b - a) @ d for a, b, d in zip(le, le[1:], axes)])
        start = np.r_[0, np.cumsum(length)]
        checks, spans, turns, area = {}, [], [], 0.
        for k in mine:
            # The segment is found from the middle of the leading edge, the corners from their own place along it.
            m = front[k].mean(0)
            i = min(range(len(length)), key=lambda i: np.linalg.norm(m - le[i] - np.clip((m - le[i]) @ axes[i] / length[i], 0, 1) * (le[i + 1] - le[i])))
            place = [(p - le[i]) @ axes[i] / length[i] for p in front[k]]
            spans.append(sorted(start[i] + np.array(place) * length[i]))
            corners = []
            for f, p, q in zip(place, front[k], back[k]):
                a, b = le[i] + f * (le[i + 1] - le[i]), te[i] + f * (te[i + 1] - te[i])
                corners.append((a, b))
                for n, axis in enumerate("xyz"):
                    checks.setdefault(f"LE {axis}", []).append((a[n], p[n]))
                slide = (q - b) @ axes[i]
                up = shape.frame(le[i], le[i + 1])[1]
                checks.setdefault("TE x", []).append((b[0], q[0]))
                checks.setdefault("TE offset normal to the surface", []).append((0., (q - b) @ up))
                checks.setdefault("TE slide along the span", []).append((0., slide))
            f = np.mean(place)
            a, b = np.mean([c[0] for c in corners], 0), np.mean([c[1] for c in corners], 0)
            chord = np.linalg.norm(b - a)
            side = np.sign(le[-1, 1])
            want = shape.incidence(b - a, le[i + 1] - le[i]) * side
            got = shape.incidence(back[k].mean(0) - front[k].mean(0), (front[k][1] - front[k][0]) * np.sign((front[k][1] - front[k][0]) @ axes[i])) * side
            size = np.linalg.norm(np.cross(front[k][1] - back[k][0], front[k][0] - back[k][1])) / 2
            area += size
            turns.append((size, got - want))
            checks.setdefault("incidence, worst", []).append((want, got))
            checks.setdefault("chord", []).append((chord, np.linalg.norm(back[k].mean(0) - front[k].mean(0))))
            c0, c1 = (np.linalg.norm(te[j] - le[j]) for j in (i, i + 1))
            line = shape.blend(foils[i], foils[i + 1], f * c1 / ((1 - f) * c0 + f * c1))
            for label, points in (("", solved["contours"][solved["foil"][k]]), ("NeuralFoil's fit, ", solved["fits"][solved["foil"][k]])):
                points = points[~np.isnan(points[:, 0])]
                end, nose = (points[0] + points[-1]) / 2, points[np.argmin(points[:, 0])]
                x = (end - nose) / np.linalg.norm(end - nose)
                points = (points - nose) @ np.array([x, [-x[1], x[0]]]).T / np.linalg.norm(end - nose)
                (thick, bend), (want_thick, want_bend) = shape.split(points), shape.split(line)
                off = np.abs(np.r_[thick - want_thick, bend - want_bend]).max()
                j = np.abs(want_bend).argmax()
                checks.setdefault(label + "contour, largest error", []).append((0., off))
                checks.setdefault(label + "thickness ratio", []).append((want_thick.max(), thick.max()))
                checks.setdefault(label + "camber ratio", []).append((want_bend[j], bend[j]))
        for key, pairs in checks.items():
            table.worst(code, name, key, pairs, "angle" if "incidence" in key else "contour" if "contour" in key or "ratio" in key else "position")
            if key.startswith("TE slide"):
                row = table.rows[-1]
                row["tolerance"] = SLIDE_LIMIT * ref["chord_m"]
                row["ok"] = bool(abs(row["difference"]) <= row["tolerance"])
        spans = np.array(sorted(spans))
        table.add(code, name, "span starts at", 0., spans[0, 0], "position")
        table.add(code, name, "span ends at", start[-1], spans[-1, 1], "position")
        table.add(code, name, "largest gap or overlap between panels", 0., np.abs(np.r_[0, spans[1:, 0] - spans[:-1, 1]]).max(), "position")
        chords = np.linalg.norm(te - le, axis=1)
        table.add(code, name, "area", *(lambda w: (w, area))(shape.integrals(list(zip(length, chords, chords[1:])))[0]), "size")
        weight, over = np.array(turns).T
        table.add(code, name, "incidence error, mean over the surface", 0., weight @ over / weight.sum(), "mean_angle")
    shape.references(table, code, ref, solved["reference"], solved["moment_point"])
    table.add(code, "all", "speed over kinematic viscosity", flow["speed_m_s"] / flow["kinematic_viscosity_m2_s"], solved["speed"] / solved["viscosity"], "size")
    table.add(code, "all", "Mach number", mach, solved["mach"], "contour" if mach else "moment")
    table.add(code, "all", "incidence of the stream", loads["body_alpha_deg"], solved["alpha"], "moment")
    table.add(code, "all", "sideslip", 0., solved["beta"], "moment")
    table.add(code, "all", "largest control deflection", 0., np.abs(solved["deflections"]).max(), "moment")
    table.add(code, "all", "bodies given to the solver itself", 0., float(solved["bodies"]), "moment")
    # Strips a micron wide, narrower than the sections' own rounding, can end up pointing backwards. NeuralFoil then returns nan.
    table.add(code, "all", "strips that face away from the stream", 0., float(solved["facing"] <= 0), "moment")
    table.add(code, "all", "loads that are not finite", 0., float(not np.isfinite([loads["CL"], loads["Cm_surfaces"]]).all()), "moment")
    if np.isfinite(loads["Cm_body"]):
        term = 2 * .9 * volume(data["body"]["stations"]) / (ref["area_m2"] * ref["chord_m"]) if setup["body"] else 0.
        table.add(code, "body", "Munk moment coefficient", term * np.radians(solved["alpha"]), loads["Cm_body"], "moment")
    return pd.DataFrame(table.rows)


def check(source, configuration, solved, loads, mach, approximate=False):
    """approximate lets a turned V-tail through within APPROXIMATE. Its misses stay marked as failed in the table."""
    table = compare(source, configuration, solved, loads, mach)
    bad = table[~table.ok]
    if approximate:
        chord = json.loads(Path(source).read_text())["reference"]["chord_m"]
        limits = [APPROXIMATE.get(q, (0., 1))[0] * (chord if APPROXIMATE.get(q, (0., 1))[1] else 1) for q in bad.quantity]
        bad = bad[bad.surface.str.startswith("vtail") & (bad.difference.abs() > limits) | ~bad.surface.str.startswith("vtail")]
    if len(bad) or table.empty:
        raise GeometryMismatch(f"{configuration}: {len(bad)} of {len(table)} checks failed\n" + bad.to_string(index=False))
    return table
