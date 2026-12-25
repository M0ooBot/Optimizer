"""Write, solve and read an aerosandbox.Airplane in flow5 v7.58, for any number of lifting surfaces.

    folder = solve(NEW_DIR, airplane, state, alphas, Mesh(chord=16))
    points = loads(NEW_DIR)

How surfaces map to flow5 wings
    symmetric, root on y = 0        one two-sided wing, joined and mitred at the centre
    symmetric, root off the centre  two one-sided wings, "name" and "name (port)", closed at both ends
    not symmetric                   one one-sided wing, closed at both ends, any direction in the y-z plane
flow5 builds one-sided wings from the centre to port with the section's upper side up, so a starboard, upright
or hanging surface is listed from its far end back to its first section and tilted with Rx. That keeps the
AeroSandbox upper side. A two-sided surface with a "rigid turn" option (see aircraft.py) is built level and turned with
Ry. One-sided ones cannot be, because flow5 turns those about z with Ry, so they get the turned sections.

flow5 twists about the quarter chord along the mitred normal of a station. station_frame() undoes both, so the
leading edge lands on the AeroSandbox point and the twist holds in the plane of the adjoining panels. flow5 also lays
the section's ordinates off square to the untwisted surface, not to the chord line. shear() cancels that.

A deflected AeroSandbox control is cut into the contours, with a short blend at each end of the control.
Surfaces must not cross each other. flow5 accepts that and returns nonsense, which solve() refuses.
Bodies are not written, see README.md.
"""
import json
import os
import shutil
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from pathlib import Path

import aerosandbox as asb
import numpy as np
import pandas as pd

TOOL = Path(os.environ.get("FLOW5_TOOL", "flow5-7.58"))                # output of fw-flow5-pitch/flow5/build.sh
WORKER = Path(os.environ.get("FLOW5_WORKER", "tailed_worker"))         # output of worker/build.sh
SHORTEST = 1e-4  # flow5 silently drops spans shorter than this


@dataclass(frozen=True)
class Mesh:
    span: int | dict = 40        # strips from root to tip, for every surface or by surface name
    chord: int | dict = 16       # panels from nose to tail on each side
    chord_spacing: str = "COSINE"
    span_spacing: str = "UNIFORM"
    wake_chords: float = 30.     # wake length over the reference chord
    wake_panels: int = 5
    method: str = "TRIUNIFORM"
    thin: bool = False
    tip_strips: int = 1
    threads: int = 4
    core_radius_m: float = 1e-6  # flow5's default

    def of(self, field, name):
        value = getattr(self, field)
        return value[name] if isinstance(value, dict) else value


def bake_controls(wing, blend=.01):
    """Cut deflected controls into the contours. A control's ends become two stations, blend x half-span apart."""
    xs = wing.xsecs
    state = [tuple((c.hinge_point, c.deflection) for c in x.control_surfaces if c.deflection) for x in xs[:-1]]
    if not any(state):
        return [(x.xyz_le, x.chord, x.twist, x.airfoil) for x in xs]

    def flapped(foil, controls):
        for hinge, deflection in controls:
            foil = foil.add_control_surface(deflection, hinge, modify_polars=False)
        return foil

    gap = .5 * blend * sum(np.linalg.norm(np.subtract(b.xyz_le, a.xyz_le)[1:]) for a, b in zip(xs, xs[1:]))
    out = []
    for i, x in enumerate(xs):
        before, after = state[max(i - 1, 0)], state[min(i, len(state) - 1)]
        if before == after:
            out.append((x.xyz_le, x.chord, x.twist, flapped(x.airfoil, before)))
            continue
        for other, controls in ((xs[i - 1], before), (xs[i + 1], after)):
            f = gap / np.linalg.norm(np.subtract(other.xyz_le, x.xyz_le)[1:])
            if f > .5:
                raise ValueError(f"{wing.name}: the control blend does not fit beside station {i}")
            foil = x.airfoil if x.airfoil.name == other.airfoil.name else \
                x.airfoil.blend_with_another_airfoil(other.airfoil, blend_fraction=f)
            out.append((x.xyz_le + f * np.subtract(other.xyz_le, x.xyz_le), x.chord + f * (other.chord - x.chord),
                        x.twist + f * (other.twist - x.twist), flapped(foil, controls)))
    return out


