"""Build audited, neutral bare B19 fixtures without running aero solvers."""

from argparse import ArgumentParser
import csv
from dataclasses import dataclass, replace
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

from planeopt.mvp_candidate import read_candidate
from planeopt.wingbuilder import Section, build_wing

ROOT = Path(__file__).resolve().parents[3]
STUDY_ONE = ROOT / "docs/studies/fw-study-1"
BASELINE = ROOT / "docs/studies/fw3-issue-28/baseline"
MH45 = BASELINE.parent / "sections/sources/mh45-as-built.dat"
S8036 = STUDY_ONE / "taper/geometry.json"
SOURCE_SHA = "beebb555e44a272a3266bcb33aaa7a2f5f381c6ee3502d46c06f886f9da2c267"
BASE_COMMIT = "e5315509e90fca25a7b00b40b761a79d5dc65e8e"
CASE_IDS = ("base", "sweep_fwd", "sweep_aft", "twist_less", "twist_more", "taper_less",
            "taper_more", "foil_mh45", "foil_s8036")


def canonical_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def to_geometry(rows):
    return np.asarray(rows)[..., [2, 0, 1]] * [-1., -1., 1.]


def to_export(rows):
    return np.asarray(rows)[..., [1, 2, 0]] * [-1., 1., -1.]


def common_bin_edges(semispan, hinge_edges):
    bins = list(np.linspace(0., semispan, 21))
    for value in (*hinge_edges, .6 * semispan):
        near = np.flatnonzero(np.isclose(bins, value, rtol=0., atol=1e-12))
        if near.size:
            bins[int(near[0])] = value
        else:
            bins.append(value)
    return sorted(bins)


@dataclass(frozen=True)
class GeometryRows:
    y: np.ndarray
    qc: np.ndarray
    chord_axis: np.ndarray
    up_axis: np.ndarray
    chord: np.ndarray
    profiles: np.ndarray
    control_hinges: tuple

    @property
    def le(self):
        return self.qc - 0.25 * self.chord_axis * self.chord[:, None]

    @property
    def te(self):
        return self.qc + 0.75 * self.chord_axis * self.chord[:, None]

    @property
    def twist(self):
        return np.rad2deg(np.arctan2(-self.chord_axis[:, 2], self.chord_axis[:, 0]))

    @property
    def projected_area(self):
        # Accounting for the exact chord projection. The bare section axes
        # have zero span component, so this is the XY polygon area.
        return 2. * np.trapezoid(self.chord * self.chord_axis[:, 0], x=self.y)

    def payload(self):
        return dict(y_m=self.y.tolist(), le_m=self.le.tolist(), te_m=self.te.tolist(), qc_m=self.qc.tolist(),
                    chord_axis=self.chord_axis.tolist(), up_axis=self.up_axis.tolist(), chord_m=self.chord.tolist(),
                    twist_geometric_deg=self.twist.tolist(), profile_xz=self.profiles.tolist(),
                    control_hinges=self.control_hinges)


def load_fixture(fixtures, case):
    if case not in CASE_IDS:
        raise ValueError(f"Unknown B19 fixture {case}")
    with gzip.open(Path(fixtures) / f"{case}.json.gz", "rt", encoding="utf-8") as stream:
        fixture = json.load(stream)
    if fixture["case"] != case or sha(canonical_bytes(fixture["geometry"])) != fixture["geometry_sha256"]:
        raise ValueError(f"Fixture integrity check failed for {case}")
    return fixture


def asb_plane(fixture):
    """Use the unchanged production WingBuilder projection on audited section axes."""
    import aerosandbox as asb

    g = fixture["geometry"]
    sections = [
        Section(le, c * 1000., chord_axis, up_axis, np.asarray(profile), hinge)
        for le, c, chord_axis, up_axis, profile, hinge in zip(
            to_export(g["le_m"]) * 1000., g["chord_m"], to_export(g["chord_axis"]),
            to_export(g["up_axis"]), g["profile_xz"], g["control_hinges"], strict=True
        )
    ]
    # The source B19 datum is zero. Refuse a change to the centre-plane origin.
    wing = build_wing("wing", sections, control_name="elevon", symmetric_control=True)
    return asb.Airplane(name=fixture["case"], wings=[wing], s_ref=fixture["s_ref_m2"],
                        c_ref=fixture["c_ref_m"], b_ref=fixture["b_ref_m"])


