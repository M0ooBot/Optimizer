"""Study-only consolidated transfers of the sealed B19 warm 1 D loose publication."""

from argparse import ArgumentParser
from contextlib import contextmanager, nullcontext
import ctypes
import errno
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory, mkdtemp
from time import perf_counter_ns
from typing import NamedTuple
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay_storage as baseline
import variants_winmove as winmove


METHODS = ("archive", "chunked", "dedup", "incremental")
BUFFER = 1024**2
CHUNK_BYTES = 64 * 1024**2
CHUNK_MEMBERS = 512
SIGNALS = {signal.SIGINT, signal.SIGTERM}
UNSUPPORTED = {errno.EINVAL, errno.ENOSYS, errno.ENOTSUP, errno.EOPNOTSUPP}
require = baseline.require
measure = baseline.measure


class Cancelled(Exception):
    """A cancellation observed before publication."""


class Piece(NamedTuple):
    name: Path
    offset: int
    size: int


def destination_name(method):
    return f"variant-{baseline.ATTEMPT}-{method}"


def check_cancel(stopped):
    if stopped():
        raise Cancelled


def copy_payload(reader, writer, stopped, limit):
    count = 0
    while count < limit:
        check_cancel(stopped)
        data = reader.read(min(BUFFER, limit - count))
        if not data:
            break
        if writer.write(data) != len(data):
            raise OSError(errno.EIO, "Short write")
        count += len(data)
    require(count == limit, "Short payload")
    return count


def copy_file(source, target, stopped, length):
    target.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as reader, target.open("xb") as writer:
        count = copy_payload(reader, writer, stopped, length)
        require(not reader.read(1), "Payload grew during copy")
        return count


def groups(files, method, chunk_bytes):
    batch, size = [], 0
    for name, length in sorted(files.items()):
        for offset in range(0, max(1, length), chunk_bytes):
            piece = Piece(name, offset, min(length - offset, chunk_bytes))
            if method == "chunked" and batch and (size + piece.size > chunk_bytes or len(batch) == CHUNK_MEMBERS):
                yield batch
                batch, size = [], 0
            batch.append(piece)
            size += piece.size
    if batch:
        yield batch


def encode(source, path, pieces, compressed, stopped):
    with path.open("xb") as raw, (
            gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=1, mtime=0)
            if compressed else nullcontext(raw)) as output:
        with tarfile.open(fileobj=output, mode="w|", copybufsize=BUFFER) as archive:
            for number, piece in enumerate(pieces):
                check_cancel(stopped)
                member = tarfile.TarInfo(str(number))
                member.size = piece.size
                with (source / piece.name).open("rb") as reader:
                    reader.seek(piece.offset)
                    archive.addfile(member, reader)
    return path.stat().st_size


def restore(path, stage, pieces, compressed, stopped):
    with path.open("rb") as raw, (
            gzip.GzipFile(mode="rb", fileobj=raw) if compressed else nullcontext(raw)) as source:
        with tarfile.open(fileobj=source, mode="r|", bufsize=BUFFER) as archive:
            for number, piece in enumerate(pieces):
                check_cancel(stopped)
                member = archive.next()
                require(member is not None and member.isfile() and member.name == str(number)
                        and member.size == piece.size, "Transfer members differ from the restore plan")
                target = stage / piece.name
                target.parent.mkdir(parents=True, exist_ok=True)
                require(not piece.offset or target.stat().st_size == piece.offset, "Piece offset differs")
                with archive.extractfile(member) as reader, target.open("ab" if piece.offset else "xb") as writer:
                    copy_payload(reader, writer, stopped, piece.size)
            require(archive.next() is None, "Transfer contains an unexpected member")
            # Drain the decoder to validate its footer. Never extract member-supplied paths.
            while source.read(BUFFER):
                check_cancel(stopped)


def transfer_digest(path, stopped):
    digest = sha256()
    with path.open("rb") as reader:
        while data := reader.read(BUFFER):
            check_cancel(stopped)
            digest.update(data)
    return digest.digest()


