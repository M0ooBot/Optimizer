"""Regression checks for the flying-wing reader and physical evidence."""

import json
from dataclasses import replace
from itertools import combinations
from math import radians, sqrt, tan
from pathlib import Path
import shutil
from types import SimpleNamespace

import aerosandbox as asb
import numpy as np
import pytest

from planeopt.mvp_candidate import (
    FW_STEP_ROLES, candidate_input_names, content_hash, envelope_verdict, print_fit, read_candidate,
    spar_verdict,
)
from planeopt.mvp_fw_finalist import verify_finalist
from planeopt.mvp_fw_geometry import finite_number
from planeopt.mvp_fw_print import _extents, _panel_segments, _sampled_outlines
from planeopt.mvp_inputs import flying_wing_mass_elements
from planeopt.wingbuilder import Section


EXAMPLE = Path(__file__).resolve().parents[1] / "docs" / "fw-bundle" / "fw-example"


def _read(folder, name):
    return json.loads((folder / name).read_bytes())


def _write(folder, name, value):
    payload = json.dumps(value).encode()
    (folder / name).write_bytes(payload)
    return content_hash(payload)


@pytest.fixture
def bundle(tmp_path):
    return shutil.copytree(EXAMPLE, tmp_path / EXAMPLE.name)


def _update_geometry(folder, edit):
    manifest = _read(folder, "candidate.json")
    sections = _read(folder, "sections.json")
    edit(manifest, sections)
    manifest["sections_sha256"] = _write(folder, "sections.json", sections)
    # Geometry-only negative tests exercise the geometry reader specifically.
    del manifest["spar_sha256"], manifest["envelope_sha256"]
    _write(folder, "candidate.json", manifest)


def _bound_evidence(folder, *, edit_spar=lambda item: None, edit_envelope=lambda item: None,
                    step_bytes=None):
    manifest = _read(folder, "candidate.json")
    hashes = {}
    for role in FW_STEP_ROLES:
        # These are checksum stand-ins. The orientation test uses actual CAD.
        data = role.encode() if step_bytes is None else step_bytes[role]
        (folder / f"{role}.step").write_bytes(data)
        hashes[role] = content_hash(data)
    manifest["step_sha256"] = hashes
    source = _read(folder, "spar-result.json")
    reference = _read(folder, "spar.json")
    for side, half in source["spars"]["wing_spar"]["halves"].items():
        half["step_sha256"] = {name: hashes[role] for name, role in (
            ("outer_panel", f"outer_panel_{side}"), ("tip_fin", f"tip_fin_{side}"),
            ("centre_section", "centre_section"),
        )}
    edit_spar(source)
    reference["artifact_sha256"] = _write(folder, "spar-result.json", source)
    manifest["spar_sha256"] = _write(folder, "spar.json", reference)
    envelope = _read(folder, "envelope-result.json")
    envelope["step_sha256"] = hashes
    edit_envelope(envelope)
    manifest["envelope_sha256"] = _write(folder, "envelope-result.json", envelope)
    _write(folder, "candidate.json", manifest)
    return source["workbook_sha256"], envelope["catalog_sha256"]


PARTS = ("esc", "motor", "pack", "receiver", "servo_left", "servo_right",
         "spar_left", "spar_right", "tube_socket_left", "tube_socket_right")
EXEMPT = (("spar_left", "tube_socket_left"), ("spar_right", "tube_socket_right"))
MINIMUMS = dict(part_gap_min=10, equipment_skin_clearance_min=10)
PACK_CASES = {case: SimpleNamespace(placements={"battery": (x, 0., 0.)})
              for case, x in (("pack_forward", .105), ("pack_aft", .15))}
INPUTS = SimpleNamespace(parts={}, power_channels=(), cases=PACK_CASES)


def _part_clearances(gaps=None, *, light=False, open_pairs=()):
    """The block WingBuilder exports, at 25 mm unless `gaps` gives a pair's own value."""
    pairs = []
    for pair in combinations(PARTS, 2):
        if pair in EXEMPT or pair in open_pairs:
            continue
        gap = (gaps or {}).get(pair, 25.)
        row = {"parts": list(pair), "gap_mm": gap, "required_mm": 10., "pass": gap >= 10.}
        if "pack" in pair:
            row["pack_station_xyz_m"] = [.15, 0., 0.]
        if light and any(name.startswith("spar_") for name in pair):
            row["basis"] = "estimated_axis"
        pairs.append(row)
    return {"required_mm": 10., "exempt": [list(pair) for pair in EXEMPT], "pairs": pairs,
            "open": [{"parts": list(pair), "reason": "motor has no catalog envelope"} for pair in open_pairs]}


def _pair_row(block, *pair):
    return next(row for row in block["pairs"] if row["parts"] == list(pair))


def _clear_installation(source):
    """Give the example's equipment its 10 mm to the skin and every pair of parts a clear gap."""
    for name in ("pack", "esc", "receiver"):
        source["envelopes"][name]["min_clearance_mm"] = 12.
    source["part_clearances"] = _part_clearances()


def _light_evidence(folder, workbook_sha256="1" * 64, catalog_sha256="2" * 64, *, screening="no_issue_found",
                    part_clearances=None):
    manifest = _read(folder, "candidate.json")
    for key in ("step_sha256", "converter_files_sha256", "checks_sha256", "spar_sha256", "envelope_sha256"):
        manifest.pop(key, None)
    spar = _read(folder, "spar-result.json")["spars"]["wing_spar"]
    spar["screening"] = dict(method="sampled_sections", status=screening)
    for side, half in spar["halves"].items():
        for key in ("checks", "step_sha256", "min_wall_mm", "worst_skin_point_mm"):
            half.pop(key, None)
        concern = screening == "concern"
        half.update(centre_socket_engagement_mm=30., installed_length_m=.503)
        sign = -1 if side == "right" else 1
        half["screening"] = dict(status=screening,
                                 issues=["sampled_corridor_below_wall_requirement"] if concern else [],
                                 sampled_wall_margin_mm=-.3 if concern else .3,
                                 sampled_start_cad_x_mm=sign * 45., sampled_end_cad_x_mm=sign * 552.5)
    spar["installed_length_m"] = 1.006
    manifest["mass_geometry"]["spar_lengths_m"]["wing_spar"] = 1.006
    controls = manifest["elevons"]
    definition = {**_read(folder, "definition.json"), "realized_controls": controls, "spar": {"tip_engagement_mm": 18.}}
    manifest["definition_sha256"] = _write(folder, "definition.json", definition)
    manifest["controls_sha256"] = _write(folder, "controls.json", controls)
    manifest["converter_files_sha256"] = {}
    for side in ("left", "right"):
        for suffix in (".airfoils.json", "_s01.sldcrv"):
            name = f"outer_panel_{side}{suffix}"
            (folder / name).write_text(name, encoding="ascii")
            manifest["converter_files_sha256"][name] = content_hash((folder / name).read_bytes())
    manifest.update(export_mode="light", workbook_sha256=workbook_sha256, catalog_sha256=catalog_sha256)
    analysis = {key: manifest[key] for key in (
        "source_revision", "sections_sha256", "definition_sha256", "wingbuilder_commit", "datum_offset_xyz_m",
        "workbook_sha256", "catalog_sha256",
    )}
    fit = dict(verdict="sampled_fit", build_volume_mm=[256] * 3,
               oriented_extents_mm=[100, 80, 20], sample_pair_distance_mm=120)
    analysis.update(producer="WingBuilder", spar=spar, print_fit={
        "method": "sampled_sections_and_cap_preview",
        "pieces": dict.fromkeys(("centre_section", "tip_fin_left", "tip_fin_right"), fit),
    })
    if part_clearances is not None:
        analysis["part_clearances"] = part_clearances
    manifest["analysis_sha256"] = _write(folder, "analysis.json", analysis)
    _write(folder, "candidate.json", manifest)
    for name in ("spar.json", "spar-result.json", "envelope-result.json"):
        (folder / name).unlink()
    return workbook_sha256, catalog_sha256


