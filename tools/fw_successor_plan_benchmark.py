"""Measure the frozen M0 planner instrumentation overhead in fresh processes."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import resource
import statistics
import subprocess
import sys
from time import perf_counter_ns

from tools.fw_successor_plan import DEFAULTS


def _rss_kib(pid):
    status = Path(f"/proc/{pid}/status").read_text()
    return {line.split(":")[0]: int(line.split()[1])
            for line in status.splitlines() if line.startswith(("VmHWM:", "VmRSS:"))}


def _sample(process):
    before = _rss_kib(process.pid)
    start = perf_counter_ns()
    process.stdin.write("plan\n")
    process.stdin.flush()
    reply = process.stdout.readline()
    elapsed = perf_counter_ns() - start
    return {**json.loads(reply), "client_wall_ns": elapsed, "worker_rss_before_kib": before,
            "worker_rss_after_kib": _rss_kib(process.pid)}


def _environment():
    previous = Path("/proc/meminfo").read_text()
    cpu = Path("/proc/cpuinfo").read_text()
    return {
        "platform": platform.platform(),
        "cpu_model": next(line.split(":", 1)[-1].strip() for line in cpu.splitlines()
                          if line.startswith("model name")),
        "available_memory_kib": int(next(line for line in previous.splitlines()
                                         if line.startswith("MemAvailable:")).split()[1]),
        "affinity": sorted(os.sched_getaffinity(0)), "load_average": os.getloadavg(),
        "memory_pressure": Path("/proc/pressure/memory").read_text().splitlines(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--source-revision", help="Git revision from the host for a Windows-created worktree")
    args = parser.parse_args()
    protocol = json.loads((DEFAULTS / "plan-protocol.json").read_bytes())
    freeze = protocol["measurement"]
    revision = args.source_revision or subprocess.check_output(
        ["git", "rev-parse", "HEAD"], text=True).strip()
    if len(revision) != 40 or any(c not in "0123456789abcdef" for c in revision):
        raise ValueError("source revision must be a full Git commit hash")
    environment = _environment()
    if environment["affinity"] != freeze["linux_logical_cpus"]:
        raise ValueError("use taskset to select the frozen eight logical CPUs")
    threads = {key: str(freeze["math_threads"]) for key in
               ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS")}
    env = {**os.environ, **threads}
    samples = {"cold": [], "warm_pairs": []}
    processes = {}
    try:
        for arm in freeze["cold_order"]:
            start = perf_counter_ns()
            process = subprocess.Popen(
                [sys.executable, "-m", "tools.fw_successor_plan", "--legacy-vsm", "--server", arm,
                 "--workers", str(freeze["workers"]), "--memory-mib", str(freeze["memory_budget_mib"])],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env,
            )
            processes[arm] = process
            ready = process.stdout.readline()
            startup = perf_counter_ns() - start
            if ready.strip() != "READY":
                raise RuntimeError("planner worker failed startup")
            samples["cold"].append({"arm": arm, "startup_ns": startup, **_sample(process)})
        for pair in freeze["warm_order"]:
            samples["warm_pairs"].append([{"arm": arm, **_sample(processes[arm])} for arm in pair])
    finally:
        for process in processes.values():
            process.stdin.close()
            if process.wait(timeout=5):
                raise RuntimeError(f"planner worker exited {process.returncode}")
            process.stdout.close()

    warm = [sample for pair in samples["warm_pairs"] for sample in pair]
    all_samples = [*samples["cold"], *warm]
    if len({sample["ledger_sha256"] for sample in all_samples}) != 1:
        raise RuntimeError("planner evidence changed across measurement arms")
    summary = {}
    for arm in freeze["cold_order"]:
        durations = [sample["client_wall_ns"] for sample in warm if sample["arm"] == arm]
        summary[arm] = {"median_ns": statistics.median(durations), "range_ns": [min(durations), max(durations)]}

    frozen_paths = [Path("src/planeopt/fw_successor_plan.py"), Path("tools/fw_successor_plan.py"),
                    Path("tools/fw_successor_plan_benchmark.py"), DEFAULTS / "plan-protocol.json",
                    DEFAULTS / "plan-b19.json"]
    provenance = {
        "source_revision": revision,
        "source_sha256": {str(path.resolve().relative_to(Path.cwd())): sha256(path.read_bytes()).hexdigest()
                          for path in frozen_paths},
        "python_version": sys.version,
        "python_sha256": sha256(Path(sys.executable).read_bytes()).hexdigest(),
        "math_thread_environment": threads,
    }
    output = {"schema": "fw-m0-plan-measurement-v1", "protocol_id": protocol["id"],
              "environment": environment, "final_environment": _environment(),
              "client_process_high_water_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
              "provenance": provenance, "samples": samples, "warm_client_summary": summary,
              "numerical_dispatches": 0}
    args.output.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
