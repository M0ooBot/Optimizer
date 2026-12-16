"""Sample Linux process-tree RSS and host signals from outside the measured client."""

from argparse import ArgumentParser
from dataclasses import dataclass
import json
from math import isfinite
import os
from pathlib import Path
import re
import signal
import sys
from threading import Event
from time import monotonic_ns, time_ns


MIB = 2 ** 20
NS = 10 ** 9
SCHEMA = "fw-m9-resource-sample-v1"
CLAIMS_SCHEMA = "fw-m9-unused-claims-v1"


@dataclass(frozen=True, order=True)
class Identity:
    pid: int
    start_ticks: int

    def as_dict(self):
        return dict(pid=self.pid, start_ticks=self.start_ticks)


@dataclass(frozen=True)
class Stat:
    identity: Identity
    parent_pid: int
    state: str


def stat_text(text):
    # The comm field can include spaces or parentheses. It is never retained.
    left, sep, fields = text.rstrip("\n").rpartition(") ")
    pid, opening, _ = left.partition(" (")
    rest = fields.split()
    if not sep or not opening or len(rest) <= 19:
        raise ValueError("Incomplete proc stat")
    identity = Identity(int(pid), int(rest[19]))
    parent = int(rest[1])
    if identity.pid < 1 or identity.start_ticks < 0 or parent < 0:
        raise ValueError("Invalid proc stat identity")
    return Stat(identity, parent, rest[0])


def process_stat(proc, pid):
    entry = stat_text((proc / str(pid) / "stat").read_text(encoding="utf-8", errors="replace"))
    if entry.identity.pid != pid:
        raise ValueError("Proc stat PID disagrees with its directory")
    return entry


def optional_text(path):
    try:
        return path.read_text(encoding="ascii")
    except (OSError, UnicodeError):
        return None


def key_kib(text, key):
    if text is None:
        return None
    match = re.search(rf"^{re.escape(key)}:\s*(\d+)\s+kB$", text, flags=re.M)
    return int(match[1]) if match else None


def cpu_ranges(text):
    if text is None:
        return None
    field = re.search(r"^Cpus_allowed_list:\s*([0-9,\-]+)$", text, flags=re.M)
    if not field:
        return None
    ranges = []
    for item in field[1].split(","):
        bounds = item.split("-")
        if len(bounds) > 2 or any(not value.isdigit() for value in bounds):
            return None
        start, end = int(bounds[0]), int(bounds[-1])
        if start > end or (ranges and ranges[-1][1] >= start):
            return None
        ranges.append([start, end])
    return ranges


def number(path, *, nonnegative=True):
    text = optional_text(path)
    if text is None:
        return None
    try:
        value = int(text.strip())
    except ValueError:
        return None
    return value if value >= 0 or not nonnegative else None


def pressure(proc):
    out = {}
    for resource in ("cpu", "memory", "io"):
        body = optional_text(proc / "pressure" / resource)
        rows = {}
        for line in (body or "").splitlines():
            name, _, data = line.partition(" ")
            if name not in ("some", "full"):
                continue
            try:
                fields = dict(item.split("=", 1) for item in data.split())
                values = {key: float(fields[key]) for key in ("avg10", "avg60", "avg300")}
                total = int(fields["total"])
                if total >= 0 and all(isfinite(v) and 0 <= v <= 100 for v in values.values()):
                    rows[name] = dict(**values, total_us=total)
            except (KeyError, ValueError):
                continue
        out[resource] = {name: rows.get(name) for name in ("some", "full")}
    return out


def optional_children(path):
    try:
        return list(path.iterdir())
    except OSError:
        return None


def host(proc, sys_root, rows):
    available = key_kib(optional_text(proc / "meminfo"), "MemAvailable")
    frequencies = {}
    # Read actual CPU entries, so malformed or sparse ranges never allocate an expanded list.
    cpu_root = sys_root / "devices/system/cpu"
    affinity = [item for row in rows for item in row["affinity_cpu_ranges"] or []]
    for entry in optional_children(cpu_root) or []:
        match = re.fullmatch(r"cpu(\d+)", entry.name)
        if match and any(low <= int(match[1]) <= high for low, high in affinity):
            frequencies[match[1]] = number(entry / "cpufreq/scaling_cur_freq")
    thermal = {}
    for entry in optional_children(sys_root / "class/thermal") or []:
        if re.fullmatch(r"thermal_zone\d+", entry.name):
            thermal[entry.name] = number(entry / "temp", nonnegative=False)
    return dict(available_mib=available / 1024 if available is not None else None, pressure=pressure(proc),
                cpu_frequency_khz=frequencies or None, thermal_milli_celsius=thermal or None,
                frequency_affinity_complete=bool(rows) and all(row["affinity_cpu_ranges"] is not None for row in rows))


