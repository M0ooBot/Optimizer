"""Reconstruct FX 63-137 geometry and inspect solver inputs without computing forces."""

from time import perf_counter

START = perf_counter()

import argparse
import io
from importlib.metadata import version
import inspect
import json
from pathlib import Path
import re
import tarfile
import textwrap
import types

# The replay module provides the archived adapter path and limits math libraries.
from tools.fw_study_1.fx.run import FX_PROFILE, ROOT, STUDY, memory_peak_mib, sha256

import aerosandbox as asb
from aerosandbox.aerodynamics.aero_3D import lifting_line
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from common import span_nodes
from vsm_probe import VsmProbe
from polars import RE_GRID
from planeopt import aero
from tools.aero29.baseline.solvers import _avl_analysis, _avl_geometry
from tools.aero29.companion.native import ATMOSPHERE
from tools.aero29.tunnel.predict import ananda_wing
from followup import measured_geometry

OUT = ROOT / "docs/studies/fw-study-1/fx_geometry"
APPENDIX = OUT / "appendix-a-independent.csv"
ARCHIVE = STUDY / "tunnel/ananda-full-size-raw.tar.gz"
OLD_ARCHIVE = STUDY / "tunnel/ananda-raw.tar.gz"
CHORD = 3.5 * 0.0254
SPAN = 14 * 0.0254
STATIONS = np.array([0., .25, .50, .75, .90, .95, 1.])
X = (1 - np.cos(np.linspace(0, np.pi, 1501))) / 2


def surfaces(points, x):
    top, bottom = np.split(points, [int(np.argmin(points[:, 0]))])
    bottom = np.asanyarray(bottom)
    top = np.r_[top, bottom[:1]][::-1]
    if np.any(np.diff(top[:, 0]) <= 0) or np.any(np.diff(bottom[:, 0]) <= 0):
        raise ValueError("Airfoil vertices do not split into increasing-chord surfaces")
    lo = max(top[0, 0], bottom[0, 0])
    hi = min(top[-1, 0], bottom[-1, 0])
    values = [np.interp(x, side[:, 0], side[:, 1]) for side in (top, bottom)]
    return np.where((x >= lo - 1e-12) & (x <= hi + 1e-12), values, np.nan)


def nose_radius(points, window):
    # Parametric least-squares circle through both sides. Vary the chordwise
    # window because the printed samples cannot determine the local curvature.
    x, z = points.T
    near = (x - x.min()) <= window
    x, z = x[near], z[near]
    if len(x) < 5:
        return np.nan
    u, v, k = np.linalg.lstsq(np.c_[2*x, 2*z, np.ones_like(x)], x*x + z*z, rcond=None)[0]
    return np.sqrt(u*u + v*v + k)


def section_metrics(points, chord):
    upper, lower = surfaces(points, X)
    thickness, camber = upper - lower, (upper + lower) / 2
    nose_small, nose_big = (nose_radius(points, window) for window in (0.005, 0.012))
    end_gap = points[0] - points[-1]
    return {
        "LE_radius_mm": nose_small * chord * 1000,
        "LE_radius_012c_mm": nose_big * chord * 1000,
        "TE_normal_gap_mm": end_gap[1] * chord * 1000,
        "TE_endpoint_separation_mm": np.linalg.norm(end_gap) * chord * 1000,
        "tmax_mm": np.nanmax(thickness) * chord * 1000,
        "tmax_x_over_c": X[np.nanargmax(thickness)],
        "cmax_mm": np.nanmax(camber) * chord * 1000,
        "cmax_x_over_c": X[np.nanargmax(camber)],
    }


