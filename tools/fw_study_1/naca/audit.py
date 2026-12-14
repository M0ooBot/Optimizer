"""Independently reconstruct TN 2284 planforms and compare frozen solver geometry."""

import argparse
import csv
from dataclasses import dataclass
import io
import re
from pathlib import Path
import sys
import tarfile
from xml.etree import ElementTree
import zipfile

import aerosandbox as asb
import matplotlib.pyplot as plt
import numpy as np
from scipy.optimize import brentq

from tools.aero29.baseline.freeze import sha256, write_json
from tools.aero29.sections.benchmark import write_csv
from tools.aero29.sections.contour import kulfan_in_original_frame
from tools.fw_study_1.mh45.audit import nominal_metrics, ordinate, surfaces

FT = .3048
ROOT = Path(__file__).resolve().parents[3]
STUDY = ROOT / "docs/studies/fw3-issue-28"
TUNNEL = STUDY / "tunnel"
PDF_HASH = "fb27f3c2b44a356ad9a7ec2d4fbd4b9e34f93da360ff144a62faa77cb0e8baec"
FOIL_SHA = "cf48ed01f45e2d1d6c5d67a511dd44fefcede3f011c4d5925411165fed3ee0c5"
sys.path.insert(0, str(ROOT / "tools/aero29/adapters"))

from common import Geometry  # noqa: E402
from vsm_probe import VsmProbe  # noqa: E402


@dataclass(frozen=True)
class FigureRow:
    model: str
    semispan: float
    semiarea: float
    root: float
    tip: float
    mac: float
    ar: float
    reynolds: int = 0


UNSWEPT = {
    "C": FigureRow("C", 3.33, 4.22, 1.587, .949, 1.295, 5.25),
    "D": FigureRow("D", 2.71, 3.56, 1.587, 1.078, 1.349, 4.13),
    "E": FigureRow("E", 2.17, 2.73, 1.487, 1.078, 1.294, 3.45),
}
MATCH = {
    0: FigureRow("E", 2.17, 2.73, 1.487, 1.078, 1.294, 3.45, 1_490_000),
    35: FigureRow("D", 2.40, 3.39, 1.843, 1.281, 1.579, 3.40, 1_820_000),
    45: FigureRow("C", 2.59, 3.96, 2.088, 1.300, 1.725, 3.39, 1_990_000),
}


def nominal_foil():
    path = TUNNEL / "n64212.dat"
    if sha256(path) != FOIL_SHA:
        raise ValueError("NACA nominal section differs")
    sections = re.split(r"\n\s*\n", path.read_text(encoding="ascii").strip())
    upper, lower = (np.loadtxt(io.StringIO(section)) for section in sections[-2:])
    if upper.shape != lower.shape or tuple(upper.shape) != (26, 2):
        raise ValueError("Need both complete coordinate columns")
    return np.r_[upper[::-1], lower[1:]]


def rotate(points, pivot, sweep):
    c, s = np.cos(np.deg2rad(sweep)), np.sin(np.deg2rad(sweep))
    return (points-[pivot, 0.]) @ np.array([[c, -s], [s, c]]) + [pivot, 0.]


def polygon_area(poly):
    x, y = poly.T
    return abs(x @ np.roll(y, -1) - y @ np.roll(x, -1))/2


def sharp_edges(row, station):
    chord = row.root + (row.tip-row.root)*np.asarray(station)/row.semispan
    return -.25*chord, .75*chord


def unrotated_polygon(row, extension=0.):
    def outline(ymax):
        tip_chord = sharp_edges(row, ymax)[1] - sharp_edges(row, ymax)[0]
        rounding_start = ymax - .2*tip_chord
        fraction = np.linspace(0., 1., 801)[:, None]
        curves = []
        for side, inward in ((0, 1.), (1, -1.)):
            a = np.array([sharp_edges(row, rounding_start)[side], rounding_start])
            b = np.array([sharp_edges(row, ymax)[side], ymax])
            c = b + [.4*tip_chord*inward, 0.]
            quadrant = (1-fraction)**2*a + 2*fraction*(1-fraction)*b + fraction**2*c
            curves.append(np.r_[[[sharp_edges(row, extension)[side], extension]], quadrant])
        return np.r_[curves[0], curves[1][::-1]]

    # The missing corner area equals the area beyond the nominal station.
    extension_le, extension_te = sharp_edges(row, extension)
    equivalent_sharp = (extension_te-extension_le+row.tip)*(row.semispan-extension)/2
    physical_end = brentq(lambda yy: polygon_area(outline(yy))-equivalent_sharp,
                          row.semispan, row.semispan+.3*row.tip)
    return outline(physical_end)


