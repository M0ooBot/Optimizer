"""Content-addressed storage for the expanded M3 direct benchmark."""

import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_STORED, ZipFile


PART_LIMIT = 78_000_000


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def atomic(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


class BlobWriter:
    def __init__(self, directory):
        self.directory = directory

    def put(self, data):
        key = sha256(data).hexdigest()
        path = self.directory / key
        if not path.exists():
            atomic(path, gzip.compress(data, compresslevel=1, mtime=0))
        return key


def pack(directory, output):
    """Partition gzipped blobs into durable bounded archives without recompressing."""
    index = {}
    paths = iter(sorted(directory.iterdir()))
    current = next(paths, None)
    part = 0
    while current is not None:
        name = f"evidence-{part:03d}.zip"
        temp = output / (name + ".tmp")
        estimated = 22
        with ZipFile(temp, "w", compression=ZIP_STORED) as archive:
            while current is not None:
                size = current.stat().st_size + 250
                if size > PART_LIMIT - 22:
                    raise ValueError(f"Evidence blob exceeds partition allowance: {current.name}")
                if estimated + size > PART_LIMIT:
                    break
                archive.write(current, current.name)
                index[current.name] = name
                estimated += size
                current = next(paths, None)
        with temp.open("rb") as stream:
            os.fsync(stream.fileno())
        temp.replace(output / name)
        part += 1
    return index


def read_blob(root, index, key):
    with ZipFile(root / index[key]) as archive:
        raw = gzip.decompress(archive.read(key))
    if sha256(raw).hexdigest() != key:
        raise ValueError(f"Evidence hash mismatch: {key}")
    return raw


def scoped_wave(rows):
    """Keep selected seed/child chains in the same worker call."""
    groups = {}
    for row in rows:
        seed = groups.get(row["seed"])
        if seed is None:
            seed = []
        seed.append(row["id"])
        groups[row["id"]] = seed
    return [group for key, group in groups.items() if key == group[0]]
