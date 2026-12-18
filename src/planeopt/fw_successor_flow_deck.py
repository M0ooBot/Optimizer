"""Write the pinned B19 thick inviscid flow5 translation."""

import xml.etree.ElementTree as ET
from hashlib import sha256
import json

import aerosandbox as asb
import numpy as np

STATIONS = (0, 16, 32, 44, 55, 64, 72, 80, 88, 97, 108, 120, 127, 130, 131,
            132, 135, 138, 140, 141, 142, 148, 154, 160, 166, 172, 178, 184, 188, 190)
SPAN = 48
CHORD = 8
PLANE = "b19-full"
POLAR = "thick-inviscid"


def contour_digest(prepared):
    """Fingerprint the source surface and hinges at 1e-12 geometry precision."""
    wing, = prepared.full_airplane.wings
    geometry = [
        [*np.round(section.xyz_le, 12).tolist(), round(float(section.chord), 12),
         round(float(section.twist), 12), np.round(section.airfoil.coordinates, 12).tolist()]
        for section in wing.xsecs
    ]
    hinges = [round(float(value), 12) if value is not None else None
              for value in prepared.vsm_geometry.hinge_fractions]
    return sha256(json.dumps([geometry, hinges], separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def element(parent, tag, **fields):
    node = ET.SubElement(parent, tag)
    for key, value in fields.items():
        ET.SubElement(node, key).text = str(value)
    return node


def write(root, path):
    ET.indent(root)
    ET.ElementTree(root).write(path, encoding="UTF-8", xml_declaration=True)


def sections(prepared, elevator):
    wing, = prepared.full_airplane.wings
    hinges = prepared.vsm_geometry.hinge_fractions
    active = [index for index, fraction in enumerate(hinges) if fraction]
    if len(wing.xsecs) != 191 or active != list(range(131, 142)):
        raise ValueError("Geometry has no qualified B19 flow5 contour translation")
    leading, chord, twist, profiles = [], [], [], []
    for index in STATIONS:
        section = wing.xsecs[index]
        foil = section.airfoil
        if index in active and elevator:
            foil = foil.add_control_surface(elevator, hinges[index], modify_polars=False)
        points = foil.coordinates
        trailing = (points[0] + points[-1]) / 2
        length = np.linalg.norm(trailing)
        rotation = np.arctan2(trailing[1], trailing[0])
        c, s = np.cos(rotation), np.sin(rotation)
        profile = points @ [[c, -s], [s, c]] / length
        if len(profile) > 151:
            profile = asb.Airfoil("section", coordinates=profile).repanel(n_points_per_side=76).coordinates
        angle = np.radians(section.twist) - rotation
        size = section.chord * length
        origin = np.asarray(section.xyz_le, dtype=float).copy()
        origin[2] -= .25 * size * np.sin(angle)
        leading.append(origin)
        profiles.append(profile)
        chord.append(size)
        twist.append(angle)
    return np.array(leading), np.array(chord), np.array(twist), profiles


def write_deck(folder, geometry, binding, angles):
    folder.mkdir()
    foils = folder / "foils"
    foils.mkdir()
    leading, chord, twist, profiles = geometry
    dy = np.diff(leading[:, 1])
    dz = np.diff(leading[:, 2])
    length = np.r_[0., np.cumsum(np.hypot(dy, dz))]
    dihedral = np.degrees(np.arctan2(dz, dy))
    desired = SPAN * dy / leading[-1, 1]
    strips = np.maximum(1, np.round(desired).astype(int))
    while strips.sum() != SPAN:
        if strips.sum() < SPAN:
            strips[np.argmax(desired - strips)] += 1
        else:
            strips[np.argmin(np.where(strips > 1, desired - strips, np.inf))] -= 1
    x_offset = leading[:, 0] + .25 * chord * (np.cos(twist) - 1)
    plane = ET.Element("xflplane", version="1.0")
    element(plane, "Units", length_unit_to_meter=1, area_unit_to_m2=1, mass_unit_to_kg=1)
    model = element(plane, "Plane", Name=PLANE)
    wing = element(model, "wing", Name="Main wing", Type="MAINWING",
                   Position=f"0,0,{leading[0, 2]:.12g}", Tip_strips=1,
                   symmetric="true", Two_Sided="true", Rx_angle=0, Ry_angle=0)
    rows = element(wing, "Sections")
    names = [f"B19-s{i:02d}" for i in range(len(profiles))]
    for i, (name, profile) in enumerate(zip(names, profiles, strict=True)):
        np.savetxt(foils / f"{name}.dat", profile, fmt="%.9f", header=name, comments="")
        element(rows, "Section", y_position=f"{length[i]:.12g}", Chord=f"{chord[i]:.12g}",
                xOffset=f"{x_offset[i]:.12g}", Dihedral=f"{dihedral[min(i, len(dihedral) - 1)]:.12g}",
                Twist=f"{np.degrees(twist[i]):.12g}", x_number_of_panels=CHORD, x_panel_distribution="COSINE",
                y_number_of_panels=int(strips[i]) if i < len(strips) else 0, y_panel_distribution="UNIFORM",
                Left_Side_FoilName=name, Right_Side_FoilName=name)
    write(plane, folder / "plane.xml")

    root = ET.Element("xflPlanePolar", version="1.0")
    element(root, "Units", length_unit_to_meter=1, area_unit_to_m2=1,
            mass_unit_to_kg=1, speed_unit_to_ms=1, inertia_unit_to_kgm2=1)
    polar = element(root, "Polar", Polar_Name=POLAR, Plane_Name=PLANE, Type="FIXEDSPEEDPOLAR",
                    Method="TRIUNIFORM", Include_Fuse_Moments="false", Thin_Surfaces="false",
                    Ground_Effect="false", Use_plane_inertia="false", Fixed_Velocity=binding["speed_m_s"])
    element(polar, "Wake", FlatPanelWake="true", NX=5, ProgressionFactor=1.1, LengthFactor=30)
    ref = binding["reference_dimensions"]
    element(polar, "Reference_Dimensions", Reference_Dimensions="CUSTOM", Reference_Area=ref["area_m2"],
            Reference_Chord_Length=ref["chord_m"], Reference_Span_Length=ref["span_m"])
    air = binding["atmosphere"]
    element(polar, "Fluid", Density=air["density_kg_m3"],
            Viscosity=air["dynamic_viscosity_pa_s"] / air["density_kg_m3"])
    element(polar, "Viscous_Analysis", Is_Viscous_Analysis="false", From_CL="false")
    element(polar, "Inertia", Mass=binding["mass_kg"], CoG=",".join(map(str, binding["cg_xyz_m"])))
    write(root, folder / f"{POLAR}.xml")

    script = ET.Element("xflscript", version="1.0")
    analysis = element(script, "Plane_analysis")
    files = element(analysis, "Foil_Dat_Files")
    for name in names:
        element(files, "Entry").tag = "Foil_File_Name"
        files[-1].text = f"{name}.dat"
    element(analysis, "Plane_Definition_Files", Plane_File_Name="plane.xml")
    element(analysis, "Plane_Analysis_Files", Analysis_File_Name=f"{POLAR}.xml")
    element(analysis, "Plane_Analysis_Data", T12_Range=",".join(map(str, angles)))
    write(script, folder / "probe.xml")
