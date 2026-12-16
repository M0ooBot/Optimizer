"""Measure the frozen B19 M1 slice through the actual experimental client."""
import argparse
import asyncio
from contextlib import suppress
from datetime import datetime, timezone
from hashlib import sha256
from importlib import metadata
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from threading import Event, Thread
from time import perf_counter, thread_time

import psutil


THREADS = ("OMP_NUM_THREADS", "OMP_THREAD_LIMIT", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
           "BLIS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS")
ORDER = (("cold", "on"), ("cold", "off"), ("warm-1", "on"), ("warm-1", "off"),
         ("warm-2", "off"), ("warm-2", "on"), ("warm-3", "on"), ("warm-3", "off"))
SOURCE_AVL_SHA256 = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
SAMPLE_S = 0.1


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def tree_hashes(root):
    return {p.relative_to(root).as_posix(): digest(p) for p in sorted(root.rglob("*")) if p.is_file()}


def utc():
    return datetime.now(timezone.utc).isoformat()


def emit(value):
    print(json.dumps(value, allow_nan=False), flush=True)


def system_load():
    memory = psutil.virtual_memory()
    swap = psutil.swap_memory()
    return dict(available_bytes=memory.available, total_bytes=memory.total, swap_used_bytes=swap.used,
                loadavg=os.getloadavg(), linux_cpu_pressure=Path("/proc/pressure/cpu").read_text(),
                linux_memory_pressure=Path("/proc/pressure/memory").read_text())


class SampleTree:
    def __init__(self):
        self.root = psutil.Process()
        self.done = Event()
        self.cpu = {}
        self.peak = 0
        self.samples = 0
        self.max_descendants = 0
        self.max_solver_children = 0
        self.start_cpu = self.root.cpu_times()
        self.thread = Thread(target=self._run)
        self.sampler_cpu_s = 0

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.done.set()
        self.thread.join()

    def _run(self):
        started = thread_time()
        while True:
            rss = 0
            children = self.root.children(recursive=True)
            solvers = 0
            for p in (self.root, *children):
                with suppress(psutil.NoSuchProcess, psutil.AccessDenied):
                    rss += p.memory_info().rss
                    if p != self.root:
                        times = p.cpu_times()
                        self.cpu[p.pid, p.create_time()] = times.user + times.system
                        solvers += p.name() == "avl"
            self.peak = max(self.peak, rss)
            self.max_descendants = max(self.max_descendants, len(children))
            self.max_solver_children = max(self.max_solver_children, solvers)
            self.samples += 1
            if self.done.wait(SAMPLE_S):
                self.sampler_cpu_s = thread_time() - started
                return

    def report(self):
        end = self.root.cpu_times()
        # Linux provides exact CPU for reaped direct children and their reaped descendants.
        cpu_s = sum(getattr(end, field) - getattr(self.start_cpu, field)
                    for field in ("user", "system", "children_user", "children_system"))
        return dict(peak_sampled_tree_rss_bytes=self.peak, tree_cpu_s=cpu_s,
                    sampled_children_cpu_s=sum(self.cpu.values()),
                    sample_count=self.samples, sampling_interval_s=SAMPLE_S,
                    sampler_cpu_s=self.sampler_cpu_s, max_live_descendants=self.max_descendants,
                    max_live_avl_processes=self.max_solver_children)


def public_result(result, avl):
    # Runtime absolute paths are replaced in the public trace. The archived index
    # is exported separately so the live records stay unchanged.
    clean = dict(result)
    for field in ("result", "result_path"):
        if isinstance(clean.get(field), str):
            clean[field] = f"flying-wing-1/runs/{clean['run_id']}/result.json"
    return json.loads(json.dumps(clean).replace(str(avl), "avl"))


async def serve(args):
    from planeopt.fw_successor_client import submit_successor
    evaluating = asyncio.Lock()
    emit({"event": "ready"})
    for line in sys.stdin:
        label = json.loads(line)
        events = []
        def record(event):
            if event["event"] == "result":
                return
            entry = {key: event[key] for key in ("event", "case_id", "received_s", "elapsed_s")}
            if event["event"] == "geometry":
                entry["geometry"] = event["geometry"]
            else:
                loads = event["loads"]
                entry.update(loads={key: value for key, value in loads.items() if key != "strips"},
                             strip_count=len(loads["strips"]), solver_counts=event["solver_counts"])
            events.append(entry)

        before = system_load()
        with SampleTree() as tree:
            wall_start = utc()
            reply = await submit_successor(args.design, "b19", args.catalog, evaluating,
                                           capture=args.capture == "on", on_event=record, avl_command=args.avl)
            wall_reply = utc()
        resources = tree.report()
        result = public_result(reply["result"], args.avl)
        ready = reply["receipt_s"]["result"]
        resources["mean_single_cpu_fraction"] = resources["tree_cpu_s"] / ready
        emit(public_result(dict(label=label, capture=args.capture, submitted_utc=wall_start,
                                replied_utc=wall_reply, receipt_s=reply["receipt_s"], events=events,
                                system_before=before, system_after=system_load(), resources=resources,
                                result=result), args.avl))


