"""Measure and reduce a four-request B19 development benchmark."""

import argparse
import json
from pathlib import Path
import platform
import re
from statistics import median
import time

import psutil

from ..baseline.freeze import sha256, write_json


def monitor(process_id, log_path, timings, *, interval=2.):
    """Sample current process-tree RSS at low frequency, without changing the screen."""
    process = psutil.Process(process_id)
    completed = 0
    offset = 0
    with log_path.open("x", encoding="utf-8") as output:
        while process.is_running() and process.status() != psutil.STATUS_ZOMBIE:
            if timings.exists():
                with timings.open("rb") as data:
                    data.seek(offset)
                    while line := data.readline():
                        if not line.endswith(b"\n"):
                            break
                        offset += len(line)
                        completed += json.loads(line)["tool"] == "screen_design"
            rss = []
            for child in [process, *process.children(recursive=True)]:
                try:
                    rss.append(child.memory_info().rss)
                except psutil.NoSuchProcess:
                    continue
            print(json.dumps(dict(wall_unix_s=time.time(), completed_screens=completed,
                                  summed_tree_rss_bytes=sum(rss), processes=len(rss))),
                  file=output, flush=True)
            time.sleep(interval)


def summarize(timings, frozen_result, time_log, memory_samples=None):
    trials = []
    rows = [json.loads(line) for line in timings.read_text().splitlines()]
    for row in rows:
        if row["tool"] != "screen_design":
            continue
        record = row["record"]
        runtime = record["runtime"]
        trial = row["trial"]
        if runtime["effective_cpu_limit"] != 1 or runtime["child_solver_threads"] != 1:
            raise ValueError("Expected the same one-core compute budget on every trial")
        by_stage = {}
        for stage in runtime["stages"]:
            name = stage["stage"]
            by_stage[name] = by_stage.get(name, 0.) + stage["exclusive_seconds"]
        trials.append(dict(
            trial=trial, process_state="cold" if trial == 1 else "warm",
            public_roundtrip_s=row["wall_seconds"], numerical_runtime_s=runtime["wall_seconds"],
            solver_calls=runtime["solver_calls"], cache_hits=runtime["cache_hits"],
            exclusive_seconds_by_stage=by_stage, development_status=record["status"],
            grid_counts=record["cg_screen"]["grid_counts"], worker_memory=runtime["worker_memory"],
            native_threads=[pool.get("num_threads") for pool in runtime["native_pools"]],
        ))
    if [row["trial"] for row in trials] != [1, 2, 3, 4]:
        raise ValueError("Expected one cold and three warm completed public screens")
    original = json.loads(frozen_result.read_text())["runtime"]
    suite_max = re.search(r"Maximum resident set size \(kbytes\):\s+(\d+)", time_log.read_text())
    memory = {"largest_process_rss_MiB": int(suite_max[1]) / 1024} if suite_max else {}
    if memory_samples:
        samples = [json.loads(line) for line in memory_samples.read_text().splitlines()]
        for row in trials:
            group = [sample for sample in samples if sample["completed_screens"] == row["trial"] - 1]
            if not group:
                continue
            row["peak_observed_process_tree_rss_MiB"] = max(
                sample["summed_tree_rss_bytes"] for sample in group
            ) / 1024**2
            row["memory_samples"] = len(group)
            row["memory_sample_span_s"] = group[-1]["wall_unix_s"] - group[0]["wall_unix_s"]
    return dict(
        benchmark="Public screen_design over MCP stdio, same persistent server, fresh input snapshot per request",
        process_state_basis=("Cold means first request in the new server process. Warm requests repeat the same "
                             "input after completed screen/list/get calls. The OS page cache was left in normal use."),
        sample_boundaries=("Process-tree RSS samples grouped by screen completion written by the client. "
                           "Each group can contain short list/get requests between screens. Summed RSS can count "
                           "shared pages more than once."),
        platform=platform.platform(), cpu_limit=1, suite_memory=memory,
        issue_baseline={key: original[key] for key in ("solver_calls", "cache_hits", "wall_seconds",
                                                         "effective_cpu_limit")},
        per_trial=trials,
        warm_median_public_roundtrip_s=median(row["public_roundtrip_s"] for row in trials[1:]),
        raw_timings_sha256=sha256(timings),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    rss = subcommands.add_parser("monitor")
    rss.add_argument("process_id", type=int)
    rss.add_argument("log", type=Path)
    rss.add_argument("timings", type=Path)
    report = subcommands.add_parser("report")
    report.add_argument("timings", type=Path)
    report.add_argument("frozen_result", type=Path)
    report.add_argument("time_log", type=Path)
    report.add_argument("output", type=Path)
    report.add_argument("--memory-samples", type=Path)
    args = parser.parse_args()
    if args.command == "monitor":
        monitor(args.process_id, args.log, args.timings)
    else:
        write_json(args.output, summarize(args.timings, args.frozen_result, args.time_log, args.memory_samples))
