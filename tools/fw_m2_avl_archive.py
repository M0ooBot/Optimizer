"""Pack the M2 AVL evidence with content-addressed reuse inside a portable tar."""

import argparse
from gzip import GzipFile
from hashlib import sha256
import json
from pathlib import Path
import tarfile


def archive(output, entries):
    manifest = {}
    unique = {}
    with output.open("xb") as target, GzipFile(fileobj=target, filename="", mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w") as bundle:
            for label, source in entries:
                paths = sorted(source.rglob("*")) if source.is_dir() else [source]
                for path in paths:
                    if not path.is_file():
                        continue
                    name = str(Path(label) / path.relative_to(source)) if source.is_dir() else label
                    digest = sha256(path.read_bytes()).hexdigest()
                    manifest[name] = dict(sha256=digest, bytes=path.stat().st_size)
                    info = tarfile.TarInfo(name)
                    if digest in unique:
                        info.type = tarfile.LNKTYPE
                        info.linkname = unique[digest]
                        bundle.addfile(info)
                    else:
                        info.size = manifest[name]["bytes"]
                        with path.open("rb") as file:
                            bundle.addfile(info, file)
                        unique[digest] = name
    return dict(archive_sha256=sha256(output.read_bytes()).hexdigest(), files=manifest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("entries", nargs="+", help="List of portable label=path inputs")
    args = parser.parse_args()
    manifest = archive(args.output, [(name, Path(path)) for name, path in
                                     (entry.split("=", 1) for entry in args.entries)])
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