def rotated_polygon(row, sweep, extend):
    pivot = .13*row.root
    shape = unrotated_polygon(row, extension=-1.5 if extend else 0.)
    return rotate(shape, pivot, sweep)


def cuts(outline, stations, root_offset=0.):
    first = outline
    last = np.roll(outline, -1, axis=0)
    out = []
    for y in stations:
        chosen = (first[:, 1] > y) != (last[:, 1] > y)
        a, b = first[chosen], last[chosen]
        if len(a) != 2:
            raise ValueError(f"Expected two perimeter crossings for y={y}, got {len(a)}")
        x = a[:, 0]+(y-a[:, 1])*(b[:, 0]-a[:, 0])/(b[:, 1]-a[:, 1])-root_offset
        out.append([y, x.min(), x.max()])
    return np.asarray(out)


def reconstructed(sweep):
    condition = MATCH[sweep]
    original = UNSWEPT[condition.model]
    polygon = rotated_polygon(original, sweep, extend=sweep != 0)
    maximum = polygon[:, 1].max()
    root_offset = cuts(polygon, [0.])[0, 1]
    below = rotated_polygon(original, sweep, extend=False)
    return original, polygon, below, maximum, root_offset


def streamwise_foil(original, sweep, y_m, foil, original_max_y):
    """Slice the tapered straight-region loft after rotation, with known support only."""
    c, s = np.cos(np.deg2rad(sweep)), np.sin(np.deg2rad(sweep))
    pivot = .13*original.root
    taper = (original.root-original.tip)/original.semispan
    f = foil[:, 0]-.25
    y = (y_m/FT+s*(f*original.root-pivot))/(c+s*f*taper)
    c_local = original.root - taper*y
    rounding_start = original_max_y - .2*(original.root-taper*original_max_y)
    if y.min() < -1e-10 or y.max() >= rounding_start:
        return None
    x0 = f*c_local
    x = (x0-pivot)*c+y*s+pivot
    xref = x.max()-x.min()
    return np.column_stack(((x-x.min())/xref, foil[:, 1]*c_local/xref))


