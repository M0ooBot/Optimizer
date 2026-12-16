"""Measure fixed-cost feasibility on released B19 traces, without running solvers."""

import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
from dataclasses import dataclass
from functools import cache
import gzip
from hashlib import sha256
import json
from math import fsum, isfinite
from pathlib import Path
from statistics import median
import sys
import tarfile


ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))
from tools.fw_m4_public_store import Store  # noqa: E402


STUDIES = ROOT / "docs/studies/fw-integration"
M5 = STUDIES / "m5-follow-up"
M6 = STUDIES / "m6/performance"
RELEASE_DIGESTS = {
    M5: "ffdbb153846739cc2ee0a46aaf8c759a104304810558ecffb4cce3f24fe6647c",
    M6: "bb16c1aae77b9297762b07f3d0910dd45e4a9517b10544671ad0f1ebaccb2872",
}
FILES = "client.json", "client-events.jsonl", "provenance.json", "result.json.gz", "worker-trace.json"
ARMS = "promoted-stock", "earlier-cruise", "fresh-workers", "native-avl"
ROUNDS = "cold", "warm-1", "warm-2", "warm-3"
MIB = 2**20
CG, FULL = 90, 300
EPS = 1e-5


def require(condition, message):
    if not condition:
        raise ValueError(message)


def interval(start, finish):
    require(isfinite(start) and isfinite(finish) and finish >= start, "Invalid trace interval")
    return finish - start


def digest(data):
    return sha256(data).hexdigest()


def read_json(path):
    return json.loads(path.read_bytes())


def stats(values):
    return dict(n=len(values), min=min(values), median=median(values), max=max(values))


@dataclass(frozen=True)
class Job:
    parents: tuple[str, ...]
    phase: str
    priority: int
    mib: int
    ready: float
    submitted: float | None
    start: float
    finish: float
    complete: float
    native: float
    attempts: int

    @property
    def duration(self):
        return self.finish - self.start


def trace_jobs(result, worker):
    trace = result["dependency_trace"]
    rows = result["mission_result"]["records"]
    require(rows.keys() <= trace.keys() and trace.keys() - rows.keys() == {"vsm", "flow5.cruise", "flow5.climb"},
            "Unexpected cases or diagnostic coverage")
    pools = defaultdict(dict)
    for event in worker["events"]:
        if event["event"] in {"pool_submit", "pool_start", "pool_finish"}:
            bucket = pools[event["job"]]
            require(event["event"] not in bucket, "Repeated pool event")
            bucket[event["event"]] = event
    jobs = {}
    for key, item in trace.items():
        parents = tuple(item["dependencies"])
        ready, complete = item["ready_at"], item["completed_at"]
        require(item["status"] == "settled" and len(set(parents)) == len(parents) and key not in parents
                and all(p in trace and trace[p]["completed_at"] <= ready for p in parents),
                f"Invalid completed dependencies for {key}")
        interval(ready, complete)
        kind = item["kind"]
        name = str((key,)) if kind == "case" else str(("flow5", key.split(".")[1])) if kind == "flow" else key
        row = rows.get(key, {})
        counts = row.get("counts", {})
        native, attempts = counts.get("native_s", 0), counts.get("process_starts", 0)
        mib, submitted = item["memory_mib"], item.get("submitted_at")
        if submitted is None:
            require(kind == "alias" and row["execution"] == "reused" and not counts and mib == 0
                    and parents == (row["shared_from"],) and rows[parents[0]]["execution"] == "dispatched",
                    f"Invalid immediate reuse for {key}")
            start = finish = complete
        else:
            pool = pools.pop(name)
            submit, start_event, finish_event = (pool[name] for name in ("pool_submit", "pool_start", "pool_finish"))
            start, finish = start_event["at"], finish_event["at"]
            require(ready <= submitted <= submit["at"] <= start <= finish <= complete
                    and start_event["slot_pid"] == finish_event["slot_pid"] and submit["memory_mib"] == mib
                    and submit["cpus"] == 1 and 0 <= native <= finish - start + EPS,
                    f"Pool and dependency clocks or resources disagree for {key}")
        jobs[key] = Job(parents, row.get("phase", "vsm" if kind == "sweep" else "flow5"), item["priority"], mib,
                        ready, submitted, start, finish, complete, native, attempts)
    require(not pools, "Unbound dispatched pool jobs")
    return jobs


