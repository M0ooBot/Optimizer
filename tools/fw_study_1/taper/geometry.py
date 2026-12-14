"""Read the S8036 geometry and measured Figure 7 markers without solving aerodynamics."""

from argparse import ArgumentParser
import hashlib
from pathlib import Path

from ..replay.run import environment, write_json
from ..geometry.b19 import Shape, area_span, centerline, polar_fit, save_csv, shape_metrics

import aerosandbox as asb
import numpy as np

from common import Geometry, span_nodes
from vsm_probe import VsmProbe

TAPERS = (0.2, 0.4, 0.6, 0.8, 1.0)
SEMISPAN_M = 0.209
MEAN_CHORD_M = 0.075
PDF_SHA = "e47d909cf6dfd1fa21d3cf233a4ab13017a11629ed5ebc26afd23a29a09ed45c"
FOIL_SHA = "e6a1b44d8375e02df79f589bffbaf80952f62043cc85693cba6c7ec8119ee76f"

# PDF Figure 7 axis endpoints, read from the vector paths. Each y-axis
# endpoint pair is CL=1.2 (top), CL=-0.3 (bottom).
CALIBRATION = {
    100000: (159.205, 278.604, ((308.246, 376.366), (393.443, 461.516), (478.547, 546.621),
                                (563.744, 631.817), (648.894, 716.969))),
    150000: (336.891, 455.039, ((308.932, 376.499), (393.437, 460.957), (477.850, 545.370),
                                (562.354, 629.874), (648.813, 716.334))),
}

# Pixel centres manually read from Figure 2's embedded 479 × 652 raster.
# Order is root LE, root TE, tip LE, tip TE. This is a drawing check.
DRAWING_CORNERS = {
    0.2: ((233, 502), (373, 502), (261, 273), (288, 273)),
    0.4: ((10, 502), (129, 502), (28, 275), (75, 275)),
    0.6: ((374, 231), (477, 231), (384, 4), (445, 4)),
    0.8: ((179, 233), (273, 233), (183, 3), (259, 3)),
    1.0: ((8, 231), (90, 231), (8, 1), (90, 1)),
}


def verify(path, expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"Source hash mismatch for {path.name}")
    return data


def model(taper, contour, mean_geometric_chord_m=MEAN_CHORD_M):
    root_chord = 2 * mean_geometric_chord_m / (1 + taper)
    chord = np.array([root_chord, root_chord * taper])
    le = np.c_[-0.25 * chord, [0.0, SEMISPAN_M], np.zeros(2)]
    te = le + np.c_[chord, np.zeros((2, 2))]
    # Model the half-span root-wall reflection and hold the mean-chord Re
    # basis distinct from the aerodynamic mean chord used as Cref.
    nominal_root_chord = 2 * MEAN_CHORD_M / (1 + taper)
    mac = 2 * nominal_root_chord / 3 * (1 + taper + taper**2) / (1 + taper)
    return Geometry(f"S8036-taper-{taper:g}", le, te, chord, np.zeros(2),
                    np.stack([contour, contour]), 2 * SEMISPAN_M * MEAN_CHORD_M,
                    mac, 2 * SEMISPAN_M, FOIL_SHA)


