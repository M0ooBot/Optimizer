"""Portable, solver-free archive and replay of completed M3 campaign requests."""

from collections import Counter
import gzip
from hashlib import file_digest as hashlib_file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import subprocess
import sys
from tarfile import TarInfo, open as tar_open
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from tools.fw_m3_benchmark_evidence import BlobWriter, encoded, pack

MAX_FILE_BYTES = 80 * 1024**2
DIGEST = re.compile(r"[0-9a-f]{64}")
REQUIRED = ("result.json.gz", "client.json", "client-events.jsonl", "provenance.json",
            "source.tar.gz", "tracked.patch.gz")


def digest(raw):
    return sha256(raw).hexdigest()


def file_digest(path):
    with path.open("rb") as stream:
        return hashlib_file_digest(stream, "sha256").hexdigest()


def read_json(path):
    return json.loads(path.read_bytes())


def write_json(path, value):
    path.write_bytes(encoded(value) + b"\n")


def read_result(root):
    return json.loads(gzip.decompress((root / "result.json.gz").read_bytes()))


def log_events(root):
    return [json.loads(line) for line in (root / "client-events.jsonl").read_text(encoding="utf-8").splitlines()]


def extract_source(root, target):
    provenance = read_json(root / "provenance.json")
    with tar_open(root / "source.tar.gz", "r:gz") as archive:
        hashes = {}
        for member in archive:
            path = PurePosixPath(member.name)
            if (not member.isfile() or path.is_absolute() or ".." in path.parts
                    or "\\" in member.name or ":" in member.name or member.name in hashes):
                raise ValueError(f"Unexpected source archive entry: {member.name}")
            data = archive.extractfile(member).read()
            hashes[member.name] = digest(data)
            output = target.joinpath(*path.parts)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(data)
        if hashes != provenance["source_sha256"]:
            raise ValueError("Frozen source does not match provenance")
    if digest(gzip.decompress((root / "tracked.patch.gz").read_bytes())) != provenance["tracked_patch_sha256"]:
        raise ValueError("Frozen tracked patch does not match provenance")


def frozen_replay(root, python=sys.executable):
    """Use the archived reduction code with the caller's installed Python dependencies."""
    root = root.resolve()
    with TemporaryDirectory(prefix="m3-replay-") as scratch:
        source = Path(scratch)
        extract_source(root, source)
        env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(source / "src"), str(source))))
        process = subprocess.run(
            [python, "-m", "tools.fw_m3_benchmark", "replay", str(root)],
            cwd=source, env=env, check=True, text=True, capture_output=True,
        )
        return json.loads(process.stdout.strip().splitlines()[-1])


def labels(provenance):
    """Discover invocation paths from exact positional and flagged arguments."""
    command = provenance["command"]
    replacements = {}
    for flag, token in (("--avl", "<stock-avl-3.52>"), ("--inputs", "<m0-inputs>"),
                        ("--git-root", "<git-checkout>"), ("--output", "<request-output>"),
                        ("--mission", "<mission-json>")):
        if flag in command:
            replacements[command[command.index(flag) + 1]] = token
    script = command[0]
    if script.endswith("/tools/fw_m3_benchmark.py") or script.endswith(r"	oolsw_m3_benchmark.py"):
        replacements[script[:-len("/tools/fw_m3_benchmark.py")]] = "<frozen-source>"
    for original in list(replacements):
        path = original.replace(chr(92), "/")
        if match := re.match(r"(/home/[^/]+)(?:/|$)", path):
            replacements.setdefault(match[1], "<operator-home>")
        if match := re.match(r"(?:/mnt/([a-z])/|([a-z]):/)(Users/[^/]+)(?:/|$)", path, re.I):
            drive, windows, directory = match.groups()
            letter = (drive or windows).lower()
            for candidate in (f"/mnt/{letter}/{directory}", f"{letter.upper()}:/{directory}",
                              f"{letter}:/{directory}"):
                replacements.setdefault(candidate, "<operator-windows-home>")
                if PureWindowsPath(candidate).is_absolute():
                    replacements.setdefault(candidate.replace("/", chr(92)), "<operator-windows-home>")
        if PureWindowsPath(path).is_absolute():
            replacements.setdefault(path, replacements[original])
            replacements.setdefault(path.replace("/", chr(92)), replacements[original])
    return {key: value for key, value in sorted(replacements.items(), key=lambda kv: -len(kv[0]))
            if PureWindowsPath(key).is_absolute() or PurePosixPath(key).is_absolute()}


