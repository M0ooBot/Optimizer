"""Replay the sealed B19 warm 1 D file publication, without starting the service."""

from argparse import ArgumentParser
from contextlib import contextmanager
from errno import errorcode
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns


ATTEMPT = "b19-warm-1-d"
EVIDENCE = Path(__file__).resolve().parent.parent / "timing" / "b19"
AUDIT_SHA = "159ef1981e7ae5e9aa2c26c9789ca75b88a75fe20183199ea77b0701d38bd2ce"
ATTRIBUTION_SHA = "e5a9e39983c8e0f9341d0d0eb5bac2e4aa22dd782bb4f9993d8c215242125c56"
WINDOWS_D = Path("/mnt/d")
MIN_FREE = 2 * 1024**3
SCRATCH_MARKER = ".fw-m9-public-storage-replay"
SCRATCH_CONTENT = b"fw-m9-public-storage-replay-v1\n"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def bound_json(path, expected):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == expected, "Published evidence digest differs")
    return json.loads(raw)


def seal():
    report = bound_json(EVIDENCE / "report.json", AUDIT_SHA)
    attribution = bound_json(EVIDENCE / "attribution.json", ATTRIBUTION_SHA)
    row, = (item for item in report["attempts"] if item["id"] == ATTEMPT)
    historic, = (item for item in attribution["attempts"] if item["id"] == ATTEMPT)
    saved = row["saved"]
    timing = historic["timeline"]
    require(row["status"] == historic["status"] == "completed" and row["arm"] == "d"
            and row["round"] == "warm-1" and report["workload"] == "b19"
            and historic["saved"]["exact_original_inventory_sha256"] == saved["original_inventory_sha256"]
            and timing["client_commit_event_receipt_s"] == row["client"]["commit_event_s"]
            and timing["client_structured_response_s"] == row["client"]["response_s"],
            "Published attempt binding differs")
    return {
        "audit_sha256": AUDIT_SHA,
        "attribution_sha256": ATTRIBUTION_SHA,
        "original_candidate_revision": report["candidate"],
        "original_service_source_revision": report["source"],
        "original_service_wheel_sha256": report["service_wheel_sha256"],
        "original_attempt_sha256": row["original_attempt_sha256"],
        "original_inventory_sha256": saved["original_inventory_sha256"],
        "original_file_count": saved["original_file_count"],
        "saved_result_sha256": saved["saved_result_sha256"],
        "scheduler_sha256": saved["scheduler_sha256"],
        "historic": {
            "clock": "original sealed service and MCP client elapsed clocks",
            "client_last_case_accounted_s": timing["client_last_case_accounted_s"],
            "client_last_accounted_to_commit_s": timing["client_last_accounted_to_commit_s"],
            "server_evidence_staging_s": historic["saved"]["server_saved_evidence_staging_duration_s"],
            "server_commit_event_s": timing["server_commit_event_s"],
            "client_commit_event_receipt_s": timing["client_commit_event_receipt_s"],
            "client_structured_response_s": timing["client_structured_response_s"],
            "client_commit_to_structured_response_s": timing["client_commit_to_structured_response_s"],
        },
    }


def real_dir(path):
    path = path.absolute()
    require(path.resolve(strict=True) == path and path.is_dir(), "Missing or linked input directory")
    return path


def filesystem(path):
    data = subprocess.check_output(
        ["findmnt", "--json", "--target", str(path), "--output", "FSTYPE"],
        stderr=subprocess.DEVNULL,
    )
    entry, = json.loads(data)["filesystems"]
    return entry["fstype"]


def require_exfat(path):
    require(sys.platform == "linux" and "microsoft" in os.uname().release.lower()
            and WINDOWS_D in path.parents and filesystem(path) == "9p",
            "Publication requires the registered WSL D: 9p mount")
    filesystem_name = subprocess.check_output(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
         "(Get-Volume -DriveLetter D -ErrorAction Stop).FileSystem"],
        stderr=subprocess.DEVNULL, timeout=15,
    ).strip()
    require(filesystem_name.lower() == b"exfat", "D: does not report exFAT")


