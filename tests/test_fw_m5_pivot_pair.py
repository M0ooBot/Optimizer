import json

import pytest

from tools import fw_m5_pivot_pair as diagnostic


def test_physical_projection_keeps_values_and_drops_attempt_telemetry():
    left = {"state": {"force_n": [2., 4.], "parent_state_sha256": "a"}, "counts": {"electrical_solves": 1}}
    right = {"state": {"force_n": [2., 4.], "parent_state_sha256": "b"}, "counts": {"electrical_solves": 0}}
    assert diagnostic.normalized(left) == diagnostic.normalized(right)
    right["state"]["force_n"][1] = 4.00001
    assert diagnostic.normalized(left) != diagnostic.normalized(right)


def test_portable_chunks_round_trip_and_detect_tampering(tmp_path, monkeypatch):
    from tools import fw_m4_public

    raw = tmp_path / "raw"
    raw.mkdir()
    digest = "a" * 64
    result = {"results": dict.fromkeys(diagnostic.ARMS, digest)}
    (raw / "pair.json").write_text(json.dumps(result))

    def capture(folder, store, python):
        return {"original": {"result.json.gz": digest}, "object": store.put(folder.name.encode())}, None

    def materialize(store, sample, target):
        target.mkdir()
        assert store.fetch(sample["object"]) == target.name.encode()

    monkeypatch.setattr(fw_m4_public, "capture", capture)
    monkeypatch.setattr(fw_m4_public, "verify_redactions", lambda *_: None)
    monkeypatch.setattr(fw_m4_public, "materialize", materialize)
    monkeypatch.setattr(diagnostic, "compare", lambda _: result)
    monkeypatch.setattr(diagnostic, "passes", lambda _: True)
    release = tmp_path / "release"
    diagnostic.pack(raw, release)
    assert diagnostic.verify_archive(release)
    chunk = release / "chunks" / "00000.zip"
    chunk.write_bytes(chunk.read_bytes() + b"changed")
    with pytest.raises(ValueError, match="chunk size or digest differs"):
        diagnostic.verify_archive(release)