def test_light_bundle_preserves_sampled_geometry_and_keeps_cad_checks_open(bundle):
    full = read_candidate(bundle)
    workbook, catalog = _light_evidence(bundle, screening="concern")
    light = read_candidate(bundle)
    assert full.export_mode == "full" and light.export_mode == "light"
    assert light.planform() == full.planform()
    assert light.hashes["sections.json"] == full.hashes["sections.json"]
    assert candidate_input_names(light.manifest) == light.hashes.keys() == {
        "candidate.json", "definition.json", "sections.json", "analysis.json", "controls.json",
        *light.manifest["converter_files_sha256"],
    }
    assert set(light.hashes) == {path.name for path in bundle.iterdir()}
    assert light.spar is light.envelope is None
    assert all(row["status"] == "open" and row["reason"] == "Pending full CAD export"
               for row in light.fidelity.values())
    w8, reason, detail = spar_verdict(light, workbook, catalog_sha256=catalog, include_detail=True)
    assert w8 is None and reason == "Pending full CAD export. Sampled sections found a concern for the trial spar axis"
    assert detail["section_spar_screen"]["screening"]["status"] == "concern"
    passed, reason, _ = envelope_verdict(light, workbook, catalog, **MINIMUMS)
    assert passed is None
    assert reason == ("Pending full CAD export. The part gaps were not judged: "
                      "part_clearances is missing or malformed")
    w1, _, detail = print_fit(light)
    assert w1 is None
    assert detail["segments_per_half"] == 2
    assert detail["manufactured_piece_fit"]["tip_fin_right"] == {
        "status": "open", "reason": "Pending full CAD export",
    }
    _, spars = flying_wing_mass_elements(light, workbook_sha256=workbook, catalog_sha256=catalog)
    assert sum(length for length, _ in spars["wing_spar"]) == pytest.approx(1.006)
    assert flying_wing_mass_elements(light, workbook_sha256=workbook, catalog_sha256="stale")[1] == {}


@pytest.mark.parametrize("name", ["definition.json", "sections.json", "analysis.json", "controls.json",
                                  "outer_panel_right_s01.sldcrv", "outer_panel_left.airfoils.json"])
def test_light_bundle_rejects_changed_input_bytes(bundle, name):
    _light_evidence(bundle)
    (bundle / name).write_bytes(b"{}")
    with pytest.raises(ValueError, match="checksum mismatch"):
        read_candidate(bundle)


def test_light_bundle_requires_bound_analysis(bundle):
    _light_evidence(bundle)
    (bundle / "analysis.json").unlink()
    with pytest.raises(ValueError, match="missing artifact analysis.json"):
        read_candidate(bundle)


@pytest.mark.parametrize("field", ["source_revision", "sections_sha256", "definition_sha256", "wingbuilder_commit",
                                    "workbook_sha256", "catalog_sha256", "datum_offset_xyz_m"])
def test_light_bundle_requires_consistent_analysis_bindings(bundle, field):
    _light_evidence(bundle)
    manifest = _read(bundle, "candidate.json")
    analysis = _read(bundle, "analysis.json")
    analysis[field] = "other"
    manifest["analysis_sha256"] = _write(bundle, "analysis.json", analysis)
    _write(bundle, "candidate.json", manifest)
    with pytest.raises(ValueError, match=f"disagrees with the candidate {field}"):
        read_candidate(bundle)


@pytest.mark.parametrize("field", ["step_sha256", "spar_sha256", "envelope_sha256", "checks_sha256"])
def test_light_bundle_rejects_advertised_cad_artifacts(bundle, field):
    _light_evidence(bundle)
    manifest = _read(bundle, "candidate.json")
    manifest[field] = "0" * 64
    _write(bundle, "candidate.json", manifest)
    with pytest.raises(ValueError, match="advertises full CAD artifacts"):
        read_candidate(bundle)


@pytest.mark.parametrize(("edit", "message"), [
    (lambda a, h: h["axis_root_mm"].__setitem__(0, 20), "does not start"),
    (lambda a, h: h["axis_root_mm"].__setitem__(1, 10000), "too far from the sampled left joint profile"),
    (lambda a, h: h["axis_root_mm"].__setitem__(2, -10000), "too far from the sampled left joint profile"),
    (lambda a, h: h.update(required_centre_socket_engagement_mm=2), "engagement requirements"),
    (lambda a, h: h.update(required_full_diameter_engagement_mm=-1), "engagement requirements"),
    (lambda a, h: h.update(installed_length_m=.4), "installed length disagrees"),
    (lambda a, h: a["spar"].update(channel_diameter_mm=60.), "stock differs"),
    (lambda a, h: h["screening"].update(sampled_wall_margin_mm=-1), "disagrees with the left estimates"),
    (lambda a, h: h["screening"].update(sampled_end_cad_x_mm=1), "sampling coverage"),
    (lambda a, h: h["screening"].update(sampled_start_cad_x_mm=42), "sampling coverage"),
    (lambda a, h: h["screening"].update(sampled_start_cad_x_mm=47), "disagrees with the left estimates"),
    (lambda a, h: h["screening"].update(sampled_end_cad_x_mm=542), "disagrees with the left estimates"),
    (lambda a, h: h["screening"].update(status="concern"), "disagrees with the left estimates"),
    (lambda a, h: a["spar"]["screening"].update(status="inconclusive"), "aggregate screen disagrees"),
    (lambda a, h: a["print_fit"]["pieces"]["centre_section"].update(oriented_extents_mm=[800, 5, 5]), "print screen"),
])
def test_light_analysis_rejects_inconsistent_sections_screen(bundle, edit, message):
    _light_evidence(bundle)
    analysis = _read(bundle, "analysis.json")
    edit(analysis, analysis["spar"]["halves"]["left"])
    manifest = _read(bundle, "candidate.json")
    manifest["analysis_sha256"] = _write(bundle, "analysis.json", analysis)
    _write(bundle, "candidate.json", manifest)
    with pytest.raises(ValueError, match=message):
        read_candidate(bundle)


def test_light_trial_spar_considers_spanwise_radius_at_the_end(bundle):
    _light_evidence(bundle)
    semispan = read_candidate(bundle).fw_geometry.projected_span_m * 500
    manifest = _read(bundle, "candidate.json")
    analysis = _read(bundle, "analysis.json")
    spar = analysis["spar"]
    cos_joint = .95
    sin_joint = sqrt(1 - cos_joint**2)
    radial = spar["channel_diameter_mm"] / 2 * sin_joint
    engagement_tip = (semispan - 530. - 1.5 * radial) / cos_joint
    definition = _read(bundle, "definition.json")
    definition["spar"]["tip_engagement_mm"] = engagement_tip
    manifest["definition_sha256"] = analysis["definition_sha256"] = _write(bundle, "definition.json", definition)
    end = (455. + radial) / cos_joint + engagement_tip
    length = (end + 30.) / 1000
    assert 75 + end * cos_joint < semispan < 75 + end * cos_joint + radial
    for side, half in spar["halves"].items():
        half.update(axis_direction=[(1 if side == "left" else -1) * cos_joint, sin_joint, 0.],
                    installed_length_m=length, required_full_diameter_engagement_mm=engagement_tip)
    spar["installed_length_m"] = manifest["mass_geometry"]["spar_lengths_m"]["wing_spar"] = 2 * length

    def publish():
        manifest["analysis_sha256"] = _write(bundle, "analysis.json", analysis)
        _write(bundle, "candidate.json", manifest)

    publish()
    with pytest.raises(ValueError, match="screening disagrees with the left estimates"):
        read_candidate(bundle)
    for half in spar["halves"].values():
        half["screening"].update(status="concern", issues=["estimated_tip_engagement_exceeds_sampled_span"])
    spar["screening"]["status"] = "concern"
    publish()
    assert read_candidate(bundle).light_analysis["spar"]["screening"]["status"] == "concern"