def transfer(prepared, local, remote, stage, files, digests, method, clock, stopped, chunk_bytes):
    if method == "incremental":
        with measure(clock, "transfer_write_close_ns"):
            transferred = sum(copy_file(prepared / name, stage / name, stopped, files[name]) for name in sorted(files))
        return {"transferred_bytes": transferred, "packages": 0, "compression": "absent"}

    compressed = method in {"archive", "chunked"}
    representative, duplicates = {}, {}
    for name in sorted(files):
        digest = digests[name.as_posix()]
        first = representative.setdefault(digest, name)
        if method == "dedup" and first != name:
            duplicates[name] = first
    packaged = {name: size for name, size in files.items() if name not in duplicates}
    total_packages = total_bytes = peak_package = 0
    for pieces in groups(packaged, method, chunk_bytes):
        encoded, incoming = local / "package", remote / "package"
        with measure(clock, "encode_read_compress_write_ns" if compressed else "encode_read_write_ns"):
            size = encode(prepared, encoded, pieces, compressed, stopped)
        with measure(clock, "transfer_write_close_ns"):
            copy_file(encoded, incoming, stopped, size)
        with measure(clock, "transfer_hash_ns"):
            require(transfer_digest(encoded, stopped) == transfer_digest(incoming, stopped),
                    "Consolidated transfer digest differs")
        with measure(clock, "restore_write_close_ns"):
            restore(incoming, stage, pieces, compressed, stopped)
        with measure(clock, "package_cleanup_ns"):
            encoded.unlink()
            incoming.unlink()
        total_packages += 1
        total_bytes += size
        peak_package = max(peak_package, size)
    if duplicates:
        with measure(clock, "restore_write_close_ns"):
            for name, first in duplicates.items():
                copy_file(stage / first, stage / name, stopped, files[name])
    return {"transferred_bytes": total_bytes, "packages": total_packages,
            "peak_package_bytes": peak_package, "compression": "gzip-1" if compressed else "absent",
            "duplicate_files": len(duplicates), "duplicate_logical_bytes": sum(files[name] for name in duplicates)}


def capacity_limit(root, files, package_bytes):
    # Account for overlap of one transfer package with the fully populated loose tree.
    baseline.require_capacity(root, files | {Path(".variant-package"): package_bytes})


def package_bound(files, method, chunk_bytes):
    if method == "incremental":
        return 0
    largest = 0
    for batch in groups(files, method, chunk_bytes):
        tar_bytes = 10240 + sum(512 + ((piece.size + 511) // 512) * 512 for piece in batch)
        largest = max(largest, tar_bytes)
    return 2 * largest + 64 * 1024 if method in {"archive", "chunked"} else largest


def sync_paths(paths, stopped):
    errors, attempts = {}, 0
    start = perf_counter_ns()
    for path in paths:
        check_cancel(stopped)
        attempts += 1
        try:
            descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        except OSError as error:
            code = errno.errorcode.get(error.errno, "UNKNOWN")
            errors[code] = errors.get(code, 0) + 1
    unsupported = {errno.errorcode[code] for code in UNSUPPORTED}
    status = "syscalls_succeeded"
    if errors:
        status = "unsupported" if errors.keys() <= unsupported else "failed"
    return {"status": status, "attempts": attempts, "errors": errors, "wall_ns": perf_counter_ns() - start}


def sync_stage(stage, files, stopped):
    folders = {parent for name in files for parent in (stage / name).parents
               if parent == stage or stage in parent.parents}
    return {"files": sync_paths((stage / name for name in files), stopped),
            "directories": sync_paths(sorted(folders, key=lambda path: -len(path.parts)), stopped)}


def rename_noreplace(stage, target):
    libc = ctypes.CDLL(None, use_errno=True)
    rename = getattr(libc, "renameat2", None)
    if rename is None:
        raise OSError(errno.ENOSYS, "No atomic no-clobber rename")
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(stage), -100, os.fsencode(target), 1):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def commit(stage, target, stopped, move=None):
    previous = signal.pthread_sigmask(signal.SIG_BLOCK, SIGNALS)
    try:
        check_cancel(stopped)
        if signal.sigpending() & SIGNALS:
            raise Cancelled
        return (move or rename_noreplace)(stage, target)
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, previous)


@contextmanager
def publication_stage(parent):
    root = Path(mkdtemp(prefix=".fw-stage-", dir=parent))
    retain = False
    try:
        yield root
    except winmove.MoveAmbiguous:
        retain = True
        raise
    finally:
        if not retain:
            remove_owned(root, parent)


def remove_owned(root, parent):
    require(root.parent == parent and parent.resolve(strict=True) == parent and root.resolve(strict=True) == root
            and root.stat().st_dev == parent.stat().st_dev, "Unexpected owned scratch path at cleanup")
    shutil.rmtree(root)


