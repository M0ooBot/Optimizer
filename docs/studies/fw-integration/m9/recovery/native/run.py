"""Compare sealed public stock direct decks with the tested private AVL binary."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import resource
import shutil
import signal
import subprocess
import sys
from time import monotonic, sleep

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capture import (BINDINGS, CASE, HASH, OWNERS, PRIVATE, RECOVERY, REQUIRED_OUTPUTS, SCHEMA, STOCK, bound_bytes, check_inputs, encode,
                     input_files, raw_hash, require, write_new)  # noqa: E402
from operate import (DISK_FLOOR, MIB, THREAD_SETTINGS, available_memory, group_exists, mount, process_stat, repository_common,
                     stop_group, verify_holder)  # noqa: E402
sys.path.insert(0, str(RECOVERY.parent / "transport"))
from launch_pilot import launch_gate, supervise  # noqa: E402


REPORT = "fw-m9-direct-native-equivalence-v1"
REBUILD = "e0eca184839a367ef8bb3c6cdf3c2ef05eb3a7542f8f4f1b3960c91eb88ed8e2"
AVL_VERSION = re.compile(rb"Athena Vortex Lattice\s+Program\s+Version\s+3\.52\b")
CPU = 0
MEMORY = 12288
STOP = False


def now():
    return datetime.now(timezone.utc).isoformat()


def stopped(_signal, _frame):
    global STOP
    STOP = True


def hash_path(path):
    require(path.is_file(), "A pinned deployment file is absent")
    return raw_hash(path.read_bytes())


def environment():
    return {"PATH": "/usr/bin:/bin", "LC_ALL": "C", **dict.fromkeys(THREAD_SETTINGS, "1")}


def runtime_libraries(binary):
    """Read loader bindings for a known, already authenticated executable."""
    lines = subprocess.check_output(["/usr/bin/ldd", str(binary)], env=environment(), text=True, timeout=15)
    libraries = {}
    for line in lines.splitlines():
        matched = re.fullmatch(r"\s*(\S+)(?: => (\S+))? \(0x[0-9a-f]+\)\s*", line)
        require(matched is not None, "Dynamic loader reported an unresolved or unexpected entry")
        name, path = matched.groups()
        if name.startswith("linux-vdso.") and path is None:
            continue
        path = Path(path or name)
        require(path.is_absolute() and name not in libraries, "Unexpected dynamic loader binding")
        libraries[name] = hash_path(path)
    return libraries


def verify_binaries(binaries, rebuild_report):
    raw = rebuild_report.read_bytes()
    require(raw_hash(raw) == REBUILD, "Rebuild evidence is not the pinned public raw Git blob")
    record = json.loads(raw)["successful_first_build"]
    expected = {name: entry["sha256"] for name, entry in record["runtime_libraries"].items()}
    pins = {"d": STOCK, "ad": PRIVATE}
    require((record["stock_binary_sha256"], record["velocity_binary_sha256"]) == (STOCK, PRIVATE),
            "Rebuild evidence binds unexpected executable digests")
    for arm, binary in binaries.items():
        require(os.access(binary, os.X_OK) and hash_path(binary) == pins[arm], "AVL executable differs from the tested build")
        require(runtime_libraries(binary) == expected, "Actual dynamic loader bindings differ from the first verified build")
    return pins, expected


def validate_manifest(raw, expected):
    require(raw_hash(raw) == expected, "Deck manifest differs from its independently reviewed SHA-256")
    manifest = json.loads(raw)
    require(manifest["schema"] == SCHEMA and manifest["mode"] in {"screen", "full"}
            and set(manifest["wings"]) == BINDINGS.keys(), "Unexpected native replay manifest")
    tags = set()
    for wing, (saved, scheduler, expected_count) in BINDINGS.items():
        item = manifest["wings"][wing]
        rows = [row for row in manifest["cases"] if row["wing"] == wing]
        require((item["result_sha256"], item["scheduler_sha256"], item["native_count"]) == (saved, scheduler, expected_count),
                "Replay manifest lost its original audit anchors")
        require(rows and (len(rows) == expected_count if manifest["mode"] == "full"
                         else {row["case"] for row in rows} == set(item["screen_roles"].values())),
                "Replay manifest has incomplete native coverage")
        for row in rows:
            case, ordinal, tag, files = (row[key] for key in ("case", "ordinal", "tag", "files"))
            require(CASE.fullmatch(case) and ordinal.isascii() and ordinal.isdigit()
                    and tag == f"{wing}-{case}-{ordinal}" and tag not in tags and row["returned"] and row["exit"] == 0
                    and set(files) == input_files(files) | REQUIRED_OUTPUTS
                    and all(HASH.fullmatch(sha) for sha in files.values()), "Invalid archived native attempt")
            tags.add(tag)
    require(len(tags) == len(manifest["cases"]), "Unexpected wing in replay manifest")
    return manifest


def child_identity(pid):
    path = Path(f"/proc/{pid}/task/{pid}/children")
    children = path.read_text().split()
    require(len(children) <= 1, "AVL launcher started an unexpected child process tree")
    if not children:
        return None
    native_pid = int(children[0])
    return {"pid": native_pid, **process_stat(native_pid)}


def invoke(directory, reference, row, executable, executable_sha, check):
    names = input_files(row["files"])
    inputs = {name: bound_bytes(reference, name, row["files"][name]) for name in names}
    # Authenticate the expected complete output set before launching either arm.
    for name in REQUIRED_OUTPUTS:
        bound_bytes(reference, name, row["files"][name])
    check_inputs(inputs["airplane.avl"], inputs["commands.txt"], names)
    require(hash_path(executable) == executable_sha, "AVL executable changed before dispatch")
    directory.mkdir(mode=0o700)
    for name, raw in inputs.items():
        write_new(directory / name, raw)
    check()
    start, began = now(), monotonic()
    ticks = None
    native = None
    report = {"start_utc": start, "binary_sha256": executable_sha, "cpu": CPU, "threads": 1,
              "captured_retry_role": row["retry"], "operating_points": 1}
    try:
        with (directory / "merged-stdout.txt").open("xb") as output:
            proc = subprocess.Popen(["/usr/bin/time", "-f", "%M", "-o", "peak-rss-kib.txt", str(executable), "airplane.avl"],
                                    cwd=directory, env=environment(), stdin=subprocess.PIPE, stdout=output,
                                    stderr=subprocess.STDOUT, start_new_session=True)
            try:
                ticks = process_stat(proc.pid)["start_ticks"]
                report.update(wrapper_pid=proc.pid, wrapper_start_ticks=ticks)
                proc.stdin.write(inputs["commands.txt"])
                proc.stdin.flush()
                due, next_check = began + 120, began
                while not (directory / "done.run").is_file():
                    current = monotonic()
                    require(not STOP and proc.poll() is None and current < due, "AVL interrupted or exited before its done.run barrier")
                    if native is None:
                        native = child_identity(proc.pid)
                    if current >= next_check:
                        check()
                        next_check = current + 1
                    sleep(.005)
                require(native is not None and native["group"] == proc.pid, "AVL has no observed live process identity")
                report.update(native_pid=native["pid"], native_start_ticks=native["start_ticks"])
                write_new(directory / "stdout.txt", (directory / "merged-stdout.txt").read_bytes())
                report["point_seconds"] = monotonic() - began
                proc.communicate(b"quit\n", timeout=2)
                require(proc.returncode == row["exit"] and not STOP, "AVL changed exit status or was interrupted")
                require(not group_exists(proc.pid), "AVL process group survived its normal exit")
            finally:
                stop_group(proc, ticks)
                report["exit"] = proc.returncode
        check()
        expected_names = set(row["files"]) | {"merged-stdout.txt", "peak-rss-kib.txt", "done.run"}
        require({path.name for path in directory.iterdir()} == expected_names
                and all(path.is_file() and not path.is_symlink() for path in directory.iterdir()),
                "Fresh AVL attempt has missing or unexpected outputs")
        produced = {name: raw_hash((directory / name).read_bytes()) for name in row["files"]}
        require(produced == row["files"], "Fresh AVL evidence differs from the sealed historical bytes")
        stdout = (directory / "stdout.txt").read_bytes()
        require(AVL_VERSION.search(stdout) and stdout.count(b"Factoring normalwash AIC matrix") == 1,
                "AVL output lacks its pinned version or single factorization")
        require(hash_path(executable) == executable_sha, "AVL executable changed during dispatch")
        report.update(files=produced, peak_rss_kib=int((directory / "peak-rss-kib.txt").read_text()),
                      full_log_sha256=hash_path(directory / "merged-stdout.txt"), done_sha256=hash_path(directory / "done.run"))
        require(report["peak_rss_kib"] > 0, "GNU time did not record peak RSS")
        return report
    finally:
        write_new(directory / "attempt.json", encode(report | {"end_utc": now()}))


def compare_pair(first, second):
    for field in ("files", "full_log_sha256", "done_sha256", "exit", "operating_points"):
        require(first[field] == second[field], "Matched AVL arms differ in complete native or diagnostic evidence")
    require(second["peak_rss_kib"] <= 1.05 * first["peak_rss_kib"], "Private AVL exceeded the registered 105% RSS bound")


def require_screen(path, expected, observed_sha, manifest, pins):
    raw = path.read_bytes()
    require(raw_hash(raw) == expected, "Screen report differs from the reviewed digest")
    report = json.loads(raw)
    require(report["schema"] == REPORT and report["mode"] == "screen" and report["status"] == "exact_native_match"
            and report["wings"] == manifest["wings"] and report["executables"] == pins,
            "The fixed captured workload needs an accepted exact native screen first")
    observed = json.loads(bound_bytes(path.parent, "observer.json", observed_sha))
    require(observed["status"] == "tracked_processes_absent" and observed["report_sha256"] == expected,
            "The accepted native screen lacks its independently verified observer close")


def execute(args, common, bound, observer_alive):
    def check():
        require(not STOP, "Native replay was interrupted")
        observer_alive()
        verify_holder(common, bound)

    check()
    ref = args.reference.resolve(strict=True)
    manifest = validate_manifest((ref / "manifest.json").read_bytes(), args.manifest_sha256)
    require(bound["owner"] == OWNERS[manifest["mode"]], "Reservation owner does not match the review scope")
    binaries = {"d": args.stock.resolve(strict=True), "ad": args.private.resolve(strict=True)}
    pins, libraries = verify_binaries(binaries, args.rebuild_report)
    if manifest["mode"] == "full":
        require(args.screen_report is not None and args.screen_sha256 and args.screen_observer_sha256,
                "Full native replay requires the reviewed screen and observer close")
        require_screen(args.screen_report.resolve(strict=True), args.screen_sha256, args.screen_observer_sha256, manifest, pins)
    backing, out_parent = args.backing_root.resolve(strict=True), args.output.parent.resolve(strict=True)
    require(args.output.resolve() == args.output and not args.output.is_relative_to(RECOVERY.parents[4])
            and not args.output.is_relative_to(ref) and not ref.is_relative_to(args.output),
            "Use a dedicated native output directory outside the checkout and staged reference")
    require(mount(out_parent)[1] == "ext4" and mount(backing) == ["C:\\", "9p"] and mount(ref)[1] == "ext4",
            "Use dedicated WSL ext4 run storage and the verified C: backing volume")
    retained = sum((ref / row["tag"] / name).stat().st_size for row in manifest["cases"] for name in row["files"])
    for volume in (out_parent, backing):
        require(shutil.disk_usage(volume).free >= DISK_FLOOR + retained * 3, "Not enough retained-output capacity beyond the reserve")
    require(CPU in os.sched_getaffinity(0) and available_memory() >= MEMORY * MIB, "Insufficient native replay resources")
    os.sched_setaffinity(0, {CPU})
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY * MIB, MEMORY * MIB))
    check()
    args.output.mkdir(mode=0o700)
    report = dict(schema=REPORT, mode=manifest["mode"], status="incomplete", eligible_service_timing=False,
                  manifest_sha256=args.manifest_sha256, wings=manifest["wings"], executables=pins,
                  runtime_libraries=libraries, pairs=[])
    try:
        for number, row in enumerate(manifest["cases"]):
            tag = row["tag"]
            case_root = args.output / tag
            case_root.mkdir()
            order = ("d", "ad") if number % 2 == 0 else ("ad", "d")
            measurements = {arm: invoke(case_root / arm, ref / tag, row, binaries[arm], pins[arm], check) for arm in order}
            compare_pair(measurements["d"], measurements["ad"])
            report["pairs"].append(dict(wing=row["wing"], case=row["case"], ordinal=row["ordinal"], order=order,
                                        peak_rss_kib={arm: item["peak_rss_kib"] for arm, item in measurements.items()}))
        check()
        require(verify_binaries(binaries, args.rebuild_report) == (pins, libraries), "Executable or library bindings changed")
        report["status"] = "exact_native_match"
    finally:
        data = encode(report)
        write_new(args.output / "report.json", data)
        print(raw_hash(data))
    return int(report["status"] != "exact_native_match")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "output", "stock", "private", "rebuild-report", "common", "holder", "backing-root",
                 "samples", "disk-tmp"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument("--observer-cpu", type=int, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--screen-report", type=Path)
    parser.add_argument("--screen-sha256")
    parser.add_argument("--screen-observer-sha256")
    parser.add_argument("--native-gate-fd", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    common = args.common.resolve(strict=True)
    bound = json.loads(args.holder.read_bytes())
    require(common == repository_common() and bound.get("owner") in OWNERS.values(),
            "Native execution requires this repository's shared lock and registered owner")
    verify_holder(common, bound)
    if args.native_gate_fd is not None:
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, stopped)
        with launch_gate(args.native_gate_fd) as observer_alive:
            return execute(args, common, bound, observer_alive)

    require(args.samples.resolve() == args.samples and args.disk_tmp.resolve(strict=True) == args.disk_tmp
            and mount(args.samples.parent)[1] == "ext4" and mount(args.disk_tmp)[1] == "ext4"
            and not args.samples.is_relative_to(RECOVERY.parents[4]) and not args.samples.is_relative_to(args.output),
            "Keep observer output and temporary files in fresh local ext4 storage outside the checkout")
    supervise(args, Path(__file__).resolve(), sys.argv[1:], "--native-gate-fd")
    verify_holder(common, bound)
    record = dict(status="tracked_processes_absent", report_sha256=hash_path(args.output / "report.json"),
                  samples_sha256=hash_path(args.samples), observer_cpu=args.observer_cpu)
    write_new(args.output / "observer.json", encode(record))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
