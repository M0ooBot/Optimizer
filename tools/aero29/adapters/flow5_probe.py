"""Generate and execute flow5 v7.58 script-mode Type 1 airplane probes."""

import argparse
from dataclasses import replace
import os
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

import aerosandbox as asb
import numpy as np

from common import B19_KEY, MASS, NU, RHO, SPEED, b19_geometry, control_geometry, span_nodes

XFOIL_REYNOLDS = (85000, 125000, 175000, 250000, 355000)


def add(parent, tag, value=None):
    element = ET.SubElement(parent, tag)
    if value is not None:
        element.text = str(value)
    return element


def fields(parent, **values):
    for key, value in values.items():
        add(parent, key, value)


def write_xml(root, path):
    ET.indent(root, space="    ")
    ET.ElementTree(root).write(path, encoding="UTF-8", xml_declaration=True)


def section_schema(geometry, nspan, nchord, n_shapes, full_centre_rows=False,
                   coarse_centre_on_dense_grid=False, all_geometry_rows=False):
    # Place a modest number of foil shape nodes. Subdivide each panel region uniformly.
    stations = span_nodes(geometry, n_shapes - 1)
    coarse_samples = geometry.sample(stations)
    if all_geometry_rows:
        stations = geometry.le[:, 1]
    if full_centre_rows and geometry.centre_y is not None:
        frozen_centre = geometry.le[geometry.le[:, 1] <= geometry.centre_y, 1]
        stations = np.union1d(frozen_centre, stations[stations > geometry.centre_y])
    if len(stations) - 1 > nspan:
        raise ValueError(f"Geometry needs at least {len(stations)-1} half-span strips")
    if coarse_centre_on_dense_grid:
        geometry = replace(geometry, le=coarse_samples[0], te=coarse_samples[1], profiles=coarse_samples[2])
    le, te, profiles = geometry.sample(stations)
    chord = np.linalg.norm(te - le, axis=1)
    twist = np.rad2deg(np.arctan2(-(te - le)[:, 2], (te - le)[:, 0]))
    dihedral = np.rad2deg(np.arctan2(np.diff(le[:, 2]), np.diff(le[:, 1])))
    length = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(le[:, 1:], axis=0), axis=1))]
    subdivide = np.maximum(1, np.round(nspan * np.diff(stations) / stations[-1]).astype(int))
    while subdivide.sum() != nspan:
        error = nspan * np.diff(stations) / stations[-1] - subdivide
        if subdivide.sum() < nspan:
            subdivide[np.argmax(error)] += 1
        else:
            error[subdivide <= 1] = np.inf
            subdivide[np.argmin(error)] -= 1
    # flow5 rotates wing rows about the quarter chord, so anchor the submitted quarter-chord line.
    qc = le + 0.25 * (te - le)
    x_offset = qc[:, 0] - 0.25 * chord
    plane = ET.Element("xflplane", version="1.0")
    fields(add(plane, "Units"), length_unit_to_meter=1, area_unit_to_m2=1, mass_unit_to_kg=1)
    model = add(plane, "Plane")
    add(model, "Name", geometry.name)
    wing = add(model, "wing")
    fields(wing, Name="Main wing", Type="MAINWING", Position=f"0,0,{le[0, 2]:.12g}",
           Tip_strips=1, symmetric="true", Two_Sided="true", Rx_angle=0, Ry_angle=0)
    rows = add(wing, "Sections")
    if geometry.name == "control":
        names = ["NACA0012"] * len(stations)
    elif len(geometry.le) == 2:
        names = [geometry.name] * len(stations)
    else:
        names = [f"B19-s{i:02d}" for i in range(len(stations))]
    for i, foil in enumerate(names):
        fields(add(rows, "Section"), y_position=f"{length[i]:.12g}", Chord=f"{chord[i]:.12g}",
               xOffset=f"{x_offset[i]:.12g}", Dihedral=f"{dihedral[min(i, len(dihedral)-1)]:.12g}",
               Twist=f"{twist[i]:.12g}", x_number_of_panels=nchord, x_panel_distribution="COSINE",
               y_number_of_panels=int(subdivide[i]) if i < len(subdivide) else 0,
               y_panel_distribution="UNIFORM", Left_Side_FoilName=foil, Right_Side_FoilName=foil)
    return plane, dict(zip(names, profiles, strict=True))


