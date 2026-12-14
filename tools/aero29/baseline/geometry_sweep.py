"""P06 controlled B19 centre geometry series and load comparison."""

import argparse
import subprocess
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from .replay import _record
import numpy as np

from planeopt.atmosphere import Atmosphere
from planeopt.mvp_candidate import read_candidate
from planeopt.reference import wing_reference

from .freeze import MANIFEST, unpack, write_json
from .solvers import bin_force, run_avl, run_ll, write_strips


def case_geometry(candidate):
    bare = candidate.bare_airplane
    joint = candidate.fw_geometry.centre_index
    variants = {}
    for key in ("constant_centre", "exported_centre_planform", "exported_centre_sections"):
        plane = deepcopy(bare)
        surface = plane.wings[0]
        guide = surface.xsecs[joint]
        for xsec in surface.xsecs[:joint]:
            if key == "constant_centre":
                xsec.xyz_le[0] = guide.xyz_le[0]
                xsec.chord = guide.chord
            if key != "exported_centre_sections":
                xsec.airfoil = guide.airfoil
            xsec.twist = guide.twist
        refs = wing_reference(surface)
        plane.s_ref, plane.c_ref = refs["s_ref"], refs["c_ref"]
        variants[key] = plane
    variants["bare_exported"] = bare
    variants["full_exported"] = candidate.airplane
    return variants


def geometry_line(plane):
    wing = plane.wings[0]
    quarter = np.array([wing._compute_xyz_of_WingXSec(index, .25, 0) for index in range(len(wing.xsecs))])
    le = np.asarray([section.xyz_le for section in wing.xsecs])
    sweep = np.r_[np.degrees(np.arctan2(np.diff(quarter[:, 0]), np.linalg.norm(np.diff(quarter[:, 1:], axis=0), axis=1))), 0.]
    return dict(y_m=le[:, 1], x_le_m=le[:, 0], z_le_m=le[:, 2], x_qc_m=quarter[:, 0], y_qc_m=quarter[:, 1],
                z_qc_m=quarter[:, 2], chord_m=np.array([section.chord for section in wing.xsecs]),
                incidence_deg=np.array([section.twist for section in wing.xsecs]), q_c_sweep_deg=sweep)


def geometry_signature(plane):
    signature = hashlib.sha256()
    for a in geometry_line(plane).values():
        signature.update(a.astype("<f8").tobytes())
    for section in plane.wings[0].xsecs:
        signature.update(section.airfoil.coordinates.astype("<f8").tobytes())
    return signature.hexdigest()


def _comparison_rows(records, output, edges):
    grouped = {}
    for row in records:
        if row["status"] != "ok":
            continue
        strip = np.genfromtxt(output / row["strip_file"], delimiter=",", names=True)
        binned = bin_force(strip["left_m"], strip["right_m"], strip["lift_N"], edges)
        grouped.setdefault((row["solver"], row["geometry"], row["pitch_deg"], row["mesh"]), []).append(
            (row["alpha_deg"], row["CL"], binned, row["lift_N"])
        )
    return grouped


def _band_integral(edges, binned, y_limit):
    return bin_force(edges[:-1], edges[1:], binned, [-y_limit, y_limit])[0]


def _interpolate(CL, values, target):
    return np.array([np.interp(target, CL, column) for column in np.asarray(values).T]).reshape(-1)