def test_light_trial_spar_accepts_a_nearby_axis_outside_the_joint_profile(bundle):
    _light_evidence(bundle, screening="concern")
    geometry = read_candidate(bundle).fw_geometry
    section = geometry.main_rows[geometry.centre_index][1]
    ys = section.skin_mm(np.asarray(section.profile))[:, 1]
    analysis = _read(bundle, "analysis.json")
    analysis["spar"]["halves"]["left"]["axis_root_mm"][1] = float(ys.max() + .5 * np.ptp(ys))
    manifest = _read(bundle, "candidate.json")
    manifest["analysis_sha256"] = _write(bundle, "analysis.json", analysis)
    _write(bundle, "candidate.json", manifest)
    assert read_candidate(bundle).light_analysis["spar"]["screening"]["status"] == "concern"


def test_light_requires_both_converter_sides(bundle):
    _light_evidence(bundle)
    manifest = _read(bundle, "candidate.json")
    del manifest["converter_files_sha256"]["outer_panel_right_s01.sldcrv"]
    _write(bundle, "candidate.json", manifest)
    with pytest.raises(ValueError, match="missing the right Converter files"):
        read_candidate(bundle)


def _light_and_finalist(bundle, full, *hashes):
    """Turn a bundle into a light export and write the full export that finalises it."""
    shutil.copytree(bundle, full)
    workbook, catalog = _light_evidence(bundle, *hashes)
    light = _read(bundle, "candidate.json")
    manifest = _read(full, "candidate.json")
    manifest.update(revision=full.name, definition_sha256=light["definition_sha256"],
                    converter_files_sha256=light["converter_files_sha256"])
    # Preview and CAD span may differ even though the delivered sections agree.
    manifest["tip_fin"]["cap"]["projected_semispan_mm"] += .02
    _write(full, "candidate.json", manifest)
    for name in ("controls.json", "definition.json", *manifest["converter_files_sha256"]):
        shutil.copyfile(bundle / name, full / name)
    _bound_evidence(full, edit_spar=lambda source: source.update(workbook_sha256=workbook),
                    edit_envelope=lambda source: source.update(workbook_sha256=workbook, catalog_sha256=catalog))
    return light, workbook, catalog


def test_verify_finalist_compares_shared_geometry_and_installation(bundle, tmp_path):
    full = tmp_path / "finalist"
    light, workbook, catalog = _light_and_finalist(bundle, full)

    def verify():
        return verify_finalist(bundle, full, workbook_sha256=workbook, catalog_sha256=catalog)

    report = verify()
    assert report["source_revision"] == light["source_revision"]
    assert report["shared_artifact_hashes"] == {
        "definition.json": light["definition_sha256"], "sections.json": light["sections_sha256"],
        "controls.json": light["controls_sha256"], **light["converter_files_sha256"],
    }
    name = "outer_panel_right_s01.sldcrv"
    (full / name).write_bytes(b"changed")
    with pytest.raises(ValueError, match=f"checksum mismatch.*{name}"):
        verify()
    updated = _read(full, "candidate.json")
    updated["converter_files_sha256"][name] = content_hash(b"changed")
    _write(full, "candidate.json", updated)
    with pytest.raises(ValueError, match="disagree on converter_files_sha256"):
        verify()
    shutil.copyfile(bundle / name, full / name)
    updated["converter_files_sha256"][name] = light["converter_files_sha256"][name]
    _write(full, "candidate.json", updated)
    (full / "controls.json").write_bytes(b"changed")
    with pytest.raises(ValueError, match="different bytes for controls.json"):
        verify()


@pytest.mark.parametrize("change", ["missing", "tampered"])
def test_legacy_full_bundle_requires_advertised_step(bundle, change):
    _bound_evidence(bundle)
    path = bundle / "tip_fin_right.step"
    if change == "missing":
        path.unlink()
    else:
        path.write_bytes(b"changed")
    with pytest.raises(ValueError, match=f"{change if change == 'missing' else 'checksum mismatch'}.*tip_fin_right.step"):
        read_candidate(bundle)


def test_geometry_is_continuous_through_fin_joint_with_bare_main_reference(bundle):
    candidate = read_candidate(bundle)
    full, = candidate.airplane.wings
    bare, = candidate.bare_airplane.wings
    fw = candidate.fw_geometry
    assert len(full.xsecs) == len(fw.main_rows) + len(fw.fin_rows) - 1
    assert len(bare.xsecs) == len(fw.main_rows)
    assert candidate.airplane.s_ref == pytest.approx(bare.area())
    assert candidate.airplane.c_ref == pytest.approx(bare.mean_aerodynamic_chord())
    assert candidate.airplane.b_ref == pytest.approx(fw.projected_span_m)
    assert candidate.airplane.b_ref > 2 * full.xsecs[-1].xyz_le[1]
    assert fw.hinge_fractions == pytest.approx((None, None, 0.74, 0.748165, 0.76, None))
    assert candidate_input_names(candidate.manifest) == candidate.hashes.keys()
    passed, _, detail = print_fit(candidate)
    assert passed is None
    assert detail["segments_per_half"] == 2
    pieces = detail["manufactured_piece_fit"]
    assert pieces["centre_section"]["status"] == "information"
    assert all(pieces[role]["status"] == "open" for role in ("tip_fin_left", "tip_fin_right"))


def test_bound_upstream_skin_check_is_optional_and_replayable(bundle):
    manifest = _read(bundle, "candidate.json")
    assert read_candidate(bundle).fidelity["wing"]["status"] == "cannot assess"
    measured = dict(maximum_sample_error_mm=.001, limit_mm=.012, sampled_stations=9)
    checks = {"cad": dict(centre_skin_fidelity=measured, skin_fidelity=measured)}
    manifest["checks_sha256"] = _write(bundle, "checks.json", checks)
    _write(bundle, "candidate.json", manifest)
    candidate = read_candidate(bundle)
    assert "checks.json" in candidate_input_names(manifest)
    assert candidate.fidelity["wing"]["status"] == "measured at export"
    assert candidate.fidelity["wing"]["measurements"] == checks["cad"]
    checks["cad"]["skin_fidelity"] = {**measured, "maximum_sample_error_mm": .02}
    new_hash = _write(bundle, "checks.json", checks)
    with pytest.raises(ValueError, match="checksum"):
        read_candidate(bundle)
    _write(bundle, "candidate.json", {**manifest, "checks_sha256": new_hash})
    with pytest.raises(ValueError, match="Invalid bound WingBuilder"):
        read_candidate(bundle)