def t1_polar(geometry, name, *, thin, viscous, speed, reference):
    root = ET.Element("xflPlanePolar", version="1.0")
    fields(add(root, "Units"), length_unit_to_meter=1, area_unit_to_m2=1,
           mass_unit_to_kg=1, speed_unit_to_ms=1, inertia_unit_to_kgm2=1)
    polar = add(root, "Polar")
    fields(polar, Polar_Name=name, Plane_Name=geometry.name, Type="FIXEDSPEEDPOLAR",
           Method="TRIUNIFORM", Include_Fuse_Moments="false",
           Thin_Surfaces=str(thin).lower(), Ground_Effect="false",
           Use_plane_inertia="false", Fixed_Velocity=speed)
    fields(add(polar, "Wake"), FlatPanelWake="true", NX=5, ProgressionFactor=1.1, LengthFactor=30)
    fields(add(polar, "Reference_Dimensions"), Reference_Dimensions="CUSTOM",
           Reference_Area=geometry.area, Reference_Chord_Length=geometry.mac,
           Reference_Span_Length=geometry.b_ref)
    fields(add(polar, "Fluid"), Density=RHO, Viscosity=NU)
    fields(add(polar, "Viscous_Analysis"), Is_Viscous_Analysis=str(viscous).lower(), From_CL="false")
    fields(add(polar, "Inertia"), Mass=MASS, CoG=",".join(map(str, reference)))
    return root


def make_script(folder, foil_names, plane_xml, polar_names, xfoil, alpha, imported_polars,
                xfoil_reynolds):
    root = ET.Element("xflscript", version="1.0")
    metadata = add(root, "Metadata")
    fields(metadata, make_project_file="false", polar_text_output_format="csv", Double_Precision="true")
    fields(add(metadata, "Directories"), output_dir=folder.as_posix(),
           plane_definition_xml_dir=folder.as_posix(), plane_analysis_xml_dir=folder.as_posix(),
           foil_files_dir=(folder / "foils").as_posix())
    fields(add(metadata, "MultiThreading"), Allow_Multithreading="false", max_threads=1)
    if xfoil:
        foil = add(root, "foil_analysis")
        files = add(foil, "Foil_Files")
        for filename in foil_names:
            add(files, "Foil_File_Name", filename + ".dat")
        fields(add(foil, "OpPoint_Range"), Alpha="-8,15,0.5", From_Zero="true", Spec_Alpha="true")
        batch = add(foil, "Batch_Analysis_Data")
        fields(batch, Forced_Top_Transition=1, Forced_Bottom_Transition=1)
        fields(add(batch, "Batch_Range"), Reynolds=",".join(map(str, xfoil_reynolds)),
               NCrit=",".join(["9"]*len(xfoil_reynolds)))
        fields(add(foil, "Options"), Max_XFoil_Iterations=150, Repanel_Foils="true", Foil_Panels=150)
        fields(add(foil, "Output"), make_polars_text_file="true", make_polars_bin_file="true")
    plane = add(root, "Plane_analysis")
    fields(add(plane, "Plane_Analysis_Output"), make_polars_text_file="true",
           make_oppoints="true", make_oppoints_text_file="true", export_oppoint_Cp="false",
           export_stl_mesh="true")
    if imported_polars:
        files = add(plane, "Foil_Polar_Files")
        for polar_file in imported_polars:
            add(files, "Polar_File_Name", polar_file.as_posix())
    elif not xfoil:
        files = add(plane, "Foil_Dat_Files")
        for filename in foil_names:
            add(files, "Foil_File_Name", filename + ".dat")
    fields(add(plane, "Plane_Definition_Files"), Plane_File_Name=plane_xml.name)
    analyses = add(plane, "Plane_Analysis_Files")
    for filename in polar_names:
        add(analyses, "Analysis_File_Name", filename.name)
    fields(add(plane, "Plane_Analysis_Data"), T12_Range=",".join(map(str, alpha)))
    return root


