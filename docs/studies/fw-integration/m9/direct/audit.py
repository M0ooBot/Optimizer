"""Audit the public DIRECT run using pinned Git objects and the original M5 release."""

import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
from functools import cache
import gzip
from hashlib import sha256
from io import BytesIO
import json
from math import fsum
from pathlib import Path
from statistics import median
import subprocess
import sys
import tarfile
from types import ModuleType
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
sys.path.insert(0, str(ROOT))
from tools.fw_m4_public_store import Store  # noqa: E402


DIRECT = "27ca95cee0d2f8f5aef95abc481d0092e4b7850f"
FOLLOWUP = "76f894d3954083553db156f6a73ec48fcd3631de"
ARCHIVE = "7f29f4d3c37d1e3da1f9d715fd4da1354e52b7f1"
RUN = "fw_routine-0f04552c56704bebb3a7d23a98ee0b60"
DIRECT_DIR = "docs/studies/fw-integration/m7/direct"
ARCHIVE_DIR = "docs/studies/fw-integration/m7/workflow/b19/archive"
RUN_DIR = f"designs/flying-wing-1/runs/{RUN}"
M5 = ROOT / "docs/studies/fw-integration/m5/original/release"
PINS = {
    "client_archive": "cc1e41905c3603c5c20b7355802ed2e35a076f97d467f57df2f03d53d5b89837",
    "published_comparison": "70de44e040c859f4971f5d843114122bd28f05e4d8b4cdf3fece705104dc7963",
    "comparison_source": "51e50d1f365871f8b4548ec6c75a31ecf12ad65b6e3ea51f022bfa716ad730af",
    "archive_manifest": "f4b0f73341ead16216202f5462a14fe46698889817f77229e93375031ecbf53c",
    "saved_result": "54c154c16288e9915b44bed2d53b7d6aa7ba4b5c7cec7f0156e7cfe507ac0c9d",
    "scheduler": "74a593ee5bb69f1e7e06847b06612d6c88c68153c293afbde6d03227e9a2d993",
    "vsm_object": "96b098e052d52a49dd8932e81429f615c4e0ee48eaebf38d1db98db80e5360f7",
    "original_m5_release": "6483522329d867048aaca4f7668919ba68b5362904d67a4fce0d448b24436948",
}
WORK = ("process_starts", "operating_points", "electrical_solves", "trim_iterations", "native_s", "direct_evaluations")
CG = {"grid", "cruise"}
EPS = 1e-7


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return sha256(raw).hexdigest()


def pinned(raw, expected):
    require(digest(raw) == expected, f"Archived object differs from pinned SHA-256 {expected}")
    return raw


def git_blob(revision, name):
    return subprocess.check_output(["git", "show", f"{revision}:{name}"], cwd=ROOT)


def direct_objects(*, include_vsm=True):
    manifest = json.loads(pinned(git_blob(ARCHIVE, f"{ARCHIVE_DIR}/manifest.json"), PINS["archive_manifest"]))
    files = {"saved_result": f"{RUN_DIR}/result.json", "scheduler": f"{RUN_DIR}/scheduler.json"}
    if include_vsm:
        files["vsm_object"] = f"{RUN_DIR}/objects/{PINS['vsm_object']}"
    selected = defaultdict(set)
    for path in files.values():
        for chunk in manifest["files"][path]["chunks"]:
            selected[manifest["chunks"][chunk]["part"]].add(chunk)
    data = {}
    for part, chunks in selected.items():
        expected = manifest["parts"][part]
        raw = pinned(git_blob(ARCHIVE, f"{ARCHIVE_DIR}/{part}"), expected["sha256"])
        require(len(raw) == expected["length"], "Archived ZIP size differs from index")
        with ZipFile(BytesIO(raw)) as archive:
            for chunk in chunks:
                data[chunk] = pinned(archive.read(chunk), chunk)
                require(len(data[chunk]) == manifest["chunks"][chunk]["length"], "Archived chunk size differs")
    output = {}
    for label, path in files.items():
        binding = manifest["files"][path]
        raw = b"".join(data[chunk] for chunk in binding["chunks"])
        require(len(raw) == binding["length"] and binding["sha256"] == PINS[label], "Archive file binding differs")
        output[label] = json.loads(pinned(raw, PINS[label]))
    return output


