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


def stop_group(process, start_ticks):
    for sig in (signal.SIGTERM, signal.SIGKILL):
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
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            continue
        if not group_exists(process.pid):
            break
    process.wait(timeout=5)
    require(not group_exists(process.pid), "Replay process group still exists after cleanup")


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
        require(0 < args.memory_mib <= 12288 and 0 < args.timeout <= 14400, "Invalid memory ceiling or time limit")
        return run(args, common)
    except (ValueError, OSError, KeyError, IndexError, subprocess.SubprocessError, KeyboardInterrupt) as error:
        # Captures and traceback details are kept on the operator host.
        print(f"Replay operation stopped ({type(error).__name__})", file=sys.stderr)
        return 2


def interrupted(_signal, _frame):
    global STOP
    STOP = True


if __name__ == "__main__":
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, interrupted)
    raise SystemExit(main())
