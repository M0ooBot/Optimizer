"""Prepare the exact B19 offline fixtures from two pinned Git revisions."""

import argparse
import gzip
import io
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from planeopt.fw_archive_sources import (
    ARCHIVE_DIR, B19_DESIGN, ISSUE_COMMIT, ISSUE_PATH, LOW_SPEED_COMMIT, LOW_SPEED_PATH,
    SOURCES, check_source, load_source,
)


def _blob(commit, path):
    return subprocess.check_output(["git", "-C", str(ROOT), "show", f"{commit}:{path}"])


def _install(target, name, content):
    check_source(name, content)
    stored, _ = SOURCES[name]
    (target / stored).write_bytes(gzip.compress(content, compresslevel=1, mtime=0) if stored != name else content)


def prepare(design):
    if design.name != B19_DESIGN:
        raise ValueError(f"The design folder must be named {B19_DESIGN}.")
    target = design / ARCHIVE_DIR
    if target.is_dir():
        for name in SOURCES:
            load_source(target, name)
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp) / "archive"
        staged.mkdir()
        for name in ("manifest.json", "p03-scorecard.json", "b19-4deg-binned.csv"):
            _install(staged, name, _blob(ISSUE_COMMIT, f"{ISSUE_PATH}/{name}"))
        for bundle, members in (
            ("b19-frozen.tar.gz", ("result.json", "inputs/designs/flying-wing-1/geometry/b19/sections.json")),
            ("p03-raw.tar.gz", ("b19-bare-ll16-alpha4-strips.csv", "b19-bare-avl-alpha4-strips.csv")),
        ):
            blob = _blob(ISSUE_COMMIT, f"{ISSUE_PATH}/{bundle}")
            with tarfile.open(fileobj=io.BytesIO(blob)) as archive:
                for member in members:
                    with archive.extractfile(member) as entry:
                        _install(staged, Path(member).name, entry.read())
        _install(staged, "refined-raw.json.gz", _blob(LOW_SPEED_COMMIT, f"{LOW_SPEED_PATH}/refined-raw.json.gz"))
        staged.rename(target)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("design", type=Path, help="Path to a fixture or existing flying-wing-1 design folder")
    print(prepare(parser.parse_args().design.resolve()))