def observed_markers(page):
    markers = []
    for drawing in page.get_drawings():
        r = drawing["rect"]
        if drawing["fill"] != (0., 0., 0.) or not (4.7 <= r.width <= 4.93 and 4.7 <= r.height <= 4.93):
            continue
        markers.append(((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2))
    rows = []
    for re, (x0, x1, ticks) in CALIBRATION.items():
        for taper, (top, bottom) in zip(TAPERS, ticks, strict=True):
            selected = sorted((x, y) for x, y in markers if x0 - 4 <= x <= x1 + 9 and top < y < bottom)
            for i, (x, y) in enumerate(selected, start=1):
                rows.append(dict(taper=taper, reynolds_mean_chord=re, marker=i,
                                 alpha_deg=-4 + 20 * (x - x0) / (x1 - x0),
                                 cl=-0.3 + 1.5 * (bottom - y) / (bottom - top),
                                 pdf_x_pt=x, pdf_y_pt=y))
    counts = [sum(r["reynolds_mean_chord"] == re and r["taper"] == taper for r in rows)
              for re in CALIBRATION for taper in TAPERS]
    if len(rows) != len(markers) or counts != [8, 9, 10, 10, 9, 9, 10, 11, 11, 11]:
        raise ValueError(f"Unexpected Figure 7 marker counts: {counts}")
    return rows


def drawing_profiles(document):
    import pymupdf

    image_xref = document[2].get_images()[0][0]
    pixmap = pymupdf.Pixmap(document, image_xref)
    pixels = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width, pixmap.n)
    if pixels.shape[:2] != (652, 479):
        raise ValueError("Figure 2 raster size changed")
    # Restrict to the profile bounds, isolating the dark stroke from the gray zero line.
    lo, hi, z_zero = 9, 393, 588
    columns = []
    for x in range(lo, hi + 1):
        values = np.flatnonzero(pixels[543:621, x, :3].mean(axis=1) < 90) + 543
        if len(values):
            columns.append(((x - lo) / (hi - lo), (z_zero - values.min()) / (hi - lo),
                            (z_zero - values.max()) / (hi - lo)))
    return np.array(columns)


def drawing_planform(taper):
    corners = np.array(DRAWING_CORNERS[taper], dtype=float)
    root_le, root_te, tip_le, _ = corners
    x_root_qc = root_le[0] + (root_te[0] - root_le[0]) / 4
    px_to_m = SEMISPAN_M / (root_le[1] - tip_le[1])
    x = (corners[:, 0] - x_root_qc) * px_to_m
    y = (root_le[1] - corners[:, 1]) * px_to_m
    return x, y, px_to_m


def audit(paper, foil_dat, output):
    import pymupdf

    output.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(stream=verify(paper, PDF_SHA)) as doc:
        observations = observed_markers(doc[7])
        drawing_contour = drawing_profiles(doc)
    contour = np.loadtxt(foil_dat, skiprows=1)
    verify(foil_dat, FOIL_SHA)
    fit, transform = polar_fit(asb.Airfoil(coordinates=contour))
    save_csv(output / "figure7-observations.csv", observations)
    save_csv(output / "figure2-profile-digitization.csv", [
        dict(x_c=x, z_upper_c=upper, z_lower_c=lower) for x, upper, lower in drawing_contour
    ])
    rows, drawing_rows = [], []
    for taper in TAPERS:
        geo = model(taper, contour)
        probe = VsmProbe(geo, None, 32, (0, 0, 0))
        selected = np.flatnonzero(probe.y > 0)[::-1]
        corners = np.array([probe.body.panels[i].corner_points for i in selected])
        le, te, _, sweep = centerline(corners)
        y = le[:, 1]
        n_le, n_te, _ = geo.sample(y)
        for i, station in enumerate(y):
            rows.append(dict(
                taper=taper, y_mm=station * 1000,
                nominal_chord_mm=np.linalg.norm(n_te[i] - n_le[i]) * 1000,
                delta_geometric_chord_mm=(probe.chord_geometric[selected[i]] -
                                          np.linalg.norm(n_te[i] - n_le[i])) * 1000,
                delta_effective_chord_mm=(probe.chord[selected[i]] -
                                          np.linalg.norm(n_te[i] - n_le[i])) * 1000,
                delta_quarter_chord_x_mm=probe.qc[selected[i], 0] * 1000,
                delta_quarter_chord_z_mm=probe.qc[selected[i], 2] * 1000,
                delta_quarter_chord_y_mm=(probe.qc[selected[i], 1] - station) * 1000,
                delta_twist_deg=np.degrees(np.arctan2(-(te[i, 2] - le[i, 2]), te[i, 0] - le[i, 0])),
                delta_qc_sweep_deg=sweep[i],
            ))
        x, _, scale = drawing_planform(taper)
        drawing_chords = np.array([x[1] - x[0], x[3] - x[2]])
        y_nodes = span_nodes(geo, 32)
        n_le, n_te, _ = geo.sample(y_nodes)
        shape = Shape(geo.name, n_le, n_te, [], y_nodes, "Pinned rib-aligned VSM submitted sections")
        drawing_rows.append(dict(
            taper=taper, nominal_root_chord_mm=geo.chord[0] * 1000, nominal_tip_chord_mm=geo.chord[1] * 1000,
            drawing_root_chord_mm=drawing_chords[0] * 1000, drawing_tip_chord_mm=drawing_chords[1] * 1000,
            drawing_minus_nominal_root_chord_mm=(drawing_chords[0] - geo.chord[0]) * 1000,
            drawing_minus_nominal_tip_chord_mm=(drawing_chords[1] - geo.chord[1]) * 1000,
            drawing_tip_quarter_chord_x_mm=(x[2] + drawing_chords[1] / 4) * 1000,
            figure2_mm_per_pixel=scale * 1000, nominal_s_ref_m2=geo.area, cref_mac_m=geo.mac,
            nominal_b_ref_m=geo.b_ref, delta_area_m2=area_span(shape)["xy_polygon_area_m2"] - geo.area,
            delta_span_mm=1000 * (area_span(shape)["le_span_m"] - geo.b_ref),
        ))
    save_csv(output / "vsm-geometry-stations.csv", rows)
    save_csv(output / "figure2-planform-comparison.csv", drawing_rows)
    write_json(output / "geometry.json", dict(
        metadata=environment(), source=dict(paper_sha256=PDF_SHA, uiuc_coordinates_sha256=FOIL_SHA,
                                            pymupdf=pymupdf.__version__),
        assumptions=dict(reynolds_chord_m=MEAN_CHORD_M, reflection_plane_semispan_m=SEMISPAN_M,
                         twist_deg=0, qc_sweep_deg=0, moment_reference_m=[0, 0, 0],
                         root="mirror idealization of tunnel reflection plane", tip="blunt, no cap thickness in VSM",
                         asbuilt_sections="unavailable", tested_moment_reference="unavailable in comparison plot"),
        section_data=dict(uiuc=shape_metrics(contour), kulfan=shape_metrics(fit),
                          uiuc_with_1p5_percent_nose_window=shape_metrics(contour, 0.015),
                          kulfan_with_1p5_percent_nose_window=shape_metrics(fit, 0.015),
                          drawing_figure2_max_thickness_over_chord=max(drawing_contour[:, 1] - drawing_contour[:, 2]),
                          normalization=transform, uiuc_coordinates=contour, kulfan_coordinates=fit),
        observed_points=len(observations), fixture=CALIBRATION, figure2_corner_pixels=DRAWING_CORNERS,
    ))
    visual(output, contour, fit, drawing_contour)


