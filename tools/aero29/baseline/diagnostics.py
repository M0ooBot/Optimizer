"""Audit B19 section parity and the stages of the original load solve."""

import argparse
import csv
import json
from pathlib import Path

import numpy as np

from planeopt.mvp_candidate import read_candidate
from planeopt.wingbuilder import study_to_geometry

from .freeze import write_json
from .solvers import bin_force, write_strips


def _deck_sections(path):
    rows = []
    lines = path.read_text().splitlines()
    for index, line in enumerate(lines):
        if line.strip() == "SECTION":
            payload = next(row for row in lines[index + 1:] if row.strip() and not row.startswith("#"))
            rows.append([float(cell) for cell in payload.split()[:5]])
    return np.array(rows)


def geometry_parity(candidate, avl_deck, out):
    geometry = candidate.fw_geometry
    avl = _deck_sections(avl_deck)
    bare = candidate.bare_airplane.wings[0]
    full = candidate.airplane.wings[0]
    offset = np.asarray(candidate.manifest["datum_offset_xyz_m"])
    n = len(bare.xsecs)
    if len(avl) != 2 * n:
        raise ValueError("The AVL deck does not cover the expected mirrored bare wing")
    right, left = avl[:n], avl[n:][::-1]
    if np.max(np.abs(left[:, :4] - right[:, :4] * [1, -1, 1, 1])) > 1e-8:
        raise ValueError("AVL leading-edge or chord geometry is asymmetric")
    spanwise = []
    aggregate = {}
    for tag, wing in (("bare", bare), ("full", full)):
        rows = geometry.main_rows if tag == "bare" else geometry.main_rows + geometry.fin_rows[1:]
        comparisons = []
        for index, ((guide, section), xsec) in enumerate(zip(rows, wing.xsecs, strict=True)):
            physical_le = study_to_geometry(section.le_mm) + offset
            physical_qc = physical_le + section.chord_mm * study_to_geometry(section.chord_axis) / 4
            physical_te = physical_le + section.chord_mm * study_to_geometry(section.chord_axis)
            model_qc = wing._compute_xyz_of_WingXSec(index, .25, 0)
            model_te = wing._compute_xyz_of_WingXSec(index, 1., 0)
            model_chord_basis, _, model_up_basis = wing._compute_frame_of_WingXSec(index)
            model_skin = (
                np.asarray(section.profile)[:, 0, None] * model_chord_basis
                + np.asarray(section.profile)[:, 1, None] * model_up_basis
            ) * xsec.chord + xsec.xyz_le
            physical_skin = np.array([study_to_geometry(point) for point in section.skin_mm(np.asarray(section.profile))]) + offset
            side = dict(
                geometry=tag, guide_station_mm=guide, y_m=float(physical_le[1]),
                source_x_le_m=float(physical_le[0]), source_x_qc_m=float(physical_qc[0]),
                source_x_te_m=float(physical_te[0]), ll_x_qc_m=float(model_qc[0]),
                ll_x_te_m=float(model_te[0]), ll_twist_deg=float(xsec.twist),
                source_twist_deg=float(np.degrees(np.arctan2(-physical_te[2] + physical_le[2],
                                                               physical_te[0] - physical_le[0]))),
                ll_le_error_mm=float(np.linalg.norm(physical_le - xsec.xyz_le) * 1000),
                ll_qc_error_mm=float(np.linalg.norm(physical_qc - model_qc) * 1000),
                ll_skin_max_delta_mm=float(np.max(np.linalg.norm(physical_skin - model_skin, axis=1)) * 1000),
                ll_profile_coordinate_max_delta=float(np.max(np.abs(section.profile - xsec.airfoil.coordinates))),
            )
            if tag == "bare":
                leading = right[index, :3]
                unclamped_qc = leading + [right[index, 3] / 4, 0, 0]
                side.update(
                    avl_x_qc_m=float(unclamped_qc[0]), avl_incidence_deg=float(right[index, 4]),
                    avl_le_error_mm=float(np.linalg.norm(physical_le - leading) * 1000),
                    avl_qc_error_mm=float(np.linalg.norm(physical_qc - unclamped_qc) * 1000),
                )
            comparisons.append(side)
            spanwise.append(side)
        aggregate[tag] = {
            "n_sections_per_half": len(rows),
            "span_m": 2 * float(max(section.xyz_le[1] for section in wing.xsecs)),
            "geometric_planform_area_m2": float(wing.area()),
            "geometric_projected_area_m2": float(wing.area(type="xy")),
            "max": {key: max(row[key] for row in comparisons) for key in comparisons[0]
                    if key.endswith(("_error_mm", "_delta_mm", "_max_delta"))},
        }
    with (out / "b19-geometry-parity.csv").open("w", newline="") as csv_file:
        csv_writer = csv.DictWriter(csv_file, fieldnames=spanwise[0].keys())
        csv_writer.writeheader()
        csv_writer.writerows(spanwise)
    write_json(out / "b19-geometry-parity.json", aggregate)
    plot_geometry(spanwise, out)