def prepare(geometry, folder, nspan, nchord, variants, xfoil, speed, reference, alpha,
            imported_polars=(), full_centre_rows=False, coarse_centre_on_dense_grid=False,
            xfoil_reynolds=XFOIL_REYNOLDS, all_geometry_rows=False):
    if len(variants) != 1:
        raise ValueError("Use one polar per process to avoid duplicate flow5 strip exports")
    if nspan < 4 or nchord < 2:
        raise ValueError("Require at least four half-span and two chord panels")
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "foils").mkdir(exist_ok=True)
    n_shapes = 2 if len(geometry.le) == 2 else min(11, nspan + 1)
    plane, foils = section_schema(geometry, nspan, nchord, n_shapes, full_centre_rows,
                                     coarse_centre_on_dense_grid, all_geometry_rows)
    for foil_name, profile in foils.items():
        if len(profile) > 151:
            profile = asb.Airfoil(foil_name, coordinates=profile).repanel(n_points_per_side=76).coordinates
        np.savetxt(folder / "foils" / f"{foil_name}.dat", profile,
                   fmt="%.9f", header=foil_name, comments="")
    plane_xml = folder / "plane.xml"
    write_xml(plane, plane_xml)
    polar_paths = []
    for variant in variants:
        thin, viscous = "thin" in variant, "xfoil" in variant
        if viscous and not (xfoil or imported_polars):
            raise ValueError("Viscous variant requires --xfoil")
        polar_path = folder / f"{variant}.xml"
        polar = t1_polar(geometry, variant, thin=thin, viscous=viscous, speed=speed, reference=reference)
        write_xml(polar, polar_path)
        polar_paths.append(polar_path)
    script = folder / "probe.xml"
    write_xml(make_script(folder, foils, plane_xml, polar_paths, xfoil, alpha, imported_polars,
                          xfoil_reynolds), script)
    return script


def run(executable, script):
    env = dict(os.environ, OMP_NUM_THREADS="1", MKL_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    with (script.parent / "process.log").open("wb") as output:
        startup = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
        return subprocess.run([str(executable), "-p", "-s", str(script)], cwd=script.parent,
                              env=env, stdout=output, stderr=subprocess.STDOUT, timeout=420,
                              **startup).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--case", choices=("control", B19_KEY), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--span-panels-half", type=int, default=28)
    parser.add_argument("--chord-panels", type=int, default=8)
    parser.add_argument("--variants", nargs="+", default=["thin-inviscid"],
                        choices=["thin-inviscid", "thick-inviscid", "thin-xfoil", "thick-xfoil"])
    parser.add_argument("--xfoil", action="store_true")
    parser.add_argument("--full-centre-rows", action="store_true",
                        help="preserve every frozen B19 centre row; keep the original outer rows")
    parser.add_argument("--coarse-centre-on-dense-grid", action="store_true",
                        help="interpolate the 11-row geometry on the full-centre grid")
    parser.add_argument("--xfoil-polar-dir", type=Path)
    parser.add_argument("--speed", type=float, default=SPEED)
    parser.add_argument("--moment-reference", type=float, nargs=3, default=[0.0, 0.0, 0.0])
    parser.add_argument("--alpha-range", type=float, nargs=3, default=[0.0, 8.0, 2.0])
    args = parser.parse_args()
    geometry = control_geometry() if args.case == "control" else b19_geometry(args.bundle)
    imported = sorted(args.xfoil_polar_dir.resolve().rglob("*.plr")) if args.xfoil_polar_dir else ()
    if args.xfoil_polar_dir and not imported:
        parser.error("no .plr files found in --xfoil-polar-dir")
    if imported and args.xfoil:
        parser.error("choose generated or imported XFOIL polars")
    script = prepare(geometry, args.output.resolve(), args.span_panels_half, args.chord_panels,
                     args.variants, args.xfoil, args.speed, args.moment_reference, args.alpha_range, imported, args.full_centre_rows or args.coarse_centre_on_dense_grid,
                     args.coarse_centre_on_dense_grid)
    if args.exe:
        raise SystemExit(run(args.exe.resolve(), script))


if __name__ == "__main__":
    main()