def closure(jobs, targets):
    done, visiting = set(), set()

    def visit(key):
        require(key not in visiting, f"Dependency cycle at {key}")
        if key not in done:
            visiting.add(key)
            for parent in jobs[key].parents:
                visit(parent)
            visiting.remove(key)
            done.add(key)

    for target in targets:
        visit(target)
    return tuple(sorted(done))


def longest_chain(jobs, keys, cost):
    @cache
    def path(key):
        best, parent = max((path(p) for p in jobs[key].parents), default=(0., ()))
        return best + cost(jobs[key]), (*parent, key)

    return max(map(path, keys))


def observed_chain(jobs, targets, submission, receipt):
    key = max(targets, key=lambda k: jobs[k].complete)
    chain = []
    while key is not None:
        job = jobs[key]
        parent = max(job.parents, key=lambda k: jobs[k].complete, default=None)
        released = jobs[parent].complete if parent is not None else submission
        chain.append(dict(job=key, release_to_ready_s=job.ready - released,
                          ready_to_submit_s=(job.submitted if job.submitted is not None else job.complete) - job.ready,
                          submit_to_start_s=job.start - job.submitted if job.submitted is not None else 0.,
                          pool_s=job.duration, pool_finish_to_complete_s=job.complete - job.finish))
        key = parent
    return dict(chain=chain[::-1], trace_complete_s=max(jobs[k].complete for k in targets) - submission,
                trace_complete_to_client_s=receipt - (max(jobs[k].complete for k in targets) - submission))


def work_bounds(jobs, targets, caps, opening, tail, target):
    keys = closure(jobs, targets)
    slots = fsum(jobs[k].duration for k in keys)
    native = fsum(jobs[k].native for k in keys)
    memory = fsum(jobs[k].mib * jobs[k].duration for k in keys)
    chain, route = longest_chain(jobs, keys, lambda j: j.duration)
    native_chain, native_route = longest_chain(jobs, keys, lambda j: j.native)
    bounds = {}
    for workers, mib in caps:
        work_floor = slots / workers
        memory_floor = memory / mib
        floor = max(work_floor, memory_floor, chain)
        bounded_end = opening + floor + tail
        bounds[str(workers)] = dict(native_work_floor_s=native / workers, pool_work_floor_s=work_floor,
                                    static_memory_work_floor_s=memory_floor, resource_and_chain_floor_s=floor,
                                    remaining_target_budget_s=target - floor,
                                    fixed_serial_overhead_floor_s=bounded_end,
                                    remaining_target_budget_with_fixed_overhead_s=target - bounded_end)
    return dict(required_nodes=len(keys), pool_jobs=sum(jobs[k].submitted is not None for k in keys),
                native_attempts=sum(jobs[k].attempts for k in keys), native_worker_s=native, pool_worker_s=slots,
                pool_work_by_phase_s={phase: fsum(jobs[k].duration for k in keys if jobs[k].phase == phase)
                                      for phase in sorted({jobs[k].phase for k in keys})},
                longest_pool_chain_s=chain, longest_pool_chain=list(route), longest_native_chain_s=native_chain,
                longest_native_chain=list(native_route), limits=bounds)


def clipped_work(jobs, keys, horizon):
    return fsum(max(0., min(jobs[k].finish, horizon) - jobs[k].start) for k in keys)


def occupancy(jobs):
    events = [(time, delta) for job in jobs.values() if job.duration
              for time, delta in ((job.start, 1), (job.finish, -1))]
    active = peak = 0
    for _, delta in sorted(events):
        active += delta
        peak = max(peak, active)
    return peak