def read(server):
    line = server.stdout.readline()
    if not line:
        raise RuntimeError(f"Service host closed its reply stream (exit {server.poll()})")
    return json.loads(line)


def prepare(root, fixtures):
    root.mkdir()
    design = root / "flying-wing-1"
    catalog = root / "catalog"
    shutil.copytree(fixtures / "designs" / design.name, design,
                    ignore=shutil.ignore_patterns("runs"))
    shutil.copytree(fixtures / "catalog", catalog)
    return design, catalog


def measure(args):
    first_cpu, last_cpu = (18, 22) if args.m6_affinity else (0, 7)
    if os.sched_getaffinity(0) != set(range(first_cpu, last_cpu + 1)) or any(
            os.environ.get(var) != "1" for var in THREADS):
        raise ValueError(f"The protocol requires CPUs {first_cpu}-{last_cpu} and math thread limits of one")
    if digest(args.avl) != SOURCE_AVL_SHA256:
        raise ValueError("AVL executable hash does not match the frozen protocol")
    args.output.mkdir()
    inputs = {key: prepare(args.output / key, args.fixtures) for key in ("on", "off")}
    root = Path.cwd()
    samples = args.output / "measurements.jsonl"
    attempt = dict(event="manifest", schema_version=1, started_utc=utc(), source_revision=args.source,
                   protocol_sha256=digest(args.protocol), benchmark_sha256=digest(Path(__file__)),
                   python=platform.python_version(), kernel=platform.release(),
                   cpu_model=next(line.split(":", 1)[1].strip()
                                  for line in Path("/proc/cpuinfo").read_text().splitlines()
                                  if line.startswith("model name")),
                   affinity=sorted(os.sched_getaffinity(0)),
                   math_threads={var: os.environ[var] for var in THREADS},
                   environment_packages=sorted((d.metadata["Name"], d.version) for d in metadata.distributions()),
                   avl_sha256=SOURCE_AVL_SHA256, uv_lock_sha256=digest(root / "uv.lock"),
                   package_source_hashes={p.relative_to(root).as_posix(): digest(p)
                                          for p in sorted((root / "src" / "planeopt").rglob("*.py"))},
                   input_hashes=dict(design=tree_hashes(inputs["on"][0]), catalog=tree_hashes(inputs["on"][1])),
                   order=ORDER, independent_sample_interval_s=SAMPLE_S)
    servers = {}
    with samples.open("x") as output:
        def save(record):
            print(json.dumps(record, allow_nan=False), file=output, flush=True)
        save(attempt)
        try:
            for label, arm in ORDER:
                if arm not in servers:
                    before = perf_counter()
                    design, catalog = inputs[arm]
                    server = subprocess.Popen(
                        [sys.executable, __file__, "_server", str(design), str(catalog), str(args.avl), arm],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                    )
                    servers[arm] = server
                    if read(server)["event"] != "ready":
                        raise RuntimeError(f"Unexpected {arm} arm startup response")
                    save(dict(event="startup", arm=arm, elapsed_s=perf_counter() - before))
                server = servers[arm]
                print(json.dumps(label), file=server.stdin, flush=True)
                record = read(server)
                save(record)
                result = record["result"]
                print(f"{label} {arm}: {record['receipt_s']} {result['status']}", flush=True)
                counts = result["solver_counts"]
                required = dict(requested_cases=1, scheduled_tasks=1, native_invocations=1,
                                operating_points=1, retries=0, lifting_line_attempts=0)
                if (any(counts.get(key) != value for key, value in required.items())
                        or result["cases"][0]["status"] != "completed"
                        or result["status"] != ("completed" if arm == "on" else "inconclusive")
                        or (arm == "on" and [e["event"] for e in record["events"]] != ["geometry", "loads"])):
                    raise RuntimeError(f"Unexpected coverage or result in {label} {arm}")
        finally:
            for server in servers.values():
                server.stdin.close()
                server.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    run = sub.add_parser("measure")
    for name in ("fixtures", "avl", "output", "protocol"):
        run.add_argument(name, type=Path)
    run.add_argument("source")
    run.add_argument("--m6-affinity", action="store_true", help="Require the M6 CPU set 18-22")
    server = sub.add_parser("_server")
    for name in ("design", "catalog", "avl"):
        server.add_argument(name, type=Path)
    server.add_argument("capture", choices=("on", "off"))
    args = parser.parse_args()
    if args.action == "_server":
        asyncio.run(serve(args))
    else:
        measure(args)


if __name__ == "__main__":
    main()
