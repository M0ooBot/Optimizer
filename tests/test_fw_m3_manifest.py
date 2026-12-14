import copy
import json
from pathlib import Path

import pytest

from tools import fw_m3_manifest as manifest


@pytest.fixture
def evidence(tmp_path):
    for patterns in manifest.REQUIRED.values():
        for pattern in patterns:
            path = tmp_path / manifest.STUDY / pattern.replace("*", "0")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"evidence\n")
    for label in manifest.EXPANDED_LABELS:
        release = tmp_path / manifest.STUDY / "expanded" / "requests" / label / "release.json"
        files = {file.name: "0" * 64 for file in release.parent.iterdir() if file != release}
        release.write_text(json.dumps({"files_sha256": files}), encoding="utf-8")
    for filename in manifest.FIXTURES:
        path = tmp_path / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture\n")
    return tmp_path


def test_stable_across_text_checkout_styles(evidence):
    first = manifest.build(evidence, manifest.SOURCE_REVISIONS)
    for filename in ("direct-protocol.md", "history-replay.json"):
        (evidence / manifest.STUDY / filename).write_bytes(b"evidence\r\n")
    (evidence / manifest.MANIFEST).write_bytes(manifest.canonical(first))
    assert manifest.build(evidence, manifest.SOURCE_REVISIONS) == first
    assert manifest.verify(evidence, first) == len(first["artifacts"])


def test_artifacts_are_sorted_by_serialized_posix_path(evidence):
    study = evidence / manifest.STUDY
    (study / "prefix.md").write_bytes(b"report\n")
    (study / "prefix").mkdir()
    (study / "prefix/nested.md").write_bytes(b"nested report\n")

    record = manifest.build(evidence, manifest.SOURCE_REVISIONS)
    paths = [entry["path"] for entry in record["artifacts"]]
    assert paths == sorted(paths)

    record["artifacts"].reverse()
    with pytest.raises(ValueError, match="Artifact inventory differs: manifest structure"):
        manifest.verify(evidence, record)


def test_rejects_binary_change_and_new_unlisted_file(evidence):
    record = manifest.build(evidence, manifest.SOURCE_REVISIONS)
    study = evidence / manifest.STUDY
    (study / "direct-smoke-evidence.tar.gz").write_bytes(b"evidence\r\n")
    (study / "additional.md").write_bytes(b"new report\n")
    with pytest.raises(ValueError, match=r"additional.md, .*direct-smoke-evidence.tar.gz"):
        manifest.verify(evidence, record)


def test_missing_required_run_cannot_be_frozen(evidence):
    (evidence / manifest.STUDY / "expanded/requests/mesh-six/evidence-0.zip").unlink()
    with pytest.raises(ValueError, match="Missing mesh-six evidence"):
        manifest.build(evidence, manifest.SOURCE_REVISIONS)


def test_identity_changes_are_independent(evidence):
    first = manifest.build(evidence, manifest.SOURCE_REVISIONS)
    revisions = dict(manifest.SOURCE_REVISIONS, expanded="1" * 40)
    second = manifest.build(evidence, revisions)
    assert first["source"] != second["source"]
    assert first["fixture"] == second["fixture"]
    assert first["protocol"] == second["protocol"]
    forged = copy.deepcopy(first)
    forged["source"]["bindings"] = revisions
    with pytest.raises(ValueError, match="identity differs"):
        manifest.verify(evidence, forged)
    (evidence / Path(manifest.FIXTURES[1])).write_bytes(b"another mission\n")
    with pytest.raises(ValueError, match="identity differs"):
        manifest.verify(evidence, first)


@pytest.mark.parametrize("filename", [
    "expanded/mesh-six-timing.json",
    "expanded/mesh-six-mission.json",
    "expanded/requests/mesh-six/client.json",
    "expanded/requests/mesh-six/client-events.jsonl",
])
def test_missing_expanded_ledgers_cannot_be_frozen(evidence, filename):
    (evidence / manifest.STUDY / filename).unlink()
    with pytest.raises(ValueError, match="Missing mesh-six evidence"):
        manifest.build(evidence, manifest.SOURCE_REVISIONS)


def test_missing_second_listed_zip_part_cannot_be_frozen(evidence):
    release = evidence / manifest.STUDY / "expanded" / "requests" / "mesh-six" / "release.json"
    listing = json.loads(release.read_text(encoding="utf-8"))
    listing["files_sha256"]["evidence-1.zip"] = "0" * 64
    release.write_text(json.dumps(listing), encoding="utf-8")
    with pytest.raises(ValueError, match=r"Missing mesh-six release file evidence-1\.zip"):
        manifest.build(evidence, manifest.SOURCE_REVISIONS)


@pytest.mark.parametrize("filename", [
    "expanded/expanded-cold-cases.csv",
    "expanded/mesh-six-cases.csv",
    "expanded/sensitivity-plus9-cases.csv",
    "expanded/historical-launch-comparison.csv",
    "expanded/historical-roll-comparison.csv",
    "expanded/plus9-comparison.csv",
])
def test_missing_published_csv_cannot_be_frozen(evidence, filename):
    (evidence / manifest.STUDY / filename).unlink()
    with pytest.raises(ValueError, match=filename):
        manifest.build(evidence, manifest.SOURCE_REVISIONS)
