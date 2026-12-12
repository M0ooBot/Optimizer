import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from planeopt.mvp_candidate import _sections
from test_mvp_fw_candidate import _part_clearances

DOCS = Path(__file__).resolve().parents[1] / "docs" / "fw-bundle"
EXAMPLE = DOCS / "fw-example"
SCHEMA = json.loads((DOCS / "schema.json").read_bytes())


def load_file(name):
    return json.loads((EXAMPLE / name).read_bytes())


def digest(name):
    return hashlib.sha256((EXAMPLE / name).read_bytes()).hexdigest()


@pytest.fixture
def validator_class():
    return pytest.importorskip("jsonschema").Draft202012Validator


@pytest.fixture
def manifest():
    return load_file("candidate.json")


@pytest.mark.parametrize(("filename", "definition"), [
    ("candidate.json", None),
    ("sections.json", "sections"),
    ("spar.json", "sparReference"),
    ("spar-result.json", "sparResult"),
    ("envelope-result.json", "envelopeResult"),
])
def test_example_shapes(filename, definition, validator_class):
    schema = SCHEMA if definition is None else {
        "$ref": f"#/$defs/{definition}",
        "$defs": SCHEMA["$defs"],
    }
    validator_class.check_schema(schema)
    validator_class(schema).validate(load_file(filename))


@pytest.mark.parametrize("light", [False, True])
def test_part_clearances_shape(light, validator_class):
    block = _part_clearances({("esc", "pack"): -3.5}, light=light, open_pairs=[("motor", "receiver")])
    validator = validator_class({**SCHEMA, "$ref": "#/$defs/partClearances"})
    validator.validate(block)
    validator_class({**SCHEMA, "$ref": "#/$defs/envelopeResult"}).validate(
        {**load_file("envelope-result.json"), "part_clearances": block})
    assert not validator.is_valid({**block, "exempt": [["esc", "pack"]]})


def test_delivery_requires_manufacturing_artifacts(manifest, validator_class):
    schema = {**SCHEMA, "$ref": "#/$defs/deliveryCandidate"}
    validator = validator_class(schema)
    assert not validator.is_valid(manifest)
    manifest["step_sha256"] = dict.fromkeys(
        SCHEMA["$defs"]["candidate"]["properties"]["step_sha256"]["properties"], "0" * 64
    )
    manifest["converter_files_sha256"] = {
        f"outer_panel_{side}{suffix}": "0" * 64
        for side in ("left", "right") for suffix in (".airfoils.json", "_station.sldcrv")
    }
    validator.validate(manifest)
    del manifest["spar_sha256"]
    assert not validator.is_valid(manifest)


def test_light_manifest_binds_analysis_and_excludes_cad(manifest, validator_class):
    validator = validator_class(SCHEMA)
    del manifest["spar_sha256"], manifest["envelope_sha256"]
    manifest.update(export_mode="light", workbook_sha256="1" * 64, catalog_sha256="2" * 64,
                    analysis_sha256="3" * 64, controls_sha256="4" * 64)
    manifest["converter_files_sha256"] = {
        f"outer_panel_{side}{suffix}": "5" * 64
        for side in ("left", "right") for suffix in (".airfoils.json", "_station.sldcrv")
    }
    validator.validate(manifest)
    assert not validator_class({**SCHEMA, "$ref": "#/$defs/deliveryCandidate"}).is_valid(manifest)
    assert not validator.is_valid({**manifest, "step_sha256": {}})
    assert not validator.is_valid({**manifest, "analysis_sha256": None})
    del manifest["export_mode"]
    assert not validator.is_valid(manifest)


def test_tailless_contract_rejects_legacy_tail_fields(manifest, validator_class):
    validator = validator_class(SCHEMA)
    manifest["tail_key"] = "tail"
    assert not validator.is_valid(manifest)
    del manifest["tail_key"]

    manifest["mass_geometry"]["spar_lengths_m"]["tail_spar"] = 0.4
    assert not validator.is_valid(manifest)

    schema = {**SCHEMA, "$ref": "#/$defs/sparResult"}
    result = load_file("spar-result.json")
    result["spars"]["tail_spar"] = result["spars"]["wing_spar"]
    assert not validator_class(schema).is_valid(result)