def polar_shape(airfoil):
    """Get precisely the normalized 8+8-weight fit supplied to NeuralFoil."""
    xf = airfoil.normalize(return_dict=True)
    fit = xf["airfoil"].to_kulfan_airfoil(n_weights_per_side=8, normalize_coordinates=False)
    x = np.linspace(0., 1., 1601)
    top = fit.upper_coordinates(x_over_c=x[::-1])
    bottom = fit.lower_coordinates(x_over_c=x[1:])
    rotation = np.deg2rad(xf["rotation_angle"])
    inv_rotation = np.array([[np.cos(rotation), np.sin(rotation)], [-np.sin(rotation), np.cos(rotation)]])
    xy = np.r_[top, bottom] @ inv_rotation.T / xf["scale_factor"]
    xy -= [xf["x_translation"], xf["y_translation"]]
    transform = {k: float(xf[k]) for k in ("rotation_angle", "x_translation", "y_translation", "scale_factor")}
    weights = dict(upper=np.asarray(fit.upper_weights).tolist(), lower=np.asarray(fit.lower_weights).tolist(),
                   leading_edge=float(fit.leading_edge_weight), TE_thickness=float(fit.TE_thickness))
    return xy, transform, weights


def inspect_ll(plane, reference):
    """Execute the pinned LL geometry setup up to its freestream boundary."""
    source = textwrap.dedent(inspect.getsource(lifting_line.LiftingLine.wing_aerodynamics))
    marker = "    ##### Setup Operating Point"
    if source.count(marker) != 1:
        raise ValueError("Pinned LL geometry cutoff marker changed")
    namespace = dict(vars(lifting_line))
    source = source.split(marker, 1)[0]
    exec("from __future__ import annotations\n" + source, namespace)
    model = aero._lifting_line_model(plane, 1., 0., atmosphere=ATMOSPHERE, xyz_ref=reference,
                                    spanwise_resolution=32, vortex_core_radius=1e-6)
    types.MethodType(namespace["wing_aerodynamics"], model)()
    return model


def tar_bytes(path, member_end):
    with tarfile.open(path, "r:gz") as archive:
        members = [m for m in archive.getmembers() if m.name.endswith(member_end)]
        if len(members) != 1:
            raise ValueError(f"{path.name} {member_end}: expected one raw input, saw {len(members)}")
        return archive.extractfile(members[0]).read()


def deck_geometry(deck):
    records = [line.strip() for line in deck.splitlines() if line.strip() and not line.startswith("#")]
    sections = np.array([[float(x) for x in records[idx+1].split()[:5]]
                         for idx, val in enumerate(records) if val == "SECTION"])
    ref = [float(x) for x in records[3].split()]
    datum = [float(x) for x in records[4].split()]
    return sections, ref, datum


def write_airfoil_curves(out, shapes):
    rows = []
    for name, coords in shapes.items():
        rows.extend(dict(representation=name, sample=index, x_over_c=x, z_over_c=z,
                         x_mm=x * CHORD*1000, z_mm=z * CHORD*1000)
                    for index, (x,z) in enumerate(coords))
    pd.DataFrame(rows).to_csv(out / "section-coordinates.csv.gz", index=False, compression={"method":"gzip","mtime":0})


def compare_sections(out, shapes):
    baseline = shapes["Appendix A"]
    base_upper, base_lower = surfaces(baseline, X)
    base_metrics = section_metrics(baseline, CHORD)
    results = []
    for name, shape in shapes.items():
        top, bottom = surfaces(shape, X)
        delta_top, delta_bottom = (top - base_upper)*CHORD*1000, (bottom - base_lower)*CHORD*1000
        dthick, dcamber = delta_top - delta_bottom, (delta_top + delta_bottom)/2
        errors = {}
        for label, delta in (("upper",delta_top),("lower",delta_bottom),("thickness",dthick),("camber",dcamber)):
            worst = np.nanargmax(abs(delta))
            errors[f"{label}_largest_signed_mm"] = delta[worst]
            errors[f"{label}_largest_abs_mm"] = abs(delta[worst])
            errors[f"{label}_signed_x_over_c"] = X[worst]
            errors[f"{label}_largest_signed_over_c"] = delta[worst]/(CHORD*1000)
            errors[f"{label}_largest_abs_over_c"] = abs(delta[worst])/(CHORD*1000)
        metrics = section_metrics(shape, CHORD)
        differences = {f"delta_{key}": val - base_metrics[key] for key,val in metrics.items()}
        for station in STATIONS:
            results.append(dict(representation=name, semispan_fraction=station, y_mm=SPAN*station*500,
                                **metrics, **differences, **errors))
    return pd.DataFrame(results).to_csv(out / "section-differences.csv", index=False)


