"""Replay the frozen public M5 private B19 queue with recorded costs and no native work."""

import argparse
import ast
from collections import Counter, defaultdict
from contextlib import ExitStack
from dataclasses import dataclass, replace
from functools import partial
import gzip
from hashlib import sha256
from io import BytesIO
import json
from math import fsum, isfinite
from pathlib import Path
from statistics import median
import sys
import tarfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
sys.path[:0] = [str(HERE.parent / "feasibility"), str(ROOT / "src")]
from analyze import FILES, M5, RELEASE_DIGESTS, ROUNDS, Store, closure, release, require, trace_jobs  # noqa: E402
from planeopt.fw_successor_roster import build_roster  # noqa: E402


PROTOCOL = "65738408a2555214f1e352702aa74ae2bd57b574"
PROTOCOL_SHA256 = "498da136c766099dbf5083b717b96fd3a55c5a81ccb545cb345683106466b343"
ARMS = "cruise-only", "fast-only", "joint"
MEMORY_MIB = 12288
PRIVATE = "d447a86d1cfeda671a76523477fd2034b241d58393d36061deacf54ff455ebba"
CASE_PHASES = {"cruise", "grid"}
GATES = {
    "first_launch_s": (20, 1), "provisional_cg_s": (30, 2), "last_grid_s": (90, 10),
    "worst_cruise_parent_wait_s": (135, 5), "worst_unrelated_wait_s": (335, 15),
    "complete_cg_s": (None, 3), "last_completion_s": (None, 5),
}


@dataclass(frozen=True)
class Work:
    key: str
    phase: str
    mode: str
    priority: int
    memory_mib: int
    parents: tuple[str, ...]
    child_keys: tuple[str, ...]
    is_primary: bool
    physical: bool
    execution: str
    native_attempts: int
    cost_s: float
    local: bool = False

    @property
    def structural_parent(self):
        return self.phase in {"cruise", "fast"} and self.mode == "off" and bool(self.child_keys)

    @property
    def unrelated_aero(self):
        return (self.phase in {"launch", "fast", "roll"} and self.execution != "declared-gap"
                and not self.structural_parent)


@dataclass(frozen=True)
class JobView:
    key: str
    phase: str
    mode: str
    priority: int
    ready_s: float
    duration_s: float
    memory_mib: int
    parents: tuple[str, ...]
    child_keys: tuple[str, ...]
    is_cruise_parent: bool
    is_fast_parent: bool
    is_primary: bool
    is_unrelated_aero: bool
    is_promoted: bool = False


def view(job, ready, estimate):
    role = job.structural_parent
    return JobView(job.key, job.phase, job.mode, job.priority, ready, estimate, job.memory_mib, job.parents,
                   job.child_keys, role and job.phase == "cruise", role and job.phase == "fast", job.is_primary,
                   job.unrelated_aero)


def dispatch_key(priority, phase, ready_at, cg_streak, *, prioritize_cg=False, cruise_parent=False):
    """Protect opening work and alternate boosted work with the oldest waiting phase."""
    if not prioritize_cg or priority <= 4:
        return priority, 0.
    if phase == "launch" and priority <= 6:
        return 4.125, priority
    if cruise_parent:
        return 4.375, ready_at
    if phase in ("cruise", "grid"):
        return 4.5, priority
    if cg_streak >= 3 and phase is not None:
        return 4.25, ready_at
    return priority, 0.


def ranking(job, ready, streak):
    historical_phase = job.phase if job.phase not in {"vsm", "flow5"} else None
    return dispatch_key(job.priority, historical_phase, ready, streak, prioritize_cg=True)


def protected(job):
    return job.priority <= 4 or (job.phase == "launch" and job.is_primary and job.priority <= 6)


def definitions(source, names):
    parts = ast.parse(source).body
    return {name: ast.dump(next(node for node in parts if getattr(node, "name", None) == name)) for name in names}


