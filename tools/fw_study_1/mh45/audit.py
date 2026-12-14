"""Reconstruct and compare the measured MH45 section without running a flow solver."""

import argparse
import csv
import io
import json
from pathlib import Path
import re
import subprocess
import tarfile
from xml.etree import ElementTree

import aerosandbox as asb
import matplotlib.pyplot as plt
import numpy as np

from tools.aero29.baseline.freeze import sha256, write_json
from tools.aero29.sections.contour import kulfan_in_original_frame
from tools.aero29.sections.sources import SOURCE_HASHES, SOURCES

PDF_HASH = "da6e1b71723a20c66ef6450011e42f3af26fc99147203daf2b2233ce14089de8"
CHORD_MM = 304.8
SPAN_MM = 854.075
RADIUS_WINDOWS = (.0075, .015, .025)
STUDY = SOURCES.parent


def recover_appendix(pdf, poppler):
    if sha256(pdf) != PDF_HASH:
        raise ValueError("Unexpected UIUC Volume 1 PDF")
    raw = subprocess.check_output([poppler, "-bbox-layout", "-f", "287", "-l", "287", str(pdf), "-"])
    words = []
    for item in ElementTree.fromstring(raw).iter():
        label = item.text or ""
        if item.tag.endswith("}word") and re.fullmatch(r"-?\d\.\d{5}", label):
            words.append((float(item.attrib["xMin"]), float(item.attrib["yMin"]), label))
    pairs = []
    for x_bounds, z_bounds, y_bounds, count in (
        ((100, 140), (142, 185), (137, 715), 61), ((212, 250), (254, 295), (94, 323), 25),
    ):
        xwords = sorted((y, value) for x, y, value in words if x_bounds[0] < x < x_bounds[1]
                        and y_bounds[0] < y < y_bounds[1])
        zwords = sorted((y, value) for x, y, value in words if z_bounds[0] < x < z_bounds[1]
                        and y_bounds[0] < y < y_bounds[1])
        if len(xwords) != len(zwords) or len(xwords) != count:
            raise ValueError(f"Unexpected coordinate column sizes {len(xwords)}/{len(zwords)}")
        for (y0, x), (y1, z) in zip(xwords, zwords, strict=True):
            if abs(y1-y0) > 2.:
                raise ValueError("Coordinate pair lost row alignment")
            pairs.append((float(x), float(z)))
    return np.array(pairs)


def surfaces(points):
    lead = int(np.argmin(points[:, 0]))
    return points[:lead+1][::-1], points[lead:]


def ordinate(surface, x):
    order = np.argsort(surface[:, 0])
    return np.interp(x, surface[order, 0], surface[order, 1], left=np.nan, right=np.nan)


def nominal_metrics(points, chord_mm):
    x = np.unique(np.r_[np.linspace(0., 1., 4001), points[:, 0]])
    top, bottom = (ordinate(side, x) for side in surfaces(points))
    thickness = top-bottom
    camber = (top+bottom)/2
    max_thick, max_camber = map(np.nanargmax, (thickness, camber))
    radius = {}
    minimum = float(min(points[:, 0]))
    upper, lower = surfaces(points)
    for limit in RADIUS_WINDOWS:
        mask = points[:, 0] <= minimum+limit
        a = points[mask]
        row = {"n": len(a)}
        if np.count_nonzero(upper[:, 0] <= minimum+limit) >= 2 and np.count_nonzero(lower[:, 0] <= minimum+limit) >= 2:
            shifted = a-a.mean(axis=0)
            z = np.sum(shifted**2, axis=1)
            params, _, rank, _ = np.linalg.lstsq(np.column_stack((2*shifted, np.ones(len(a)))), z, rcond=None)
            if rank == 3:
                centre = params[:2]
                r = np.sqrt(params[2]+centre@centre)
                residual = np.linalg.norm(shifted-centre, axis=1)-r
                row.update(radius_xc=float(r), radius_mm=float(r*chord_mm), rms_fit_mm=float(np.sqrt(np.mean(residual**2))*chord_mm))
        radius[limit] = row
    end_gap = float(points[0, 1]-points[-1, 1])
    return dict(points=len(points), le_xc=minimum, upper_te_xz_c=points[0].tolist(), lower_te_xz_c=points[-1].tolist(),
                te_vertical_gap_xc=end_gap, te_vertical_gap_mm=end_gap*chord_mm,
                max_thickness_xc=float(thickness[max_thick]), max_thickness_mm=float(thickness[max_thick]*chord_mm),
                max_thickness_location_xc=float(x[max_thick]),
                max_camber_xc=float(camber[max_camber]), max_camber_mm=float(camber[max_camber]*chord_mm),
                max_camber_location_xc=float(x[max_camber]), circle_fit_by_window_xc=radius,
                largest_axial_gap_xc={name: float(np.max(np.diff(section[:, 0])))
                                      for name, section in zip(("upper", "lower"), surfaces(points), strict=True)},
                first_axial_nose_gap_xc={name: float(np.diff(section[:2, 0])[0])
                                         for name, section in zip(("upper", "lower"), surfaces(points), strict=True)})


