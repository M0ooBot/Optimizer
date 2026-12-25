"""Turn source/geometry.json into the one aerosandbox.Airplane that both solvers are given.

Axes: x aft, y starboard, z up, metres. Twist and incidence are positive nose up.
"""
import json
from dataclasses import dataclass
from pathlib import Path

import aerosandbox as asb
import numpy as np

SOURCE = Path(__file__).resolve().parents[1] / "source" / "geometry.json"


@dataclass(frozen=True)
class State:
    speed_m_s: float
    density_kg_m3: float
    kinematic_viscosity_m2_s: float
    moment_point_m: tuple


def airfoil(name, folder):
    """A contour file beside the JSON, or a name AeroSandbox knows (never a silent flat plate)."""
    foil = asb.Airfoil(Path(name).stem, coordinates=folder / name) if name.endswith(".dat") else asb.Airfoil(name)
    if foil.coordinates is None:
        raise ValueError(f"no contour for airfoil {name!r}")
    return foil


def turn(point, pivot, degrees):
    """Rotate about a spanwise axis through the pivot, nose up positive."""
    a = np.radians(degrees)
    x, y, z = np.subtract(point, pivot)
    return np.add(pivot, [x * np.cos(a) + z * np.sin(a), y, -x * np.sin(a) + z * np.cos(a)])


def surface(entry, incidence, folder, deflection=0.):
    sections = entry["sections"]
    le = np.array([s["le_m"] for s in sections], dtype=float)
    pivot = entry.get("incidence_pivot_m")
    if incidence and pivot is None:
        raise ValueError(f"{entry['name']} has an incidence but no pivot")
    step = np.diff(le[:, 1:], axis=0)
    step /= np.linalg.norm(step, axis=1)[:, None]
    xsecs = []
    for i, s in enumerate(sections):
        # Twist is measured square to the span line, in the plane of the panels beside the section. At a bend the
        # chord line lies in both neighbours' planes, so a dihedral surface can be turned as a rigid body.
        after, before = step[min(i, len(step) - 1)], step[max(i - 1, 0)]
        if i == 0 and entry["symmetric"] and le[0, 1] == 0:
            before = after * [1, -1]
        dy, dz = (after + before) / ((after + before) @ after)
        t = np.radians(s["twist_deg"])
        chord = s["chord_m"] * np.array([np.cos(t), np.sin(t) * dz, -np.sin(t) * dy])
        nose, tail = le[i], le[i] + chord
        if incidence:
            nose, tail = turn(nose, pivot, incidence), turn(tail, pivot, incidence)
        twist = s["twist_deg"]
        if incidence:  # the angle between the x axis and the plane of the turned chord line and leading edge
            k = min(i, len(le) - 2)
            n = np.cross(tail - nose, turn(le[k + 1], pivot, incidence) - turn(le[k], pivot, incidence))
            twist = np.degrees(np.arcsin(n[0] / np.linalg.norm(n)))
        xsecs.append(asb.WingXSec(xyz_le=nose, chord=s["chord_m"], twist=twist, airfoil=airfoil(s["airfoil"], folder)))
    if deflection:
        control = entry["control"]
        inner, outer = control["span_fractions"]
        length = np.r_[0, np.cumsum(np.linalg.norm(np.diff(le[:, 1:], axis=0), axis=1))]
        fraction = length / length[-1]
        for i in range(len(xsecs) - 1):
            if fraction[i] >= inner - 1e-6 and fraction[i + 1] <= outer + 1e-6:
                xsecs[i].control_surfaces = [asb.ControlSurface(
                    name=entry["name"], hinge_point=control["hinge_fraction"], deflection=deflection)]
        if not any(x.control_surfaces for x in xsecs):
            raise ValueError(f"{entry['name']} needs sections at its control's ends")
    wing = asb.Wing(name=entry["name"], symmetric=entry["symmetric"], xsecs=xsecs)
    if incidence:
        # Sections square to the span line cannot follow a swept V-tail that turns about a level pivot. flow5 can turn a
        # finished surface, so it is also given the surface before the turn. AVL uses the turned sections above.
        level = surface(entry, 0., folder, deflection)
        wing.analysis_specific_options["rigid turn"] = dict(wing=level, degrees=incidence, pivot=tuple(pivot))
    return wing


def load(configuration, path=SOURCE, incidence=None, deflections=None, body=True):
    """The aircraft and flow state of one configuration. incidence and deflections override by surface name.

    body=False leaves the body out, for flow5.
    """
    path = Path(path)
    data = json.loads(path.read_text())
    setup, = [c for c in data["configurations"] if c["name"] == configuration]
    angles = {**(setup.get("incidence_deg") or {}), **(incidence or {})}
    by_name = {s["name"]: s for s in data["surfaces"]}
    wings = [surface(by_name[n], angles.get(n) or 0., path.parent, (deflections or {}).get(n, 0.)) for n in setup["surfaces"]]
    fuselages = []
    if setup["body"] and body:
        fuselages = [asb.Fuselage(name="body", xsecs=[
            asb.FuselageXSec(xyz_c=[s["x_m"], 0, s["z_m"]], width=s["width_m"], height=s["height_m"])
            for s in data["body"]["stations"]])]
    ref, flow = data["reference"], data["flow"]
    moment_point = setup.get("moment_point_m", ref["moment_point_m"])
    plane = asb.Airplane(name=configuration, wings=wings, fuselages=fuselages, xyz_ref=moment_point,
                         s_ref=ref["area_m2"], c_ref=ref["chord_m"], b_ref=ref["span_m"])
    return plane, State(flow["speed_m_s"], flow["density_kg_m3"], flow["kinematic_viscosity_m2_s"], tuple(moment_point))