def check_roots(source, prepare_root, scratch_root):
    require(source.parent.name == "runs", "Original must be an official run directory")
    design = source.parent.parent
    for root in (prepare_root, scratch_root):
        require(root != design and design not in root.parents and root not in design.parents,
                "Trial roots must be separate from the original owning design")
    require(prepare_root != scratch_root and prepare_root not in scratch_root.parents
            and scratch_root not in prepare_root.parents, "Trial roots overlap")
    return design


def prepare_block(source, old_scratch, prepare, scratch, backing, binding, stopped):
    baseline.require_scratch(old_scratch)
    require(source.parents[2] == old_scratch / f"replay-{baseline.ATTEMPT}"
            and old_scratch != scratch and old_scratch not in scratch.parents and scratch not in old_scratch.parents,
            "C-STORAGE-02 requires the prior verified replay and disjoint new scratch")
    check_roots(source, prepare, scratch)
    files, counts = baseline.scan(source)
    require(len(files) == binding["original_file_count"] and counts["reported_allocated_tree_bytes"] is not None,
            "The prior publication inventory or allocation is unavailable")
    peak = max(package_bound(files, mode, CHUNK_BYTES) for mode in METHODS)
    scratch_minimum = baseline.MIN_FREE + len(METHODS) * counts["reported_allocated_tree_bytes"] + peak
    require(shutil.disk_usage(scratch).free >= scratch_minimum, "Destination cannot retain all four arms")
    for root in (prepare, backing):
        capacity_limit(root, files, peak)
    prepared = prepare / "block-input" / source.parent.parent.name / "runs" / source.name
    for name in files:
        copy_file(source / name, prepared / name, stopped, files[name])
    sizes, prepared_counts, digests = baseline.verify(prepared, binding)
    require(sizes == files, "Prepared input length differs from prior publication")
    baseline.record_layout(prepared, prepared, binding, sizes, digests)
    for name in sizes:
        (prepared / name).chmod(0o444)
    folders = {parent for name in sizes for parent in name.parents}
    for name in sorted(folders, key=lambda path: -len(path.parts)):
        (prepared / name).chmod(0o555)
    return {"status": "prepared_verified", "source": counts, "prepared_linux": prepared_counts,
            "admission": {"destination_minimum_free_bytes": scratch_minimum,
                          "destination_block_logical_upper_bytes": len(METHODS) * counts["logical_bytes"] + peak,
                          "overlap_max_package_bytes": peak, "linux_and_backing_passed": True},
            "verify_clock": "independent pre-block setup"}


def gate_windows(root, stopped):
    """Check the exact finalizer on two one-byte stages in fresh owned scratch."""
    winmove.check_helper()
    require(root.name == "archive" and {path.name for path in root.iterdir()} == {baseline.SCRATCH_MARKER},
            "Finalizer gate requires the fresh archive scratch root")
    fresh = root / destination_name("archive")
    fresh.mkdir()
    target = fresh / "capability" / "runs" / ("fw_routine-" + "0" * 32)
    target.mkdir(parents=True)
    try:
        with publication_stage(target.parent) as remote:
            stage = remote / "run"
            stage.mkdir()
            (stage / "payload").write_bytes(b"x")
            pre = sync_stage(stage, {Path("payload"): 1}, stopped)
            require(all(row["status"] == "syscalls_succeeded" for row in pre.values()), "Stage fsync is unsupported")
            move = lambda source, destination: winmove.move(root, source, destination)
            try:
                commit(stage, target, stopped, move)
            except FileExistsError:
                require(list(target.iterdir()) == [] and (stage / "payload").read_bytes() == b"x",
                        "Occupied target was changed")
            else:
                raise ValueError("Occupied target was not refused")
            target.rmdir()
            receipt = commit(stage, target, stopped, move)
            require(not stage.exists() and list(target.iterdir()) == [target / "payload"]
                    and (target / "payload").read_bytes() == b"x", "Fresh target did not reopen")
            require(sync_paths((remote, target.parent, target.parent.parent, fresh, root), stopped)["status"]
                    == "syscalls_succeeded", "Destination-parent fsync is unsupported")
    except winmove.MoveAmbiguous:
        return {"status": "failed", "visibility": "ambiguous_unverified", "operator_reconciliation_required": True}
    baseline.require_scratch(root)
    remove_owned(fresh, root)
    return {"status": "finalizer_gate_passed", "occupied_preserved": True, "fresh_verified": True, "receipt": receipt}


