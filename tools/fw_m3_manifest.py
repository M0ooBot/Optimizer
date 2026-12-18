"""Build or check the M3 evidence inventory without solving or unpacking archives."""

import argparse
import hashlib
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
STUDY = Path("docs/studies/fw-integration/m3")
MANIFEST = STUDY / "manifest.json"
SCHEMA = "fw-m3-evidence-v1"
TEXT_SUFFIXES = {".csv", ".json", ".jsonl", ".md", ".py", ".stderr", ".stdout", ".txt"}
PROTOCOLS = (
    "direct-protocol.md", "expanded-protocol.md", "mesh-protocol.md",
    "mission-protocol.md", "vsm-protocol.md", "vsm-protocol.json",
)
FIXTURES = (
    "docs/studies/fw-integration/m0/fixture-manifest.json",
    "docs/studies/fw-integration/m0/plan-b19.json",
)
SOURCE_REVISIONS = {
    "study2": "a78b47fbd62a3b83396267892227eb41eb526409",
    "refresh": "f70728d37383ebdd43f738e96f16a53393c40ead",
    "expanded": "3ef7cfbf004df81188144fd9f5a56914a2a5bb09",
    "mesh-tools-overlay": "759ffa00d3e245d37ffd4493c32e7fdeafa81228",
}
REQUIRED = {
    "reports": ("README.md", "manifest.md", "confidence.md", "balance.md", "mesh.md"),
    "protocols": PROTOCOLS,
    "direct": ("direct.md", "direct_capture.py", "direct-smoke-evidence.tar.gz",
               "direct-cpoml-parity.tar.gz", "direct-fresh-parity.tar.gz"),
    "history": ("history.md", "history-replay.json"),
    "refresh": ("refresh.md", "refresh-replay.json", "refresh-evidence.tar.gz",
                "refresh-source.tar.gz", "refresh-nocache-1.tar.gz", "refresh-nocache-2.tar.gz"),
    "vsm": ("vsm.md", "vsm-native.json.gz", "vsm-results.json"),
    "expanded results": ("expanded/expanded-results.md", "expanded/historical-launch-comparison.csv",
                         "expanded/historical-roll-comparison.csv", "expanded/plus9-comparison.csv"),
}
EXPANDED_LABELS = ("expanded-cold", "mesh-six", "sensitivity-plus9")
for label in EXPANDED_LABELS:
    REQUIRED[label] = tuple(
        f"expanded/requests/{label}/{name}" for name in
        ("release.json", "result.json.gz", "source.tar.gz", "tracked.patch.gz",
         "provenance.json", "evidence-*.zip", "client.json", "client-events.jsonl")
    ) + (f"expanded/{label}-timing.json", f"expanded/{label}-mission.json", f"expanded/{label}-cases.csv")


def canonical(data):
    return (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")


def fingerprint(root, path):
    file = root / path
    digest = hashlib.sha256()
    if file.suffix in TEXT_SUFFIXES:
        data = file.read_bytes().replace(b"\r\n", b"\n")
        digest.update(data)
        size = len(data)
        encoding = "lf"
    else:
        size = 0
        encoding = "binary"
        with file.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
                size += len(block)
    return dict(path=path.as_posix(), encoding=encoding, bytes=size, sha256=digest.hexdigest())


def identity(bindings):
    return dict(sha256=hashlib.sha256(canonical(bindings)).hexdigest(), bindings=bindings)


def build(root, revisions):
    if revisions.keys() != SOURCE_REVISIONS.keys() or any(
        not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision)
        for revision in revisions.values()
    ):
        raise ValueError("Source revisions must supply the four named full Git IDs")
    study = root / STUDY
    for group, patterns in REQUIRED.items():
        for pattern in patterns:
            if not any(file.is_file() for file in study.glob(pattern)):
                raise ValueError(f"Missing {group} evidence matching {pattern}")
    for label in EXPANDED_LABELS:
        request = study / "expanded" / "requests" / label
        files = json.loads((request / "release.json").read_text(encoding="utf-8"))["files_sha256"]
        for name in files:
            if Path(name).name != name or not (request / name).is_file():
                raise ValueError(f"Missing {label} release file {name}")
    artifacts = {}
    for file in sorted(study.rglob("*"), key=lambda file: file.relative_to(root).as_posix()):
        if file.is_symlink():
            raise ValueError(f"Unexpected symlink in evidence inventory: {file}")
        path = file.relative_to(root)
        if file.is_file() and path != MANIFEST:
            artifacts[path.as_posix()] = fingerprint(root, path)
    return {
        "schema": SCHEMA,
        "protocol": identity([artifacts[(STUDY / path).as_posix()] for path in PROTOCOLS]),
        "fixture": identity([fingerprint(root, Path(path)) for path in FIXTURES]),
        "source": identity(revisions),
        "artifacts": list(artifacts.values()),
    }


def verify(root, recorded):
    if recorded["schema"] != SCHEMA:
        raise ValueError("Unsupported evidence manifest schema")
    expected = build(root, recorded["source"]["bindings"])
    if recorded == expected:
        return len(expected["artifacts"])
    if any(recorded.get(key) != expected[key] for key in ("source", "fixture", "protocol")):
        raise ValueError("Source, fixture, or protocol identity differs")
    observed = {entry["path"]: entry for entry in recorded["artifacts"]}
    actual = {entry["path"]: entry for entry in expected["artifacts"]}
    differences = sorted(path for path in observed.keys() | actual.keys()
                         if observed.get(path) != actual.get(path))
    raise ValueError("Artifact inventory differs: " + (", ".join(differences) or "manifest structure"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate the manifest")
    parser.add_argument("--source", action="append", default=[], metavar="NAME=COMMIT",
                        help="Override a named source revision when generating")
    args = parser.parse_args()
    if args.source and not args.write:
        parser.error("--source requires --write")
    manifest = ROOT / MANIFEST
    try:
        if args.write:
            revisions = SOURCE_REVISIONS.copy()
            for override in args.source:
                name, separator, revision = override.partition("=")
                if not separator or name not in revisions:
                    raise ValueError(f"Unknown source override {override!r}")
                revisions[name] = revision
            record = build(ROOT, revisions)
            manifest.write_bytes(canonical(record))
            print(f"Wrote {len(record['artifacts'])} frozen M3 artifact entries.")
        else:
            count = verify(ROOT, json.loads(manifest.read_text(encoding="utf-8")))
            print(f"Verified {count} frozen M3 artifacts.")
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f"Invalid M3 evidence manifest: {error}\n")


if __name__ == "__main__":
    main()