def client_capture():
    raw = pinned(git_blob(DIRECT, f"{DIRECT_DIR}/b19-client.tar.gz"), PINS["client_archive"])
    names = ("request.json", "response.json", "receipt.json", "events.jsonl")
    result = {}
    hashes = {}
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        for tag, prefix in (("run", "direct01-b19"), ("preview", "direct-ee043e14/preview-b19")):
            blobs = {name: archive.extractfile(f"{prefix}/{name}").read() for name in names}
            receipt = json.loads(blobs["receipt.json"])
            require(receipt["is_error"] is False and receipt["request_sha256"] == digest(blobs["request.json"])
                    and receipt["response_sha256"] == digest(blobs["response.json"]),
                    "Client receipt does not bind the captured request and response")
            hashes[tag] = {name: digest(raw) for name, raw in blobs.items()}
            result[tag] = dict(receipt=receipt, response=json.loads(blobs["response.json"]),
                               events=[json.loads(line) for line in blobs["events.jsonl"].splitlines()])
    return result, hashes


def historical_comparison(objects, captures):
    expected = json.loads(pinned(git_blob(DIRECT, f"{DIRECT_DIR}/b19-comparison.json"), PINS["published_comparison"]))
    source = pinned(git_blob(DIRECT, "tools/fw_m7_compare.py"), PINS["comparison_source"])
    # Execute only the exact reviewed offline comparator's definitions. Call its pure
    # reconcile entry point directly with authenticated stored objects and original client bytes.
    tool = ModuleType("pinned_m7_compare")
    exec(compile(source, "pinned-M7/tools/fw_m7_compare.py", "exec"), tool.__dict__)
    pinned((M5 / "release.json").read_bytes(), PINS["original_m5_release"])
    old, reduced = [tool.load_m5(M5, label) for label in tool.M5_ARMS.values()]
    data = objects["saved_result"]
    newer = dict(data=data, client=captures["run"]["receipt"], vsm=objects["vsm_object"], label=RUN,
                 digest=PINS["saved_result"])
    actual = dict(schema="fw-m7-public-comparison-v1", m7_to_m5_direct=tool.reconcile(old, newer),
                  m5_direct_to_reduced=tool.reconcile(old, reduced), m7_to_m5_reduced=tool.reconcile(reduced, newer))
    require(actual == expected, "Fresh pinned offline comparison differs from the public report")
    return actual, old, reduced


def cost_by_phase(rows):
    counts = defaultdict(lambda: defaultdict(list))
    for row in rows.values():
        for key in WORK:
            counts[row["phase"]][key].append(row["counts"].get(key, 0))
    return {phase: {key: fsum(values) if key == "native_s" else sum(values) for key, values in counts.items()}
            for phase, counts in counts.items()}


def closure_cost(queue, rows, goals, budget_slots=5):
    @cache
    def chain(key):
        parent, span = max((chain(p) for p in queue[key]["dependencies"]), key=lambda pair: pair[1], default=((), 0.))
        node = queue[key]
        # A synchronous alias or declared gap consumes coordinator time but no worker slot.
        cost = node["completed_at"] - (node["submitted_at"] if "submitted_at" in node else node.get("started_at", node["ready_at"]))
        return (*parent, key), span + cost

    def add(key, chosen):
        if key not in chosen:
            chosen.add(key)
            for parent in queue[key]["dependencies"]:
                add(parent, chosen)

    chosen = set()
    for goal in goals:
        add(goal, chosen)
    work = fsum(queue[k]["completed_at"] - queue[k]["submitted_at"] for k in chosen if "submitted_at" in queue[k])
    native = fsum(rows[k]["counts"].get("native_s", 0) for k in sorted(chosen & rows.keys()))
    path, critical = max(map(chain, chosen), key=lambda pair: pair[1])
    return dict(nodes=len(chosen), pool_dispatches=sum("submitted_at" in queue[k] for k in chosen),
                native_avl_s=native, pool_charged_s=work, avl_floor_s=native / budget_slots,
                pool_floor_s=work / budget_slots, dependency_chain_s=critical, dependency_chain=path,
                lower_bound_s=max(work / budget_slots, critical))


