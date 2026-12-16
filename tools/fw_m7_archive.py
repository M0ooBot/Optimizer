"""Pack, verify, restore, and read a reviewed set of public M7 saved runs."""

from argparse import ArgumentParser
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
from shutil import copyfile
from subprocess import run
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


SCHEMA = "fw-m7-public-archive-v1"
RUN_ID = re.compile(r"fw_routine-[0-9a-f]{32}\Z")
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
DESIGN = "flying-wing-1"
REVISIONS = {"b19", "b06", "b06m7"}
CHUNK_BYTES = 8 * 1024 * 1024
PART_BYTES = 64 * 1024 * 1024
PART_MEMBERS = 2000
STREAM_BYTES = 128 * 1024
HOST_PATH = re.compile(rb"(?:/home/|/tmp/|/mnt/[a-z]/|(?<![A-Za-z0-9])[a-zA-Z]:[\\/]+)[^\s\"'<>;,\x00]{1,700}")
SECRET = re.compile(rb"(?:-----BEGIN [A-Z ]*PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{25,}|github_pat_[A-Za-z0-9_]{25,}|"
                    rb"xox[baprs]-[A-Za-z0-9-]{12,}|sk-(?:proj-|svcacct-)[A-Za-z0-9_-]{20,})")


def require(value, message):
    if not value:
        raise ValueError(message)


def digest_file(path):
    with path.open("rb") as stream:
        value = sha256()
        while block := stream.read(STREAM_BYTES):
            value.update(block)
    return value.hexdigest()


def read_json(path):
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def local_name(name):
    require(isinstance(name, str) and name, "Empty archive path")
    path = PurePosixPath(name)
    require(not path.is_absolute() and path.as_posix() == name and path.parts and all(
        part not in (".", "..") and not part.endswith((".", " "))
        and re.fullmatch(r"[A-Za-z0-9_. +()°-]{1,160}", part)
        and not re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", part.split(".")[0], re.I)
        for part in path.parts
    ), "Archive path is not portable or leaves its owner")
    return path


def owned(root, name):
    path = root.joinpath(*local_name(name).parts)
    require(path.resolve() == path, "Archive file or directory is a symbolic link")
    return path


def source_run(path, approved):
    root = path.absolute()
    require(root.resolve() == root and root.is_dir() and root.parent.name == "runs"
            and root.parent.parent.name == DESIGN and RUN_ID.fullmatch(root.name), "Invalid public routine run directory")
    index_path = owned(root, "result.json")
    expected = approved.get(root.name)
    require(isinstance(expected, str) and DIGEST.fullmatch(expected) and digest_file(index_path) == expected,
            "Routine index does not match the reviewed public run digest")
    record = read_json(index_path)
    require(record.get("kind") == "mission" and record.get("schema") == "fw-routine-result-v1"
            and record.get("engine") == "fw-successor-routine-v1" and record.get("design_folder") == DESIGN
            and record.get("run_id") == root.name and record.get("revision") in REVISIONS
            and record.get("status") in ("completed", "partial"), "Saved record is outside the public M7 scope")
    by_path = {"result.json": expected}
    if scheduler := record.get("scheduler_evidence"):
        require(scheduler.get("file") == "scheduler.json" and isinstance(scheduler.get("sha256"), str),
                "Invalid saved scheduler evidence binding")
        by_path["scheduler.json"] = scheduler["sha256"]
    for key, name in record["blob_index"].items():
        require(DIGEST.fullmatch(key) and name == f"objects/{key}", "Invalid saved object index")
        by_path[name] = key
    snapshots = record["bindings"]["snapshot_hashes"]
    require(snapshots and all(key.startswith((f"designs/{DESIGN}/", "catalog/")) for key in snapshots),
            "Snapshot contains an unrelated input")
    by_path.update({f"inputs/{name}": value for name, value in snapshots.items()})
    for phase, comparison in (record.get("flow5") or {}).get("comparisons", {}).items():
        require(phase in ("climb", "cruise"), "Unsupported flow5 artifact phase")
        by_path.update({f"flow5/{phase}/{name}": checksum for name, checksum in comparison.get("artifacts", {}).items()})
    require(all(DIGEST.fullmatch(value) for value in by_path.values()), "Invalid saved evidence binding")
    actual = set()
    for path in root.rglob("*"):
        require(not path.is_symlink(), "Refusing to archive a symbolic link")
        if path.is_file():
            actual.add(path.relative_to(root).as_posix())
        else:
            require(path.is_dir(), "Refusing to archive a special file")
    require(actual == by_path.keys(), "Run subtree contains a missing or unrelated file")
    source = dict(run_id=root.name, revision=record["revision"], parent=record.get("parent_run_id"),
                  path=f"designs/{DESIGN}/runs/{root.name}", result_sha256=expected)
    parent_sha = record["input_hashes"].get("parent_result_sha256")
    if source["parent"]:
        require(parent_sha and parent_sha == approved.get(source["parent"]), "Child does not bind the included parent index")
    return source, [(f"{source['path']}/{name}", owned(root, name), checksum) for name, checksum in sorted(by_path.items())]


