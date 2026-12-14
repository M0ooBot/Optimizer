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


def _interpolate(coordinate, values, target):
    values = np.asarray(values)
    if values.ndim == 1:
        return float(np.interp(target, coordinate, values))
    return np.array([np.interp(target, coordinate, column) for column in values.T])


def _common_target(sweeps, column, preferred):
    series = [[row[column] for row in states] for states in sweeps.values()]
    if not series or any(len(values) < 2 or np.any(np.diff(values) <= 0) for values in series):
        return None
    lo = max(values[0] for values in series)
    hi = min(values[-1] for values in series)
    if hi <= max(lo, 0.):
        return None
    if lo <= preferred <= hi:
        return preferred
    return (max(lo, 0.) + hi) / 2


def _match_record(method, variant, reference_area, coordinate, angles, cls, strips, forces, target, basis, edges):
    binned = _interpolate(coordinate, strips, target)
    total = _interpolate(coordinate, forces, target)
    record = dict(
        solver=method, geometry=variant, comparison_basis=basis, target=target,
        reference_area_m2=reference_area, alpha_deg=None,
        interpolated_alpha_deg=_interpolate(coordinate, angles, target),
        CL=_interpolate(coordinate, cls, target), total_lift_N=total,
        inner_50_share=_band_integral(edges, binned, .05) / total,
        inner_150_share=_band_integral(edges, binned, .15) / total,
    )
    return record, binned


def plot_variants(output, rows, variants, stem, *, pitch=0., preferred_cl=.20, preferred_force_n=2.75, raw=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    edges = np.arange(-650, 651, 25) / 1000
    group = _comparison_rows(rows, raw or output, edges)
    compare = {key: sorted(values) for key, values in group.items() if key[2] == pitch and key[3] == "nominal"}
    if not compare:
        return
    target_cl = _common_target(compare, 1, preferred_cl)
    target_force = _common_target(compare, 3, preferred_force_n)
    records_cl, records_force = [], []
    fig = plt.figure(figsize=(18, 7), constrained_layout=True)
    grid = fig.add_gridspec(2, 5)
    sweep_axis = fig.add_subplot(grid[:, 0])
    axes = [[fig.add_subplot(grid[row, col]) for col in (1, 2, 3, 4)] for row in (0, 1)]
    for variant, plane in variants.items():
        line = geometry_line(plane)
        sweep_axis.stairs(line["q_c_sweep_deg"][:-1], line["y_m"] * 1000, label=variant.replace("_", " ").capitalize())
    sweep_axis.set(xlabel="Starboard span station (mm)", ylabel="Quarter-chord sweep (deg)", title="Geometry")
    sweep_axis.grid(alpha=.2)
    for index, method in enumerate(("LL", "AVL")):
        ax4, ax_cl, ax_force, ax_slope = axes[index]
        for variant, plane in variants.items():
            label = variant.replace("_", " ").capitalize()
            states = compare.get((method, variant, pitch, "nominal"))
            if states is None:
                continue
            angles, lift_cl, strips, force = zip(*states)
            for alpha, cl, binned, total in states:
                records_cl.append(dict(
                    solver=method, geometry=variant, comparison_basis="fixed_angle", alpha_deg=alpha, CL=cl,
                    reference_area_m2=plane.s_ref, total_lift_N=total,
                    inner_50_share=None if abs(cl) < .01 else _band_integral(edges, binned, .05) / total,
                    inner_150_share=None if abs(cl) < .01 else _band_integral(edges, binned, .15) / total,
                ))
            if 4 in angles:
                ax4.stairs(strips[angles.index(4)], edges * 1000, label=label)
            if target_cl is not None:
                row, binned = _match_record(
                    method, variant, plane.s_ref, lift_cl, angles, lift_cl, strips, force, target_cl, "matched_CL", edges,
                )
                records_cl.append(row)
                ax_cl.stairs(binned / row["total_lift_N"], edges * 1000, label=label)
            if target_force is not None:
                row, binned = _match_record(
                    method, variant, plane.s_ref, force, angles, lift_cl, strips, force, target_force, "matched_force_N", edges,
                )
                records_force.append(row)
                ax_force.stairs(binned, edges * 1000, label=label)
            if len(lift_cl) > 1 and lift_cl[-1] > lift_cl[0]:
                first, last = np.array(strips)[[0, -1]]
                ax_slope.stairs((last - first) / (lift_cl[-1] - lift_cl[0]), edges * 1000, label=label)
        ax4.set(title=f"{method}, alpha 4°", ylabel="Lift per strip (N)")
        ax_cl.set(title=f"{method}, matched CL {target_cl:.3f}" if target_cl is not None else f"{method}, no common CL",
                  ylabel="Fraction of total lift per strip")
        ax_force.set(title=f"{method}, matched force {target_force:.2f} N" if target_force is not None else f"{method}, no common force",
                     ylabel="Lift per strip (N)")
        ax_slope.set(title=f"{method}, secant across sweep", ylabel="Strip lift slope (N per CL)")
        for axis in axes[index]:
            axis.set(xlabel="Span station (mm)")
            axis.grid(alpha=.2)
    handles, labels = axes[0][0].get_legend_handles_labels()
    if handles:
        axes[0][0].legend(handles, labels, fontsize=7)
    fig.savefig(output / f"{stem}-geometry-loads.png", dpi=150)
    plt.close(fig)
    write_json(output / f"{stem}-matched-cl.json", records_cl)
    write_json(output / f"{stem}-matched-force.json", records_force)


def reduce_series(output, raw, rows, variants, cruise):
    plot_variants(output, rows, variants, "b19-neutral", raw=raw)
    plot_variants(output, rows, variants, "b19-cruise-command", pitch=cruise["deflection_deg"], raw=raw)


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
    reduce_series(output, output, rows, variants, cruise)
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--avl", type=Path)
    mode.add_argument("--reduce-existing", type=Path, help="Read scorecard and strip CSVs from one prior P06 directory")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--bundle", type=Path)
    p.add_argument("--first-pass", action="store_true")
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    manifest = json.loads(MANIFEST.read_text())
    candidate = read_candidate(args.bundle or unpack(args.out / "frozen"))
    if args.reduce_existing:
        rows = json.loads((args.reduce_existing / "scorecard.json").read_text())
        reduce_series(args.out, args.reduce_existing, rows, case_geometry(candidate),
                      manifest["cruise_reference"]["forward_grid_power_off"])
    else:
        air = Atmosphere.from_provenance(manifest["issue_baseline"]["atmosphere"])
        run_series(candidate, air, manifest["issue_baseline"]["speed_m_s"], args.avl, args.out, manifest,
                   first_pass=args.first_pass)