def verify_history(store, sample):
    source = store.fetch(sample["files"]["source.tar.gz"])
    with tarfile.open(fileobj=BytesIO(source), mode="r:gz") as archive:
        roster = archive.extractfile("src/planeopt/fw_successor_mission.py").read()
        scheduler = archive.extractfile("src/planeopt/fw_m5_schedule.py").read()
    local = (ROOT / "src/planeopt/fw_successor_roster.py").read_bytes()
    names = "_finite", "build_roster"
    require(definitions(roster, names) == definitions(local, names), "Historical roster implementation differs")
    require(definitions(scheduler, ["dispatch_key"]) == definitions(Path(__file__).read_bytes(), ["dispatch_key"]),
            "Historical priority implementation differs")
    return dict(source_object=sample["files"]["source.tar.gz"], scheduler_sha256=sha256(scheduler).hexdigest(),
                historical_mission_source_sha256=sha256(roster).hexdigest())


def load_samples():
    index = release(M5)
    campaign = index["campaigns"]["m5-follow-up"]
    output = []
    with ExitStack() as stack:
        store = Store(M5 / "release", None, index, stack)
        for round_name in ROUNDS:
            label = f"{round_name}-native-avl"
            sample = campaign["samples"][label]
            identity = verify_history(store, sample)
            ids = {name: sample["files"][name] for name in FILES}
            blobs = {name: store.fetch(key) for name, key in ids.items()}
            result = json.loads(gzip.decompress(blobs["result.json.gz"]))
            worker, provenance, client = [json.loads(blobs[name]) for name in ("worker-trace.json", "provenance.json", "client.json")]
            events = [json.loads(line) for line in blobs["client-events.jsonl"].splitlines()]
            scheduler = result["scheduler"]
            require(result["full_routine_measured"] and not result["mission_result"]["omitted"]
                    and provenance["avl_sha256"] == PRIVATE and provenance["workers"] == 5 and client["label"] == label
                    and ids["result.json.gz"] == client["result_sha256"] == events[-1]["sha256"]
                    and events[-1]["event"] == "result" and client["receipt_s"] == events[-1]["received_s"]
                    and ids["worker-trace.json"] == result["worker_trace_sha256"]
                    and scheduler == provenance["scheduler"] == worker["settings"]
                    and scheduler["retained"] and scheduler["mode"] == "queue" and scheduler["prioritize_cg"]
                    and scheduler["immediate_alias"] and not scheduler.get("earlier_cruise_parents")
                    and scheduler["memory_mib"] == MEMORY_MIB and scheduler["cpu_slots"] == 8
                    and worker["avl_attempts"] == result["avl_attempts"], "Archived private arm binding differs")
            trace = trace_jobs(result, worker)
            rows = result["mission_result"]["records"]
            roster = {row["id"]: row for row in build_roster(result["mission"])}
            published = {item["case_id"]: item for item in events if item["event"] == "case"}
            require(rows.keys() == roster.keys() == published.keys() and len(rows) == 147
                    and trace.keys() - rows.keys() == {"vsm", "flow5.cruise", "flow5.climb"}
                    and result["counts"]["process_starts"] == result["counts"]["operating_points"] == 106
                    and result["counts"]["retries"] == 0, "Archived plan or work count differs")
            cleanup = [e for e in worker["events"] if e["event"] == "pool_cleanup"]
            require(len(cleanup) == 1 and not cleanup[0]["forced"] and not cleanup[0]["interrupted"],
                    "Archived pool did not close cleanly")
            same_phase_children = defaultdict(list)
            for key, row in roster.items():
                seed = row["seed"]
                if seed in roster and row["phase"] == roster[seed]["phase"] and seed in trace[key].parents:
                    same_phase_children[seed].append(key)
            first = min(job.submitted for job in trace.values() if job.submitted is not None)
            last = max(job.complete for job in trace.values())
            jobs = {}
            for key in [*roster, "vsm", "flow5.cruise", "flow5.climb"]:
                row = rows.get(key, {})
                job = trace[key]
                local = job.submitted is None
                cost = job.complete - (job.ready if local else job.submitted)
                jobs[key] = Work(key, job.phase, row.get("mode", job.phase), job.priority, job.mib, job.parents,
                                 tuple(same_phase_children[key]), row.get("primary", False),
                                 published.get(key, {}).get("values", {}).get("lift_n") is not None,
                                 row.get("execution", "diagnostic"), job.attempts, cost, local)
            grid = sorted((row["condition"]["cg_xyz_m"][0], key) for key, row in roster.items() if row["phase"] == "grid")
            require(len(grid) == 9 and sum(j.native_attempts for j in jobs.values()) == 106
                    and sum(not j.local for j in jobs.values()) == 149, "Unexpected endpoint or work count")
            endpoints = (grid[0][1], grid[-1][1])
            observed = {key: dict(ready_s=j.ready - first,
                                  dispatch_s=(j.submitted if j.submitted is not None else j.ready) - first,
                                  finish_s=j.complete - first, pool_admission_s=None if j.submitted is None else j.start - j.submitted,
                                  handoff_s=j.complete - j.finish,
                                  started_pool_s=None if j.submitted is None else j.start - first,
                                  finished_pool_s=None if j.submitted is None else j.finish - first)
                        for key, j in trace.items()}
            serial = dict(before_first_dispatch_s=first - client["submitted_monotonic"],
                          after_last_completion_s=client["receipt_s"] - (last - client["submitted_monotonic"]))
            output.append(dict(label=label, identity=identity | {"sources": ids, "original_result": sample["original"]["result.json.gz"],
                                                                  "avl_sha256": PRIVATE, "mission_identity": result["mission_result"]["identity"]},
                               jobs=jobs, observed=observed, serial=serial, client_first_s=client["first_s"],
                               client_committed_s=client["receipt_s"], endpoints=endpoints))
    return output


