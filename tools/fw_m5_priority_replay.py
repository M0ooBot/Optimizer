"""Replay bounded M5 dispatch with measured job durations and no solver calls."""

import argparse
from collections import Counter
import gzip
from hashlib import sha256
from heapq import heappop, heappush
import json
from math import isfinite
from pathlib import Path

from planeopt.fw_successor_mission import build_roster, fingerprint
from planeopt.fw_m5_schedule import dispatch_key


def simulate(jobs, *, workers, memory_mib, start, prioritize_cg, immediate_alias, tail):
    remaining = dict(jobs)
    running, started, completed, ready_since = [], {}, {}, {}
    clock = start
    memory = streak = max_streak_with_other_ready = 0
    order = []
    while remaining or running:
        local_progress = False
        for key, job in list(remaining.items()):
            if not job["dependencies"] <= completed.keys():
                continue
            ready_since.setdefault(key, clock)
            if job["local"] or immediate_alias and job["alias"]:
                started[key] = completed[key] = clock
                local_progress = True
                del remaining[key]
        eligible = {key: job for key, job in remaining.items() if key in ready_since}
        while len(running) < workers:
            candidates = [(key, job) for key, job in eligible.items()
                          if memory + job["memory_mib"] <= memory_mib]
            if not candidates:
                break
            key, job = min(candidates, key=lambda entry: dispatch_key(
                entry[1]["priority"], entry[1]["phase"], ready_since[entry[0]], streak,
                prioritize_cg=prioritize_cg))
            cost = job["memory_mib"]
            started[key] = clock
            memory += cost
            heappush(running, (clock + job["duration"], len(order), key, cost))
            order.append(key)
            del remaining[key], eligible[key]
            if job["priority"] > 4:
                streak = streak + 1 if job["phase"] in ("cruise", "grid") else 0
                if any(other["phase"] not in (None, "cruise", "grid")
                       and memory - cost + other["memory_mib"] <= memory_mib for other in eligible.values()):
                    max_streak_with_other_ready = max(max_streak_with_other_ready, streak)
        if running:
            clock = running[0][0]
            while running and running[0][0] == clock:
                finish, _, key, cost = heappop(running)
                completed[key] = finish
                memory -= cost
        elif remaining and not local_progress:
            if eligible:
                raise ValueError("No remaining ready replay job fits the configured resources")
            raise ValueError("Unsettled replay dependency")
    waited = {}
    for key, job in jobs.items():
        phase = job["phase"] or job["kind"]
        elapsed = started[key] - ready_since[key]
        # A long maximum can still be legitimate with a finite, bounded service discipline.
        if phase not in waited or elapsed > waited[phase]["seconds"]:
            waited[phase] = dict(seconds=elapsed, case_id=key)
    cg = [completed[key] for key, job in jobs.items() if job["phase"] in ("grid", "cruise")]
    required = [completed[key] for key, job in jobs.items() if job["endpoint"]]
    return dict(comparable_cg_s=max(cg), provisional_cg_s=max(required),
                first_aero_s=min(completed[key] for key, job in jobs.items() if job["aerodynamic"]),
                full_receipt_s=max(completed.values()) + tail, opening=order[:5],
                max_promotion_streak_with_fitting_non_cg_ready=max_streak_with_other_ready,
                max_ready_wait_by_phase=waited, worker_jobs=len(order), settled_cases=len(completed),
                native_case_executions=dict(Counter(job["execution"] for job in jobs.values() if job["execution"])),
                last_grid_s=max(completed[key] for key, job in jobs.items() if job["phase"] == "grid"),
                primary_launch_state_s={key: t for key, t in sorted(completed.items())
                                        if jobs[key]["phase"] == "launch" and jobs[key].get("primary")},
                flow5_done_s={key: t for key, t in sorted(completed.items()) if jobs[key]["kind"] == "flow"})


def read_verified(path, expected):
    content = path.read_bytes()
    if sha256(content).hexdigest() != expected:
        raise ValueError(f"Frozen replay evidence does not match its digest: {path.name}")
    return content