def claims_at(path, now, max_age_ns, roots):
    if path is None:
        return dict(state="unavailable", unused_mib=None, age_ns=None)
    try:
        record = json.loads(path.read_bytes())
    except (OSError, UnicodeError, ValueError):
        return dict(state="unreadable", unused_mib=None, age_ns=None)
    if not isinstance(record, dict) or record.get("schema") != CLAIMS_SCHEMA or record.get("complete") is not True:
        return dict(state="unverified", unused_mib=None, age_ns=None)
    if record.get("roots") != [root.as_dict() for root in roots]:
        return dict(state="different_roots", unused_mib=None, age_ns=None)
    received, amount = record.get("monotonic_ns"), record.get("unused_claims_mib")
    if (type(received) is not int or received < 0 or type(amount) not in (int, float)
            or not isfinite(amount) or amount < 0):
        return dict(state="invalid", unused_mib=None, age_ns=None)
    age = now - received
    if age < 0 or age > max_age_ns:
        return dict(state="outside_sample_window", unused_mib=None, age_ns=age)
    return dict(state="observed", unused_mib=amount, age_ns=age)


class TreeSampler:
    def __init__(self, roots, *, proc=Path("/proc"), sys_root=Path("/sys"), budget_mib=12288):
        if (not roots or any(item.pid < 1 or item.start_ticks < 0 for item in roots)
                or len({item.pid for item in roots}) != len(roots) or budget_mib <= 0):
            raise ValueError("Specify distinct process roots and a positive memory budget")
        self.roots = tuple(sorted(roots))
        self.proc = proc
        self.sys_root = sys_root
        self.budget_mib = budget_mib
        self.tracked = set(roots)

    def sample(self, *, started_ns, claims=None):
        scanned, missing, unreadable = {}, set(), set()
        entries = optional_children(self.proc)
        for entry in entries or []:
            if not re.fullmatch(r"[1-9][0-9]*", entry.name):
                continue
            pid = int(entry.name)
            try:
                scanned[pid] = process_stat(self.proc, pid)
            except (FileNotFoundError, ProcessLookupError):
                missing.add(pid)
            except (OSError, ValueError):
                unreadable.add(pid)

        root_status = {}
        for root in self.roots:
            current = scanned.get(root.pid)
            root_status[root] = ("unobserved" if entries is None or root.pid in unreadable or root.pid in missing
                                 else "absent" if current is None
                                 else "changed" if current.identity != root else "present")
        linked = {}
        unbound_edges = set()
        for pid, child in scanned.items():
            parent = scanned.get(child.parent_pid)
            if parent is None:
                continue
            if candidate_order(parent, child):
                linked.setdefault(parent.identity, []).append(child.identity)
            else:
                unbound_edges.add(parent.identity)
                unbound_edges.add(child.identity)
        active_tracked = {entry.identity for entry in scanned.values() if entry.identity in self.tracked}
        selected = set(active_tracked)
        queue = list(active_tracked)
        while queue:
            for child in linked.get(queue.pop(), ()):
                if child not in selected:
                    selected.add(child)
                    queue.append(child)
        root_reachable = {root for root in self.roots if root in selected}
        queue = list(root_reachable)
        while queue:
            for child in linked.get(queue.pop(), ()):
                if child not in root_reachable:
                    root_reachable.add(child)
                    queue.append(child)
        self.tracked.update(selected)

        rows = []
        for identity in sorted(selected):
            first = scanned[identity.pid]
            status = optional_text(self.proc / str(identity.pid) / "status")
            try:
                current = process_stat(self.proc, identity.pid)
                verified = current.identity == first.identity and current.parent_pid == first.parent_pid
            except (OSError, ValueError):
                verified = False
            rss_kib = key_kib(status, "VmRSS") if verified else None
            if rss_kib is None and verified and current.state == "Z":
                rss_kib = 0
            affinity = cpu_ranges(status) if verified else None
            rows.append(dict(**identity.as_dict(), parent_pid=first.parent_pid if verified else None, rss_kib=rss_kib,
                             affinity_cpu_ranges=affinity, identity_verified=verified,
                             relation="root" if identity in self.roots else
                             "descendant" if identity in root_reachable else "previously_seen_descendant"))

        roots_present = all(status == "present" for status in root_status.values())
        scan_complete = entries is not None and not missing and not unreadable and not (unbound_edges & selected)
        known = [row["rss_kib"] for row in rows if row["rss_kib"] is not None]
        complete = roots_present and scan_complete and len(known) == len(rows)
        subtotal = sum(known) / 1024 if known else None
        rss = subtotal if complete else None
        claims = claims if claims is not None else dict(state="unavailable", unused_mib=None, age_ns=None)
        unused = claims["unused_mib"]
        return dict(record="sample", started_monotonic_ns=started_ns, roots=[
                        dict(**identity.as_dict(), state=status) for identity, status in root_status.items()],
                    processes=rows, scan_complete=scan_complete, vanished_during_scan=len(missing),
                    unreadable_during_scan=len(unreadable), inconsistent_link_count=len(unbound_edges & selected),
                    complete_sample=complete, known_rss_subtotal_mib=subtotal, sampled_tree_rss_mib=rss,
                    budget_minus_rss_mib=None if rss is None else self.budget_mib - rss,
                    budget_minus_rss_and_unused_claims_mib=None if rss is None or unused is None
                    else self.budget_mib - rss - unused, unused_claims=claims, host=host(self.proc, self.sys_root, rows))