def estimates(samples, held_out):
    training = defaultdict(list)
    for sample in samples:
        if sample["label"] == held_out["label"]:
            continue
        for job in sample["jobs"].values():
            if not job.local:
                for key in ((job.phase, job.mode, job.is_primary), (job.phase,), ()):
                    training[key].append(job.cost_s)
    out = {}
    for key, job in held_out["jobs"].items():
        if job.local:
            out[key] = 0.
            continue
        group = (job.phase, job.mode, job.is_primary)
        selected = training.get(group) or training.get((job.phase,)) or training[()]
        out[key] = median(selected)
    return out


def simulate(jobs, workers, estimates_s, chooser=None, *, budget=MEMORY_MIB):
    require(workers > 0 and budget > 0 and set(estimates_s) == jobs.keys(), "Invalid replay capacity or estimates")
    closure(jobs, jobs)
    require(all(isfinite(j.cost_s) and j.cost_s >= 0 and 0 <= j.memory_mib <= budget
                and (j.memory_mib == 0) == j.local for j in jobs.values()), "Invalid fixed job cost or reservation")
    clock = 0.
    memory = peak_mem = peak_workers = historical_streak = promoted_streak = 0
    pending = dict(jobs)
    running, ready, trace, done, decisions, idle_checks = {}, {}, {}, {}, [], []
    protected_breaches, fairness_breaches, grid_breaches = [], [], []
    while pending or running:
        # Coordinator sees all due jobs in their retained dispatch order. Exact aliases
        # settle on the coordinator at their recorded forwarding cost and use no slot.
        due = [key for key in running if trace[key]["finish_s"] <= clock]
        for key in due:
            memory -= jobs[key].memory_mib
            del running[key]
            done[key] = trace[key]["finish_s"]
        eligible = [key for key, job in pending.items() if all(p in done for p in job.parents)]
        for key in eligible:
            ready.setdefault(key, max((done[p] for p in jobs[key].parents), default=0.))
        aliases = [key for key in eligible if jobs[key].local]
        if aliases:
            for key in aliases:
                job = pending.pop(key)
                trace[key] = dict(ready_s=ready[key], dispatch_s=clock, finish_s=clock + job.cost_s)
                clock = done[key] = trace[key]["finish_s"]
            continue
        reference_order = eligible.copy()
        while len(running) < workers:
            reference_order.sort(key=lambda key: ranking(jobs[key], ready[key], historical_streak))
            baseline = next((key for key in reference_order if memory + jobs[key].memory_mib <= budget), None)
            if baseline is None:
                if reference_order:
                    idle_checks.append(dict(time_s=clock, reason="reservation", workers=len(running),
                                            reserved_mib=memory, ready_jobs=reference_order.copy()))
                break
            candidates = tuple(view(jobs[key], ready[key], estimates_s[key]) for key in eligible
                               if key in pending and memory + jobs[key].memory_mib <= budget)
            fitting = {item.key for item in candidates}
            relief = ranking(jobs[baseline], ready[baseline], historical_streak)[0] == 4.25
            protected_now = any(protected(jobs[item.key]) for item in (*candidates, *running.values()))
            selected, reason = ((baseline, "historical_baseline") if chooser is None else chooser(
                candidates, now_s=clock, running=tuple(running.values()), finished=frozenset(done),
                promoted_streak=promoted_streak, baseline_key=baseline, baseline_relief_due=relief))
            require(selected in fitting, "Priority choice must be a fitting ready job")
            job = pending.pop(selected)
            changed = selected != baseline
            promoted = changed and job.structural_parent and not protected(job)
            unrelated = [item for item in candidates if item.is_unrelated_aero]
            grid_idle = any(item.phase == "grid" for item in candidates) and not any(item.phase == "grid" for item in running.values())
            if changed and protected_now:
                protected_breaches.append(selected)
            if (changed and relief) or (promoted and unrelated and promoted_streak >= 2):
                fairness_breaches.append(selected)
            if promoted and grid_idle:
                grid_breaches.append(selected)
            if promoted and any(item.is_promoted for item in running.values()):
                fairness_breaches.append(selected)
            decisions.append(dict(job=selected, baseline=baseline, time_s=clock, reason=reason, promoted=promoted,
                                  baseline_relief_due=relief,
                                  promoted_streak_before=promoted_streak, fitting_unrelated=[item.key for item in unrelated],
                                  fitting_jobs=[item.key for item in candidates],
                                  memory_blocked_ready_jobs=[key for key in reference_order if key not in fitting],
                                  reserved_before_dispatch_mib=memory, memory_mib=memory + job.memory_mib,
                                  workers=len(running) + 1))
            if job.unrelated_aero:
                promoted_streak = 0
            elif promoted and unrelated:
                promoted_streak += 1
            memory += job.memory_mib
            running[selected] = replace(view(job, ready[selected], estimates_s[selected]), is_promoted=promoted)
            peak_mem, peak_workers = max(peak_mem, memory), max(peak_workers, len(running))
            trace[selected] = dict(ready_s=ready[selected], dispatch_s=clock, finish_s=clock + job.cost_s)
            reference_order.remove(selected)
            if job.priority > 4:
                historical_streak = historical_streak + 1 if job.phase in CASE_PHASES else 0
        if running:
            clock = min(trace[key]["finish_s"] for key in running)
        elif pending:
            raise ValueError("Replay blocked by dependencies or reservations")
    require(trace.keys() == jobs.keys() and len(decisions) == sum(not job.local for job in jobs.values()),
            "Replay did not preserve the exact job roster")
    for key, item in trace.items():
        job = jobs[key]
        require(item["finish_s"] == item["dispatch_s"] + job.cost_s
                and item["dispatch_s"] >= item["ready_s"]
                and all(trace[parent]["finish_s"] <= item["dispatch_s"] for parent in job.parents),
                f"Replay changed a fixed cost or dispatched an unready job: {key}")
    return dict(trace=trace, dispatch_decisions=decisions, blocked_dispatch_checks=idle_checks,
                resources=dict(peak_reserved_mib=peak_mem, peak_workers=peak_workers),
                dispatch_reasons=dict(Counter(d["reason"] for d in decisions)),
                changed_selections=sum(d["job"] != d["baseline"] for d in decisions),
                promotions=sum(d["promoted"] for d in decisions),
                work=dict(aliases=sum(job.local for job in jobs.values()), pool_jobs=len(decisions),
                          native_attempts=sum(job.native_attempts for job in jobs.values()),
                          fixed_pool_slot_s=fsum(job.cost_s for job in jobs.values() if not job.local)),
                protections=dict(opening_breaches=protected_breaches, fairness_breaches=fairness_breaches, grid_breaches=grid_breaches))