def geometry_effects(reference, candidate):
    x = np.unique(np.r_[np.linspace(0, 1, 2001), reference[:, 0], candidate[:, 0]])
    rtop, rbottom = (ordinate(side, x) for side in surfaces(reference))
    ctop, cbottom = (ordinate(side, x) for side in surfaces(candidate))
    upper, lower = ctop-rtop, cbottom-rbottom
    values = dict(upper=upper, lower=lower, thickness=upper-lower, camber=(upper+lower)/2)
    summary = {}
    for key, diff in values.items():
        active = np.isfinite(diff)
        i = np.nanargmax(np.abs(diff))
        summary[key] = dict(matched=int(active.sum()), max_abs_mm=float(abs(diff[i])*CHORD_MM),
                            signed_delta_mm_at_max=float(diff[i]*CHORD_MM), x_at_max_xc=float(x[i]),
                            signed_mean_mm=float(np.nanmean(diff)*CHORD_MM),
                            common_xc_range=[float(x[active].min()), float(x[active].max())])
    return x, values, summary


def smoothstep(x, lo, hi):
    fraction = np.clip((x-lo)/(hi-lo), 0., 1.)
    return fraction**2 * (3.-2.*fraction)


def region_variant(raw, fitted, nose=False, trailing=False):
    sections = []
    for ref, fit in zip(surfaces(raw), surfaces(fitted), strict=True):
        if nose:
            fit_nose = fit[fit[:, 0] <= .01]
            internal = np.unique(np.r_[ref[(ref[:, 0] > .01) & (ref[:, 0] < .03), 0],
                                      fit[(fit[:, 0] > .01) & (fit[:, 0] < .03), 0],
                                      .01, .03])
            mask = smoothstep(internal, .01, .03)
            blend = np.column_stack((internal, mask*ordinate(ref, internal)+(1.-mask)*ordinate(fit, internal)))
            ref = np.vstack((fit_nose, blend, ref[ref[:, 0] > .03]))
        if trailing:
            internal = np.unique(np.r_[ref[(ref[:, 0] > .90) & (ref[:, 0] < .98), 0],
                                      fit[(fit[:, 0] > .90) & (fit[:, 0] < .98), 0],
                                      .90, .98])
            mask = smoothstep(internal, .90, .98)
            blend = np.column_stack((internal, (1.-mask)*ordinate(ref, internal)+mask*ordinate(fit, internal)))
            ref = np.vstack((ref[ref[:, 0] < .90], blend, fit[fit[:, 0] > .98]))
        sections.append(ref)
    return np.vstack((sections[0][::-1], sections[1][1:]))


def archived_panels():
    source = STUDY / "mh45-contour-xfoil-raw.tar.gz"
    with tarfile.open(source) as stream:
        geometries = {}
        for name in ("raw-160", "raw-240", "kulfan-160", "kulfan-240", "cadd-arclength-160"):
            paths = [f"contour/lift-{re}-{name}/positive-panels.dat" for re in (102100, 203700)]
            panels = [np.loadtxt(io.BytesIO(stream.extractfile(path).read())) for path in paths]
            if not np.array_equal(*panels):
                raise ValueError(f"Panel geometry varies with Reynolds number in {name}")
            if len(panels[0]) != int(name.rsplit("-", 1)[-1]):
                raise ValueError(f"Unexpected panel count for {name}")
            geometries[f"XFOIL panels {name}"] = panels[0]
        refined = "contour/lift-102100-cadd-arclength-160/positive-refined-buffer.dat"
        geometries["XFOIL CADD buffer"] = np.loadtxt(io.BytesIO(stream.extractfile(refined).read()))
        for name in ("raw-160", "kulfan-160"):
            path = f"contour/lift-102100-{name}/section.dat"
            geometries[f"XFOIL input {name}"] = np.loadtxt(io.BytesIO(stream.extractfile(path).read()), skiprows=1)
    return geometries, sha256(source)


