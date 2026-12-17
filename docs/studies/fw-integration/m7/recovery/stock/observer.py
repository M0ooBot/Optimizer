"""Observe one trusted developmental user service from outside. No signalling or cgroup writes."""

import argparse
import os
from pathlib import Path, PurePosixPath
import resource
import subprocess
from time import monotonic_ns, sleep
from importlib.util import module_from_spec, spec_from_file_location


SPEC = spec_from_file_location("stock_supervisor_observer_contract", Path(__file__).with_name("supervisor.py"))
stock = module_from_spec(SPEC)
SPEC.loader.exec_module(stock)
CGROUP = Path("/sys/fs/cgroup")
FIELDS = ("Id", "InvocationID", "ControlGroup", "MainPID", "Delegate", "KillMode", "ActiveState", "Transient", "Restart")
INTERVAL = 1


class InactiveUnit(stock.SupervisorError):
    """The queried unit is shutting down or inactive with no main PID."""


def unit_state(unit):
    received = subprocess.check_output(("/usr/bin/systemctl", "--user", "--no-pager", "show",
                                        *(f"--property={key}" for key in FIELDS), "--", unit),
                                       timeout=3, text=True)
    pairs = [line.split("=", 1) for line in received.splitlines()]
    value = dict(pairs)
    stock.must(len(pairs) == len(FIELDS) and set(value) == set(FIELDS) and value["Id"] == unit,
               "Unexpected transient service response")
    if value["ActiveState"] in {"inactive", "deactivating"} and value["MainPID"] == "0":
        raise InactiveUnit("Trusted observer requires the unique active transient service policy")
    stock.must(value["Delegate"] == "no" and value["KillMode"] == "process"
               and value["ActiveState"] == "active" and value["Transient"] == "yes" and value["Restart"] == "no",
               "Trusted observer requires the unique active transient service policy")
    return value


def process_identity(pid):
    current = stock.live_process(pid)
    stock.must(current is not None and current[0] > 0 and current[1] != "Z", "Observed process no longer live")
    return {"pid": pid, "start_ticks": current[0]}


def read_members(path):
    return {int(pid) for pid in (path / "cgroup.procs").read_text().split()}


def scope_limits(path, device, inode, affinity_policy=None):
    info = path.stat()
    stock.must(path.resolve(strict=True) == path and (info.st_dev, info.st_ino) == (device, inode)
               and not any(node.is_dir() for node in path.iterdir())
               and stock.integer(path / "memory.max") == stock.MEMORY
               and stock.integer(path / "memory.swap.max") == 0,
               "Observed cgroup identity, children or memory limits changed")
    stock.verify_cpuset(path, affinity_policy)


def record_member(pid, group):
    try:
        path = Path(f"/proc/{pid}/stat")
        first = path.read_text().rsplit(")", 1)[1].split()
        observed = stock.member_group(pid)
        last = path.read_text().rsplit(")", 1)[1].split()
        if first[19] == last[19] and first[1] == last[1] and observed == group:
            return {"start_ticks": int(first[19]), "ppid": int(first[1])}
    except (FileNotFoundError, ProcessLookupError):
        return None
    return None