def normalise(chord, twist, foil):
    """Chord and twist measured to the middle of the trailing edge, and the contour in that frame."""
    points = np.asarray(foil.coordinates, dtype=float)
    end = (points[0] + points[-1]) / 2
    length, angle = np.linalg.norm(end), np.arctan2(end[1], end[0])
    c, s = np.cos(angle), np.sin(angle)
    profile = points @ [[c, -s], [s, c]] / length
    if len(profile) > 151:  # flow5 keeps at most this many without trouble, as in the B19 writer
        profile = asb.Airfoil("section", coordinates=profile).repanel(n_points_per_side=76).coordinates
    return chord * length, twist - np.degrees(angle), profile


def station_frame(le, chord, twist, two_sided):
    """flow5's untwisted leading edges, chord, twist and section normals for the wanted leading edges."""
    t = np.radians(twist)
    flat = le.copy()
    for _ in range(50):
        step = np.diff(flat[:, 1:], axis=0)
        step /= np.linalg.norm(step, axis=1)[:, None]
        panel = np.column_stack([-step[:, 1], step[:, 0]]) * (1 if two_sided else -1)  # panel normals (y, z)
        inner = [0., 1.] if two_sided else panel[0]
        mean = np.vstack([inner, panel[:-1] + panel[1:], panel[-1]])
        mean /= np.linalg.norm(mean, axis=1)[:, None]
        lean = np.einsum("ij,ij->i", mean, np.vstack([panel[0], panel]))
        size = chord * np.sqrt(np.cos(t) ** 2 + (np.sin(t) / lean) ** 2)
        angle = np.arctan2(np.sin(t) / lean, np.cos(t))
        new = le - .25 * size[:, None] * np.column_stack([1 - np.cos(angle), np.sin(angle)[:, None] * mean])
        done = np.abs(new - flat).max() < 1e-13
        flat = new
        if done:
            return flat, size, np.degrees(angle), lean
    raise ValueError("station placement did not converge")


def shear(profile, twist):
    """The contour that flow5, which adds ordinates square to the untwisted surface, turns into a plain rotation."""
    t = np.radians(twist)
    return np.column_stack([profile[:, 0] + profile[:, 1] * np.tan(t), profile[:, 1] / np.cos(t)])


def strips(lengths, total):
    """Share out the spanwise strips by segment length, at least one each."""
    if total < len(lengths):
        raise ValueError(f"{len(lengths)} segments need at least as many strips")
    wanted = total * lengths / lengths.sum()
    count = np.maximum(1, np.round(wanted).astype(int))
    while count.sum() != total:
        if count.sum() < total:
            count[np.argmax(wanted - count)] += 1
        else:
            count[np.argmin(np.where(count > 1, wanted - count, np.inf))] -= 1
    return count


def sides(wing):
    """(name, two_sided, stations, turn) of the flow5 wings that make one AeroSandbox wing, in flow5's order."""
    turn = wing.analysis_specific_options.get("rigid turn")
    if turn and wing.symmetric and abs(turn["wing"].xsecs[0].xyz_le[1]) < SHORTEST / 2:
        (_, _, rows, _), = sides(turn["wing"])
        return [(wing.name, True, rows, (turn["degrees"], turn["pivot"]))]
    rows = [(np.asarray(le, dtype=float), *normalise(chord, twist, foil)) for le, chord, twist, foil in bake_controls(wing)]
    if not wing.symmetric:
        return [(wing.name, False, rows[::-1], None)]
    if abs(rows[0][0][1]) < SHORTEST / 2:
        return [(wing.name, True, rows, None)]
    if rows[0][0][1] < 0:
        raise ValueError(f"{wing.name}: a symmetric surface must start at or to starboard of the centre")
    return [(wing.name, False, rows[::-1], None),
            (f"{wing.name} (port)", False, [(le * [1, -1, 1], *rest) for le, *rest in rows], None)]


def element(parent, tag, **fields):
    node = ET.SubElement(parent, tag)
    for key, value in fields.items():
        ET.SubElement(node, key).text = f"{value:.12g}" if isinstance(value, float) else str(value)
    return node


def save(root, path):
    ET.indent(root)
    ET.ElementTree(root).write(path, encoding="UTF-8", xml_declaration=True)


