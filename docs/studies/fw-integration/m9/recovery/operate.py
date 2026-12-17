"""Run an authorized public storage replay under the live WSL reservation."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import socket
import stat
import subprocess
import sys
import time


CPUS = set(range(8))
MIB = 1024**2
DISK_FLOOR = 2048 * MIB
REPLAY_SPACE = 2048 * MIB
STOP = False
DESTINATION = "replay-b19-warm-1-d"
BLOCK = "C-STORAGE-02"
METHODS = ("archive", "chunked", "dedup", "incremental")
SCRATCH_SENTINEL = ".fw-m9-public-storage-replay"
SCRATCH_TOKEN = b"fw-m9-public-storage-replay-v1\n"
THREAD_SETTINGS = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "BLIS_NUM_THREADS",
                   "NUMEXPR_NUM_THREADS", "NUMBA_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def process_stat(pid):
    """Read state, process group and start ticks without splitting the executable name."""
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[1].split()
    return {"state": fields[0], "group": int(fields[2]), "start_ticks": int(fields[19])}


def live_holder(common, owner, pid, start_utc):
    lock = common / "fw-solver-native.lock"
    marker = lock / "owner.json"
    require(not lock.is_symlink() and not marker.is_symlink(), "Reservation path is a symlink")
    lock_info = lock.stat()
    marker_info = marker.stat()
    require(stat.S_ISDIR(lock_info.st_mode) and stat.S_ISREG(marker_info.st_mode), "Invalid reservation marker")
    expected = dict(owner=owner, host=socket.gethostname(), pid=pid, start_utc=start_utc)
    require(json.loads(marker.read_bytes()) == expected, "Reservation marker does not match acquisition")
    process = process_stat(pid)
    require(process["state"] not in {"Z", "X"}, "Reservation holder has exited")
    started = datetime.fromisoformat(start_utc)
    require(started.tzinfo is not None, "Reservation start must include its timezone")
    proc_stat = Path("/proc/stat").read_text().splitlines()
    boot_epoch = int(next(line.split()[1] for line in proc_stat if line.startswith("btime ")))
    kernel_start = boot_epoch + process["start_ticks"] / os.sysconf("SC_CLK_TCK")
    require(-1 <= started.timestamp() - kernel_start <= 30, "Marker start differs from the holder's kernel start")
    stdin = Path(f"/proc/{pid}/fd/0")
    tty = os.readlink(stdin)
    require((tty.startswith("/dev/pts/") or tty == "/dev/tty") and stat.S_ISCHR(stdin.stat().st_mode),
            "Reservation holder requires persistent terminal stdin")
    cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    require(any(Path(os.fsdecode(arg)).name == "fw_m7_reserve.py" for arg in cmdline)
            and os.fsencode(common) in cmdline and os.fsencode(owner) in cmdline,
            "Live process differs from the recorded reservation command")
    return expected | {
        "boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        "start_ticks": process["start_ticks"], "tty": tty,
        "lock": [lock_info.st_dev, lock_info.st_ino], "marker": [marker_info.st_dev, marker_info.st_ino],
    }


def verify_holder(common, bound):
    live = live_holder(common, bound["owner"], bound["pid"], bound["start_utc"])
    require(live == bound, "Reservation identity changed after acquisition")


def available_memory():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) * 1024
    raise ValueError("MemAvailable is unavailable")


def check_scratch(root):
    marker = root / SCRATCH_SENTINEL
    require(not marker.is_symlink() and marker.is_file() and marker.stat().st_size == len(SCRATCH_TOKEN)
            and marker.read_bytes() == SCRATCH_TOKEN, "Public scratch marker is absent or invalid")


def mount(root):
    return subprocess.check_output(["findmnt", "-n", "-T", str(root), "-o", "SOURCE,FSTYPE"],
                                   text=True, timeout=5).strip().rsplit(maxsplit=1)


def check_resources(roots, memory_mib, extra_space):
    require(CPUS <= os.sched_getaffinity(0), "Logical CPUs 0-7 are unavailable")
    require(available_memory() >= memory_mib * MIB, "Available WSL memory is below the requested ceiling")
    for root in roots:
        require(shutil.disk_usage(root).free >= DISK_FLOOR + extra_space,
                "A replay volume lacks room for the replay and 2 GiB reserve")


def new_path(path):
    require(not path.exists() and not path.is_symlink(), "Replay target or log directory already exists")


def journal(stream, event, **fields):
    stream.write(json.dumps({"event": event, "utc": datetime.now(timezone.utc).isoformat(), **fields}) + "\n")
    stream.flush()


def group_exists(group):
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return False
    return True


def stop_group(process, start_ticks, grace_seconds=5):
    for sig, timeout in ((signal.SIGTERM, grace_seconds), (signal.SIGKILL, 5)):
        try:
            try:
                live_ticks = process_stat(process.pid)["start_ticks"]
            except FileNotFoundError:
                live_ticks = start_ticks
            require(start_ticks is None or live_ticks == start_ticks, "Replay process identity changed")
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            break
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            continue
        if not group_exists(process.pid):
            break
    process.wait(timeout=5)
    require(not group_exists(process.pid), "Replay process group still exists after cleanup")


def run_child(command, logs, common, bound, deadline, action, *, native_move_possible=False):
    logs.mkdir(mode=0o700)
    environment = os.environ | dict.fromkeys(THREAD_SETTINGS, "1")
    with (logs / "operations.jsonl").open("x", encoding="utf-8") as log, (
            logs / "stdout.json").open("xb") as out, (logs / "stderr.log").open("xb") as err:
        verify_holder(common, bound)
        require(not STOP and time.monotonic() < deadline, "Replay interrupted or deadline reached before dispatch")
        journal(log, "dispatch_checked", holder=bound, action=action, cpus=sorted(CPUS),
                seconds_remaining=max(0, deadline - time.monotonic()), native_move_possible=native_move_possible)
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                   env=environment, start_new_session=True)
        start_ticks = None
        try:
            identity = process_stat(process.pid)
            start_ticks = identity["start_ticks"]
            require(identity["group"] == process.pid, "Replay did not start in its own process group")
            journal(log, "started", pid=process.pid, start_ticks=start_ticks)
            while process.poll() is None:
                verify_holder(common, bound)
                require(not STOP, "Replay operation interrupted")
                require(time.monotonic() < deadline, "Replay exceeded its reserved duration")
                time.sleep(1)
            verify_holder(common, bound)
            journal(log, "exited", pid=process.pid, code=process.returncode)
        except (ValueError, OSError, KeyboardInterrupt):
            if native_move_possible:
                journal(log, "native_reconciliation_required", pid=process.pid, start_ticks=start_ticks)
            raise
        finally:
            try:
                stop_group(process, start_ticks, grace_seconds=180 if native_move_possible else 5)
            except (ValueError, OSError, subprocess.SubprocessError):
                journal(log, "cleanup_unconfirmed", pid=process.pid, native_move_possible=native_move_possible)
                raise
            journal(log, "linux_group_clean", pid=process.pid, code=process.returncode)
    return process.returncode


def child_report(logs, expected, returncode):
    try:
        report = json.loads((logs / "stdout.json").read_bytes())
    except (OSError, ValueError):
        raise ValueError("Child outcome unavailable; reconcile any Windows move before releasing") from None
    require(isinstance(report, dict) and report.get("schema") == "fw-m9-public-storage-variants-v1"
            and report.get("attempt") == "b19-warm-1-d", "Unexpected child outcome; reconcile before releasing")
    require(not report.get("operator_reconciliation_required"), "Native move outcome ambiguous; reconcile before releasing")
    require(report.get("status") in {expected, "failed"} and (report.get("status") == expected) == (returncode == 0),
            "Child result and exit disagree; reconcile before releasing")
    return report


def repository_common():
    checkout = Path(__file__).resolve().parents[5]
    wslpath = "/usr/bin/wslpath"
    git = "/mnt/c/Program Files/Git/cmd/git.exe"
    checkout_windows = subprocess.check_output([wslpath, "-w", str(checkout)], text=True, timeout=5).strip()
    common_windows = subprocess.check_output([git, "-C", checkout_windows, "rev-parse", "--path-format=absolute",
                                               "--git-common-dir"], text=True, timeout=5).strip()
    common = subprocess.check_output([wslpath, "-u", common_windows], text=True, timeout=5).strip()
    return Path(common).resolve(strict=True)


def run_block(args, common):
    require(common == repository_common(), "C-STORAGE-02 requires the shared lock of this worktree's repository")
    bound = json.loads(args.holder.read_bytes())
    require(bound.get("owner") == BLOCK, "C-STORAGE-02 requires its own fresh holder")
    verify_holder(common, bound)
    given = (args.source, args.source_scratch_root, args.prepare_root, args.scratch_root, args.backing_root)
    resolved = tuple(path.resolve(strict=True) for path in given)
    require(all(path.absolute() == actual for path, actual in zip(given, resolved)), "Block roots must be canonical")
    source, old, prepare, scratch, backing = resolved
    logs = args.logs.absolute()
    new_path(logs)
    log_parent = logs.parent.resolve(strict=True)
    require(logs.parent == log_parent and prepare.stat().st_dev == log_parent.stat().st_dev
            == args.holder.resolve(strict=True).stat().st_dev, "Block input, logs and holder must use the same guest volume")
    require(not any(prepare.iterdir()) and prepare != log_parent and prepare not in log_parent.parents
            and set(path.name for path in scratch.iterdir()) == {SCRATCH_SENTINEL},
            "Expected distinct, fresh block preparation and destination roots")
    check_scratch(old)
    check_scratch(scratch)
    require(old != scratch and old not in scratch.parents and scratch not in old.parents
            and source.parents[2] == old / DESTINATION, "Expected the C-STORAGE-01 copy and separate C-STORAGE-02 scratch")
    require(len({prepare.stat().st_dev, scratch.stat().st_dev, backing.stat().st_dev}) == 3
            and mount(backing) == ["C:\\", "9p"] and mount(scratch) == mount(old) == ["D:\\", "9p"]
            and mount(prepare)[1] == "ext4", "Expected verified and distinct guest, backing and public volumes")
    check_resources((prepare, backing), args.memory_mib, 4 * 1024 * MIB)
    check_resources((scratch,), args.memory_mib, 6 * 1024 * MIB)
    os.sched_setaffinity(0, CPUS)
    resource.setrlimit(resource.RLIMIT_AS, (args.memory_mib * MIB, args.memory_mib * MIB))
    logs.mkdir(mode=0o700)
    deadline = time.monotonic() + args.timeout
    executable = Path(__file__).with_name("variants_storage.py").resolve(strict=True)
    prefix = [sys.executable, "-I", "-B", str(executable)]

    def launch(label, tail, expected, *, native=False):
        code = run_child(prefix + tail, logs / label, common, bound, deadline, label, native_move_possible=native)
        return child_report(logs / label, expected, code)

    return dispatch_block(source, old, prepare, scratch, backing, logs, launch)


def dispatch_block(source, old, prepare, scratch, backing, logs, launch):
    for method in METHODS:
        public = scratch / method
        public.mkdir()
        with (public / SCRATCH_SENTINEL).open("xb") as marker:
            marker.write(SCRATCH_TOKEN)
    gate = launch("gate", ["--check-finalizer", "--scratch-root", str(scratch / "archive")],
                  "finalizer_gate_passed", native=True)
    require(gate["status"] == "finalizer_gate_passed", "Finalizer capability gate failed before payload access")
    prepared = launch("prepare", ["--prepare-input", "--source", str(source), "--source-scratch-root", str(old),
                                  "--prepare-root", str(prepare), "--scratch-root", str(scratch),
                                  "--backing-root", str(backing)], "prepared_verified")
    require(prepared["status"] == "prepared_verified", "Prior publication did not verify before measurement")
    linux_input = prepare / "block-input" / source.parent.parent.name / "runs" / source.name
    outcomes = []
    for method in METHODS:
        work = prepare / method
        work.mkdir()
        output = launch(method, ["--method", method, "--source", str(linux_input), "--prepare-root", str(work),
                                 "--scratch-root", str(scratch / method), "--backing-root", str(backing)],
                        "verified_offline", native=True)
        require(output.get("method") == method, "Unexpected method outcome")
        outcomes.append({"method": method, "status": output["status"]})
    with (logs / "block.json").open("x", encoding="utf-8") as summary:
        json.dump({"block": BLOCK, "outcomes": outcomes}, summary, sort_keys=True)
    return 0 if all(outcome["status"] == "verified_offline" for outcome in outcomes) else 1


def run(args, common):
    bound = json.loads(args.holder.read_bytes())
    verify_holder(common, bound)
    log_parent = args.logs.parent.resolve(strict=True)
    require(args.holder.resolve(strict=True).stat().st_dev == log_parent.stat().st_dev,
            "Holder binding and logs must be on the same Linux filesystem")
    new_path(args.logs)
    replay = Path(__file__).with_name("replay_storage.py").resolve(strict=True)
    command = [sys.executable, "-I", "-B", str(replay)]
    backing = args.backing_root.resolve(strict=True)
    scratch = args.scratch_root.resolve(strict=True)
    require(len({log_parent.stat().st_dev, scratch.stat().st_dev, backing.stat().st_dev}) == 3,
            "Guest, public destination and Windows backing volumes must be distinct")
    require(mount(backing) == ["C:\\", "9p"] and mount(scratch) == ["D:\\", "9p"]
            and mount(log_parent)[1] == "ext4", "Expected the C: backing, D: public and Linux native volumes")
    check_scratch(scratch)
    volumes = [log_parent, backing, scratch]
    if args.action == "replay":
        source = args.source.resolve(strict=True)
        prepare = args.prepare_root.resolve(strict=True)
        new_path(scratch / DESTINATION)
        require(source.is_dir() and prepare.is_dir() and scratch.is_dir(), "Replay requires existing directories")
        require(prepare.stat().st_dev == log_parent.stat().st_dev and not any(prepare.iterdir()),
                "Preparation requires a dedicated empty directory on the Linux log filesystem")
        require(not source.is_relative_to(scratch) and not scratch.is_relative_to(source.parent.parent),
                "Public scratch must be separate from the original owning design")
        command.extend(["--source", str(source), "--prepare-root", str(prepare), "--scratch-root", str(scratch)])
    else:
        published = args.published.resolve(strict=True)
        require(published.is_dir() and published.parents[2] == scratch / DESTINATION,
                "Readback requires a published directory inside the dedicated replay destination")
        command.extend(["--verify", str(published), "--scratch-root", str(scratch)])
        if args.fsync_probe:
            command.append("--fsync-probe")
    check_resources(volumes, args.memory_mib, REPLAY_SPACE if args.action == "replay" else 0)
    args.logs.mkdir(mode=0o700)
    os.sched_setaffinity(0, CPUS)
    resource.setrlimit(resource.RLIMIT_AS, (args.memory_mib * MIB, args.memory_mib * MIB))
    environment = os.environ | dict.fromkeys(THREAD_SETTINGS, "1")
    with (args.logs / "operations.jsonl").open("x", encoding="utf-8") as log, (
            args.logs / "stdout.json").open("xb") as out, (args.logs / "stderr.log").open("xb") as err:
        verify_holder(common, bound)
        require(not STOP, "Replay operation interrupted before dispatch")
        journal(log, "dispatch_checked", holder=bound, action=args.action, cpus=sorted(CPUS),
                memory_mib=args.memory_mib, timeout_seconds=args.timeout)
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                   env=environment, start_new_session=True)
        start_ticks = None
        try:
            identity = process_stat(process.pid)
            start_ticks = identity["start_ticks"]
            require(identity["group"] == process.pid, "Replay did not start in its own process group")
            journal(log, "started", pid=process.pid, start_ticks=start_ticks)
            deadline = time.monotonic() + args.timeout
            while process.poll() is None:
                verify_holder(common, bound)
                require(not STOP, "Replay operation interrupted")
                require(time.monotonic() < deadline, "Replay exceeded its reserved duration")
                time.sleep(1)
            verify_holder(common, bound)
            journal(log, "exited", pid=process.pid, code=process.returncode)
            return 0 if process.returncode == 0 else 1
        finally:
            stop_group(process, start_ticks)
            journal(log, "clean", pid=process.pid, code=process.returncode)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--common", required=True, type=Path)
    actions = parser.add_subparsers(dest="action", required=True)
    bind = actions.add_parser("bind-holder")
    bind.add_argument("--owner", required=True)
    bind.add_argument("--pid", required=True, type=int)
    bind.add_argument("--start-utc", required=True)
    bind.add_argument("--output", required=True, type=Path)
    block = actions.add_parser("storage-02", help="guard a single four-arm storage block")
    for root in ("holder", "logs", "backing-root", "scratch-root", "source", "source-scratch-root", "prepare-root"):
        block.add_argument(f"--{root}", required=True, type=Path)
    block.add_argument("--memory-mib", type=int, default=12288)
    block.add_argument("--timeout", type=int, default=14400, help="hard safety limit, in seconds (default 14400)")
    for action in ("replay", "verify"):
        mode = actions.add_parser(action)
        mode.add_argument("--holder", required=True, type=Path)
        mode.add_argument("--logs", required=True, type=Path)
        mode.add_argument("--backing-root", required=True, type=Path)
        mode.add_argument("--scratch-root", required=True, type=Path)
        mode.add_argument("--memory-mib", type=int, default=12288)
        mode.add_argument("--timeout", type=int, default=14400)
        if action == "replay":
            mode.add_argument("--source", required=True, type=Path)
            mode.add_argument("--prepare-root", required=True, type=Path)
        else:
            mode.add_argument("--published", required=True, type=Path)
            mode.add_argument("--fsync-probe", action="store_true")
    args = parser.parse_args()
    try:
        common = args.common.resolve(strict=True)
        if args.action == "bind-holder":
            identity = live_holder(common, args.owner, args.pid, args.start_utc)
            with os.fdopen(os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
                json.dump(identity, stream, sort_keys=True)
            print("Reservation identity bound")
            return 0
        require(0 < args.memory_mib <= 12288, "Invalid memory ceiling")
        if args.action == "storage-02":
            require(14400 <= args.timeout <= 28800, "C-STORAGE-02 hard safety limit must be 4 to 8 hours")
            return run_block(args, common)
        require(0 < args.timeout <= 14400, "Invalid time limit")
        return run(args, common)
    except (ValueError, OSError, KeyError, IndexError, subprocess.SubprocessError, KeyboardInterrupt) as error:
        # Captures and traceback details are kept on the operator host.
        message = str(error) if args.action == "storage-02" and type(error) is ValueError else type(error).__name__
        print(f"Replay operation stopped ({message})", file=sys.stderr)
        return 2


def interrupted(_signal, _frame):
    global STOP
    STOP = True


if __name__ == "__main__":
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, interrupted)
    raise SystemExit(main())