def sample_analysis(store, sample, label):
    ids = {name: sample["files"][name] for name in FILES}
    raw = {name: store.fetch(key) for name, key in ids.items()}
    client, prov, worker = [json.loads(raw[name]) for name in ("client.json", "provenance.json", "worker-trace.json")]
    events = [json.loads(line) for line in raw["client-events.jsonl"].splitlines()]
    result = json.loads(gzip.decompress(raw["result.json.gz"]))
    scheduler, first = result["scheduler"], client["first_s"]
    receipt, epoch = client["receipt_s"], client["submitted_monotonic"]
    require(client["label"] == label and result["full_routine_measured"]
            and client["result_sha256"] == events[-1]["sha256"] == ids["result.json.gz"]
            and events[-1]["event"] == "result" and events[-1]["received_s"] == receipt
            and result["worker_trace_sha256"] == ids["worker-trace.json"]
            and scheduler == worker["settings"] == prov["scheduler"]
            and result["avl_attempts"] == worker["avl_attempts"], f"Request binding differs for {label}")
    require(all(isfinite(e["received_s"]) and 0 <= e["received_s"] <= receipt for e in events)
            and all(x["received_s"] <= y["received_s"] for x, y in zip(events, events[1:])),
            "Invalid client receipt order")
    starts = [e for e in worker["events"] if e["event"] == "pool_start"]
    worker_processes = {e["worker_pid"] for e in worker["events"] if e["event"] == "pool_finish"}
    cleanup = [e for e in worker["events"] if e["event"] == "pool_cleanup"]
    require(len(cleanup) == 1 and not cleanup[0]["forced"] and not cleanup[0]["interrupted"], "Unclean pool close")
    rows = result["mission_result"]["records"]
    received = {e["case_id"]: e for e in events if e["event"] == "case"}
    require(len(rows) == 147 and rows.keys() == received.keys() and not result["mission_result"]["omitted"]
            and len(received) == sum(e["event"] == "case" for e in events)
            and all(received[k]["phase"] == v["phase"] and received[k]["execution"] == v["execution"] for k, v in rows.items()),
            "Case receipt coverage differs from committed result")
    cg_event = [e for e in events if e["event"] == "preliminary_cg_stability"]
    require(len(cg_event) == 1 and cg_event[0]["received_s"] == first["preliminary_cg_stability"],
            "Expected one complete CG and stability receipt")
    by_phase = {phase: {k for k, r in rows.items() if r["phase"] == phase} for phase in ("grid", "cruise")}
    require({phase: len(keys) for phase, keys in by_phase.items()} == {"grid": 9, "cruise": 24}
            and all(cg_event[0][phase].keys() == keys for phase, keys in by_phase.items()),
            "Complete CG event lacks required rows")
    jobs = trace_jobs(result, worker)
    native_events = result["avl_attempts"]
    started = {(e["pid"], e["start_ticks"]): e for e in native_events if e["event"] == "avl_start"}
    exited = {(e["pid"], e["start_ticks"]): e for e in native_events if e["event"] == "avl_reaped"}
    require(len(native_events) == 212 and len(started) == len(exited) == 106 and started.keys() == exited.keys()
            and all(e["returncode"] == 0 and e["at"] >= started[key]["at"]
                    and all(e[field] == started[key][field] for field in
                            ("work", "worker_pid", "operating_point", "command_sha256", "lattice_sha256"))
                    for key, e in exited.items()), "Missing, repeated or mismatched fresh AVL process records")
    recorded = Counter(key for e in started.values() for key in e["work"])
    require(recorded == {key: j.attempts for key, j in jobs.items() if j.attempts}, "AVL attempts differ by case")
    cg_targets = set().union(*by_phase.values())
    cg_keys = set(closure(jobs, cg_targets))
    protected = {k for k, j in jobs.items() if j.priority <= 4}
    riders = protected - cg_keys
    complete_cg = first["preliminary_cg_stability"]
    require(all(jobs[k].complete <= epoch + complete_cg + EPS for k in cg_keys)
            and max(j.complete for j in jobs.values()) <= epoch + receipt + EPS,
            "Client receipt precedes required traced work")
    require(len(starts) == 149 and len(rows) + 3 == len(jobs)
            and sum(j.attempts for j in jobs.values()) == result["counts"]["process_starts"] == 106
            and abs(fsum(j.native for j in jobs.values()) - result["counts"]["native_s"]) < EPS,
            "Pool or native work differs from committed accounting")
    birth = interval(epoch, min(j.start for j in jobs.values() if j.submitted is not None))
    tail = interval(max(j.complete for j in jobs.values()), epoch + receipt)
    caps = [(n, scheduler["memory_mib"]) for n in ([5, 6] if label != "pressure-cold" else [2])]
    peak_service = client["resources"]["peak_sampled_service_tree_rss_bytes"] / MIB
    client_rss = client["resources"]["client_rss_at_reply_bytes"] / MIB
    job_counts = Counter(e["event"] for e in worker["events"])
    resources = dict(scheduler=scheduler, logical_cpu_affinity=prov["affinity"], math_threads=prov["threads"],
                     configured_workers=prov["workers"], distinct_workers=len(worker_processes), peak_pool_slots=occupancy(jobs),
                     mean_occupied_workers=client["resources"]["mean_occupied_workers"],
                     mean_busy_logical_cpus=client["resources"]["mean_busy_logical_cpus"],
                     peak_active_claim_mib=max(e["reserved_memory_mib"] for e in starts),
                     peak_active_plus_idle_claim_mib=max(e["total_accounted_memory_mib"] for e in starts),
                     peak_worker_tree_mib=worker["peak_sampled_pool_rss_bytes"] / MIB,
                     peak_idle_context_mib=worker["peak_sampled_idle_rss_bytes"] / MIB,
                     peak_service_tree_mib=peak_service, client_reply_rss_mib=client_rss,
                     minimum_admission_host_available_mib=min(e["available_host_memory_mib"] for e in starts),
                     minimum_admission_host_margin_mib=min(e["available_host_memory_mib"] - e["outstanding_host_memory_mib"]
                                                           for e in starts),
                     pool_queue_wait_sum_s=fsum(e["queue_wait_s"] for e in starts),
                     pool_host_waits=job_counts["pool_wait_host_memory"], pool_resets=job_counts["pool_reset"],
                     host_pressure_before=client["before_load"], host_pressure_after=client["after_load"])
    high_claim = max(j.mib for j in jobs.values())
    require(resources["peak_pool_slots"] <= prov["workers"] <= len(prov["affinity"]) == scheduler["cpu_slots"]
            and max(e["reserved_cpus"] for e in starts) <= scheduler["cpu_slots"]
            and resources["peak_active_plus_idle_claim_mib"] <= scheduler["memory_mib"]
            and all(value == "1" for value in prov["threads"].values()), "Pool exceeds traced resource allocation")
    resources["admission_screen"] = {
        str(n): dict(all_high_active_claim_mib=n * high_claim,
                     budget_left_after_fixed_active_claim_mib=mib - n * high_claim,
                     add_one_claim_to_sampled_service_and_client_mib=(peak_service + client_rss + high_claim
                                                                      if n == prov["workers"] + 1 else None))
        for n, mib in caps
    }
    observed = {k: first[k] for k in ("bound_geometry", "aerodynamic", "launch_loading_control", "preliminary_low_speed",
                                      "provisional_cg_stability", "preliminary_cg_stability")}
    observed.update(receipt=receipt, last_grid=max(received[k]["received_s"] for k in by_phase["grid"]),
                    last_cruise=max(received[k]["received_s"] for k in by_phase["cruise"]))
    first_finish = min(j.finish for j in jobs.values() if j.submitted is not None)
    initial_wave = {k for k in protected if jobs[k].start < first_finish}
    cruise_parents = {parent for k in by_phase["cruise"] for parent in jobs[k].parents
                      if parent in by_phase["cruise"]}
    waits = {k: j.submitted - j.ready for k, j in jobs.items() if j.submitted is not None}
    unrelated = {k for k in waits if jobs[k].phase not in ("cruise", "grid")}
    wait_limits = {name: max((dict(case_id=k, seconds=waits[k]) for k in keys),
                             key=lambda item: (item["seconds"], item["case_id"]))
                   for name, keys in (("cruise_parent", cruise_parents), ("outside_cg", unrelated))}
    opening = dict(first_pool_start_s=birth, observed_initial_wave=sorted(initial_wave), protected=[dict(job=k, phase=jobs[k].phase, priority=jobs[k].priority,
                                                           pool_start_s=jobs[k].start - epoch, pool_s=jobs[k].duration,
                                                           complete_s=jobs[k].complete - epoch)
                                                     for k in sorted(protected, key=lambda k: jobs[k].start)],
                   non_cg_protected_pool_s=fsum(jobs[k].duration for k in riders),
                   non_cg_pool_work_through_complete_cg_s=clipped_work(jobs, jobs.keys() - cg_keys, epoch + complete_cg),
                   cg_pool_work_through_complete_cg_s=clipped_work(jobs, cg_keys, epoch + complete_cg))
    return dict(label=label, sources=ids, source_revision=prov["source_revision"], avl_sha256=prov["avl_sha256"],
                mission_identity=result["mission_result"]["identity"], counts=result["counts"],
                vsm_counts=result["vsm"]["counts"], flow5_counts=result["flow5"]["counts"],
                row_execution_counts=dict(Counter(row["execution"] for row in rows.values())),
                aliases={k: rows[k]["shared_from"] for k in rows if rows[k]["execution"] == "reused"},
                power_events=dict(Counter(e["event"] for e in worker["power_events"])),
                native_s_by_case={k: j.native for k, j in jobs.items() if j.attempts},
                native_attempts_by_case={k: j.attempts for k, j in jobs.items() if j.attempts},
                observations_s=observed, opening=opening, max_ready_to_submit_wait=wait_limits,
                measured_serial_after_all_trace_s=tail,
                publication_s=client["publication_s"], verification_s=result["verification_s"],
                full=work_bounds(jobs, jobs.keys(), caps, birth, tail, FULL),
                cg=work_bounds(jobs, cg_targets, caps, birth, 0., CG),
                cg_with_initial_wave=work_bounds(jobs, cg_targets | initial_wave, caps, birth, 0., CG),
                cg_with_protected_opening=work_bounds(jobs, cg_targets | protected, caps, birth, 0., CG),
                complete_cg_wait_chain=observed_chain(jobs, cg_targets, epoch, complete_cg),
                receipt_wait_chain=observed_chain(jobs, jobs.keys(), epoch, receipt), resources=resources)