def test_mass_elements_preserve_thin_sheet_and_checked_tube_moments(bundle):
    workbook, _ = _bound_evidence(bundle)
    candidate = read_candidate(bundle)
    geometry = candidate.fw_geometry
    template = geometry.main_rows[0][1]
    # A rectangular wing, 1 m span by 0.2 m chord, with a full-length spar
    # modeled independently by the checked, illustrative source artifact.
    rows = tuple((y, replace(template, le_mm=(-y, 0, 0), chord_mm=200,
                             chord_axis=(0, 0, -1))) for y in (0, 100, 400, 500))
    candidate.fw_geometry = replace(geometry, main_rows=rows, centre_index=1,
                                    hinge_fractions=(None, .75, .75, None))
    surface, tube = flying_wing_mass_elements(candidate, workbook_sha256=workbook)
    main = [element for key in ("centre_section", "outer_panel", "elevon") for element in surface[key]]
    area = sum(weight for weight, _ in main)
    centre = sum(weight * np.array(point) for weight, point in main) / area
    assert area == pytest.approx(.2)
    assert centre == pytest.approx((.1, 0, 0))
    assert sum(weight * point[1]**2 for weight, point in main) == pytest.approx(area / 12)
    assert sum(weight * (point[0] - .1)**2 for weight, point in main) == pytest.approx(area * .2**2 / 12)
    assert sum(weight for weight, _ in surface["elevon"]) == pytest.approx(.6 * .05)
    tube_points = tube["wing_spar"]
    length = sum(weight for weight, _ in tube_points)
    assert length == pytest.approx(1.02)
    assert sum(weight * point[1]**2 for weight, point in tube_points) == pytest.approx(
        2 * ((.043 + .51)**3 - .043**3) / 3
    )
    assert flying_wing_mass_elements(candidate, workbook_sha256="stale")[1] == {}


@pytest.mark.parametrize(("edit", "error"), [
    (lambda m, s: s["fin_open"][0][1].update(chord_mm=141), "disagree in chord"),
    (lambda m, s: m["tip_fin"]["joint_plane_right"].update(unit_normal=[1, 0, 0]), "point from"),
    (lambda m, s: s["main"][4][1].update(hinge_fraction=0.76), "activation"),
    (lambda m, s: s["main"][3][1].update(hinge_fraction=0.7), "straight line"),
    (lambda m, s: m["elevons"]["elevon_left"].update(hinge_end_mm=[480, 1, -311.88]), "mirrored"),
])
def test_invalid_joint_and_elevon_geometry_is_rejected(bundle, edit, error):
    _update_geometry(bundle, edit)
    with pytest.raises(ValueError, match=error):
        read_candidate(bundle)


@pytest.mark.parametrize("artifact", ["definition.json", "spar-result.json", "envelope-result.json"])
def test_advertised_byte_changes_raise_integrity_errors(bundle, artifact):
    (bundle / artifact).write_bytes(b"{}")
    with pytest.raises(ValueError, match="checksum mismatch"):
        read_candidate(bundle)


def test_snapshot_enumerates_all_advertised_steps_and_converter_inputs(bundle):
    _bound_evidence(bundle)
    manifest = _read(bundle, "candidate.json")
    name = "outer_panel_left_0300.sldcrv"
    manifest["converter_files_sha256"] = {name: content_hash(b"sample")}
    _write(bundle, "candidate.json", manifest)
    assert name in candidate_input_names(manifest)
    with pytest.raises(ValueError, match="missing artifact"):
        read_candidate(bundle)
    (bundle / name).write_bytes(b"sample")
    assert read_candidate(bundle).hashes[name] == content_hash(b"sample")
    manifest["converter_files_sha256"]["../outside.sldcrv"] = content_hash(b"sample")
    with pytest.raises(ValueError, match="filenames"):
        candidate_input_names(manifest)


def test_evidence_requires_matching_cad_workbook_and_catalog(bundle):
    workbook, catalog = _bound_evidence(bundle)
    candidate = read_candidate(bundle)
    assert spar_verdict(candidate, workbook)[0] is True
    passed, reason, detail = envelope_verdict(candidate, workbook, catalog)
    assert passed is None and "provisional" in reason
    assert all(item["pass"] for item in detail["envelopes"].values())
    assert spar_verdict(candidate, "other workbook")[0] is None
    assert envelope_verdict(candidate, workbook, "other catalog")[0] is None
    assert envelope_verdict(candidate, "other workbook", catalog)[0] is None
    candidate.hashes.pop("tip_fin_right.step")
    assert spar_verdict(candidate, workbook)[0] is None
    assert envelope_verdict(candidate, workbook, catalog)[0] is None


def test_envelope_not_checked_items_reach_the_verdict(bundle):
    items = ["servo horn and pushrod path (the horn exits the skin by design)", "servo cable beyond the case exit"]
    workbook, catalog = _bound_evidence(bundle, edit_envelope=lambda source: source.update(not_checked=items))
    candidate = read_candidate(bundle)
    passed, _, detail = envelope_verdict(candidate, workbook, catalog)
    assert passed is None and detail["not_checked"] == items
    candidate.envelope["not_checked"] = [""]
    assert envelope_verdict(candidate, workbook, catalog)[0] is None


def test_envelope_pass_requires_approved_geometry_for_each_installed_part(bundle):
    roles = {
        "pack": ("battery", "battery"), "esc": ("esc", "esc"), "receiver": ("receiver", "receiver"),
        "servo_left": ("servo_elevon_left", "servo"), "servo_right": ("servo_elevon_right", "servo"),
        "motor": ("motor", "motor"), "propeller": ("prop", "propeller"),
    }
    parts, entries, measured = {}, {}, {}
    diameter = 210.
    for role, (component, kind) in roles.items():
        parts[component] = SimpleNamespace(catalog_id=component)
        geometry = dict(units="mm", frame="test STEP axes",
                        envelope={"min": [-1, -2, -3], "max": [1, 2, 3]})
        basis = "catalog_envelope"
        if role == "propeller":
            parts[component].station_xyz_m = (.401, 0., .016)
            parts[component].rotation_xyz_deg = (0., -90., 0.)
            geometry.update(swept_diameter_mm=diameter, swept_axial_limits_mm=[-35., -20.],
                            hub_axis={"direction": [0, 0, -1], "base": [0, 0, 35]})
            basis = "catalog_hub_and_swept_cylinder"
        if role == "motor":
            geometry.update(output_shaft={"direction": [0, 0, 1], "base": [0, 0, 0]})
            basis = "catalog_shaft_axis"
        entries[component] = dict(
            maker="Fixture", part_number=component, kind=kind, approval="approved", geometry_mm=geometry,
            geometry_source=dict(maker="Fixture", part_number=component, sha256="a" * 64, file="fixture.step",
                                 derivation="test", identity_basis="test", supplied="test",
                                 deployed_assembly=role == "propeller"),
        )
        measured[role] = dict(catalog_id=component, basis=basis, step_sha256="a" * 64, approved_geometry=True)
    inputs = SimpleNamespace(parts=parts, power_channels=(("motor", "prop", "esc"),), cases=PACK_CASES)

    def edit(source):
        _clear_installation(source)
        source.update(catalog_geometry=measured)
        source["propeller_disc"].update(diameter_mm=diameter, coverage="swept_cylinder_lower_bound",
                                        sweep_endpoints_xyz_m=[[.366, 0., .016], [.381, 0., .016]])

    workbook, catalog = _bound_evidence(bundle, edit_envelope=edit)
    candidate = read_candidate(bundle)

    def verdict():
        return envelope_verdict(candidate, workbook, catalog, inputs=inputs, catalog=entries, **MINIMUMS)

    assert verdict()[0] is True
    block = candidate.envelope["part_clearances"]
    candidate.envelope["part_clearances"] = _part_clearances({("esc", "pack"): 9.9})
    assert verdict()[0] is False
    candidate.envelope["part_clearances"] = _part_clearances(open_pairs=[("motor", "receiver")])
    assert verdict()[0] is None
    del candidate.envelope["part_clearances"]
    assert verdict()[0] is None and "part_clearances is missing" in verdict()[1]
    candidate.envelope["part_clearances"] = block
    assert verdict()[0] is True
    station = _pair_row(block, "esc", "pack").pop("pack_station_xyz_m")
    assert verdict()[0] is None and "esc to pack has no pack_station_xyz_m" in verdict()[1]
    _pair_row(block, "esc", "pack")["pack_station_xyz_m"] = station
    motor = entries["motor"]["geometry_mm"]
    envelope = motor.pop("envelope")
    assert verdict()[2]["catalog_geometry_gaps"] == ["motor has no valid catalog envelope for its part gaps"]
    motor["envelope"] = {"min": [0, 0, 0], "max": [0, 0, 0]}
    assert verdict()[0] is None
    motor["envelope"] = envelope
    assert verdict()[0] is True
    disc = candidate.envelope["propeller_disc"]
    disc["sweep_endpoints_xyz_m"][0][0] += .02
    assert verdict()[0] is None
    disc["sweep_endpoints_xyz_m"][0][0] = .366
    clearance = disc["min_clearance_mm"]
    disc.update({"pass": False, "min_clearance_mm": 0.})
    assert verdict()[0] is None
    assert "does not prove" in verdict()[1]
    disc.update({"pass": True, "min_clearance_mm": clearance})
    candidate.envelope["catalog_geometry"]["receiver"]["catalog_id"] = "other"
    assert verdict()[2]["catalog_geometry_gaps"] == ["receiver does not identify the installed catalog part"]
    candidate.envelope["catalog_geometry"]["receiver"]["catalog_id"] = "receiver"
    entries["receiver"]["approval"] = "proposed"
    assert verdict()[0] is None
    entries["receiver"]["approval"] = "approved"
    candidate.envelope["propeller_disc"]["diameter_mm"] -= 1.
    assert verdict()[0] is None
    candidate.envelope["envelopes"]["pack"].update({"pass": False, "min_clearance_mm": -1.})
    assert verdict()[0] is False