def candidate_order(parent, child):
    return parent.identity != child.identity and parent.identity.start_ticks <= child.identity.start_ticks


def summarize(samples, *, from_ns=None, to_ns=None):
    selected = [row for row in samples if (from_ns is None or row["started_monotonic_ns"] >= from_ns)
                and (to_ns is None or row["finished_monotonic_ns"] <= to_ns)]
    starts = [row["started_monotonic_ns"] for row in selected]
    gaps = [b - a for a, b in zip(starts, starts[1:])]

    def observed(name):
        return [row[name] for row in selected if row[name] is not None]

    return dict(samples=len(selected), complete_samples=sum(row["complete_sample"] for row in selected),
                unknown_affinity_samples=sum(any(proc["affinity_cpu_ranges"] is None for proc in row["processes"])
                                             for row in selected),
                samples_with_claim_adjusted_headroom=len(observed("budget_minus_rss_and_unused_claims_mib")),
                missed_scheduled_samples=sum(row["cadence_slots_missed"] for row in selected),
                longest_sample_duration_ns=max((row["finished_monotonic_ns"] - row["started_monotonic_ns"]
                                                for row in selected), default=None),
                largest_start_gap_ns=max(gaps, default=None),
                latest_sample_before_window_end_ns=None if to_ns is None or not selected
                else to_ns - selected[-1]["finished_monotonic_ns"],
                earliest_sample_after_window_start_ns=None if from_ns is None or not selected else starts[0] - from_ns,
                peak_sampled_tree_rss_mib=max(observed("sampled_tree_rss_mib"), default=None),
                peak_known_rss_subtotal_mib=max(observed("known_rss_subtotal_mib"), default=None),
                minimum_sampled_headroom_mib=min(observed("budget_minus_rss_mib"), default=None),
                minimum_claim_adjusted_headroom_mib=min(observed("budget_minus_rss_and_unused_claims_mib"), default=None),
                minimum_sampled_host_available_mib=min((row["host"]["available_mib"] for row in selected
                                                        if row["host"]["available_mib"] is not None), default=None))


def root_identity(spec, proc):
    match = re.fullmatch(r"([1-9][0-9]*)(?::([0-9]+))?", spec)
    if not match:
        raise ValueError("Use root PID or PID:START_TICKS")
    observed = process_stat(proc, int(match[1])).identity
    if match[2] is not None and observed.start_ticks != int(match[2]):
        raise ValueError("Requested root PID start time does not match")
    return observed


