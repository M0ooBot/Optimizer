"""Read access to fixed B19 study artifacts, with source-byte integrity checks."""

import gzip
import hashlib
from pathlib import Path


B19_DESIGN = "flying-wing-1"
ARCHIVE_DIR = Path(".fw-evidence") / "archive"
ISSUE_COMMIT = "7ee65fea58c91c74c5b9592afe211769bf32a6ea"
LOW_SPEED_COMMIT = "e5315509e90fca25a7b00b40b761a79d5dc65e8e"
ISSUE_PATH = "docs/studies/fw3-issue-28/baseline"
LOW_SPEED_PATH = "docs/studies/fw-study-1/replay"

# Source SHA-256 checks the original bytes even where the local fixture uses gzip.
SOURCES = {
    "manifest.json": ("manifest.json", "f72f7528f79ed9d74cb8191b169170450d70f8268ae8df625877ba6116f1ff21"),
    "sections.json": ("sections.json.gz", "beebb555e44a272a3266bcb33aaa7a2f5f381c6ee3502d46c06f886f9da2c267"),
    "result.json": ("result.json.gz", "58bdb380b625710ab1c8cafdb26c8849f0c7880b3cabbd35570e71d1e0df9a97"),
    "p03-scorecard.json": (
        "p03-scorecard.json", "956959c98fbb50f3540cf087bc1e278809f0348537e8673ab0445e0e0776078e",
    ),
    "b19-4deg-binned.csv": (
        "b19-4deg-binned.csv", "33357a0d0f6cd37a33b9858a4b82513e2a1bd593206301bcce14d84a91724b1e",
    ),
    "b19-bare-ll16-alpha4-strips.csv": (
        "b19-bare-ll16-alpha4-strips.csv.gz", "3bdc07abd260769cfb86359d95f15a5887a99ad700fc4208db79972055b2b7b5",
    ),
    "b19-bare-avl-alpha4-strips.csv": (
        "b19-bare-avl-alpha4-strips.csv.gz", "cc2c256a05735e933096d34ef8a8c5bc358c916d8b0368c9c7387577b21e4725",
    ),
    "refined-raw.json.gz": (
        "refined-raw.json.gz", "51f9936f8fe27f1c059db377e9725d35c4b8af7981a16aa2afc77a72d3a0c4d9",
    ),
}


def check_source(name, data):
    if hashlib.sha256(data).hexdigest() != SOURCES[name][1]:
        raise ValueError(f"Archive source integrity check failed for {name}.")


def load_source(folder, name):
    stored, _ = SOURCES[name]
    path = folder / stored
    if path.is_symlink() or path.resolve().parent != folder.resolve():
        raise ValueError(f"Archive source path is outside the design for {name}.")
    data = path.read_bytes()
    if stored != name:
        data = gzip.decompress(data)
    check_source(name, data)
    return data

