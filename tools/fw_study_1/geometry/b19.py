"""G01–G04 frozen B19 geometry audit. No aerodynamic computations."""

from argparse import ArgumentParser
import csv
from dataclasses import dataclass
import gzip
import hashlib
from io import StringIO
import json
from pathlib import Path
import tarfile
import xml.etree.ElementTree as ET
import zipfile

from ..replay.run import environment, write_json

import aerosandbox as asb
import aerosandbox.numpy as asb_np
import numpy as np

from common import B19_SHA, b19_geometry, span_nodes
from planeopt.mvp_candidate import read_candidate
from run_python import CRUISE_COMMAND, CRUISE_REFERENCE
from tools.aero29.sections.contour import kulfan_in_original_frame
from vsm_probe import VsmProbe

SOURCE = Path("docs/studies/fw3-issue-28")
X_GRID = np.linspace(0, 1, 401)
GEOMETRY_COLUMNS = ("chord_mm", "twist_deg", "qc_sweep_deg", "le_x_mm", "le_z_mm",
                    "qc_x_mm", "qc_y_mm", "qc_z_mm", "te_x_mm", "te_y_mm", "te_z_mm")
SHAPE_COLUMNS = ("nose_radius", "te_gap", "thickness", "camber")


def to_xyz(source):
    """WingBuilder -Z forward-to-aft, -X left-to-right and +Y up, in metres."""
    return np.asarray(source)[..., [2, 0, 1]] * [-0.001, -0.001, 0.001]


def interp(x_target, x, values):
    values = np.asarray(values)
    flat = values.reshape(len(x), -1)
    return np.column_stack([np.interp(x_target, x, col) for col in flat.T]).reshape(
        len(x_target), *values.shape[1:],
    )


@dataclass
class Shape:
    name: str
    le: np.ndarray
    te: np.ndarray
    profiles: list
    span_station: np.ndarray
    note: str

    @property
    def qc(self):
        return 0.75 * self.le + 0.25 * self.te


def frozen(bundle):
    source_path = bundle / "sections.json"
    if hashlib.sha256(source_path.read_bytes()).hexdigest() != B19_SHA:
        raise ValueError("Use the frozen B19 sections")
    manifest = json.loads((bundle / "candidate.json").read_bytes())
    data = json.loads(source_path.read_bytes())
    main = data[manifest["wing_key"]]
    fin = data[manifest["tip_fin"]["sections_key"]]
    shapes = {}
    for name, section_rows in (("bare", main), ("finned", main + fin[1:])):
        rows = [row for _, row in section_rows]
        le = to_xyz([r["le_mm"] for r in rows]) + manifest["datum_offset_xyz_m"]
        chord = np.asarray([r["chord_mm"] for r in rows])
        te = le + chord[:, None] * to_xyz([r["chord_axis"] for r in rows])
        shapes[name] = Shape(f"frozen_{name}", le, te, [r["profile"] for r in rows], le[:, 1],
                             "Specified original light export, starboard")
    return manifest, shapes


def from_wing(name, wing, note):
    le = np.array([s.xyz_le for s in wing.xsecs])
    te = np.array([wing._compute_xyz_of_WingXSec(i, 1, 0) for i in range(len(le))])
    return Shape(name, le, te, [s.airfoil.coordinates for s in wing.xsecs], le[:, 1], note)


def vector_sweep(vectors):
    return np.rad2deg(np.arctan2(vectors[..., 0], np.linalg.norm(vectors[..., 1:], axis=-1)))


def sweep_at(shape, y):
    # Common chord-anchor secant at knots avoids comparing right and left
    # slopes by accident when one station is rounded in a deck or XML.
    stations = shape.span_station
    lo = np.maximum(stations[0], y - 0.00025)
    hi = np.minimum(stations[-1], y + 0.00025)
    return vector_sweep(interp(hi, stations, shape.qc) - interp(lo, stations, shape.qc))


