"""Shared frozen B19 geometry and wind-axis reductions for P04/P06."""

from dataclasses import dataclass, replace
import hashlib
import json
from pathlib import Path

import aerosandbox as asb
import numpy as np

from planeopt.mvp_candidate import read_candidate
from planeopt.wingbuilder import study_to_geometry

B19_SHA = "beebb555e44a272a3266bcb33aaa7a2f5f381c6ee3502d46c06f886f9da2c267"
SPEED = 9.6494354162
RHO = 1.1828451563
NU = 1.53308814e-5
MASS = 0.9192
CONTROL_KEY = "control"
B19_KEY = "b19-bare"
ALPHA_POLAR = np.arange(-22.0, 32.25, 0.25)


@dataclass
class Geometry:
    name: str
    le: np.ndarray
    te: np.ndarray
    chord: np.ndarray
    twist: np.ndarray
    profiles: np.ndarray
    area: float
    mac: float
    b_ref: float
    source_sha: str
    centre_y: float | None = None
    control: tuple[float, float] | None = None
    hinge: tuple[float, float] | None = None
    raw_qc: np.ndarray | None = None

    @property
    def qc(self):
        return self.le + 0.25 * (self.te - self.le)

    @property
    def span(self):
        return 2 * self.le[-1, 1]

    @property
    def planform(self):
        return 2 * np.trapezoid(self.chord, x=self.le[:, 1])

    def sample(self, stations):
        y = self.le[:, 1]

        def interp(columns):
            shape = columns.shape[1:]
            flat = columns.reshape(len(y), -1)
            values = np.column_stack([np.interp(stations, y, col) for col in flat.T])
            return values.reshape(len(stations), *shape)

        return interp(self.le), interp(self.te), interp(self.profiles)


def control_geometry():
    profile = asb.Airfoil("naca0012").repanel(n_points_per_side=101).coordinates
    le = np.array([[0.0, 0.0, 0.0], [0.0, 0.5, 0.0]])
    te = le + [0.25, 0, 0]
    return Geometry(CONTROL_KEY, le, te, np.full(2, 0.25), np.zeros(2),
                    np.stack([profile, profile]), 0.25, 0.25, 1.0,
                    hashlib.sha256(profile.tobytes()).hexdigest(), raw_qc=le + [0.0625, 0, 0])


def b19_geometry(bundle: Path, *, finned=False):
    sections_path = bundle / "sections.json"
    sha = hashlib.sha256(sections_path.read_bytes()).hexdigest()
    if sha != B19_SHA:
        raise ValueError(f"B19 frozen sections required, got {sha}")
    candidate = read_candidate(bundle)
    plane = candidate.airplane if finned else candidate.bare_airplane
    wing = plane.wings[0]
    manifest = json.loads((bundle / "candidate.json").read_text())
    sections = json.loads(sections_path.read_bytes())
    rows = sections[manifest["wing_key"]]
    if finned:
        rows = rows + sections[manifest["tip_fin"]["sections_key"]][1:]
    raw_qc = np.array([
        study_to_geometry(np.asarray(row["le_mm"]) + 0.25 * row["chord_mm"] * np.asarray(row["chord_axis"]))
        for _, row in rows
    ]) + manifest["datum_offset_xyz_m"]
    le = np.array([s.xyz_le for s in wing.xsecs])
    te = np.array([wing._compute_xyz_of_WingXSec(i, 1, 0) for i in range(len(wing.xsecs))])
    centre_index = [s for s, _ in rows].index(manifest["centre_section"]["outer_station_mm"])
    elevon = manifest["elevons"]["elevon_right"]
    start, end = [[s for s, _ in rows].index(s) for s in elevon["guide_interval_mm"]]
    hinges = []
    for index, label in ((start, "hinge_start_mm"), (end, "hinge_end_mm")):
        station = rows[index][1]
        chordwise_distance = (np.asarray(elevon[label]) - station["le_mm"]) @ station["chord_axis"]
        hinges.append(float(chordwise_distance / station["chord_mm"]))
    # WingBuilder's samples have matched top and bottom profile point order.
    return Geometry(
        "b19-full" if finned else B19_KEY, le, te, np.array([s.chord for s in wing.xsecs]),
        np.array([s.twist for s in wing.xsecs]), np.array([s.airfoil.coordinates for s in wing.xsecs]),
        float(plane.s_ref), float(plane.c_ref), float(plane.b_ref), sha,
        float(le[centre_index, 1]), (float(le[start, 1]), float(le[end, 1])),
        tuple(hinges), raw_qc,
    )