def visual(output, contour, fit, drawing_contour):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    fig, axes = plt.subplots(2, 3, figsize=(11, 7), constrained_layout=True)
    for taper, axis in zip(TAPERS, axes.flat, strict=False):
        geo = model(taper, contour)
        x, y, _ = drawing_planform(taper)
        order = [0, 2, 3, 1, 0]
        axis.plot(y[order] * 1000, x[order] * 1000, "--", label="Fig. 2 raster")
        axis.plot(np.r_[geo.le[:, 1], geo.te[::-1, 1], 0] * 1000,
                  np.r_[geo.le[:, 0], geo.te[::-1, 0], geo.le[0, 0]] * 1000, label="VSM input")
        axis.set(xlabel="Span (mm)", ylabel="Aft from quarter chord (mm)", title=f"Taper {taper:g}",
                 ylim=(-40, 105), aspect="equal")
        axis.grid(alpha=.2)
    axes[0, 0].legend(fontsize="small")
    axis = axes[-1, -1]
    axis.plot(*contour.T, lw=2, label="UIUC")
    axis.plot(*fit.T, label="VSM polar fit")
    axis.plot(drawing_contour[:, 0], drawing_contour[:, 1], "--", label="Fig. 2 raster")
    axis.plot(drawing_contour[:, 0], drawing_contour[:, 2], "--", color=axis.lines[-1].get_color())
    axis.set(xlabel="x/c", ylabel="z/c", title="Nominal S8036 contour", aspect="equal")
    axis.legend(fontsize="small", loc="upper center", bbox_to_anchor=(0.5, -0.55), ncols=3)
    axis.grid(alpha=.2)
    fig.savefig(output / "s8036-geometry.png", dpi=170)
    plt.close(fig)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--paper", type=Path, required=True)
    parser.add_argument("--foil", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    audit(args.paper, args.foil, args.output)