def sanitize(value, replacements):
    if isinstance(value, str):
        for path, token in replacements.items():
            value = re.sub(re.escape(path) + r"(?![\w.-])", lambda _: token, value)
        return value
    if isinstance(value, dict):
        return {key: sanitize(item, replacements) for key, item in value.items()}
    if isinstance(value, list):
        return [sanitize(item, replacements) for item in value]
    return value


def reject_path_bytes(raw, replacements, label="retained artifact"):
    for path in replacements:
        spellings = {path.encode(), json.dumps(path, ensure_ascii=True)[1:-1].encode()}
        if any(re.search(re.escape(raw_path) + rb"(?![\w.-])", raw) for raw_path in spellings):
            raise ValueError(f"Local invocation path remains in {label}. Inspect it before release.")


def checked_json(value, replacements, label):
    raw = encoded(value)
    reject_path_bytes(raw, replacements, label)
    return raw


def copy_frozen_inputs(source, target, provenance, replacements):
    """Keep code and patch bytes unchanged. Relocate the documented example fixture argument."""
    patch = gzip.decompress((source / "tracked.patch.gz").read_bytes())
    reject_path_bytes(patch, replacements, "tracked patch")
    modified = {}
    archive_bytes = BytesIO()
    with tar_open(source / "source.tar.gz", "r:gz") as archive, tar_open(fileobj=archive_bytes, mode="w") as portable:
        for entry in archive:
            data = archive.extractfile(entry).read()
            clean = data
            if entry.name == "docs/studies/fw-integration/m3/expanded-protocol.md":
                # This frozen Markdown example uses the same generic input directory as the actual request.
                clean = data.replace(b"/tmp/fw-m0-b19/inputs", b"/path/to/m0-inputs")
            reject_path_bytes(clean, replacements, f"frozen source member {entry.name}")
            if clean != data:
                modified[entry.name] = dict(original=digest(data), portable=digest(clean))
            item = TarInfo(entry.name)
            item.size = len(clean)
            portable.addfile(item, BytesIO(clean))
    if modified:
        (target / "source.tar.gz").write_bytes(gzip.compress(archive_bytes.getvalue(), compresslevel=1, mtime=0))
    else:
        shutil.copyfile(source / "source.tar.gz", target / "source.tar.gz")
    shutil.copyfile(source / "tracked.patch.gz", target / "tracked.patch.gz")
    for name, identities in modified.items():
        provenance["source_sha256"][name] = identities["portable"]
    return modified


class Blobs:
    """Verify the indexed bytes while holding each evidence ZIP open once."""

    def __init__(self, root, index):
        self.root = root
        self.index = index
        self.archives = {}

    def __enter__(self):
        for name in sorted(set(self.index.values())):
            if not re.fullmatch(r"evidence-\d+\.zip", name):
                raise ValueError(f"Unexpected archive filename: {name}")
            self.archives[name] = ZipFile(self.root / name)
            expected = {key for key, part in self.index.items() if part == name}
            entries = self.archives[name].namelist()
            if len(entries) != len(expected) or set(entries) != expected:
                raise ValueError(f"Archive inventory differs: {name}")
        return self

    def __exit__(self, *_):
        for archive in self.archives.values():
            archive.close()

    def fetch(self, key):
        raw = gzip.decompress(self.archives[self.index[key]].read(key))
        if digest(raw) != key:
            raise ValueError(f"Evidence hash differs: {key}")
        return raw