def _light_w9(folder, block, **minimums):
    workbook, catalog = _light_evidence(folder, part_clearances=block)
    return envelope_verdict(read_candidate(folder), workbook, catalog, inputs=INPUTS, **(minimums or MINIMUMS))


def _full_w9(folder, edit=lambda source: None, **minimums):
    def edit_envelope(source):
        _clear_installation(source)
        edit(source)

    workbook, catalog = _bound_evidence(folder, edit_envelope=edit_envelope)
    return envelope_verdict(read_candidate(folder), workbook, catalog, inputs=INPUTS, **(minimums or MINIMUMS))


def _w9(folder, block, *, light):
    if light:
        return _light_w9(folder, block)
    return _full_w9(folder, lambda source: source.update(part_clearances=block))


def test_light_bundle_fails_w9_on_each_measured_gap_under_the_minimum(bundle):
    block = _part_clearances({("esc", "pack"): -3.5, ("esc", "receiver"): 9.9, ("pack", "spar_left"): 4.},
                             light=True, open_pairs=[("motor", "receiver")])
    passed, reason, detail = _light_w9(bundle, block)
    assert passed is False
    assert reason == ("WingBuilder clearance checks failed for esc to pack -3.5 mm (minimum 10 mm), "
                      "esc to receiver 9.9 mm (minimum 10 mm)")
    assert {"parts": ["esc", "pack"], "gap_mm": -3.5, "minimum_mm": 10.,
            "pack_station_xyz_m": [.15, 0., 0.]} in detail["part_gaps"]
    assert detail["part_clearance_gaps"] == [
        "Concern on the estimated spar axis: pack to spar_left 4 mm (minimum 10 mm)",
        "motor has no catalog envelope (motor to receiver)",
    ]


def test_clean_light_bundle_leaves_w9_open(bundle):
    passed, reason, _ = _light_w9(bundle, _part_clearances({("esc", "pack"): 10.}, light=True))
    assert passed is None and reason == "Pending full CAD export"


def test_light_estimated_spar_shortfall_is_a_concern(bundle):
    passed, reason, _ = _light_w9(bundle, _part_clearances({("pack", "spar_left"): -2.}, light=True))
    assert passed is None
    assert reason == ("Pending full CAD export. Concern on the estimated spar axis: "
                      "pack to spar_left -2 mm (minimum 10 mm)")


def test_light_part_gaps_need_the_evaluated_workbook_and_catalog(bundle):
    workbook, catalog = _light_evidence(
        bundle, part_clearances=_part_clearances({("esc", "pack"): -3.5}, light=True))
    candidate = read_candidate(bundle)
    assert envelope_verdict(candidate, workbook, catalog, inputs=INPUTS, **MINIMUMS)[0] is False
    for stale in (("stale", catalog), (workbook, "stale")):
        assert envelope_verdict(candidate, *stale, inputs=INPUTS, **MINIMUMS) == (
            None, "Pending full CAD export. The part gaps were not judged: the light export used a different "
                  "workbook or catalog", {})


def test_intent_numbers_govern_over_wingbuilder_pass_flags(bundle):
    block = _part_clearances({("esc", "pack"): 11.}, light=True)
    for row in block["pairs"]:
        row.update({"required_mm": 1., "pass": True})
    assert _light_w9(bundle, block, part_gap_min=12)[1].endswith("esc to pack 11 mm (minimum 12 mm)")


def test_full_bundle_measures_the_spar_axis(bundle):
    def estimated(source):
        source["part_clearances"] = _part_clearances({("pack", "spar_left"): 4.}, light=True)

    passed, reason, _ = _full_w9(bundle, estimated)
    assert passed is None
    assert "pack to spar_left has the wrong basis 'estimated_axis'" in reason
    passed, reason, _ = _full_w9(bundle, lambda source: source.update(
        part_clearances=_part_clearances({("pack", "spar_left"): 4.})))
    assert passed is False and "pack to spar_left 4 mm" in reason


def test_light_spar_gap_without_its_basis_is_named(bundle):
    _, reason, _ = _light_w9(bundle, _part_clearances())
    assert "pack to spar_left has the wrong basis None" in reason


@pytest.mark.parametrize("basis", [None, "estimated"])
def test_light_spar_shortfall_is_a_concern_without_its_basis_mark(bundle, basis):
    block = _part_clearances({("pack", "spar_left"): 4.}, light=True)
    _pair_row(block, "pack", "spar_left")["basis"] = basis
    passed, reason, _ = _light_w9(bundle, block)
    assert passed is None
    assert "Concern on the estimated spar axis: pack to spar_left 4 mm (minimum 10 mm)" in reason
    assert f"pack to spar_left has the wrong basis {basis!r}" in reason


def test_gap_just_under_the_minimum_is_not_printed_as_the_minimum(bundle):
    reason = _light_w9(bundle, _part_clearances({("esc", "pack"): 9.9999999}, light=True))[1]
    assert reason.endswith("esc to pack 9.9999999 mm (minimum 10 mm)")


def test_mislabelled_equipment_gap_still_fails(bundle):
    block = _part_clearances({("esc", "pack"): -3.5}, light=True)
    _pair_row(block, "esc", "pack")["basis"] = "estimated_axis"
    assert _light_w9(bundle, block)[0] is False


def _drop(block):
    block["pairs"].remove(_pair_row(block, "esc", "pack"))


def _exempt_equipment(block):
    _drop(block)
    block["exempt"].append(["esc", "pack"])


def _exempt_opposite_socket(block):
    block["pairs"].remove(_pair_row(block, "spar_left", "tube_socket_right"))
    block["exempt"].append(["spar_left", "tube_socket_right"])


INCONSISTENT = "esc to pack has an inconsistent required_mm or pass"


