"""Replay static and promoted CG priorities on the pinned M7 DIRECT scheduler trace."""

import argparse
from collections import Counter
import gzip
import json
from math import fsum
from pathlib import Path
import sys

from audit import CG, HERE, PINS, RUN, client_capture, digest, direct_objects, require


sys.path.insert(0, str(HERE.parent / "schedule"))
from replay import dispatch_key  # noqa: E402


PROTOCOL_COMMIT = "ef980f64d6b01ef9135f2d7bffe1a39913293cd2"
PROTOCOL_SHA = "e6f1a29e27402be832a094ac3f4d5cf648d900301315d790e0e0825bf76a7a01"
WORKERS = 5
WORKER_MEMORY_MIB = 11904
BASELINE_GUARDS = "launch_s", "provisional_cg_s", "last_grid_s", "complete_cg_s", "last_completion_s"


def name_for(key, kind):
    return str((key,)) if kind == "case" else key


def labels_from(archived, scheduler):
    tasks = scheduler["events"]["queue"]
    rows = archived["mission_result"]["records"]
    declared = {row["case_id"]: row for row in archived["cases"]}
    trials = scheduler["events"]["pool"]
    submits = {event["job"]: event for event in trials if event["event"] == "pool_submit"}
    starts = {event["job"]: event for event in trials if event["event"] == "pool_start"}
    finish = {event["job"]: event for event in trials if event["event"] == "pool_finish"}
    require(len(starts) == len(submits) == len(finish) == 133 and set(starts) == set(submits) == set(finish)
            and len(tasks) == 150 and sum(job["kind"] == "gap" for job in tasks.values()) == 16
            and sum(job["kind"] == "alias" for job in tasks.values()) == 1, "Saved DIRECT queue shape changed")
    require(all(starts[key]["reserved_cpus"] <= WORKERS and starts[key]["total_accounted_memory_mib"] <= WORKER_MEMORY_MIB
                for key in starts), "Actual pool exceeded frozen admission")
    jobs = {}
    for key, node in tasks.items():
        kind = node["kind"]
        parents = tuple(node["dependencies"])
        require(set(parents) <= tasks.keys() and node["status"] == "settled"
                and all(tasks[parent]["completed_at"] <= node["ready_at"] for parent in parents),
                f"Saved job has invalid dependency evidence: {key}")
        if kind in {"gap", "alias"}:
            begin = node.get("started_at", node["ready_at"])
            handoff = 0.
            require("submitted_at" not in node and node["memory_mib"] == 0, "Local work used a pool reservation")
        else:
            begin = node["submitted_at"]
            label = name_for(key, kind)
            dispatch, start, done = submits[label], starts[label], finish[label]
            handoff = dispatch["at"] - begin
            require(begin <= dispatch["at"] <= start["at"] <= done["at"] <= node["completed_at"]
                    and dispatch["memory_mib"] == node["memory_mib"] and dispatch["cpus"] == 1
                    and start["slot_pid"] == done["slot_pid"], f"Queue and pool clocks disagree for {key}")
        phase = declared[key]["category"]
        jobs[key] = dict(phase=phase, ranking_phase=phase if key in rows else None, parents=parents,
                         kind=kind, priority=node["priority"], memory_mib=node["memory_mib"],
                         span_s=node["completed_at"] - begin, dispatch_handoff_s=handoff,
                         supported=rows.get(key, {}).get("state", {}).get("status") == "supported",
                         native_starts=rows.get(key, {}).get("counts", {}).get("process_starts", 0))
    require(sum(item["native_starts"] for item in jobs.values()) == 275 and tasks.keys() == declared.keys() - {"geometry"},
            "Saved case-native work differs from committed roster")
    return jobs


