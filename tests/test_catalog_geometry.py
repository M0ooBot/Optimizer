"""New catalog approvals carry offline reproducible exact-variant STEP evidence."""

import hashlib
import json
import shutil

import pytest

from tools.validate_catalog_geometry import DEFAULT_CATALOG, checked_source, derive_geometry, validate_entry


def _approved_entries():
    for path in sorted(DEFAULT_CATALOG.glob("*.json")):
        entry = json.loads(path.read_bytes())
        if entry["approval"] == "approved":
            assert entry["id"] == path.stem
            yield entry


def test_current_catalog_approvals_require_original_step_evidence():
    for entry in _approved_entries():
        checked_source(entry, DEFAULT_CATALOG)
        assert entry["geometry_mm"]["frame"]


def test_current_catalog_approvals_regenerate_the_numeric_installation_geometry():
    pytest.importorskip("cadquery")
    for entry in _approved_entries():
        validate_entry(entry, DEFAULT_CATALOG)


def test_approval_rejects_missing_or_mismatched_sources(tmp_path):
    entry = json.loads((DEFAULT_CATALOG / "sg90.json").read_bytes())
    source = entry.pop("geometry_source")
    entry["approval"] = "approved"
    with pytest.raises(ValueError, match="detailed STEP source"):
        checked_source(entry, tmp_path)
    entry["geometry_source"] = source
    with pytest.raises(ValueError, match="source is missing"):
        checked_source(entry, tmp_path)
    path = tmp_path / source["file"]
    path.parent.mkdir(parents=True)
    shutil.copyfile(DEFAULT_CATALOG / source["file"], path)
    source["part_number"] = "SG92R"
    with pytest.raises(ValueError, match="part number"):
        checked_source(entry, tmp_path)
    source["part_number"] = "SG90"
    assert checked_source(entry, tmp_path) == path.resolve()
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="SHA-256 disagrees"):
        checked_source(entry, tmp_path)


def test_verified_sg90_geometry_can_be_reproduced_and_detects_changed_dimensions():
    pytest.importorskip("cadquery")
    sg90 = json.loads((DEFAULT_CATALOG / "sg90.json").read_bytes())
    validate_entry(sg90, DEFAULT_CATALOG)
    sg90["geometry_mm"]["envelope"]["max"][0] += .1
    with pytest.raises(ValueError, match="Stored numeric geometry disagrees"):
        validate_entry(sg90, DEFAULT_CATALOG)


def test_receiver_cannot_be_approved_with_a_box_surrogate(tmp_path):
    cq = pytest.importorskip("cadquery")
    entry = json.loads((DEFAULT_CATALOG / "radiomaster-er4.json").read_bytes())
    relative = "sources/radiomaster-er4/envelope.step"
    path = tmp_path / relative
    path.parent.mkdir(parents=True)
    cq.exporters.export(cq.Workplane().box(30, 15, 5), str(path))
    entry["geometry_source"] = dict(
        file=relative, supplied="Synthetic test geometry", identity_basis="Unit test box",
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(), maker=entry["maker"],
        part_number=entry["part_number"], derivation="tools/validate_catalog_geometry.py",
    )
    entry["geometry_mm"] = {"frame": "Synthetic native file frame"}
    with pytest.raises(ValueError, match="six-face envelope box"):
        validate_entry(entry, tmp_path)


def test_motor_catalog_derives_envelope_and_signed_shaft_in_step_axes(tmp_path):
    cq = pytest.importorskip("cadquery")
    entry = json.loads((DEFAULT_CATALOG / "kde2315xf-965.json").read_bytes())
    relative = "sources/kde2315xf-965/synthetic-motor.step"
    path = tmp_path / relative
    path.parent.mkdir(parents=True)
    cq.exporters.export(cq.Workplane("XY").circle(5.).extrude(10.).faces("<Z").workplane()
                        .circle(2.).extrude(3.), str(path))
    source = entry["geometry_source"]
    source.update(file=relative, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                  output_shaft={"direction": [0, 0, -1], "through_mm": [0, 0, 0], "diameter_mm": 4})
    geometry = derive_geometry(entry, tmp_path)
    assert geometry["envelope"] == {"min": [-5., -5., -3.], "max": [5., 5., 10.]}
    assert geometry["output_shaft"] == {"base": [0., 0., 0.], "tip": [0., 0., -3.],
                                         "direction": [0, 0, -1], "radius": 2.}
    entry["geometry_mm"] = {**geometry, "frame": "Synthetic native file frame"}
    validate_entry(entry, tmp_path)
    source["output_shaft"]["diameter_mm"] = 3
    with pytest.raises(ValueError, match="no cylindrical face"):
        validate_entry(entry, tmp_path)


def test_propeller_approval_requires_a_measured_deployed_assembly(tmp_path):
    import math

    cq = pytest.importorskip("cadquery")
    entry = json.loads((DEFAULT_CATALOG / "aero-naut-camcarbon-8x4-folding.json").read_bytes())
    relative = f"sources/{entry['id']}/deployed.step"
    path = tmp_path / relative
    path.parent.mkdir(parents=True)
    blades = cq.Workplane("XY").box(40., 4., 2., centered=(True, True, False))
    hub = cq.Workplane("XY").circle(2.).extrude(4.)
    cq.exporters.export(blades.union(hub).translate((0, 0, 27)), str(path))
    entry["geometry_source"] = dict(
        file=relative, supplied="Synthetic installed assembly", identity_basis="Unit test flight position",
        maker=entry["maker"], part_number=entry["part_number"],
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(), derivation="tools/validate_catalog_geometry.py",
        hub_axis={"direction": [0, 0, -1], "through_mm": [0, 0, 0], "diameter_mm": 4},
    )
    entry["approval"] = "approved"
    entry["geometry_mm"] = dict(frame="Synthetic native STEP axes", **derive_geometry(entry, tmp_path))
    with pytest.raises(ValueError, match="blades at the flight position"):
        validate_entry(entry, tmp_path)

    entry["geometry_source"]["deployed_assembly"] = True
    measured = derive_geometry(entry, tmp_path)
    actual_diameter = 2 * math.hypot(20., 2.)
    assert actual_diameter <= measured["swept_diameter_mm"] < actual_diameter + .1
    assert measured["swept_axial_limits_mm"] == pytest.approx([-31., -27.], abs=.0001)
    entry["geometry_mm"].update(measured)
    validate_entry(entry, tmp_path)