def line_metrics(le, te, qc, sweep):
    c = te - le
    theta = np.rad2deg(np.arctan2(-c[:, 2], c[:, 0]))
    return np.column_stack((np.linalg.norm(c, axis=1) * 1000, theta, sweep,
                            1000 * le[:, [0, 2]], 1000 * qc, 1000 * te))


def line_comparison(shape, reference, *, y=None, le=None, te=None, qc=None, sweep=None):
    y = shape.span_station if y is None else np.asarray(y)
    within = (y >= reference.span_station[0] - 1e-8) & (y <= reference.span_station[-1] + 1e-8)
    y = y[within]
    left = reference.span_station
    expected = line_metrics(interp(y, left, reference.le), interp(y, left, reference.te),
                            interp(y, left, reference.qc), sweep_at(reference, y))
    if le is None:
        right = shape.span_station
        le, te, qc = (interp(y, right, coords) for coords in (shape.le, shape.te, shape.qc))
        sweep = sweep_at(shape, y)
    else:
        le, te, qc, sweep = (a[within] for a in (le, te, qc, sweep))
    model = line_metrics(le, te, qc, sweep)
    rows = []
    for ys, a, b in zip(y, expected, model, strict=True):
        row = dict(reference=reference.name, representation=shape.name, y_mm=ys * 1000)
        for k, value, predicted in zip(GEOMETRY_COLUMNS, a, b, strict=True):
            row.update({f"frozen_{k}": value, f"represented_{k}": predicted, f"delta_{k}": predicted - value})
        row["delta_chord_over_local_c"] = row["delta_chord_mm"] / row["frozen_chord_mm"]
        rows.append(row)
    return rows


def surfaces(profile, x=X_GRID):
    coordinates = np.asarray(profile)
    nose = int(np.argmin(coordinates[:, 0]))
    upper = coordinates[:nose + 1][::-1]
    lower = coordinates[nose:]
    u = np.interp(x, upper[:, 0], upper[:, 1])
    l = np.interp(x, lower[:, 0], lower[:, 1])
    return u, l


def shape_metrics(profile, nose_x_limit=0.005):
    normalized = asb.Airfoil(coordinates=np.asarray(profile)).normalize().coordinates
    upper, lower = surfaces(normalized)
    nose = normalized[normalized[:, 0] <= nose_x_limit]
    # A common x/c window, Euclidean circle residual and no fit on sparsely sampled noses.
    radius = residual = None
    if len(nose) >= 5:
        x, z = nose.T
        xc, zc, rhs = np.linalg.lstsq(np.c_[2 * x, 2 * z, np.ones(len(x))],
                                    x**2 + z**2, rcond=None)[0]
        r2 = rhs + xc**2 + zc**2
        if r2 > 0:
            radius = np.sqrt(r2)
            residual = np.sqrt(np.mean((np.hypot(x - xc, z - zc) - radius) ** 2))
    thickness, camber = upper - lower, (upper + lower) / 2
    return dict(nose_radius=radius, nose_rms=residual, nose_samples=len(nose),
                te_gap=normalized[0, 1] - normalized[-1, 1], thickness=max(thickness),
                camber=camber[np.argmax(np.abs(camber))],
                thickness_at=X_GRID[np.argmax(thickness)], camber_at=X_GRID[np.argmax(np.abs(camber))])


def polar_fit(airfoil):
    fit, transform = kulfan_in_original_frame(airfoil, points_per_side=241)
    return fit.coordinates, dict(
        delta_rotation_deg=transform["rotation_deg"], scale_factor=transform["scale"],
        translate_x_c=transform["translation_chord"][0], translate_z_c=transform["translation_chord"][1],
    )


def profile_at(shape, y):
    # The frozen export has matching sample order and point count at all stations.
    i = int(np.clip(np.searchsorted(shape.span_station, y, side="right") - 1,
                    0, len(shape.span_station) - 2))
    ys = shape.span_station[i:i + 2]
    f = np.clip((y - ys[0]) / (ys[1] - ys[0]), 0, 1)
    return (1 - f) * np.asarray(shape.profiles[i]) + f * np.asarray(shape.profiles[i + 1])


