"""Summarize committed M5 timings and review saved optimizer and CFD evidence."""

import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path

from tools import fw_m4_benchmark as m4
from tools import fw_m5_benchmark as campaign
from tools.fw_m3_benchmark_evidence import atomic, encoded
from tools.fw_m5_gates import diagnostic_changes


def pool_intervals(events):
    """Join dispatch and result at the slot, even if a resident context was reset."""
    pending = {}
    intervals = {}
    for event in events:
        name = event["event"]
        if name == "pool_start":
            if event["slot_pid"] in pending:
                raise ValueError("Pool slot started a second job before settling the first")
            pending[event["slot_pid"]] = event
        elif name == "pool_finish":
            start = pending.pop(event["slot_pid"])
            if start["job"] != event["job"] or event["at"] < start["at"]:
                raise ValueError("Pool entry and settlement have inconsistent jobs or clocks")
            intervals[event["job"]] = dict(started_at=start["at"], worker_finished_at=event["at"],
                                            worker_pid=event["worker_pid"])
    if pending:
        raise ValueError("Committed sample has unsettled worker intervals")
    return intervals


def critical_path(nodes, *, submitted, committed, received):
    """Walk the latest-settling observed predecessor, then account for each time gap."""
    if not all(isfinite(value) for value in (submitted, committed, received)) or submitted > committed or committed > received:
        raise ValueError("Submitted, committed and received clocks are inconsistent")
    settled = {key: node for key, node in nodes.items() if "completed_at" in node}
    for key, node in settled.items():
        clocks = [node[field] for field in ("ready_at", "submitted_at", "started_at", "worker_finished_at", "completed_at")
                  if field in node]
        if (not all(isfinite(value) for value in clocks) or not submitted <= clocks[0] <= clocks[-1] <= committed
                or any(left > right + 1e-8 for left, right in zip(clocks, clocks[1:]))):
            raise ValueError(f"Inconsistent observed timestamps at {key}")
        if any(dep not in settled or settled[dep]["completed_at"] > clocks[-1]
               for dep in node["dependencies"]):
            raise ValueError(f"Invalid observed dependency at {key}")
    path = []
    if settled:
        key = max(sorted(settled), key=lambda key: settled[key]["completed_at"])
        seen = set()
        while key is not None:
            if key in seen:
                raise ValueError("Critical path has cyclic dependencies")
            seen.add(key)
            node = settled[key]
            path.append((key, node))
            dependencies = node["dependencies"]
            key = max(sorted(dependencies), key=lambda key: settled[key]["completed_at"]) if dependencies else None

    cursor = submitted
    stages = []
    for key, node in reversed(path):
        completed = node["completed_at"]
        if completed < cursor:
            raise ValueError(f"Dependency completion follows its consumer at {key}")
        record = dict(job=key, kind=node["kind"], interval_source=node.get("interval_source"),
                      completed_s=completed - submitted)
        for field in ("case_ids", "worker_pid"):
            if field in node:
                record[field] = node[field]
        # Independent work can overlap in the phase-order control. Clip measured
        # milestones to the remaining causal interval to avoid double-counting.
        for field, value in (
            ("readiness_s", node.get("ready_at")),
            ("dispatch_wait_s", node.get("submitted_at")),
            ("slot_wait_s", node.get("started_at")),
            ("work_s", node.get("worker_finished_at")),
            ("result_transfer_s", completed if "worker_finished_at" in node else None),
        ):
            if value is not None:
                finish = max(cursor, min(value, completed))
                record[field] = finish - cursor
                cursor = finish
        if cursor != completed:
            record["unattributed_s"] = completed - cursor
            cursor = completed
        stages.append(record)
    tail = committed - cursor
    delivery = received - committed
    if tail < 0 or delivery < 0:
        raise ValueError("Committed and received clocks conflict with observed work")
    return dict(stages=stages, post_work_to_commit_s=tail, delivery_s=delivery,
                elapsed_s=received - submitted)