def plot_geometry(rows, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    bare = [row for row in rows if row["geometry"] == "bare"]
    full = [row for row in rows if row["geometry"] == "full"]
    fig, (ax, lower) = plt.subplots(2, 1, figsize=(9.5, 6.5), sharex=True, constrained_layout=True)
    for key, label, color in [("source_x_le_m", "Wing Builder leading edge", "#18283c"),
                              ("source_x_qc_m", "Wing Builder quarter chord", "#138774"),
                              ("source_x_te_m", "Wing Builder trailing edge", "#18283c"),
                              ("ll_x_qc_m", "LL quarter chord", "#9e5534"),
                              ("avl_x_qc_m", "AVL quarter chord", "#5c5894")]:
        vals = bare if key.startswith("avl") else full
        y = [row["y_m"] * 1000 for row in vals]
        x = [row[key] * 1000 for row in vals]
        ax.plot(y, x, label=label, color=color, linestyle="--" if key.startswith(("avl", "ll")) else "-")
    for vals, key, label in [(full, "source_twist_deg", "Exported pitch projection"),
                             (full, "ll_twist_deg", "LL local twist"),
                             (bare, "avl_incidence_deg", "AVL incidence adjusted for section camber")]:
        lower.plot([row["y_m"] * 1000 for row in vals], [row[key] for row in vals], label=label)
    for axis in (ax, lower):
        axis.axvline(150., color="#828a92", lw=.85, linestyle=":")
        axis.axvline(473.708, color="#828a92", lw=.85, linestyle=":")
        axis.legend(fontsize=8)
        axis.grid(alpha=.2)
    ax.set(ylabel="Aft station (mm)", title="B19 export and solver geometry, starboard side")
    lower.set(xlabel="Span station (mm)", ylabel="Section incidence (deg)")
    fig.savefig(out / "b19-geometry-parity.png", dpi=150)
    plt.close(fig)


def _weighted_average(values, left, right, begin, end):
    width = np.maximum(0., np.minimum(right, end) - np.maximum(left, begin))
    return float(width @ values / np.sum(width))


def diagnose_trace(p03, out):
    labels = ("ll8", "ll16", "ll16-core1e8")
    rows = []
    for label in labels:
        source = []
        for alpha in (0, 4):
            basename = p03 / f"b19-bare-{label}-alpha{alpha}"
            source.append((json.loads(basename.with_suffix(".json").read_text()),
                           np.genfromtxt(str(basename) + "-strips.csv", names=True, delimiter=",")))
        lo, hi = [entry[1] for entry in source]
        cl_step = source[1][0]["CL"] - source[0][0]["CL"]
        for group, begin, end in [("centre_0_to_50mm", 0., .05), ("centre_50_to_100mm", .05, .10),
                                  ("centre_100_to_150mm", .10, .15), ("outer_275_to_300mm", .275, .30)]:
            row = dict(case=label, band=group)
            bounds = (hi["left_m"], hi["right_m"], begin, end)
            for field in ("gamma_m2_s", "projected_speed_fraction", "effective_chord_m", "re",
                          "geometric_neuralfoil_cl", "neuralfoil_cl", "section_cl", "planform_cl",
                          "lift_slope_per_rad", "induced_deg", "incidence_deg"):
                row[field] = _weighted_average(hi[field], *bounds)
            for field in ("lift_N", "inviscid_lift_N", "inviscid_uniform_lift_N", "profile_lift_N"):
                a = bin_force(lo["left_m"], lo["right_m"], lo[field], [begin, end])[0]
                b = bin_force(hi["left_m"], hi["right_m"], hi[field], [begin, end])[0]
                row[field] = b
                row[field + "_delta_per_aircraft_CL"] = (b - a) / cl_step
            row["gamma_delta_per_aircraft_CL_m2_s"] = _weighted_average(
                (hi["gamma_m2_s"] - lo["gamma_m2_s"]) / cl_step, *bounds,
            )
            row["section_cl_delta_per_aircraft_CL"] = _weighted_average(
                (hi["section_cl"] - lo["section_cl"]) / cl_step, *bounds,
            )
            rows.append(row)
    with (out / "b19-ll-trace-bands.csv").open("w", newline="") as file:
        csv_writer = csv.DictWriter(file, fieldnames=rows[0].keys())
        csv_writer.writeheader()
        csv_writer.writerows(rows)
    plot_trace(p03, out)


def plot_trace(p03, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 2, figsize=(12, 7), constrained_layout=True)
    for trace, color in (("ll16", "#10647a"), ("ll16-core1e8", "#ab4d2c")):
        p0, p4 = [p03 / f"b19-bare-{trace}-alpha{alpha}" for alpha in (0, 4)]
        lo, hi = [np.genfromtxt(str(p) + "-strips.csv", delimiter=",", names=True) for p in (p0, p4)]
        cl0, cl4 = [json.loads(p.with_suffix(".json").read_text())["CL"] for p in (p0, p4)]
        field = hi["y_m"] > 0
        y = hi["y_m"][field] * 1000
        dq = cl4 - cl0
        axes[0, 0].plot(y, hi["projected_speed_fraction"][field], label=trace, color=color)
        axes[0, 1].plot(y, (hi["gamma_m2_s"][field] - lo["gamma_m2_s"][field]) / dq, label=trace, color=color)
        for key, label, style in [("geometric_neuralfoil_cl", "NF at geometric incidence", ":"), ("section_cl", "Circulation-derived section lift", "-")]:
            axes[1, 0].plot(y, hi[key][field], label=f"{label}, {trace}", color=color, linestyle=style)
        edges = np.arange(0, 476, 25) / 1000
        for key, label, style in [("lift_N", "Wind-axis lift", "-"), ("inviscid_uniform_lift_N", "Circulation in uniform flow", "--")]:
            slope = bin_force(hi["left_m"], hi["right_m"], (hi[key] - lo[key]) / dq, edges)
            axes[1, 1].stairs(slope, edges * 1000, label=f"{label}, {trace}", color=color, linestyle=style)
    for ax, y_label in zip(axes.ravel(), ["Chord-normal speed / freestream", "Circulation slope (m²/s per CL)",
                                         "Section coefficient at 4°", "Strip lift slope (N per CL)"], strict=True):
        ax.set(xlabel="Starboard span station (mm)", ylabel=y_label)
        ax.axvline(150., color="#828a92", lw=.85, linestyle=":")
        ax.grid(alpha=.2)
        ax.legend(fontsize=6.5)
    fig.savefig(out / "b19-ll-load-trace.png", dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--p03", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    geometry_parity(read_candidate(args.bundle), args.p03 / "avl-bare/wing.avl", args.out)
    diagnose_trace(args.p03, args.out)
