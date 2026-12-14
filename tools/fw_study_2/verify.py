"""Verify the Study 2 package and pinned parent inputs without importing solver code."""

import argparse
import csv
from hashlib import file_digest, sha1, sha256
import json
from math import isfinite
from pathlib import Path, PurePosixPath
import re
import tarfile
from tempfile import NamedTemporaryFile


ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs/studies/fw-study-2"
TOOLS = ROOT / "tools/fw_study_2"
INVENTORY = DOCS / "evidence.sha256"
PARENTS = {
    "fw3-issue-28": ("dca3e83f569dfd10478a04798fa65ad24febccdec02e7a999efc3c92246fb4ea", 102),
    "fw-study-1": ("476eefcfc574c4c70275d52c9a4163e22d5765464492767ef8506a9851efb7a5", 272),
    "fw-study-1b": ("97889998d5aa0991ee3c856eb5e29d3e44633803a1dc16824aba35c3777b78d9", 515),
}
B19 = "170576000436dcd8c06dc44837729d69726936da0dc85816e167ea2d6520e4e8"
B06 = "fd6d898de3850e251d4151007a2ea4a0250e94d9eac728b4e997d8cb1073477d"
B06_GEOMETRY_SCREEN_BLOB = "2130b242e0ced58fcaac82533a18f43897567ff4"
RECTANGLE_BLOB = "89eb9e0404eb208343d6722f9fc5829eac457974"
STOCK_AVL = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
INVENTORY_LINE = re.compile(r"([0-9a-f]{64})  (.+)")
INHERITED_TEXT = {
    ".avl", ".csv", ".dat", ".html", ".json", ".jsonl", ".md", ".py", ".sha256",
    ".svg", ".txt", ".yaml", ".yml", ".xml", ".toml", ".ps1", ".sh",
}
NEW_TEXT = INHERITED_TEXT | {
    ".c", ".h", ".cc", ".cpp", ".hpp", ".f", ".f90", ".log", ".tsv", ".cmake",
}
IGNORE_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
IGNORE_FILES = {".DS_Store"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def is_text(file, extensions):
    return (file.suffix.lower() in extensions or re.fullmatch(r"\.af\d+", file.suffix) is not None
            or file.name in {".gitattributes", "CMakeLists.txt"})


def digest(file, *, extensions=NEW_TEXT):
    if is_text(file, extensions):
        return sha256(file.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    return raw_digest(file)


def raw_digest(file):
    with file.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def git_blob(file):
    data = file.read_bytes()
    if is_text(file, INHERITED_TEXT):
        data = data.replace(b"\r\n", b"\n")
    return sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def entries(file):
    result = {}
    for number, text in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
        matched = INVENTORY_LINE.fullmatch(text)
        require(matched is not None, f"Malformed inventory at {file}:{number}")
        expected, name = matched.groups()
        path = PurePosixPath(name)
        require(path.as_posix() == name and not path.is_absolute() and ".." not in path.parts
                and "\\" not in name and ":" not in name, f"Unsafe inventory path {name}")
        require(name not in result, f"Duplicate inventory entry {name}")
        result[name] = expected
    return result


def verify_parent_pins():
    for name, (expected, count) in PARENTS.items():
        parent = DOCS.parent / name
        inventory = parent / "evidence.sha256"
        require(digest(inventory) == expected, f"Pinned parent inventory changed: {inventory}")
        listed = entries(inventory)
        require(len(listed) == count, f"Expected {count} parent entries in {inventory}")
        prefix = parent if name == "fw3-issue-28" else ROOT
        parent_digest = raw_digest if name == "fw3-issue-28" else digest
        for path, sha in listed.items():
            file = prefix / path
            require(file.is_file() and file.resolve().is_relative_to(prefix.resolve()),
                    f"Missing or unsafe inherited evidence {path}")
            require(parent_digest(file) == sha, f"Parent evidence changed: {path}")
    archive = DOCS.parent / "fw3-issue-28/baseline/b19-frozen.tar.gz"
    require(digest(archive) == B19, "Frozen B19 archive changed")
    require(git_blob(DOCS.parent / "fw3-issue-28/adapters/flow5-raw.zip") == RECTANGLE_BLOB,
            "Pinned rectangle script archive changed")
    require(git_blob(ROOT / "tools/data/fw3-runtime/fw-screen-results.json") == B06_GEOMETRY_SCREEN_BLOB,
            "Pinned historical flying-wing screen evidence changed")


def verify_b06():
    raw = DOCS / "controls/b06.jsonl"
    require(raw_digest(raw) == B06, "Raw B06 control SHA-256 changed")
    audit = json.loads((DOCS / "controls/b06-audit.json").read_text())
    require(audit["passed"] is True and audit["trials_sha256"] == B06 and not audit["differences"],
            "B06 offline audit no longer passes")
    trials = [json.loads(line) for line in raw.read_text().splitlines()]
    require([trial["request"]["check_stall"] for trial in trials] == [False, True],
            "Expected both B06 guarded and unguarded controls")
    require(len(audit["trials"]) == 2, "B06 audit must contain both trials")
    for trial, checked in zip(trials, audit["trials"], strict=True):
        result = trial["record"]
        calls = result["runtime"]["solver_calls"]
        require(trial["tool"] == "screen_candidate_cg" and result["revision"] == "b06"
                and result["run_id"] == checked["run_id"] and trial["work_complete"] is True
                and not trial["acceptance_errors"] and not checked["differences"],
                "B06 trial type, provenance, completion or acceptance changed")
        require(trial["avl_attempts"] == checked["avl_attempts"]
                == calls.get("avl_session", 0) + calls.get("avl_fresh", 0) == 17
                and trial["extra_avl_calls"] == 0, "Expected exactly 17 attempts in each B06 trial")
        require(result["provenance"]["avl_executable_sha256"] == STOCK_AVL, "B06 solver binding changed")
        require([station["grid_index"] for station in result["grid"]] == list(range(17))
                and all(station["work"] == "completed" and station["raw_outcome"] == "blocked"
                        for station in result["grid"]), "Expected 17 B06 blocked observations per trial")


def verify_installation():
    path = DOCS / "trim/cruise-level-strips.csv"
    with path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    require([int(row["strip_index"]) for row in rows] == list(range(1, 191)),
            "Expected 190 uniquely ordered B19 installed strips")
    require(all(isfinite(value) and value > 0 for row in rows
                for value in (float(row["area_m2"]), float(row["reynolds"]), float(row["y_m"]))),
            "Installed strip is missing positive finite span, area or Reynolds number")
    for field in ("main", "tip_blend_or_fin", "elevon_hinge_present"):
        require({row[field] for row in rows} == {"0", "1"}, f"Missing installed coverage for {field}")
    install = json.loads((DOCS / "trim/cruise-level-installation.json").read_text())
    require(install["archive_sha256"] == B19 and "open" in str(install["w9"]).lower(),
            "Installed strip manifest changed the B19 binding or W9 status")


def verify_runtime_controls():
    runtime = DOCS / "runtime"

    def read(name):
        return json.loads((runtime / f"{name}.json").read_text(encoding="utf-8"))

    screen = read("development-public")
    require(screen["suite"]["avl_sha256"] == STOCK_AVL and len(screen["trials"]) == 4,
            "Public runtime suite lost its stock binding or repeat count")
    with tarfile.open(runtime / "development-public-and-pilot-raw.tar.gz") as raw:
        for trial in screen["trials"]:
            require(trial["grid"]["completed"] == trial["grid"]["planned"] == 9 and not trial["parity_changes"],
                    f"Public B19 evidence is incomplete in trial {trial['trial']}")
            member = f"fw-study-2-runtime-public/evidence/trial-{trial['trial']}.json"
            with raw.extractfile(member) as stream:
                require(file_digest(stream, "sha256").hexdigest() == trial["raw_sha256"],
                        f"Public B19 audit binding changed for {member}")

    progressive = read("development-progressive")
    require(progressive["suite"]["avl_sha256"] == STOCK_AVL and
            progressive["suite"]["cpu_affinity"] == screen["suite"]["cpu_affinity"] and
            progressive["suite"]["request"] == screen["suite"]["request"] and len(progressive["trials"]) == 4,
            "Progressive runtime suite differs from its frozen public comparison")
    with tarfile.open(runtime / "development-progressive-raw.tar.gz") as raw:
        for trial in progressive["trials"]:
            require(trial["grid"]["completed"] == trial["grid"]["planned"] == 9 and not trial["parity_changes"] and
                    trial["final_guard"]["state"] == "valid" and trial["first_public_useful_s"] < 60.,
                    f"Progressive B19 evidence differs in trial {trial['trial']}")
            member = f"fw-study-2-runtime-progressive-matched/evidence/trial-{trial['trial']}.json"
            with raw.extractfile(member) as stream:
                require(file_digest(stream, "sha256").hexdigest() == trial["raw_sha256"],
                        f"Progressive B19 audit binding changed for {member}")

    control = read("development-direct")
    require(control["suite"]["tool"] == "investigate" and len(control["trials"]) == 1 and
            control["suite"]["cpu_affinity"] == screen["suite"]["cpu_affinity"],
            "Scoped direct control lost its interface, affinity or sample count")
    direct, = control["trials"]
    require(direct["grid"]["completed"] == 9 and not direct["parity_changes"] and
            direct["direct_current_work"] == {key: True for key in (
                "parent_matches", "guard_from_this_request", "new_native_evaluations", "current_case_results"
            )}, "Scoped direct control lacks fresh matched evidence")
    with tarfile.open(runtime / "development-direct-raw.tar.gz") as raw:
        with raw.extractfile("fw-study-2-runtime-direct-common/trial-1.json") as stream:
            require(file_digest(stream, "sha256").hexdigest() == direct["raw_sha256"],
                    "Scoped direct control lost its raw digest binding")

    replays = read("hardware-recovery")
    require(replays["real_geometry_change"] is True, "AVL recovery case lost the same-size geometry change")
    require(all(row["process_status"] == 0 and not row["changes"] for row in replays["replays"].values()),
            "AVL recovery readouts contain an unhandled difference")
    require(replays["replays"]["gpu-aba"]["matrix_generations"] == [2, 4, 6],
            "GPU same-size geometry replay is missing a matrix refresh")
    with tarfile.open(runtime / "hardware-raw.tar.gz") as raw:
        for name, folder, outputs in (
            ("hardware-failed-polar", "fw-study-2-runtime-hardware-2", 0),
            ("hardware-nine-polars", "fw-study-2-runtime-hardware-recovered", 54),
            ("hardware-fifteen-polars", "fw-study-2-runtime-hardware-extended", 90),
        ):
            suite = read(name)
            require(len(suite["trials"]) == 8, f"{name} lost its alternating request roster")
            for trial in suite["trials"]:
                require(trial["polar_convergence"].get("ok", 0) == outputs and
                        trial["avl_attempts"] == 6 and trial["velocity_products"] == 26 and
                        not trial["parity_changes"] and bool(trial["issues"]) == (outputs == 0),
                        f"{name} has an unexpected workload or parity result in {trial['name']}")
                if trial["backend"] == "gpu":
                    require(trial["device_matrix_upload_bytes"] > 0 and trial["device_result_download_bytes"] > 0,
                            f"{name} is missing GPU transfer evidence")
            for local, digest_key in (("trials.jsonl", "trials_sha256"), ("memory.jsonl", "memory_sha256")):
                with raw.extractfile(f"{folder}/{local}") as stream:
                    require(file_digest(stream, "sha256").hexdigest() == suite[digest_key],
                            f"{name} audit binding changed for {local}")

    confirmed = read("hardware-fifteen-polars-confirmation")
    require(confirmed["suite"]["affinity"] == screen["suite"]["cpu_affinity"] and len(confirmed["trials"]) == 8,
            "Hardware confirmation lacks the required paired CPU affinity or repeats")
    require(all(trial["polar_convergence"].get("ok") == 90 and not trial["issues"] and not trial["parity_changes"]
                for trial in confirmed["trials"]), "Hardware confirmation has unmatched results")
    with tarfile.open(runtime / "hardware-confirmation-raw.tar.gz") as raw:
        with raw.extractfile("fw-study-2-runtime-hardware-confirmation/trials.jsonl") as stream:
            require(file_digest(stream, "sha256").hexdigest() == confirmed["trials_sha256"],
                    "Hardware confirmation lost its raw digest binding")


def package():
    inventory = {}
    for base in (DOCS, TOOLS):
        require(base.is_dir() and not base.is_symlink(), f"Missing or unsafe evidence tree {base}")
        for file in sorted(base.rglob("*")):
            relative = file.relative_to(base)
            if (file == INVENTORY or file.name in IGNORE_FILES or any(name in IGNORE_DIRS for name in relative.parts)
                    or file.suffix in {".pyc", ".pyo"}):
                continue
            require(not file.is_symlink() and file.resolve().is_relative_to(base.resolve()),
                    f"Unsafe Study 2 evidence path {relative}")
            if file.is_file():
                inventory[file.relative_to(ROOT).as_posix()] = digest(file)
            else:
                require(file.is_dir(), f"Unexpected evidence file type for {relative}")
    return inventory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Update the Study 2 inventory after verifying inputs")
    args = parser.parse_args()
    try:
        verify_parent_pins()
        verify_b06()
        verify_installation()
        verify_runtime_controls()
        actual = package()
        if args.write:
            require(not INVENTORY.is_symlink(), "Refusing to write through an inventory symlink")
            with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=DOCS, delete=False) as stream:
                tmp = Path(stream.name)
                stream.writelines(f"{actual[path]}  {path}\n" for path in sorted(actual))
            tmp.replace(INVENTORY)
        expected = entries(INVENTORY)
        missing = sorted(expected.keys() - actual.keys())
        extra = sorted(actual.keys() - expected.keys())
        changed = sorted(path for path in actual.keys() & expected.keys() if actual[path] != expected[path])
        require(not (missing or extra or changed), f"Evidence differs. Missing {missing}. Extra {extra}. Changed {changed}.")
        print(f"Verified {len(expected)} Study 2 files, 889 parent hashes, both B06 trials and 190 installed B19 strips.")
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