def adapter_geometry(fixture):
    """Submit the true audited chord endpoints to the VSM rib geometry."""
    from common import Geometry

    g = fixture["geometry"]
    return Geometry(fixture["case"], np.asarray(g["le_m"]), np.asarray(g["te_m"]),
                    np.asarray(g["chord_m"]), np.asarray(g["twist_geometric_deg"]),
                    np.asarray(g["profile_xz"]), fixture["s_ref_m2"], fixture["c_ref_m"],
                    fixture["b_ref_m"], fixture["geometry_sha256"], fixture["centre_y_m"],
                    tuple(fixture["control_y_m"]) if fixture["control_y_m"] is not None else None,
                    tuple(fixture["hinge_fraction"]) if fixture["hinge_fraction"] is not None else None,
                    np.asarray(g["qc_m"]))


def source_rows(bundle):
    candidate = read_candidate(bundle)
    raw = (bundle / "sections.json").read_bytes()
    if sha(raw) != SOURCE_SHA:
        raise ValueError("Expected frozen B19 source exports")
    manifest = candidate.manifest
    records = json.loads(raw)[manifest["wing_key"]]
    records = [row for _, row in records]
    le = 0.001 * to_geometry([row["le_mm"] for row in records]) + manifest["datum_offset_xyz_m"]
    chord = 0.001 * np.asarray([row["chord_mm"] for row in records])
    axes = to_geometry([row["chord_axis"] for row in records])
    up = to_geometry([row["up_axis"] for row in records])
    if np.max(np.abs(axes[:, 1])) > 1e-12 or np.any(np.diff(le[:, 1]) <= 0):
        raise ValueError("Fixed projected area requires unslanted spanwise section cuts")
    asb_sections = candidate.bare_airplane.wings[0].xsecs
    hinge = tuple(float(s.control_surfaces[0].hinge_point) if s.control_surfaces else None
                  for s in asb_sections)
    guides = np.asarray(manifest["elevons"]["elevon_right"]["guide_interval_mm"]) / 1000.
    endpoints = (np.abs(le[:, 1, None] - guides[None, :])).argmin(axis=0)
    design_hinges = np.asarray([manifest["elevons"]["elevon_right"][key]
                               for key in ("hinge_start_mm", "hinge_end_mm")])
    xyz_hinges = 0.001 * to_geometry(design_hinges) + manifest["datum_offset_xyz_m"]
    fractions = np.sum((xyz_hinges - le[endpoints]) * axes[endpoints], axis=1) / chord[endpoints]
    rows = GeometryRows(le[:, 1], le + 0.25 * chord[:, None] * axes, axes, up, chord,
                        np.array([row["profile"] for row in records]), hinge)
    issue = json.loads((BASELINE / "manifest.json").read_bytes())
    refs = candidate.bare_airplane
    condition = issue["issue_baseline"]
    return rows, dict(
        schema_version=1, source_sections_sha256=SOURCE_SHA,
        source_archive_sha256=issue["archive_sha256"],
        axes="x aft, y right, z up, SI", geometry_scope="synthetic uncut bare neutral",
        incidence_convention="positive nose up", s_ref_m2=float(refs.s_ref),
        c_ref_m=float(refs.c_ref), b_ref_m=float(refs.b_ref), bare_span_m=2 * rows.y[-1],
        semispan_m=rows.y[-1], centre_y_m=manifest["centre_section"]["outer_station_mm"] / 1000.,
        control_y_m=le[endpoints, 1].tolist(), hinge_fraction=fractions.tolist(),
        control_command_deg=0., outer40_boundary_m=0.6 * rows.y[-1],
        mass_kg=condition["mass_kg"], gravity_ms2=9.80665,
        rho_kg_m3=condition["atmosphere"]["density_kg_m3"],
        nu_m2_s=condition["kinematic_viscosity_m2_s"],
        atmosphere=condition["atmosphere"],
        moment_reference_xyz_m=issue["cruise_reference"]["forward_grid_power_off"]["cg_xyz_m"],
        warm_forward_cg_xyz_m=issue["cruise_reference"]["forward_grid_power_off"]["cg_xyz_m"],
        bin_edges_m=common_bin_edges(rows.y[-1], le[endpoints, 1]),
    )


def tilt_about_y(vector, degrees):
    radical = np.deg2rad(degrees)
    c, s = np.cos(radical), np.sin(radical)
    return np.c_[c * vector[:, 0] + s * vector[:, 2], vector[:, 1],
                 -s * vector[:, 0] + c * vector[:, 2]]


