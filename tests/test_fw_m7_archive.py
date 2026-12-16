"""Portable, exact-byte archives for public routine runs."""

from hashlib import sha256
import json
from zipfile import ZipFile

import pytest

from tools import fw_m7_archive as archive


def _digest(data):
    return sha256(data).hexdigest()


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return _digest(data)


def _source(base, number, *, parent=None, revision="b06", extra=None):
    run_id = f"fw_routine-{number:032x}"
    root = base / "designs" / archive.DESIGN / "runs" / run_id
    relative = f"designs/{archive.DESIGN}/geometry/{revision}/sections.json"
    source = _write(root / "inputs" / relative, b"reviewed section data")
    data = b"shared native raw bytes\0" * 1000
    key = _digest(data)
    _write(root / "objects" / key, data)
    scheduler = _write(root / "scheduler.json", b"{}\n")
    record = dict(
        kind="mission", schema="fw-routine-result-v1", engine="fw-successor-routine-v1", status="completed",
        design_folder=archive.DESIGN, run_id=run_id, revision=revision, parent_run_id=parent[0] if parent else None,
        input_hashes={"parent_result_sha256": parent[1]} if parent else {},
        blob_index={key: f"objects/{key}"}, bindings={"snapshot_hashes": {relative: source}}, evidence_index={},
        scheduler_evidence=dict(file="scheduler.json", sha256=scheduler),
        **(extra or {}),
    )
    checksum = _write(root / "result.json", json.dumps(record).encode())
    return root, (run_id, checksum)


def _wheel(base):
    wheel = base / "planeopt-0.1.0-py3-none-any.whl"
    with ZipFile(wheel, "w") as out:
        out.writestr("planeopt/__init__.py", "")
        out.writestr("planeopt/fw_successor_routine_store.py", "")
        out.writestr("planeopt/fw_results.py", """\
def inspect_saved(design, run_id, action):
    if action == "list_results":
        return {"run": {"run_id": run_id}}
    return {"geometry": {"installation": {"W9": "open"}}}
""")
    return wheel


def _approval(base, wheel, identities, *, permitted=()):
    path = base / "review.json"
    path.write_text(json.dumps(dict(runs=dict(identities), wheel_sha256=_digest(wheel.read_bytes()),
                                    absolute_paths=permitted)), encoding="utf-8")
    return path


def test_pack_restore_replay_and_cross_run_dedup(tmp_path, monkeypatch, capfd):
    monkeypatch.setattr(archive, "PART_MEMBERS", 2)
    parent, first = _source(tmp_path, 1)
    child, second = _source(tmp_path, 2, parent=first)
    variant, third = _source(tmp_path, 3, revision="b06m7")
    wheel = _wheel(tmp_path)
    review = _approval(tmp_path, wheel, [first, second, third])
    output = tmp_path / "archive"
    manifest = archive.build(output, [parent, child, variant], wheel, review)
    assert len(manifest["parts"]) >= 3
    assert len(manifest["chunks"]) < len(manifest["files"])
    chunks = [item["chunks"] for path, item in manifest["files"].items() if "/objects/" in path]
    assert len(chunks) == 3 and chunks[0] == chunks[1] == chunks[2]
    restored = tmp_path / "restore"
    assert archive.verify(output) == archive.restore(output, restored)
    for run in (parent, child, variant):
        other = restored / run.relative_to(tmp_path)
        for source in run.rglob("*"):
            if source.is_file():
                target = other / source.relative_to(run)
                assert target.read_bytes() == source.read_bytes()
                assert not target.is_symlink()
    archive.replay(output, restored, archive.sys.executable)
    lines = [json.loads(line) for line in capfd.readouterr().out.splitlines()]
    assert [row["run_id"] for row in lines] == [first[0], second[0], third[0]]
    assert all(row["geometry"] for row in lines)


def test_damage_and_unrelated_files_fail_without_restore(tmp_path):
    root, source = _source(tmp_path, 4)
    wheel = _wheel(tmp_path)
    review = _approval(tmp_path, wheel, [source])
    extra = root / "private.tmp"
    extra.write_bytes(b"invalid")
    with pytest.raises(ValueError, match="unrelated file"):
        archive.build(tmp_path / "out", [root], wheel, review)
    extra.unlink()
    package = tmp_path / "accepted"
    archive.build(package, [root], wheel, review)
    part = next(package.glob("*.zip"))
    with part.open("ab") as stream:
        stream.write(b"tampered")
    with pytest.raises(ValueError, match="sealed bytes"):
        archive.restore(package, tmp_path / "failed")
    assert not (tmp_path / "failed").exists()


def test_reviewed_public_path_is_narrow_but_cannot_allow_a_secret(tmp_path):
    wheel = _wheel(tmp_path)
    root, source = _source(tmp_path, 1, extra={"solver": "/home/test/.local/bin/avl"})
    review = _approval(tmp_path, wheel, [source])
    with pytest.raises(ValueError, match="reviewed public allowlist"):
        archive.build(tmp_path / "failed", [root], wheel, review)
    review = _approval(tmp_path, wheel, [source], permitted=["/home/test/.local/bin/avl"])
    archive.build(tmp_path / "allowed", [root], wheel, review)
    root, source = _source(tmp_path, 2, extra={"solver": "/home/test/.local/bin/avl",
                                               "text": "-----BEGIN OPENSSH PRIVATE KEY-----"})
    review = _approval(tmp_path, wheel, [source], permitted=["/home/test/.local/bin/avl"])
    with pytest.raises(ValueError, match="private key"):
        archive.build(tmp_path / "blocked", [root], wheel, review)
    assert not (tmp_path / "blocked").exists()


def test_path_traversal_and_misbound_child_are_rejected(tmp_path):
    name = "flow5/climb/bracket/native/thick-inviscid/ 7_00°_ 8_00m_s.csv"
    assert archive.local_name(name).as_posix() == name
    for name in ("../escape", "inputs/../escape", "C:/escape", "inputs/file.", "inputs/COM1"):
        with pytest.raises(ValueError, match="path is not portable"):
            archive.local_name(name)
    child, identity = _source(tmp_path, 5, parent=("fw_routine-" + 32*"2", 64*"0"))
    wheel = _wheel(tmp_path)
    approval = _approval(tmp_path, wheel, [identity])
    with pytest.raises(ValueError, match="does not bind the included parent"):
        archive.build(tmp_path / "failed", [child], wheel, approval)
