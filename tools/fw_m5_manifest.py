"""Inventory and verify M5 evidence using only the Python standard library."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile, ZipFile


ROOT = Path(__file__).resolve().parents[1]
STUDY = "docs/studies/fw-integration/m5"
M4_MANIFEST = "docs/studies/fw-integration/m4/manifest.json"
SCHEMA = "fw-m5-evidence-v1"
MANIFEST = "manifest.json"
TEXT = {".csv", ".json", ".jsonl", ".md", ".py", ".sha256", ".stderr", ".stdout", ".txt"}
BLOCK_SIZE = 1024 * 1024
CHUNK_LIMIT = 48 * 1024**2
ROUNDS = ("cold", "warm-1", "warm-2", "warm-3")
ARMS = {
    "original": ("queue-direct", "queue-powered-roll", "phase-powered-roll"),
    "follow-up": ("phase-powered-roll", "worker-alias", "immediate-alias", "immediate-alias-promoted-cg"),
}
PAIRS = {
    "original": ("reductions", "scheduling"),
    "follow-up": ("scheduler-recheck", "alias-delivery", "cg-priority", "combined-follow-up"),
}
REQUIRED = (
    ".gitattributes", "manifest.md", "campaign-protocol.md", "cg-follow-up-v2-protocol.md", "publication.md",
    "entry.md", "cfd/LEDGER.md", "faults/README.md", "faults/b19-queue-deadline.json",
    "faults/b19-native-controls.json", "faults/b19-native-controls-provenance.json",
    "native/protocol.md", "native/attribution.md", "native/pivots.md",
    "native/profiles.tar.gz", "native/pivot-evidence.tar.gz", "alias-publication.md",
    "cg-priority.md", "cg-priority-replay.json", "campaign01-electrical-audit.md",
    "campaign01-electrical-audit.json.gz", "native/private-pivot-pair.md",
    "native/private-pivot-pair/release/release.json",
)


def linked(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def checked_path(root, name):
    path = root
    for part in name.split("/"):
        if part in ("", ".", "..") or "\\" in part or ":" in part:
            raise ValueError(f"Invalid repository evidence path: {name}")
        path = path / part
        if linked(path) or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError(f"Evidence path escapes the repository: {name}")
    return path


def fingerprint(path, name):
    lf = path.name == ".gitattributes" or path.suffix in TEXT
    digest, size, carry = sha256(), 0, b""
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(BLOCK_SIZE), b""):
            if lf:
                block = carry + block
                carry = b"\r" if block.endswith(b"\r") else b""
                if carry:
                    block = block[:-1]
                block = block.replace(b"\r\n", b"\n")
            digest.update(block)
            size += len(block)
    digest.update(carry)
    return dict(path=name, encoding="lf" if lf else "binary", bytes=size + len(carry), sha256=digest.hexdigest())


def inventory(root, study_dir=STUDY):
    study = checked_path(root, study_dir)
    artifacts = {}
    for path in sorted(study.rglob("*"), key=lambda item: item.relative_to(study).as_posix()):
        name = path.relative_to(study).as_posix()
        if any("\\" in part or ":" in part for part in name.split("/")):
            raise ValueError(f"Invalid portable M5 evidence path: {name}")
        if linked(path):
            raise ValueError(f"Symlink or junction in M5 evidence: {name}")
        if path.is_file() and name != MANIFEST:
            artifacts[name] = fingerprint(path, f"{study_dir}/{name}")
        elif not (path.is_file() or path.is_dir()):
            raise ValueError(f"Unsupported M5 filesystem entry: {name}")
    return artifacts


def digest_key(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError(f"Invalid evidence SHA-256: {value!r}")
    return value


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check_chunks(study, directory, release, artifacts, missing):
    chunks = release["chunks"]
    prefix = f"{directory}/release/chunks/" if directory else "release/chunks/"
    expected = {}
    for number, chunk in chunks.items():
        if not re.fullmatch(r"[0-9]{5,}", number):
            raise ValueError(f"Invalid chunk number in {directory}: {number!r}")
        expected[prefix + number + ".zip"] = (number, digest_key(chunk["sha256"]))
    chunks_dir = checked_path(study, prefix.rstrip("/"))
    actual = {prefix + item.name for item in chunks_dir.iterdir()} if chunks_dir.exists() else set()
    if actual - expected.keys():
        raise ValueError(f"Unindexed chunk or directory in {directory}")
    members = {number: [] for number in chunks}
    if release["reference"] is not None:
        digest_key(release["reference"])
    for key, parts in release["objects"].items():
        digest_key(key)
        if parts is None and release["reference"] is not None:
            continue
        if not parts:
            raise ValueError(f"Object has no archive locator in {directory}: {key}")
        for index, (number, member) in enumerate(parts):
            if number not in members or member != f"{key}-{index}":
                raise ValueError(f"Invalid archive locator in {directory}: {key}")
            members[number].append(member)
    for number, names in members.items():
        if sorted(names) != chunks[number]["members"]:
            raise ValueError(f"Chunk member index disagrees with object locators in {directory}: {number}")
    for name, (number, digest) in expected.items():
        entry = artifacts.get(name)
        if entry is None:
            if name in actual:
                raise ValueError(f"Chunk is not a regular file: {name}")
            missing.add(name)
            continue
        if entry["sha256"] != digest or not 0 < entry["bytes"] < CHUNK_LIMIT:
            raise ValueError(f"Chunk SHA-256 or size differs: {name}")
        with ZipFile(checked_path(study, name)) as archive:
            if sorted(archive.namelist()) != chunks[number]["members"]:
                raise ValueError(f"ZIP members differ from the release index: {name}")
    return len(expected)


def check_campaign(study, directory, arms, artifacts, missing, *, pairs=None, campaign_name="m5"):
    labels = {f"{round_name}-{arm}" for round_name in ROUNDS for arm in arms}
    prefix = f"{directory}/" if directory else ""
    report_name, release_name = (f"{prefix}{name}" for name in ("results.json", "release/release.json"))
    missing.update({f"{prefix}results.md", report_name, release_name} - artifacts.keys())
    report_digest = None
    report_samples = {}
    pairs = PAIRS[directory] if pairs is None else pairs
    pair_labels = {f"{round_name}-{pair}" for round_name in ROUNDS for pair in pairs}
    if report_name in artifacts:
        report = read_json(checked_path(study, report_name))
        if report["schema"] != "fw-m5-offline-report-v1" or report["new_solver_calls"] != 0:
            raise ValueError(f"Invalid offline report in {directory}")
        report_digest = digest_key(report["comparison_sha256"])
        report_samples = report["samples"]
        reports = set(report["paired_decisions"])
        if reports - pair_labels:
            raise ValueError(f"Unknown paired report in {directory}")
        missing.update(f"{report_name} pair {label}" for label in pair_labels - reports)
        reported = set(report_samples)
        if reported - labels:
            raise ValueError(f"Unknown report sample in {directory}")
        missing.update(f"{report_name} sample {label}" for label in labels - reported)
    if release_name not in artifacts:
        return dict(expected_samples=len(labels), published_samples=0)
    release = read_json(checked_path(study, release_name))
    if release["schema"] != "fw-m4-offline-publication-v1" or set(release["campaigns"]) != {campaign_name}:
        raise ValueError(f"Expected exactly the {campaign_name} campaign in {release_name}")
    campaign = release["campaigns"][campaign_name]
    release_digest = digest_key(campaign["original"])
    comparison = campaign["metadata"].get("comparison.json")
    if (report_digest is not None and release_digest != report_digest
            or comparison is not None and comparison["original"] != release_digest):
        raise ValueError(f"Report and release comparison binding differ in {directory}")
    if len(campaign["schedule"]) != len(labels) or set(campaign["schedule"]) != labels:
        raise ValueError(f"Frozen campaign schedule differs in {directory}")
    published = set(campaign["samples"])
    if published - labels:
        raise ValueError(f"Unknown published sample in {directory}")
    missing.update(f"{prefix}release sample {label}" for label in labels - published)
    for label in sorted(published & report_samples.keys()):
        report_sample = report_samples[label]
        release_sample = campaign["samples"][label]
        if (digest_key(report_sample["result_sha256"]) != release_sample["original"]["result.json.gz"]
                or digest_key(report_sample["mission_identity"]) != release_sample["mission_identities"][0]):
            raise ValueError(f"Report and release sample binding differ in {directory}: {label}")
    metadata = campaign["metadata"]
    required_metadata = {"comparison.json", "samples.json", "comparison-timing.json"} | {
        f"audit-{label}.json" for label in pair_labels
    }
    missing.update(f"{prefix}release metadata {name}" for name in required_metadata - metadata.keys())
    for entry in metadata.values():
        digest_key(entry["original"])
        if digest_key(entry["public"]) not in release["objects"]:
            raise ValueError(f"Release metadata lacks an object locator in {directory}")
    chunks = check_chunks(study, directory, release, artifacts, missing)
    return dict(expected_samples=len(labels), published_samples=len(published),
                conditioning_samples=len(campaign["conditioning"]), chunks=chunks,
                comparison_sha256=release_digest, release_sha256=artifacts[release_name]["sha256"])


def check_native_pair(study, artifacts, missing):
    directory = "native/private-pivot-pair"
    name = f"{directory}/release/release.json"
    if name not in artifacts:
        return None
    release = read_json(checked_path(study, name))
    if release["schema"] != "fw-m5-private-pivot-archive-v1" or release["reference"] is not None:
        raise ValueError("Invalid standalone private-pivot release")
    owners = {"stock", "private"}
    if set(release["samples"]) != owners:
        raise ValueError("Private-pivot release must contain both solver arms")
    for arm, sample in release["samples"].items():
        if (sample["original"]["result.json.gz"] != release["original_pair"]["results"][arm]
                or sample["files"]["result.json.gz"] != release["portable_pair"]["results"][arm]):
            raise ValueError(f"Private-pivot report differs from published arm: {arm}")
    chunks = check_chunks(study, directory, release, artifacts, missing)
    return dict(samples=len(owners), chunks=chunks, release_sha256=artifacts[name]["sha256"])


def build(root, *, partial=False):
    artifacts = inventory(root)
    missing = set(REQUIRED) - artifacts.keys()
    study = checked_path(root, STUDY)
    previous = checked_path(root, M4_MANIFEST)
    m4 = fingerprint(previous, M4_MANIFEST) if previous.is_file() else None
    if m4 is None:
        missing.add(M4_MANIFEST)
    elif read_json(previous)["schema"] != "fw-m4-evidence-v1":
        raise ValueError("Unexpected M4 evidence manifest schema")
    campaigns = {directory: check_campaign(study, directory, arms, artifacts, missing)
                 for directory, arms in ARMS.items()}
    native_pair = check_native_pair(study, artifacts, missing)
    if missing and not partial:
        raise ValueError("Incomplete M5 evidence: " + ", ".join(sorted(missing)))
    return dict(schema=SCHEMA, status="partial" if partial else "complete", missing=sorted(missing),
                m4_manifest=m4, campaigns=campaigns, native_pair=native_pair, artifacts=list(artifacts.values()))


def verify(root, observed, *, partial=False):
    expected = build(root, partial=partial)
    if expected != observed:
        old = {item["path"]: item for item in observed.get("artifacts", [])}
        new = {item["path"]: item for item in expected["artifacts"]}
        differences = sorted(path for path in old.keys() | new.keys() if old.get(path) != new.get(path))
        if observed.get("m4_manifest") != expected["m4_manifest"]:
            differences.append(M4_MANIFEST)
        detail = ", ".join(differences) or "manifest status, bindings or structure"
        raise ValueError(f"M5 evidence inventory differs: {detail}")
    return len(expected["artifacts"])


def write_manifest(path, value):
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write((json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8"))
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate the inventory")
    parser.add_argument("--partial", action="store_true", help="Write or verify an explicitly partial inventory")
    args = parser.parse_args()
    try:
        path = checked_path(ROOT, f"{STUDY}/{MANIFEST}")
        if args.write:
            manifest = build(ROOT, partial=args.partial)
            write_manifest(path, manifest)
            count = len(manifest["artifacts"])
        else:
            count = verify(ROOT, read_json(path), partial=args.partial)
        action = "Wrote" if args.write else "Verified"
        status = "partial" if args.partial else "complete"
        print(f"{action} {status} M5 evidence inventory ({count} files).")
    except (BadZipFile, OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f"Invalid M5 evidence manifest: {error}\n")


if __name__ == "__main__":
    main()