def write(folder, airplane, state, alphas, mesh=Mesh(), wake=None):
    """wake: degrees between the wake and the aircraft's x axis for each incidence. None is flow5's own zero."""
    if airplane.fuselages:
        raise ValueError("bodies are not translated to flow5; pass an airplane without fuselages")
    folder = Path(folder)
    (folder / "foils").mkdir(parents=True)
    root = ET.Element("xflplane", version="1.0")
    element(root, "Units", length_unit_to_meter=1, area_unit_to_m2=1, mass_unit_to_kg=1)
    model = element(root, "Plane", Name="aircraft")
    foils = []
    parts = [(wing.name, *side) for wing in airplane.wings for side in sides(wing)]
    if len({p[1] for p in parts}) != len(parts):
        raise ValueError("surface names must differ")
    for k, (owner, name, two_sided, rows, turn) in enumerate(parts):
        le, chord, twist, profiles = (list(column) for column in zip(*rows))
        flat, size, angle, _ = station_frame(np.array(le), np.array(chord), np.array(twist), two_sided)
        step = np.diff(flat[:, 1:], axis=0)
        length = np.linalg.norm(step, axis=1)
        if length.min() <= SHORTEST:
            raise ValueError(f"{name}: flow5 drops spans under {SHORTEST} m")
        if two_sided:
            tilt, dihedral = 0., np.degrees(np.arctan2(step[:, 1], step[:, 0]))
            if abs(dihedral[0]) > 80:
                raise ValueError(f"{name}: the two halves would coincide at the centre")
        else:
            heading = np.degrees(np.arctan2(-step[:, 1], -step[:, 0]))
            tilt, dihedral = heading[0], (heading[0] - heading + 180) % 360 - 180
        position, degrees = np.array([0., 0. if two_sided else flat[0, 1], flat[0, 2]]), 0.
        if turn:  # flow5 turns the surface about its own origin and then moves it to its position
            degrees, pivot = turn
            c, s = np.cos(np.radians(degrees)), np.sin(np.radians(degrees))
            position = pivot + np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]) @ (position - pivot)
        node = element(model, "wing", Name=name, Type="MAINWING" if k == 0 else "OTHERWING",
                       Position=",".join(f"{v:.12g}" for v in position),
                       Tip_strips=mesh.tip_strips, symmetric=str(two_sided).lower(), Two_Sided=str(two_sided).lower(),
                       Closed_Inner_Side=str(not two_sided).lower(), Rx_angle=float(tilt), Ry_angle=float(degrees))
        table = element(node, "Sections")
        count = strips(length, mesh.of("span", owner))
        along = np.r_[0., np.cumsum(length)]
        for i, profile in enumerate(profiles):
            foil = f"p{k}s{i:02d}"
            np.savetxt(folder / "foils" / f"{foil}.dat", shear(profile, angle[i]), fmt="%.9f", header=foil, comments="")
            foils.append(f"{foil}.dat")
            last = min(i, len(count) - 1)
            element(table, "Section", y_position=float(along[i]), Chord=float(size[i]), xOffset=float(flat[i, 0]),
                    Dihedral=float(dihedral[last]), Twist=float(angle[i]), x_number_of_panels=mesh.of("chord", owner),
                    x_panel_distribution=mesh.chord_spacing, y_number_of_panels=int(count[last]),
                    y_panel_distribution=mesh.span_spacing, Left_Side_FoilName=foil, Right_Side_FoilName=foil)
    save(root, folder / "plane.xml")

    root = ET.Element("xflPlanePolar", version="1.0")
    element(root, "Units", length_unit_to_meter=1, area_unit_to_m2=1, mass_unit_to_kg=1, speed_unit_to_ms=1,
            inertia_unit_to_kgm2=1)
    polar = element(root, "Polar", Polar_Name="inviscid", Plane_Name="aircraft", Type="FIXEDSPEEDPOLAR",
                    Method=mesh.method, Include_Fuse_Moments="false", Thin_Surfaces=str(mesh.thin).lower(),
                    Ground_Effect="false", Use_plane_inertia="false", Fixed_Velocity=state.speed_m_s)
    element(polar, "Wake", FlatPanelWake="true", NX=mesh.wake_panels, ProgressionFactor=1.1, LengthFactor=mesh.wake_chords)
    element(polar, "Reference_Dimensions", Reference_Dimensions="CUSTOM", Reference_Area=float(airplane.s_ref),
            Reference_Chord_Length=float(airplane.c_ref), Reference_Span_Length=float(airplane.b_ref))
    element(polar, "Fluid", Density=state.density_kg_m3, Viscosity=state.kinematic_viscosity_m2_s)
    element(polar, "Viscous_Analysis", Is_Viscous_Analysis="false", From_CL="false")
    element(polar, "Inertia", Mass=1., CoG=",".join(f"{v:.12g}" for v in state.moment_point_m))
    save(root, folder / "polar.xml")
    (folder / "request.json").write_text(json.dumps(dict(
        plane="plane.xml", polar="polar.xml", foils=foils, alpha_deg=[float(a) for a in alphas],
        wake_deg=[0.] * len(alphas) if wake is None else [float(w) for w in wake], threads=mesh.threads,
        core_radius_m=mesh.core_radius_m, mesh=asdict(mesh), owners=[p[0] for p in parts]), indent=1) + "\n")