def _audit_bytes(data, allow, scan_until=None):
    require(not any(scan_until is None or match.start() < scan_until for match in SECRET.finditer(data)),
            "Refusing a file with a private key or an access token")
    for match in HOST_PATH.finditer(data):
        if scan_until is not None and match.start() >= scan_until:
            break
        path = match[0].replace(b"\\", b"/")
        path = re.sub(rb"/+", b"/", path)
        require(any(path == prefix or path.startswith(prefix + b"/") for prefix in allow),
                "Refusing an absolute host path outside the reviewed public allowlist")


def _audit_workbook(source, allow):
    """Also check the uncompressed XML and relationship data of each bound workbook."""
    with ZipFile(source) as workbook:
        for item in workbook.infolist():
            if not item.filename.lower().endswith((".xml", ".rels")):
                continue
            with workbook.open(item) as entry:
                carry = b""
                while block := entry.read(STREAM_BYTES):
                    scanned = carry + block
                    _audit_bytes(scanned, allow, scan_until=len(scanned) - 1024)
                    carry = scanned[-2048:]
                _audit_bytes(carry, allow)


class Pack:
    def __init__(self, target):
        self.target = target
        self.parts = {}
        self.chunks = {}
        self.stream = self.zip = None
        self.name = None
        self.members = 0

    def close(self):
        if self.zip is None:
            return
        self.zip.close()
        self.stream.close()
        path = self.target / self.name
        length = path.stat().st_size
        require(length < PART_BYTES, "Archive partition exceeds its size limit")
        self.parts[self.name] = dict(length=length, sha256=digest_file(path))
        self.zip = self.stream = None

    def put(self, data):
        key = sha256(data).hexdigest()
        if key in self.chunks:
            return key
        if self.zip is None or self.stream.tell() + len(data) + 1024 * 1024 >= PART_BYTES or self.members >= PART_MEMBERS:
            self.close()
            self.name = f"part-{len(self.parts):04d}.zip"
            self.stream = (self.target / self.name).open("xb")
            self.zip = ZipFile(self.stream, "w", compression=ZIP_DEFLATED)
            self.members = 0
        item = ZipInfo(key)
        item.compress_type = ZIP_DEFLATED
        self.zip.writestr(item, data, compresslevel=6)
        self.chunks[key] = dict(part=self.name, length=len(data))
        self.members += 1
        return key

    def file(self, source, expected, allowed_paths):
        chunks = []
        whole = sha256()
        carry = b""
        size = 0
        with source.open("rb") as stream:
            while data := stream.read(CHUNK_BYTES):
                if allowed_paths is not None:
                    scanned = carry + data
                    if len(data) == CHUNK_BYTES:
                        # Keep a bounded overlap to inspect tokens that cross the chunk boundary.
                        _audit_bytes(scanned, allowed_paths, scan_until=len(scanned) - 1024)
                    else:
                        _audit_bytes(scanned, allowed_paths)
                    carry = scanned[-2048:]
                chunks.append(self.put(data))
                whole.update(data)
                size += len(data)
        if allowed_paths is not None and carry:
            _audit_bytes(carry, allowed_paths)
        checksum = whole.hexdigest()
        require(expected is None or checksum == expected, "Source evidence changed or failed its digest binding")
        return dict(sha256=checksum, length=size, chunks=chunks)