def redact_evidence(result, original, writer, replacements):
    from planeopt.fw_successor_mission import fingerprint, observation_summary

    records = result["mission_result"]["records"]
    prior_hashes = {}
    transformed = {}
    changed = {}

    def publish(key, raw):
        reject_path_bytes(raw, replacements)
        new = writer.put(raw)
        if key != new:
            changed[key] = new
        return new

    def substitute(raw):
        value = json.loads(raw)
        clean = sanitize(value, replacements)
        return (encoded(clean) if clean != value else raw), clean

    for row in sorted(records.values(), key=lambda row: row["phase"] == "roll"):
        entry = result["evidence"][row["id"]]
        key = entry["case"]
        if key is None:
            continue
        raw = original.fetch(key)
        case = json.loads(raw)
        clean = sanitize(case, replacements)
        state = clean["state"]
        if clean["phase"] == "roll":
            old_parent = state.get("parent_state_sha256")
            if old_parent in prior_hashes:
                state["parent_state_sha256"] = prior_hashes[old_parent]
        old = case["observation_hashes"]
        new = dict(full=fingerprint(state), summary=fingerprint(observation_summary(state)))
        prior_hashes[old["full"]] = new["full"]
        clean["observation_hashes"] = new
        records[clean["id"]] = observation_summary(clean)
        entry["case"] = publish(key, encoded(clean) if clean != case else raw)
        transformed[key] = entry["case"]
    for row in records.values():
        if row["execution"] == "reused":
            source = records[row["shared_from"]]
            row.update(state=source["state"], observation_hashes=source["observation_hashes"])
    for entry in result["evidence"].values():
        for capture in entry["attempts"].values():
            for key in capture["native"].values():
                if key not in transformed:
                    raw = original.fetch(key)
                    transformed[key] = publish(key, raw)
            state_keys = capture.get("intermediate_states", [])
            if capture.get("state"):
                state_keys = [*state_keys, capture["state"]]
            for key in state_keys:
                if key not in transformed:
                    raw, _ = substitute(original.fetch(key))
                    transformed[key] = publish(key, raw)
            if "intermediate_states" in capture:
                capture["intermediate_states"] = [transformed[key] for key in capture["intermediate_states"]]
            if capture.get("state"):
                capture["state"] = transformed[capture["state"]]
    if result["vsm"]:
        key = result["vsm"]["blob"]
        raw, _ = substitute(original.fetch(key))
        result["vsm"]["blob"] = transformed[key] = publish(key, raw)
    if transformed.keys() != original.index.keys():
        raise ValueError("Some indexed artifacts were not published")
    return changed


def archive_request(source, target, python=sys.executable):
    from planeopt.fw_successor_mission import fingerprint

    source = source.resolve()
    provenance = read_json(source / "provenance.json")
    result = read_result(source)
    client = read_json(source / "client.json")
    events = log_events(source)
    index = result["blob_index"]
    before = frozen_replay(source, python=python)
    if events[-1]["event"] != "result" or events[-1]["sha256"] != client["result_sha256"]:
        raise ValueError("Client receipt and result digest disagree")
    original = {name: file_digest(source / name) for name in [*REQUIRED, *sorted(set(index.values()))]}
    replacements = labels(provenance)
    target.mkdir()
    loose = target / "loose"
    loose.mkdir()
    with Blobs(source, index) as archive:
        changes = redact_evidence(result, archive, BlobWriter(loose), replacements)
    result = sanitize(result, replacements)
    report = result["mission_result"]
    original_identity = report["identity"]
    report["identity"] = fingerprint(report["identity_data"])
    result["blob_index"] = pack(loose, target)
    shutil.rmtree(loose)
    compressed = gzip.compress(checked_json(result, replacements, "expanded result"), compresslevel=1, mtime=0)
    result_sha = digest(compressed)
    (target / "result.json.gz").write_bytes(compressed)
    client["result_sha256"] = result_sha
    events[-1]["sha256"] = result_sha
    client = sanitize(client, replacements)
    events = sanitize(events, replacements)
    portable_provenance = sanitize(provenance, replacements)
    source_changes = copy_frozen_inputs(source, target, portable_provenance, replacements)
    (target / "client.json").write_bytes(checked_json(client, replacements, "client result") + b"\n")
    (target / "client-events.jsonl").write_bytes(b"".join(
        checked_json(event, replacements, "client event") + b"\n" for event in events))
    (target / "provenance.json").write_bytes(checked_json(portable_provenance, replacements, "provenance") + b"\n")
    if any(path.stat().st_size >= MAX_FILE_BYTES for path in target.iterdir()):
        raise ValueError("Release file exceeds 80 MiB")
    after = frozen_replay(target, python=python)
    if after != before:
        raise ValueError("Portable replay changed numerical outcomes or receipts")
    files = {path.name: file_digest(path) for path in sorted(target.iterdir())}
    write_json(target / "release.json", dict(
        schema="fw-m3-portable-request-v1", frozen_replay=after, original_sha256=original,
        original_mission_identity=original_identity, portable_mission_identity=report["identity"],
        replaced_path_tokens=sorted(set(replacements.values())), files_sha256=files, changed_blobs=changes,
        changed_source_members=source_changes,
    ))
    return result, client, events, provenance