def queued_nodes(result, pool):
    nodes = {}
    for key, task in result["dependency_trace"].items():
        node = task.copy()
        if task["kind"] == "flow":
            interval = pool.get(str(("flow5", key.removeprefix("flow5."))))
            if interval:
                node.update(interval, interval_source="pool dispatch to settlement")
        elif "worker_finished_at" in node:
            node["interval_source"] = "worker start to finish"
        nodes[key] = node
    return nodes


def phase_nodes(result, pool):
    nodes = {}
    previous = None
    for gate in result["critical_path"]["serial_wave_gates"]:
        name = gate["wave"]
        start = result["server_started"] + gate["start_s"]
        completed = result["server_started"] + gate["end_s"]
        started = start + gate["queue_and_preparation_s"]
        nodes[name] = dict(kind="phase gate", dependencies=[previous] if previous else [],
                           ready_at=start, submitted_at=start, started_at=started,
                           worker_finished_at=started + gate["worker_s"], completed_at=completed,
                           case_ids=gate["case_ids"], interval_source="latest phase worker start to finish")
        previous = name
    sweep = result["vsm"]
    sweep_pool = pool.get("vsm", {})
    nodes["vsm"] = dict(kind="sweep", dependencies=[], started_at=sweep["started"],
                        worker_finished_at=sweep["finished"],
                        completed_at=max(sweep["finished"], sweep_pool.get("worker_finished_at", 0)),
                        interval_source="worker start to finish")
    flow = pool.get(str(("flow5", None)))
    if flow:
        nodes["flow5"] = dict(flow, kind="flow", dependencies=[key for key in (previous, "vsm") if key],
                              completed_at=flow["worker_finished_at"], interval_source="pool dispatch to settlement")
    return nodes


def timing_stats(values):
    if not values:
        return None
    return dict(n=len(values), **m4.statistics(values))


def trace_resources(trace):
    starts = [event for event in trace["events"] if event["event"] == "pool_start"]
    wait = [event["queue_wait_s"] for event in starts]
    host_waiting = {}
    host_wait = []
    for event in trace["events"]:
        if event["event"] == "pool_wait_host_memory":
            host_waiting[event["job"]] = event
        elif event["event"] == "pool_start" and (before := host_waiting.pop(event["job"], None)):
            host_wait.append(dict(job=event["job"], elapsed_s=event["at"]-before["at"],
                                  available_mib=before["available_memory_mib"],
                                  outstanding_mib=before["outstanding_memory_mib"],
                                  requested_additional_mib=before["additional_memory_mib"]))
    return dict(peak_worker_tree_rss_bytes=trace["peak_sampled_pool_rss_bytes"],
                peak_idle_context_rss_bytes=trace["peak_sampled_idle_rss_bytes"],
                peak_claimed_mib=max((event["total_accounted_memory_mib"] for event in starts), default=0),
                peak_claimed_cpus=max((event["reserved_cpus"] for event in starts), default=0),
                pool_queue_wait_s=timing_stats(wait),
                pool_sum_queue_wait_s=sum(wait),
                host_memory_waits=host_wait,
                pool_events=dict(Counter(event["event"] for event in trace["events"])))


def scheduler_wait(nodes, records):
    groups = {}
    for key, node in nodes.items():
        if "ready_at" not in node or "submitted_at" not in node:
            continue
        row = records.get(key)
        phase = row["phase"] if row else node["kind"]
        group = groups.setdefault((node["kind"], phase, node["priority"]), [])
        group.append((node["submitted_at"] - node["ready_at"], key, "first_contention_at" in node))
    summaries = []
    for (kind, phase, priority), jobs in sorted(groups.items()):
        maximum, case, _ = max(jobs)
        summaries.append(dict(kind=kind, phase=phase, priority=priority, jobs=len(jobs),
                              observed_contention_jobs=sum(contended for _, _, contended in jobs),
                              max_wait_s=maximum, max_wait_job=case,
                              summed_wait_s=sum(wait for wait, _, _ in jobs),
                              wait_s=timing_stats([wait for wait, _, _ in jobs])))
    return summaries