def capture(args):
    if not sys.platform.startswith("linux"):
        raise ValueError("Live process-tree sampling requires Linux")
    if not isfinite(args.interval) or args.interval <= 0 or args.interval * NS < 1:
        raise ValueError("Sampling interval must be finite and positive")
    if not isfinite(args.claim_max_age) or args.claim_max_age < 0:
        raise ValueError("Claim maximum age must be finite and nonnegative")
    interval_ns = int(args.interval * NS)
    proc = Path("/proc")
    sampler = TreeSampler([root_identity(spec, proc) for spec in args.root], budget_mib=args.budget_mib)
    stopped = Event()

    def stop(*_):
        stopped.set()

    for kind in (signal.SIGINT, signal.SIGTERM):
        signal.signal(kind, stop)

    def write(stream, value):
        stream.write(json.dumps(value, sort_keys=True, allow_nan=False) + "\n")
        stream.flush()

    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        write(stream, dict(record="header", schema=SCHEMA, interval_ns=interval_ns, budget_mib=args.budget_mib,
                           roots=[root.as_dict() for root in sampler.roots], monotonic_origin_ns=monotonic_ns(),
                           utc_origin_ns=time_ns(), observer_affinity_cpus=sorted(os.sched_getaffinity(0))))
        rows = []
        scheduled = monotonic_ns()
        missed = 0
        state = "observer_stopped"
        while not stopped.is_set():
            started = monotonic_ns()
            claims = claims_at(args.unused_claims, started, int(args.claim_max_age * NS), sampler.roots)
            row = sampler.sample(started_ns=started, claims=claims)
            finished = monotonic_ns()
            row.update(finished_monotonic_ns=finished, scheduled_monotonic_ns=scheduled,
                       cadence_slots_missed=missed,
                       previous_start_gap_ns=started - rows[-1]["started_monotonic_ns"] if rows else None)
            inside = any(process["pid"] == os.getpid() for process in row["processes"])
            row["observer_in_sampled_tree"] = inside
            if inside:
                row.update(complete_sample=False, sampled_tree_rss_mib=None, budget_minus_rss_mib=None,
                           budget_minus_rss_and_unused_claims_mib=None)
            rows.append(dict(row, host={"available_mib": row["host"]["available_mib"]}))
            write(stream, row)
            if inside:
                state = "observer_in_sampled_tree"
                break
            if not row["processes"] and row["scan_complete"] and all(root["state"] != "present" for root in row["roots"]):
                state = "tracked_processes_absent"
                break
            scheduled += interval_ns
            delay = scheduled - monotonic_ns()
            missed = (max(0, -delay) + interval_ns - 1) // interval_ns
            scheduled += missed * interval_ns
            stopped.wait(max(0, scheduled - monotonic_ns()) / NS)
        write(stream, dict(record="end", state=state, **summarize(rows)))


def read_capture(path):
    contents = path.read_bytes()
    lines = contents.splitlines()
    truncated = bool(lines) and not contents.endswith(b"\n")
    if truncated:
        lines.pop()
    rows = [json.loads(line) for line in lines]
    if not rows or rows[0].get("schema") != SCHEMA or rows[0].get("record") != "header":
        raise ValueError("Capture is missing the resource sample header")
    final = rows[-1]["record"] == "end"
    samples = rows[1:-1] if final else rows[1:]
    previous = 0
    for sample in samples:
        start, finish = sample["started_monotonic_ns"], sample["finished_monotonic_ns"]
        if sample["record"] != "sample" or type(start) is not int or type(finish) is not int or not previous <= start <= finish:
            raise ValueError("Capture sample clock or record order is invalid")
        previous = finish
    return samples, rows[-1].get("state") if final else None, truncated


def main():
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    live = commands.add_parser("capture")
    live.add_argument("--root", action="append", required=True)
    live.add_argument("--output", type=Path, required=True)
    live.add_argument("--interval", type=float, default=.5)
    live.add_argument("--budget-mib", type=int, default=12288)
    live.add_argument("--unused-claims", type=Path)
    live.add_argument("--claim-max-age", type=float, default=1.)
    review = commands.add_parser("summarize")
    review.add_argument("capture", type=Path)
    review.add_argument("--from-ns", type=int)
    review.add_argument("--to-ns", type=int)
    args = parser.parse_args()
    if args.command == "capture":
        capture(args)
        return
    rows, state, truncated = read_capture(args.capture)
    if args.from_ns is not None and args.to_ns is not None and args.from_ns > args.to_ns:
        raise ValueError("Observation window ends before it starts")
    data = summarize(rows, from_ns=args.from_ns, to_ns=args.to_ns)
    data.update(final_recorded=state is not None, observer_end_state=state, truncated_final_line=truncated)
    print(json.dumps(data, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