def run(folder):
    folder = Path(folder).resolve()
    env = dict(os.environ, XDG_CONFIG_HOME=str(folder / "config"))
    for line in (TOOL / "env.sh").read_text().splitlines():
        env.update(item.split("=", 1) for item in line.removeprefix("export ").split())
    with (folder / "log.txt").open("wb") as log:
        subprocess.run([WORKER.resolve(), folder], cwd=folder, env=env, stdout=log, stderr=subprocess.STDOUT)
    result = json.loads((folder / "result.json").read_text())
    if result["status"] != "solved":
        raise RuntimeError(f"{folder.name}: {result['reason']}")


def solve(folder, *args, **kwargs):
    """Write and run, or keep a finished folder with the same deck. Fails if pressures and wake disagree on the lift."""
    folder = Path(folder)
    fresh = folder.with_name(folder.name + ".new")
    shutil.rmtree(fresh, ignore_errors=True)
    write(fresh, *args, **kwargs)
    decks = [p.relative_to(fresh) for p in fresh.rglob("*") if p.is_file()]
    if (folder / "result.json").exists() and all(
            (folder / p).exists() and (folder / p).read_bytes() == (fresh / p).read_bytes() for p in decks):
        shutil.rmtree(fresh)
    else:
        shutil.rmtree(folder, ignore_errors=True)
        fresh.rename(folder)
        run(folder)
    rows = loads(folder)
    for name in json.loads((folder / "request.json").read_text())["owners"]:
        gap = (rows[f"CL {name}"] - rows[f"CL_far {name}"]).abs().max()
        if not gap < .02:  # crossing surfaces give gaps of order 1 and more
            raise RuntimeError(f"{folder.name}: pressure and wake lift of {name} differ by {gap:.3g} in CL")
    return folder


def panels(folder):
    return pd.read_csv(Path(folder) / "panels.csv")


def loads(folder):
    """One row per incidence: flow5's totals, and the pressure loads of each AeroSandbox surface."""
    folder = Path(folder)
    result, owners = json.loads((folder / "result.json").read_text()), json.loads((folder / "request.json").read_text())["owners"]
    rows = []
    for p in result["points"]:
        area, chord, _ = p["reference"]
        a = np.radians(p["alpha_deg"])
        lift = np.array([-np.sin(a), 0, np.cos(a)])
        row = dict(alpha_deg=p["alpha_deg"], wake_deg=p["wake_deg"], CL=p["CL"], CL_pressure=np.dot(p["pressure_m2"], lift) / area, CDi=p["CDi"],
                   Cm=p["Cm"], CY=p["CY"], Cl=p["Cl"], Cn=p["Cn"])
        for name in dict.fromkeys(owners):
            mine = [s for s, owner in zip(p["surfaces"], owners) if owner == name]
            row[f"CL_far {name}"] = sum(np.dot(s["far_field_m2"], lift) for s in mine) / area
            row[f"CL {name}"] = sum(np.dot(s["pressure_m2"], lift) for s in mine) / area
            row[f"Cm {name}"] = sum(s["moment_m3"][1] for s in mine) / area / chord
        rows.append(row)
    return pd.DataFrame(rows)