def trial(source, prepare_root, scratch_root, binding, method, stopped=lambda: False,
          *, backing_root=None, capacity=capacity_limit, chunk_bytes=CHUNK_BYTES, prepared_input=False,
          move=None):
    require(method in METHODS and 0 < chunk_bytes <= CHUNK_BYTES, "Invalid transfer method or chunk bound")
    report = {
        "status": "failed", "visibility": "not_published", "reopen": None,
        "durability": {"pre_rename": None, "post_rename": None}, "fault": None, "phases_ns": {},
    }
    start = perf_counter_ns()
    clock = report["phases_ns"]
    phase = "preparation"
    target = None
    try:
        check_cancel(stopped)
        design = check_roots(source, prepare_root, scratch_root)
        fresh = scratch_root / destination_name(method)
        if fresh.exists() or fresh.is_symlink():
            raise FileExistsError(errno.EEXIST, "Occupied trial subtree")
        candidate = fresh / design.name / "runs" / source.name
        with measure(clock, "source_scan_and_capacity_ns"):
            files, report["source"] = baseline.scan(source)
            require(len(files) == binding["original_file_count"], "Source file count differs from the seal")
            entries = set(files) | {parent for name in files for parent in name.parents}
            require(len({name.as_posix().casefold() for name in entries}) == len(entries), "Case-colliding tree entries")
            peak = package_bound(files, method, chunk_bytes)
            tree = report["source"]["logical_bytes"]
            report["live_scratch_bound"] = {
                "storage_basis": "logical upper bound; no sampled peak or directory metadata",
                "linux_bytes_including_read_only_input": tree + peak,
                "destination_bytes_excluding_other_retained_arms": tree + peak,
                "active_combined_bytes_including_both_package_copies": 2 * (tree + peak),
                "one_package_logical_upper_bytes": peak,
            }
            roots = (prepare_root, scratch_root) if backing_root is None else (prepare_root, scratch_root, backing_root)
            for root in roots:
                capacity(root, files, peak)
        with TemporaryDirectory(prefix="fw-m9-variant-", dir=prepare_root) as private:
            local = Path(private)
            prepared = source if prepared_input else local / "payload"
            if prepared_input:
                require(not any((source / name).stat().st_mode & 0o222 for name in entries),
                        "Shared Linux input is not read-only")
            else:
                with measure(clock, "prepare_copy_read_write_ns"):
                    for name in files:
                        copy_file(source / name, prepared / name, stopped, files[name])
            with measure(clock, "prepare_inventory_verification_ns"):
                checked, report["prepared_linux"], digests = baseline.verify(prepared, binding)
                require(checked == files, "Source sizes changed during preparation")
                baseline.record_layout(source, prepared, binding, files, digests)
            phase = "transfer"
            fresh.mkdir()
            candidate.parent.mkdir(parents=True)
            target = candidate
            with publication_stage(target.parent) as remote:
                stage = remote / "run"
                report["transfer"] = transfer(prepared, local, remote, stage, files, digests,
                                              method, clock, stopped, chunk_bytes)
                phase = "stage_readback"
                with measure(clock, "stage_readback_ns"):
                    sizes, report["staged"], restored = baseline.verify(stage, binding)
                    require(sizes == files and restored == digests, "Restored tree differs from the pinned inventory")
                phase = "pre_rename_sync"
                with measure(clock, "pre_rename_sync_ns"):
                    synced = report["durability"]["pre_rename"] = sync_stage(stage, files, stopped)
                if any(row["status"] != "syscalls_succeeded" for row in synced.values()):
                    report["fault"] = {"phase": phase, "kind": "durability_unverified"}
                    return report
                phase = "atomic_rename"
                with measure(clock, "atomic_rename_ns"):
                    if move is None:
                        commit(stage, target, stopped)
                    else:
                        report["windows_rename"] = commit(stage, target, stopped, move)
                report["visibility"] = "renamed"
                report["visible_elapsed_ns"] = perf_counter_ns() - start

                phase = "post_rename_sync"
                with measure(clock, "post_rename_sync_ns"):
                    ancestry = [parent for parent in target.parents
                                if parent == scratch_root or scratch_root in parent.parents]
                    report["durability"]["post_rename"] = sync_paths((remote, *ancestry), lambda: False)
                phase = "published_readback"
                report["reopen"] = baseline.reopen_report(target, binding)
                if report["durability"]["post_rename"]["status"] == "syscalls_succeeded":
                    report["status"] = "verified_offline"
                else:
                    report["fault"] = {"phase": "post_rename_sync", "kind": "durability_unverified"}
                phase = "cleanup"
        report["cancel_requested_after_rename"] = stopped()
        return report
    except (Cancelled, KeyboardInterrupt, OSError, ValueError, EOFError, tarfile.TarError, zlib.error) as error:
        report["status"] = "failed"
        if isinstance(error, winmove.MoveAmbiguous):
            report["visibility"] = "ambiguous_unverified"
            report["operator_reconciliation_required"] = True
        elif target is not None and report["visibility"] == "not_published" and target.exists():
            # A hard interruption can occur after the rename but before its receipt was observed.
            report["visibility"] = "destination_present_unverified"
        code = getattr(error, "errno", None)
        kind = type(error).__name__
        if phase == "atomic_rename" and code in UNSUPPORTED:
            kind = "atomic_no_clobber_unsupported"
        report["fault"] = {"phase": phase, "kind": kind, "errno": errno.errorcode.get(code)}
        return report
    finally:
        report["wall_ns"] = perf_counter_ns() - start


