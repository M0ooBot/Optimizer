"""Price signed-stage storage from authenticated public direct evidence on Linux."""

import argparse
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
from subprocess import SubprocessError
import sys


PINS = {
    "b06": (
        "fw_routine-d6b177fec7bf4d29ae81308391a91271",
        "b8b399c575033b84f3e6b5588ddf0146a5a8b61570114fc14380e67350fac011",
        "021584e964a94fb4894b0918b7d352825eb60159c6070d71dff73ff7567ac552",
        "0cc24c4a122885c07a5ffc4e9c1c4145e2b3c5ae",
    ),
    "b19": (
        "fw_routine-0f04552c56704bebb3a7d23a98ee0b60",
        "f4b0f73341ead16216202f5462a14fe46698889817f77229e93375031ecbf53c",
        "54c154c16288e9915b44bed2d53b7d6aa7ba4b5c7cec7f0156e7cfe507ac0c9d",
        "a78b47fbd62a3b83396267892227eb41eb526409",
    ),
}
STOCK = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
B19_INPUT_ARCHIVE = "170576000436dcd8c06dc44837729d69726936da0dc85816e167ea2d6520e4e8"
B19_INPUT_MANIFEST = "f72f7528f79ed9d74cb8191b169170450d70f8268ae8df625877ba6116f1ff21"
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
CHORDWISE = 12


class CalibrationError(ValueError):
    """A failed stored-evidence binding."""