def plot_variants(output, rows, variants, stem, *, pitch=0., preferred_cl=.20):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    edges = np.arange(-650, 651, 25) / 1000
    group = _comparison_rows(rows, output, edges)
    compare = {key: sorted(values) for key, values in group.items() if key[2] == pitch and key[3] == "nominal"}
    domains = [([v[1] for v in value], key) for key, value in compare.items()]
    if not domains:
        return
    overlap_lo = max(min(values) for values, _ in domains)
    overlap_hi = min(max(values) for values, _ in domains)
    target = (preferred_cl if overlap_lo <= preferred_cl <= overlap_hi
              else max(.02, (overlap_lo + overlap_hi) / 2))
    matched = target <= overlap_hi and overlap_hi > overlap_lo
    records = []
    fig = plt.figure(figsize=(15, 7), constrained_layout=True)
    grid = fig.add_gridspec(2, 4)
    sweep_axis = fig.add_subplot(grid[:, 0])
    axes = [[fig.add_subplot(grid[row, col]) for col in (1, 2, 3)] for row in (0, 1)]
    for variant, plane in variants.items():
        line = geometry_line(plane)
        sweep_axis.stairs(line["q_c_sweep_deg"][:-1], line["y_m"] * 1000, label=variant.replace("_", " ").capitalize())
    sweep_axis.set(xlabel="Starboard span station (mm)", ylabel="Quarter-chord sweep (deg)", title="Geometry")
    sweep_axis.grid(alpha=.2)
    for index, method in enumerate(("LL", "AVL")):
        ax4, ax_cl, ax_slope = axes[index]
        for variant in variants:
            label = variant.replace("_", " ").capitalize()
            states = compare.get((method, variant, pitch, "nominal"))
            if states is None:
                continue
            angles, lift_cl, strips, force = zip(*states)
            for alpha, cl, binned, total in states:
                records.append(dict(solver=method, geometry=variant, alpha_deg=alpha, CL=cl,
                                    total_lift_N=total,
                                    inner_50_share=None if abs(cl) < .01 else _band_integral(edges, binned, .05) / total,
                                    inner_150_share=None if abs(cl) < .01 else _band_integral(edges, binned, .15) / total))
            if 4 in angles:
                ax4.stairs(strips[angles.index(4)], edges * 1000, label=label)
            if len(lift_cl) >= 2 and matched and np.all(np.diff(lift_cl) > 0):
                at_target = _interpolate(lift_cl, strips, target)
                total = np.interp(target, lift_cl, force)
                records.append(dict(solver=method, geometry=variant, alpha_deg=None, CL=target,
                                    total_lift_N=total, inner_50_share=_band_integral(edges, at_target, .05) / total,
                                    inner_150_share=_band_integral(edges, at_target, .15) / total))
                ax_cl.stairs(at_target / total, edges * 1000, label=label)
                first, last = np.array(strips)[[0, -1]]
                ax_slope.stairs((last - first) / (lift_cl[-1] - lift_cl[0]), edges * 1000, label=label)
        ax4.set(title=f"{method}, alpha 4°", ylabel="Lift per strip (N)")
        ax_cl.set(title=f"{method}, common CL = {target:.3f}" if matched else f"{method}, no common CL",
                  ylabel="Fraction of total lift per strip")
        ax_slope.set(title=f"{method}, secant across sweep", ylabel="Strip lift slope (N per CL)")
        for axis in axes[index]:
            axis.set(xlabel="Span station (mm)")
            axis.grid(alpha=.2)
    handles, labels = axes[0][0].get_legend_handles_labels()
    if handles:
        axes[0][0].legend(handles, labels, fontsize=7)
    fig.savefig(output / f"{stem}-geometry-loads.png", dpi=150)
    plt.close(fig)
    write_json(output / f"{stem}-matched-lift.json", records)


def run_series(candidate, atmosphere, speed, avl, output, manifest, first_pass=False):
    variants = case_geometry(candidate)
    cruise = manifest["cruise_reference"]["forward_grid_power_off"]
    condition_reference = cruise["cg_xyz_m"]
    neutral_angles = (0., 2., 4., 6., 8.)
    pitch_choices = (0.,) if first_pass else (0., cruise["deflection_deg"])
    rows = []
    for key, plane in variants.items():
        write_strips(output / f"{key}-geometry.csv", geometry_line(plane))
        signature = geometry_signature(plane)
        # Use the coarse common meshes for the isolation series. Retain the
        # issue's finer LL8/16 and AVL12 runs as independent baseline checks.
        for pitch in pitch_choices:
            angles = neutral_angles
            if first_pass and key != "bare_exported":
                angles = (0., 4., 8.)
            for method in ("AVL", "LL"):
                case = f"{key}-{method.lower()}-pitch{pitch:.4f}"
                try:
                    if method == "AVL":
                        iterator = run_avl(candidate, plane, atmosphere, speed, angles, pitch,
                                           condition_reference, avl, output / case, chordwise=6)
                    else:
                        iterator = (run_ll(plane, atmosphere, speed, angle, pitch, condition_reference,
                                           spanwise=4) for angle in angles)
                    for result in iterator:
                        result.summary.update(
                            geometry=key, geometry_sha256=signature, mesh="nominal",
                            geometric_projected_area_m2=float(plane.wings[0].area(type="xy")),
                        )
                        rows.append(_record(output, f"{case}-a{result.summary['alpha_deg']:g}", result))
                except (RuntimeError, ValueError, OSError, KeyError, subprocess.SubprocessError) as error:
                    rows.append(dict(case=case, solver=method, geometry=key, pitch_deg=pitch, status="failed",
                                     reason=str(error)))
                    print(case, "failed", error, flush=True)
                write_json(output / "scorecard.json", rows)
    plot_variants(output, rows, variants, "b19-neutral")
    plot_variants(output, rows, variants, "b19-cruise-command", pitch=cruise["deflection_deg"])
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--avl", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--bundle", type=Path)
    p.add_argument("--first-pass", action="store_true")
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    manifest = json.loads(MANIFEST.read_text())
    candidate = read_candidate(args.bundle or unpack(args.out / "frozen"))
    air = Atmosphere.from_provenance(manifest["issue_baseline"]["atmosphere"])
    run_series(candidate, air, manifest["issue_baseline"]["speed_m_s"], args.avl, args.out, manifest,
               first_pass=args.first_pass)