def timeline(queue, key, epoch):
    node = queue[key]
    relative = {name: node[name] - epoch for name in ("ready_at", "submitted_at", "started_at", "worker_finished_at",
                                                      "completed_at", "first_contention_at") if name in node}
    return dict(case=key, clocks_s=relative, priority=node["priority"], claim_mib=node["memory_mib"],
                dependencies=node["dependencies"], ready_wait_s=node["submitted_at"] - node["ready_at"]
                if "submitted_at" in node else None, service_span_s=node["completed_at"] - node["submitted_at"]
                if "submitted_at" in node else None)


def pool_stats(events, queue):
    pool = [event for event in events if event["event"] == "pool_start"]
    submits = {event["job"]: event for event in events if event["event"] == "pool_submit"}
    finished = {event["job"]: event for event in events if event["event"] == "pool_finish"}
    require(len(pool) == len(submits) == len(finished) == sum("submitted_at" in x for x in queue.values())
            and {x["job"] for x in pool} == submits.keys() == finished.keys(), "Pool and queue work counts differ")
    require(all(submits[e["job"]]["at"] <= e["at"] <= finished[e["job"]]["at"]
                and e["slot_pid"] == finished[e["job"]]["slot_pid"] for e in pool), "Pool job clocks or worker binding differ")
    wall = max(event["at"] for event in finished.values()) - min(event["at"] for event in pool)
    occupied = fsum(finished[e["job"]]["at"] - e["at"] for e in pool)
    return dict(dispatches=len(pool), peak_claimed_slots=max(event["reserved_cpus"] for event in pool),
                reserved_active_mib=max(e["reserved_memory_mib"] for e in pool),
                reserved_with_idle_mib=max(e["total_accounted_memory_mib"] for e in pool),
                minimum_admission_host_available_mib=min(e["available_host_memory_mib"] for e in pool),
                pool_wait_s=fsum(e["queue_wait_s"] for e in pool), occupied_slot_s=occupied,
                mean_pool_slots_occupied=occupied / wall,
                events=dict(Counter(e["event"] for e in events)))


def read_m5_ledgers():
    manifest = json.loads(pinned((M5 / "release.json").read_bytes(), PINS["original_m5_release"]))
    samples = manifest["campaigns"]["m5"]["samples"]
    cold = samples["cold-queue-direct"]["files"]
    with ExitStack() as stack:
        store = Store(M5, None, manifest, stack)
        raw, worker = (store.fetch(cold[name]) for name in ("client-events.jsonl", "worker-trace.json"))
        warm = [json.loads(store.fetch(samples[f"warm-{i}-queue-direct"]["files"]["client.json"])) for i in (1, 2, 3)]
    return [json.loads(line) for line in raw.splitlines()], json.loads(worker), warm, cold


def milestones(events, phase_by_id, receipt, *, service):
    if service:
        settled = {e["case_id"]: e for e in events if e["event"] == "case_accounted"}
        cg = [e for e in events if e.get("milestone") == "complete_cg"]
    else:
        settled = {e["case_id"]: e for e in events if e["event"] == "case"}
        cg = [e for e in events if e["event"] == "preliminary_cg_stability"]
    require(len(cg) == 1, "Expected exactly one complete CG observation")
    need = {key for key, phase in phase_by_id.items() if phase in CG}
    require(len(need) == 33 and need <= settled.keys() and (not service or set(cg[0]["source_ids"]) == need),
            "CG event does not bind all grid and cruise outcomes")
    newest = lambda keys: max((settled[key] for key in keys), key=lambda event: event["received_s"])
    last_grid = newest(key for key in need if phase_by_id[key] == "grid")
    last_cruise = newest(key for key in need if phase_by_id[key] == "cruise")
    elapsed = cg[0]["received_s"]
    require(elapsed >= last_grid["received_s"] and elapsed >= last_cruise["received_s"], "CG arrived before its work")
    last_case = newest(settled)
    return dict(last_grid_s=last_grid["received_s"], last_grid=last_grid["case_id"],
                last_cruise_s=last_cruise["received_s"], last_cruise=last_cruise["case_id"], complete_cg_s=elapsed,
                complete_cg_after_final_required_case_s=elapsed - max(last_grid["received_s"], last_cruise["received_s"]),
                last_accounted_s=last_case["received_s"], last_accounted=last_case["case_id"],
                client_receipt_s=receipt, last_accounted_to_receipt_s=receipt - last_case["received_s"])