def verify_provenance(folder, manifest, result, *, arm=None):
    stamp = m4.read_json(folder / "provenance.json")
    source = manifest["source"]
    expected = dict(source_revision=source["source_revision"], affinity=manifest["cpus"],
                    workers=manifest["workers"], threads=source["threads"],
                    inputs_sha256=source["fixture_sha256"], mission_sha256=manifest["mission_sha256"],
                    avl_sha256=(arm or {}).get("avl_sha256", manifest["avl_sha256"]), flow5_sha256=manifest["flow5_sha256"],
                    flow5_runtime_sha256=source["flow5_runtime_sha256"],
                    python=source["python"], kernel=source["kernel"], scheduler=result["scheduler"],
                    switches=result["switches"])
    changed = [key for key, value in expected.items() if stamp.get(key) != value]
    hashes = source["source_protocol_sha256"]
    changed.extend(key for key, value in hashes.items()
                   if key != "pyproject.toml" and stamp["source_sha256"].get(key) != value)
    patch = gzip.decompress((folder / "tracked.patch.gz").read_bytes())
    if patch or stamp["source_status"] or stamp["tracked_patch_sha256"] != sha256(patch).hexdigest():
        changed.append("working tree")
    if changed:
        raise ValueError(f"Sample provenance differs for {folder.name}: {', '.join(changed)}")
    return stamp


def verified_pair(path, inputs, *, scheduling, experiment=None, native_folders=None,
                  native_audit_frozen=False):
    from tools.fw_m4_benchmark_comparison import audit
    from tools.fw_m5_gates import review, review_followup

    data = path.read_bytes() if path.exists() else None
    stored = json.loads(data) if data is not None else None
    raw, sweeps, clients = zip(*inputs, strict=True)
    reproduced = (campaign.audit_results(raw, sweeps, experiment=experiment)
                  if experiment == campaign.M5_FOLLOWUP else audit(*raw, native_vsm=sweeps))
    missing = [{phase: row["case_id"] for phase, row in result["flow5"]["comparisons"].items()
                if "pitch_discrepancy" not in row} for result in raw]
    # The frozen analyzer assumes all compared states report a pitch warning.
    # Keep physical evidence intact and interpret a missing warning as a failed gate.
    gate_inputs = [
        result | {"flow5": result["flow5"] | {
            "comparisons": {phase: {"pitch_discrepancy": False} | row
                            for phase, row in result["flow5"]["comparisons"].items()}
        }} if gaps else result
        for result, gaps in zip(raw, missing, strict=True)
    ]
    followup = experiment in (campaign.FOLLOWUP, campaign.THREE_ARM_FOLLOWUP, campaign.M5_FOLLOWUP)
    if experiment != campaign.M5_FOLLOWUP:
        reproduced["review"] = (review_followup(reproduced, raw, sweeps, strict_flow=experiment == campaign.FOLLOWUP)
                                if followup else review(reproduced, gate_inputs, sweeps, scheduling=scheduling))
    if native_folders is not None:
        def fetch_blob(index, digest):
            return m4.read_blob(native_folders[index], raw[index]["blob_index"], digest)

        if native_audit_frozen:
            campaign.exact_native_pair(reproduced, raw, sweeps, fetch_blob)
    reproduced["timing_targets"] = [client["targets"] for client in clients]
    if stored is not None and encoded(reproduced) != encoded(stored):
        raise ValueError(f"Saved pair audit differs from committed observations: {path.name}")
    changes = diagnostic_changes(reproduced) if scheduling else {}
    summary = pair_summary(reproduced)
    if native_folders is not None and not native_audit_frozen:
        exact = {"review": {"qualifies": True, "disqualifiers": []}}
        campaign.exact_native_pair(exact, raw, sweeps, fetch_blob)
        summary["offline_exact_native_pair"] = exact["review"]["exact_native_pair"]
        summary["qualifies"] &= exact["review"]["qualifies"]
        summary["disqualifiers"] = [*summary["disqualifiers"], *exact["review"]["disqualifiers"]]
    if (changes or any(missing)) and not followup:
        summary["qualifies"] = False
        summary["disqualifiers"] = [*summary["disqualifiers"],
                                    *({"diagnostic": key, "reason": "Scheduling changed diagnostic outcomes"}
                                      for key in changes),
                                    *({"diagnostic": phase, "case_id": key, "side": side,
                                       "reason": "Required flow5 pitch warning field is missing"}
                                      for side, gaps in zip(("control", "candidate"), missing, strict=True)
                                      for phase, key in gaps.items())]
    return summary | {
        "audit_sha256": sha256(data).hexdigest() if data is not None else None,
        "reproduced_audit_sha256": sha256(encoded(reproduced)).hexdigest(),
        "result_sha256": [client["result_sha256"] for client in clients],
        "diagnostic_changes": changes,
        "missing_flow5_pitch_warnings": missing,
    }


