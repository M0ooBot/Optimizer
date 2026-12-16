"""Inventory immutable M9 evidence with the Python standard library.

From the repository root, run `python -B docs/studies/fw-integration/m9/inventory.py --write`
when sealing evidence, then run the same command with `--verify` in a fresh checkout.
`--self-test` exercises additions, omissions, mutation, archives and platform line endings.
"""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import stat


ROOT = Path(__file__).resolve().parent
MANIFEST = "inventory.json"
SCHEMA = "fw-m9-inventory-v1"
ANCHORS = {
    "planning_commit": "af00dada76fa7b86069274c3127081b4c7b7c4c1",
    "planning_parent": "6608412a2b4af704bde5066227737d0f7b31fdac",
    "m7_contract_commit": "f8bf5a88701dc2564e90684ebcd1bf7e626f5edd",
    "git_blob_payload_sha256": {
        "docs/FW_SOLVER_PARALLEL_PLAN.md": "2d99c3eab64b5fe4e13c464bc63335774c30108b308fc68003071f68098784b5",
        "docs/FW_SOLVER_SPEED_TRIALS.md": "be26c0025db4a05898a6670975bd8706d99ff1d2d3c3ce23b3b4e8e9c878ce72",
        "docs/studies/fw-integration/m7/contract/CONTRACT-v1.md": "f99295d81f7e60e3e134e35b5af6f3f29098347b14c72f8a38f7b0e100343d10",
    },
}
EXCLUDED_ROOT_FILES = {MANIFEST, "STATUS.md"}
CACHE_DIRS = {"__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache"}
CACHE_SUFFIXES = {".pyc", ".pyo"}
TEXT_NAMES = {".gitattributes", ".gitignore"}
TEXT_SUFFIXES = {".avl", ".csv", ".f", ".f90", ".json", ".jsonl", ".md", ".patch", ".py",
                 ".sh", ".sha256", ".stderr", ".stdout", ".toml", ".tsv", ".txt", ".yaml", ".yml"}


def safe_stat(path):
    observed = path.lstat()
    if (stat.S_ISLNK(observed.st_mode)
            or getattr(observed, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)):
        raise ValueError(f"Linked or reparse-point inventory path: {path}")
    return observed


def fingerprint(path, relative):
    if not stat.S_ISREG(safe_stat(path).st_mode):
        raise ValueError(f"Not a regular inventory file: {relative}")
    raw = path.read_bytes()
    text = path.name in TEXT_NAMES or path.suffix.lower() in TEXT_SUFFIXES
    if text:
        raw.decode("utf-8")
        if b"\x00" in raw:
            raise ValueError(f"NUL byte in inventory text: {relative}")
        raw = raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return dict(path=relative, bytes=len(raw), encoding="text-lf" if text else "stored-bytes",
                sha256=sha256(raw).hexdigest())


def build(root):
    records = []
    if not stat.S_ISDIR(safe_stat(root).st_mode):
        raise ValueError(f"Inventory root is not a directory: {root}")

    def raise_walk_error(error):
        raise error

    for directory, folders, names in os.walk(root, onerror=raise_walk_error):
        directory = Path(directory)
        folders[:] = sorted(name for name in folders if name not in CACHE_DIRS)
        for name in folders:
            safe_stat(directory / name)
        for name in names:
            path = directory / name
            relative = path.relative_to(root).as_posix()
            if relative not in EXCLUDED_ROOT_FILES and path.suffix.lower() not in CACHE_SUFFIXES:
                records.append(fingerprint(path, relative))
    return dict(schema=SCHEMA, anchors=ANCHORS, files=sorted(records, key=lambda record: record["path"]))


def verify(root, recorded):
    live = build(root)
    if recorded.get("schema") != SCHEMA or recorded.get("anchors") != ANCHORS:
        raise ValueError("M9 inventory schema or pinned planning/contract anchors differ")
    saved = {item["path"]: item for item in recorded["files"]}
    if len(saved) != len(recorded["files"]):
        raise ValueError("M9 inventory repeats a file path")
    found = {item["path"]: item for item in live["files"]}
    missing = sorted(saved.keys() - found.keys())
    unexpected = sorted(found.keys() - saved.keys())
    changed = sorted(path for path in saved.keys() & found.keys() if saved[path] != found[path])
    if missing or unexpected or changed:
        raise ValueError(f"M9 inventory differs. Missing {missing}. Unexpected {unexpected}. Changed {changed}.")
    if live != recorded:
        raise ValueError("M9 inventory has reordered paths or unexpected metadata")
    return len(found)


def self_test():
    from copy import deepcopy
    from tempfile import TemporaryDirectory
    import unittest

    class InventoryTests(unittest.TestCase):
        def setUp(self):
            directory = self.enterContext(TemporaryDirectory())
            self.root = Path(directory)
            for path, raw in (("inventory.py", b"file\n"), ("evidence.json", b"{}\n"),
                              ("nested/STATUS.md", b"nested\n"), ("sample.tar.gz", b"\x00\r\n")):
                self.put(path, raw)
            self.saved = build(self.root)
            self.assertEqual(len(self.saved["files"]), 4)

        def put(self, path, contents):
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(contents)

        def test_lf_normalization_and_exact_exclusions(self):
            self.put("evidence.json", b"{}\r\n")
            self.put("STATUS.md", b"rolling handoff\r\n")
            self.put("inventory.json", b"generated\r\n")
            self.put("nested/__pycache__/snapshot.pyc", b"cache\r\n")
            self.put(".pytest_cache/README.md", b"cache\r\n")
            self.assertEqual(verify(self.root, self.saved), 4)

        def test_detects_missing_extra_changed_and_binary_envelope(self):
            self.put("evidence.json", b"[]\n")
            self.put("sample.tar.gz", b"\x00\n")
            self.put("hidden/.extra", b"additional")
            (self.root / "nested/STATUS.md").unlink()
            with self.assertRaisesRegex(ValueError, r"Missing \['nested/STATUS.md'\].*Unexpected \['hidden/.extra'\].*Changed \['evidence.json', 'sample.tar.gz'\]"):
                verify(self.root, self.saved)

        def test_cannot_change_pins_or_repeat_records(self):
            bad = deepcopy(self.saved)
            bad["anchors"]["m7_contract_commit"] = "wrong"
            with self.assertRaisesRegex(ValueError, "anchors differ"):
                verify(self.root, bad)
            bad = deepcopy(self.saved)
            bad["files"].append(bad["files"][0])
            with self.assertRaisesRegex(ValueError, "repeats"):
                verify(self.root, bad)

    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(InventoryTests))
    return 0 if result.wasSuccessful() else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--write", action="store_true", help="Generate inventory.json")
    choice.add_argument("--verify", action="store_true", help="Verify inventory.json against the study directory")
    choice.add_argument("--self-test", action="store_true", help="Run the focused inventory mutation tests")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    path = ROOT / MANIFEST
    try:
        if (path.exists() or path.is_symlink()) and not stat.S_ISREG(safe_stat(path).st_mode):
            raise ValueError(f"Inventory output is not a regular file: {path}")
        if args.write:
            record = build(ROOT)
            path.write_bytes((json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode())
            count = verify(ROOT, json.loads(path.read_bytes()))
            print(f"Wrote {count} M9 evidence file records")
        else:
            print(f"Verified {verify(ROOT, json.loads(path.read_bytes()))} M9 evidence file records")
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
