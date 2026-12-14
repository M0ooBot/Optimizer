"""Probe leading-edge and representation sensitivity in the MH45 lift benchmark."""

import argparse
import re
from pathlib import Path

import aerosandbox as asb
import numpy as np

from ..baseline.freeze import _archive, sha256, write_json
from .benchmark import environment, write_csv
from .score import LIFT_WINDOW, errors, read_points
from .solvers import Case, GRID, case_status, neuralfoil, xfoil
from .sources import SOURCES, GEOMETRIES, SOURCE_HASHES, load_sources


STUDIED_RE = (102100, 203700)
CADD = ("GDES", "CADD 12 2 -.002 .03", "EXEC", "", "PSAV {direction}-refined-buffer.dat")


def kulfan_in_original_frame(foil, points_per_side=200):
    """Use the same normalized eight weights per side as the original NeuralFoil call."""
    normalization = foil.normalize(return_dict=True)
    kulfan = normalization["airfoil"].to_kulfan_airfoil(n_weights_per_side=8, normalize_coordinates=False)
    scale = float(normalization["scale_factor"])
    angle = float(normalization["rotation_angle"])
    x = float(normalization["x_translation"])
    y = float(normalization["y_translation"])
    fitted = kulfan.to_airfoil(n_coordinates_per_side=points_per_side).rotate(angle=-np.radians(angle))
    fitted = fitted.scale(scale_x=1. / scale, scale_y=1. / scale).translate(translate_x=-x, translate_y=-y)
    return fitted, {"rotation_deg": angle, "scale": scale, "translation_chord": [x, y]}


def geometry_delta(foil, fitted):
    """Compare vertical surface offsets at the raw input x positions."""
    le = foil.LE_index()
    differences = {}
    for name, section in (("upper", slice(0, le + 1)), ("lower", slice(le, None))):
        predicted = getattr(fitted, f"{name}_coordinates")()
        observed = foil.coordinates[section]
        order = np.argsort(predicted[:, 0])
        offset = np.interp(observed[:, 0], predicted[order, 0], predicted[order, 1]) - observed[:, 1]
        i = int(np.argmax(np.abs(offset)))
        differences[name] = {
            "rms_offset_fraction_chord": float(np.sqrt(np.mean(offset**2))),
            "max_abs_vertical_offset_fraction_chord": float(abs(offset[i])),
            "x_at_max_abs_offset": float(observed[i, 0]),
        }
    return differences


def turn_angles(coordinates):
    tangent = np.diff(coordinates, axis=0)
    tangent_angles = np.arctan2(tangent[:, 1], tangent[:, 0])
    return np.degrees(np.angle(np.exp(1j * np.diff(tangent_angles))))


def panel_diagnostics(run):
    positive = run / "positive.log"
    log = positive.read_text(encoding="ascii", errors="replace")
    raw_turn = re.search(r"Excessive panel angle\s+([-\d.]+)\s+at i =\s*(\d+)", log)
    added = re.search(r"Number of points added:\s*(\d+)", log)
    path = run / "positive-panels.dat"
    turn, le_turn, count = None, None, None
    if path.is_file():
        coordinates = np.loadtxt(path)
        turns = np.abs(turn_angles(coordinates))
        turn = float(turns.max())
        le_turn = float(turns[coordinates[1:-1, 0] < .03].max())
        count = len(coordinates)
    return {
        "input_warning_turn_deg": float(raw_turn[1]) if raw_turn else None,
        "input_warning_point_one_based": int(raw_turn[2]) if raw_turn else None,
        "cadd_added_buffer_points": int(added[1]) if added else None,
        "saved_panel_nodes": count, "max_saved_panel_turn_deg": turn, "max_saved_le_turn_deg": le_turn,
    }


def summarize(block, methods, saved):
    chosen = block.branches()["ascending"]
    alpha = block.readings[chosen, 0]
    chosen = chosen[(alpha >= LIFT_WINDOW[0]) & (alpha <= LIFT_WINDOW[1])]
    points = []
    summary = {}
    case_alphas = block.readings[chosen, 0].tolist()
    complete = {a for a in case_alphas if all("cl" in p.get(a, {}) for p in methods.values())}
    for method, polar in methods.items():
        deltas = []
        for index in chosen:
            angle, lift = map(float, block.readings[index, :2])
            sample = polar.get(angle, {})
            row = dict(reynolds=block.reynolds, method=method, alpha_deg=angle, measured_cl=lift,
                       predicted_cl=sample.get("cl"), status=sample.get("status", "unavailable"),
                       top_xtr=sample.get("top_xtr"), bottom_xtr=sample.get("bottom_xtr"),
                       shared=angle in complete)
            if "cl" in sample:
                row["cl_error"] = sample["cl"] - lift
                if angle in complete:
                    deltas.append(row["cl_error"])
            points.append(row)
        shared_raw_replay_difference = None
        if method == "raw-160":
            diff = [polar[a]["cl"] - saved[a]["cl"] for a in complete if "cl" in saved.get(a, {})]
            shared_raw_replay_difference = max(map(abs, diff)) if diff else None
        summary[method] = {
            "requested": len(chosen), "available": sum("cl" in polar.get(a, {}) for a in case_alphas),
            "common_cl_error": errors(deltas),
            "max_abs_raw_replay_cl_difference": shared_raw_replay_difference,
        }
    return points, summary