def require(test, reason):
    if not test:
        raise CalibrationError(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def bound_json(path, expected):
    raw = path.read_bytes()
    require(digest(raw) == expected, "Public manifest or saved index digest differs")
    return json.loads(raw)


def owned(root, name):
    rel = PurePosixPath(name)
    require(rel.parts and not rel.is_absolute() and ".." not in rel.parts and "\\" not in name
            and rel.as_posix() == name, "Invalid relative evidence name")
    path = root / rel
    require(path.resolve() == path and path.is_file(), "Calibration evidence is missing or symlinked")
    return path


def allocated(info, block):
    """Charge observed Linux allocation with a full-file block-rounding floor."""
    floor = ((info.st_size + block - 1) // block) * block if stat.S_ISREG(info.st_mode) else 0
    return max(info.st_blocks * 512, floor, block)


def filesystem_binding(root):
    """Describe the Linux allocation units used for a measured directory."""
    require(sys.platform == "linux", "Calibration requires Linux allocated-byte stat")
    info = root.stat()
    fragment_size = os.statvfs(root).f_frsize
    require(stat.S_ISDIR(info.st_mode) and fragment_size > 0, "Allocation filesystem binding is unavailable")
    return {"device": info.st_dev, "fragment_size_bytes": fragment_size}


def require_calibrated_filesystem(calibration, destination):
    """Recheck a reviewed calibration against the actual admission destination."""
    expected = calibration.get("filesystem", {})
    require(isinstance(expected, dict) and expected.keys() == {"device", "fragment_size_bytes"}
            and type(expected["device"]) is int and expected["device"] >= 0
            and type(expected["fragment_size_bytes"]) is int and expected["fragment_size_bytes"] > 0,
            "Calibration has no usable Linux filesystem binding")
    require(filesystem_binding(destination) == expected, "Signed-stage filesystem differs from its calibration")


def public_stage_roster(git, wing, commit):
    """Load the fixed fixture roster without taking names or digests from the measured sample."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[6] / "tools"))
    try:
        import fw_m7_workflow as public
    finally:
        sys.path.pop(0)
    if wing == "b06":
        require(public.B06_COMMIT == commit, "B06 source loader differs from the registered commit")
        return {path.as_posix(): digest(data) for path, data in public.b06_files(git)}
    raw = public.git_bytes(git, "show", f"{commit}:{public.B19_DIRECTORY}/manifest.json")
    require(digest(raw) == B19_INPUT_MANIFEST, "Frozen B19 input manifest digest differs")
    return json.loads(raw)["input_sha256"]


def authenticated_staged_files(wing, intake, expected_sources):
    require(intake["revision"] == wing and intake["source_commit"] == PINS[wing][3], "Wrong public input sample")
    require(expected_sources and intake["file_sha256"] == expected_sources,
            "Input intake differs from the independently authenticated public roster")
    if wing == "b19":
        require(intake["source_archive_sha256"] == B19_INPUT_ARCHIVE, "Wrong frozen B19 input archive")
        return {name.removeprefix("inputs/"): checksum for name, checksum in expected_sources.items()
                if name.startswith("inputs/")}
    return expected_sources


def input_allocation(root, names, block, device):
    directories = {root}
    total = 0
    for name, (checksum, length) in names.items():
        path = owned(root, name)
        info = path.stat()
        require(info.st_dev == device and (length is None or info.st_size == length),
                "Input file differs from its measured filesystem or archived length")
        if length is None:  # The staged sample has intake digests rather than archive sizes.
            with path.open("rb") as stream:
                require(file_digest(stream, "sha256").hexdigest() == checksum,
                        "Retained staged input does not match the public intake")
        total += allocated(info, block)
        directories.update(parent for parent in path.parents if parent.is_relative_to(root))
    for path in directories:
        info = path.stat()
        require(info.st_dev == device, "Input directory leaves the measured filesystem")
        total += allocated(info, block)
    return total


def confirm_mesh(raw):
    # AVL deck sections consist of a SURFACE keyword, name, then the Nchord line.
    lines = [line for source in raw.decode("utf-8").splitlines()
             if (line := source.partition("!")[0].partition("#")[0].strip())]
    chordwise = [int(lines[index + 2].split()[0]) for index, line in enumerate(lines) if line == "SURFACE"]
    require(chordwise and set(chordwise) == {CHORDWISE}, "Archived AVL deck is missing the registered 12-panel mesh")


def measure_attempts(cases, records, size_object, mesh, overhead):
    """Preserve independent dense and attempt maxima across signed and powered rows."""
    dense_max = 0
    signed_roles = {key for key, row in records.items() if row["phase"] == "roll"}
    require(len(signed_roles) == 48, "Expected 48 archived signed-roll roles")
    attempt_max = 0
    sample_counts = {group: {"state_bearing": 0, "raw_only": 0} for group in ("roll", "powered", "off")}
    for key, row in records.items():
        phase = row["phase"]
        if phase not in {"roll", "launch", "cruise", "fast"}:
            continue
        case = cases.get(key, {})
        raw_attempts = case.get("attempts", {})
        require(len(raw_attempts) == row["counts"].get("process_starts", 0),
                "Archived native starts differ from referenced attempt records")
        if case.get("case"):
            dense_max = max(dense_max, size_object(case["case"]))
        group = "roll" if phase == "roll" else "off" if row["mode"] == "off" else "powered"
        for attempt in raw_attempts.values():
            native = attempt["native"]
            require({"airplane.avl", "commands.txt", "cpoml.dat"} <= native.keys(),
                    "Missing AVL deck, command or native output in calibration attempt")
            mesh(native["airplane.avl"])
            states = set(attempt.get("intermediate_states", ()))
            if state := attempt.get("state"):
                states.add(state)
            sample_counts[group]["state_bearing" if states else "raw_only"] += 1
            # Deduplicate references inside this attempt only.
            objects = set(native.values()) | states
            attempt_max = max(attempt_max, sum(size_object(item) for item in objects))
    require(dense_max > 0 and all(sample_counts[group]["state_bearing"] for group in ("roll", "powered")),
            "State-bearing signed and powered samples are both required")
    return attempt_max, dense_max + overhead, sample_counts


def calibrate(args):
    wing = args.wing
    run_id, manifest_sha, result_sha, intake_commit = PINS[wing]
    tree = args.restored.absolute()
    stage = args.staged_inputs.absolute()
    reference = args.destination_parent.absolute()
    require(all(path.resolve() == path and path.is_dir() for path in (tree, stage, reference)),
            "Calibration roots must be existing plain directories")
    filesystem = filesystem_binding(reference)
    require(all(filesystem_binding(path) == filesystem for path in (tree, stage)),
            "Measure on the signed-stage filesystem")
    device, block = filesystem["device"], filesystem["fragment_size_bytes"]
    manifest = bound_json(args.manifest, manifest_sha)
    prefix = f"designs/flying-wing-1/runs/{run_id}/"
    entry = next(row for row in manifest["runs"] if row["run_id"] == run_id)
    require(manifest["schema"] == "fw-m7-public-archive-v1" and entry["revision"] == wing
            and entry["path"] + "/" == prefix and entry["result_sha256"] == result_sha,
            "Archive does not bind the approved same-wing direct run")
    files = {name[len(prefix):]: row for name, row in manifest["files"].items() if name.startswith(prefix)}
    route = tree / prefix

    def measured(name, expected):
        data = files[name]
        path = owned(route, name)
        info = path.stat()
        require(info.st_dev == device and data["sha256"] == expected and info.st_size == data["length"],
                "Restored artifact differs from its archive allocation binding")
        return path, allocated(info, block)

    result_file, result_bytes = measured("result.json", result_sha)
    saved = bound_json(result_file, result_sha)
    require(saved["schema"] == "fw-routine-result-v1" and saved["revision"] == wing and saved["run_id"] == run_id
            and saved["configuration"]["id"] == "stock-direct-v1" and saved["status"] == "completed"
            and saved["solver_deployment"]["avl"]["sha256"] == STOCK,
            "Saved index differs from the approved stock AVL result")
    clock = saved["scheduler_evidence"]["sha256"]
    _, trace_bytes = measured("scheduler.json", clock)

    object_bytes, meshes = {}, set()

    def object_path(key):
        require(DIGEST.fullmatch(key) and saved["blob_index"][key] == f"objects/{key}",
                "Artifact is outside its owning archived object index")
        return measured(f"objects/{key}", key)

    def size_object(key):
        if key not in object_bytes:
            _, object_bytes[key] = object_path(key)
        return object_bytes[key]

    def mesh(key):
        if key not in meshes:
            path, _ = object_path(key)
            raw = path.read_bytes()
            require(digest(raw) == key, "Archived AVL deck digest differs")
            confirm_mesh(raw)
            meshes.add(key)

    # Charge two whole archived result and scheduler equivalents to each case,
    # allowing multiple focused metadata copies plus working directory blocks.
    overhead = 2 * (result_bytes + trace_bytes) + 4 * block
    attempts, cases, sample_counts = measure_attempts(saved["evidence_index"], saved["mission_result"]["records"],
                                                     size_object, mesh, overhead)
    snapshot = saved["bindings"]["snapshot_hashes"]
    snapshot_files = {name: (checksum, files[f"inputs/{name}"]["length"]) for name, checksum in snapshot.items()}
    require(snapshot and all(files[f"inputs/{name}"]["sha256"] == checksum for name, checksum in snapshot.items()),
            "Archived input snapshot refers to changed or unowned bytes")
    snapshot_bytes = input_allocation(route / "inputs", snapshot_files, block, device)

    intake_path = owned(stage, "intake.json")
    raw_intake = intake_path.read_bytes()
    intake = json.loads(raw_intake)
    expected_sources = public_stage_roster(args.git, wing, intake_commit)
    staged_files = authenticated_staged_files(wing, intake, expected_sources)
    roster_sha = digest(json.dumps(expected_sources, sort_keys=True, separators=(",", ":")).encode())
    require(staged_files and all(staged_files.get(name) == checksum for name, checksum in snapshot.items()),
            "Retained staged sample does not cover the archived input snapshot")
    inventory = {name: (checksum, None) for name, checksum in staged_files.items()}
    require("intake.json" not in inventory, "Input intake indexes itself")
    inventory["intake.json"] = (digest(raw_intake), len(raw_intake))
    staged_entries = tuple(stage.rglob("*"))
    require(all(not item.is_symlink() and (item.is_dir() or item.is_file()) for item in staged_entries)
            and {item.relative_to(stage).as_posix() for item in staged_entries if item.is_file()} == inventory.keys(),
            "Retained staged sample differs from its input-only intake inventory")
    staged_bytes = input_allocation(stage, inventory, block, device)
    return dict(schema="fw-m7-signed-storage-calibration-v1", wing=wing, avl_sha256=STOCK, chordwise_panels=CHORDWISE,
                source_sha256=[manifest_sha, result_sha, clock, roster_sha, digest(raw_intake)], largest_attempt_bytes=attempts,
                largest_case_bytes=cases, input_bytes=max(snapshot_bytes, staged_bytes), filesystem=filesystem,
                sample_counts=sample_counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wing", choices=PINS)
    parser.add_argument("--manifest", type=Path, required=True, help="Approved original public M7 archive manifest")
    parser.add_argument("--restored", type=Path, required=True, help="Previously verified restore root")
    parser.add_argument("--staged-inputs", type=Path, required=True, help="Retained same-wing public inputs and intake.json")
    parser.add_argument("--destination-parent", type=Path, required=True, help="Existing Linux signed-stage output parent")
    parser.add_argument("--git", default="git", help="Git executable that can read the exact public input sources")
    try:
        result = calibrate(parser.parse_args())
    except CalibrationError as error:
        parser.exit(2, f"Signed storage calibration failed: {error}.\n")
    except (OSError, ValueError, TypeError, KeyError, StopIteration, IndexError, SubprocessError) as error:
        parser.exit(2, f"Signed storage calibration failed ({type(error).__name__}). Check source bindings.\n")
    print(json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False))


if __name__ == "__main__":
    main()
