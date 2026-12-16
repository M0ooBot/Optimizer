"""Exercise M6 release inventory checks with temporary repository fixtures."""

from hashlib import sha256
from io import BytesIO
import json
from zipfile import BadZipFile, ZipFile

import pytest

from tools import fw_m6_manifest as inventory


UI_REVISION = "f" * 40
PRESSURE_CHUNKS = "performance/release/chunks"


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def json_file(path, document):
    write(path, (json.dumps(document, sort_keys=True) + "\n").encode())


@pytest.fixture
def complete(tmp_path):
    root = tmp_path
    study = root / inventory.STUDY
    for name in (*inventory.SOURCE_PINS, f"{inventory.STUDY}/RELEASE.md",
                 f"{inventory.STUDY}/performance/README.md"):
        write(root / name, b"Evidence\r\n")
    write(study / "review/.gitattributes", b"*.jsonl text eol=lf\r\n")
    write(study / "review/extra/archive.tar.gz", b"\x1f\x8b\r\n\x00")
    json_file(root / inventory.SEALED_M5, {"schema": inventory.archive.SCHEMA, "status": "complete"})
    result = "b" * 64
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr(f"{result}-0", b"compressed fixture\r\n")
    chunk = stream.getvalue()
    write(study / PRESSURE_CHUNKS / "00000.zip", chunk)
    json_file(study / inventory.PRESSURE_RELEASE, {
        "schema": inventory.PRESSURE_SCHEMA, "reference": None,
        "chunks": {"00000": {"sha256": sha256(chunk).hexdigest(), "members": [f"{result}-0"]}},
        "objects": {result: [["00000", f"{result}-0"]]},
        "sample": {"files": {"result.json.gz": result}},
        "report": {"label": "pressure-cold", "result_sha256": result},
    })
    return root, study


def test_deterministic_inventory_pins_sources_and_normalizes_text(complete, monkeypatch):
    root, study = complete
    monkeypatch.setattr(inventory.archive, "BLOCK_SIZE", 9)
    recorded = inventory.build(root, ui_revision=UI_REVISION)
    assert recorded["status"] == "complete"
    assert recorded["plane_ui_revision"] == UI_REVISION
    assert recorded["upstream"]["sealed_m5_manifest"]["path"] == inventory.SEALED_M5
    assert len(recorded["source"]) == len(inventory.SOURCE_PINS)
    names = [entry["path"] for entry in recorded["artifacts"]]
    assert names == sorted(names)
    assert f"{inventory.STUDY}/{inventory.MANIFEST}" not in names
    binary = next(item for item in recorded["artifacts"] if item["path"].endswith("archive.tar.gz"))
    assert binary["encoding"] == "binary"
    assert binary["sha256"] == sha256(b"\x1f\x8b\r\n\x00").hexdigest()

    output = study / inventory.MANIFEST
    inventory.archive.write_manifest(output, recorded)
    first = output.read_bytes()
    write(study / "RELEASE.md", b"Evidence\n")
    write(study / "review/.gitattributes", b"*.jsonl text eol=lf\n")
    write(root / inventory.SOURCE_PINS[0], b"Evidence\n")
    assert inventory.verify(root, inventory.archive.read_json(output), ui_revision=UI_REVISION) == len(names)
    inventory.archive.write_manifest(output, inventory.build(root, ui_revision=UI_REVISION))
    assert output.read_bytes() == first


@pytest.mark.parametrize("name", inventory.REQUIRED)
def test_build_and_verify_require_complete_release(complete, name):
    root, study = complete
    recorded = inventory.build(root, ui_revision=UI_REVISION)
    (study / name).unlink()
    with pytest.raises(ValueError, match="Incomplete M6 release.*" + name):
        inventory.build(root, ui_revision=UI_REVISION)
    with pytest.raises(ValueError, match="Incomplete M6 release.*" + name):
        inventory.verify(root, recorded)


def test_pressure_release_requires_indexed_chunk_with_original_digest(complete):
    root, study = complete
    chunk = study / PRESSURE_CHUNKS / "00000.zip"
    original = chunk.read_bytes()
    chunk.unlink()
    with pytest.raises(ValueError, match="Missing constrained request chunks"):
        inventory.build(root, ui_revision=UI_REVISION)
    write(chunk, original.replace(b"\r\n", b"\n"))
    with pytest.raises(ValueError, match="Chunk SHA-256 or size differs"):
        inventory.build(root, ui_revision=UI_REVISION)
    write(chunk, original)
    write(chunk.with_name("00001.zip"), original)
    with pytest.raises(ValueError, match="Unindexed chunk"):
        inventory.build(root, ui_revision=UI_REVISION)