def build(output, run_dirs, wheel, approval_path):
    output = output.absolute()
    require(not output.exists(), "Archive target already exists")
    approval = read_json(approval_path)
    approved = approval["runs"]
    allowed_paths = tuple(name.rstrip("/").replace("\\", "/").encode()
                          for name in approval.get("absolute_paths", []))
    require(all((prefix.startswith(b"/home/") and prefix.count(b"/") >= 3)
                or prefix.startswith((b"/tmp/", b"/mnt/")) or re.match(rb"[A-Za-z]:/[^/]+", prefix)
                for prefix in allowed_paths), "Reviewed paths must be absolute and narrower than a host root")
    supplied = [source_run(path, approved) for path in run_dirs]
    records = [entry for entry, _ in supplied]
    names = {entry["run_id"] for entry in records}
    require(len(names) == len(records) and names == approved.keys(), "Supplied runs differ from the public approval")
    require(all(not entry["parent"] or entry["parent"] in names for entry in records), "Child parent is missing from the archive")
    wheel = wheel.absolute()
    require(wheel.resolve() == wheel and wheel.name.startswith("planeopt-") and wheel.suffix == ".whl"
            and digest_file(wheel) == approval["wheel_sha256"], "Reader wheel differs from the reviewed package")
    with ZipFile(wheel) as package:
        require({"planeopt/fw_results.py", "planeopt/fw_successor_routine_store.py"} <= set(package.namelist()),
                "Pinned reader wheel lacks routine saved readers")
    tool = Path(__file__).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".m7-archive-", dir=output.parent) as directory:
        target = Path(directory) / "archive"
        target.mkdir()
        pack = Pack(target)
        files = {}
        try:
            sources = sorted(row for _, rows in supplied for row in rows)
            for name, path, checksum in sources:
                if path.suffix.lower() == ".xlsx":
                    _audit_workbook(path, allowed_paths)
                files[name] = pack.file(path, checksum, allowed_paths)
            wheel_name = f"reader/{wheel.name}"
            # This wheel is covered by its own reviewed digest and must survive byte-for-byte.
            files[wheel_name] = pack.file(wheel, approval["wheel_sha256"], None)
        finally:
            pack.close()
        copyfile(tool, target / "archive-tool.py")
        manifest = dict(schema=SCHEMA, runs=records, files=files, parts=pack.parts, chunks=pack.chunks,
                        reader_wheel=wheel_name, tool_sha256=digest_file(tool))
        (target / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        verify(target)
        require(not output.exists(), "Archive target was created during packing")
        target.rename(output)
    return manifest


def _manifest(root):
    manifest = read_json(owned(root, "manifest.json"))
    require(manifest["schema"] == SCHEMA, "Unsupported public archive format")
    files, chunks, parts = (manifest[key] for key in ("files", "chunks", "parts"))
    require(len({name.casefold() for name in files}) == len(files), "Archive has colliding file paths")
    entries = manifest["runs"]
    run_roots = {entry["path"] for entry in entries}
    require(len(run_roots) == len(entries) and entries and all(
        RUN_ID.fullmatch(entry["run_id"]) and entry["revision"] in REVISIONS
        and entry["path"] == f"designs/{DESIGN}/runs/{entry['run_id']}"
        and files[f"{entry['path']}/result.json"]["sha256"] == entry["result_sha256"]
        for entry in entries
    ), "Archive has an invalid public run roster")
    wheel = manifest["reader_wheel"]
    require(re.fullmatch(r"reader/planeopt-[A-Za-z0-9_.+-]+\.whl", wheel) and wheel in files, "Missing pinned reader wheel")
    for name, item in files.items():
        local_name(name)
        require((name == wheel or any(name.startswith(path + "/") for path in run_roots))
                and DIGEST.fullmatch(item["sha256"]) and type(item["length"]) is int and item["length"] >= 0
                and sum(chunks[key]["length"] for key in item["chunks"]) == item["length"],
                "Archive member is unbound or has the wrong recorded length")
    require({key for item in files.values() for key in item["chunks"]} == chunks.keys()
            and {item["part"] for item in chunks.values()} == parts.keys(), "Archive contains unused chunks or parts")
    require(all(DIGEST.fullmatch(key) and type(item["length"]) is int and 0 < item["length"] <= CHUNK_BYTES
                for key, item in chunks.items()), "Archive has invalid content addresses")
    for name, item in parts.items():
        require(re.fullmatch(r"part-[0-9]{4,}.zip", name) and type(item["length"]) is int
                and 0 < item["length"] < PART_BYTES and DIGEST.fullmatch(item["sha256"]), "Invalid ZIP partition binding")
    require({path.name for path in root.iterdir()} == {"manifest.json", "archive-tool.py"} | parts.keys(),
            "Archive directory contains a missing or unrelated file")
    require(digest_file(owned(root, "archive-tool.py")) == manifest["tool_sha256"], "Archive tool copy is misbound")
    return manifest


def _verify(root, restored=None):
    manifest = _manifest(root)
    chunks, parts = manifest["chunks"], manifest["parts"]
    members = {name: {} for name in parts}
    for key, descriptor in chunks.items():
        members[descriptor["part"]][key] = descriptor["length"]
    with ExitStack() as stack:
        zips = {}
        for name, item in parts.items():
            path = owned(root, name)
            require(path.stat().st_size == item["length"] and digest_file(path) == item["sha256"],
                    "ZIP partition differs from its sealed bytes")
            archive = stack.enter_context(ZipFile(path))
            infos = archive.infolist()
            require(len(infos) == len(members[name]) and {i.filename: i.file_size for i in infos} == members[name],
                    "ZIP members differ from the addressed chunks")
            zips[name] = archive
        for name, item in manifest["files"].items():
            with ExitStack() as handles:
                whole = sha256()
                total = 0
                target = None
                if restored is not None:
                    path = owned(restored, name)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    target = handles.enter_context(path.open("xb"))
                for key in item["chunks"]:
                    descriptor = chunks[key]
                    in_chunk = 0
                    content = sha256()
                    with zips[descriptor["part"]].open(key) as reader:
                        while part := reader.read(STREAM_BYTES):
                            content.update(part)
                            in_chunk += len(part)
                            whole.update(part)
                            total += len(part)
                            if target:
                                target.write(part)
                    require(in_chunk == descriptor["length"] and content.hexdigest() == key,
                            "ZIP chunk differs from its content address")
                require(total == item["length"] and whole.hexdigest() == item["sha256"],
                        "Reconstructed file differs from its sealed bytes")
    return manifest


def verify(archive):
    return _verify(archive.resolve(strict=True))


def restore(archive, output):
    output = output.absolute()
    require(not output.exists(), "Restore target already exists")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".m7-restore-", dir=output.parent) as private:
        staged = Path(private) / "restore"
        staged.mkdir()
        manifest = _verify(archive.resolve(strict=True), staged)
        require(not output.exists(), "Restore target was created during extraction")
        staged.rename(output)
    return manifest