def measures(jobs, endpoints, trace):
    elapsed = {key: item["finish_s"] for key, item in trace.items()}
    wait = {key: item["dispatch_s"] - item["ready_s"] for key, item in trace.items()}
    nonlocal_jobs = {key for key, job in jobs.items() if not job.local}
    fast = {key: job.child_keys for key, job in jobs.items() if job.phase == "fast" and job.structural_parent}

    def record(key):
        return {"job": key, **trace[key], "ready_wait_s": wait[key]}

    def worst(nodes):
        return max(nodes, key=lambda key: (wait[key], key))

    first_launch = min((key for key, j in jobs.items() if j.phase == "launch" and j.physical), key=elapsed.get)
    first_aero = min((key for key, j in jobs.items() if j.physical), key=elapsed.get)
    grid = max((key for key, j in jobs.items() if j.phase == "grid"), key=elapsed.get)
    cruise = max((key for key, j in jobs.items() if j.phase == "cruise"), key=elapsed.get)
    cruise_parent = worst(key for key in nonlocal_jobs if jobs[key].phase == "cruise" and jobs[key].structural_parent)
    unrelated = worst(key for key in nonlocal_jobs if jobs[key].phase not in CASE_PHASES)
    final_key = max(elapsed, key=elapsed.get)
    final_chain = [final_key]
    while jobs[final_chain[-1]].parents:
        final_chain.append(max(jobs[final_chain[-1]].parents, key=elapsed.get))
    last_fast = max((child for children in fast.values() for child in children), key=elapsed.get)
    fast_parent = jobs[last_fast].parents[0]
    occupied = fsum(item["finish_s"] - item["dispatch_s"] for key, item in trace.items() if key in nonlocal_jobs)
    done = max(elapsed.values())
    unrelated_aero = worst(key for key in nonlocal_jobs if jobs[key].unrelated_aero)
    by_phase = {phase: record(worst(key for key in nonlocal_jobs if jobs[key].phase == phase))
                for phase in sorted({jobs[key].phase for key in nonlocal_jobs})}
    return dict(first_aero_s=elapsed[first_aero], first_launch_s=elapsed[first_launch],
                primary_launch={key: record(key) for key, job in jobs.items() if job.phase == "launch" and job.is_primary},
                provisional_cg_s=max(elapsed[key] for key in endpoints), endpoints={key: record(key) for key in endpoints},
                last_grid_s=elapsed[grid], last_grid=record(grid), last_cruise_s=elapsed[cruise], last_cruise=record(cruise),
                complete_cg_s=max(elapsed[grid], elapsed[cruise]), last_completion_s=done,
                worst_cruise_parent_wait_s=wait[cruise_parent], worst_cruise_parent=record(cruise_parent),
                worst_unrelated_wait_s=wait[unrelated], worst_unrelated=record(unrelated),
                worst_unrelated_aero=record(unrelated_aero), waits_by_phase=by_phase,
                all_fast_dependencies=[dict(parent=record(parent), children=[record(key) for key in children])
                                       for parent, children in fast.items()],
                last_fast_dependency=dict(parent=record(fast_parent), child=record(last_fast)),
                final_wait_chain=[record(key) for key in reversed(final_chain)],
                diagnostics={key: record(key) for key, job in jobs.items() if job.execution == "diagnostic"},
                occupied_slot_s=occupied, mean_occupied_slots=occupied / done,
                misses_s={"cg_90": max(0., max(elapsed[grid], elapsed[cruise]) - 90), "completion_300": max(0., done - 300)})


