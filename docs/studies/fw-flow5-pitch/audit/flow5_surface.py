"""Rebuild the surface flow5 v7.58 makes from a written deck, following its source.

Rules, all in flow5-lib/objects3d/planeobjects/wing unless stated:
- wingxfl.cpp createSurfaces: a panel starts flat with leading edges at xOffset, turns about x by
  its own Dihedral, and is moved in y and z only to start where the last panel ended. The normal at
  a junction is the normalised mean of its two panel normals.
- surface.cpp setTwist(true): leading and trailing edge turn about the quarter-chord point, about
  the axis normal to the junction normal and x. The x of the quarter-chord line does not change.
- surface.cpp getSideNode, makeSideNodeTask: a contour point is LE (1-x) + TE x + chord y N with the
  untwisted *panel* normal N, then stretched and turned about the chord into the junction plane.
  The two trailing-edge points are merged at their middle.
- foil.cpp upperYRel, lowerYRel: straight interpolation between the points of the .dat file, with x
  measured from that side's first (nose) point. globals/objects2d_globals.cpp readFoilFile keeps the
  coordinates (as 32-bit floats). It does not rotate or rescale them.
"""
from dataclasses import dataclass
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np


@dataclass
class Station:
    le: np.ndarray
    te: np.ndarray
    span_axis: np.ndarray   # untwisted, in the y-z plane
    points: np.ndarray      # (side, x sample, 3), sides upper, lower


def turn(v, axis, angle):
    axis = axis / np.linalg.norm(axis)
    c, s = np.cos(angle), np.sin(angle)
    return v * c + np.cross(axis, v) * s + np.outer(v @ axis, axis).reshape(v.shape) * (1 - c)


def cosine(n):
    return .5 * (1 - np.cos(np.pi * np.arange(n + 1) / n))


def side(contour, x):
    """Upper and lower points at relative x, as upperYRel and lowerYRel return them."""
    nose = int(np.argmax(np.diff(contour[:, 0]) > 0))
    out = []
    for half in (contour[nose::-1], contour[nose:]):
        s = half[0, 0] + x * (half[-1, 0] - half[0, 0])
        out.append(np.column_stack([s, np.interp(s, half[:, 0], half[:, 1])]))
    return out


def read_deck(folder):
    folder = Path(folder)
    root = ET.parse(folder / "plane.xml").getroot()
    start = np.array([float(v) for v in root.find(".//Position").text.split(",")])
    get = lambda row, tag: float(row.find(tag).text)
    rows = [dict(y=get(r, "y_position"), chord=get(r, "Chord"), offset=get(r, "xOffset"),
                 dihedral=np.radians(get(r, "Dihedral")), twist=np.radians(get(r, "Twist")),
                 strips=int(get(r, "y_number_of_panels")),
                 foil=np.loadtxt(folder / "foils" / f"{r.find('Right_Side_FoilName').text}.dat",
                                 skiprows=1).astype(np.float32).astype(float))
            for r in root.findall(".//Section")]
    return start, rows


def build(folder, x, merge=True):
    """One (inner, outer) pair of Station per panel of the starboard wing.

    merge=False keeps the trailing-edge gap that flow5 closes over its last chordwise panel.
    """
    start, rows = read_deck(folder)
    normals = [np.array([0, -np.sin(r["dihedral"]), np.cos(r["dihedral"])]) for r in rows[:-1]]
    joints = [np.array([0., 0, 1])]
    joints += [(a + b) / np.linalg.norm(a + b) for a, b in zip(normals, normals[1:])] + [normals[-1]]
    panels, previous = [], None
    for k, normal in enumerate(normals):
        ends = []
        for j in (k, k + 1):
            r, d = rows[j], rows[k]["dihedral"]
            along = r["y"] - rows[k]["y"]
            base = np.array([0, rows[k]["y"] + along * np.cos(d), along * np.sin(d)])
            quarter = base + [r["offset"] + .25 * r["chord"], 0, 0]
            axis = np.array([0, joints[j][2], -joints[j][1]])
            chord = turn(np.array([r["chord"], 0, 0]), axis, r["twist"])
            le, te = quarter - .25 * chord, quarter + .75 * chord
            tilted = turn(joints[j], axis, r["twist"])
            unit = chord / r["chord"]
            swing = np.arcsin(-np.cross(normal, tilted) @ unit)
            points = []
            for foil in side(r["foil"], x):
                p = le * (1 - foil[:, :1]) + te * foil[:, :1] + normal * foil[:, 1:] * r["chord"]
                spine = le * (1 - x[:, None]) + te * x[:, None]
                p[:, 1:] = spine[:, 1:] + (p[:, 1:] - spine[:, 1:]) / np.cos(swing)
                points.append(le + turn(p - le, -unit, swing))
            points = np.array(points)
            if merge:
                points[:, x == 1] = points[:, x == 1].mean(0)
            ends.append(Station(le, te, axis, points))
        if previous is not None:
            shift = (previous.le - ends[0].le) * [0, 1, 1]
            for e in ends:
                e.le, e.te, e.points = e.le + shift, e.te + shift, e.points + shift
        previous = ends[1]
        panels.append((ends[0], ends[1], rows[k]["strips"]))
    for inner, outer, _ in panels:
        for e in (inner, outer):
            e.le, e.te, e.points = e.le + start, e.te + start, e.points + start
    return panels


def trailing_midpoints(panels):
    return np.array([inner.points[0, -1] * (1 - t) + outer.points[0, -1] * t
                     for inner, outer, n in panels for t in (np.arange(n) + .5) / n])