_READER = """\
from base64 import b64decode
from pathlib import Path
import sys
import json
wheel, folder, book = sys.argv[1:]
sys.path.insert(0, wheel)
from planeopt.fw_results import inspect_saved
for entry in json.loads(book):
    route = Path(folder) / entry["path"]
    saved = json.loads((route / "result.json").read_bytes())
    design, run_id = route.parent.parent, entry["run_id"]
    inventory = inspect_saved(design, run_id, "list_results")
    assert inventory["run"]["run_id"] == run_id
    geometry = inspect_saved(design, run_id, "get_design_geometry")
    assert geometry["geometry"]["installation"]["W9"] == "open"
    inspections = dict(case=None, raw=False)
    for key, evidence in saved["evidence_index"].items():
        row = saved["mission_result"]["records"][key]
        if not row["state"].get("loads") or not evidence.get("attempts"):
            continue
        point = inspect_saved(design, run_id, "get_operating_point", case_id=key)
        assert point["case"]["case_id"] == key
        span = inspect_saved(design, run_id, "get_spanwise_data", case_id=key, evidence_id=f"{key}:native-strips")
        assert span["rows"]
        attempt = str(row["state"]["state_id"])
        raw = inspect_saved(design, run_id, "get_raw_solver_output", case_id=key,
                            artifact_id=f"{attempt}:commands.txt", length=64)
        digest = evidence["attempts"][attempt]["native"]["commands.txt"]
        with (route / "objects" / digest).open("rb") as original:
            assert b64decode(raw["data"], validate=True) == original.read(64)
        inspections.update(case=key, raw=True)
        break
    print(json.dumps(dict(run_id=run_id, revision=entry["revision"], geometry=True, **inspections)))
"""


def replay(archive, restored, python):
    root = restored.resolve(strict=True)
    manifest = _manifest(archive.resolve(strict=True))
    for name, item in manifest["files"].items():
        path = owned(root, name)
        require(path.stat().st_size == item["length"] and digest_file(path) == item["sha256"],
                "Restored bytes differ from their archived identity")
    wheel = owned(root, manifest["reader_wheel"])
    run([python, "-I", "-B", "-c", _READER, wheel, root, json.dumps(manifest["runs"])], cwd=root, check=True)


def main():
    parser = ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="action", required=True)
    pack = subparsers.add_parser("build")
    pack.add_argument("output", type=Path)
    pack.add_argument("--run", type=Path, action="append", required=True)
    pack.add_argument("--wheel", type=Path, required=True)
    pack.add_argument("--approval", type=Path, required=True, help="Reviewed JSON with runs, wheel_sha256 and absolute_paths")
    check = subparsers.add_parser("verify")
    check.add_argument("archive", type=Path)
    unpack = subparsers.add_parser("restore")
    unpack.add_argument("archive", type=Path)
    unpack.add_argument("output", type=Path)
    reader = subparsers.add_parser("replay")
    reader.add_argument("archive", type=Path)
    reader.add_argument("restored", type=Path)
    reader.add_argument("--python", default=sys.executable)
    args = parser.parse_args()
    if args.action == "replay":
        replay(args.archive, args.restored, args.python)
    else:
        result = (build(args.output, args.run, args.wheel, args.approval) if args.action == "build" else
                  restore(args.archive, args.output) if args.action == "restore" else verify(args.archive))
        print(json.dumps(dict(runs=len(result["runs"]), files=len(result["files"]),
                              parts=len(result["parts"]), chunks=len(result["chunks"]))))


if __name__ == "__main__":
    main()