def main():
    parser = ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--method", choices=METHODS)
    action.add_argument("--prepare-input", action="store_true")
    action.add_argument("--check-finalizer", action="store_true")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--source-scratch-root", type=Path)
    parser.add_argument("--prepare-root", type=Path)
    parser.add_argument("--scratch-root", required=True, type=Path)
    parser.add_argument("--backing-root", type=Path)
    args = parser.parse_args()
    stopped = False

    def request_cancel(_signum, _frame):
        nonlocal stopped
        stopped = True

    for sig in SIGNALS:
        signal.signal(sig, request_cancel)
    binding = None
    try:
        scratch = baseline.real_dir(args.scratch_root)
        baseline.require_scratch(scratch)
        baseline.require_exfat(scratch)
        if args.check_finalizer:
            result = gate_windows(scratch, lambda: stopped)
        else:
            winmove.check_helper()
            binding = baseline.seal()
            require(args.source is not None and args.prepare_root is not None and args.backing_root is not None,
                    "Source, work and backing volume must be explicit")
            source, prepare, backing = map(baseline.real_dir, (args.source, args.prepare_root, args.backing_root))
            require(backing == Path("/mnt/c") and baseline.filesystem(backing) == "9p",
                    "Expected the verified Windows C: backing volume")
            require(baseline.filesystem(prepare) == "ext4" and not any(prepare.iterdir()),
                    "Expected dedicated empty Linux work root")
            if args.prepare_input:
                require(args.source_scratch_root is not None, "Prior scratch root is required")
                result = prepare_block(source, baseline.real_dir(args.source_scratch_root), prepare, scratch,
                                       backing, binding, lambda: stopped)
            else:
                common = prepare.parent
                require(scratch.name == prepare.name == args.method and source.is_relative_to(common / "block-input")
                        and source.stat().st_dev == prepare.stat().st_dev,
                        "Method requires the verified Linux block input and its own work roots")
                result = trial(source, prepare, scratch, binding, args.method, lambda: stopped, backing_root=backing,
                               prepared_input=True, move=lambda stage, target: winmove.move(scratch, stage, target))
    except (Cancelled, OSError, ValueError, subprocess.SubprocessError) as error:
        result = {"status": "failed", "visibility": "not_published",
                  "fault": {"phase": "admission", "kind": type(error).__name__}}
    print(json.dumps({
        "schema": "fw-m9-public-storage-variants-v1", "attempt": baseline.ATTEMPT, "method": args.method,
        "scope": "offline storage only", "original_seal": binding, "mount": "wsl-d-9p-exfat",
        "runtime": {"python": ".".join(map(str, sys.version_info[:3])),
                    "linux_kernel": os.uname().release if hasattr(os, "uname") else None,
                    "zlib": zlib.ZLIB_RUNTIME_VERSION},
        "installed_client_readback": {"mcp": "pending", "plane_ui": "pending"},
        "replay_client_receipt": "absent", "qualification": "none",
        **result,
    }, sort_keys=True))
    return 0 if result["status"] in {"prepared_verified", "finalizer_gate_passed", "verified_offline"} else 1


if __name__ == "__main__":
    sys.exit(main())