def assess(reference, arm, jobs, workers):
    a, b = reference["metrics"], arm["metrics"]
    failures = []
    checks = {}
    for field, (cap, delta) in GATES.items():
        increase = b[field] - a[field]
        passed = (cap is None or b[field] <= cap) and increase <= delta
        checks[field] = dict(value_s=b[field], reference_s=a[field], increase_s=increase, limit_s=cap, max_increase_s=delta,
                             passed=passed)
        if not passed:
            failures.append(field)
    opening = lambda item: [e["job"] for e in item["dispatch_decisions"] if e["time_s"] == 0.]
    if opening(reference) != opening(arm) or arm["protections"]["opening_breaches"]:
        failures.append("opening_precedence")
    if arm["protections"]["fairness_breaches"] or arm["protections"]["grid_breaches"]:
        failures.append("fairness_or_grid_protection")
    if (arm["resources"]["peak_reserved_mib"] > MEMORY_MIB or arm["resources"]["peak_workers"] > workers
            or arm["trace"].keys() != jobs.keys() or arm["work"] != reference["work"]):
        failures.append("work_or_admission")
    return dict(passed=not failures, failures=failures, checks=checks)


def score(rounds, enabled):
    result = {}
    for name in enabled:
        bases, variants = ([round_data["arms"][arm]["metrics"] for round_data in rounds[1:]] for arm in ("baseline", name))
        reduction = {key: 100 * (1 - median(x[key] for x in variants) / median(x[key] for x in bases))
                     for key in ("complete_cg_s", "last_completion_s")}
        failures = {data["label"]: data["arms"][name]["gate"]["failures"] for data in rounds
                    if not data["arms"][name]["gate"]["passed"]}
        impact = reduction["complete_cg_s"] >= 5 or reduction["last_completion_s"] >= 2
        result[name] = dict(qualifies=not failures and impact, guards_failed=failures, warm_reduction_percent=reduction,
                            improvement_gate_passed=impact)
    ranking_order = sorted((name for name in enabled if result[name]["qualifies"]),
                           key=lambda name: (-result[name]["warm_reduction_percent"]["complete_cg_s"],
                                             -result[name]["warm_reduction_percent"]["last_completion_s"], ARMS.index(name)))
    return dict(decision=ranking_order[0] if ranking_order else "retain-baseline", qualifying_order=ranking_order, variants=result)