def build_jobs(result, pool, events):
    mission_result = result["mission_result"]
    rows = mission_result["records"]
    trace = result["dependency_trace"]
    roster = [row["id"] for row in build_roster(result["mission"])]
    if (set(roster) != rows.keys() or rows.keys() - trace.keys()
            or mission_result["omitted"]
            or fingerprint(result["mission"]) != mission_result["identity_data"]["mission"]
            or fingerprint(mission_result["identity_data"]) != mission_result["identity"]
            or sum(row["counts"].get("process_starts", 0) for row in rows.values())
            != result["counts"].get("process_starts", 0)):
        raise ValueError("Replay requires the complete frozen mission case inventory")
    native = {event["case_id"] for event in events
              if event["event"] == "case" and event["values"].get("lift_n") is not None}
    expected_diags = {"vsm", "flow5.cruise", "flow5.climb"}
    extra = trace.keys() - rows.keys()
    if not extra <= expected_diags:
        raise ValueError("Unexpected scheduled diagnostic in frozen trace")
    pool_started = {event["job"]: event["at"] for event in pool["events"] if event["event"] == "pool_start"}
    jobs = {}
    for key in [*roster, *(diagnostic for diagnostic in ("vsm", "flow5.cruise", "flow5.climb")
                            if diagnostic in extra)]:
        node = trace[key]
        row = rows.get(key, {})
        phase = row.get("phase")
        execution = row.get("execution")
        dependencies = set(node["dependencies"])
        if not dependencies <= trace.keys() or key in dependencies:
            raise ValueError(f"Invalid trace dependencies for {key}")
        finished = node["completed_at"]
        launched = node.get("started_at")
        if launched is None and node["kind"] == "flow":
            launched = pool_started.get(str(("flow5", key.removeprefix("flow5."))))
        local = "submitted_at" not in node
        if not local and (launched is None or not isfinite(launched) or not node["submitted_at"] <= launched <= finished):
            raise ValueError(f"Invalid measured job clocks for {key}")
        if any(trace[dependency]["completed_at"] > node["ready_at"] for dependency in dependencies):
            raise ValueError(f"Job became ready before binding dependencies for {key}")
        alias = execution == "reused" and phase != "cruise"
        if alias and (row["shared_from"] not in dependencies or row["counts"]):
            raise ValueError(f"Immediate-reuse prerequisites differ for {key}")
        jobs[key] = dict(dependencies=dependencies, memory_mib=node["memory_mib"], priority=node["priority"],
                         duration=0. if local else finished-launched, kind=node["kind"], phase=phase,
                         alias=alias, local=local, execution=execution, aerodynamic=key in native,
                         primary=row.get("primary", False),
                         endpoint=key.endswith((".grid.grid-0.off", ".grid.grid-8.off")))
    return jobs


def replay(folder):
    client = json.loads((folder / "client.json").read_bytes())
    result = json.loads(gzip.decompress(read_verified(folder / "result.json.gz", client["result_sha256"])))
    scheduler = result["scheduler"]
    if scheduler["mode"] != "queue" or scheduler.get("prioritize_cg"):
        raise ValueError("Use a committed original queue arm")
    pool = json.loads(read_verified(folder / "worker-trace.json", result["worker_trace_sha256"]))
    events = [json.loads(line) for line in (folder / "client-events.jsonl").read_text(encoding="utf8").splitlines()]
    if events[-1]["event"] != "result" or events[-1]["sha256"] != client["result_sha256"]:
        raise ValueError("Client event log does not reach the committed sample")
    jobs = build_jobs(result, pool, events)
    trace = result["dependency_trace"]
    submitted = client["submitted_monotonic"]
    start = min(node["submitted_at"] for node in trace.values() if "submitted_at" in node) - submitted
    tail = client["receipt_s"] - (max(node["completed_at"] for node in trace.values()) - submitted)
    if min(start, tail) < 0:
        raise ValueError("Receipt clock does not bound frozen trace")
    workers = json.loads((folder / "provenance.json").read_bytes())["workers"]
    arms = {}
    for name, priority, aliases in (("control", False, False), ("immediate_alias", False, True),
                                    ("prioritize_cg", True, False), ("combined", True, True)):
        arms[name] = simulate(jobs, workers=workers, memory_mib=scheduler["memory_mib"], start=start,
                              prioritize_cg=priority, immediate_alias=aliases, tail=tail)
    observed = dict(full_receipt_s=client["receipt_s"],
                    comparable_cg_s=client["first_s"]["preliminary_cg_stability"],
                    provisional_cg_s=client["first_s"]["provisional_cg_stability"],
                    first_aero_s=client["first_s"]["aerodynamic"])
    return dict(label=client["label"], result_sha256=client["result_sha256"], observed=observed,
                simulated=arms, preserved_native_attempts=result["counts"]["process_starts"],
                control_residual_s={key: arms["control"][key]-value for key, value in observed.items()},
                measured_preparation_s=start, measured_post_work_and_delivery_s=tail)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path)
    args = parser.parse_args()
    print(json.dumps([replay(folder) for folder in args.folders], indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
