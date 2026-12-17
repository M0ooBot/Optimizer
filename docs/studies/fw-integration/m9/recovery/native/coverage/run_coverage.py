"""Prepare or supervise only the independently reviewed 36 added historical AVL pairs."""

import argparse
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import sys


sys.path.insert(0, str(Path(__file__).resolve().parent))
import coverage_data as data  # noqa: E402
import run as native  # noqa: E402
from operate import DISK_FLOOR, MIB, available_memory, mount, repository_common, verify_holder  # noqa: E402


require = data.require
codec = data.original
REPORT = "fw-m9-historical-native-coverage-replay-v1"


def verify_authority(args):
    common = args.common.resolve(strict=True)
    bound = json.loads(args.holder.read_bytes())
    require(common == repository_common() and bound.get("owner") == data.OWNER,
            "Use the shared repository reservation and the registered coverage owner")
    verify_holder(common, bound)
    data.verified_disposition(args.disposition, args.git)
    verify_holder(common, bound)
    return common, bound


def writable_root(target):
    require(target.is_absolute() and target.resolve() == target and not target.is_relative_to(data.M9.parents[3])
            and mount(target.parent)[1] == "ext4", "Use a fresh private ext4 target outside the checkout")


def backing_volume(path):
    path = path.resolve(strict=True)
    require(mount(path) == ["C:\\", "9p"], "Expected the actual Windows VHDX backing volume")
    return path


def prepare(args, common, bound):
    writable_root(args.output)
    backing = backing_volume(args.backing_root)
    require(all(shutil.disk_usage(root).free >= DISK_FLOOR + 2048 * MIB for root in (args.output.parent, backing)),
            "Not enough guest and backing storage for preparation plus the reserve")
    sources = {wing: getattr(args, wing).resolve(strict=True) for wing in data.WINGS}
    wires = {wing: getattr(args, f"{wing}_wire").resolve(strict=True) for wing in data.WINGS}
    require(not any(args.output.is_relative_to(source.parent.parent) for source in sources.values()),
            "Reference output must be outside the historical designs")
    print(json.dumps(data.prepare(sources, wires, args.output, args.disposition, lambda: verify_holder(common, bound)),
                     sort_keys=True, allow_nan=False))


def admitted_environment(args, selected):
    writable_root(args.output)
    backing = backing_volume(args.backing_root)
    ref = args.reference.resolve(strict=True)
    require(mount(ref)[1] == "ext4" and not args.output.is_relative_to(ref) and not ref.is_relative_to(args.output),
            "Use disjoint Linux reference and output trees")
    files = [ref / row["tag"] / name for row in selected for name in row["files"]]
    sizes = [path.stat() for path in files]
    estimate = max(sum(row.st_size for row in sizes), sum(row.st_blocks for row in sizes) * 512)
    require(all(shutil.disk_usage(root).free >= DISK_FLOOR + 3 * estimate for root in (args.output.parent, backing))
            and os.statvfs(args.output.parent).f_favail > 3 * len(files),
            "Not enough guest/backing bytes or ext4 inodes for retained outputs and reserve")
    require(native.CPU in os.sched_getaffinity(0) and available_memory() >= native.MEMORY * MIB,
            "Insufficient CPU affinity or available memory for the registered replay")
    os.sched_setaffinity(0, {native.CPU})
    resource.setrlimit(resource.RLIMIT_AS, (native.MEMORY * MIB, native.MEMORY * MIB))


