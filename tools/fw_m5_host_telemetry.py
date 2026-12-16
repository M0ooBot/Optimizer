"""Sample WSL host contention separately from the timed campaign."""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import select
from time import monotonic

import psutil


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def cpu_counters():
    counters = {}
    for line in Path("/proc/stat").read_text().splitlines():
        label, *values = line.split()
        if not label.startswith("cpu") or not label[3:].isdigit():
            continue
        ticks = list(map(int, values[:8]))
        counters[int(label[3:])] = (sum(ticks), sum(ticks[3:5]))
    return counters


def active_fractions(previous, current, cpus):
    fractions = {}
    for cpu in sorted(cpus & previous.keys() & current.keys()):
        before, idle_before = previous[cpu]
        after, idle_after = current[cpu]
        elapsed = after - before
        inactive = idle_after - idle_before
        if elapsed > 0 and 0 <= inactive <= elapsed:
            fractions[str(cpu)] = (elapsed - inactive) / elapsed
    return fractions


def pressure():
    observed = {}
    for resource in ("cpu", "memory", "io"):
        path = Path("/proc/pressure") / resource
        if path.is_file():
            observed[resource] = {}
            for line in path.read_text().splitlines():
                kind, *values = line.split()
                observed[resource][kind] = {
                    key: int(value) if key == "total" else float(value)
                    for key, value in (item.split("=") for item in values)
                }
    return observed


def native_family(name):
    name = name.casefold().removesuffix(".exe")
    if name == "avl" or name.startswith(("avl-", "avl_")):
        return "avl"
    if name.startswith(("flow5", "fw2_flow5")):
        return "flow5"
    if name.startswith("foam") or name.endswith("foam") or name in {
        "blockmesh", "snappyhexmesh", "surfacefeatureextract", "decomposepar", "reconstructpar", "checkmesh",
    }:
        return "openfoam"
    return None


def competing_jobs(campaign, cpus):
    counts = {family: dict(host=0, campaign_cpu_affinity=0, unknown_affinity=0)
              for family in ("avl", "flow5", "openfoam")}
    owned = {campaign.pid, *(child.pid for child in campaign.children(recursive=True))}
    for process in psutil.process_iter(("name", "status")):
        if process.pid in owned or process.info["status"] in (psutil.STATUS_ZOMBIE, psutil.STATUS_DEAD):
            continue
        family = native_family(process.info["name"] or "")
        if family is None:
            continue
        # Recheck ancestry in case a campaign worker spawned after the first snapshot.
        try:
            if any(parent.pid == campaign.pid for parent in process.parents()):
                continue
            affinity = process.cpu_affinity()
        except psutil.NoSuchProcess:
            continue
        except (psutil.AccessDenied, OSError):
            affinity = None
        counts[family]["host"] += 1
        if affinity is None:
            counts[family]["unknown_affinity"] += 1
        elif cpus.intersection(affinity):
            counts[family]["campaign_cpu_affinity"] += 1
    return counts


def emit(stream, **value):
    stream.write(json.dumps(value, sort_keys=True, allow_nan=False) + "\n")
    stream.flush()


def observe(event, name, capture):
    try:
        event[name] = capture()
    except (OSError, ValueError, psutil.Error) as error:
        event.setdefault("errors", {})[name] = type(error).__name__


def monitor(pid, output, cpus, interval, ready=None):
    campaign = psutil.Process(pid)
    descriptor = os.pidfd_open(pid)
    try:
        poll = select.poll()
        poll.register(descriptor, select.POLLIN)
        with output.open("x", encoding="utf-8", newline="\n") as stream:
            emit(stream, event="start", utc=utc_now(), monotonic_s=monotonic(), cpus=sorted(cpus),
                 interval_s=interval)
            previous = {}
            previous_utc = None
            previous_monotonic = None
            while not poll.poll(0):
                event = dict(event="sample", utc=utc_now(), monotonic_s=monotonic())
                observe(event, "cpu", cpu_counters)
                current = event.pop("cpu", None)
                if current is not None:
                    event.update(cpu_active_fraction=active_fractions(previous, current, cpus),
                                 cpu_interval_start_utc=previous_utc,
                                 cpu_interval_start_monotonic_s=previous_monotonic)
                    previous, previous_utc, previous_monotonic = current, event["utc"], event["monotonic_s"]
                observe(event, "pressure", pressure)
                observe(event, "available_ram_bytes", lambda: psutil.virtual_memory().available)
                observe(event, "competing_native", lambda: competing_jobs(campaign, cpus))
                emit(stream, **event)
                if ready is not None:
                    ready.touch(exist_ok=False)
                    ready = None
                if poll.poll(round(interval * 1000)):
                    break
            emit(stream, event="stop", utc=utc_now(), monotonic_s=monotonic(), reason="campaign_exited")
    finally:
        os.close(descriptor)