def change_twist(base, angle):
    axes = tilt_about_y(base.chord_axis, angle)
    up = tilt_about_y(base.up_axis, angle)
    # Exact XY planform and quarter-chord axes take priority here.
    # The true section chord changes slightly to maintain the projected chord.
    chord = base.chord * base.chord_axis[:, 0] / axes[:, 0]
    return replace(base, chord_axis=axes, up_axis=up, chord=chord)


def mixed_profiles(base, target, blend):
    nose = int(np.argmin(target[:, 0]))
    upper = target[:nose + 1][::-1]
    lower = target[nose:]
    profiles = base.copy()
    for i, amount in enumerate(blend):
        if amount == 0.:
            continue
        base_section = base[i]
        j = int(np.argmin(base_section[:, 0]))
        new_z = np.r_[np.interp(base_section[:j + 1, 0], *upper.T),
                      np.interp(base_section[j + 1:, 0], *lower.T)]
        profiles[i, :, 1] = (1 - amount) * base_section[:, 1] + amount * new_z
    return profiles


def variants(base, reference):
    y0 = reference["centre_y_m"]
    t = np.clip((base.y - y0) / (base.y[-1] - y0), 0., 1.)
    projected = base.chord_axis[:, 0]
    k = np.trapezoid(3. * t**2 * projected, x=base.y) / np.trapezoid(t * projected, x=base.y)
    blend = np.clip((base.y - y0) / (reference["control_y_m"][0] - y0), 0., 1.)
    mh45 = np.loadtxt(MH45, skiprows=1)
    s8036 = json.loads(S8036.read_bytes())
    yield "base", base, dict(factor="reference")
    for direction, name in ((-1., "sweep_fwd"), (1., "sweep_aft")):
        qc = base.qc + np.c_[direction * .025 * t, np.zeros((len(t), 2))]
        yield name, replace(base, qc=qc), dict(factor="sweep", tip_quarter_chord_x_delta_m=direction * .025)
    for direction, name in ((1., "twist_less"), (-1., "twist_more")):
        yield name, change_twist(base, direction * 2 * t), dict(
            factor="twist", tip_twist_delta_deg=direction * 2.,
            deliberate_coupling="true section chord changes slightly to preserve the exact XY projection",
        )
    for direction, name in ((1., "taper_less"), (-1., "taper_more")):
        delta = direction * .015 * (3. * t**2 - k * t)
        yield name, replace(base, chord=base.chord + delta), dict(
            factor="taper", multiplier_m=direction * .015, area_balance_k=k,
        )
    for name, points, file, hash_label in (
            ("foil_mh45", mh45, MH45, sha(MH45.read_bytes())),
            ("foil_s8036", np.asarray(s8036["section_data"]["uiuc_coordinates"]),
             S8036, s8036["source"]["uiuc_coordinates_sha256"])):
        yield name, replace(base, profiles=mixed_profiles(base.profiles, points, blend)), dict(
            factor="airfoil", source=str(file.relative_to(ROOT)).replace("\\", "/"),
            contour_sha256=hash_label, source_file_sha256=sha(file.read_bytes()),
            blend_m=[y0, reference["control_y_m"][0]],
        )


def compare(base, model, case):
    def contour_scalars(profiles):
        x = np.linspace(0., 1., 601)
        rows = []
        for profile in profiles:
            nose = np.argmin(profile[:, 0])
            upper = np.interp(x, *profile[:nose + 1][::-1].T)
            lower = np.interp(x, *profile[nose:].T)
            camber = (upper + lower) / 2.
            rows.append([np.max(upper - lower), camber[np.argmax(np.abs(camber))],
                         profile[0, 1] - profile[-1, 1]])
        return np.asarray(rows)

    y = base.y
    thickness, camber, gap = contour_scalars(model.profiles).T
    t0, c0, g0 = contour_scalars(base.profiles).T
    old, new = (np.rad2deg(np.arctan(np.gradient(rows.qc[:, 0], y))) for rows in (base, model))
    for i, station in enumerate(y):
        row = dict(case=case, station_mm=station * 1000, chord_mm=model.chord[i] * 1000.,
                   delta_chord_mm=(model.chord[i] - base.chord[i]) * 1000.,
                   delta_twist_deg=model.twist[i] - base.twist[i],
                   delta_qc_sweep_deg=new[i] - old[i], thickness_over_chord=thickness[i],
                   delta_thickness_over_chord=thickness[i] - t0[i],
                   camber_over_chord=camber[i], delta_camber_over_chord=camber[i] - c0[i],
                   delta_te_gap_over_chord=gap[i] - g0[i])
        for label, a, b in (("le", base.le[i], model.le[i]), ("te", base.te[i], model.te[i]),
                            ("qc", base.qc[i], model.qc[i])):
            for coordinate, delta in zip("xyz", (b - a) * 1000., strict=True):
                row[f"delta_{label}_{coordinate}_mm"] = delta
        yield row


