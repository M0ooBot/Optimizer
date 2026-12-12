"""Catalog CAD evidence is reproducible where recorded and stated as missing where not."""

import hashlib
import json
import shutil
import subprocess
import sys

import pytest

from tools.validate_catalog_geometry import (
    DEFAULT_CATALOG, UncommittedSourceAbsent, check_record, checked_source, derive_geometry, validate_entry,
)

REPO = DEFAULT_CATALOG.parents[1]
ENTRIES = {path.stem: json.loads(path.read_bytes()) for path in sorted(DEFAULT_CATALOG.glob("*.json"))}
WITH_STEP = [name for name, entry in ENTRIES.items() if entry.get("geometry_source")]


def _entry(name, **changes):
    return json.loads(json.dumps(ENTRIES[name])) | changes


def _without_step(name, **changes):
    entry = _entry(name, **changes)
    entry.pop("geometry_source", None)
    entry.pop("geometry_mm", None)
    return entry


@pytest.fixture(params=WITH_STEP)
def entry_with_step(request):
    entry = _entry(request.param)
    try:
        checked_source(entry, DEFAULT_CATALOG)
    except UncommittedSourceAbsent as absent:
        pytest.skip(str(absent))
    return entry


@pytest.mark.parametrize("name", ENTRIES)
def test_every_catalog_entry_records_its_step_or_its_approval_says_it_has_none(name):
    assert ENTRIES[name]["id"] == name
    check_record(ENTRIES[name], DEFAULT_CATALOG)


def test_every_recorded_step_is_the_reviewed_file(entry_with_step):
    assert checked_source(entry_with_step, DEFAULT_CATALOG).is_file()


def test_every_recorded_step_regenerates_the_numeric_installation_geometry(entry_with_step):
    pytest.importorskip("cadquery")
    validate_entry(entry_with_step, DEFAULT_CATALOG)


def test_sources_marked_unredistributable_are_the_ones_git_ignores():
    ignored = (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
    marked = {name for name in WITH_STEP if ENTRIES[name]["geometry_source"].get("redistributable") is False}
    assert marked == {name for name in WITH_STEP if f"data/catalog/sources/{name}/" in ignored}


def test_approved_motor_needs_a_step_record(tmp_path):
    motor = _entry("tmotor-mn2806-evo-650", approval="approved")
    assert check_record(motor, DEFAULT_CATALOG) is True
    motor["geometry_mm"].pop("output_shaft")
    with pytest.raises(ValueError, match="output shaft"):
        check_record(motor, DEFAULT_CATALOG)
    motor["geometry_mm"] = {}
    with pytest.raises(ValueError, match="needs regenerated geometry"):
        check_record(motor, DEFAULT_CATALOG)
    motor = _entry("tmotor-mn2806-evo-650", approval="approved")
    motor["geometry_source"].pop("sha256")
    with pytest.raises(ValueError, match="STEP source and SHA-256"):
        check_record(motor, DEFAULT_CATALOG)
    motor = _without_step("tmotor-mn2806-evo-650", approval="approved",
                          approval_gaps=["No matching detailed STEP located"])
    with pytest.raises(ValueError, match="approved motor needs a recorded STEP"):
        check_record(motor, tmp_path)


@pytest.mark.parametrize("name", ["skywalker-30-mini", "cnhl-3000", "aero-naut-camcarbon-9x6-folding", "radiomaster-er4"])
def test_other_approved_parts_may_lack_a_step_only_if_they_say_so(name):
    part = _without_step(name, approval="approved", approval_gaps=["Weigh the part"])
    with pytest.raises(ValueError, match="must say so in approval_gaps"):
        check_record(part, DEFAULT_CATALOG)
    part["approval_gaps"].append("No matching detailed STEP located")
    assert check_record(part, DEFAULT_CATALOG) is False
    with pytest.raises(ValueError, match="no STEP source to verify"):
        validate_entry(part, DEFAULT_CATALOG)
    part["geometry_mm"] = {"envelope": {"min": [0, 0, 0], "max": [1, 1, 1]}}
    with pytest.raises(ValueError, match="needs the STEP source"):
        check_record(part, DEFAULT_CATALOG)


@pytest.mark.parametrize("approval", ["approved", "proposed"])
def test_a_step_file_the_entry_does_not_record_fails(tmp_path, approval):
    part = _entry("skywalker-20-mini", approval=approval)
    folder = tmp_path / "sources" / part["id"]
    folder.mkdir(parents=True)
    (folder / "maker-drawing.pdf").write_bytes(b"%PDF")
    assert check_record(part, tmp_path) is False
    (folder / "maker").mkdir()
    (folder / "maker" / "ESC.STP").write_bytes(b"ISO-10303-21;\n")
    with pytest.raises(ValueError, match="sources/skywalker-20-mini holds ESC.STP, but the entry records no STEP source"):
        check_record(part, tmp_path)


def test_a_recorded_step_contradicts_a_statement_that_there_is_none():
    entry = _entry("sg90", approval_gaps=["No matching detailed STEP located"])
    with pytest.raises(ValueError, match="also says it has none"):
        check_record(entry, DEFAULT_CATALOG)


def test_only_an_uncommitted_source_may_be_absent(tmp_path):
    with pytest.raises(UncommittedSourceAbsent, match="sources/modalai-m0184/M0184_RevA.step is absent"):
        checked_source(_entry("modalai-m0184"), tmp_path)
    with pytest.raises(ValueError, match="source is missing") as missing:
        checked_source(_entry("sg90"), tmp_path)
    assert not isinstance(missing.value, UncommittedSourceAbsent)
    # A local copy that is not the reviewed file still fails.
    entry = _entry("modalai-m0184")
    path = tmp_path / entry["geometry_source"]["file"]
    path.parent.mkdir(parents=True)
    path.write_bytes(b"ISO-10303-21;\n")
    with pytest.raises(ValueError, match="SHA-256 disagrees"):
        checked_source(entry, tmp_path)


def test_command_line_reports_absent_and_unrecorded_steps_without_verifying_them(tmp_path):
    def run(*entries):
        for path in tmp_path.glob("*.json"):
            path.unlink()
        for entry in entries:
            (tmp_path / f"{entry['id']}.json").write_text(json.dumps(entry), encoding="utf-8")
        return subprocess.run([sys.executable, "-m", "tools.validate_catalog_geometry", "--catalog", str(tmp_path)],
                              cwd=REPO, capture_output=True, text=True)

    esc = _without_step("skywalker-30-mini", approval="approved", approval_gaps=["No matching detailed STEP located"])
    result = run(esc)
    assert result.returncode == 0
    assert result.stdout == "skywalker-30-mini: no STEP recorded, so there is no geometry to verify\n"
    result = run(esc, _entry("tmotor-mn2806-evo-650", approval="approved"))
    assert result.returncode == 1
    assert "tmotor-mn2806-evo-650: NOT VERIFIED. sources/tmotor-mn2806-evo-650/" in result.stdout
    assert "geometry verified" not in result.stdout
    assert "1 of 2 entries not verified" in result.stderr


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
    entry["geometry_mm"] = {"frame": "Synthetic native file frame",
                            "envelope": {"min": [-15, -7.5, -2.5], "max": [15, 7.5, 2.5]}}
    entry["approval_gaps"] = []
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


def test_recorded_propeller_step_must_be_the_measured_deployed_assembly(tmp_path):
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
    entry["approval_gaps"] = []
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