@pytest.mark.parametrize(("edit", "named"), [
    (_drop, "Pairs not reported: esc to pack"),
    (_exempt_equipment, "The exemption ['esc', 'pack'] is not allowed. Pairs not reported: esc to pack"),
    (_exempt_opposite_socket, "The exemption ['spar_left', 'tube_socket_right'] is not allowed"),
    (lambda block: block["exempt"].pop(), "Pairs not reported: spar_right to tube_socket_right"),
    (lambda block: block["pairs"].append(dict(block["pairs"][0])), "Pairs listed more than once: esc to motor"),
    (lambda block: block["open"].append({"parts": ["esc", "pack"], "reason": "no box"}),
     "Pairs listed more than once: esc to pack"),
    (lambda block: block["pairs"].append({**block["pairs"][0], "parts": ["spar_left", "tube_socket_left"]}),
     "Pairs exempt but listed: spar_left to tube_socket_left"),
    (lambda block: block["pairs"].append({**block["pairs"][0], "parts": ["esc", "propeller"]}),
     "does not name a known pair of parts"),
    (lambda block: block["open"].append(["esc", "pack"]), "does not name a known pair of parts"),
    (lambda block: _pair_row(block, "esc", "pack").update(gap_mm=None), "esc to pack has no finite gap_mm"),
    (lambda block: _pair_row(block, "esc", "pack").update(gap_mm=float("nan")), "esc to pack has no finite gap_mm"),
    (lambda block: _pair_row(block, "esc", "pack").update(gap_mm=10**400), "esc to pack has no finite gap_mm"),
    (lambda block: _pair_row(block, "esc", "pack").update({"pass": False}), INCONSISTENT),
    (lambda block: _pair_row(block, "esc", "pack").pop("pass"), INCONSISTENT),
    (lambda block: _pair_row(block, "esc", "pack").update(required_mm=-1.), INCONSISTENT),
    (lambda block: _pair_row(block, "esc", "pack").update(gap_mm=11., required_mm=12.), INCONSISTENT),
    (lambda block: block.update(required_mm=float("nan")), "part_clearances has no valid required_mm"),
    (lambda block: block.pop("exempt"), "part_clearances has no valid exempt list"),
    (lambda block: block.update(open=None), "part_clearances has no valid open list"),
    (lambda block: block.pop("pairs"), "part_clearances is missing or malformed"),
])
def test_invalid_part_clearances_leave_w9_open_with_a_named_reason(bundle, edit, named):
    def edit_source(source):
        edit(source["part_clearances"])

    passed, reason, detail = _full_w9(bundle, edit_source)
    assert passed is None and named in reason
    assert named in ". ".join(detail["part_clearance_gaps"])


@pytest.mark.parametrize("light", [False, True])
@pytest.mark.parametrize("fields", [
    {"pass": True}, {"pass": None}, {"pass": 0}, {"required_mm": None}, {"required_mm": -5., "pass": True},
    {"required_mm": float("nan")},
])
def test_short_gap_fails_whatever_its_row_says_about_itself(bundle, fields, light):
    block = _part_clearances({("esc", "pack"): -3.5}, light=light)
    _pair_row(block, "esc", "pack").update(fields)
    passed, reason, detail = _w9(bundle, block, light=light)
    assert passed is False and reason.endswith("esc to pack -3.5 mm (minimum 10 mm)")
    assert INCONSISTENT in detail["part_clearance_gaps"]


@pytest.mark.parametrize("light", [False, True])
@pytest.mark.parametrize("station", [None, "aft", [float("nan")] * 3, [.1, 0., 0.], [.16, 0., 0.], [.12, .001, 0.],
                                     [10**400, 0., 0.]], ids=str)
def test_pack_gap_needs_a_station_on_the_workbook_travel(bundle, station, light):
    def verdict(gap, at):
        block = _part_clearances({("esc", "pack"): gap}, light=light)
        _pair_row(block, "esc", "pack")["pack_station_xyz_m"] = at
        folder = shutil.copytree(bundle, bundle.parent / f"{gap}-{at == station}" / bundle.name)
        return _w9(folder, block, light=light)

    named = "esc to pack has no pack_station_xyz_m on the workbook's pack travel"
    passed, reason, detail = verdict(25., station)
    assert passed is None and named in reason
    json.dumps(detail, allow_nan=False)
    assert named not in verdict(25., [.12, 0., 0.])[1]
    passed, reason, _ = verdict(9., station)
    assert passed is False and "esc to pack 9 mm" in reason


@pytest.mark.parametrize("light", [False, True])
@pytest.mark.parametrize("exempted", [False, True])
def test_measured_spar_in_its_own_socket_is_not_a_failure(bundle, exempted, light):
    block = _part_clearances(light=light)
    if not exempted:
        block["exempt"].pop(0)
    block["pairs"].append({"parts": ["spar_left", "tube_socket_left"], "gap_mm": -6., "required_mm": 10., "pass": False})
    passed, reason, _ = _w9(bundle, block, light=light)
    assert passed is None and "Pairs exempt but listed: spar_left to tube_socket_left" in reason


@pytest.mark.parametrize(("edit", "named"), [
    (lambda source: source["envelopes"]["servo_left"].pop("limiting_point_xyz_m"), "servo_left"),
    (lambda source: source["envelopes"].pop("servo_left"), "servo_left"),
    (lambda source: source["envelopes"].update(motor=source["envelopes"]["esc"]), "motor"),
    (lambda source: source.update(envelopes=None), "pack, esc, receiver"),
    (lambda source: source.update(propeller_disc=None), "propeller_disc"),
    (lambda source: source.update(not_checked=[""]), "not_checked"),
    (lambda source: source.update(not_checked="horn"), "not_checked"),
])
def test_malformed_installation_evidence_does_not_hide_an_overlap(bundle, edit, named):
    incomplete = "WingBuilder installation clearances are incomplete or inconsistent (" + named

    def overlap(source):
        source["part_clearances"] = _part_clearances({("esc", "pack"): -3.5})
        edit(source)

    passed, reason, detail = _full_w9(shutil.copytree(bundle, bundle.parent / "overlap" / bundle.name), overlap)
    assert passed is False and "esc to pack -3.5 mm" in reason
    assert any(gap.startswith(incomplete) for gap in detail["catalog_geometry_gaps"])
    passed, reason, _ = _full_w9(bundle, edit)
    assert passed is None and incomplete in reason


@pytest.mark.parametrize("light", [False, True])
@pytest.mark.parametrize("field", ["exempt", "open"])
@pytest.mark.parametrize("value", [None, {}])
def test_malformed_block_list_does_not_hide_a_measured_overlap(bundle, field, value, light):
    block = _part_clearances({("esc", "pack"): -3.5}, light=light)
    block[field] = value
    passed, reason, detail = _w9(bundle, block, light=light)
    assert passed is False and reason.endswith("esc to pack -3.5 mm (minimum 10 mm)")
    assert f"part_clearances has no valid {field} list" in detail["part_clearance_gaps"]


@pytest.mark.parametrize("fields", [
    {"pass": True}, {"pass": None}, {"required_clearance_mm": None}, {"required_clearance_mm": float("nan")},
    {"limiting_point_xyz_m": None},
], ids=str)
@pytest.mark.parametrize(("name", "clearance", "shortfall"), [
    ("pack", 6.6, "pack to skin 6.6 mm (minimum 10 mm)"), ("esc", -4., "esc to skin -4 mm (minimum 10 mm)"),
    ("receiver", 9.9, "receiver to skin 9.9 mm (minimum 10 mm)"), ("servo_left", -.2, "servo_left to skin -0.2 mm"),
    ("tube_socket_right", -3., "tube_socket_right to skin -3 mm"), ("propeller_disc", 14.9, "propeller_disc"),
])
def test_short_clearance_fails_whatever_its_row_says_about_itself(bundle, name, clearance, shortfall, fields):
    def edit(source):
        disc = name == "propeller_disc"
        row = source["propeller_disc"] if disc else source["envelopes"][name]
        row.update({"min_clearance_mm": clearance, "required_clearance_mm": 15. if disc else 10., "pass": False})
        row.update(fields)

    passed, reason, detail = _full_w9(bundle, edit)
    assert passed is False and shortfall in reason
    assert f"WingBuilder installation clearances are incomplete or inconsistent ({name})" in detail[
        "catalog_geometry_gaps"]
    json.dumps(detail, allow_nan=False)