def build():
    objects = direct_objects()
    captures, capture_hashes = client_capture()
    comparison, old, reduced = historical_comparison(objects, captures)
    old_events, old_worker, old_warm, old_objects = read_m5_ledgers()
    archived, old_data = objects["saved_result"], old["data"]
    run, preview = captures["run"], captures["preview"]["response"]
    queue = objects["scheduler"]["events"]["queue"]
    legacy_queue = old_data["dependency_trace"]
    require(archived["status"] == run["response"]["status"] == "completed"
            and archived["run_id"] == run["response"]["run_id"] == RUN
            and archived["plan_fingerprint"] == run["response"]["plan_fingerprint"] == preview["plan_fingerprint"]
            and archived["scheduler_evidence"]["sha256"] == run["response"]["scheduler_evidence"]["sha256"] == PINS["scheduler"],
            "Saved run and original client/preview are not bound to the same scheduler")
    cases = {row["case_id"]: row for row in archived["cases"]}
    current_rows, old_rows, reduced_rows = (result["mission_result"]["records"] for result in
                                             (archived, old_data, reduced["data"]))
    current = milestones(run["events"], {k: row["category"] for k, row in cases.items()}, run["receipt"]["received_s"], service=True)
    legacy = milestones(old_events, {k: row["phase"] for k, row in old_rows.items()}, old["client"]["receipt_s"], service=False)
    commit, = [e for e in run["events"] if e["event"] == "committed"]
    cg, = [e for e in run["events"] if e.get("milestone") == "complete_cg"]
    last = current["last_cruise"]
    recent, = [e for e in run["events"] if e.get("case_id") == last and e["event"] == "case_accounted"]
    m7_epoch = queue[last]["completed_at"] - recent["occurred_elapsed_s"]
    old_epoch = old["client"]["submitted_monotonic"]
    current.update(committed_event_s=commit["received_s"], commit_to_receipt_s=current["client_receipt_s"] - commit["received_s"],
                   source_settlement_to_cg_occurrence_s=cg["occurred_elapsed_s"] - recent["occurred_elapsed_s"],
                   source_settlement_to_cg_emit_s=cg["elapsed_s"] - recent["occurred_elapsed_s"],
                   last_accounted_to_commit_s=commit["received_s"] - current["last_accounted_s"],
                   latest_scheduler_settlement_s=max(x["completed_at"] for x in queue.values()) - m7_epoch)
    legacy.update(latest_scheduler_settlement_s=max(x["completed_at"] for x in legacy_queue.values()) - old_epoch,
                  committed_reply_delivery_s=old["client"]["committed_reply_delivery_s"])
    for item in (current, legacy):
        item.update(misses_s={"complete_cg": item["complete_cg_s"] - 90., "final_receipt": item["client_receipt_s"] - 300.})
    pairs = comparison["m7_to_m5_direct"]["pairs"]
    cross = {pair["first_id"]: pair["second_id"] for pair in pairs} | {"vsm": "low-speed.vsm", "flow5.cruise": "flow5.cruise", "flow5.climb": "flow5.climb"}
    require(legacy_queue.keys() == cross.keys() and queue.keys() == set(cross.values()), "Matched case plan does not span both scheduler graphs")
    changed_dependencies = {cross[k]: dict(m5=sorted(cross[p] for p in q["dependencies"]), m7=queue[cross[k]]["dependencies"])
                            for k, q in legacy_queue.items() if {cross[p] for p in q["dependencies"]} != set(queue[cross[k]]["dependencies"])}
    case_changes = {}
    for left, right in cross.items():
        if left not in old_rows:
            continue
        ac, bc = old_rows[left]["counts"], current_rows[right]["counts"]
        changes = {key: bc.get(key, 0) - ac.get(key, 0) for key in WORK if bc.get(key, 0) != ac.get(key, 0)}
        if changes:
            case_changes[right] = changes
    ordered = sorted((x["submitted_at"], k) for k, x in queue.items() if "submitted_at" in x)
    rank = {k: index for index, (_, k) in enumerate(ordered, 1)}
    last_fast = max((x for x in queue if x in current_rows and current_rows[x]["phase"] == "fast"), key=lambda k: queue[k]["completed_at"])
    direct_parents = queue[last]["dependencies"] + queue[last_fast]["dependencies"]
    chains = [last, *direct_parents, last_fast, current["last_grid"], "warm-expected.launch.initial.full",
              "warm-expected.launch.established.full", "flow5.cruise", "flow5.climb", "low-speed.vsm"]
    reverse = {v: k for k, v in cross.items()}
    terminal_cases = {key: dict(m7=timeline(queue, key, m7_epoch) | {"pool_dispatch_rank": rank.get(key)},
                                m5=timeline(legacy_queue, reverse[key], old_epoch)) for key in dict.fromkeys(chains)}
    encoded_pair_counts = {key: {"matching_logical_roles": value["matching_logical_roles"],
                                 "compatible_physical_inputs": value["compatible_physical_inputs"],
                                 "metric_status_counts": value["metric_status_counts"],
                                 "support_changes": sum(row["support_changed"] for row in value["pairs"]),
                                 "check_changes": sum(row["checks_changed"] for row in value["pairs"])}
                           for key, value in comparison.items() if key != "schema"}
    return dict(schema="fw-m9-direct-audit-v1", sources=dict(commits={"direct": DIRECT, "followup": FOLLOWUP, "archive": ARCHIVE},
                                                           pins=PINS, client_capture=capture_hashes,
                                                           historical_direct_objects={k: old_objects[k] for k in
                                                                                      ("client.json", "client-events.jsonl", "result.json.gz", "worker-trace.json")}),
                original_comparator_reproduced=True, comparison=encoded_pair_counts,
                outcomes=dict(m7=current, m5_original_direct=legacy,
                              m5_original_reduced={"complete_cg_s": reduced["client"]["first_s"]["preliminary_cg_stability"],
                                                   "client_receipt_s": reduced["client"]["receipt_s"]},
                              original_m5_direct_warm={key: dict(samples_s=values, median_s=median(values)) for key, values in
                                                       (("complete_cg_s", [i["first_s"]["preliminary_cg_stability"] for i in old_warm]),
                                                        ("client_receipt_s", [i["receipt_s"] for i in old_warm]))}),
                work=dict(m7=archived["work"], m5_original_direct=old_data["counts"], m5_original_reduced=reduced["data"]["counts"],
                          m7_mission_by_phase=cost_by_phase(current_rows), m5_direct_mission_by_phase=cost_by_phase(old_rows),
                          m5_reduced_mission_by_phase=cost_by_phase(reduced_rows), matched_case_changes=case_changes,
                          changed_dependencies=changed_dependencies, m7_roster_support=dict(Counter(row["support"] for row in cases.values()))),
                charged_bounds=dict(m7_cg=closure_cost(queue, current_rows, [k for k, row in cases.items() if row["category"] in CG]),
                                    m7_full=closure_cost(queue, current_rows, queue),
                                    m5_cg=closure_cost(legacy_queue, old_rows, [k for k, row in old_rows.items() if row["phase"] in CG]),
                                    m5_full=closure_cost(legacy_queue, old_rows, legacy_queue)),
                scheduler=dict(m7_pool=pool_stats(objects["scheduler"]["events"]["pool"], queue), m5_pool=pool_stats(old_worker["events"], legacy_queue),
                               m7_preview_resources=preview["resources"], m5_client_resources=old["client"]["resources"],
                               m7_pool_worker_tree_rss_bytes=objects["scheduler"]["events"]["peak_rss_bytes"],
                               m7_pool_idle_rss_bytes=objects["scheduler"]["events"]["idle_peak_rss_bytes"], case_timelines=terminal_cases),
                m7_client_first_s=run["receipt"]["progress_received_s"], m5_direct_client_first_s=old["client"]["first_s"],
                m7_saved_stages_s=archived["timing"], new_solver_calls=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--write", type=Path)
    choice.add_argument("--verify", type=Path)
    args = parser.parse_args()
    raw = json.dumps(build(), sort_keys=True, indent=2, allow_nan=False) + "\n"
    if args.verify:
        require(args.verify.read_text(encoding="utf-8") == raw, "Stored DIRECT audit differs from fresh archive replay")
        print(f"Verified {args.verify}")
    else:
        args.write.write_bytes(raw.encode())
        print(f"Wrote {args.write}")


if __name__ == "__main__":
    main()
