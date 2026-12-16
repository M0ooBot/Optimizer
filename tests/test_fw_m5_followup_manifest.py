"""Exercise the sibling inventory, archive bindings and preserved M5 seal."""

import gzip
from hashlib import sha256
from io import BytesIO
import json
import tarfile
from zipfile import ZipFile

import pytest

from tools import fw_m5_followup_manifest as followup
from tools import fw_m5_manifest as archive


def encoded(document):
    return json.dumps(document, sort_keys=True).encode()


@pytest.fixture
def release_fixture(tmp_path):
    study = tmp_path / followup.STUDY
    for relative in followup.REQUIRED:
        path = study / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"evidence\r\n")
    sealed = tmp_path / followup.SEALED
    sealed.parent.mkdir(parents=True)
    sealed.write_bytes(encoded({"schema": archive.SCHEMA}))
    stock, candidate = "a" * 64, "b" * 64
    isolated = study / followup.VELOCITY
    with tarfile.open(isolated, "w:gz") as bundle:
        for name, record in (("build/build.json", {"stock": stock, "private": candidate}),
                             ("report.json", {"eligible": True})):
            contents = encoded(record)
            info = tarfile.TarInfo(name)
            info.size = len(contents)
            bundle.addfile(info, BytesIO(contents))
    signature = sha256(isolated.read_bytes()).hexdigest()
    (study / "results.md").write_text("Fixture summary\n")
    schedule = [[round_name, list(followup.ARMS if index % 2 == 0 else followup.ARMS[::-1])]
                for index, round_name in enumerate(archive.ROUNDS)]
    comparison = dict(
        experiment=followup.CAMPAIGN, arms=dict.fromkeys(followup.ARMS, {}), schedule=schedule,
        avl_sha256=stock, native_approval=f"M5FU-{followup.NATIVE_PROTOCOL}-{signature}-{candidate}",
    )
    comparison["arms"]["native-avl"] = {"avl_sha256": candidate}
    document = encoded(comparison)
    digest = sha256(document).hexdigest()
    labels = [f"{round_name}-{arm}" for round_name, arms in schedule for arm in arms]
    cases = {
        label: dict(result_sha256=sha256(label.encode()).hexdigest(),
                    mission_identity=candidate if label.endswith("-native-avl") else stock)
        for label in labels
    }
    pairs = {f"{round_name}-{pair}": {} for round_name in archive.ROUNDS for pair in followup.PAIRS}
    (study / "results.json").write_bytes(encoded(dict(
        schema="fw-m5-offline-report-v1", comparison_sha256=digest, new_solver_calls=0, samples=cases,
        paired_decisions=pairs,
    )))
    chunk = study / "release/chunks/00000.zip"
    chunk.parent.mkdir(parents=True)
    members = [f"{digest}-{index}" for index in range(2)]
    compressed = gzip.compress(document, mtime=0)
    midpoint = len(compressed) // 2
    with ZipFile(chunk, "w") as bundle:
        bundle.writestr(members[0], compressed[:midpoint])
        bundle.writestr(members[1], compressed[midpoint:])
    release = dict(
        schema="fw-m4-offline-publication-v1", reference=None, objects={digest: [["00000", member] for member in members]},
        chunks={"00000": dict(sha256=sha256(chunk.read_bytes()).hexdigest(), members=members)},
        campaigns={followup.CAMPAIGN: dict(
            original=digest, schedule=labels, conditioning={},
            metadata=dict.fromkeys(["comparison.json", "comparison-timing.json", "samples.json",
                                    *(f"audit-{label}.json" for label in pairs)], dict(original=digest, public=digest)),
            samples={label: dict(original={"result.json.gz": record["result_sha256"]},
                                 mission_identities=[record["mission_identity"]])
                     for label, record in cases.items()},
        )},
    )
    (study / followup.RELEASE).write_bytes(encoded(release))
    return tmp_path, study, release, comparison


def test_inventory_binds_seal_results_native_evidence_and_chunks(release_fixture):
    root, study, _, _ = release_fixture
    manifest = followup.build(root)
    assert manifest["status"] == "complete"
    assert manifest["campaign"]["published_samples"] == 16
    assert manifest["campaign"]["chunks"] == 1
    assert manifest["isolated_velocity"]["candidate_avl_sha256"] == "b" * 64
    (study / "campaign-protocol.md").write_bytes(b"evidence\n")
    assert followup.verify(root, manifest) > 0
    (root / followup.SEALED).write_bytes(encoded({"schema": archive.SCHEMA, "changed": True}))
    with pytest.raises(ValueError, match="m5/manifest.json"):
        followup.verify(root, manifest)


def test_missing_actual_chunk_is_partial_only(release_fixture):
    root, study, _, _ = release_fixture
    (study / "release/chunks/00000.zip").unlink()
    partial = followup.build(root, partial=True)
    assert partial["missing"] == ["release/chunks/00000.zip"]
    assert partial["status"] == "partial"
    with pytest.raises(ValueError, match="Incomplete follow-up"):
        followup.build(root)


def test_release_rejects_wrong_round_order(release_fixture):
    root, study, release, _ = release_fixture
    release["campaigns"][followup.CAMPAIGN]["schedule"].reverse()
    (study / followup.RELEASE).write_bytes(encoded(release))
    with pytest.raises(ValueError, match="frozen round order"):
        followup.build(root)


def test_approval_must_bind_actual_isolated_archive(release_fixture):
    _, study, _, comparison = release_fixture
    entry = archive.fingerprint(study / followup.VELOCITY, followup.VELOCITY)
    isolated = followup.isolated_binding(study, entry)
    followup.check_native_approval(comparison, isolated)
    comparison["native_approval"] = "approved"
    with pytest.raises(ValueError, match="verified isolated velocity"):
        followup.check_native_approval(comparison, isolated)


def test_frozen_chunk_hash_covers_binary_payload(release_fixture):
    root, study, _, _ = release_fixture
    chunk = study / "release/chunks/00000.zip"
    with chunk.open("ab") as stream:
        stream.write(b"added bytes")
    with pytest.raises(ValueError, match="Chunk SHA-256 or size differs"):
        followup.build(root)

def test_comparison_hash_checks_uncompressed_content(release_fixture):
    root, study, release, _ = release_fixture
    chunk = study / "release/chunks/00000.zip"
    index = release["chunks"]["00000"]
    first, second = index["members"]
    compressed = gzip.compress(b'{"tampered": true}', mtime=0)
    with ZipFile(chunk, "w") as bundle:
        bundle.writestr(first, compressed[:5])
        bundle.writestr(second, compressed[5:])
    index["sha256"] = sha256(chunk.read_bytes()).hexdigest()
    (study / followup.RELEASE).write_bytes(encoded(release))
    with pytest.raises(ValueError, match="comparison object differs from its content address"):
        followup.build(root)
