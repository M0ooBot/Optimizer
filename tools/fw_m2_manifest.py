"""Verify the frozen M2 release files without extracting evidence or running solvers."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = Path("docs/studies/fw-integration/m2/manifest.json")
SCHEMA = "fw-m2-release-v1"


def fingerprint(path: Path, encoding: str) -> tuple[int, str]:
    data = path.read_bytes()
    if encoding == "lf":
        data = data.replace(b"\r\n", b"\n")
    elif encoding != "binary":
        raise ValueError(f"unknown byte encoding {encoding!r}")
    return len(data), hashlib.sha256(data).hexdigest()


def verify(root: Path, manifest: dict) -> tuple[int, list[str]]:
    if manifest["schema"] != SCHEMA:
        raise ValueError(f"unsupported manifest schema {manifest['schema']!r}")
    artifacts = manifest["artifacts"]
    if not artifacts:
        raise ValueError("empty artifact inventory")
    errors = []
    seen = set()
    for artifact in artifacts:
        name = artifact["path"]
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
            raise ValueError(f"invalid artifact path {name!r}")
        if path in seen:
            raise ValueError(f"duplicate artifact path {name!r}")
        seen.add(path)
        try:
            length, digest = fingerprint(root / path, artifact["encoding"])
        except OSError as exc:
            errors.append(f"{name}: {exc.strerror}")
            continue
        if length != artifact["bytes"] or digest != artifact["sha256"]:
            errors.append(f"{name}: length or SHA-256 mismatch")
    return len(artifacts), errors


def main() -> int:
    argparse.ArgumentParser(description=__doc__).parse_args()
    try:
        manifest = json.loads((ROOT / MANIFEST).read_text(encoding="utf-8"))
        count, errors = verify(ROOT, manifest)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Invalid M2 release manifest: {exc}", file=sys.stderr)
        return 1
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(f"Verified {count} frozen M2 release artifacts.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