def read_avl(condition, archive):
    loc = f"naca-models/TN2284-{condition:02d}-avl/wing.avl"
    text = archive.extractfile(loc).read().decode()
    section = re.findall(r"SECTION\s+#.*\n([^\n]+)", text)
    right = np.array([[float(v) for v in row.split()[:7]] for row in section[:len(section)//2]])
    cref = next(row for row in text.splitlines() if row.startswith("#Sref"))
    refs = [float(v) for v in text.splitlines()[text.splitlines().index(cref)+1].split()]
    xref = float(text.split("#Xref")[1].splitlines()[1].split()[0])
    le, y, _, chord, twist = right[:, :5].T
    coords = np.column_stack((y, le, le+chord))
    foils = [np.loadtxt(io.BytesIO(archive.extractfile(f"{loc}.af{i}").read()), skiprows=1)
             for i in range(len(right))]
    return coords, twist, refs, xref, foils


def read_flow(condition, archive, mode):
    stem = f"naca-broad-audited/flow5-TN2284-{condition:02d}-{mode}/"
    xml = ElementTree.fromstring(archive.read(stem+"plane.xml"))
    sections = xml.findall("./Plane/wing/Sections/Section")
    y, le, c, twist, ny, nx = (np.asarray([float(row.findtext(field)) for row in sections]) for field in
        ("y_position", "xOffset", "Chord", "Twist", "y_number_of_panels", "x_number_of_panels"))
    foils = [np.loadtxt(io.BytesIO(archive.read(stem+"foils/"+row.findtext("Right_Side_FoilName")+".dat")),
                        skiprows=1) for row in sections]
    return np.column_stack((y, le, le+c)), twist, ny, nx, foils


def reference_integrals(rows):
    y, le, te = rows.T
    chord = te-le
    qc = le+.25*chord
    dy = np.diff(y)
    c0, c1 = chord[:-1], chord[1:]
    q0, q1 = qc[:-1], qc[1:]
    area = np.sum(dy*(c0+c1)/2)
    moment = np.sum(dy*(2*q0*c0+q0*c1+q1*c0+2*q1*c1)/6)
    mac = np.sum(dy*(c0*c0+c0*c1+c1*c1)/3)/area
    return dict(area_m2=float(2*area), span_m=float(2*y[-1]), mac_m=float(mac), datum_xqc_m=float(moment/area))


def sample_nodes(coords, y):
    original, le, te = coords.T
    return np.column_stack((np.interp(y, original, le, left=np.nan, right=np.nan),
                            np.interp(y, original, te, left=np.nan, right=np.nan)))


def geometry_rows(case, name, base, model, stations, chord_deg=0.):
    for y, ref, row in zip(stations, sample_nodes(base, stations), sample_nodes(model, stations), strict=True):
        magnitudes = dict(le=row[0], te=row[1], chord=row[1]-row[0], qc=.75*row[0]+.25*row[1])
        target = dict(le=ref[0], te=ref[1], chord=ref[1]-ref[0], qc=.75*ref[0]+.25*ref[1])
        supported = np.isfinite(ref).all() and np.isfinite(row).all()
        result = dict(case=case, geometry=name, station_m=float(y), coverage="common" if supported else "outside_common")
        for k, value in magnitudes.items():
            result[f"{k}_m"] = float(value) if np.isfinite(value) else None
            result[f"{k}_delta_mm"] = float(1000*(value-target[k])) if supported else None
        if supported:
            result["chord_delta_local_c"] = (magnitudes["chord"]-target["chord"])/target["chord"] if target["chord"] > 1e-8 else None
            local_sweeps = []
            for arr in (base, model):
                stencil = np.clip([y-.001, y+.001], arr[0, 0], arr[-1, 0])
                edges = sample_nodes(arr, stencil)
                qc = .75*edges[:, 0]+.25*edges[:, 1]
                local_sweeps.append(float(np.rad2deg(np.arctan2(np.diff(qc)[0], np.diff(stencil)[0]))))
            result["qc_sweep_deg"] = local_sweeps[1]
            result["qc_sweep_delta_deg"] = local_sweeps[1]-local_sweeps[0]
            result["twist_deg"] = result["twist_delta_deg"] = chord_deg
        yield result


def lattice_modes(case, coords, foil, sref, cref, bref, datum):
    y, x, te_x = coords.T
    zeros = np.zeros_like(x)
    le, te = np.column_stack((x, y, zeros)), np.column_stack((te_x, y, zeros))
    wing = asb.Wing(name=case, symmetric=True,
                   xsecs=[asb.WingXSec(xyz_le=lead, chord=chord,
                                       airfoil=asb.Airfoil("NACA", coordinates=foil))
                          for lead, chord in zip(le, te_x-x, strict=True)])
    ll = wing.subdivide_sections(ratio=16, spacing_function=asb.numpy.cosspace)
    p, faces = ll.mesh_thin_surface(method="quad", chordwise_resolution=1, add_camber=False)
    ll_foil = ll.xsecs[0].airfoil.blend_with_another_airfoil(ll.xsecs[1].airfoil, blend_fraction=.5).coordinates
    native = Geometry(case, le, te, te_x-x, zeros, np.repeat(foil[None, :, :], len(y), axis=0),
                      sref, cref, bref, FOIL_SHA)
    vsm = VsmProbe(native, None, 32, (datum, 0, 0))
    records = []
    for model, vertices in (("LL", p[faces]), ("VSM", np.asarray([
        [a.LE_point, a.TE_point, b.TE_point, b.LE_point] for a, b in
        zip(vsm.body.wings[0].sections[:-1], vsm.body.wings[0].sections[1:])]))):
        for i, vs in enumerate(vertices):
            for j, (xv, yv, zv) in enumerate(vs):
                records.append(dict(case=case, solver=model, panel=i, vertex=j, x_m=xv, y_m=yv, z_m=zv))
    dimensions = dict(LL_panels=len(faces), VSM_panels=len(vsm.y),
                      VSM_max_effective_chord_reduction=float(np.max(vsm.chord_geometric-vsm.chord)),
                      VSM_max_quarter_chord_geometry_shift_m=float(np.max(
                          np.abs(vsm.qc[:, 0]-np.interp(abs(vsm.y), y, x+.25*(te_x-x))))))
    return records, dimensions, ll_foil


def audit_case(sweep, nominal, avl, flow):
    case = f"TN2284-{sweep:02d}"
    match = MATCH[sweep]
    original, polygon, without, end, root = reconstructed(sweep)
    span_nodes = np.linspace(0., end-1e-8, 1201)
    baseline = cuts(polygon, span_nodes, root)*FT
    clipped = cuts(without, span_nodes, root)*FT
    archived, twist, reference, datum, avl_foils = read_avl(sweep, avl)
    with (TUNNEL / "naca-geometry.csv").open(newline="", encoding="utf-8") as stream:
        adapter_data = [entry for entry in csv.DictReader(stream) if entry["case"] == case]
    adapter_rows = np.asarray([[float(entry[key]) for key in ("y_m", "x_le_m", "chord_m")] for entry in adapter_data])
    adapter_rows[:, 2] += adapter_rows[:, 1]
    flow_thin, thin_twist, thin_ny, thin_nx, flow_thin_foils = read_flow(sweep, flow, "thin-inviscid")
    flow_thick, thick_twist, thick_ny, thick_nx, flow_thick_foils = read_flow(sweep, flow, "thick-inviscid")
    foil = nominal*[1., np.cos(np.deg2rad(sweep))]
    if np.any(twist) or np.any(thin_twist) or np.any(thick_twist):
        raise ValueError("Unexpected twist requires transformed profiles")
    panels, mesh, ll_foil = lattice_modes(case, adapter_rows, foil, *reference, datum)
    partial = [("drawing reconstruction", baseline), ("drawing without root filler", clipped),
               ("archived LL/VSM/MachUpX adapter input", adapter_rows), ("archived native AVL", archived),
               ("archived flow5 thin input", flow_thin),
               ("archived flow5 thick input", flow_thick)]
    if not sweep:
        cut_y = UNSWEPT["D"].semispan-original.semispan
        larger_shape = unrotated_polygon(UNSWEPT["D"])
        shift_x = cuts(larger_shape, [cut_y])[0, 1]
        available_end = float(larger_shape[:, 1].max())-1e-8
        sliced = cuts(larger_shape, np.linspace(cut_y, available_end, len(span_nodes)), shift_x)*FT
        sliced[:, 0] -= cut_y*FT
        partial.append(("drawing E cut from D", sliced))
    stations = np.unique(np.r_[np.linspace(0., max(archived[-1, 0], baseline[-1, 0]), 401),
                               adapter_rows[:, 0], archived[:, 0], flow_thin[:, 0], flow_thick[:, 0], match.semispan*FT])
    rows = [row for name, form in partial[1:] for row in geometry_rows(case, name, baseline, form, stations)]
    x_nominal = original.semispan
    physical_tip = float(np.max(unrotated_polygon(original)[:, 1]))
    profile_rows, visual, profile_points = [], {}, []
    historic_span = match.semispan*FT
    profile_stations = np.unique(np.r_[np.array([.0, .15, .35, .55, .75, .92, .99])*historic_span,
                                      archived[:, 0]])
    vsm_fit, _ = kulfan_in_original_frame(asb.Airfoil("shared VSM input", coordinates=foil))
    ll_fit, _ = kulfan_in_original_frame(asb.Airfoil("shared LL input", coordinates=ll_foil))
    for y in profile_stations:
        eta = y/historic_span
        physical = streamwise_foil(original, sweep, y, nominal, physical_tip)
        model_x = sample_nodes(archived, [y])[0]
        inlet_chord = float(np.diff(model_x)[0])
        shapes = {"adapter cosine approximation": foil, "LL blended polar input": ll_foil,
                  "VSM NeuralFoil fit": vsm_fit.coordinates, "LL NeuralFoil fit": ll_fit.coordinates}
        native_chords = {}
        for label, ribs, native in (("AVL AFIL", archived, avl_foils), ("flow5 thick input", flow_thick, flow_thick_foils),
                                    ("flow5 thin input", flow_thin, flow_thin_foils)):
            i = int(np.argmin(abs(ribs[:, 0]-y)))
            if abs(ribs[i, 0]-y) <= 1e-7 or all(np.array_equal(native[0], section) for section in native):
                shapes[label] = native[i]
                native_chords[label] = float(np.diff(sample_nodes(ribs, [np.clip(y, ribs[0, 0], ribs[-1, 0])])[0])[0])
        if physical is not None:
            shapes = {"drawing oblique slice": physical, **shapes}
            if np.isclose(eta, .35):
                visual = shapes
        for label, section in shapes.items():
            chord = float(np.diff(sample_nodes(baseline, [y])[0])[0]) if label == "drawing oblique slice" else (
                native_chords.get(label, inlet_chord))
            if not np.isfinite(chord):
                continue
            properties = nominal_metrics(section, 1000*chord)
            radius = properties["circle_fit_by_window_xc"][.015].get("radius_mm")
            profile_points.extend(dict(case=case, station_m=y, profile=label, vertex=i, x_c=x, z_c=z,
                                       x_local_mm=1000*x*chord, z_local_mm=1000*z*chord)
                                  for i, (x, z) in enumerate(section))
            profile_rows.append(dict(case=case, eta=eta, requested_station_m=y,
                                     evaluated_station_m=y,
                                     profile=label, status="geometric approximation", local_chord_mm=1000*chord,
                                     leading_radius_mm=radius, te_gap_mm=properties["te_vertical_gap_mm"],
                                     max_camber_mm=properties["max_camber_mm"],
                                     max_thickness_mm=properties["max_thickness_mm"],
                                     max_camber_at_xc=properties["max_camber_location_xc"],
                                     max_thickness_at_xc=properties["max_thickness_location_xc"]))
        if physical is None:
            profile_rows.append(dict(case=case, eta=eta, requested_station_m=y, profile="drawing oblique slice",
                                     status="unknown filler or rounded tip thickness"))
    for candidate in profile_rows:
        if candidate.get("status") != "geometric approximation":
            continue
        source = next((row for row in profile_rows if row["eta"] == candidate["eta"]
                       and row["profile"] == "drawing oblique slice" and "local_chord_mm" in row), None)
        if source and abs(source["evaluated_station_m"]-candidate["evaluated_station_m"]) < 1e-9:
            for key in ("leading_radius_mm", "te_gap_mm", "max_camber_mm", "max_thickness_mm"):
                a, b = candidate[key], source[key]
                candidate[f"{key}_signed_delta"] = a-b if a is not None and b is not None else None
    reference_dimensions = dict(nasa_area_m2=2*match.semiarea*FT**2, nasa_area_equivalent_span_m=2*match.semispan*FT,
                                nasa_mac_m=match.mac*FT, nasa_root_mm=1000*match.root*FT, nasa_tip_mm=1000*match.tip*FT,
                                nasa_ar=match.ar, nasa_mach=None, nasa_re=match.reynolds,
                                projected_root_le_from_unswept_quarter_m=float(root*FT),
                                original_avl_reference=list(reference), original_blind_avl_datum_x_m=datum,
                                corrected_avl_datum_x_m=reference_integrals(adapter_rows)["datum_xqc_m"],
                                max_native_avl_deck_rounding_difference_m=float(np.max(abs(archived-adapter_rows))),
                                machupx_final_internal_geometry="unextracted; exact adapter inputs retained",
                                mount="tunnel-floor rotation about 38% of unswept root chord",
                                root_filler_delta_half_area_m2=float((reference_integrals(baseline)["area_m2"]-
                                                                     reference_integrals(clipped)["area_m2"])/2),
                                streamwise_root_definition_mm=1000*float(baseline[0, 2]-baseline[0, 1]),
                                unrotated_equivalent_span_ft=x_nominal, unrotated_true_span_ft=physical_tip,
                                flow5_thin_spanwise_counts=thin_ny.astype(int).tolist(),
                                flow5_thin_chordwise_counts=thin_nx.astype(int).tolist(),
                                flow5_thick_spanwise_counts=thick_ny.astype(int).tolist(),
                                flow5_thick_chordwise_counts=thick_nx.astype(int).tolist(), **mesh)
    global_stats = {name: reference_integrals(form) for name, form in partial}
    details = {}
    for name, stats in global_stats.items():
        considered = [row for row in rows if row.get("geometry") == name and row["coverage"] == "common"]
        details[name] = dict(**stats, extrema={})
        for field in ("le_delta_mm", "te_delta_mm", "chord_delta_mm", "qc_delta_mm", "qc_sweep_delta_deg"):
            if considered:
                winner = max(considered, key=lambda row: abs(row[field]))
                details[name]["extrema"][field] = [winner[field], winner["station_m"]]
    return case, partial, rows, panels, profile_rows, visual, profile_points, reference_dimensions, details


def plot(output, results):
    fig, axes = plt.subplots(2, 3, figsize=(13., 7.2), layout="constrained")
    for i, (case, variants, _, _, _, visual, _, reference, _) in enumerate(results):
        ax = axes[0, i]
        for name, coordinates in variants:
            show = name in {"drawing reconstruction", "drawing without root filler", "archived native AVL"}
            if not show:
                continue
            y, le, te = coordinates.T
            entry, = ax.plot(y, le, label=name)
            ax.plot(y, te, color=entry.get_color())
            ax.plot([y[-1], y[-1]], [le[-1], te[-1]], color=entry.get_color())
            ax.plot(y, .75*le+.25*te, linestyle=":", color=entry.get_color(), alpha=.8)
        ax.axvline(reference["nasa_area_equivalent_span_m"]/2, color=".35", ls="--", lw=1.1, label="Published semispan")
        ax.set(xlabel="Distance from floor (m)", ylabel="Distance aft (m)", title=f"{case} planform")
        ax.set_aspect("equal", adjustable="datalim")
        ax.grid(alpha=.23)
        for name in ("drawing oblique slice", "adapter cosine approximation", "AVL AFIL", "VSM NeuralFoil fit"):
            if name in visual:
                axes[1, i].plot(*visual[name].T, label=name)
        axes[1, i].set(xlabel="x/c", ylabel="z/c", title="Section at 35% reference semispan",
                       xlim=(-.025, 1.025), ylim=(-.057, .079))
        axes[1, i].grid(alpha=.23)
    axes[0, 0].legend(fontsize=7.5)
    axes[1, 0].legend(fontsize=7.5)
    fig.savefig(output / "geometry-overlays.png", dpi=175)
    plt.close(fig)


def run(pdf, output):
    if sha256(pdf) != PDF_HASH:
        raise ValueError("Unexpected TN 2284 PDF")
    avl_path = TUNNEL / "naca-raw.tar.gz"
    flow_path = STUDY / "adapters/sweeps/native-logs-and-inputs.zip"
    with tarfile.open(avl_path) as avl, zipfile.ZipFile(flow_path) as flow:
        results = [audit_case(sweep, nominal_foil(), avl, flow) for sweep in MATCH]
    output.mkdir(parents=True, exist_ok=True)
    for file, index in (("station-deltas.csv", 2), ("thin-lattice-vertices.csv", 3), ("section-metrics.csv", 4),
                        ("section-coordinates.csv", 6)):
        write_csv(output / file, [row for result in results for row in result[index]])
    plot(output, results)
    report = {record[0]: dict(reference=record[-2], representations=record[-1]) for record in results}
    sources = dict(pdf_sha256=PDF_HASH, foil_sha256=FOIL_SHA, avl_archive_sha256=sha256(avl_path),
                   archived_adapter_coordinates_sha256=sha256(TUNNEL / "naca-geometry.csv"),
                   native_flow5_archive_sha256=sha256(flow_path))
    write_json(output / "geometry.json", dict(cases=report, sources=sources,
                section_tables="specified designation plus nominal coordinates, no measured sections",
                rounding_resolution=dict(semispan_and_semiarea=.01, chords=.001, angles_degrees=1),
                geometry_only=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.pdf, args.out)


if __name__ == "__main__":
    main()