def main(args):
    data = load_sources()
    output = args.out
    output.mkdir(parents=True, exist_ok=False)
    raw = output / "raw"
    exe = args.xfoil.expanduser().resolve(strict=True)
    original = asb.Airfoil("as-built", coordinates=np.loadtxt(SOURCES / GEOMETRIES["as-built"], skiprows=1))
    fitted, normalization = kulfan_in_original_frame(original)
    prior = read_points(SOURCES.parent / "mh45-polar-points.csv")
    configurations = {
        "raw-160": (original, ("PANE",)),
        "raw-240": (original, ("PPAR", "N 240", "", "", "PANE")),
        "cadd-arclength-160": (original, (*CADD, "PANE")),
        "kulfan-160": (fitted, ("PANE",)),
        "kulfan-240": (fitted, ("PPAR", "N 240", "", "", "PANE")),
    }
    results, points, setups, full_polars = {}, [], [], []
    for block in (block for block in data if block.kind == "lift" and block.reynolds in STUDIED_RE):
        alphas = np.unique(np.r_[GRID, block.readings[:, 0]])
        alphas = alphas[(alphas >= LIFT_WINDOW[0]) & (alphas <= LIFT_WINDOW[1])]
        methods = {}
        for method, (foil, commands) in configurations.items():
            case = Case("contour", block.key, method, block.reynolds)
            run = raw / case.group / f"{case.identifier}-{method}"
            rows, status = xfoil(exe, run, case, foil, alphas, paneling_commands=(*commands, "PSAV {direction}-panels.dat"))
            diagnostics = panel_diagnostics(run)
            desired = int(method.rsplit("-", 1)[1])
            if diagnostics["saved_panel_nodes"] != desired:
                raise RuntimeError(f"Expected {desired} XFOIL panel nodes for {run.name}")
            if method.startswith("cadd") and not diagnostics["cadd_added_buffer_points"]:
                raise RuntimeError(f"XFOIL did not refine the leading-edge buffer for {run.name}")
            methods[method] = {row["alpha_deg"]: row for row in rows}
            full_polars.extend(dict(reynolds=block.reynolds, method=method, **row) for row in rows)
            setups.append(dict(reynolds=block.reynolds, method=method, **status,
                               **case_status(rows), **diagnostics, input_sha256=sha256(run / "section.dat")))

        case = Case("contour", block.key, "neuralfoil-original-api", block.reynolds)
        rows, status = neuralfoil(case, original, alphas)
        methods[case.geometry] = {row["alpha_deg"]: row for row in rows}
        full_polars.extend(dict(reynolds=block.reynolds, method=case.geometry, **row) for row in rows)
        setups.append(dict(reynolds=block.reynolds, method=case.geometry, **status, **case_status(rows)))
        rows, metrics = summarize(block, methods, prior[(block.key, "as-built", 9., "XFOIL")])
        points.extend(rows)
        results[block.key] = metrics
        print(block.key, flush=True)

    write_csv(output / "mh45-contour-lift-points.csv", points)
    write_csv(output / "mh45-contour-polar-points.csv", full_polars)
    write_json(output / "mh45-contour-summary.json", {
        "environment": {**environment(exe, raw), "xfoil_panels": [160, 240]},
        "source_coordinates_sha256": SOURCE_HASHES[GEOMETRIES["as-built"]],
        "fits": {"n_weights_per_side": 8, "samples_per_side": 200,
                 "normalize_then_restore": normalization, "vertical_offsets": geometry_delta(original, fitted)},
        "scope": "Ncrit 9, Mach 0, Xtr 1.0, attached as-built lift blocks only. "
                 "The NeuralFoil Airfoil API uses the normalized fit internally and maps back to the original frame.",
        "section_tunnel_moment_measured": False,
        "lift_errors": results,
        "setup": setups,
    })
    _archive(raw, [path.relative_to(raw) for path in raw.rglob("*") if path.is_file()],
             output / "mh45-contour-xfoil-raw.tar.gz")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xfoil", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    main(parser.parse_args())
