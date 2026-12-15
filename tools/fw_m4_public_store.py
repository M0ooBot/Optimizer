"""Shared byte storage for offline M4 evidence, with validated M3 references."""

import gzip
import os
from pathlib import Path, PureWindowsPath
import re
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from tools.fw_m3_benchmark_evidence import atomic, encoded
from tools.fw_m3_publish_archive import Blobs, digest, file_digest, read_json, read_result

LIMIT = 48 * 1024**2
PART = LIMIT - 65536
HEX = re.compile("[0-9a-f]{64}")
REFERENCE = Path("docs/studies/fw-integration/m3/expanded/requests/expanded-cold")


def checked_key(key):
    if not isinstance(key, str) or not HEX.fullmatch(key):
        raise ValueError("Invalid digest")
    return key


def safe_name(name):
    parts = name.split("/")
    if any(not part or part in (".", "..") or part[-1] in " ."
           or any(char in part for char in '\\:<>"|?*') or PureWindowsPath(part).is_reserved()
           or any(ord(char) < 32 for char in part) for part in parts):
        raise ValueError("Unsafe publication path")
    return name


def child(root, name):
    for part in safe_name(name).split("/"):
        root /= part
        if root.is_symlink() or getattr(root, "is_junction", lambda: False)():
            raise ValueError("Symlink or junction in evidence path")
    return root


class Store:
    def __init__(self, root, reference, manifest, stack, *, staging=None):
        self.root, self.manifest = root, manifest
        self.objects, self.chunks = manifest["objects"], manifest["chunks"]
        self.reference = None
        if manifest.get("reference") is not None and reference is not None:
            release_hash = file_digest(reference / "release.json")
            if manifest["reference"] != release_hash:
                raise ValueError("M3 reference release digest differs")
            stamp = read_json(reference / "release.json")
            if file_digest(reference / "result.json.gz") != stamp["files_sha256"]["result.json.gz"]:
                raise ValueError("M3 reference result digest differs")
            self.reference = stack.enter_context(Blobs(reference, read_result(reference)["blob_index"]))
        self.staging = staging
        self.staged = set()
        self.archives = {}
        stack.callback(self.close)
        self.pending = {}
        self.size = 0

    def close(self):
        for archive in self.archives.values():
            archive.close()

    def put(self, raw):
        key = digest(raw)
        if key in self.objects:
            return key
        if self.reference and key in self.reference.index:
            if self.reference.fetch(key) != raw:
                raise ValueError("M3 reference evidence differs")
            self.objects[key] = None
            return key
        compressed = gzip.compress(raw, mtime=0)
        fragments = []
        for offset in range(0, len(compressed), PART):
            piece = compressed[offset:offset + PART]
            if self.size + len(piece) + 250 >= LIMIT - 22:
                self.flush()
            member = f"{key}-{len(fragments)}"
            self.pending[member] = piece
            self.size += len(piece) + 250
            fragments.append((f"{len(self.chunks):05d}", member))
        self.objects[key] = fragments
        return key

    def flush(self):
        if not self.pending:
            return
        number = f"{len(self.chunks):05d}"
        if self.staging is not None:
            self.staged.add(number)
        target = self.chunk_path(number)
        temp = target.with_suffix(".work")
        with ZipFile(temp, "w", compression=ZIP_STORED) as archive:
            for name, data in self.pending.items():
                archive.writestr(ZipInfo(name), data)
        if temp.stat().st_size >= LIMIT:
            raise ValueError("Publication chunk exceeds 48 MiB")
        with temp.open("r+b") as stream:
            os.fsync(stream.fileno())
        temp.replace(target)
        self.chunks[number] = dict(sha256=file_digest(target), members=sorted(self.pending))
        self.pending.clear()
        self.size = 0

    def chunk_path(self, number):
        if number in self.staged:
            return child(self.staging, f"{number}.zip")
        return child(self.root, f"chunks/{number}.zip")

    def commit(self):
        """Expose staged chunks only after the caller validates the transaction."""
        self.flush()
        for number in sorted(self.staged):
            archive = self.archives.pop(number, None)
            if archive is not None:
                archive.close()
            self.chunk_path(number).replace(child(self.root, f"chunks/{number}.zip"))
        atomic(self.root / "release.json", encoded(self.manifest) + b"\n")
        self.staged.clear()

    def open_chunk(self, number):
        if not re.fullmatch(r"\d{5,}", number):
            raise ValueError("Invalid chunk number")
        if number not in self.archives:
            path = self.chunk_path(number)
            expected = self.chunks[number]
            if path.stat().st_size >= LIMIT or file_digest(path) != expected["sha256"]:
                raise ValueError("Publication chunk size or digest differs")
            archive = ZipFile(path)
            members = archive.infolist()
            if (sorted(item.filename for item in members) != expected["members"]
                    or any(item.compress_type != ZIP_STORED for item in members)
                    or sum(item.file_size for item in members) >= LIMIT):
                archive.close()
                raise ValueError("Publication chunk inventory differs")
            self.archives[number] = archive
        return self.archives[number]

    def fetch(self, key):
        parts = self.objects[checked_key(key)]
        if parts is None:
            if self.reference is None:
                raise ValueError("M3 reference is required for this evidence")
            return self.reference.fetch(key)
        if not parts:
            raise ValueError("Empty object locator")
        pieces = []
        for index, (number, member) in enumerate(parts):
            if member != f"{key}-{index}":
                raise ValueError("Invalid object locator")
            pieces.append(self.open_chunk(number).read(member))
        raw = gzip.decompress(b"".join(pieces))
        if digest(raw) != key:
            raise ValueError("Publication object digest differs")
        return raw

    def verify(self):
        inventory = {path.name for path in child(self.root, "chunks").iterdir()}
        if inventory != {f"{number}.zip" for number in self.chunks}:
            raise ValueError("Publication chunk inventory includes uncommitted or missing files")
        inventories = {number: [] for number in self.chunks}
        for key, parts in self.objects.items():
            if parts is not None:
                for number, member in parts:
                    inventories[number].append(member)
            self.fetch(key)
        if any(sorted(members) != self.chunks[number]["members"]
               for number, members in inventories.items()):
            raise ValueError("Unreferenced publication chunk member")