def simulate(jobs, *, promote):
    clock = 0.
    active_memory = peak_memory = historical_streak = 0
    received_case = False
    pending, running, ready, completed, decisions = dict(jobs), {}, {}, {}, []
    schedule = {}

    def settle(key, due):
        completed[key] = schedule[key]["settled_s"] = due

    while pending or running:
        if running:
            for key in [key for key, end in running.items() if end <= clock]:
                job = jobs[key]
                due = running.pop(key)
                active_memory -= job["memory_mib"]
                settle(key, max(clock, due))
                if job["kind"] == "case":
                    received_case = True
                    for alias in [p for p, item in pending.items() if item["kind"] == "alias" and item["parents"] == (key,)]:
                        alias_job = pending.pop(alias)
                        schedule[alias] = dict(ready_s=clock, dispatch_s=clock)
                        clock += alias_job["span_s"]
                        settle(alias, clock)
        eligible = [key for key in pending if all(parent in completed for parent in jobs[key]["parents"])]
        for key in eligible:
            ready.setdefault(key, clock)
        if not promote:
            eligible.sort(key=lambda key: jobs[key]["priority"])
        while eligible:
            if promote:
                eligible.sort(key=lambda key: dispatch_key(jobs[key]["priority"], jobs[key]["ranking_phase"], ready[key],
                                                          historical_streak, prioritize_cg=True))
            key = eligible.pop(0)
            job = pending[key]
            kind = job["kind"]
            if kind == "gap":
                if not received_case and running:
                    continue
                pending.pop(key)
                schedule[key] = dict(ready_s=ready[key], dispatch_s=clock)
                clock += job["span_s"]
                settle(key, clock)
                received_case = True
                continue
            require(kind != "alias", "Immediate alias did not settle with its producer")
            if len(running) >= WORKERS or active_memory + job["memory_mib"] > WORKER_MEMORY_MIB:
                continue
            before = active_memory
            active_memory += job["memory_mib"]
            peak_memory = max(peak_memory, active_memory)
            running[key] = clock + job["span_s"]
            pending.pop(key)
            schedule[key] = dict(ready_s=ready[key], dispatch_s=clock)
            relief = dispatch_key(job["priority"], job["ranking_phase"], ready[key], historical_streak,
                                  prioritize_cg=promote)[0] == 4.25
            decisions.append(dict(case=key, dispatch_s=clock, ready_s=ready[key], priority=job["priority"],
                                  memory_before_mib=before, memory_after_mib=active_memory, workers=len(running),
                                  oldest_relief=relief, cg_streak=historical_streak))
            if promote and job["priority"] > 4:
                historical_streak = historical_streak + 1 if job["phase"] in CG else 0
            clock += job["dispatch_handoff_s"]
        if running:
            clock = max(clock, min(running.values()))
        elif pending:
            raise ValueError("Replay stopped with an unsettled dependency")
    require(schedule.keys() == jobs.keys() and len(decisions) == 133 and all(
        all(schedule[parent]["settled_s"] <= schedule[key]["dispatch_s"] for parent in job["parents"])
        for key, job in jobs.items()), "Replayed graph differs from DIRECT")
    return dict(schedule=schedule, pool_dispatches=decisions, peak_reserved_worker_mib=peak_memory,
                occupied_dispatch_spans_s=fsum(job["span_s"] for job in jobs.values() if job["kind"] not in {"gap", "alias"}),
                avl_process_starts=sum(job["native_starts"] for job in jobs.values()))


def metrics(jobs, schedule, endpoints):
    final = lambda key: schedule[key]["settled_s"]
    wait = lambda key: schedule[key]["dispatch_s"] - schedule[key]["ready_s"]
    category = lambda phase: [key for key, job in jobs.items() if job["phase"] == phase]
    previous = lambda key: max(jobs[key]["parents"], key=final, default=None)
    def describe(key):
        return dict(case=key, **schedule[key], ready_wait_s=wait(key), priority=jobs[key]["priority"])

    def inputs(key):
        return dict(case=describe(key), dependencies=[describe(parent) for parent in jobs[key]["parents"]])

    last_cruise = max(category("cruise"), key=final)
    last_grid = max(category("grid"), key=final)
    last_fast = max(category("fast"), key=final)
    last_launch = max(category("launch"), key=final)
    last_case = max(jobs, key=final)
    first_launch = min((key for key in category("launch") if jobs[key]["supported"]), key=final)
    cruise_parents = {parent for key in category("cruise") for parent in jobs[key]["parents"] if jobs[parent]["phase"] == "cruise"}
    worst_parent = max(sorted(cruise_parents), key=wait)
    unrelated = max((key for key, job in jobs.items() if job["phase"] not in CG and job["kind"] not in {"gap", "alias"}), key=wait)
    critical = [last_case]
    while (parent := previous(critical[-1])) is not None:
        critical.append(parent)
    return dict(launch_s=final(first_launch), launch=describe(first_launch),
                provisional_cg_s=max(map(final, endpoints)), endpoints=[describe(key) for key in endpoints],
                last_grid_s=final(last_grid), grid_last=describe(last_grid), last_cruise_s=final(last_cruise),
                cruise_last=inputs(last_cruise), complete_cg_s=max(final(last_grid), final(last_cruise)),
                max_cruise_parent_wait_s=wait(worst_parent), max_cruise_parent=describe(worst_parent),
                max_unrelated_wait_s=wait(unrelated), max_unrelated=describe(unrelated),
                diagnostics={key: inputs(key) for key in ("low-speed.vsm", "flow5.cruise", "flow5.climb")},
                fast_last=inputs(last_fast), launch_last=inputs(last_launch), last_completion_s=final(last_case),
                last_dependency=[describe(key) for key in reversed(critical)],
                misses_s=dict(complete_cg=max(final(last_grid), final(last_cruise)) - 90., settlement=final(last_case) - 300.))


