"""Package a completed frozen M1 benchmark replay without runtime paths."""

import argparse
import gzip
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tarfile
from zipfile import ZipFile

from fw_successor_benchmark import ORDER


def portable_record(data):
    if "executable" in data and data.get("method") == "stock AVL direct trim":
        data["executable"] = "avl"
    return data


def encoded(record):
    return (json.dumps(record, separators=(",", ":"), ensure_ascii=False) + "\n").encode()


def export(source, measurements, target):
    trace = measurements / "measurements.jsonl"
    records = [json.loads(line, object_hook=portable_record) for line in trace.read_bytes().splitlines()]
    samples = [record for record in records if "label" in record]
    if tuple((sample["label"], sample["capture"]) for sample in samples) != ORDER:
        raise ValueError("Expected every request in frozen protocol order")
    benchmark = source / "tools/fw_successor_benchmark.py"
    protocol = source / "docs/studies/fw-integration/m1/benchmark-protocol.md"
    contributors = {"benchmark.py": benchmark, "protocol.md": protocol}

    seen = {}
    with target.open("xb") as output, gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0) as compressed:
        with tarfile.open(mode="w", fileobj=compressed) as archive:
            add(archive, seen, "measurements.jsonl", b"".join(map(encoded, records)))
            for name, path in contributors.items():
                add(archive, seen, name, path.read_bytes())
            for sample in samples:
                arm = sample["capture"]
                run_id = sample["result"]["run_id"]
                prefix = f"flying-wing-1/runs/{run_id}"
                saved_run = measurements / arm / prefix
                if not (saved_run / "result.json").is_file():
                    raise ValueError(f"Missing saved index for {run_id}")
                for path in sorted(saved_run.rglob("*")):
                    if path.is_file():
                        data = path.read_bytes()
                        if path == saved_run / "result.json":
                            data = encoded(json.loads(data, object_hook=portable_record))
                        add(archive, seen, f"{prefix}/{path.relative_to(saved_run).as_posix()}", data)


def add(archive, seen, name, data):
    entry = tarfile.TarInfo(name)
    digest = sha256(data).hexdigest()
    if digest in seen:
        entry.type = tarfile.LNKTYPE
        entry.linkname = seen[digest]
        archive.addfile(entry)
    else:
        check_paths(data, name)
        if name.endswith(".xlsx"):
            with ZipFile(BytesIO(data)) as workbook:
                for entry_name in workbook.namelist():
                    check_paths(workbook.read(entry_name), f"{name}/{entry_name}")
        entry.size = len(data)
        archive.addfile(entry, BytesIO(data))
        seen[digest] = name


def check_paths(data, name):
    for fragment in (b"/home/", b"/tmp/fw-", b"/tmp/planeopt-", b"/users/", b"\\users\\"):
        if fragment in data.lower():
            raise ValueError(f"Runtime path in {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("measurements", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    export(args.source, args.measurements, args.target)
    print(args.target.stat().st_size, sha256(args.target.read_bytes()).hexdigest())