def summarize_sample(folder, result, client):
    trace = m4.read_json(folder / "worker-trace.json")
    pools = pool_intervals(trace["events"])
    nodes = queued_nodes(result, pools) if result["scheduler"]["mode"] == "queue" else phase_nodes(result, pools)
    submitted = client["submitted_monotonic"]
    chain = critical_path(nodes, submitted=submitted, committed=submitted + client["committed_s"],
                          received=submitted + client["receipt_s"])
    rows = result["mission_result"]["records"]
    flow = result["flow5"]["comparisons"]
    flow_time = {phase: sum(float(item.get("worker", 0)) for item in row["timings_s"].values()
                            if isinstance(item, dict)) for phase, row in flow.items()}
    occupied = sum(client["resources"]["worker_occupied_s"].values())
    if flow_intervals := [value for job, value in pools.items() if job.startswith("('flow5',")]:
        occupied += sum(item["worker_finished_at"] - item["started_at"] for item in flow_intervals)
    sample = dict(result_sha256=client["result_sha256"], receipt_s=client["receipt_s"],
                  first_s=client["first_s"], stages=client["stages"], targets=client["targets"],
                  critical_path=chain,
                  scheduler_pre_submit_wait=scheduler_wait(result["dependency_trace"], rows),
                  native_counts=result["counts"],
                  vsm_counts=result["vsm"]["counts"], flow5_counts=result["flow5"]["counts"],
                  flow5_native_worker_s=flow_time, phase_intervals=result["phase_intervals"],
                  resources=client["resources"] | trace_resources(trace) |
                  {"summed_worker_occupancy_including_flow_slots_s": occupied},
                  pressure={"before": client["before_load"], "after": client["after_load"]},
                  execution_counts=dict(Counter(row["execution"] for row in rows.values())),
                  status_counts=dict(Counter(row["state"]["status"] for row in rows.values())))
    return sample


def pair_summary(document):
    review = document["review"]
    exact = {"exact_native_pair": review["exact_native_pair"]} if "exact_native_pair" in review else {}
    return dict(**exact, qualifies=review["qualifies"], disqualifiers=review["disqualifiers"],
                review_items=review["review_items"], held_out=review["held_out"],
                disagreements=document["disagreements"], frozen_outcomes=review["frozen_outcomes"],
                native_work_changes=review.get("native_work_changes", {}),
                diagnostic_numerical_changes=review.get("diagnostic_numerical_changes", {}),
                flow5_physical_parity_issues=review.get("flow5_physical_parity_issues", []),
                stability=review["stability"], grid_decision_changes=review["grid_decision_changes"],
                vsm_matches=document["vsm"]["outcomes_agree"], flow5_matches=document["flow5"]["outcomes_agree"])