@pytest.mark.parametrize("name", (
    "review/inputs/tern/runs/t24/result.json",
    "cfd/rehearsal/installation-w9.json",
    inventory.PRESSURE_RELEASE,
))
def test_rejects_line_ending_changes_to_proof_bound_records(complete, name):
    root, study = complete
    proof = study / name
    if not proof.exists():
        json_file(proof, {"synthetic": True})
    raw = proof.read_bytes()
    recorded = inventory.build(root, ui_revision=UI_REVISION)
    entry = next(item for item in recorded["artifacts"] if item["path"] == f"{inventory.STUDY}/{name}")
    assert entry["encoding"] == "exact"
    assert entry["sha256"] == sha256(raw).hexdigest()
    write(proof, raw.replace(b"\n", b"\r\n"))
    with pytest.raises(ValueError, match="M6 evidence inventory differs.*" + name):
        inventory.verify(root, recorded)


def test_pressure_reference_compares_exact_release_bytes(complete):
    root, study = complete
    reference = root / inventory.M3_REFERENCE
    json_file(reference, {"schema": "reference-fixture"})
    raw = reference.read_bytes()
    release = study / inventory.PRESSURE_RELEASE
    manifest = inventory.archive.read_json(release)
    json_file(release, manifest | {"reference": sha256(raw).hexdigest()})

    recorded = inventory.build(root, ui_revision=UI_REVISION)
    write(reference, raw.replace(b"\n", b"\r\n"))
    with pytest.raises(ValueError, match="Constrained request reference digest differs"):
        inventory.verify(root, recorded)


def test_pressure_rejects_non_zip_even_with_matching_digest(complete):
    root, study = complete
    contents = b"Not a ZIP"
    write(study / PRESSURE_CHUNKS / "00000.zip", contents)
    index = study / inventory.PRESSURE_RELEASE
    release = inventory.archive.read_json(index)
    release["chunks"]["00000"]["sha256"] = sha256(contents).hexdigest()
    json_file(index, release)
    with pytest.raises(BadZipFile):
        inventory.build(root, ui_revision=UI_REVISION)


def test_verify_reports_missing_added_binary_and_source_changes(complete):
    root, study = complete
    removed = study / "review/note.jsonl"
    write(removed, b"{}\n")
    recorded = inventory.build(root, ui_revision=UI_REVISION)
    removed.unlink()
    write(study / "review/added.md", b"Added\n")
    write(study / "review/extra/archive.tar.gz", b"\x1f\x8b\n\x00")
    write(root / "docs/FW_SAVED_READER.md", b"Changed\n")

    with pytest.raises(ValueError) as error:
        inventory.verify(root, recorded)
    for name in ("note.jsonl", "added.md", "archive.tar.gz", "docs/FW_SAVED_READER.md"):
        assert name in str(error.value)


def test_verify_requires_recorded_upstream_bindings_and_expected_ui_revision(complete):
    root, _ = complete
    before_followup = inventory.build(root, ui_revision=UI_REVISION)
    followup = root / inventory.FOLLOWUP_M5
    json_file(followup / "manifest.json", {"schema": "fw-m5-follow-up-evidence-v1", "status": "complete"})
    json_file(followup / "release/release.json", {"schema": "fw-m4-offline-publication-v1"})
    with pytest.raises(ValueError, match="m5_followup_manifest.*m5_followup_release"):
        inventory.verify(root, before_followup)

    recorded = inventory.build(root, ui_revision=UI_REVISION)
    assert inventory.verify(root, recorded) > 0
    assert recorded["upstream"]["m5_followup_release"]["sha256"]
    with pytest.raises(ValueError, match="Plane UI revision differs"):
        inventory.verify(root, recorded, ui_revision="c" * 40)
    with pytest.raises(ValueError, match="full lowercase Git SHA-1"):
        inventory.build(root, ui_revision=UI_REVISION[:8])
    (root / inventory.SEALED_M5).unlink()
    with pytest.raises(ValueError, match="m5/manifest.json"):
        inventory.verify(root, recorded)


@pytest.mark.parametrize("name", ("review/link.md", "review/dir", inventory.MANIFEST))
def test_inventory_rejects_links_including_its_own_path(complete, name):
    root, study = complete
    link = study / name
    target = root / name
    if name == "review/dir":
        target.mkdir(parents=True)
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
    except OSError as error:
        pytest.skip(f"Cannot create symlink: {error}")
    with pytest.raises(ValueError, match="Symlink or junction.*" + name):
        inventory.build(root, ui_revision=UI_REVISION)


def test_inventory_rejects_windows_junction(complete):
    winapi = pytest.importorskip("_winapi")
    root, study = complete
    target = root / "external"
    target.mkdir()
    junction = study / "review/external"
    winapi.CreateJunction(str(target), str(junction))
    try:
        with pytest.raises(ValueError, match="Symlink or junction in M6 evidence: review/external"):
            inventory.build(root, ui_revision=UI_REVISION)
    finally:
        junction.rmdir()