def geometry_plot(out, shapes, vertices):
    fig, ax = plt.subplots(2, 2, figsize=(11, 8), layout="constrained")
    styles = {"Appendix A": ("#1f2528", "-"), "VSM NeuralFoil fit": ("#0d6d8b", "--"),
              "LL NeuralFoil fit": ("#bd5f27", "-."), "AVL emitted AFIL": ("#7f4a8a", ":")}
    for name, (color, style) in styles.items():
        x, y = shapes[name].T * CHORD*1000
        for pane in ax.flat[:3]:
            pane.plot(x, y, style, color=color, linewidth=1.5, label=name)
    for pane, title, bounds in zip(ax.flat[:3], ("Section", "Nose", "Trailing edge"),
                                   (None, (-0.06, 1.60), (85, 89.4)), strict=True):
        pane.set(title=title, xlabel="x aft of nominal leading edge (mm)", ylabel="z above datum (mm)")
        if bounds is not None:
            pane.set_xlim(*bounds)
            pane.set_ylim((-1.3, 3.2) if title == "Nose" else (-.9, 1.65))
    ax[0,0].legend(frameon=False, fontsize=8)

    ax[1,1].plot([0, SPAN*500, SPAN*500, 0, 0],
                 [0, 0, CHORD*1000, CHORD*1000, 0], color="#1f2528", label="Nominal footprint")
    for name, y, x_qc in vertices:
        ax[1,1].scatter(y*1000, x_qc*1000, s=6, label=name)
    ax[1,1].set(title="Quarter chord and lattice sites", xlabel="Semispan station (mm)", ylabel="x aft (mm)",
                xlim=(-4,182), ylim=(-5,94))
    ax[1,1].legend(frameon=False, fontsize=8)
    for pane in ax.flat:
        pane.grid(alpha=.2)
    fig.savefig(out/"fx-geometry.png", dpi=160)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    start = perf_counter()

    nominal = np.loadtxt(APPENDIX, delimiter=",", skiprows=1)
    archived = np.loadtxt(FX_PROFILE, delimiter=",", skiprows=1)
    if nominal.shape != (69, 2) or nominal.shape != archived.shape:
        raise ValueError("Unexpected Appendix A point count; verify both independent source columns against thesis")
    vsm = measured_geometry(FX_PROFILE)
    probe = VsmProbe(vsm, None, 32, (CHORD/4, 0., 0.))
    polar_ribs = span_nodes(vsm, 12) if vsm.control else vsm.le[:, 1]
    vsm_sections = vsm.sample(polar_ribs)[2]
    for profile in vsm_sections:
        np.testing.assert_allclose(profile, archived, atol=0., rtol=0.)
    vsm_fit, vsm_normalization, vsm_weights = polar_shape(asb.Airfoil("VSM polar", coordinates=vsm_sections[0]))

    plane, _, reference, _, _ = ananda_wing(80_000, full_size=True)
    ll = inspect_ll(plane, reference)
    ll_fit, ll_normalization, ll_weights = polar_shape(ll.airfoils[0])
    for foil in ll.airfoils:
        np.testing.assert_allclose(foil.coordinates, ll.airfoils[0].coordinates, atol=1e-12, rtol=0.)

    archived_deck = tar_bytes(ARCHIVE, "Ananda-80000-full-size-avl/wing.avl").decode("utf-8")
    archived_af = np.loadtxt(io.BytesIO(tar_bytes(ARCHIVE, "Ananda-80000-full-size-avl/wing.avl.af0")), skiprows=1)
    avl_output = out / "avl-emitted"
    avl_output.mkdir(exist_ok=True)
    avl = _avl_analysis(None, plane, 1., ATMOSPHERE, 0., 0., reference, Path("avl"))
    _avl_geometry(avl, 12, 96)
    deck_path = avl_output / "wing.avl"
    emitted = avl.write_avl(deck_path)
    portable = emitted.replace(deck_path.as_posix() + ".af", "wing.avl.af").replace(str(deck_path) + ".af", "wing.avl.af")
    deck_path.write_text(portable,encoding="utf-8",newline="\n")
    avl_section = np.loadtxt(avl_output/"wing.avl.af0", skiprows=1)
    for index in range(4):
        np.testing.assert_allclose(np.loadtxt(avl_output/f"wing.avl.af{index}", skiprows=1),
                                   avl_section, atol=0., rtol=0.)
    deck, refs, datum = deck_geometry(emitted)
    old_deck, old_refs, old_datum = deck_geometry(archived_deck)
    np.testing.assert_allclose(deck, old_deck, atol=1e-13)
    np.testing.assert_allclose(avl_section, archived_af, atol=1e-13)
    np.testing.assert_allclose(refs + datum, old_refs + old_datum, atol=1e-13)
    native_fs = pd.read_csv(io.BytesIO(tar_bytes(ARCHIVE, "Ananda-80000-full-size-AVL-4-strips.csv")))
    ll_fs = pd.read_csv(io.BytesIO(tar_bytes(ARCHIVE, "Ananda-80000-full-size-LL-4-strips.csv")))
    avl_saved = native_fs[["x_le_m","y_m","z_le_m","chord_m","sweep_quarter_chord_deg"]].copy()
    ll_saved = ll_fs[["y_m","x_qc_m","z_qc_m","chord_m"]].copy()
    avl_saved.to_csv(out/"avl-native-geometry.csv", index=False)
    ll_saved.to_csv(out/"ll-native-geometry.csv", index=False)

    small_plane, _, small_datum, _, _ = ananda_wing(80_000, full_size=False)
    shapes = {"Appendix A":nominal, "Archived Appendix A":archived, "VSM NeuralFoil fit":vsm_fit,
              "LL panel section":ll.airfoils[0].coordinates, "LL NeuralFoil fit":ll_fit,
              "AVL emitted AFIL":avl_section}
    write_airfoil_curves(out, shapes)
    compare_sections(out, shapes)
    panel_rows = []
    for method, sections in (("VSM", np.column_stack([probe.qc,probe.chord])),
                             ("LL", np.column_stack([ll.vortex_centers,ll.chords])),
                             ("AVL", np.column_stack([avl_saved.x_le_m+avl_saved.chord_m/4,
                                                       avl_saved.y_m,avl_saved.z_le_m,avl_saved.chord_m]))):
        for qx,y,qz,chord in sections:
            panel_rows.append(dict(solver=method, y_m=y, x_qc_m=qx, nominal_z_qc_m=qz, chord_m=chord,
                                   dx_qc_mm=(qx-CHORD/4)*1000, delta_chord_mm=(chord-CHORD)*1000,
                                   delta_chord_over_c=(chord-CHORD)/CHORD, nominal_twist_deg=0.,
                                   nominal_sweep_deg=0.))
    pd.DataFrame(panel_rows).to_csv(out/"lattice-stations.csv", index=False)
    shape_rows = []
    for solver, panels in (
        ("VSM", np.array([panel.corner_points for panel in probe.body.panels])),
        ("LL", np.stack([ll.front_left_vertices, ll.back_left_vertices,
                         ll.back_right_vertices, ll.front_right_vertices], axis=1)),
    ):
        for panel, vertices in enumerate(panels):
            for vertex, (x, y, z) in enumerate(vertices):
                shape_rows.append(dict(solver=solver, panel=panel, vertex=vertex, x_m=x, y_m=y, z_m=z))
    pd.DataFrame(shape_rows).to_csv(out/"lattice-vertices.csv", index=False)
    plan = []
    for name, dims, point, evidence in (
        ("drawing/Table 5.1", [CHORD*SPAN,CHORD,SPAN], [CHORD/4, 0., 0.], "specified nominal"),
        ("VSM", [vsm.area,vsm.mac,vsm.b_ref], [CHORD/4,0.,0.], "actual solver input"),
        ("LL", [plane.s_ref,plane.c_ref,plane.b_ref], reference, "actual solver input"),
        ("AVL", refs, datum, "actual solver deck"),
        ("LL/AVL historical 6/7", [small_plane.s_ref,small_plane.c_ref,small_plane.b_ref], small_datum,
         "historical scaled model"),
    ):
        area,chord,span = dims
        plan.append(dict(geometry=name, evidence=evidence, s_ref_m2=area,c_ref_m=chord,b_ref_m=span,
                         x_ref_mm=1000*point[0], y_ref_mm=1000*point[1], z_ref_mm=1000*point[2],
                         delta_s_ref_mm2=(area-CHORD*SPAN)*1e6, delta_c_ref_mm=(chord-CHORD)*1000,
                         delta_b_ref_mm=(span-SPAN)*1000, delta_x_ref_mm=(point[0]-CHORD/4)*1000))
    pd.DataFrame(plan).to_csv(out/"planform-comparison.csv",index=False)
    geometry_plot(out, shapes, [("VSM quarter chord",probe.y[probe.y>=0],probe.qc[probe.y>=0,0]),
                                ("LL bound centers",ll.vortex_centers[ll.vortex_centers[:,1]>=0,1],
                                 ll.vortex_centers[ll.vortex_centers[:,1]>=0,0]),
                                ("AVL reported LE + c/4",avl_saved.y_m[avl_saved.y_m>=0],
                                 avl_saved.x_le_m[avl_saved.y_m>=0]+avl_saved.chord_m[avl_saved.y_m>=0]/4)])
    result = {
        "thesis_appendix_A": "https://fileserver-az.core.ac.uk/download/pdf/10208582.pdf#page=135",
        "thesis_Table5_1": "https://fileserver-az.core.ac.uk/download/pdf/10208582.pdf#page=75",
        "source_sha256": {str(p.relative_to(ROOT)): sha256(p) for p in (APPENDIX,FX_PROFILE,ARCHIVE,OLD_ARCHIVE)},
        "section_points":len(nominal),"max_archive_section_difference":float(abs(nominal-archived).max()),
        "AVL_emitted_archived_deck_equal_geometry":True,
        "AVL_AFIL_equal_archive":True,"solver_AFIL_formation":"AeroSandbox cosine spline repanelling, six decimals",
        "AVL_CLAF":float(re.search(r"CLAF\s+([.\d]+)",emitted)[1]),
        "AVL_internal_camber_slope":"unextracted; AFIL input and native strip geometry retained",
        "measured_as_built_coordinates":"unavailable",
        "VSM_shape_fit":{"normalization":vsm_normalization,"weights":vsm_weights,"re_grid":RE_GRID.tolist()},
        "LL_shape_fit":{"normalization":ll_normalization,"weights":ll_weights},
        "VSM_span_panels":len(probe.y),"LL_span_panels":ll.n_panels,"AVL_span_panels":len(avl_saved),
        "LL_max_bound_center_archive_diff_m":float(abs(np.sort(ll.vortex_centers[:,1])-np.sort(ll_saved.y_m)).max()),
        "VSM_projected_area_m2":float(probe.body.wings[0].compute_projected_area()),
        "LL_panel_area_m2":float(ll.areas.sum()),
        "print_precision_x_over_c":1e-6,
        "peak_working_set_MiB":memory_peak_mib(),
        "elapsed_after_import_s":perf_counter()-start,
        "elapsed_from_module_start_s":perf_counter()-START,
        "versions":{k:version(k) for k in ("VSM","aerosandbox","neuralfoil","numpy","pandas","matplotlib")},
        "aerodynamic_states_computed":0,
    }
    (out/"geometry-audit.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(f"FX geometry reconstructed with {len(nominal)} independent coordinates. No forces calculated.")


if __name__ == "__main__":
    main()