def section_comparison(name, node, contours, reference, transforms=None):
    rows, raw = [], []
    for i, (y, contour) in enumerate(zip(node, contours, strict=True)):
        if not reference.span_station[0] - 1e-8 <= y <= reference.span_station[-1] + 1e-8:
            continue
        original = profile_at(reference, y)
        expected, actual = map(shape_metrics, (original, contour))
        chord_mm = 1000 * np.linalg.norm(
            interp([y], reference.span_station, reference.te - reference.le)[0]
        )
        row = dict(reference=reference.name, representation=name, y_mm=y * 1000, chord_mm=chord_mm)
        for k, v in expected.items():
            row.update({f"frozen_{k}": v, f"represented_{k}": actual[k]})
            if v is not None and actual[k] is not None:
                row[f"delta_{k}"] = actual[k] - v
                if k in SHAPE_COLUMNS:
                    row[f"delta_{k}_mm"] = (actual[k] - v) * chord_mm
        normalized = [asb.Airfoil(coordinates=np.asarray(p)).normalize().coordinates
                      for p in (original, contour)]
        profile_delta = np.asarray(surfaces(normalized[1])) - np.asarray(surfaces(normalized[0]))
        row["max_surface_normal_delta_mm"] = float(np.max(np.abs(profile_delta)) * chord_mm)
        for label, i in (("upper_te", 0), ("lower_te", -1)):
            row[f"delta_{label}_x_mm"], row[f"delta_{label}_z_mm"] = (
                np.asarray(contour)[i] - original[i]
            ) * chord_mm
        rows.append(row)
        if transforms is not None:
            row.update({f"normalize_{k}": v for k, v in transforms[i].items()})
        raw.append(dict(representation=name, y_mm=y * 1000, represented=contour))
    return rows, raw


def avl_shape(archive, basename, name):
    with tarfile.open(archive) as source:
        path = f"{basename}/wing.avl"
        text = source.extractfile(path).read().decode()
        header, right, _ = text.split("\nSURFACE\n", 2)
        payload = [line.strip() for line in header.splitlines() if line and not line.startswith("#")]
        ref_dimensions = [float(v) for v in payload[3].split()]
        datum = [float(v) for v in payload[4].split()]
        le, chord, incidence, profiles, controls = [], [], [], [], []
        for block in right.split("\nSECTION\n")[1:]:
            lines = [line.strip() for line in block.splitlines() if line and not line.startswith("#")]
            x, y, z, c, twist, *_ = tuple(float(x) for x in lines[0].split())
            le.append([x, y, z])
            # SECTION lists coordinates, chord, incidence and optional span distribution.
            chord.append(c)
            incidence.append(twist)
            foil = Path(lines[lines.index("AFIL") + 1].replace("\\", "/")).name
            with source.extractfile(f"{basename}/{foil}") as stream:
                profiles.append(np.loadtxt(StringIO(stream.read().decode()), skiprows=1))
            controls.extend(dict(y_m=le[-1][1], card=lines[i + 1])
                            for i, key in enumerate(lines) if key == "CONTROL")
        le = np.array(le)
        te = le + np.c_[chord, np.zeros((len(chord), 2))]
        strips_text = source.extractfile(f"{basename}/precise-0.txt").read().decode()
        native = np.asarray([
            [float(v) for v in cells[1:6]]
            for line in strips_text.splitlines() if len(cells := line.split()) == 15 and cells[0].isdigit()
        ])
        native = native[native[:, 1] > 0]
    return (Shape(name, le, te, profiles, le[:, 1], "Actual archived AVL SECTION/AFIL; flat chord baseline"),
            dict(ref_dimensions=ref_dimensions, datum_m=datum, controls=controls,
                 section_incidence_deg=incidence, native_strip_le_chord_area=native))


