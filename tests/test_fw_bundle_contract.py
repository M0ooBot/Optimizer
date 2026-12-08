import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from planeopt.mvp_candidate import _sections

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
    assert wing[-1].le_mm == fin[0].le_mm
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
