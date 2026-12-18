"""Synthetic repository fixtures for the stdlib M5 inventory."""

from hashlib import sha256
import json
from zipfile import ZipFile

import pytest

from tools import fw_m5_manifest as inventory


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def json_file(path, data):
    write(path, json.dumps(data).encode())


def campaign(study, directory, arms):
    base = study / directory
    digest = sha256(directory.encode()).hexdigest()
    labels = [f"{round_name}-{arm}" for round_name in inventory.ROUNDS for arm in arms]
    write(base / "results.md", b"Report\r\n")
    pairs = [f"{round_name}-{pair}" for round_name in inventory.ROUNDS for pair in inventory.PAIRS[directory]]
    json_file(base / "results.json", dict(schema="fw-m5-offline-report-v1", comparison_sha256=digest,
                                         new_solver_calls=0, paired_decisions=dict.fromkeys(pairs, {}),
                                         samples=dict.fromkeys(labels, dict(result_sha256=digest,
                                                                            mission_identity=digest))))
    raw = b"frozen numerical observation"
    key = sha256(raw).hexdigest()
    member = f"{key}-0"
    zip_path = base / "release/chunks/00000.zip"
    zip_path.parent.mkdir(parents=True)
    with ZipFile(zip_path, "w") as archive:
        archive.writestr(member, raw)
    release = dict(schema="fw-m4-offline-publication-v1", reference=None,
                   chunks={"00000": dict(sha256=sha256(zip_path.read_bytes()).hexdigest(), members=[member])},
                   objects={key: [["00000", member]]}, campaigns={"m5": dict(
                       original=digest, schedule=labels, conditioning={},
                       samples=dict.fromkeys(labels, {"original": {"result.json.gz": digest},
                                                      "mission_identities": [digest, digest]}),
                       metadata=dict.fromkeys(["comparison.json", "comparison-timing.json", "samples.json",
                                               *(f"audit-{pair}.json" for pair in pairs)],
                                              dict(original=digest, public=key)))})
    json_file(base / "release/release.json", release)
    return base, release


@pytest.fixture
def full(tmp_path):
    study = tmp_path / inventory.STUDY
    for name in inventory.REQUIRED:
        write(study / name, b"evidence\n")
    pair = study / "native/private-pivot-pair/release/release.json"
    pins = dict(stock="a" * 64, private="b" * 64)
    json_file(pair, dict(schema="fw-m5-private-pivot-archive-v1", reference=None, objects={}, chunks={},
                         original_pair={"results": pins}, portable_pair={"results": pins},
                         samples={key: {"original": {"result.json.gz": value},
                                        "files": {"result.json.gz": value}} for key, value in pins.items()}))
    json_file(tmp_path / inventory.M4_MANIFEST, {"schema": "fw-m4-evidence-v1"})
    for directory, arms in inventory.ARMS.items():
        campaign(study, directory, arms)
    return tmp_path, study


def test_full_inventory_and_lf_normalization(full, monkeypatch):
    root, study = full
    monkeypatch.setattr(inventory, "BLOCK_SIZE", 7)
    manifest = inventory.build(root)
    assert manifest["status"] == "complete"
    assert manifest["campaigns"]["original"]["published_samples"] == 12
    assert manifest["campaigns"]["follow-up"]["published_samples"] == 16
    inventory.write_manifest(study / inventory.MANIFEST, manifest)
    (study / "original/results.md").write_bytes(b"Report\n")
    assert inventory.verify(root, inventory.read_json(study / inventory.MANIFEST)) == len(manifest["artifacts"])
    assert all(not entry["path"].endswith("/m5/manifest.json") for entry in manifest["artifacts"])


def test_complete_requires_followup_and_partial_records_missing(full):
    root, study = full
    (study / "follow-up/results.json").unlink()
    (study / "follow-up/release/chunks/00000.zip").unlink()
    partial = inventory.build(root, partial=True)
    assert partial["missing"] == ["follow-up/release/chunks/00000.zip", "follow-up/results.json"]
    assert inventory.verify(root, partial, partial=True) > 0
    with pytest.raises(ValueError, match="Incomplete M5 evidence"):
        inventory.build(root)


def test_modified_binary_and_extra_chunk_are_rejected(full):
    root, study = full
    original = study / "original/release/chunks/00000.zip"
    raw = original.read_bytes()
    original.write_bytes(raw + b"tampered")
    with pytest.raises(ValueError, match="Chunk SHA-256 or size"):
        inventory.build(root)
    original.write_bytes(raw)
    write(original.with_name("99876.zip"), b"unindexed")
    with pytest.raises(ValueError, match="Unindexed chunk"):
        inventory.build(root, partial=True)


def test_m4_reference_and_native_evidence_are_bound(full):
    root, study = full
    recorded = inventory.build(root)
    json_file(root / inventory.M4_MANIFEST, {"schema": "fw-m4-evidence-v1", "changed": True})
    write(study / "native/pivot-evidence.tar.gz", b"changed\n")
    with pytest.raises(ValueError, match="native/pivot-evidence.tar.gz.*m4/manifest.json"):
        inventory.verify(root, recorded)


def test_rejects_release_bound_to_different_report(full):
    root, study = full
    path = study / "original/results.json"
    report = inventory.read_json(path)
    json_file(path, report | {"comparison_sha256": "a" * 64})
    with pytest.raises(ValueError, match="Report and release comparison binding differ"):
        inventory.build(root)


def test_chunk_member_index_must_match_zip_directory(full):
    root, study = full
    chunk = study / "original/release/chunks/00000.zip"
    with ZipFile(chunk, "w") as archive:
        archive.writestr("unindexed-member", b"wrong data")
    release_path = study / "original/release/release.json"
    release = inventory.read_json(release_path)
    release["chunks"]["00000"]["sha256"] = sha256(chunk.read_bytes()).hexdigest()
    json_file(release_path, release)
    with pytest.raises(ValueError, match="ZIP members differ"):
        inventory.build(root)


def test_detects_tampered_sample_and_missing_release_audit(full):
    root, study = full
    path = study / "original/release/release.json"
    release = inventory.read_json(path)
    campaign = release["campaigns"]["m5"]
    label = campaign["schedule"][0]
    previous = campaign["samples"][label]["original"]["result.json.gz"]
    campaign["samples"][label]["original"]["result.json.gz"] = "b" * 64
    json_file(path, release)
    with pytest.raises(ValueError, match="Report and release sample binding differ"):
        inventory.build(root)
    campaign["samples"][label]["original"]["result.json.gz"] = previous
    del campaign["metadata"]["audit-cold-scheduling.json"]
    json_file(path, release)
    partial = inventory.build(root, partial=True)
    assert partial["missing"] == ["original/release metadata audit-cold-scheduling.json"]
    with pytest.raises(ValueError, match="Incomplete M5 evidence"):
        inventory.build(root)