def replay_request(root, python=sys.executable):
    manifest = read_json(root / "release.json")
    for name, expected in manifest["files_sha256"].items():
        if Path(name).name != name or file_digest(root / name) != expected:
            raise ValueError(f"Release file hash differs: {name}")
    result = frozen_replay(root, python=python)
    if result != manifest["frozen_replay"]:
        raise ValueError("Frozen replay differs from release")
    return result


def salvage(source, target):
    """Snapshot surviving loose or packed blobs with their original digests."""
    provenance = read_json(source / "provenance.json")
    replacements = labels(provenance)
    target.mkdir()
    loose = target / "loose"
    loose.mkdir()
    writer = BlobWriter(loose)
    changed, recovered_cases, types = {}, {}, Counter()
    for key, compressed in surviving_blobs(source):
        data = gzip.decompress(compressed)
        if digest(data) != key:
            raise ValueError(f"Surviving blob digest differs: {key}")
        try:
            value = json.loads(data)
        except (json.JSONDecodeError, UnicodeDecodeError):
            value = None
        if isinstance(value, dict):
            clean = sanitize(value, replacements)
            new = writer.put(checked_json(clean, replacements, "salvaged blob") if clean != value else data)
            reject_path_bytes(data if clean == value else encoded(clean), replacements, "salvaged blob")
            if "observation_hashes" in clean and "id" in clean:
                recovered_cases[clean["id"]] = new
            types["json"] += 1
        else:
            reject_path_bytes(data, replacements)
            new = writer.put(data)
            types["raw"] += 1
        if new != key:
            changed[key] = new
    index = pack(loose, target)
    shutil.rmtree(loose)
    portable_provenance = sanitize(provenance, replacements)
    source_changes = copy_frozen_inputs(source, target, portable_provenance, replacements)
    (target / "provenance.json").write_bytes(checked_json(portable_provenance, replacements, "provenance") + b"\n")
    if (source / "client-events.jsonl").is_file():
        events = [sanitize(event, replacements) for event in log_events(source)]
        (target / "client-events.jsonl").write_bytes(b"".join(
            checked_json(event, replacements, "client event") + b"\n" for event in events))
    else:
        events = []
    write_json(target / "salvage.json", dict(
        schema="fw-m3-partial-salvage-v1", status="incomplete", events=len(events),
        case_blobs=recovered_cases, blob_index=index, changed_blobs=changed, blob_types=dict(types),
        changed_source_members=source_changes,
        limitation="Worker attempt-to-case joins and final reduction require a completed server result.",
    ))


def surviving_blobs(source):
    if (source / "blobs").is_dir():
        for path in sorted((source / "blobs").iterdir()):
            if DIGEST.fullmatch(path.name):
                yield path.name, path.read_bytes()
    for path in sorted(source.glob("evidence-*.zip")):
        with ZipFile(path) as archive:
            for key in archive.namelist():
                if DIGEST.fullmatch(key):
                    yield key, archive.read(key)