def release(path):
    index = (path / "release/release.json").read_bytes()
    require(digest(index) == RELEASE_DIGESTS[path], f"Release index differs for {path.name}")
    return json.loads(index)


def paired(samples, old_report):
    result = {}
    for arm in ARMS[1:]:
        rounds = []
        for group in ROUNDS:
            baseline = samples[f"{group}-promoted-stock"]
            variant = samples[f"{group}-{arm}"]
            gate_key = f"{group}-{'worker-lifetime' if arm == 'fresh-workers' else arm}"
            gate = old_report["paired_decisions"][gate_key]
            require(gate["qualifies"] and not gate["native_work_changes"]
                    and baseline["native_attempts_by_case"] == variant["native_attempts_by_case"]
                    and all(baseline[k] == variant[k] for k in ("aliases", "row_execution_counts", "vsm_counts", "flow5_counts")),
                    f"Like-for-like paired comparison failed for {gate_key}")
            larger = set(baseline["observations_s"])
            delta = {k: variant["observations_s"][k] - baseline["observations_s"][k] for k in sorted(larger)}
            pct = {k: 100 * delta[k] / baseline["observations_s"][k] for k in delta}
            native = {k: 100 * (variant["native_s_by_case"][k] / wall - 1)
                      for k, wall in baseline["native_s_by_case"].items()}
            rounds.append(dict(round=group, baseline=baseline["label"], variant=variant["label"],
                               evidence_gate=gate_key, seconds_change=delta, relative_percent_change=pct,
                               summed_native_percent_change=100 * (variant["full"]["native_worker_s"]
                                                                    / baseline["full"]["native_worker_s"] - 1),
                               per_case_native_percent_change=stats(list(native.values())),
                               native_case_worse=sum(value > 0 for value in native.values()),
                               ideal_five_worker_native_saving_s=(baseline["full"]["native_worker_s"]
                                                                  - variant["full"]["native_worker_s"]) / 5))
        warm = rounds[1:]
        summary = {k: dict(seconds_change=stats([r["seconds_change"][k] for r in warm]),
                           paired_percent_change=stats([r["relative_percent_change"][k] for r in warm]),
                           percent_change_of_medians=100 * (median(samples[r["variant"]]["observations_s"][k] for r in warm)
                                                           / median(samples[r["baseline"]]["observations_s"][k] for r in warm) - 1))
                   for k in rounds[0]["seconds_change"]}
        result[arm] = dict(rounds=rounds, warm=summary)
    return result


