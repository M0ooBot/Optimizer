"""Request-local routine evidence transport between solver workers and the store."""

from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def put_evidence(root, value):
    data = value if isinstance(value, bytes) else encoded(value)
    digest = sha256(data).hexdigest()
    relative = f"objects/{digest}"
    target = root / relative
    if not target.exists():
        with NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
                stream.close()
                temporary.replace(target)
            finally:
                temporary.unlink(missing_ok=True)
    return dict(file=relative, sha256=digest, length=len(data))


def read_evidence(root, descriptor):
    digest = descriptor["sha256"]
    if (descriptor["file"] != f"objects/{digest}" or len(digest) != 64
            or any(char not in "0123456789abcdef" for char in digest)):
        raise ValueError("Invalid routine evidence descriptor")
    data = (root / descriptor["file"]).read_bytes()
    if len(data) != descriptor["length"] or sha256(data).hexdigest() != digest:
        raise ValueError("Routine evidence bytes differ from their descriptor")
    return data


def read_dense_case(root, records, evidence, case_id):
    """Resolve a logical case with the full state of its bound observation."""
    record = records[case_id]
    source_id = record["shared_from"] or case_id
    dense = json.loads(read_evidence(root, evidence[source_id]["case"]))
    if dense["id"] != source_id:
        raise ValueError(f"Routine evidence is misbound for {case_id}")
    return dense if source_id == case_id else dict(record, state=dense["state"])


class WorkerEvents:
    """Keep event receipt independent of worker pipes and their cleanup."""

    def __init__(self, path):
        self.path = path
        self.offsets = {}

    def put(self, event):
        with (self.path / str(os.getpid())).open("ab") as stream:
            stream.write(encoded(event) + b"\n")

    def drain(self):
        events = []
        for file in sorted(self.path.iterdir()):
            with file.open("rb") as stream:
                stream.seek(self.offsets.get(file, 0))
                while line := stream.readline():
                    if not line.endswith(b"\n"):
                        break
                    events.append(json.loads(line))
                    self.offsets[file] = stream.tell()
        return sorted(events, key=lambda event: event["at"])