def recurring(output, round_name, loaded, *, arms=None):
    names = tuple(arms or campaign.ARMS)
    baseline = ("promoted-stock" if campaign.PROMOTED_STOCK in names
                else "worker-alias" if "worker-alias" in names else "queue-direct")
    from tools import fw_m4_crosscheck as check

    frozen, _, pinned_source = check.load_m3(output)
    entry = check.build_entry(output)
    reference = check.inventory(frozen, frozen)
    direct_run = loaded[f"{round_name}-{baseline}"][0]
    direct = check.inventory(direct_run, frozen)
    arm_reviews = {}
    for arm in names:
        result, source = loaded[f"{round_name}-{arm}"]
        current = check.inventory(result, frozen)
        pin = (arms[arm]["avl_sha256"] if arm == campaign.NATIVE_AVL else None)
        review = check.arm_review(result, source, frozen, entry, current, reference, candidate_avl_sha256=pin)
        comparison = check.comparison(direct_run, result, direct, current)
        # Retain decisions and physical bindings. Case rows reside in the saved
        # evidence and the per-round reduction and scheduling audit files.
        del review["optimizer_cases"]
        review["current_direct_vs_m3"] = compact_comparison(review["current_direct_vs_m3"])
        review[f"same_round_vs_{baseline.replace('-', '_')}"] = compact_comparison(comparison)
        arm_reviews[arm] = review
    return dict(round=round_name, previous_review=entry, historical_optimizer=pinned_source,
                arms=arm_reviews, open_findings=check.OPEN_FINDINGS, new_solver_calls=0)


def compact_comparison(comparison):
    result = {key: value for key, value in comparison.items()
              if key not in ("cases", "conditions", "optimizer_cases", "stability")}
    result["stability"] = {req: {key: value for key, value in item.items() if key != "cases"}
                           for req, item in comparison["stability"].items()}
    result["numerical_discrepancies"] = {
        key: {metric: item for metric, item in comparison["cases"][key]["bands"].items()
              if item["status"] != "within"} for key in comparison["cases_with_band_issues"]
    }
    return result


def aggregate_resources(samples, arms=campaign.ARMS):
    result = {}
    for arm in arms:
        warm = [samples[f"warm-{index}-{arm}"] for index in range(1, 4)]
        groups = {}
        for group in ("stages", "native_counts", "vsm_counts", "flow5_counts", "resources"):
            number_fields = {name for row in warm for name, value in row[group].items()
                             if type(value) in (int, float)}
            groups[group] = {name: timing_stats([row[group][name] for row in warm
                                                  if type(row[group].get(name)) in (int, float)])
                             for name in sorted(number_fields)}
        result[arm] = groups
    return result


def target_outcomes(samples, manifest=None):
    return {arm: {target: dict(Counter(samples[f"{name}-{arm}"]["targets"][target]["status"]
                                      for name, _ in campaign.comparison_order(manifest)))
                  for target in samples[f"cold-{arm}"]["targets"]}
            for arm in (manifest["arms"] if manifest else campaign.ARMS)}