def timestamp(value):
    instant = datetime.fromisoformat(value)
    if instant.tzinfo is None:
        raise ValueError("UTC window timestamps require a timezone")
    return instant


def utc_seconds(value):
    return timestamp(value).timestamp()


def rollup(rows, start, end, *, campaign_clock=False):
    if campaign_clock:
        endpoint, opening = "monotonic_s", "cpu_interval_start_monotonic_s"
        convert = float
    else:
        endpoint, opening = "utc", "cpu_interval_start_utc"
        convert = utc_seconds
        start, end = start.timestamp(), end.timestamp()
    if start >= end:
        raise ValueError("The window end must follow its start")
    coverage = defaultdict(float)
    activity = defaultdict(float)
    peaks = defaultdict(dict)
    available = []
    samples = 0
    sample_errors = 0
    for row in rows:
        if row["event"] != "sample":
            continue
        at = convert(row[endpoint])
        if start <= at <= end:
            samples += 1
            sample_errors += bool(row.get("errors"))
            if "available_ram_bytes" in row:
                available.append(row["available_ram_bytes"])
            for family, counts in row.get("competing_native", {}).items():
                for field, count in counts.items():
                    peaks[family][field] = max(count, peaks[family].get(field, 0))
        begin = row.get(opening)
        if begin is not None:
            overlap = min(end, at) - max(start, convert(begin))
            if overlap <= 0:
                continue
            for cpu, fraction in row["cpu_active_fraction"].items():
                coverage[cpu] += overlap
                activity[cpu] += fraction * overlap
    return dict(samples=samples, samples_with_errors=sample_errors, cpu_coverage_s=dict(coverage),
                mean_cpu_active_fraction={cpu: total / coverage[cpu] for cpu, total in activity.items()},
                minimum_sampled_available_ram_bytes=min(available, default=None),
                max_sampled_competing_native=dict(peaks))


def request_rollup(rows, client):
    start = client["submitted_monotonic"]
    return rollup(rows, start, start + client["receipt_s"], campaign_clock=True)


def campaign_rollup(rows, samples):
    return {label: request_rollup(rows, client) for label, client in sorted(samples.items())}


def cpu_set(value):
    cpus = set()
    for part in value.split(","):
        first, sep, last = part.partition("-")
        lo, hi = int(first), int(last) if sep else int(first)
        if not 0 <= lo <= hi:
            raise ValueError(f"Invalid CPU range {part}")
        cpus.update(range(lo, hi+1))
    return cpus


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    collect = modes.add_parser("monitor")
    collect.add_argument("--pid", type=int, required=True)
    collect.add_argument("--output", type=Path, required=True)
    collect.add_argument("--cpus", type=cpu_set, default="0-7")
    collect.add_argument("--interval", type=float, default=10)
    collect.add_argument("--ready-file", type=Path)
    report = modes.add_parser("rollup")
    report.add_argument("log", type=Path)
    report.add_argument("--start", type=timestamp)
    report.add_argument("--end", type=timestamp)
    receipts = report.add_mutually_exclusive_group()
    receipts.add_argument("--client", type=Path, help="Completed request client.json from the same host boot")
    receipts.add_argument("--samples", type=Path, help="Campaign samples.json from the same host boot")
    args = parser.parse_args()
    if args.mode == "monitor":
        if args.pid < 1 or not .001 <= args.interval <= 3600:
            collect.error("PID must be positive and interval must be between .001 and 3,600 seconds")
        monitor(args.pid, args.output, args.cpus, args.interval, args.ready_file)
    else:
        recipe = args.client or args.samples
        if recipe is not None and (args.start is not None or args.end is not None):
            report.error("Receipt-based and UTC windows cannot be combined")
        if recipe is None and (args.start is None or args.end is None):
            report.error("Provide --client, --samples, or both --start and --end")
        with args.log.open(encoding="utf-8") as stream:
            rows = list(map(json.loads, stream))
        if recipe is None:
            result = rollup(rows, args.start, args.end)
        else:
            receipts = json.loads(recipe.read_text(encoding="utf-8"))
            result = request_rollup(rows, receipts) if args.client else campaign_rollup(rows, receipts)
        print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