def build(policies):
    protocol_sha = sha256((HERE / "protocol.md").read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    require(protocol_sha == PROTOCOL_SHA256, "Frozen scheduling protocol differs")
    policy_sha = sha256((HERE / "policy.py").read_bytes().replace(b"\r\n", b"\n")).hexdigest() if policies else None
    output = dict(schema="fw-m9-schedule-replay-v1", frozen_protocol_commit=PROTOCOL,
                  frozen_protocol_sha256=protocol_sha, policy_sha256=policy_sha,
                  historical_release_sha256=RELEASE_DIGESTS[M5], policies=list(policies), new_solver_calls=0, worker_scenarios={})
    samples = load_samples()
    for count in (5, 6):
        rounds = []
        for sample in samples:
            jobs, endpoints = (sample[name] for name in ("jobs", "endpoints"))
            fair_estimates = estimates(samples, sample)
            results = {}
            observed_metrics = measures(jobs, endpoints, sample["observed"])
            observed_metrics["occupied_pool_slots_s"] = fsum(job["finished_pool_s"] - job["started_pool_s"]
                                                             for job in sample["observed"].values()
                                                             if job["started_pool_s"] is not None)
            for name, chooser in {"baseline": None, **policies}.items():
                trial = simulate(jobs, count, fair_estimates, chooser)
                trial["metrics"] = measures(jobs, endpoints, trial["trace"])
                if name == "baseline":
                    trial["residual_vs_measured_five_s"] = {key: trial["metrics"][key] - observed_metrics[key] for key in GATES}
                else:
                    trial["gate"] = assess(results["baseline"], trial, jobs, count)
                results[name] = trial
            rounds.append(dict(label=sample["label"], identity=sample["identity"], observed=sample["observed"],
                               observed_metrics=observed_metrics, observed_client_first_s=sample["client_first_s"],
                               observed_client_committed_s=sample["client_committed_s"], omitted_serial=sample["serial"],
                               jobs={key: vars(job) | {"policy_estimate_s": fair_estimates[key]} for key, job in jobs.items()}, arms=results))
        output["worker_scenarios"][str(count)] = dict(workers=count, memory_mib=MEMORY_MIB, conditional=count == 6,
                                                      rounds=rounds, selection=score(rounds, list(policies)))
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--write", type=Path)
    modes.add_argument("--verify", type=Path)
    parser.add_argument("--baseline-only", action="store_true", help="Replay the unchanged historical priority only")
    args = parser.parse_args()
    policies = {}
    if not args.baseline_only:
        from policy import decide

        policies = {name: partial(decide, mode=name) for name in ARMS}
    raw = json.dumps(build(policies), indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.verify:
        saved = args.verify.read_bytes()
        require(gzip.decompress(saved).decode() == raw, "Saved scheduling evidence differs")
        print(f"Verified {args.verify}")
    else:
        with args.write.open("wb") as path, gzip.GzipFile(filename="", fileobj=path, mode="wb", mtime=0) as stream:
            stream.write(raw.encode())
        print(f"Wrote {args.write}")


if __name__ == "__main__":
    main()