def followup_sample(folder, result, client):
    from planeopt.fw_m5_schedule import cruise_parent_ids
    from planeopt.fw_successor_mission import build_roster

    trace = result["dependency_trace"]
    submitted = client["submitted_monotonic"]
    parents = {key: dict(wait_s=trace[key]["submitted_at"] - trace[key]["ready_at"],
                         submitted_s=trace[key]["submitted_at"] - submitted)
               for key in sorted(cruise_parent_ids(build_roster(result["mission"])))
               if "submitted_at" in trace[key]}
    events = [json.loads(line) for line in (folder / "client-events.jsonl").read_bytes().splitlines()]
    cases = [event for event in events if event["event"] == "case"]
    pool = m4.read_json(folder / "worker-trace.json")
    workers, jobs = {}, Counter()
    for event in pool["events"]:
        if event["event"] != "pool_finish":
            continue
        key = event["job"]
        group = "flow5" if key.startswith("('flow5',") else "vsm" if key == "vsm" else "case"
        workers.setdefault(group, set()).add(event["worker_pid"])
        jobs[group] += 1
    return dict(cruise_parents=parents,
                last_grid_case_s=max(event["received_s"] for event in cases if event["phase"] == "grid"),
                last_cruise_case_s=max(event["received_s"] for event in cases if event["phase"] == "cruise"),
                first_launch_case_s=min((event["received_s"] for event in cases if event["phase"] == "launch"
                                         and any(value is not None for value in event["values"].values())),
                                        default=None),
                first_launch_loading_control_s=client["first_s"].get("launch_loading_control"),
                distinct_pool_worker_processes=len(set().union(*workers.values())),
                distinct_pool_worker_processes_by_operation={key: len(value) for key, value in workers.items()},
                pool_jobs_by_operation=dict(jobs))


def report(root, output, round_name):
    manifest_path = root / "comparison.json"
    manifest_bytes = manifest_path.read_bytes()
    manifest = m4.read_json(manifest_path)
    if manifest["schema"] != "fw-m5-comparison-v1":
        raise ValueError("Expected a frozen M5 campaign")
    samples, loaded, pairs = {}, {}, {}
    followup = manifest.get("experiment") == campaign.M5_FOLLOWUP
    for name, order in campaign.comparison_order(manifest):
        round_data = {}
        for arm in order:
            label = f"{name}-{arm}"
            folder = root / label
            arm_spec = manifest["arms"][arm]
            expected = campaign.expected_sample(label, arm_spec, manifest)
            client = campaign.validate_sample(folder, expected=expected)
            result = m4.read_result(folder, client)
            samples[label] = summarize_sample(folder, result, client)
            samples[label]["mission_identity"] = result["mission_result"]["identity"]
            stamp = verify_provenance(folder, manifest, result, arm=arm_spec)
            if followup:
                samples[label].update(followup_sample(folder, result, client))
            native = result["vsm"]["blob"]
            sweep = json.loads(m4.read_blob(folder, result["blob_index"], native))
            round_data[arm] = result, sweep, client
            if followup or name == round_name:
                loaded[label] = result, dict(result_sha256=client["result_sha256"],
                                             source_revision=stamp["source_revision"],
                                             source_hashes=stamp["source_sha256"],
                                             inputs_sha256=stamp["inputs_sha256"],
                                             avl_sha256=stamp["avl_sha256"])
        for kind, arms in campaign.comparison_pairs(manifest).items():
            path = root / f"audit-{name}-{kind}.json"
            pairs[f"{name}-{kind}"] = verified_pair(path, [round_data[arm] for arm in arms],
                                                      scheduling=kind != "reductions",
                                                      experiment=manifest.get("experiment"),
                                                      native_folders=[root / f"{name}-{arm}" for arm in arms]
                                                      if followup else None,
                                                      native_audit_frozen=kind == campaign.NATIVE_AVL)
    recurring_output = output.parent if followup else output
    summary = dict(schema="fw-m5-offline-report-v1", comparison_sha256=sha256(manifest_bytes).hexdigest(),
                   timing=campaign.timing(samples, manifest), warm_resources=aggregate_resources(samples, manifest["arms"]),
                   target_outcomes=target_outcomes(samples, manifest), samples=samples, paired_decisions=pairs,
                   recurring_crosscheck=recurring(recurring_output, round_name, loaded, arms=manifest["arms"]), new_solver_calls=0)
    if followup:
        summary["recurring_other_rounds"] = {
            name: recurring(recurring_output, name, loaded, arms=manifest["arms"])
            for name, _ in campaign.comparison_order(manifest) if name != round_name
        }
        fields = ("last_grid_case_s", "last_cruise_case_s", "first_launch_case_s",
                  "first_launch_loading_control_s", "distinct_pool_worker_processes")
        summary["followup_warm"] = {}
        for arm in manifest["arms"]:
            warm = [samples[f"warm-{index}-{arm}"] for index in range(1, 4)]
            summary["followup_warm"][arm] = {
                field: timing_stats([row[field] for row in warm if row[field] is not None]) for field in fields
            }
    atomic(output, encoded(summary))
    return summary


