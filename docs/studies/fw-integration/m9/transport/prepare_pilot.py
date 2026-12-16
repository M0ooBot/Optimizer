"""Draft a reviewable one-cold B19 plan using an already captured nominal preview."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile

# Isolated Python omits the script directory from its import search path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from persistent_mcp import (
    CORRECTED_SERVICE, CORRECTED_WHEEL, DIRECT_HANDOFF, PILOT_PURPOSE, PLAN_SCHEMA, STOCK_METHOD,
    canonical, digest, load_plan, require, save,
)


ROOT = Path(__file__).resolve().parents[5]
DIRECT_ARCHIVE = "docs/studies/fw-integration/m7/direct/b19-client.tar.gz"
DIRECT_ARCHIVE_SHA = "cc1e41905c3603c5c20b7355802ed2e35a076f97d467f57df2f03d53d5b89837"
DIRECT_RESPONSE_SHA = "3a7c4ad2d733bd80b911d26c53eb48635900b196d0133b4b338063938471bd72"
NON_MODEL = {"gui", "report", "cli.py", "__main__.py"}


def archived_input_hashes(git):
    raw = subprocess.check_output([git, "show", f"{DIRECT_HANDOFF}:{DIRECT_ARCHIVE}"], cwd=ROOT, timeout=30)
    require(sha256(raw).hexdigest() == DIRECT_ARCHIVE_SHA, "M7 DIRECT archive digest differs")
    with tarfile.open(fileobj=BytesIO(raw)) as archive:
        with archive.extractfile("direct01-b19/response.json") as stream:
            response = stream.read()
    require(sha256(response).hexdigest() == DIRECT_RESPONSE_SHA, "M7 DIRECT B19 response digest differs")
    return json.loads(response)["bindings"]["input_hashes"]


def package_model_sha(wheel):
    """Mirror the corrected wheel's package-only fingerprint without importing it."""
    require(digest(wheel) == CORRECTED_WHEEL, "The pilot wheel differs from the corrected DIRECT pin")
    value = sha256()
    with ZipFile(wheel) as archive:
        for member in sorted(archive.namelist()):
            path = PurePosixPath(member)
            if (member.endswith("/") or len(path.parts) < 2 or path.parts[0] != "planeopt"
                    or path.parts[1] in NON_MODEL or path.suffix in {".pyc", ".pyo"}
                    or "__pycache__" in path.parts):
                continue
            value.update(path.relative_to("planeopt").as_posix().encode() + b"\0" + archive.read(member) + b"\0")
    return value.hexdigest()


def file_binding(path):
    # Preserve the venv entry point even when it is a symlink to system Python.
    return {"path": str(path.absolute()), "sha256": digest(path)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("request", "preview", "server-python", "wheel", "stock-executable", "dependency-paths",
                   "flow5-worker", "designs-root", "catalog", "output"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    parser.add_argument("--flow5-lib", type=Path, action="append", required=True)
    parser.add_argument("--git", default="git")
    args = parser.parse_args()
    require(len(args.flow5_lib) == 3, "Supply each reviewed Flow5 library exactly once")
    arm = dict(method=STOCK_METHOD, server_python=file_binding(args.server_python), wheel=file_binding(args.wheel),
               package_model_sha256=package_model_sha(args.wheel), stock_executable=file_binding(args.stock_executable),
               dependency_paths=file_binding(args.dependency_paths),
               flow5=dict(worker=file_binding(args.flow5_worker), libraries=list(map(file_binding, args.flow5_lib))))
    slot = dict(request=file_binding(args.request), preview=file_binding(args.preview),
                designs_root=str(args.designs_root.resolve(strict=True)), catalog=str(args.catalog.resolve(strict=True)))
    plan = dict(schema=PLAN_SCHEMA, purpose=PILOT_PURPOSE,
                handoff=dict(name="DIRECT", commit=DIRECT_HANDOFF, service_revision=CORRECTED_SERVICE),
                arms={"baseline": arm}, workloads=[dict(id="b19", starting_arm="baseline",
                                                       input_hashes=archived_input_hashes(args.git),
                                                       arms={"baseline": slot})])
    raw = canonical(plan) + b"\n"
    pin = sha256(raw).hexdigest()
    with TemporaryDirectory(dir=args.output.resolve().parent) as temporary:
        candidate = Path(temporary) / "pilot.json"
        save(candidate, raw)
        load_plan(candidate, pin, pilot_only=True)
    save(args.output, raw)
    print(pin)


if __name__ == "__main__":
    main()
