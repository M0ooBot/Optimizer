"""Package and independently verify the isolated VELSUM trial."""

from argparse import ArgumentParser
import gzip
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import tarfile

from tools.fw_m5_velocity import FIXTURES, OUTPUTS, INPUTS, replay
from tools.fw_m5_avl_pivots import digest

M2_STUDY = Path(__file__).resolve().parents[1] / 'docs/studies/fw-integration/m2'
EXCLUDED = {"build/avl", "build/asetup.o", "manifest.json"}


def hashes(root):
    return {file.relative_to(root).as_posix(): digest(file)
            for file in sorted(root.rglob("*"))
            if file.is_file() and file.relative_to(root).as_posix() not in EXCLUDED}


def pack(root, archive):
    verify_references(root)
    report = replay(root)
    if report != json.loads((root / "report.json").read_text()):
        raise ValueError("Live replay differs from the recorded report")
    build = (root / "build/build.json").read_text()
    build = build.replace(str(root.resolve()), "@RUN@")
    build = re.sub(r"0x[0-9a-f]{12,}", "@RUNTIME_ADDRESS@", build)
    portable = {"build/build.json": build.encode()}
    for path in root.glob("*/time.txt"):
        arm = path.parent.name.rsplit("-", 1)[-1]
        text = path.read_text()
        text = re.sub(r'(?<=taskset -c 16 )/\S+/avl(?= airplane\.avl")', f"@{arm.upper()}@/avl", text)
        portable[path.relative_to(root).as_posix()] = text.encode()
    manifest = dict(schema="fw-m5-velocity-evidence-v1", files=hashes(root), original_sha256={})
    for name, contents in portable.items():
        manifest["original_sha256"][name] = manifest["files"][name]
        manifest["files"][name] = sha256(contents).hexdigest()
    with archive.open("xb") as stream, gzip.GzipFile(fileobj=stream, mode="wb", mtime=0) as compressed, (
        tarfile.open(fileobj=compressed, mode="w")
    ) as tar:
        seen = {}
        for name, identity in sorted(manifest["files"].items()):
            info = tarfile.TarInfo(name)
            if identity in seen:
                info.type = tarfile.LNKTYPE
                info.linkname = seen[identity]
                tar.addfile(info)
            elif name in portable:
                payload(tar, info, portable[name])
            else:
                file = root / name
                info.size = file.stat().st_size
                with file.open("rb") as contents:
                    tar.addfile(info, contents)
            seen.setdefault(identity, name)
        payload(tar, tarfile.TarInfo("manifest.json"), json.dumps(manifest, indent=2, sort_keys=True).encode())


def payload(tar, info, data):
    info.size = len(data)
    tar.addfile(info, BytesIO(data))


def verify_references(root):
    with gzip.open(M2_STUDY / "avl-evidence-manifest.json.gz", "rt") as stream:
        archived = json.load(stream)["files"]
    for case in FIXTURES:
        prefix = f"stock/{case}/"
        approved = {name[len(prefix):]: entry["sha256"] for name, entry in archived.items()
                    if name.startswith(prefix)}
        wanted = {name: identity for name, identity in approved.items()
                  if name in (*INPUTS, *OUTPUTS, "stdout.txt", "stderr.txt") or name.startswith("airplane.avl.af")}
        observed = {file.name: digest(file) for file in (root / "reference" / case).iterdir()}
        if observed != wanted:
            raise ValueError(f"{case} reference differs from the published M2 raw evidence")


def verify(root):
    verify_references(root)
    manifest = json.loads((root / "manifest.json").read_text())
    if (manifest["schema"] != "fw-m5-velocity-evidence-v1" or manifest["files"] != hashes(root)
            or replay(root) != json.loads((root / "report.json").read_text())):
        raise ValueError("Portable VELSUM evidence differs from its manifest or report")
    print("Verified isolated VELSUM evidence and replayed all numerical and timing gates.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--pack", type=Path)
    group.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.verify:
        verify(args.output)
    else:
        pack(args.output, args.pack)