@pytest.mark.parametrize(("name", "fields", "status"), [
    ("servo_left", {"min_clearance_mm": .5, "pass": True}, False),
    ("servo_left", {"min_clearance_mm": .5, "required_clearance_mm": None}, None),
    ("servo_left", {"min_clearance_mm": 1.5, "pass": False}, None),
    ("pack", {"min_clearance_mm": 11., "required_clearance_mm": 12., "pass": False}, False),
    ("pack", {"min_clearance_mm": 11., "required_clearance_mm": 12., "pass": True}, None),
    ("pack", {"min_clearance_mm": 12., "limiting_point_xyz_m": None}, None),
])
def test_wingbuilder_skin_requirement_counts_beside_the_intent(bundle, name, fields, status):
    passed, reason, _ = _full_w9(bundle, lambda source: source["envelopes"][name].update(fields))
    assert passed is status
    assert status is False or f"incomplete or inconsistent ({name})" in reason


def test_inconsistent_swept_cylinder_lower_bound_stays_provisional(bundle):
    passed, reason, _ = _full_w9(bundle, lambda source: source["propeller_disc"].update(
        {"min_clearance_mm": 5., "coverage": "swept_cylinder_lower_bound", "pass": True}))
    assert passed is None
    assert "lower bound does not prove" in reason and "incomplete or inconsistent (propeller_disc)" in reason


def test_malformed_skin_row_does_not_hide_another_parts_skin_failure(bundle):
    def edit(source):
        source["envelopes"]["servo_left"].pop("limiting_point_xyz_m")
        source["envelopes"]["pack"].update({"min_clearance_mm": -4., "pass": False})

    passed, reason, _ = _full_w9(bundle, edit)
    assert passed is False and "pack to skin -4 mm" in reason


def test_stale_full_bundle_is_open_before_any_gap_is_judged(bundle):
    workbook, catalog = _bound_evidence(bundle, edit_envelope=lambda source: source.update(
        part_clearances=_part_clearances({("esc", "pack"): -3.5})))
    candidate = read_candidate(bundle)

    def verdict(*hashes):
        return envelope_verdict(candidate, *hashes, inputs=INPUTS, **MINIMUMS)

    assert verdict(workbook, catalog)[0] is False
    assert [verdict("stale", catalog)[i] for i in (0, 2)] == [None, {}]
    assert [verdict(workbook, "stale")[i] for i in (0, 2)] == [None, {}]
    candidate.hashes["airframe.step"] = "0" * 64
    assert [verdict(workbook, catalog)[i] for i in (0, 2)] == [None, {}]


def test_an_integer_beyond_the_float_range_is_not_a_finite_number():
    assert not finite_number(10**400) and not finite_number(-10**400)
    assert finite_number(10**300) and not finite_number(True)


def test_open_pairs_and_invalid_rows_do_not_hide_a_failed_pair(bundle):
    def edit(source):
        block = source["part_clearances"] = _part_clearances(
            {("esc", "pack"): -3.5}, open_pairs=[("motor", name) for name in ("pack", "receiver")])
        block["exempt"].append(["esc", "receiver"])
        block["pairs"].remove(_pair_row(block, "servo_left", "servo_right"))

    passed, reason, detail = _full_w9(bundle, edit)
    assert passed is False
    assert reason == "WingBuilder clearance checks failed for esc to pack -3.5 mm (minimum 10 mm)"
    assert "motor has no catalog envelope (motor to pack, motor to receiver)" in detail["part_clearance_gaps"]
    assert "Pairs not reported: servo_left to servo_right" in detail["part_clearance_gaps"]


@pytest.mark.parametrize("name", ["pack", "esc", "receiver", "servo_left", "servo_right",
                                  "tube_socket_left", "tube_socket_right"])
def test_only_equipment_needs_the_intent_skin_clearance(bundle, name):
    passed, reason, _ = _full_w9(bundle, lambda source: source["envelopes"][name].update(min_clearance_mm=9.9))
    if name in ("pack", "esc", "receiver"):
        assert passed is False and reason.endswith(f"{name} to skin 9.9 mm (minimum 10 mm)")
    else:
        assert passed is None
    passed, reason, _ = _full_w9(bundle, lambda source: source["envelopes"][name].update(
        {"min_clearance_mm": .9, "pass": False}))
    assert passed is False and f"{name} to skin 0.9 mm" in reason


def test_undeclared_intent_minimums_leave_w9_open(bundle):
    _, reason, _ = _full_w9(bundle, propeller_disc_clearance_min=15)
    assert "The intent declares no part_gap_min" in reason
    assert "The intent declares no equipment_skin_clearance_min" in reason


def _set_socket(required, measured=None):
    def edit(source):
        for half in source["spars"]["wing_spar"]["halves"].values():
            half["required_centre_socket_engagement_mm"] = required
            if measured is not None:
                half["centre_socket_engagement_mm"] = measured
    return edit


def test_missing_socket_floor_leaves_w8_open_but_preserves_bound_spar_mass_geometry(bundle):
    from planeopt.mvp_inputs import flying_wing_mass_elements

    workbook, _ = _bound_evidence(bundle, edit_spar=_set_socket(None))
    candidate = read_candidate(bundle)
    passed, reason, detail = spar_verdict(candidate, workbook, include_detail=True)
    assert passed is None
    assert detail["wing_spar"]["installed_length_m"] == pytest.approx(1.02)
    assert "no required centre-socket engagement" in reason and "re-run WingBuilder's spar check" in reason
    del candidate.spar["spars"]["wing_spar"]["halves"]["left"]["required_centre_socket_engagement_mm"]
    assert "stale" in spar_verdict(candidate, workbook)[1]
    _, spars = flying_wing_mass_elements(candidate, workbook_sha256=workbook)
    assert sum(length for length, _ in spars["wing_spar"]) == pytest.approx(1.02)
    assert flying_wing_mass_elements(candidate, workbook_sha256="wrong-workbook")[1] == {}
    candidate.spar["spars"]["wing_spar"]["halves"]["left"]["step_sha256"]["outer_panel"] = "wrong-step"
    assert flying_wing_mass_elements(candidate, workbook_sha256=workbook)[1] == {}


@pytest.mark.parametrize(("stock", "diameter"), [("carbon-tube-6mm", 3), ("carbon-square-6mm", 6),
                                                  ("unknown", 6)])
def test_socket_floor_requires_known_matching_round_stock(bundle, stock, diameter):
    workbook, _ = _bound_evidence(bundle, edit_spar=_set_socket(15, 16))
    candidate = read_candidate(bundle)
    candidate.manifest["mass_geometry"]["spar_stock_ids"]["wing_spar"] = stock
    candidate.spar["spars"]["wing_spar"].update(stock=stock, stock_diameter_mm=diameter)
    passed, reason = spar_verdict(candidate, workbook)
    assert passed is None and "stock" in reason


def test_spar_evidence_with_a_floor_under_five_diameters_fails(bundle):
    workbook, _ = _bound_evidence(bundle, edit_spar=_set_socket(18, 18))
    passed, reason, _ = spar_verdict(read_candidate(bundle), workbook, include_detail=True)
    assert passed is False
    assert "requires 18 mm of centre-socket engagement, under 30 mm (5 x the 6 mm stock" in reason
    workbook, _ = _bound_evidence(bundle, edit_spar=_set_socket(30, 30))
    assert spar_verdict(read_candidate(bundle), workbook)[0] is True