def markdown(summary):
    names = tuple(summary["warm_resources"])
    labels = dict(receipt="Committed receipt", aerodynamic="First aerodynamic observation",
                  provisional_cg_stability="Provisional CG and stability",
                  preliminary_cg_stability="Complete CG and stability",
                  preliminary_low_speed="Preliminary low speed", bound_geometry="Bound geometry")
    rows = ["# M5 B19 campaign summary", "",
            "Warm median and observed range in seconds, with the cold value in parentheses.", "",
            "| Observation | " + " | ".join(names) + " |",
            "|---|" + "---:|" * len(names)]
    for key, label in labels.items():
        cells = []
        for arm in names:
            item = summary["timing"][arm][key]
            cold = f"{item['cold_s']:.2f}" if item["cold_s"] is not None else "unmeasured"
            warm = item["warm"]
            if warm is None:
                cells.append(f"unmeasured ({cold})")
            else:
                bounds = f"{warm['min_s']:.2f}–{warm['max_s']:.2f}"
                cells.append(f"{warm['median_s']:.2f} [{bounds}] ({cold})")
        rows.append(f"| {label} | " + " | ".join(cells) + " |")
    rows.extend(("", "## Paired decisions", ""))
    for kind, item in summary["timing"]["paired_receipt"].items():
        rounds = [decision for name, decision in summary["paired_decisions"].items() if name.endswith(f"-{kind}")]
        passed = sum(decision["qualifies"] for decision in rounds)
        rows.append(f"- {kind.capitalize()} changed the warm receipt median by "
                    f"{item['warm_change_pct']:+.2f}%. {passed}/{len(rounds)} rounds met the paired gates.")
    if "followup_warm" in summary:
        rows.extend(("", "Warm medians for client case receipts and worker processes.", "",
                     "| Arm | Last grid (s) | Last cruise (s) | First launch (s) | Worker processes |",
                     "|---|---:|---:|---:|---:|"))
        for arm, item in summary["followup_warm"].items():
            cells = [f"{item[field]['median_s']:.2f}" if item[field] else "unmeasured"
                     for field in ("last_grid_case_s", "last_cruise_case_s", "first_launch_case_s",
                                   "distinct_pool_worker_processes")]
            rows.append(f"| {arm} | " + " | ".join(cells) + " |")
    rows.extend(("", "## Observation targets", ""))
    for arm, targets in summary["target_outcomes"].items():
        outcomes = ", ".join(f"{key.replace('_', ' ')} {counts.get('met', 0)}/4 met"
                             for key, counts in targets.items())
        rows.append(f"- {arm} measured {outcomes}.")
    rows.extend(("", "## Matched evidence", ""))
    for arm, item in summary["recurring_crosscheck"]["arms"].items():
        counts = item["counts"]
        rows.append(f"- {arm} reviewed {counts['optimizer_reviewed']} optimizer records and "
                    f"{counts['held_out_reviewed']} held-out cases. "
                    f"{counts['finned_cfd_missing']} flight cases lack a finned CFD match.")
    return "\n".join(rows) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--crosscheck-round", choices=[name for name, _ in campaign.schedule()],
                        default="warm-3")
    parser.add_argument("--markdown", type=Path)
    args = parser.parse_args()
    summary = report(args.campaign, args.output, args.crosscheck_round)
    if args.markdown is not None:
        atomic(args.markdown, markdown(summary).encode())


if __name__ == "__main__":
    main()