def flow5_shape(archive, basename):
    with zipfile.ZipFile(archive) as source:
        root = ET.fromstring(source.read(f"{basename}/plane.xml"))
        wing = root.find("./Plane/wing")
        rows = wing.findall("Sections/Section")
        arc, chord, dihedral, twist, x = (
            np.array([float(row.findtext(k)) for row in rows])
            for k in ("y_position", "Chord", "Dihedral", "Twist", "xOffset")
        )
        _, y0, z0 = map(float, wing.findtext("Position").split(","))
        y = y0 + np.r_[0, np.cumsum(np.diff(arc) * np.cos(np.deg2rad(dihedral[:-1])))]
        z = z0 + np.r_[0, np.cumsum(np.diff(arc) * np.sin(np.deg2rad(dihedral[:-1])))]
        # XML anchors are untwisted. Apply the documented rotation about quarter-chord.
        qc = np.c_[x + 0.25 * chord, y, z]
        t = np.deg2rad(twist)
        vector = chord[:, None] * np.c_[np.cos(t), np.zeros_like(t), -np.sin(t)]
        profiles = []
        for row in rows:
            label = row.findtext("Right_Side_FoilName")
            lines = source.read(f"{basename}/foils/{label}.dat").decode()
            profiles.append(np.loadtxt(StringIO(lines), skiprows=1))
    return Shape(basename, qc - vector / 4, qc + vector * 0.75, profiles, y,
                 "Reconstructed XML quarter chord/dihedral/twist and submitted .dat; internal meshed geometry unavailable")


def ll_geometry(wing, n, name):
    # Same ASB mesh inputs as LiftingLine.wing_aerodynamics before influence matrices.
    subdivided = wing.subdivide_sections(ratio=n, spacing_function=asb_np.cosspace)
    coords, faces = subdivided.mesh_thin_surface(method="quad", chordwise_resolution=1, add_camber=False)
    corners = coords[faces[:len(subdivided.xsecs) - 1]]
    profiles = [a.airfoil.blend_with_another_airfoil(b.airfoil, blend_fraction=0.5).coordinates
                for a, b in zip(subdivided.xsecs[:-1], subdivided.xsecs[1:], strict=True)]
    controls = [dict(start_y_m=xsec.xyz_le[1], hinge_fraction=c.hinge_point,
                     deflection_deg=c.deflection, symmetric=c.symmetric)
                for xsec in subdivided.xsecs[:-1] for c in xsec.control_surfaces]
    return from_wing(name, subdivided, "ASB LL meshing and mid-strip airfoil blend, geometry only"), corners, profiles, controls


def centerline(corners):
    le = corners[:, [0, 3], :].mean(axis=1)
    te = corners[:, [1, 2], :].mean(axis=1)
    qc_1 = corners[:, 0] * 0.75 + corners[:, 1] * 0.25
    qc_2 = corners[:, 3] * 0.75 + corners[:, 2] * 0.25
    delta = qc_2 - qc_1
    delta[corners[:, 3, 1] < corners[:, 0, 1]] *= -1
    return le, te, (qc_1 + qc_2) / 2, vector_sweep(delta)


def extremum(rows):
    keys = sorted({k for row in rows for k in row if k.startswith("delta_")})
    results = {}
    for k in keys:
        row = max((r for r in rows if r.get(k) is not None), key=lambda r: abs(r[k]))
        results[k] = dict(signed_value=row[k], abs_value=abs(row[k]), y_mm=row["y_mm"])
    return results


def area_span(shape):
    c = np.linalg.norm(shape.te - shape.le, axis=1)
    # Exact XY polygon area and two chord-times-span rules remain separate.
    poly = np.vstack((shape.le, shape.te[::-1]))
    area_xy = abs(poly[:, 0] @ np.roll(poly[:, 1], 1) - poly[:, 1] @ np.roll(poly[:, 0], 1))
    return dict(xy_polygon_area_m2=area_xy,
                chord_times_projected_span_area_m2=2 * np.trapezoid(c, x=shape.span_station),
                chord_times_yz_arc_area_m2=(c[1:] + c[:-1]) @ np.linalg.norm(
                    np.diff(shape.le[:, 1:], axis=0), axis=1
                ),
                le_span_m=2 * shape.le[-1, 1], qc_span_m=2 * shape.qc[-1, 1],
                te_span_m=2 * shape.te[-1, 1])