def save_plots(output, profiles):
    fig, axes = plt.subplots(2, 2, figsize=(11., 7.4), layout="constrained")
    names = ("CMM midspan", "UIUC nominal", "NeuralFoil shared fit",
             "XFOIL panels raw-160", "XFOIL panels raw-240", "XFOIL panels kulfan-160")
    for name in names:
        points = profiles[name]
        is_panel = name.startswith("XFOIL panels")
        for ax in (axes[0, 0], axes[0, 1], axes[1, 0]):
            ax.plot(*points.T, label=name, lw=1.1, marker="." if is_panel else None, ms=2.5,
                    linestyle=":" if is_panel else "-")
    for ax, label in zip(axes.ravel()[:3], ("Full profile", "Leading edge", "Trailing edge"), strict=True):
        ax.set_title(label)
        ax.set_xlabel("x/c")
        ax.set_ylabel("z/c")
        ax.grid(alpha=.22)
    axes[0, 0].axis("equal")
    axes[0, 1].set(xlim=(-.0005, .016), ylim=(-.019, .020))
    axes[1, 0].set(xlim=(.93, 1.001), ylim=(-.007, .008))
    for name in names[1:]:
        x, delta, _ = geometry_effects(profiles[names[0]], profiles[name])
        axes[1, 1].plot(x, delta["thickness"]*CHORD_MM, lw=1.2)
    axes[1, 1].set(title="Thickness difference from CMM", xlabel="x/c", ylabel="Δ thickness (mm)")
    axes[1, 1].grid(alpha=.22)
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc="outside lower center", ncol=3, fontsize=8.5)
    fig.savefig(output / "contour-overlays.png", dpi=175)
    plt.close(fig)


def run(pdf, poppler, output):
    ref = recover_appendix(pdf, poppler)
    if len(ref) != 86 or not np.array_equal(ref, np.loadtxt(SOURCES / "mh45-as-built.dat", skiprows=1)):
        raise ValueError("Independent Appendix A extraction differs from archived coordinates")
    nominal_path = SOURCES / "mh45-nominal.dat"
    if sha256(nominal_path) != SOURCE_HASHES["mh45-nominal.dat"]:
        raise ValueError("Unexpected UIUC nominal contour")
    fitted, normalize = kulfan_in_original_frame(asb.Airfoil("MH45", coordinates=ref))
    panels, archive_hash = archived_panels()
    profiles = {"CMM midspan": ref, "UIUC nominal": np.loadtxt(nominal_path, skiprows=1),
                "NeuralFoil shared fit": fitted.coordinates, **panels}
    profiles.update({label: region_variant(ref, fitted.coordinates, nose, trailing)
                     for label, nose, trailing in (("nose-only", True, False), ("trailing-edge-only", False, True),
                                                   ("nose-and-trailing-edge", True, True))})
    output.mkdir(parents=True, exist_ok=True)
    with (output / "contour-points.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("profile", "index", "x_c", "z_c", "x_mm_nominal", "z_mm_nominal"))
        for name, points in profiles.items():
            for i, (x, z) in enumerate(points):
                writer.writerow((name, i, x, z, x*CHORD_MM, z*CHORD_MM))
    results, metrics = {}, {}
    with (output / "contour-differences.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("profile", "relative_to", "x_c", "upper_delta_mm", "lower_delta_mm",
                         "thickness_delta_mm", "camber_delta_mm"))
        for name, points in profiles.items():
            x, deltas, summary = geometry_effects(ref, points)
            results[name] = summary
            metrics[name] = nominal_metrics(points, CHORD_MM)
            for station, row in zip(x, zip(*deltas.values(), strict=True), strict=True):
                writer.writerow((name, "CMM midspan", station, *(x*CHORD_MM if np.isfinite(x) else "" for x in row)))
    fields = ("te_vertical_gap_mm", "max_thickness_mm", "max_camber_mm")
    for name, row in metrics.items():
        results[name]["signed_scalar_delta_mm"] = {field: row[field]-metrics["CMM midspan"][field] for field in fields}
        results[name]["signed_le_radius_delta_mm_by_window_xc"] = {
            window: estimate["radius_mm"]-metrics["CMM midspan"]["circle_fit_by_window_xc"][window]["radius_mm"]
            for window, estimate in row["circle_fit_by_window_xc"].items()
            if "radius_mm" in estimate and "radius_mm" in metrics["CMM midspan"]["circle_fit_by_window_xc"][window]}
    write_json(output / "geometry.json", dict(
        specimen="Charles Fox smooth clean MH45", reference="Appendix A CMM midspan contour",
        nominal_chord_mm=CHORD_MM, nominal_span_mm=SPAN_MM, specified_dimensional_tolerance_mm=.396875,
        approximate_rectangular_area_m2=CHORD_MM*SPAN_MM/1e6, specimen_alpha_zero_measurement=None,
        printed_coordinate_step_xc=1e-5, local_cmm_uncertainty=None, cmm_spanwise_survey=None,
        sources=dict(pdf_sha256=PDF_HASH, nominal_sha256=sha256(nominal_path), native_archive_sha256=archive_hash),
        archive_exact_match_at_printed_precision=True, kulfan_normalization=normalize,
        prediction_scope="2D section; neither endplates nor measured spanwise variation in the solver geometry",
        metrics=metrics, differences=results))
    save_plots(output, profiles)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--poppler", default="pdftotext")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    run(args.pdf, args.poppler, args.out)


if __name__ == "__main__":
    main()