def build():
    m5, m6 = release(M5), release(M6)
    campaign = m5["campaigns"]["m5-follow-up"]
    order = [f"{group}-{arm}" for i, group in enumerate(ROUNDS) for arm in (ARMS if i % 2 == 0 else ARMS[::-1])]
    require(campaign["schedule"] == order and campaign["samples"].keys() == set(order), "Unexpected campaign order")
    with ExitStack() as stack:
        stock_store = Store(M5 / "release", None, m5, stack)
        pressure_store = Store(M6 / "release", None, m6, stack)
        samples = {label: sample_analysis(stock_store, campaign["samples"][label], label) for label in order}
        constrained = sample_analysis(pressure_store, m6["sample"], "pressure-cold")
    report_path, host_path = M5 / "results.json", M5 / "host/rollup.json"
    old_report = read_json(report_path)
    host = read_json(host_path)
    for label, value in samples.items():
        require(value["observations_s"]["receipt"] == old_report["samples"][label]["receipt_s"]
                and value["observations_s"]["preliminary_cg_stability"]
                == old_report["samples"][label]["first_s"]["preliminary_cg_stability"],
                f"Client clocks differ from the published paired report for {label}")
        value["host_observer"] = host[label]
    native_path = M5 / "native/velocity-evidence.tar.gz"
    native_bytes = native_path.read_bytes()
    require(digest(native_bytes) == "b66a7d4c110a3bc1ec9188969444cce4b11a6f225096aa31d2455ca535b5b33e",
            "Isolated native archive digest differs")
    with tarfile.open(native_path, "r:gz") as archive:
        isolated = json.load(archive.extractfile("report.json"))
    require(isolated["eligible"] and len(isolated["rows"]) == 12, "Isolated effect claim lacks its screening evidence")
    constrained["protocol_nice"] = m6["report"]["protocol_nice"]
    return dict(schema="fw-m9-public-feasibility-v1", release_sha256={path.relative_to(STUDIES).as_posix(): hexdigest
                                                                       for path, hexdigest in RELEASE_DIGESTS.items()},
                auxiliary_sha256={path.relative_to(STUDIES).as_posix(): digest(path.read_bytes().replace(b"\r\n", b"\n"))
                                  for path in (report_path, host_path)},
                schedule=order, samples=samples, constrained_control=constrained,
                paired=paired(samples, old_report), isolated_native=isolated, new_solver_calls=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", type=Path)
    mode.add_argument("--verify", type=Path)
    args = parser.parse_args()
    data = json.dumps(build(), sort_keys=True, indent=2, allow_nan=False) + "\n"
    if args.verify:
        require(args.verify.read_text(encoding="utf-8") == data, "Saved feasibility report differs")
        print(f"Verified {args.verify}")
    else:
        args.write.write_bytes(data.encode())
        print(f"Wrote {args.write}")


if __name__ == "__main__":
    main()