def save_csv(path, rows):
    columns = list(dict.fromkeys(k for row in rows for k in row))
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def summary_area(shape, reference):
    a, b = area_span(shape), area_span(reference)
    return dict(reference=b, represented=a, delta={k: a[k] - b[k] for k in a})


def controls_geometry(manifest, candidate, model, output):
    right = manifest["elevons"]["elevon_right"]
    start, end = to_xyz([right["hinge_start_mm"], right["hinge_end_mm"]]) + manifest["datum_offset_xyz_m"]
    wing = candidate.bare_airplane.wings[0]
    hinges = candidate.fw_geometry.hinge_fractions
    rows = []
    for i, (s, h) in enumerate(zip(wing.xsecs, hinges, strict=True)):
        y_m = s.xyz_le[1]
        if h is None:
            continue
        t = (y_m - start[1]) / (end[1] - start[1])
        nominal = start + t * (end - start)
        table_q = float(np.mean(model.hinge))
        vsm = s.xyz_le + table_q * (model.te[i] - s.xyz_le)
        ll = s.xyz_le + h * (model.te[i] - s.xyz_le)
        avl = s.xyz_le + [h * s.chord, 0, 0]
        rows.append(dict(y_mm=y_m * 1000, x_nominal_mm=nominal[0] * 1000, z_nominal_mm=nominal[2] * 1000,
                         production_hinge_fraction=h, pinned_vsm_hinge_fraction=table_q,
                         ll_hinge_distance_mm=np.linalg.norm(ll - nominal) * 1000,
                         avl_flat_hinge_distance_mm=np.linalg.norm(avl - nominal) * 1000,
                         vsm_equivalent_hinge_distance_mm=np.linalg.norm(vsm - nominal) * 1000,
                         vsm_equivalent_hinge_x_delta_mm=(vsm[0] - nominal[0]) * 1000,
                         vsm_equivalent_hinge_z_delta_mm=(vsm[2] - nominal[2]) * 1000))
    save_csv(output / "b19-hinges.csv", rows)
    return dict(right_start_xyz_m=start, right_end_xyz_m=end, end_hinge_fractions=model.hinge,
                right_axis_unit=(end - start) / np.linalg.norm(end - start),
                maximum_pinned_vsm_equivalent_distance_mm=max(r["vsm_equivalent_hinge_distance_mm"] for r in rows),
                pinned_vsm_representation="unchanged coordinates, span mask, one symmetric polar command and mean hinge",
                ll_representation="unchanged thin lattice with interval-start local hinge in the sectional model",
                avl_representation="archived neutral SECTION with incident and CONTROL boundary conditions")


def machupx_archived(path, reference):
    names = {
        "machupx-nonlinear-b19-bare-n32-d0-v9.64944-a4-up": "machupx_archived_bare_neutral",
        "machupx-nonlinear-b19-bare-n32-d4.86756-v9.64944-a4-up": "machupx_archived_bare_cruise",
    }
    rows = []
    with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
        for line in csv.DictReader(stream):
            if (name := names.get(line["id"])) is None or (y := float(line["y"])) < 0:
                continue
            coords = interp([y], reference.span_station, np.c_[reference.qc, reference.te - reference.le])[0]
            metrics = dict(qc_x_mm=(coords[0], float(line["x_qc"])),
                           qc_z_mm=(coords[2], float(line["z_qc"])),
                           chord_mm=(np.linalg.norm(coords[3:]), float(line["chord_geom_m"])))
            row = dict(reference=reference.name, representation=name, y_mm=y * 1000,
                       represented_section_chord_mm=float(line["chord_eff_m"]) * 1000,
                       represented_native_sweep_deg=float(line["sweep_deg"]))
            for key, (frozen_value, native_value) in metrics.items():
                row.update({f"frozen_{key}": 1000 * frozen_value, f"represented_{key}": 1000 * native_value,
                            f"delta_{key}": 1000 * (native_value - frozen_value)})
            rows.append(row)
    return rows