def replay(args, common, bound, live_observer):
    def check():
        require(not native.STOP, "Coverage replay interrupted")
        live_observer()
        verify_holder(common, bound)

    check()
    reference = args.reference.resolve(strict=True)
    selected = data.reviewed_manifest(reference, args.manifest_sha256, args.disposition)
    binaries = {"d": args.stock.resolve(strict=True), "ad": args.private.resolve(strict=True)}
    pins, libraries = native.verify_binaries(binaries, args.rebuild_report)
    accepted = data.read_screen()
    require(pins == accepted["executables"]
            and {name.rsplit("/", 1)[-1]: sha for name, sha in libraries.items()} == accepted["runtime_libraries"],
            "The actual binary and library bindings differ from the accepted 20 pairs")
    admitted_environment(args, selected)
    check()
    args.output.mkdir(mode=0o700)
    report = dict(schema=REPORT, status="incomplete", manifest_sha256=args.manifest_sha256, pairs=[],
                  eligible_service_timing=False, executables=pins, runtime_libraries=accepted["runtime_libraries"],
                  historical_denominator=511, previously_accepted=20, proposed_additions=36, omitted=455)
    try:
        for index, row in enumerate(selected):
            case_dir = args.output / row["tag"]
            case_dir.mkdir()
            order = ("d", "ad") if index % 2 == 0 else ("ad", "d")
            measures = {arm: native.invoke(case_dir / arm, reference / row["tag"], row, binaries[arm], pins[arm], check)
                        for arm in order}
            native.compare_pair(measures["d"], measures["ad"])
            exact = {field: measures["d"][field] for field in ("full_log_sha256", "done_sha256", "exit", "operating_points")}
            report["pairs"].append({field: row[field] for field in ("wing", "case", "ordinal", "sequence", "attempt", "raw_only")}
                                    | dict(order=order, exact=exact,
                                           peak_rss_kib={arm: value["peak_rss_kib"] for arm, value in measures.items()}))
        check()
        require(native.verify_binaries(binaries, args.rebuild_report) == (pins, libraries), "Native executable or loader binding changed")
        require(len(report["pairs"]) == 36, "Added comparison denominator is incomplete")
        report["status"] = "exact_native_match"
    finally:
        codec.write_new(args.output / "report.json", codec.encode(report))
    return 0


def supervise(args, argv, common, bound):
    require(args.samples.resolve() == args.samples and args.disk_tmp.resolve(strict=True) == args.disk_tmp
            and mount(args.samples.parent)[1] == "ext4" and mount(args.disk_tmp)[1] == "ext4"
            and not args.samples.is_relative_to(data.M9.parents[3]) and not args.samples.is_relative_to(args.output),
            "Use fresh private ext4 observer output and temporary storage")
    native.supervise(args, Path(__file__).resolve(), argv, "--coverage-gate-fd")
    verify_holder(common, bound)
    write_observer_close(args)


def write_observer_close(args):
    record = dict(status="tracked_processes_absent", report_sha256=native.hash_path(args.output / "report.json"),
                  samples_sha256=native.hash_path(args.samples), observer_cpu=args.observer_cpu)
    codec.write_new(args.output / "observer.json", codec.encode(record))
    print(json.dumps(record, sort_keys=True))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    prep = modes.add_parser("prepare")
    run = modes.add_parser("replay")
    review = modes.add_parser("review")
    review.add_argument("--reference", type=Path, required=True)
    review.add_argument("--manifest-sha256", required=True)
    review.add_argument("--full-roster", action="store_true", help="include all 511 path-free attempt bindings")
    for mode in (prep, run):
        for field in ("output", "common", "holder", "backing-root"):
            mode.add_argument(f"--{field}", type=Path, required=True)
        mode.add_argument("--disposition", required=True)
        mode.add_argument("--git", default="git")
    for field in ("b19", "b06", "b19-wire", "b06-wire"):
        prep.add_argument(f"--{field}", type=Path, required=True)
    for field in ("reference", "stock", "private", "rebuild-report", "samples", "disk-tmp"):
        run.add_argument(f"--{field}", type=Path, required=True)
    run.add_argument("--manifest-sha256", required=True)
    run.add_argument("--observer-cpu", type=int, required=True)
    run.add_argument("--coverage-gate-fd", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.mode == "review":
        print(json.dumps(data.review_projection(args.reference.resolve(strict=True), args.manifest_sha256, data.DISPOSITION,
                                                args.full_roster),
                         sort_keys=True, allow_nan=False))
        return 0
    common, bound = verify_authority(args)
    if args.mode == "prepare":
        return prepare(args, common, bound)
    if args.coverage_gate_fd is not None:
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, native.stopped)
        with native.launch_gate(args.coverage_gate_fd) as live_observer:
            return replay(args, common, bound, live_observer)
    return supervise(args, argv, common, bound)


if __name__ == "__main__":
    raise SystemExit(main())