def watch_members(path, binding, known):
    group = binding["group"]
    root = binding["supervisor"]
    rows = {pid: row for pid in read_members(path) if (row := record_member(pid, group)) is not None}
    still = read_members(path)
    if binding.get("affinity_policy") == stock.TASKSET_POLICY:
        # New or briefly unreadable members get bounded, fresh identity observations.
        for _ in range(2):
            missing = still - rows.keys()
            if not missing:
                break
            rows.update((pid, row) for pid in missing if (row := record_member(pid, group)) is not None)
            still = read_members(path)
        stock.must(not still - rows.keys(), "Observed live scope member could not be identified")
    rows = {pid: row for pid, row in rows.items() if pid in still}
    owned = stock.own_lineage(rows, known, (root["pid"], root["start_ticks"]))
    known.update((pid, rows[pid]["start_ticks"]) for pid in owned)
    unknown = [{"pid": pid, "start_ticks": rows[pid]["start_ticks"]} for pid in sorted(rows.keys() - owned)]
    escaped = []
    for pid, ticks in tuple(known):
        if pid in rows:
            continue
        identity = {"pid": pid, "start_ticks": ticks}
        try:
            if not stock.identity_live(identity):
                known.remove((pid, ticks))
            elif stock.member_group(pid) != group and stock.identity_live(identity):
                escaped.append(identity)
        except (FileNotFoundError, ProcessLookupError):
            continue
    affinity = {}
    if binding.get("affinity_policy") == stock.TASKSET_POLICY:
        for pid, row in rows.items():
            try:
                affinity[str(pid)] = stock.locked_threads(pid, set(stock.CPUS), binding["supervisor_affinity_filters"],
                                                          start_ticks=row["start_ticks"])
            except (FileNotFoundError, ProcessLookupError):
                if stock.identity_live({"pid": pid, "start_ticks": row["start_ticks"]}):
                    raise
    return unknown, escaped, affinity


def monitor_memory(path):
    status = Path("/proc/self/status").read_text().splitlines()
    values = {line.split(":", 1)[0]: int(line.split()[1]) * 1024
              for line in status if line.startswith(("VmRSS:", "VmHWM:"))}
    try:
        peak = stock.integer(path / "memory.peak")
    except FileNotFoundError:
        peak = None
    return {"observer_rss_bytes": values.get("VmRSS"), "observer_peak_rss_bytes": values.get("VmHWM"),
            "query_completed_peak_rss_bytes": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss * 1024,
            "scope_memory_current_bytes": stock.integer(path / "memory.current"), "scope_memory_peak_bytes": peak}


def watch_sample(unit, path, binding, baseline, known):
    try:
        live = unit_state(unit)
    except (InactiveUnit, subprocess.CalledProcessError) as error:
        if binding.get("affinity_policy") == stock.TASKSET_POLICY and not stock.identity_live(binding["supervisor"]):
            raise ProcessLookupError from error
        raise
    stock.must((live["InvocationID"], live["ControlGroup"], live["MainPID"]) ==
               (binding["invocation_id"], binding["group"], str(binding["supervisor"]["pid"])),
               "Systemd unit invocation, cgroup or main PID changed")
    scope_limits(path, binding["cgroup_device"], binding["cgroup_inode"], binding.get("affinity_policy"))
    stock.must(stock.member_group(binding["observer"]["pid"]) != binding["group"]
               and os.sched_getaffinity(0) == {binding["observer_cpu"]}
               and stock.identity_live(binding["holder"])
               and stock.member_group(binding["holder"]["pid"]) != binding["group"],
               "Holder identity or external observation scope changed")
    events = stock.cgroup_events(path / "memory.events")
    stock.must(not any(events.get(key, 0) - baseline.get(key, 0) for key in stock.LIMIT_EVENTS)
               and stock.integer(path / "memory.swap.current") == 0, "Observed swap, memory charge limit or OOM event")
    unknown, escaped, affinity = watch_members(path, binding, known)
    sample = {"unknown": unknown, "escaped": escaped, "memory_events": events, **monitor_memory(path)}
    if binding.get("affinity_policy") == stock.TASKSET_POLICY:
        quota = stock.cpu_bandwidth(path)
        stock.must(quota == binding["cpu_bandwidth"], "Observed effective CPU quota chain changed")
        independent = stock.locked_threads(binding["observer"]["pid"], {binding["observer_cpu"]},
                                           binding["observer_affinity_filters"],
                                           start_ticks=binding["observer"]["start_ticks"])
        if str(binding["supervisor"]["pid"]) not in affinity:
            if not stock.identity_live(binding["supervisor"]):
                raise ProcessLookupError
            raise stock.SupervisorError("Supervisor thread affinity was not observed")
        sample.update(affinity_policy=stock.TASKSET_POLICY, cpu_bandwidth=quota,
                      thread_affinity={"observer": independent, "scope_members": affinity})
    return sample