def geometry_plots(output, raw, line, sources):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    fig, axs = plt.subplots(1, 2, figsize=(12, 5), constrained_layout=True)
    labels = {"frozen_finned": "Frozen export + fins", "asb_finned": "AeroSandbox + fins",
              "vsm_bare_32": "VSM 32/half", "f5centre-coarse-n144-c4": "flow5 coarse centre XML",
              "f5centre-dense-n144-c4": "flow5 dense centre XML"}
    for name, label in labels.items():
        shape = sources[name]
        for n, axis in enumerate(axs):
            if n == 0:
                axis.plot(shape.le[:, 1] * 1000, shape.le[:, 0] * 1000, label=label)
                axis.plot(shape.te[:, 1] * 1000, shape.te[:, 0] * 1000, color=axis.lines[-1].get_color())
                axis.plot(shape.qc[:, 1] * 1000, shape.qc[:, 0] * 1000, color=axis.lines[-1].get_color(), alpha=.55)
            else:
                relevant = [r for r in line if r["representation"] == name]
                if relevant:
                    axis.plot([r["y_mm"] for r in relevant], [r["delta_qc_x_mm"] for r in relevant], label=label)
    axs[0].set(xlabel="Span y (mm)", ylabel="Aft station x (mm)", title="Leading edge, quarter chord and trailing edge",
               aspect="equal")
    axs[1].set(xlabel="Span y (mm)", ylabel="Quarter chord x difference (mm)", title="Represented minus frozen",
               xlim=(0, 155))
    for axis in axs:
        axis.grid(alpha=.25)
        axis.legend(fontsize="small")
    fig.savefig(output / "b19-planform.png", dpi=160)
    plt.close(fig)

    fig, axs = plt.subplots(2, 3, figsize=(12, 5.2), constrained_layout=True, sharex="row",
                            gridspec_kw={"height_ratios": [1, 2]})
    section_names = {"frozen_bare": "Frozen", "vsm_bare_kulfan": "NeuralFoil Kulfan",
                     "avl_p03_bare": "AVL input", "f5centre-coarse-n144-c4": "flow5 XML/DAT"}
    for y, col in zip((0, 85, 350), axs.T, strict=True):
        entries = [row for row in raw if row["representation"] in section_names]
        target = {}
        for name, label in section_names.items():
            source = [row for row in entries if row["representation"] == name]
            vals = np.array([surfaces(row["represented"]) for row in source])
            target[name] = interp([y], [row["y_mm"] for row in source], vals)[0]
            upper, lower = target[name]
            item, = col[0].plot(X_GRID, upper, label=label)
            col[0].plot(X_GRID, lower, color=item.get_color())
            if name != "frozen_bare":
                residual = target[name] - target["frozen_bare"]
                col[1].plot(X_GRID, residual[0], color=item.get_color())
                col[1].plot(X_GRID, residual[1], ls="--", color=item.get_color())
        col[0].set(title=f"Matched span station {y} mm", aspect="equal")
        col[1].set(xlabel="x/c")
        for axis in col:
            axis.grid(alpha=.25)
    axs[0, 0].set_ylabel("z/c")
    axs[1, 0].set_ylabel("Surface z/c difference")
    fig.legend(*axs[0, 0].get_legend_handles_labels(), loc="outside upper center", ncols=4, fontsize=9)
    fig.savefig(output / "b19-contours.png", dpi=170)
    plt.close(fig)


