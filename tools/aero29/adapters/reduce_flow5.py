"""Integrate raw flow5 far-field operating points and record native XFOIL coverage."""

import argparse
import csv
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

import numpy as np

from common import force_metrics, json_ready, wind_vectors

OP_COLUMNS = (
    "arc_m", "re", "induced_alpha_deg", "cd_induced", "cd_profile", "cl_section", "cp_x_pct",
    "transition_top", "transition_bottom", "cm_induced", "cm_viscous", "bending_nm",
    "vx_induced", "vy_induced", "vz_induced", "fx", "fy", "fz", "gamma",
)


def data_lines(path, header):
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    start = next(i for i, s in enumerate(lines) if s.lstrip().startswith(header))
    for row in lines[start+1:]:
        if row.strip():
            yield row.split(",") if "," in row else row.split()


def wing_edges(plane_xml):
    xml = ET.parse(plane_xml)
    sections = xml.findall("./Plane/wing/Sections/Section")
    # WingXfl::computeStations exports unprojected absolute arc coordinates.
    # Reconstruct projected-y physical strip boundaries from the submitted sections.
    arcs = np.array([float(s.findtext("y_position")) for s in sections])
    chords = np.array([float(s.findtext("Chord")) for s in sections])
    twists = np.array([float(s.findtext("Twist")) for s in sections])
    dihedral = np.deg2rad([float(s.findtext("Dihedral")) for s in sections[:-1]])
    counts = [int(s.findtext("y_number_of_panels")) for s in sections[:-1]]
    arc_edges = np.concatenate([np.linspace(a, b, n, endpoint=False)
                                 for a, b, n in zip(arcs[:-1], arcs[1:], counts, strict=True)] +
                                [arcs[-1:]])
    y_joints = np.r_[0, np.cumsum(np.diff(arcs)*np.cos(dihedral))]
    z0 = float(xml.findtext("./Plane/wing/Position").split(",")[-1])
    z_joints = z0 + np.r_[0, np.cumsum(np.diff(arcs)*np.sin(dihedral))]
    x_joints = np.array([float(s.findtext("xOffset")) for s in sections]) + 0.25*chords

    def mirrored(stations):
        return np.r_[-stations[:0:-1], stations]

    def value(stations, centers):
        return np.interp(np.abs(centers), arcs, stations)

    arc_edges = mirrored(arc_edges)
    y_edges = mirrored(np.interp(abs(arc_edges[len(arc_edges)//2:]), arcs, y_joints))
    center_arc = (arc_edges[1:]+arc_edges[:-1])/2
    return (np.c_[y_edges[:-1], y_edges[1:]], center_arc, value(x_joints, center_arc),
            value(z_joints, center_arc), value(chords, center_arc), value(twists, center_arc))


def xfoil_warning_lines(log):
    """Index native plane-stage interpolation and range warnings by operating angle."""
    marker = "-----Starting plane analyses-----"
    if marker in log:
        log = log.split(marker, 1)[1]
    log = log.split("_____Plane analyses completed_____", 1)[0]
    range_warning = re.compile(
        r"viscous interpolation (?:failure|error)|(?:fail(?:ed|ure) to|unable to|could not) interpolate"
        r"|(?:out of|outside|beyond)\s+(?:the\s+)?(?:range|bounds|(?:flight |polar )?envelope)"
        r"|no (?:valid |applicable )?(?:viscous |airfoil |xfoil )?polar (?:data|found)",
        re.IGNORECASE,
    )
    current = None
    warnings = {}
    for line in log.splitlines():
        angle = re.search(r"^\s*α\s*=\s*([-+.\deE]+)\s*°", line)
        if angle:
            current = float(angle.group(1))
        if range_warning.search(line):
            warnings.setdefault(current, []).append(line.strip())
    return warnings


def check_drag_coverage(case, viscous, required, warnings):
    """Publish total CD only when the native XFOIL strip result is complete."""
    if not viscous:
        case["CD_prediction_kind"] = "inviscid"
        return
    case["profile_strips_required"] = required
    if warnings:
        case["xfoil_warnings"] = list(dict.fromkeys(warnings))
    if case["status"] == "no_operating_point":
        case.update(CD_prediction_kind="unavailable", drag_coverage_status="no_operating_point")
        return
    if (case.get("positive_profile_strips") == required and not warnings
            and np.isfinite(case.get("cd", np.nan))):
        case.update(CD_prediction_kind="total", drag_coverage_status="complete_xfoil")
        return
    case.update(CD_prediction_kind="partial_xfoil", drag_coverage_status="partial_xfoil",
                cd_native_unscored=case.pop("cd", None), drag_n_native_unscored=case.pop("drag_n", None))


def native_probes(folder):
    xmls = sorted(folder.glob("*.xml"))
    plane = ET.parse(folder / "plane.xml")
    chord_panels = int(plane.findtext("./Plane/wing/Sections/Section/x_number_of_panels"))
    mode = folder.name.split("-")[0] if folder.name.startswith(("f5post-", "f5repanel-")) else folder.name.lstrip(".")
    edges, arc, x, z, chord, twist = wing_edges(folder / "plane.xml")
    logs = [file for file in folder.glob("*/script_*.log")]
    if len(logs) != 1:
        raise ValueError(f"Expected one raw flow5 script log in {folder}, found {logs}")
    out = logs[0].parent
    native_log = logs[0].read_text(encoding="utf-8-sig")
    log_warnings = xfoil_warning_lines(native_log)
    process_log = folder/"process.log"
    if process_log.is_file():
        for alpha, messages in xfoil_warning_lines(process_log.read_text(encoding="utf-8-sig", errors="replace")).items():
            log_warnings.setdefault(alpha, []).extend(messages)
    foil_paths = list((out / "Foil_polars").rglob("*.csv"))
    coverage = []
    for foil_path in foil_paths:
        points = []
        for row in data_lines(foil_path, "alpha,"):
            points.append(float(row[0]))
        expected = ET.parse(folder / "probe.xml")
        alpha_range = np.fromstring(expected.findtext("./foil_analysis/OpPoint_Range/Alpha"), sep=",")
        target = np.arange(alpha_range[0], alpha_range[1] + 0.01, alpha_range[2])
        missed = [round(a, 6) for a in target if not points or np.min(abs(np.asarray(points)-a)) >= 1e-4]
        coverage.append(dict(foil=foil_path.parent.name, polar=foil_path.stem,
                             expected=len(target), returned=len(points), missed=missed))
    cases, strips = [], []
    for xml in xmls:
        root = ET.parse(xml)
        polar = root.find("Polar")
        if polar is None:
            continue
        variant = polar.findtext("Polar_Name")
        viscous = polar.findtext("Viscous_Analysis/Is_Viscous_Analysis", default="false").strip().lower() == "true"
        name = polar.findtext("Plane_Name")
        speed = float(polar.findtext("Fixed_Velocity"))
        area = float(polar.findtext("./Reference_Dimensions/Reference_Area"))
        mac = float(polar.findtext("./Reference_Dimensions/Reference_Chord_Length"))
        polar_output = out/name/f"{variant}.csv"
        native_rows = {float(row[1]): [float(v) for v in row] for row in data_lines(polar_output, "Ctrl")} if polar_output.exists() else {}
        raw = {}
        for path in (out/name/variant).glob("*.csv"):
            labels = path.read_text(encoding="utf-8-sig").splitlines()[:2]
            if labels != [name, variant]:
                raise ValueError(f"{path}: operating point title disagrees with requested plane/polar {labels}")
            axes = next(data_lines(path, "α"))
            alpha = float(axes[0])
            raw[alpha] = np.array([[float(v) for v in row] for row in data_lines(path, "y(m)")])
        requested = ET.parse(folder / "probe.xml").findtext("./Plane_analysis/Plane_Analysis_Data/T12_Range")
        first, last, step = np.fromstring(requested, sep=",")
        for alpha in np.arange(first, last + 0.001, step):
            key = f"flow5-{variant}-{name}-n{len(edges)//2}-c{chord_panels}-v{speed:g}-a{alpha:g}-{mode}"
            case = dict(id=key, solver="flow5", geometry=name, configuration=variant,
                        alpha_deg=alpha, speed_ms=speed, area_m2=area, cref_m=mac,
                        half_panels=len(edges)//2, native_xfoil_polars=len(foil_paths),
                        stem=folder.name)
            if alpha not in native_rows:
                case.update(status="no_operating_point")
            else:
                row = native_rows[alpha]
                case.update(status="ok", cl=row[4], cd=row[5], cm=row[9], drag_n=row[20],
                            lift_n=row[19], cd_induced=row[7], cd_profile=row[6],
                            panel_pressure_lift_n=row[26], pitch_nm=row[35])
                data = raw.get(alpha)
                if data is None:
                    case["strip_coverage_status"] = "missing"
                elif data.shape != (len(edges), len(OP_COLUMNS)):
                    case["strip_coverage_status"] = "unexpected_count"
                elif np.max(np.abs(arc-data[:, 0])) > 1e-5:
                    case["strip_coverage_status"] = "station_mismatch"
                else:
                    vector = data[:, 15:18]
                    drag_dir, lift_dir = wind_vectors(alpha)
                    lift = vector @ lift_dir
                    case.update(force_metrics(edges, lift, row[19]))
                    profile = data[:, 4]
                    case.update(strip_coverage_status="complete", section_re_min=float(np.min(data[:, 1])),
                                section_re_max=float(np.max(data[:, 1])),
                                positive_profile_strips=int(np.count_nonzero(np.isfinite(profile) & (profile > 0))))
                    for i, values in enumerate(data):
                        strips.append(dict(id=key, edge_lo=edges[i, 0], edge_hi=edges[i, 1],
                                           lift_n=lift[i], wind_force_projection_n=float(vector[i] @ drag_dir),
                                           y=edges[i].mean(), x_qc=x[i], z_qc=z[i], approx_chord_m=chord[i],
                                           input_twist_deg=twist[i], **dict(zip(OP_COLUMNS, values, strict=True))))
            check_drag_coverage(case, viscous, len(edges), log_warnings.get(None, []) + log_warnings.get(alpha, []))
            cases.append(case)
    pattern = r"viscous interpolation failures|envelope|out of range|failed|error|warning"
    warnings = [line.strip() for line in native_log.splitlines()
                if re.search(pattern, line, re.IGNORECASE) and "no parsing error" not in line.lower()]
    return cases, strips, dict(stem=folder.name, coverage=coverage, warnings=warnings)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    cases, strips, coverage = [], [], []
    for folder in args.inputs:
        rows, strip_rows, xfoil = native_probes(folder)
        cases.extend(rows)
        strips.extend(strip_rows)
        coverage.append(xfoil)
    (args.output / "flow5-cases.json").write_text(json.dumps(cases, indent=2, default=json_ready) + "\n")
    (args.output / "flow5-xfoil.json").write_text(json.dumps(coverage, indent=2, default=json_ready) + "\n")
    with (args.output / "flow5-strips.csv").open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(strips[0]))
        writer.writeheader()
        writer.writerows(strips)


if __name__ == "__main__":
    main()