def publish_watch(root, ledger, pin, issue, details):
    row = {"schema": stock.OBSERVER_WATCH, "admission_sha256": pin, "at_ns": monotonic_ns(),
           "status": "observed" if issue is None else "held", "issue": issue, **details}
    raw = stock.preflight.canonical(row)
    ledger.write(raw)
    ledger.flush()
    staged = root / ".watch.pending"
    stock.preflight.write_json(staged, row)
    os.replace(staged, root / "watch.json")


def closure(root, path, binding, pin, known, baseline, issue):
    terminal = Path(binding["output"]) / "supervisor-receipt.json"
    supervisor = binding["supervisor"]
    remaining = []
    unknown = []
    terminal_sha = None
    try:
        stock.must(not stock.identity_live(supervisor), "Observer stopped before the supervisor exited")
        remaining.extend(pid for pid, ticks in known if stock.identity_live({"pid": pid, "start_ticks": ticks}))
        if path.exists():
            scope_limits(path, binding["cgroup_device"], binding["cgroup_inode"], binding.get("affinity_policy"))
            if binding.get("affinity_policy") == stock.TASKSET_POLICY:
                stock.must(stock.cpu_bandwidth(path) == binding["cpu_bandwidth"], "Final effective CPU quota chain changed")
            unknown = sorted(read_members(path))
            events = stock.cgroup_events(path / "memory.events")
            stock.must(not any(events.get(key, 0) - baseline.get(key, 0) for key in stock.LIMIT_EVENTS)
                       and stock.integer(path / "memory.swap.current") == 0, "Observed final swap, memory limit or OOM event")
        stock.must(not remaining and not unknown, "Observed scope or known process survives")
        stock.must(stock.identity_live(binding["holder"]) and
                   stock.member_group(binding["holder"]["pid"]) != binding["group"], "Holder lost before observer closure")
        stock.must(terminal.resolve(strict=True) == terminal and terminal.is_file(),
                   "Supervisor terminal receipt is missing or unsafe")
        terminal_sha = stock.preflight.checksum(terminal)
        receipt = stock.preflight.read_json(terminal, terminal_sha, exact=True)
        result = receipt["result"]
        stock.must(receipt["schema"] == stock.REPORT and receipt["resource_profile"] == stock.TRUSTED_PROFILE
                   and receipt["observer"]["admission_sha256"] == pin and result["status"] == "completed"
                   and receipt["observer"].get("affinity_policy") == binding.get("affinity_policy")
                   and (binding.get("affinity_policy") != stock.TASKSET_POLICY or receipt.get("timing_eligible") is False)
                   and result["cleanup_verified"] is True
                   and result["final_resource_sample"]["independent_observer"]["admission_sha256"] == pin,
                   "Supervisor terminal receipt is held or has a different observer")
        log = terminal.parent / "supervision.jsonl"
        stock.must(log.resolve(strict=True) == log and log.is_file() and
                   receipt["files"]["supervision.jsonl"] == {"sha256": stock.preflight.checksum(log),
                                                              "bytes": log.stat().st_size},
                   "Supervisor terminal receipt does not own the observation log")
    except (OSError, ValueError, TypeError, KeyError) as error:
        issue = issue or (str(error) if isinstance(error, stock.SupervisorError) else type(error).__name__)
    evidence = {path.name: {"sha256": stock.preflight.checksum(path), "bytes": path.stat().st_size}
                for name in ("admission.json", "observations.jsonl", "watch.json") if (path := root / name).is_file()}
    body = {"schema": stock.OBSERVER_CLOSURE, "admission_sha256": pin, "terminal_path": str(terminal),
            "terminal_sha256": terminal_sha, "processes_remaining": sorted(set(remaining) | set(unknown)),
            "evidence": evidence, "status": "observed_clear" if issue is None else "held", "issue": issue,
            **{key: binding[key] for key in ("unit", "invocation_id", "cgroup_device", "cgroup_inode",
                                             "group", "supervisor", "observer")}, **stock.clocks()}
    if binding.get("affinity_policy") == stock.TASKSET_POLICY:
        body.update({key: binding[key] for key in ("affinity_policy", "affinity_launcher_sha256", "affinity_guard_sha256")})
    return stock.preflight.write_json(root / "closure.json", body), issue is None