def build():
    protocol = (HERE / "protocol.md").read_bytes().replace(b"\r\n", b"\n")
    require(digest(protocol) == PROTOCOL_SHA, "Frozen DIRECT scheduling protocol changed")
    objects = direct_objects(include_vsm=False)
    captures, _ = client_capture()
    client = captures["run"]
    archived, scheduler = objects["saved_result"], objects["scheduler"]
    require(archived["run_id"] == client["response"]["run_id"] == RUN
            and archived["scheduler_evidence"]["sha256"] == client["response"]["scheduler_evidence"]["sha256"] == PINS["scheduler"],
            "Standalone scheduler is not bound to DIRECT")
    jobs = labels_from(archived, scheduler)
    queue = scheduler["events"]["queue"]
    initial = min(node["submitted_at"] for node in queue.values() if "submitted_at" in node)
    final = max(node["completed_at"] for node in queue.values())
    endpoints = [key for key in scheduler["observations"]["provisional_cg"]["source_ids"] if jobs[key]["phase"] == "grid"]
    require(len(endpoints) == 2, "Provisional CG does not bind both grid endpoints")
    actual_schedule = {key: dict(ready_s=node["ready_at"] - initial,
                                 dispatch_s=node.get("submitted_at", node.get("started_at", node["ready_at"])) - initial,
                                 settled_s=node["completed_at"] - initial) for key, node in queue.items()}
    actual = metrics(jobs, actual_schedule, endpoints)
    actual_order = sorted((node["submitted_at"], key) for key, node in queue.items() if "submitted_at" in node)
    baseline, candidate = simulate(jobs, promote=False), simulate(jobs, promote=True)
    baseline["metrics"], candidate["metrics"] = (metrics(jobs, arm["schedule"], endpoints) for arm in (baseline, candidate))
    a, b = baseline["metrics"], candidate["metrics"]
    residuals = {key: a[key] - actual[key] for key in BASELINE_GUARDS}
    differences = [dict(rank=rank, actual=key, replay=sim["case"])
                   for rank, ((_, key), sim) in enumerate(zip(actual_order, baseline["pool_dispatches"]), 1) if key != sim["case"]]
    same_causal_governors = all(actual[key]["case"] == a[key]["case"] for key in ("launch", "grid_last")) and all(
        actual[key]["case"]["case"] == a[key]["case"]["case"] for key in ("cruise_last", "fast_last"))
    baseline_ok = max(map(abs, residuals.values())) <= 2 and same_causal_governors
    limits = dict(launch_s=min(80, a["launch_s"] + 1), provisional_cg_s=min(50, a["provisional_cg_s"] + 2),
                  last_grid_s=min(295, a["last_grid_s"] * 1.05),
                  max_cruise_parent_wait_s=min(1560, a["max_cruise_parent_wait_s"]),
                  max_unrelated_wait_s=min(1800, a["max_unrelated_wait_s"] + 90),
                  last_completion_s=a["last_completion_s"] + 30, complete_cg_s=a["complete_cg_s"] * .8)
    tests = {key: dict(value_s=b[key], maximum_s=limit, passed=b[key] <= limit) for key, limit in limits.items()}
    opening = [item["case"] for item in baseline["pool_dispatches"] if item["priority"] < 0]
    after = [item["case"] for item in candidate["pool_dispatches"] if item["priority"] < 0]
    opening_ok = opening == after and len(opening) == 8
    nominal = baseline_ok and opening_ok and all(t["passed"] for t in tests.values())
    wire_case = next(e for e in client["events"] if e["event"] == "case_accounted" and e["case_id"] == actual["cruise_last"]["case"]["case"])
    epoch = queue[wire_case["case_id"]]["completed_at"] - wire_case["occurred_elapsed_s"]
    end = client["receipt"]["received_s"]
    return dict(schema="fw-m9-direct-schedule-v1", protocol_commit=PROTOCOL_COMMIT, protocol_sha256=PROTOCOL_SHA,
                scheduler_sha256=PINS["scheduler"], worker_slots=WORKERS, worker_memory_mib=WORKER_MEMORY_MIB,
                coordinator_mib=384, job_counts=dict(Counter(job["kind"] for job in jobs.values())),
                full_job_metadata=jobs, measured_outside_clock_s=dict(before_first_dispatch=initial-epoch,
                                                                      after_final_settlement=end-(final-epoch)),
                actual=dict(metrics=actual, order=actual_order, schedule=actual_schedule), static=baseline, promoted_cg=candidate,
                static_residual_vs_actual_s=residuals, static_order_divergences=differences,
                static_causal_governors_match=same_causal_governors, static_reference_passed=baseline_ok,
                protected_opening_passed=opening_ok, gates=tests,
                decision="nominate_for_separate_live_review" if nominal else "retain_static_baseline", new_solver_calls=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", type=Path)
    mode.add_argument("--verify", type=Path)
    args = parser.parse_args()
    raw = (json.dumps(build(), indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
    if args.verify:
        require(gzip.decompress(args.verify.read_bytes()) == raw, "Saved DIRECT scheduler replay differs")
        print(f"Verified {args.verify}")
    else:
        with args.write.open("wb") as path, gzip.GzipFile(filename="", fileobj=path, mode="wb", mtime=0) as handle:
            handle.write(raw)
        print(f"Wrote {args.write}")


if __name__ == "__main__":
    main()