def test_example_keeps_mvp_sample_and_evidence_layout(manifest):
    assert manifest["revision"] == EXAMPLE.name
    assert manifest["sections_sha256"] == digest("sections.json")
    assert manifest["definition_sha256"] == digest("definition.json")
    assert manifest["envelope_sha256"] == digest("envelope-result.json")
    assert manifest["spar_sha256"] == digest("spar.json")
    assert load_file("spar.json")["artifact_sha256"] == digest("spar-result.json")
    for name in ("spar.json", "spar-result.json", "envelope-result.json"):
        result = load_file(name)
        for key in ("source_revision", "sections_sha256"):
            assert manifest[key] == result[key]

    sections = load_file("sections.json")
    wing_rows = sections[manifest["wing_key"]]
    wing = _sections(wing_rows)
    fin_rows = sections[manifest["tip_fin"]["sections_key"]]
    fin = _sections(fin_rows)
    assert wing[-1] == fin[0]
    assert wing[-1].profile[0][1] > wing[-1].profile[-1][1]
    plane = manifest["tip_fin"]["joint_plane_right"]
    displacement = np.array(wing[-1].le_mm) - plane["point_mm"]
    assert displacement @ np.array(plane["unit_normal"]) == pytest.approx(0)
    for axis in (wing[-1].chord_axis, wing[-1].up_axis):
        assert np.array(axis) @ np.array(plane["unit_normal"]) == pytest.approx(0)
    assert manifest["centre_section"]["outer_station_mm"] in [station for station, _ in wing_rows]

    left, right = (manifest["elevons"][f"elevon_{side}"] for side in ("left", "right"))
    start, stop = right["guide_interval_mm"]
    assert start < stop
    for field in ("hinge_start_mm", "hinge_end_mm"):
        np.testing.assert_allclose(left[field], np.array(right[field]) * [-1, 1, 1])
    for (station, _), section in zip(wing_rows, wing):
        assert (section.hinge_fraction is not None) == (start <= station < stop)
        if section.hinge_fraction is not None:
            t = (station - start) / (stop - start)
            hinge_xyz = (1 - t) * np.array(right["hinge_start_mm"]) + t * np.array(right["hinge_end_mm"])
            fraction = (hinge_xyz - section.le_mm) @ np.array(section.chord_axis) / section.chord_mm
            assert fraction == pytest.approx(section.hinge_fraction)

    result = load_file("spar-result.json")
    assembly = result["spars"]["wing_spar"]
    assert assembly["installed_length_m"] == pytest.approx(
        sum(half["installed_length_m"] for half in assembly["halves"].values())
    )
    assert assembly["installed_length_m"] == manifest["mass_geometry"]["spar_lengths_m"]["wing_spar"]
    assert assembly["stock"] == manifest["mass_geometry"]["spar_stock_ids"]["wing_spar"]
    assert "print_height" not in result["checks"]
    for check, passed in result["checks"].items():
        assert passed == all(half["checks"][check] for half in assembly["halves"].values())
    result = load_file("envelope-result.json")
    for clearance in (*result["envelopes"].values(), result["propeller_disc"]):
        assert clearance["pass"] == (clearance["min_clearance_mm"] >= clearance["required_clearance_mm"])

@pytest.mark.parametrize(("artifact", "definition", "field"), [
    ("envelope-result.json", "envelopeResult", "step_sha256"),
    ("envelope-result.json", "envelopeResult", "catalog_sha256"),
    ("envelope-result.json", "envelopeResult", "datum_offset_xyz_m"),
    ("spar-result.json", "sparResult", "datum_offset_xyz_m"),
    ("spar-result.json", "sparResult", "workbook_sha256"),
])
def test_evidence_requires_source_binding(artifact, definition, field, validator_class):
    validator = validator_class({**SCHEMA, "$ref": f"#/$defs/{definition}"})
    result = load_file(artifact)
    del result[field]
    assert not validator.is_valid(result)


@pytest.mark.parametrize("role", ["outer_panel", "centre_section", "tip_fin"])
def test_spar_requires_all_part_digests(role, validator_class):
    validator = validator_class({**SCHEMA, "$ref": "#/$defs/sparResult"})
    result = load_file("spar-result.json")
    del result["spars"]["wing_spar"]["halves"]["right"]["step_sha256"][role]
    assert not validator.is_valid(result)


@pytest.mark.parametrize(("changed", "value", "w8_current", "w9_current"), [
    ("outer_panel_right", "new-panel", False, False),
    ("centre_section", "new-centre-section", False, False),
    ("tip_fin_left", "new-capped-fin", False, False),
    ("airframe", "new-assembled-airframe", True, False),
    ("elevon_left", "new-elevon", True, False),
    ("datum_offset_xyz_m", [0.03, 0, 0.01], False, False),
    ("workbook_sha256", "new-workbook", False, False),
    ("catalog_sha256", "new-catalog", True, False),
])
def test_evidence_cannot_be_reused_after_source_change(
    manifest, changed, value, w8_current, w9_current,
):
    spar = load_file("spar-result.json")
    envelope = load_file("envelope-result.json")
    halves = spar["spars"]["wing_spar"]["halves"]
    sources = {
        **envelope["step_sha256"],
        "datum_offset_xyz_m": manifest["datum_offset_xyz_m"],
        "workbook_sha256": envelope["workbook_sha256"],
        "catalog_sha256": envelope["catalog_sha256"],
    }
    assert spar["datum_offset_xyz_m"] == envelope["datum_offset_xyz_m"] == sources["datum_offset_xyz_m"]
    assert spar["workbook_sha256"] == envelope["workbook_sha256"]
    sources[changed] = value
    model_inputs = ("datum_offset_xyz_m", "workbook_sha256")
    assert w8_current == (
        all(spar[field] == sources[field] for field in model_inputs)
        and all(
            half["step_sha256"][role] == sources[role if role == "centre_section" else f"{role}_{side}"]
            for side, half in halves.items() for role in half["step_sha256"]
        )
    )
    assert w9_current == (
        all(envelope[field] == sources[field] for field in (*model_inputs, "catalog_sha256"))
        and all(digest == sources[role] for role, digest in envelope["step_sha256"].items())
    )
