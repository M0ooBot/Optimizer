"""Bound one trusted Linux operation and save process, resource and closure evidence."""

import argparse
from hashlib import file_digest, sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from math import isfinite
import os
from pathlib import Path
import re
import select
import signal
import socket
import stat
import subprocess
import sys
from time import monotonic, sleep, time_ns


STOCK = Path(__file__).resolve().parents[2] / "stock"
SOURCE_PINS = {
    "supervisor.py": "1d04fafa8143deb0faa00919a778ef35027c24389d14b0d034c9dcedd2b8d0e3",
    "preflight.py": "82401fc4775f03441bb7371bf11f862b7d92874b572d3d1d7321083965f4d9d4",
}
CGROUP = Path("/sys/fs/cgroup")
CPU_MASK = set(range(8))
MIB = 2**20
MEMORY = 12_288 * MIB
SPACE = 112 * 2**30
INODES = 350_000
BOOT = Path("/proc/sys/kernel/random/boot_id")
THREAD_LIMITS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMBA_NUM_THREADS",
                 "BLIS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS")


def require(condition, explanation):
    if not condition:
        raise ValueError(explanation)


def stock_module():
    for name, expected in SOURCE_PINS.items():
        require(sha256((STOCK / name).read_bytes()).hexdigest() == expected,
                f"Reviewed stock utility changed at {name}")
    spec = spec_from_file_location("b06_stock_affinity", STOCK / "supervisor.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def record(path, value):
    with path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(value, sort_keys=True, allow_nan=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def identity(pid):
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    except (FileNotFoundError, ProcessLookupError):
        return None
    return int(fields[19]), int(fields[1]), fields[0]


class Process:
    def __init__(self, pid, ticks):
        self.pid = pid
        self.ticks = ticks
        self.fd = os.pidfd_open(pid)
        current = identity(pid)
        if current is None or current[0] != ticks:
            self.close()
            raise ProcessLookupError(pid)

    def exited(self):
        poll = select.poll()
        poll.register(self.fd, select.POLLIN)
        events = poll.poll(0)
        require(all(mask & select.POLLIN and not mask & (select.POLLERR | select.POLLNVAL)
                    for _, mask in events), f"Indeterminate pidfd state for {self.pid}")
        return bool(events)

    def matches(self):
        current = identity(self.pid)
        return current is not None and current[0] == self.ticks

    def fd_pid(self):
        rows = Path(f"/proc/self/fdinfo/{self.fd}").read_text().splitlines()
        values = [line.split()[1] for line in rows if line.startswith("Pid:")]
        require(len(values) == 1 and values[0].lstrip("-").isdecimal(), "Original pidfd identity is unavailable")
        return int(values[0])

    def close(self):
        os.close(self.fd)


class Holder:
    def __init__(self, common, owner, pid, ticks):
        require(common.is_absolute() and common.resolve(strict=True) == common and (common / "objects").is_dir(),
                "Use the confirmed canonical local Git common directory")
        self.lock = common / "fw-solver-native.lock"
        self.marker = self.lock / "owner.json"
        self.value = self.inspect_marker()
        content = json.loads(self.value[2])
        require(content["owner"] == owner and content["host"] == socket.gethostname()
                and content["pid"] == pid and content["start_utc"].endswith("+00:00"),
                "Reservation owner, host, PID or UTC marker disagrees")
        self.process = Process(pid, ticks)

    def inspect_marker(self):
        require(self.lock.resolve(strict=True) == self.lock, "Reservation directory path changed")
        lock = self.lock.stat()
        with os.fdopen(os.open(self.marker, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            info = os.fstat(stream.fileno())
            require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= 4096, "Invalid reservation marker file")
            return (lock.st_dev, lock.st_ino), (info.st_dev, info.st_ino), stream.read(4097)

    def check(self):
        require(not self.process.exited() and self.process.matches() and self.inspect_marker() == self.value,
                "Original holder or its marker changed")


def capacity(work, backing, expected_claim, charged):
    guest, host = os.statvfs(work), os.statvfs(backing)
    guest_free = guest.f_bavail * guest.f_frsize
    backing_free = host.f_bavail * host.f_frsize
    meminfo = Path("/proc/meminfo").read_text().splitlines()
    available, unit = next((line.split()[1:] for line in meminfo if line.startswith("MemAvailable:")), ("0", ""))
    psi = Path("/proc/pressure/memory").read_text().splitlines()
    fields = next((line.split()[1:] for line in psi if line.startswith("full ")), ())
    pressure = float(dict(field.split("=") for field in fields).get("avg10", "nan"))
    unused_claim = max(0, expected_claim - charged)
    require(unit == "kB" and isfinite(pressure), "Required host memory evidence is unavailable")
    return dict(ext4_available_bytes=guest_free, ext4_available_inodes=guest.f_favail,
                backing_available_bytes=backing_free, host_available_bytes=int(available) * 1024,
                unused_claim_bytes=unused_claim, memory_full_avg10=pressure)


def validate_capacity(row):
    require(row["ext4_available_bytes"] >= SPACE and row["backing_available_bytes"] >= SPACE
            and row["ext4_available_inodes"] >= INODES, "Live backing or ext4 capacity fell below the trial floor")
    require(row["host_available_bytes"] >= 1024 * MIB + row["unused_claim_bytes"]
            and 0 <= row["memory_full_avg10"] <= 0.5, "Guest pressure or claim-adjusted headroom crossed the trial floor")


def quota_chain(stock, path, cores):
    ancestors = stock.cpu_bandwidth(path.parent)
    quota, period = (path / "cpu.max").read_text().split()
    require(cores in (1, 8) and quota.isdecimal() and period.isdecimal() and int(period) > 0
            and int(quota) == cores * int(period), f"Transient workload requires the actual {100 * cores}% hard CPU quota")
    leaf = dict(cpu_max=dict(quota_us=int(quota), period_us=int(period)),
                delegates_cpu="cpu" in (path / "cgroup.subtree_control").read_text().split())
    return [*ancestors, leaf]


class Scope:
    def __init__(self, stock, holder, unit, cpu_quota):
        self.stock = stock
        self.group = stock.member_group(os.getpid())
        self.path = CGROUP / self.group.lstrip("/")
        self.invocation = os.environ.get("INVOCATION_ID", "")
        self.unit = unit
        self.holder = holder
        self.cgroup_id = self.path.stat().st_dev, self.path.stat().st_ino
        require(re.fullmatch(r"fw-b06-[0-9a-f]{32}\.service", unit) and self.path.name == unit
                and re.fullmatch(r"[0-9a-f]{32}", self.invocation), "Guard requires its dedicated transient user service")
        fields = ("MainPID", "InvocationID", "Delegate", "Transient", "Restart", "KillMode", "ControlGroup")
        status = subprocess.check_output(("/usr/bin/systemctl", "--user", "show", "--no-pager",
                                          *(f"--property={field}" for field in fields), unit), text=True, timeout=3)
        properties = dict(line.split("=", 1) for line in status.splitlines())
        require(properties == dict(MainPID=str(os.getpid()), InvocationID=self.invocation, Delegate="no",
                                   Transient="yes", Restart="no", KillMode="process", ControlGroup=self.group),
                "Live service identity or transient policy differs")
        self.filter_count = stock.lock_taskset(CPU_MASK)["minimum_seccomp_filters"]
        stock.become_subreaper()
        scope_owner = identity(os.getpid())[0]
        self.known = {os.getpid(): Process(os.getpid(), scope_owner)}
        self.seen = {(os.getpid(), scope_owner)}
        self.owned_parents = {next(iter(self.seen)): None}
        self.retired = []
        self.pending = set()
        self.memory_events = stock.cgroup_events(self.path / "memory.events")
        require(not any(self.memory_events.get(key, 0) for key in stock.LIMIT_EVENTS), "The new scope has limit events")
        self.cpu_quota = cpu_quota
        self.cpu_chain = quota_chain(stock, self.path, self.cpu_quota)

    def read_members(self):
        return {int(pid) for pid in (self.path / "cgroup.procs").read_text().split()}

    def validate(self, check_holder):
        path = self.path
        reported = path.stat()
        require(path.resolve(strict=True) == path and (reported.st_dev, reported.st_ino) == self.cgroup_id
                and self.stock.member_group(os.getpid()) == self.group
                and not any(node.is_dir() for node in path.iterdir()), "Original scope or its resource tree changed")
        if check_holder:
            require(self.stock.member_group(self.holder.process.pid) != self.group, "Reservation holder joined the workload")
        require(self.holder.process.pid not in self.read_members(), "Holder PID appeared inside the workload scope")
        self.stock.verify_cpuset(path, self.stock.TASKSET_POLICY)
        require(quota_chain(self.stock, path, self.cpu_quota) == self.cpu_chain, "CPU quota chain changed")
        require(self.stock.integer(path / "memory.max") == MEMORY
                and self.stock.integer(path / "memory.swap.max") == 0, "Scope hard memory or swap cap changed")

    def exited_generation(self, process, observed=None):
        pid, ticks = process.pid, process.ticks
        lineage = self.owned_parents.get((pid, ticks))
        require(lineage is not None and process.exited(), f"Unproved owned whole-process exit for {pid}")
        parent, parent_ticks = lineage
        require(observed is None or observed[:2] == (ticks, parent),
                f"Retiring numeric PID or parent was already observed to change for {pid}")
        before_pid = process.fd_pid()
        before = identity(pid)
        if before is None:
            require(before_pid == -1 and identity(pid) is None and process.fd_pid() == -1,
                    f"Retiring scope member not consistently absent for {pid}")
            return dict(pid=pid, start_ticks=ticks, parent_pid=parent, parent_start_ticks=parent_ticks,
                        recorded_fd_pid=-1, proof="absent-after-group-pidfd-exit")
        require(before_pid == pid and before == (ticks, parent, "Z"),
                f"Retiring scope member changed pidfd, parent, generation or state for {pid}")
        ancestor = self.known.get(parent)
        require(ancestor is not None and ancestor.ticks == parent_ticks and ancestor.fd_pid() == parent
                and not ancestor.exited(), f"Retiring member has no continuing live parent binding for {pid}")
        parent_before = identity(parent)
        require(parent_before is not None and parent_before[0] == parent_ticks and parent_before[2] != "Z"
                and self.stock.member_group(parent) == self.group, f"Retiring member's original parent changed for {pid}")
        group = self.stock.member_group(pid)
        after, parent_after = identity(pid), identity(parent)
        require(group == self.group and after == before and process.fd_pid() == pid and process.exited()
                and parent_after is not None and parent_after[:2] == parent_before[:2] and parent_after[2] != "Z"
                and ancestor.fd_pid() == parent and not ancestor.exited(),
                f"Retiring member changed scope, lineage, generation or exit state for {pid}")
        return dict(pid=pid, start_ticks=ticks, parent_pid=parent, parent_start_ticks=parent_ticks,
                    recorded_fd_pid=pid, proof="group-pidfd-exited")

    def process_rows(self):
        first = self.read_members()
        rows = {}
        exiting = {}
        for pid in sorted(first | self.known.keys() | self.pending):
            before = identity(pid)
            old = self.known.get(pid)
            if old is not None and old.exited():
                exiting[pid] = self.exited_generation(old, before)
                continue
            if before is None:
                continue
            if before[2] == "Z":
                require(old is not None, f"Unexpected unbound zombie scope member for {pid}")
                require(old.exited(), f"Zombie leader has an unready whole-process pidfd for {pid}")
                exiting[pid] = self.exited_generation(old, before)
                continue
            try:
                group = self.stock.member_group(pid)
                after = identity(pid)
                if after is None:
                    continue
                require(before[:2] == after[:2], f"Ambiguous PID or parent generation in scope for {pid}")
                require(group == self.group, f"Observed process {pid} outside the bound scope")
                if old is None:
                    proc = Process(pid, before[0])
                    self.known[pid] = proc
                    self.seen.add((pid, before[0]))
                else:
                    require(old.ticks == before[0], f"Observed live PID reuse for {pid}")
                proof = self.stock.locked_threads(pid, CPU_MASK, self.filter_count, start_ticks=before[0])
                final_group = self.stock.member_group(pid)
                require(final_group == group, f"Scope generation changed for {pid}")
                final = identity(pid)
                if final is None:
                    raise ProcessLookupError(pid)
                require(final[:2] == before[:2], f"Process generation or parent changed for {pid}")
                if final[2] == "Z":
                    raise ProcessLookupError(pid)
                rows[pid] = dict(start_ticks=before[0], ppid=before[1], **proof)
            except (FileNotFoundError, ProcessLookupError, TypeError):
                proc = self.known.get(pid)
                if proc is not None and proc.exited():
                    exiting[pid] = self.exited_generation(proc, before)
                else:
                    require(proc is None and identity(pid) is None, f"Live generation could not be sampled for {pid}")
        second = self.read_members()
        for pid, attempted in exiting.items():
            require(pid not in second, f"Retired member still listed in second scope census for {pid}")
            witnessed = self.exited_generation(self.known[pid])
            require(attempted["recorded_fd_pid"] != -1 or witnessed["recorded_fd_pid"] == -1,
                    f"Retiring scope member reappeared after absence for {pid}")
            witnessed["proof_before_census"] = attempted["proof"]
            witnessed["fd_pid_before_census"] = attempted["recorded_fd_pid"]
            witnessed["listed_before"], witnessed["listed_after"] = pid in first, False
            exiting[pid] = witnessed
        unexplained = second - rows.keys()
        # New tasks admitted by the kernel between the two reads can be bound on the next sample.
        require(not (unexplained & first), "A continuing scope member lacks an exact generation")
        gone_tail = sorted(self.pending - first - second - rows.keys() - exiting.keys())
        for pid in rows:
            if pid != os.getpid():
                ppid = rows[pid]["ppid"]
                require(ppid in rows and rows[ppid]["start_ticks"] <= rows[pid]["start_ticks"]
                        and self.known[ppid].matches() and not self.known[ppid].exited(),
                        f"Unproved scope member or parent lineage for {pid}")
        self.pending = unexplained
        self.owned_parents.update({(pid, row["start_ticks"]): (row["ppid"], rows[row["ppid"]]["start_ticks"])
                                   for pid, row in rows.items() if pid != os.getpid()})
        for pid, witness in exiting.items():
            self.retired.append([pid, witness["start_ticks"]])
            self.known.pop(pid).close()
        return rows, sorted(first), sorted(second), sorted(unexplained), gone_tail, list(exiting.values())

    def sample(self, work, backing, expected_claim, *, check_holder=True):
        if check_holder:
            self.holder.check()
        self.validate(check_holder)
        rows, first, second, unsettled, departed, exits = self.process_rows()
        charged = self.stock.integer(self.path / "memory.current")
        swap = self.stock.integer(self.path / "memory.swap.current")
        events = self.stock.cgroup_events(self.path / "memory.events")
        return dict(processes=rows, members_before=first, members_after=second, new_at_tail=unsettled,
                    tail_absent_before_identification=departed, verified_exits=exits,
                    memory_current_bytes=charged, memory_peak_bytes=self.stock.integer(self.path / "memory.peak"),
                    cpu_quota_chain=self.cpu_chain, memory_max_bytes=MEMORY, swap_max_bytes=0,
                    swap_bytes=swap, memory_events=events, **capacity(work, backing, expected_claim, charged))

    def validate_sample(self, sample):
        require(sample["swap_bytes"] == 0 and MEMORY - sample["memory_current_bytes"] >= 384 * MIB
                and sample["memory_events"] == self.memory_events, "Live scope headroom, swap or memory events changed")
        validate_capacity(sample)


def append(stream, kind, **fields):
    stream.write(json.dumps(dict(event=kind, utc_ns=time_ns(), monotonic_s=monotonic(), **fields),
                            sort_keys=True, allow_nan=False) + "\n")
    stream.flush()


def signal_original(child, group, stock):
    if child.exited():
        return False
    require(child.matches() and stock.member_group(child.pid) == group and child.matches(),
            "Original cooperative cancellation target changed scope or generation")
    try:
        signal.pidfd_send_signal(child.fd, signal.SIGINT)
    except ProcessLookupError:
        require(child.exited(), "Cancellation target disappeared without pidfd exit")
        return False
    return True


def record_adopted_waits(stream, hold):
    while True:
        try:
            adopted_pid, status = os.waitpid(-1, os.WNOHANG)
        except ChildProcessError:
            return hold, True
        if not adopted_pid:
            return hold, False
        returncode = os.waitstatus_to_exitcode(status)
        append(stream, "adopted_wait", pid=adopted_pid, wait_status=status, returncode=returncode)
        if returncode and hold is None:
            hold = f"Adopted process {adopted_pid} did not wait cleanly (exit {returncode})"
            append(stream, "held", reason=hold)


def run(args):
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    require(command and Path(command[0]).is_absolute() and 0 <= args.claim_mib <= 8960 and args.window_s > 0,
            "Supply a fixed absolute executable, phase clock and reviewed memory claim")
    require(not os.geteuid() == 0 and os.sched_getaffinity(0) == CPU_MASK, "Require the unprivileged bound Linux mask")
    require(all(os.environ.get(key) == "1" for key in THREAD_LIMITS), "All math thread ceilings must be set to one")
    work = args.work.resolve(strict=True)
    backing = args.backing.resolve(strict=True)
    output = args.output.resolve()
    require(output.parent.stat().st_dev == work.stat().st_dev and backing.stat().st_dev != work.stat().st_dev,
            "Operation evidence must use the live ext4 device and a distinct backing-volume check")
    require(subprocess.check_output(["/usr/bin/findmnt", "-n", "-o", "FSTYPE", "-T", str(work)], text=True).strip()
            == "ext4", "The workload directory requires ext4")
    holder = Holder(args.common, args.owner, args.holder_pid, args.holder_start_ticks)
    output.mkdir(mode=0o700)
    scope = Scope(stock_module(), holder, args.unit, args.cpu_quota)
    require(scope.read_members() == {os.getpid()}, "Transient scope contains additional initial processes")
    claim = args.claim_mib * MIB
    interrupted = None

    def stop(signum, _frame):
        nonlocal interrupted
        interrupted = signum

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    deadline = monotonic() + args.window_s
    ledger = output / "observations.jsonl"
    with ledger.open("x", encoding="utf-8") as stream:
        initial = scope.sample(work, backing, claim)
        append(stream, "entry", **initial)
        scope.validate_sample(initial)
        read_gate, write_gate = os.pipe()
        pid = os.fork()
        if pid == 0:
            os.close(write_gate)
            stream.close()
            try:
                if os.read(read_gate, 1) == b"G":
                    os.close(read_gate)
                    os.chdir(work)
                    os.execv(command[0], command)
            finally:
                os._exit(125)
        os.close(read_gate)
        hold = None
        child = None
        try:
            original = identity(pid)
            require(original is not None, "The gated child disappeared before it could be bound")
            child = Process(pid, original[0])
            ready = scope.sample(work, backing, claim)
            append(stream, "waiting", **ready)
            scope.validate_sample(ready)
            require(set(ready["processes"]) == {pid, os.getpid()} and not ready["new_at_tail"]
                    and child.matches() and not child.exited() and interrupted is None and monotonic() < deadline,
                    "The original waiting child or its admission changed")
            holder.check()
            os.write(write_gate, b"G")
            append(stream, "go", pid=pid, start_ticks=child.ticks, argv=command)
        except (OSError, ValueError, TypeError) as error:
            hold = str(error)
            append(stream, "held_before_go", reason=hold)
        finally:
            os.close(write_gate)

        if child is None:
            original_wait = os.waitpid(pid, 0)[1]
            append(stream, "unbound_wait", pid=pid, wait_status=original_wait)
            raise ValueError("Original pidfd was not armed before application admission")

        signalled = False
        original_wait = None
        while True:
            try:
                sample = scope.sample(work, backing, claim if original_wait is None else 0, check_holder=hold is None)
                append(stream, "resource", **sample)
                scope.validate_sample(sample)
            except (OSError, ValueError, TypeError) as error:
                sample = None
                if hold is None:
                    hold = str(error)
                    append(stream, "held", reason=hold)
            if interrupted is not None or monotonic() >= deadline:
                if hold is None:
                    hold = "Operator requested cancellation" if interrupted is not None else "Approved phase clock expired"
                    append(stream, "held", reason=hold)
            if hold is not None and not signalled:
                try:
                    sent = signal_original(child, scope.group, scope.stock)
                except (OSError, ValueError) as error:
                    append(stream, "cancel_target_held", reason=str(error))
                    sent = False
                append(stream, "cooperative_cancel", pid=pid, start_ticks=child.ticks, sent=sent)
                signalled = True
            if original_wait is None and child.exited():
                original_wait = os.waitpid(pid, 0)[1]
                append(stream, "original_wait", pid=pid, start_ticks=child.ticks, wait_status=original_wait,
                       returncode=os.waitstatus_to_exitcode(original_wait))
            if original_wait is not None:
                hold, children_exhausted = record_adopted_waits(stream, hold)
                if children_exhausted and scope.read_members() == {os.getpid()} and all(
                    proc.pid == os.getpid() or proc.exited() for proc in scope.known.values()
                ):
                    try:
                        final = scope.sample(work, backing, 0, check_holder=hold is None)
                        scope.validate_sample(final)
                        require(final["members_after"] == [os.getpid()] and not scope.pending,
                                "Unexpected member during final scope check")
                        append(stream, "exit", **final)
                    except (OSError, ValueError, TypeError) as error:
                        hold = hold or str(error)
                        append(stream, "exit_held", reason=str(error))
                    break
            sleep(1)
        os.fsync(stream.fileno())

    with ledger.open("rb") as stream:
        ledger_sha256 = file_digest(stream, "sha256").hexdigest()
    record(output / "terminal.json", dict(boot_id=BOOT.read_text().strip(), unit=args.unit,
           invocation=scope.invocation, cgroup=scope.group, cgroup_id=scope.cgroup_id, hold=hold,
           holder_pid=args.holder_pid, holder_start_ticks=args.holder_start_ticks,
           process_generations=sorted(scope.seen | {(pid, child.ticks)}), original_pid=pid,
           original_wait=original_wait, returncode=os.waitstatus_to_exitcode(original_wait), cpu_quota=args.cpu_quota,
           retired_pidfds=scope.retired,
           observations_sha256=ledger_sha256))
    return int(hold is not None or original_wait != 0)


def verify_closure(args):
    root = args.output.resolve(strict=True)
    terminal_path = root / "terminal.json"
    payload = terminal_path.read_bytes()
    saved = json.loads(payload)
    require(saved["boot_id"] == BOOT.read_text().strip(), "Closure must use the original Linux boot")
    holder = Holder(args.common, args.owner, saved["holder_pid"], saved["holder_start_ticks"])
    holder.check()
    with (root / "observations.jsonl").open("rb") as stream:
        require(file_digest(stream, "sha256").hexdigest() == saved["observations_sha256"],
                "The retained scope observation ledger changed")
    expected = int(saved["hold"] is not None or saved["original_wait"] != 0)
    require(args.unit_wait == expected, "Original attached systemd-run wait disagrees with the in-scope receipt")
    group = CGROUP / saved["cgroup"].lstrip("/")
    require(not group.exists(), "Original cgroup was not removed")
    for pid, ticks in saved["process_generations"]:
        current = identity(pid)
        require(current is None or current[0] != ticks, f"Original generation still exists for PID {pid}")
    holder.check()
    record(root / "closure.json", dict(status="clear", operation_succeeded=expected == 0,
           terminal_sha256=sha256(payload).hexdigest(), unit_wait=args.unit_wait, utc_ns=time_ns()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    inside = commands.add_parser("run")
    outside = commands.add_parser("verify-closure")
    for target in (inside, outside):
        target.add_argument("--common", type=Path, required=True)
        target.add_argument("--owner", required=True)
        target.add_argument("--output", type=Path, required=True)
    for field in ("holder-pid", "holder-start-ticks", "claim-mib", "window-s"):
        inside.add_argument(f"--{field}", type=int, required=True)
    for field in ("work", "backing"):
        inside.add_argument(f"--{field}", type=Path, required=True)
    inside.add_argument("--unit", required=True)
    inside.add_argument("--cpu-quota", type=int, choices=(1, 8), default=8,
                        help="Use eight CPU equivalents for the trial or one for the approved build only")
    inside.add_argument("command", nargs=argparse.REMAINDER)
    outside.add_argument("--unit-wait", type=int, required=True)
    args = parser.parse_args()
    require(sys.platform == "linux", "Use the verified Linux/WSL operator")
    try:
        if args.mode == "run":
            return run(args)
        verify_closure(args)
    except (OSError, ValueError, TypeError) as error:
        parser.exit(2, f"B06 trial operation held. {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