def isolate_centre(geometry, restore):
    """Keep the outer half-wing fixed and change one central geometric feature at a time."""
    le, te = geometry.le.copy(), geometry.te.copy()
    y = le[:, 1]
    joint = int(np.searchsorted(y, geometry.centre_y))
    inside = slice(0, joint)
    chord = geometry.chord.copy()
    twist = geometry.twist.copy()
    profiles = geometry.profiles.copy()
    if restore == "continuation":
        le[inside, 0] = le[joint, 0]
        chord[inside] = chord[joint]
    if restore in {"continuation", "planform", "profiles"}:
        twist[inside] = twist[joint]
        angle = np.deg2rad(twist[inside])
        te[inside] = le[inside] + chord[inside, None] * np.column_stack([
            np.cos(angle), np.zeros(joint), -np.sin(angle)
        ])
    if restore in {"continuation", "planform"}:
        profiles[inside] = profiles[joint]
    area = 2 * np.trapezoid(chord, x=y)
    mac = 2 * np.trapezoid(chord**2, x=y) / area
    return replace(geometry, name=f"b19-centre-{restore}", le=le, te=te, chord=chord,
                   twist=twist, profiles=profiles, area=area, mac=mac)


def span_nodes(geometry, half_panels):
    """Even projected strips by region, with exact physical joint/hinge nodes."""
    span = geometry.span / 2
    stops = [0.0, span]
    if geometry.centre_y is not None:
        stops += [geometry.centre_y, *geometry.control]
    stops = np.asarray(sorted(set(stops)))
    lengths = np.diff(stops)
    if half_panels < len(lengths):
        raise ValueError("Need at least one panel in each physical span region")
    n = np.maximum(1, np.round(half_panels * lengths / span).astype(int))
    while n.sum() != half_panels:
        correction = half_panels * lengths / span - n
        if n.sum() < half_panels:
            n[np.argmax(correction)] += 1
        else:
            correction[n <= 1] = np.inf
            n[np.argmin(correction)] -= 1
    nodes = [np.linspace(a, b, count + 1)[:-1]
             for a, b, count in zip(stops[:-1], stops[1:], n, strict=True)]
    return np.concatenate([*nodes, [span]])


def mirror(values):
    points = values[:0:-1].copy()
    points[:, 1] *= -1
    return np.concatenate((points, values))


def panel_overlap(edges, values, low, high):
    edges = np.sort(np.asarray(edges), axis=1)
    widths = np.diff(edges, axis=1).ravel()
    if np.any(widths <= 0):
        raise ValueError("Nonpositive strip width")
    overlap = np.maximum(0, np.minimum(edges[:, 1], high) - np.maximum(edges[:, 0], low))
    return float((overlap / widths) @ values)


def wind_vectors(alpha):
    theta = np.deg2rad(alpha)
    return np.array([np.cos(theta), 0.0, np.sin(theta)]), np.array([-np.sin(theta), 0.0, np.cos(theta)])


def force_metrics(edges, lift_n, native_lift_n):
    edges = np.asarray(edges)
    lift_n = np.asarray(lift_n)
    total = float(lift_n.sum())
    outer = np.abs(edges).max()
    symmetry_edges = np.linspace(0.0, outer, 26)
    symmetry = max(abs(panel_overlap(edges, lift_n, a, b) -
                       panel_overlap(edges, lift_n, -b, -a))
                   for a, b in zip(symmetry_edges[:-1], symmetry_edges[1:], strict=True))
    result = dict(lift_n=native_lift_n, strip_lift_n=total, closure_n=total-native_lift_n,
                  mirror_error_n=symmetry)
    for width in (50, 150):
        center = panel_overlap(edges, lift_n, -width / 1000, width / 1000)
        result[f"center_{width}_n"] = center
        result[f"center_{width}_share"] = center / total if abs(total) >= 0.05 else None
    return result


def polar(profile, re, alpha=ALPHA_POLAR, flap=0.0, hinge=0.64):
    af = asb.Airfoil("section", coordinates=profile)
    flaps = [] if flap == 0 else [asb.ControlSurface("elevon", symmetric=True,
                                                    hinge_point=hinge, deflection=flap)]
    return af.get_aero_from_neuralfoil(alpha=alpha, Re=re, mach=0.0,
                                     model_size="large", control_surfaces=flaps)


def flap_at(geometry, y, command):
    if geometry.control is None or not geometry.control[0] <= abs(y) <= geometry.control[1]:
        return 0.0, 0.64
    hinge = np.interp(abs(y), geometry.control, geometry.hinge)
    return command, float(hinge)


def json_ready(value):
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(f"Cannot serialize {type(value)}")
