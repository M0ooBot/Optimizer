"""Reintegrate retained OpenFOAM SA pressure and wall traction by span band."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import re

import numpy as np


FLOAT = r"[-+]?\d+(?:\.\d*)?(?:[Ee][-+]?\d+)?"
ZERO = (0., 0., 0.)


def numbers(text):
    return np.fromstring(text.replace("(", " ").replace(")", " "), sep=" ")


def list_block(text):
    return text.split("\n(\n", 1)[1].split("\n)", 1)[0]


def patch_block(text, name="wing"):
    return re.search(rf"(?m)^\s*{name}\s*\{{([^}}]+)\}}", text)[1]


def surface_geometry(case):
    mesh = case / "constant/polyMesh"
    wall = patch_block((mesh / "boundary").read_text())
    start = int(re.search(r"startFace\s+(\d+)", wall)[1])
    nfaces = int(re.search(r"nFaces\s+(\d+)", wall)[1])
    points = numbers(list_block((mesh / "points").read_text())).reshape(-1, 3)
    owner = np.fromstring(list_block((mesh / "owner").read_text()), dtype=int, sep=" ")[start:start + nfaces]
    face_rows = list_block((mesh / "faces").read_text()).splitlines()[start:start + nfaces]
    faces = [[int(value) for value in row.split("(", 1)[1].split(")", 1)[0].split()] for row in face_rows]

    lengths = np.asarray([len(face) for face in faces])
    starts = np.r_[0, np.cumsum(lengths)[:-1]]
    face_id = np.repeat(np.arange(nfaces), lengths)
    a = points[np.concatenate(faces)]
    b = np.roll(a, -1, axis=0)
    b[np.cumsum(lengths) - 1] = a[starts]
    fan_point = (np.add.reduceat(a, starts, axis=0) / lengths[:, None])[face_id]
    fan_area_vector = 0.5 * np.cross(a - fan_point, b - fan_point)
    fan_area = np.linalg.norm(fan_area_vector, axis=1)
    area_vector = np.add.reduceat(fan_area_vector, starts, axis=0)
    area = np.linalg.norm(area_vector, axis=1)
    fan_total = np.add.reduceat(fan_area, starts)
    weight = fan_area / fan_total[face_id]
    fan_centroid = (a + b + fan_point) / 3
    centroids = np.add.reduceat(fan_centroid * weight[:, None], starts, axis=0)
    span_vertices = np.sort(np.column_stack((a[:, 0], b[:, 0], fan_point[:, 0])), axis=1)
    return owner, area_vector, area, centroids, face_id, weight, span_vertices


def fraction_below(span_vertices, edge):
    """Fraction of each triangle with span coordinate <= edge, including tip caps."""
    a, b, c = span_vertices.T
    fraction = (c <= edge).astype(float)
    left = (a < edge) & (edge < c) & (edge < b)
    right = (a < edge) & (edge < c) & (edge >= b)
    fraction[left] = (edge - a[left]) ** 2 / ((b[left] - a[left]) * (c[left] - a[left]))
    fraction[right] = 1 - (c[right] - edge) ** 2 / ((c[right] - a[right]) * (c[right] - b[right]))
    return fraction


def strip_values(span_vertices, triangles, edges):
    cumulative = []
    for edge in edges:
        a, _, c = span_vertices.T
        inside = (a < edge) & (edge < c)
        up_to = np.sum(triangles[c <= edge], axis=0)
        up_to += np.sum(fraction_below(span_vertices[inside], edge)[:, None] * triangles[inside], axis=0)
        cumulative.append(up_to)
    return np.diff(np.asarray(cumulative), axis=0)


def force_history(case):
    data = {}
    origin = None
    for path in sorted((case / "postProcessing/aircraftLoads").glob("*/forces.dat"), key=lambda p: float(p.parent.name)):
        for row in path.read_text().splitlines():
            if row.startswith("# CofR"):
                point = numbers(row.split(":", 1)[1])
                if origin is not None and not np.allclose(origin, point, atol=1e-12, rtol=0):
                    raise ValueError("Moment reference changed between force files")
                origin = point
            elif row and not row.startswith("#"):
                values = numbers(row)
                if len(values) != 13:
                    raise ValueError(f"Expected time, two force vectors and two moment vectors in {path}")
                data[int(values[0])] = values[1:].reshape(4, 3)
    if not data or origin is None:
        raise ValueError("Missing OpenFOAM force output or moment reference")
    return data, origin


def flux_history(case, name):
    rows = {}
    paths = sorted((case / "postProcessing" / name).glob("*/surfaceFieldValue.dat"), key=lambda p: float(p.parent.name))
    for path in paths:
        for iteration, flux in np.loadtxt(path, ndmin=2):
            rows[int(iteration)] = flux
    return rows


def solver_history(log_path):
    data = {}
    residual = re.compile(rf"Solving for (\w+), Initial residual = ({FLOAT}), Final residual = ({FLOAT})")
    continuity = re.compile(rf"sum local = ({FLOAT}), global = ({FLOAT}), cumulative = ({FLOAT})")
    iteration = None
    for line in log_path.read_text().splitlines():
        if match := re.match(r"Time = (\d+)s?$", line):
            iteration = int(match[1])
            data[iteration] = {"initial": {}, "linear_final": {}}
        elif iteration is not None and (match := residual.search(line)):
            name, initial, final = match.groups()
            entry = data[iteration]
            # p is solved twice. Keep the worst residual for each equation per outer step.
            for key, value in (("initial", initial), ("linear_final", final)):
                entry[key][name] = max(float(value), entry[key].get(name, 0.))
        elif iteration is not None and (match := continuity.search(line)):
            data[iteration]["continuity"] = [float(value) for value in match.groups()]
    return data


def range_drift(values):
    halfway = len(values) // 2
    return {
        "terminal": float(values[-1]),
        "mean": float(np.mean(values)),
        "range": float(np.ptp(values)),
        "last_half_minus_first_half": float(np.mean(values[halfway:]) - np.mean(values[:halfway])),
    }


def mesh_quality(case):
    log = (case / "log.check").read_text()
    patterns = {
        "cells": r"(?m)^\s+cells:\s+(\d+)",
        "max_aspect_ratio": rf"Max aspect ratio = ({FLOAT})",
        "max_nonorthogonality_deg": rf"Mesh non-orthogonality Max: ({FLOAT})",
        "avg_nonorthogonality_deg": rf"Mesh non-orthogonality Max: {FLOAT} average: ({FLOAT})",
        "max_skewness": rf"Max skewness = ({FLOAT})",
        "min_cell_volume_m3": rf"Min volume = ({FLOAT})",
    }
    result = {name: float(re.search(pattern, log)[1]) for name, pattern in patterns.items()}
    result["cells"] = int(result["cells"])
    result["check_mesh_ok"] = "Mesh OK." in log
    return result


def write_csv(path, header, rows):
    with path.open("w", newline="") as csv_file:
        writer = csv.writer(csv_file, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def yplus_stats(yplus_path, area):
    if not yplus_path.exists():
        return None
    values = numbers(list_block(patch_block(yplus_path.read_text())))
    if len(values) != len(area) or np.any(values < 0):
        raise ValueError("y+ field does not match the wing wall faces")
    return {
        "min": float(np.min(values)),
        "max": float(np.max(values)),
        "area_weighted_mean": float(np.average(values, weights=area)),
        "face_p05_p50_p95": np.percentile(values, [5, 50, 95]).tolist(),
        "wall_area_yplus_at_most_1_fraction": float(np.sum(area[values <= 1]) / area.sum()),
        "wall_area_yplus_at_least_30_fraction": float(np.sum(area[values >= 30]) / area.sum()),
    }


def reduce_case(args):
    setup = json.loads((args.case / "setup.json").read_text())
    speed, rho = setup["speed_m_s"], setup["density_kg_m3"]
    alpha = np.deg2rad(setup["alpha_deg"])
    drag_axis = np.asarray([0., np.sin(alpha), -np.cos(alpha)])
    lift_axis = np.asarray([0., np.cos(alpha), np.sin(alpha)])
    scale_force = 0.5 * rho * speed ** 2 * args.area
    scale_moment = scale_force * args.chord
    data, origin = force_history(args.case)
    step = max(data)
    if step != setup["stopping"]["iteration_limit"]:
        raise ValueError(f"Force log stopped at {step}, expected {setup['stopping']['iteration_limit']}")
    field_path = args.case / str(step)
    owner, area_vector, area, center, face_id, weight, span = surface_geometry(args.case)
    p_text = (field_path / "p").read_text()
    if "zeroGradient" not in patch_block(p_text):
        raise ValueError("Expected face pressure to equal the owner value for a zeroGradient wall")
    pressure = numbers(list_block(p_text.split("internalField", 1)[1]))[owner]
    shear = numbers(list_block(patch_block((field_path / "wallShearStress").read_text()))).reshape(-1, 3)
    if len(shear) != len(pressure):
        raise ValueError("wallShearStress does not match wing face count")

    pressure_force = rho * pressure[:, None] * area_vector
    fluid_traction_force = -rho * shear * area[:, None]
    force = pressure_force + fluid_traction_force
    calc_f = force.sum(axis=0)
    calc_m = np.cross(center - origin, force).sum(axis=0)
    native_f = data[step][:2].sum(axis=0)
    native_m = data[step][2:].sum(axis=0)
    origin_to_ref = origin - np.asarray(args.moment_point)
    shift = np.cross(origin_to_ref, native_f)
    calc_shift = np.cross(origin_to_ref, calc_f)

    reverse = fluid_traction_force @ drag_axis < 0.
    upper = area_vector[:, 1] < -0.25 * area
    lower = area_vector[:, 1] > 0.25 * area
    weights = np.column_stack(
        (force @ lift_axis, pressure_force @ lift_axis, fluid_traction_force @ lift_axis,
         force @ drag_axis, area, area * reverse, area * upper, area * upper * reverse,
         area * lower, area * lower * reverse)
    )
    triangle_weights = weights[face_id] * weight[:, None]
    dx = args.bin_width
    n = int(np.ceil(np.max(np.abs(span)) / dx))
    edges = np.arange(-n, n + 1) * dx
    strip = strip_values(span, triangle_weights, edges)
    if not np.allclose(strip.sum(axis=0), weights.sum(axis=0), rtol=0, atol=1e-8):
        raise ValueError("The complete span-bin sum does not equal the reconstructed face loads")
    calc_lift = float(calc_f @ lift_axis)
    region_summary = {}
    for boundary in sorted({0.05, 0.15, 0.6 * args.semispan, args.semispan}):
        region = strip_values(span, triangle_weights, [-boundary, boundary])[0]
        region_summary[f"{boundary * 1000:.6f}"] = {
            "lift_n": float(region[0]),
            "lift_fraction": float(region[0] / calc_lift) if abs(calc_lift) >= 0.05 else None,
            "upper_reversed_shear_area_fraction": float(region[7] / region[6]),
        }
    halves = strip_values(span, triangle_weights, [edges[0], 0., edges[-1]])[:, 0]
    if abs(calc_lift) >= 0.05:
        shares = [float(row[0] / calc_lift) for row in strip]
    else:
        shares = [None] * len(strip)

    logs = solver_history(args.case / "log.solve")
    outer = flux_history(args.case, "outerFlux")
    outlet = flux_history(args.case, "outletFlux")
    raw_history = []
    for i, values in sorted(data.items()):
        fi = values[:2].sum(axis=0)
        mi = values[2:].sum(axis=0)
        di = float(fi @ drag_axis)
        li = float(fi @ lift_axis)
        pitch = float(-(mi + np.cross(origin_to_ref, fi))[0])
        scale_flux = max(abs(outer[i]), abs(outlet[i]), 1e-30)
        imbalance = abs(outer[i] + outlet[i]) / scale_flux
        residuals = logs.get(i, {}).get("initial", {})
        raw_history.append([i, li, di, pitch, li / scale_force, di / scale_force, pitch / scale_moment,
                            outer[i], outlet[i], imbalance,
                            *[residuals.get(field) for field in ("Ux", "Uy", "Uz", "p", "nuTilda")]])
    names = ("lift_n", "drag_n", "pitch_nm", "cl", "cd", "cm")
    recent = raw_history[-80:]
    windows = {name: range_drift([row[col] for row in recent]) for col, name in enumerate(names, 1)}
    max_initial = max(value for row in recent for value in row[10:] if value is not None)
    terminal_mass_error = max(row[9] for row in recent)
    strip_header = [
        "left_mm", "right_mm", "lift_n", "pressure_lift_n", "shear_lift_n", "drag_n", "wall_area_m2",
        "reversed_shear_area_m2", "upper_area_m2", "upper_reversed_shear_area_m2",
        "lower_area_m2", "lower_reversed_shear_area_m2", "lift_fraction", "strip_cl_contribution",
    ]
    case_hashes = {
        str(p.relative_to(args.case)): sha256(p.read_bytes()).hexdigest()
        for p in [args.case / "setup.json", args.case / "constant/geometry/wing.stl",
                  args.case / "constant/polyMesh/points", args.case / "log.solve",
                  field_path / "p", field_path / "wallShearStress"]
    }
    mesh_reference = args.case / "mesh-settings.json"
    mesh_info = json.loads(mesh_reference.read_text()) if mesh_reference.exists() else setup["mesh"]
    reference_path = args.case / "geometry.json"
    geometry_info = json.loads(reference_path.read_text()) if reference_path.exists() else None
    domain_bounds = re.search(r"Overall domain bounding box (.*)", (args.case / "log.check").read_text())
    terminal = {
        "iteration": step,
        "lift_n": float(native_f @ lift_axis),
        "drag_n": float(native_f @ drag_axis),
        "force_xyz_n": native_f.tolist(),
        "pressure_force_xyz_n": data[step][0].tolist(),
        "shear_force_xyz_n": data[step][1].tolist(),
        "moment_reference_of_log_m": origin.tolist(),
        "moment_at_log_reference_xyz_nm": native_m.tolist(),
        "moment_reference_m": list(args.moment_point),
        "moment_at_reference_xyz_nm": (native_m + shift).tolist(),
        "nose_up_pitch_nm": float(-(native_m + shift)[0]),
        "cl": float((native_f @ lift_axis) / scale_force),
        "cd": float((native_f @ drag_axis) / scale_force),
        "cm": float(-(native_m + shift)[0] / scale_moment),
    }
    case_note = {
        "case": args.name,
        "conditions": setup,
        "reference": {"area_m2": args.area, "chord_m": args.chord, "semispan_m": args.semispan,
                      "section_sha256": args.sections_sha256, "q_times_area_n": scale_force},
        "input_sha256": case_hashes,
        "geometry_metadata": geometry_info,
        "mesh_setup": mesh_info,
        "mesh_quality": mesh_quality(args.case),
        "domain_bounds_m": numbers(domain_bounds[1]).reshape(2, 3).tolist(),
        "openfoam": re.search(r"(?m)^Build\s*:\s*(.+)$", (args.case / "log.solve").read_text())[1],
        "terminal": terminal,
        "last_80_steps": {
            "first_iteration": recent[0][0], "last_iteration": recent[-1][0], "n": len(recent),
            "max_initial_residual": max_initial,
            "terminal_residuals": logs[step],
            "max_relative_outer_outlet_mass_flux_error": terminal_mass_error,
            "force_moment_stats": windows,
        },
        "reintegration": {
            "face_count": len(owner),
            "force_xyz_n": calc_f.tolist(),
            "moment_about_reference_xyz_nm": (calc_m + calc_shift).tolist(),
            "force_minus_log_xyz_n": (calc_f - native_f).tolist(),
            "moment_minus_log_xyz_nm": (calc_m + calc_shift - native_m - shift).tolist(),
            "half_lift_n_increasing_cad_span": halves.tolist(),
            "separate_upper_and_lower_reversed_shear_area_fraction": [
                float(area[upper & reverse].sum() / area[upper].sum()),
                float(area[lower & reverse].sum() / area[lower].sum()),
            ],
            "band_lift_by_half_width_mm": region_summary,
        },
        "yplus": yplus_stats(args.yplus or field_path / "yPlus", area),
    }
    args.output.mkdir(exist_ok=True, parents=True)
    (args.output / f"{args.name}.json").write_text(json.dumps(case_note, indent=2, allow_nan=False) + "\n")
    write_csv(args.output / f"{args.name}-strips.csv", strip_header,
              [[a * 1000, b * 1000, *vals, share, vals[0] / scale_force]
               for a, b, vals, share in zip(edges[:-1], edges[1:], strip, shares)])
    write_csv(args.output / f"{args.name}-history.csv",
              ["iteration", *names, "outer_flux_m3_s", "outlet_flux_m3_s", "relative_mass_error",
               "initial_ux", "initial_uy", "initial_uz", "initial_p", "initial_nutilde"], raw_history)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    parser.add_argument("--name", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--area", type=float, required=True)
    parser.add_argument("--chord", type=float, required=True)
    parser.add_argument("--semispan", type=float, required=True)
    parser.add_argument("--sections-sha256")
    parser.add_argument("--moment-point", type=float, nargs=3, default=ZERO,
                        help="Report nose-up pitch about this point in CAD coordinates, m")
    parser.add_argument("--bin-width", type=float, default=0.025)
    parser.add_argument("--yplus", type=Path)
    reduce_case(parser.parse_args())


if __name__ == "__main__":
    main()
