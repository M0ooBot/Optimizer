import sys

import pytest

from tools.fw_study_1b import verify


@pytest.mark.parametrize("old_inventory_valid", [True, False])
def test_write_is_limited_to_study1b_inventory(tmp_path, monkeypatch, old_inventory_valid):
    original_manifest = tmp_path / "issue28.sha256"
    original_bytes = b"frozen issue 28 inventory\r\n"
    original_manifest.write_bytes(original_bytes)
    old_file = tmp_path / "study1.txt"
    old_file.write_text("Study 1 evidence\n", encoding="utf-8")
    new_file = tmp_path / "study1b.txt"
    new_file.write_text("Study 1B evidence\n", encoding="utf-8")
    old_manifest = tmp_path / "study1.sha256"
    new_manifest = tmp_path / "study1b.sha256"
    plan = tmp_path / "recompute.json"
    plan.write_text("{}\n", encoding="utf-8")

    monkeypatch.setattr(verify.study1, "ROOT", tmp_path)
    monkeypatch.setattr(verify.study1, "INVENTORY", old_manifest)
    monkeypatch.setattr(verify.study1, "verify_frozen", lambda: "issue 28 checked")
    monkeypatch.setattr(verify.study1, "evidence_files", lambda: [old_file])
    monkeypatch.setattr(verify.study1, "verify_links", lambda: 0)
    monkeypatch.setattr(verify.original, "main", lambda: 0)
    monkeypatch.setattr(verify, "ROOT", tmp_path)
    monkeypatch.setattr(verify, "PINS", {})
    monkeypatch.setattr(verify, "INVENTORY", new_manifest)
    monkeypatch.setattr(verify, "MANIFEST", plan)
    monkeypatch.setattr(verify, "files", lambda: [new_file])
    monkeypatch.setattr(verify, "links", lambda: 0)
    monkeypatch.setattr(verify, "recompute", lambda check: 0)
    monkeypatch.setattr(sys, "argv", ["verify", "--write"])

    old_expected = verify.study1.build_inventory([old_file])
    old_bytes = (old_expected if old_inventory_valid else "corrupted\n").replace("\n", "\r\n").encode("utf-8")
    old_manifest.write_bytes(old_bytes)

    assert verify.main() == (0 if old_inventory_valid else 1)
    assert old_manifest.read_bytes() == old_bytes
    assert original_manifest.read_bytes() == original_bytes
    if old_inventory_valid:
        assert new_manifest.read_bytes() == verify.study1.build_inventory([new_file]).encode("utf-8")
    else:
        assert not new_manifest.exists()