def solver_geometry_checks(base, fixture):
    from common import span_nodes
    from vsm_probe import VsmProbe

    plane = asb_plane(fixture)
    wing = plane.wings[0]
    raw = fixture["geometry"]
    src_le = np.asarray(raw["le_m"])
    src_te = np.asarray(raw["te_m"])
    le = np.asarray([s.xyz_le for s in wing.xsecs])
    te = np.asarray([wing._compute_xyz_of_WingXSec(i, 1., 0.) for i in range(len(wing.xsecs))])
    span = adapter_geometry(fixture)
    mesh = {}
    for n in (32, 64):
        native = VsmProbe(span, None, n, (0., 0., 0.))
        nodes = span_nodes(span, n)
        positive = np.flatnonzero(native.y > 0)
        raw_qc = np.asarray(raw["qc_m"])
        expected = np.column_stack([np.interp(native.y[positive], base.y, raw_qc[:, j]) for j in (0, 2)])
        qc = native.qc[positive][:, [0, 2]]
        mesh[n] = dict(
            half_panels=n, nodes_y_mm=(1000. * nodes).tolist(),
            minimum_effective_to_geometric_chord=float(min(native.chord / native.chord_geometric)),
            max_qc_center_shift_mm=float(np.max(np.linalg.norm(qc - expected, axis=1)) * 1000.),
            positive_panel_center_y_mm=(1000. * native.y[positive][::-1]).tolist(),
        )
    return dict(asb_sections=len(wing.xsecs),
                asb_le_max_xyz_error_mm=float(np.max(np.linalg.norm(le - src_le, axis=1)) * 1000.),
                asb_te_max_xyz_error_mm=float(np.max(np.linalg.norm(te - src_te, axis=1)) * 1000.),
                vsm_geometry=mesh)


def build(bundle, fixtures, output):
    base, references = source_rows(bundle)
    fixtures.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    all_rows, overview = [], {}
    for case, geometry, change in variants(base, references):
        normalized = geometry.payload()
        digest = sha(canonical_bytes(normalized))
        payload = dict(references, case=case, change=change, geometry_sha256=digest, geometry=normalized)
        archive = gzip.compress(canonical_bytes(payload), compresslevel=6, mtime=0)
        (fixtures / f"{case}.json.gz").write_bytes(archive)
        rows = list(compare(base, geometry, case))
        all_rows.extend(rows)
        area_error = geometry.projected_area - base.projected_area
        if abs(area_error) > 1e-12 or not (geometry.chord > 0).all():
            raise ValueError(f"Geometry constraint failed for {case}")
        result = {
            name: dict(value=(winner := max(rows, key=lambda row: abs(row[name])))[name],
                       station_mm=winner["station_mm"])
            for name in rows[0] if name.startswith("delta_")
        }
        overview[case] = dict(
            geometry_sha256=digest, derivative_gzip_sha256=sha(archive), change=change,
            projected_area_m2=geometry.projected_area, projected_area_delta_m2=area_error,
            tip_chord_mm=geometry.chord[-1] * 1000., tip_twist_deg=geometry.twist[-1],
            geometry_checks=solver_geometry_checks(base, payload), signed_extrema=result,
        )
        print(f"{case}: {digest[:12]}", flush=True)
    manifest = dict(base_commit=BASE_COMMIT, cases=overview, **references)
    (output / "cases.json").write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    (fixtures / "cases.json").write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    with (output / "geometry-differences.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, all_rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(all_rows)


if __name__ == "__main__":
    args = ArgumentParser(description=__doc__)
    args.add_argument("--bundle", type=Path, required=True)
    args.add_argument("--fixtures", type=Path, required=True)
    args.add_argument("--output", type=Path, required=True)
    config = args.parse_args()
    build(config.bundle, config.fixtures, config.output)