def authenticated_waiting_launcher(supervisor, binding):
    launcher = stock.preflight.artifact(binding)
    proc = Path("/proc") / str(supervisor["pid"])
    argv = (proc / "cmdline").read_bytes().split(b"\0")
    interpreter = Path("/usr/bin/python3")
    must_match = [os.fsencode(interpreter), b"-I", b"-B", b"-S", os.fsencode(launcher), b"_waiting-bootstrap"]
    stock.must(launcher.resolve(strict=True) == launcher and argv[:len(must_match)] == must_match
               and (proc / "exe").resolve(strict=True) == interpreter.resolve(strict=True)
               and stock.identity_live(supervisor), "Waiting process does not match the exact reviewed affinity launcher")


def observe(root, unit, output, holder, duration, *, affinity_policy=None, affinity_launcher=None):
    stock.must(os.geteuid() != 0 and stock.UNIT_NAME.fullmatch(unit) and 10 <= duration <= 86400
               and root != output and not root.is_relative_to(output) and not output.is_relative_to(root),
               "Use a nonprivileged external observer with unique unit and disjoint paths")
    stock.preflight.private_path(root, fresh=True)
    stock.preflight.private_path(output, fresh=True)
    cpus = sorted(os.sched_getaffinity(0))
    stock.must(len(cpus) == 1 and cpus[0] in stock.CPUS
               and stock.preflight.filesystem(root.parent) == stock.preflight.filesystem(output.parent),
               "Observer requires one CPU in the reviewed mask and storage on the arm ext4 device")
    stock.must(affinity_policy in (None, stock.TASKSET_POLICY) and
               (affinity_policy == stock.TASKSET_POLICY) == (affinity_launcher is not None),
               "Explicit inherited affinity requires its reviewed waiting launcher")
    self_affinity = stock.lock_taskset(set(cpus)) if affinity_policy == stock.TASKSET_POLICY else None
    direct = unit_state(unit)
    name = direct["ControlGroup"]
    parsed = PurePosixPath(name)
    stock.must(parsed.is_absolute() and parsed.as_posix() == name and ".." not in parsed.parts and parsed.name == unit
               and stock.INVOCATION_ID.fullmatch(direct["InvocationID"]) and direct["InvocationID"] != "0" * 32,
               "Unexpected kernel group path or systemd invocation ID")
    path = CGROUP / name.lstrip("/")
    info = path.stat()
    scope_limits(path, info.st_dev, info.st_ino, affinity_policy)
    supervisor = process_identity(int(direct["MainPID"]))
    observer = process_identity(os.getpid())
    stock.must(len({supervisor["pid"], observer["pid"], holder["pid"]}) == 3
               and stock.identity_live(holder) and stock.member_group(holder["pid"]) != name
               and stock.member_group(observer["pid"]) != name
               and stock.member_group(supervisor["pid"]) == name and read_members(path) == {supervisor["pid"]},
               "Require sole supervisor under observation and live external holder and observer")
    baseline = stock.cgroup_events(path / "memory.events")
    stock.must(not any(baseline.get(key, 0) for key in stock.LIMIT_EVENTS),
               "Trusted transient scope has pre-existing memory limit or OOM events")
    binding = {"schema": stock.OBSERVER_ADMISSION, "unit": unit, "invocation_id": direct["InvocationID"], "group": name,
               "cgroup_device": info.st_dev, "cgroup_inode": info.st_ino, "output": str(output),
               "holder": holder, "supervisor": supervisor, "observer": observer,
               "address_cap_bytes": stock.OBSERVER_ADDRESS_CAP, "observer_cpu": cpus[0]}
    if affinity_policy == stock.TASKSET_POLICY:
        authenticated_waiting_launcher(supervisor, affinity_launcher)
        main_affinity = stock.locked_threads(supervisor["pid"], set(stock.CPUS), 1, start_ticks=supervisor["start_ticks"])
        stock.must(main_affinity["sampled_threads"] == 1 and main_affinity["vanished_threads"] == 0,
                   "Trusted waiting bootstrap must be one locked thread at independent admission")
        binding.update(affinity_policy=affinity_policy, supervisor_affinity_filters=main_affinity["minimum_seccomp_filters"],
                       observer_affinity_filters=self_affinity["minimum_seccomp_filters"],
                       affinity_launcher_sha256=affinity_launcher["sha256"],
                       affinity_guard_sha256=stock.preflight.checksum(Path(stock.__file__)),
                       cpu_bandwidth=stock.cpu_bandwidth(path))
    binding.update(stock.clocks())
    pin = stock.preflight.digest(stock.preflight.canonical(binding))
    known = {(supervisor["pid"], supervisor["start_ticks"])}
    end = monotonic_ns() + duration * stock.NS
    issue = None
    root.mkdir(mode=0o700)
    with (root / "observations.jsonl").open("xb") as ledger:
        details = watch_sample(unit, path, binding, baseline, known)
        stock.must(not details["unknown"] and not details["escaped"], "Unexpected process at independent admission")
        publish_watch(root, ledger, pin, None, details)
        stock.preflight.write_json(root / "admission.json", binding)
        print(pin, flush=True)
        while stock.identity_live(supervisor) and monotonic_ns() < end:
            sleep(INTERVAL)
            if not stock.identity_live(supervisor):
                break
            details = {}
            try:
                details = watch_sample(unit, path, binding, baseline, known)
                if details["unknown"] or details["escaped"]:
                    issue = issue or "Unknown or migrated process observed"
            except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
                if not stock.identity_live(supervisor) and (affinity_policy is None or
                                                             isinstance(error, (FileNotFoundError, ProcessLookupError))):
                    break
                issue = issue or (str(error) if isinstance(error, stock.SupervisorError) else type(error).__name__)
            publish_watch(root, ledger, pin, issue, details)
    return closure(root, path, binding, pin, known, baseline, issue)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("unit")
    parser.add_argument("supervisor_output", type=Path)
    parser.add_argument("--holder-pid", type=int, required=True)
    parser.add_argument("--holder-start-ticks", type=int, required=True)
    parser.add_argument("--timeout-s", type=int, required=True)
    parser.add_argument("--affinity-policy", choices=(stock.TASKSET_POLICY,))
    parser.add_argument("--affinity-launcher", type=Path)
    parser.add_argument("--affinity-launcher-sha256")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        os.environ.update(stock.preflight.THREADS)
        resource.setrlimit(resource.RLIMIT_AS, (stock.OBSERVER_ADDRESS_CAP, stock.OBSERVER_ADDRESS_CAP))
        stock.must((args.affinity_launcher is not None) == (args.affinity_launcher_sha256 is not None),
                   "The waiting launcher path and digest must be supplied together")
        launcher = ({"path": str(args.affinity_launcher), "sha256": args.affinity_launcher_sha256}
                    if args.affinity_launcher is not None else None)
        pin, clean = observe(args.directory, args.unit, args.supervisor_output,
                             {"pid": args.holder_pid, "start_ticks": args.holder_start_ticks}, args.timeout_s,
                             affinity_policy=args.affinity_policy, affinity_launcher=launcher)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Stock observer held ({type(error).__name__}): {error}\n")
    print(pin)
    return 0 if clean else 1


if __name__ == "__main__":
    raise SystemExit(main())