def test_spar_detail_preserves_measurements_and_rejects_impossible_engagement(bundle):
    workbook, _ = _bound_evidence(bundle)
    candidate = read_candidate(bundle)
    passed, _, detail = spar_verdict(candidate, workbook, include_detail=True)
    assert passed is True
    right = detail["wing_spar"]["halves"]["right"]
    assert right["full_diameter_stock_engagement_mm"] == 23
    assert right["min_wall_mm"] == 2.6

    candidate.spar["spars"]["wing_spar"]["halves"]["right"]["full_diameter_stock_engagement_mm"] = 600
    passed, reason, detail = spar_verdict(candidate, workbook, include_detail=True)
    assert passed is None
    assert "incomplete or inconsistent for right" in reason
    assert not detail


def test_requirements_can_supply_print_and_disc_limits(bundle):
    candidate = read_candidate(bundle)
    passed, _, detail = print_fit(candidate, projected_span_min=1.4, projected_span_max=1.5)
    assert passed is False
    assert detail["projected_span_m"] < 1.4
    _, _, detail = print_fit(candidate, build_volume_mm=128)
    assert detail["build_volume_mm"] == [128] * 3
    assert detail["segments_per_half"] is None

    workbook, catalog = _bound_evidence(bundle)
    candidate = read_candidate(bundle)
    passed, reason, detail = envelope_verdict(candidate, workbook, catalog, propeller_disc_clearance_min=100)
    assert passed is False and reason.endswith("propeller_disc")
    assert detail["propeller_disc_clearance_min_mm"] == 100


def test_current_check_failures_are_distinct_from_inconsistent_evidence(bundle):
    def failed_spar(source):
        right = source["spars"]["wing_spar"]["halves"]["right"]
        right.update(min_wall_mm=-0.2, failure_reason="Channel envelope breaches the skin")
        right["checks"]["wall_clearance"] = source["checks"]["wall_clearance"] = False

    def disc_below_floor(source):
        source["propeller_disc"].update(min_clearance_mm=14.9, required_clearance_mm=12, **{"pass": True})

    workbook, catalog = _bound_evidence(bundle, edit_spar=failed_spar, edit_envelope=disc_below_floor)
    candidate = read_candidate(bundle)
    passed, _, detail = spar_verdict(candidate, workbook, include_detail=True)
    assert passed is False
    assert detail["wing_spar"]["halves"]["right"]["min_wall_mm"] == -0.2
    assert envelope_verdict(candidate, workbook, catalog)[0] is False

    candidate.spar["checks"]["wall_clearance"] = True
    candidate.envelope["envelopes"]["esc"]["min_clearance_mm"] = -2
    assert spar_verdict(candidate, workbook)[0] is None
    passed, reason, _ = envelope_verdict(candidate, workbook, catalog)
    assert passed is False and reason.endswith("propeller_disc")
    candidate.envelope["propeller_disc"]["min_clearance_mm"] = 19.
    passed, reason, _ = envelope_verdict(candidate, workbook, catalog)
    assert passed is False and "esc to skin -2 mm" in reason


def _panel(chord_lengths, sweep, height=500):
    profile = [[1, 0.006], [0.5, 0.035], [0, 0], [0.5, -0.035], [1, -0.006]]
    return [(s, Section([-s, 0, -s * sweep], c, [0, 0, -1], [0, 1, 0], profile))
            for s, c in zip(np.linspace(0, height, len(chord_lengths)), chord_lengths, strict=True)]


@pytest.mark.parametrize(("chord_mm", "rotated_height_mm"), [(300, 127.5), (200, 256.)])
def test_25_degree_untapered_airfoil_print_fit(chord_mm, rotated_height_mm):
    profile = asb.Airfoil("naca0012").coordinates

    def panel(height):
        return [(s, Section([-s, 0, -s * tan(radians(25))], chord_mm, [0, 0, -1], [0, 1, 0], profile))
                for s in (0., height)]

    def axis_aligned_side(height):
        _, sections = zip(*panel(height), strict=True)
        outlines = _sampled_outlines(sections).reshape(-1, 3)
        return max(_extents(outlines[:, [2, 1]], 0.))

    if chord_mm == 300:
        assert axis_aligned_side(0.) == pytest.approx(300.)
    else:
        assert axis_aligned_side(119.9) < 256 < axis_aligned_side(120.3)

    segments, error = _panel_segments(panel(500.))
    assert error is None
    first = segments[0]
    assert first["height_mm"] == pytest.approx(rotated_height_mm, abs=.1)
    assert first["plate_rotation_deg"] == pytest.approx(45., abs=1.)
    assert max(first["footprint_width_mm"], first["footprint_depth_mm"]) <= 256.000001


def test_25_degree_untapered_rectangular_envelope_matches_shorter_print_example():
    # A deliberately conservative 24 mm thick occupied envelope over the full chord.
    profile = [(0., .04), (1., .04), (1., -.04), (0., -.04)]
    rows = [(s, Section([-s, 0, -s * tan(radians(25))], 300., [0, 0, -1], [0, 1, 0], profile))
            for s in (0., 500.)]
    segments, error = _panel_segments(rows)
    assert error is None
    assert 70. <= segments[0]["height_mm"] <= 90.


def test_rotated_swept_tapered_panel_needs_shorter_inner_segments():
    straight, error = _panel_segments(_panel([350, 220, 150], sweep=0))
    assert error is None
    assert straight[0]["height_mm"] == pytest.approx(256, abs=1e-5)
    assert straight[0]["plate_rotation_deg"] == pytest.approx(45, abs=1)
    swept, error = _panel_segments(_panel([350, 220, 150], sweep=0.75))
    assert error is None
    assert len(swept) == 4
    assert swept[0]["height_mm"] < 100 < swept[1]["height_mm"]
    assert swept[1]["height_mm"] < swept[2]["height_mm"]
    assert swept[2]["height_mm"] == pytest.approx(256, abs=1e-5)
    assert swept[-1]["end_station_mm"] == 500
    assert max(max(s["footprint_width_mm"], s["footprint_depth_mm"]) for s in swept) <= 256.000001


def test_root_face_that_exceeds_rotated_plate_fails():
    segments, error = _panel_segments(_panel([400, 175], sweep=0))
    assert not segments
    assert "root face" in error


def test_manufactured_piece_orientation_uses_bound_step_geometry(bundle, tmp_path):
    cq = pytest.importorskip("cadquery")
    manifest = _read(bundle, "candidate.json")
    step = tmp_path / "rotated.step"
    cq.exporters.export(cq.Workplane().box(330, 20, 15).rotate((0, 0, 0), (0, 0, 1), 15), str(step))
    data = step.read_bytes()
    manifest["step_sha256"] = {}
    for role in ("centre_section", "tip_fin_left", "tip_fin_right"):
        (bundle / f"{role}.step").write_bytes(data)
        manifest["step_sha256"][role] = content_hash(data)
    _write(bundle, "candidate.json", manifest)
    passed, _, detail = print_fit(read_candidate(bundle))
    assert passed is True
    pieces = detail["manufactured_piece_fit"]
    assert pieces["centre_section"]["status"] == "information"
    assert max(pieces["centre_section"]["dimensions_mm"]) > 256
    for piece in (pieces["tip_fin_left"], pieces["tip_fin_right"]):
        assert max(piece["dimensions_mm"]) <= 256
        assert not np.allclose(piece["cad_to_build_rotation"], np.eye(3))