def audit(bundle, output):
    output.mkdir(parents=True, exist_ok=True)
    manifest, references = frozen(bundle)
    candidate = read_candidate(bundle)
    position_rows, profile_rows, raw, sourced = [], [], [], {}
    notes, refs, mesh = {}, {}, {}

    def collect(shape, group, *, line_at_reference=False, contours=True):
        reference = references[group]
        sourced[shape.name] = shape
        notes[shape.name] = dict(note=shape.note, area_and_span=summary_area(shape, reference))
        kwargs = {"y": reference.span_station} if line_at_reference else {}
        position_rows.extend(line_comparison(shape, reference, **kwargs))
        if contours:
            csv_rows, coords = section_comparison(shape.name, shape.span_station, shape.profiles, reference)
            profile_rows.extend(csv_rows)
            raw.extend(coords)

    for group, reference in references.items():
        plane = candidate.bare_airplane if group == "bare" else candidate.airplane
        wing = plane.wings[0]
        collect(reference, group)
        asb_shape = from_wing(f"asb_{group}", wing, "Reconstructed physical section frames before solver")
        collect(asb_shape, group)
        refs[f"asb_{group}"] = dict(s_ref_m2=plane.s_ref, c_ref_m=plane.c_ref, b_ref_m=plane.b_ref)
        # Geometry path for the fine archived neutral lattice and saved cruise command.
        for command, short, n in ((0, "neutral", 16), (CRUISE_COMMAND, "cruise", 4)):
            source_plane = plane.with_control_deflections({"elevon": command}) if command else plane
            shape, corners, contours, controls = ll_geometry(source_plane.wings[0], n, f"ll_{group}_{short}_{n}")
            collect(shape, group, contours=False, line_at_reference=True)
            le, te, qc, sweep = centerline(corners)
            position_rows.extend(line_comparison(
                Shape(f"{shape.name}_panel", shape.le, shape.te, [], shape.span_station, shape.note),
                reference, y=le[:, 1], le=le, te=te, qc=qc, sweep=sweep,
            ))
            csv_rows, coords = section_comparison(f"{shape.name}_panel", le[:, 1], contours, reference)
            profile_rows.extend(csv_rows)
            raw.extend(coords)
            mesh[shape.name] = dict(corners_xyz_m=corners, controls=controls)
        geo = b19_geometry(bundle, finned=group == "finned")
        poly_y = span_nodes(geo, 12)
        poly_coords = geo.sample(poly_y)[2]
        fits, transforms = zip(*[polar_fit(asb.Airfoil(coordinates=p)) for p in poly_coords], strict=True)
        for name, coords, scale in ((f"vsm_{group}_polar_input", poly_coords, None),
                                    (f"vsm_{group}_kulfan", fits, transforms)):
            csv_rows, recorded = section_comparison(name, poly_y, coords, reference, scale)
            profile_rows.extend(csv_rows)
            raw.extend(recorded)
        for n in (32, 64):
            name = f"vsm_{group}_{n}"
            refs[name] = dict(s_ref_m2=geo.area, c_ref_m=geo.mac, b_ref_m=geo.b_ref,
                              moment_datum_exact_replay_xyz_m=(0, 0, 0),
                              moment_datum_cg_compared_m=CRUISE_REFERENCE)
            # Geometry-only initialization uses the original constructor and no PolarTable.
            probe = VsmProbe(geo, None, n, (0, 0, 0))
            y_nodes = span_nodes(geo, n)
            le, te, _ = geo.sample(y_nodes)
            shape = Shape(name, le, te, [], y_nodes, "Pinned rib-aligned input sections")
            collect(shape, group, contours=False, line_at_reference=True)
            selected = np.flatnonzero(probe.y > 0)[::-1]
            panels = [probe.body.panels[i] for i in selected]
            corners = np.array([p.corner_points for p in panels])
            le, te, geom_qc, _ = centerline(corners)
            # Internal aerodynamic center and tangent can differ from the simple mid-strip line.
            tangent = np.array([p.z_airf for p in panels])
            tangent[tangent[:, 1] < 0] *= -1
            position_rows.extend(line_comparison(
                Shape(f"{name}_panel", shape.le, shape.te, [], shape.span_station, shape.note),
                reference, y=le[:, 1], le=le, te=te, qc=probe.qc[selected],
                sweep=vector_sweep(tangent),
            ))
            mesh[name] = dict(y_nodes_m=y_nodes, corners_xyz_m=corners, geometric_quarter_chord_xyz_m=geom_qc,
                              native_quarter_chord_xyz_m=probe.qc[selected],
                              native_control_point_xyz_m=[p.control_point for p in panels],
                              effective_chord_m=probe.chord[selected], geometric_chord_m=probe.chord_geometric[selected],
                              effective_chord_fraction=probe.chord[selected] / probe.chord_geometric[selected],
                              bound_edges_y_m=probe.edges[selected], flapped=probe.flapped[selected],
                              spanwise_tangent=tangent)
        print(f"Audited frozen, ASB, LL and VSM {group} geometry", flush=True)

    avl_inputs = (
        ("p03-raw.tar.gz", "avl-bare", "avl_p03_bare", "bare"),
        ("p06-raw.tar.gz", "full_exported-avl-pitch0.0000", "avl_p06_finned", "finned"),
        ("p06-raw.tar.gz", "full_exported-avl-pitch4.8676", "avl_p06_finned_cruise", "finned"),
    )
    for archive, basename, name, group in avl_inputs:
        shape, avl = avl_shape(SOURCE / "baseline" / archive, basename, name)
        collect(shape, group)
        strips = avl["native_strip_le_chord_area"]
        refs[name] = dict(s_ref_m2=avl["ref_dimensions"][0], c_ref_m=avl["ref_dimensions"][1],
                          b_ref_m=avl["ref_dimensions"][2], moment_datum_xyz_m=avl["datum_m"],
                          integrated_strip_area_m2=2 * strips[:, 4].sum())
        for row, angle in zip(position_rows[-len(shape.le):], avl["section_incidence_deg"], strict=True):
            row["represented_avl_incidence_deg"] = angle
            row["delta_avl_incidence_deg"] = angle - row["frozen_twist_deg"]
        mesh[name] = avl
        print(f"Audited AVL {name}", flush=True)

    adapters = SOURCE / "adapters"
    position_rows.extend(machupx_archived(adapters / "python-strips.csv.gz", references["bare"]))
    for archive, names in (
        (adapters / "flow5-raw.zip", ("f5post-b19-bare-thin-inviscid-n28-c8",
                                    "f5repanel-b19-bare-thick-xfoil-n28-c8")),
        (adapters / "followup/solver-raw.zip", ("f5centre-coarse-n144-c4",
                                              "f5centre-coarse-on-dense-n144-c4", "f5centre-dense-n144-c4")),
    ):
        for name in names:
            collect(flow5_shape(archive, name), "bare", line_at_reference=True)

    hinge = controls_geometry(manifest, candidate, b19_geometry(bundle), output)
    save_csv(output / "b19-station-geometry.csv", position_rows)
    save_csv(output / "b19-section-metrics.csv", profile_rows)
    write_json(output / "b19-geometry-raw.json.gz", dict(
        contours=raw, mesh=mesh, surfaces={
            name: dict(le_xyz_m=s.le, te_xyz_m=s.te, qc_xyz_m=s.qc, y_m=s.span_station)
            for name, s in sourced.items()
        },
    ))
    indexed = {name: extremum([r for r in rows if r["representation"] == name])
               for rows in (position_rows, profile_rows)
               for name in {r["representation"] for r in rows}}
    # Some geometries expose both section and planform deltas.
    for name in {r["representation"] for r in position_rows}:
        indexed[name].update(extremum([r for r in position_rows if r["representation"] == name]))
    write_json(output / "b19-summary.json", dict(
        metadata=environment(), source=manifest["sections_sha256"], wingbuilder_commit=manifest["wingbuilder_commit"],
        geometry_source="light nominal reconstruction, not as built", comparisons=dict(sorted(indexed.items())),
        section_registration="radius, gap, thickness and camber use individually unit-normalized contours; "
                             "matching overlays and endpoint offsets use the original profile frame",
        source_tip_cap=manifest["tip_fin"]["cap"], section_sets=notes, references=refs, hinge=hinge,
        declared_warm_forward_cg_m=CRUISE_REFERENCE,
        unresolved=["finished CAD skin and prop/motor cutout", "as-built variation",
                    "flow5 meshed internal geometry and refitted section",
                    "AVL internally splined mean camber and rotated normal vectors",
                    "MachUpX archived B19 strip geometry contains quarter-chord and chord only"],
    ))
    geometry_plots(output, raw, position_rows, sourced)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    audit(args.bundle, args.output)