def require_scratch(root):
    marker = root / SCRATCH_MARKER
    info = marker.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_size == len(SCRATCH_CONTENT)
            and marker.read_bytes() == SCRATCH_CONTENT, "Invalid dedicated replay scratch marker")


def scan(root):
    """Collect relative paths and storage counts without following links."""
    files, directories = {}, set()
    pending = [(Path(), root.lstat())]
    allocated = 0
    while pending:
        name, info = pending.pop()
        blocks = getattr(info, "st_blocks", None)
        allocated = None if blocks is None or allocated is None else allocated + 512 * blocks
        if stat.S_ISDIR(info.st_mode):
            directories.add(name)
            pending.extend((entry.relative_to(root), entry.lstat()) for entry in (root / name).iterdir())
        else:
            require(stat.S_ISREG(info.st_mode), "Linked or nonregular publication entry")
            files[name] = info.st_size
    implied = {folder for name in files for folder in name.parents}
    require(directories == implied, "Publication tree has an unexpected empty directory")
    return files, {"files": len(files), "logical_bytes": sum(files.values()),
                   "reported_allocated_tree_bytes": allocated}


def inventory_sha(digests):
    data = json.dumps(digests, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return sha256(data).hexdigest()


def verify(root, binding):
    files, counts = scan(root)
    require(len(files) == binding["original_file_count"], "Publication file count differs from the seal")
    digests = {}
    for name in files:
        with (root / name).open("rb") as stream:
            digests[name.as_posix()] = file_digest(stream, "sha256").hexdigest()
    require(digests.get("result.json") == binding["saved_result_sha256"]
            and digests.get("scheduler.json") == binding["scheduler_sha256"]
            and inventory_sha(digests) == binding["original_inventory_sha256"],
            "Publication inventory or saved index differs from the seal")
    return files, counts, digests


@contextmanager
def measure(row, field):
    start = perf_counter_ns()
    try:
        yield
    finally:
        row[field] = row.get(field, 0) + perf_counter_ns() - start


def record_layout(source, prepared, binding, files, digests):
    index = bound_json(prepared / "result.json", binding["saved_result_sha256"])
    run_id = index["run_id"]
    require(re.fullmatch(r"fw_routine-[a-f0-9]{32}", run_id) and source.name == run_id
            and source.parent.name == "runs" and source.parent.parent.name == index["design_folder"]
            and index["schema"] == "fw-routine-result-v1" and index["kind"] == "mission"
            and index["status"] == "completed"
            and index["scheduler_evidence"] == {"file": "scheduler.json", "sha256": binding["scheduler_sha256"]},
            "Publication identity or index binding differs")
    objects = {}
    for case in index["evidence_index"].values():
        for attempt in case["attempts"].values():
            for digest in attempt.get("intermediate_states", ()):
                objects[digest] = None
            if "state" in attempt:
                objects[attempt["state"]] = None
            for digest in attempt["native"].values():
                objects[digest] = None
        objects[case["case"]] = None
    flow = {}
    for phase, comparison in (index["flow5"] or {}).get("comparisons", {}).items():
        for name, digest in comparison.get("artifacts", {}).items():
            flow[f"flow5/{phase}/{name}"] = digest
    vsm = (index["vsm"] or {}).get("blob")
    if vsm:
        objects.pop(vsm, None)
        objects[vsm] = None
    object_paths = [f"objects/{digest}" for digest in objects]
    require(index["blob_index"] == dict(zip(objects, object_paths))
            and all(digests.get(name) == digest for digest, name in index["blob_index"].items())
            and all(digests.get(name) == digest for name, digest in flow.items()),
            "Saved objects or Flow5 files differ from their index")
    inputs = [name for name in files if name.parts[0] == "inputs" and len(name.parts) > 1]
    rest = list(map(Path, [*object_paths, *flow, "scheduler.json", "result.json"]))
    require(inputs and set(files) == set(inputs) | set(rest), "Saved file groups differ from the saver layout")
    return inputs, rest


def require_capacity(root, files):
    # The rounded estimate includes all file slack plus a reserve for directory overhead.
    block = os.statvfs(root).f_frsize
    estimate = sum(((size + block - 1) // block) * block for size in files.values())
    require(shutil.disk_usage(root).free >= MIN_FREE + estimate, "Insufficient space for payload and reserve")


def publish(prepared, target, files, inputs, rest, digests):
    """Use per-file writes, implicit close and sibling stage rename as the pinned saver does."""
    clock = {}
    transferred = {key: 0 for key in ("input_copy_bytes", "read_bytes", "hashed_bytes", "write_bytes")}
    start = perf_counter_ns()
    with TemporaryDirectory(prefix=".fw-stage-", dir=target.parent) as private:
        stage = Path(private) / "run"
        (stage / "objects").mkdir(parents=True)
        with measure(clock, "input_copy_read_write_close_ns"):
            shutil.copytree(prepared / "inputs", stage / "inputs")
        transferred["input_copy_bytes"] = sum(files[name] for name in inputs)
        for name in rest:
            with measure(clock, "payload_read_ns"):
                data = (prepared / name).read_bytes()
            transferred["read_bytes"] += len(data)
            if name.parts[0] in {"objects", "flow5"}:
                with measure(clock, "payload_hash_ns"):
                    require(sha256(data).hexdigest() == digests[name.as_posix()], "Prepared payload changed")
                transferred["hashed_bytes"] += len(data)
            with measure(clock, "payload_write_and_close_ns"):
                if name.parts[0] == "flow5":
                    (stage / name).parent.mkdir(parents=True, exist_ok=True)
                transferred["write_bytes"] += (stage / name).write_bytes(data)
            if name == Path("scheduler.json"):
                with measure(clock, "payload_hash_ns"):
                    require(sha256(data).hexdigest() == digests[name.as_posix()], "Prepared scheduler changed")
                transferred["hashed_bytes"] += len(data)
        with measure(clock, "atomic_rename_ns"):
            require(not target.exists() and not target.is_symlink(), "Replay destination already exists")
            stage.rename(target)
    return {"wall_ns": perf_counter_ns() - start, "phases_ns": clock, "bytes": transferred,
            "compression": "absent", "archive": "absent", "explicit_flush": "absent",
            "file_close": "included in writes", "fsync": "absent"}


def replay(source, prepare_root, scratch_root, binding, capacity=require_capacity):
    require(source.parent.name == "runs", "Original must be an official run directory")
    design = source.parent.parent
    require(all(root != design and design not in root.parents for root in (prepare_root, scratch_root)),
            "Replay roots must be outside the original owning design")
    require(not any(a == b or a in b.parents for a, b in (
        (source, prepare_root), (prepare_root, source), (source, scratch_root), (scratch_root, source),
        (prepare_root, scratch_root), (scratch_root, prepare_root))), "Replay roots overlap")
    fresh = scratch_root / f"replay-{ATTEMPT}"
    if fresh.exists() or fresh.is_symlink():
        raise FileExistsError("Replay subtree already exists")
    clock = {}
    with measure(clock, "source_scan_and_capacity_ns"):
        files, source_counts = scan(source)
        require(len(files) == binding["original_file_count"], "Publication file count differs from the seal")
        capacity(prepare_root, files)
        capacity(scratch_root, files)
    with TemporaryDirectory(prefix="fw-m9-prepared-", dir=prepare_root) as private:
        prepared = Path(private) / "publication"
        with measure(clock, "copy_to_linux_read_write_close_ns"):
            shutil.copytree(source, prepared, symlinks=True)
        with measure(clock, "verify_prepared_inventory_ns"):
            checked, prepared_counts, digests = verify(prepared, binding)
            require(checked == files, "Source byte counts changed during preparation")
            inputs, rest = record_layout(source, prepared, binding, files, digests)
        with measure(clock, "destination_setup_ns"):
            fresh.mkdir()
            target = fresh / design.name / "runs" / source.name
            target.parent.mkdir(parents=True)
        baseline = publish(prepared, target, files, inputs, rest, digests)
        reopen = reopen_report(target, binding)
    return {"preparation_phases_ns": clock, "source": source_counts, "prepared_linux": prepared_counts,
            "baseline": baseline, "reopen": reopen}


def reopen_report(root, binding):
    start = perf_counter_ns()
    files, counts, digests = verify(root, binding)
    record_layout(root, root, binding, files, digests)
    return {"status": "byte_inventory_verified", "wall_ns": perf_counter_ns() - start, **counts}


def flush_probe(root, scratch_root):
    """Probe fsync after replay verification, with no effect on the baseline interval."""
    files, _ = scan(root)
    directories = {parent for name in files for parent in (root / name).parents
                   if parent == root or root in parent.parents}
    # Make the run visible through its ancestry in the new replay subtree.
    directories.update(parent for parent in root.parents if parent == scratch_root or scratch_root in parent.parents)
    report = {}
    for kind, paths in (("files", (root / name for name in files)),
                        ("directories", sorted(directories, key=lambda path: -len(path.parts)))):
        errors, count = {}, 0
        start = perf_counter_ns()
        for path in paths:
            count += 1
            try:
                descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
                try:
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)
            except OSError as error:
                code = errorcode.get(error.errno, "UNKNOWN")
                errors[code] = errors.get(code, 0) + 1
        report[kind] = {"wall_ns": perf_counter_ns() - start, "attempts": count, "errors": errors,
                        "status": "errors_observed" if errors else "syscalls_succeeded"}
    return report


def main():
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--source", type=Path, help="original official sealed run directory")
    mode.add_argument("--verify", type=Path, help="replayed run to reopen in a new process")
    parser.add_argument("--prepare-root", type=Path)
    parser.add_argument("--scratch-root", type=Path, required=True)
    parser.add_argument("--fsync-probe", action="store_true", help="probe fsync after fresh-process verification")
    args = parser.parse_args()
    if args.source and (not args.prepare_root or args.fsync_probe):
        parser.error("source replay requires prepare-root and scratch-root")
    if args.verify and args.prepare_root:
        parser.error("verification does not accept a preparation root")
    try:
        binding = seal()
        scratch_root = real_dir(args.scratch_root)
        require_scratch(scratch_root)
        require_exfat(scratch_root)
        if args.source:
            source, prepare_root = map(real_dir, (args.source, args.prepare_root))
            require_exfat(source)
            require(filesystem(prepare_root) in {"ext4", "xfs", "btrfs"}, "Preparation requires Linux-native disk")
            result = replay(source, prepare_root, scratch_root, binding)
        else:
            root = real_dir(args.verify)
            require(len(root.parents) >= 4 and root.parents[2] == scratch_root / f"replay-{ATTEMPT}",
                    "Verification requires the new replay tree")
            require(filesystem(root) == "9p" and root.stat().st_dev == scratch_root.stat().st_dev,
                    "Replayed run is outside the scratch filesystem")
            result = {"fresh_process_reopen": reopen_report(root, binding)}
            if args.fsync_probe:
                result["separate_fsync_probe"] = flush_probe(root, scratch_root)
        print(json.dumps({
            "schema": "fw-m9-public-storage-replay-v1",
            "attempt": ATTEMPT,
            "scope": "offline storage only",
            "original_seal": binding,
            "mount": "wsl-d-9p-exfat",
            "runtime": {"python": ".".join(map(str, sys.version_info[:3])), "linux_kernel": os.uname().release},
            "qualification": "none",
            "client_receipt": {"real": "historical seal only", "simulated": "none", "replay": "absent"},
            "cache": "uncontrolled; inputs prepared and verified before writing",
            **result,
        }, sort_keys=True))
        return 0
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as error:
        message = str(error) if type(error) is ValueError else type(error).__name__
        print(f"Storage replay failed: {message}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Storage replay interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
