import hashlib
import json

from tools.fw_m2_manifest import MANIFEST, ROOT, SCHEMA, verify


def test_release_files_match_manifest():
    count, errors = verify(ROOT, json.loads((ROOT / MANIFEST).read_text(encoding="utf-8")))
    assert count > 0
    assert not errors


def test_verify_handles_windows_checkout_and_rejects_modified_or_missing_file(tmp_path):
    artifact = tmp_path / "evidence.json"
    original = b"{}\n"
    manifest = {
        "schema": SCHEMA,
        "artifacts": [{
            "path": artifact.name,
            "encoding": "lf",
            "bytes": len(original),
            "sha256": hashlib.sha256(original).hexdigest(),
        }],
    }
    artifact.write_bytes(b"{}\r\n")
    assert verify(tmp_path, manifest) == (1, [])

    artifact.write_bytes(b"[]\n")
    assert verify(tmp_path, manifest)[1] == ["evidence.json: length or SHA-256 mismatch"]

    artifact.unlink()
    assert verify(tmp_path, manifest)[1][0].startswith("evidence.json: ")
