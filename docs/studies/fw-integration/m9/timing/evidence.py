"""Bind saved candidate evidence to its ordinary client receipt and compare D with R."""

from collections import Counter
from hashlib import file_digest, sha256
import json
from math import copysign, isfinite
from pathlib import Path
import re
import subprocess
import sys
from types import ModuleType


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
sys.path.insert(0, str(HERE.parent / "client"))
from measure import object_sha, require

CANDIDATE = "3f273682a0148bfa5d7cb1e445b33dde3f928593"
SOURCE = "de3bd999c077e7c7dbba3ab9d10bd3a967fa283a"
WHEEL = "07b3c5265e29604fbbe16bacc003808d93f1b6120f8dc3fb291c9bff4f85bfb5"
MODEL = "1bfe21780f626837606f393437315a5c46cfd68c5d70b26fd3d4be2b3668f6ce"
STOCK = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
METHODS = {
    "d": ("stock-direct-v1", "e62d6d94ef330a172f78012d244aecdca7413bc2ee2dbf6f29798711d1e3206c"),
    "r": ("stock-reduced-v1", "683753ce83ac707cb756831db9aa2e2c6d5b2512bc5c37fd24bcd5f63dd3fec2"),
}
COMPARATOR = "6bab75aa409709568448e44d654cc4dfd81e4b4acd455c2a137c10190560457e"
FLOW = "flow5 thick panel comparison"
FLOW_WORKER = "81baaa552947b28ef28917190967eff3c4000c7bddc31f5939ef8ff15765af75"


def git_bytes(git, name, expected, *, commit=CANDIDATE):
    data = subprocess.check_output([git, "show", f"{commit}:{name}"], cwd=ROOT)
    require(sha256(data).hexdigest() == expected, "Public candidate object differs from its pinned bytes")
    return data


def comparator(git):
    name = "tools/fw_m7_compare.py"
    data = git_bytes(git, name, COMPARATOR)
    sys.path.insert(0, str(ROOT))
    module = ModuleType("pinned_m7_compare")
    exec(compile(data, f"{CANDIDATE}:{name}", "exec"), module.__dict__)
    return module


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def checked_relative(root, name):
    path = root / name
    actual = path.resolve(strict=True)
    require(path == actual and actual.is_relative_to(root) and actual.is_file(), "Missing or unsafe evidence file")
    return actual


def signed_trace(saved, scheduler, events):
    """Rebind the exact signed estimates to source acceptance in the saved worker stream."""
    client = [row for row in events if row.get("observation_kind") == "signed-roll-estimate"]
    raw = scheduler["events"]["native_and_observations"]
    origin = {row["case_id"]: row["observation_sha256"] for row in raw
              if row["event"] == "case_accounted" and "observation_sha256" in row}
    signed = [row for row in raw if row.get("observation_kind") == "signed-roll-estimate"]
    require(len(client) == len(signed), "Saved scheduler lacks signed client observations")
    records = saved["mission_result"]["records"]
    for publication, worker in zip(client, signed):
        source, = worker["source_ids"]
        require(all(publication.get(key) == value for key, value in worker.items() if key != "at")
                and origin.get(source) == worker["source_sha256"] == records[source]["observation_hashes"]["full"],
                "Signed estimate differs from its saved worker observation, parent receipt or dense state")
    identifiers = {event["observation_id"] for event in client}
    worker_retractions = [row for row in raw if row["event"] == "retraction" and row["observation_id"] in identifiers]
    client_retractions = [row for row in events if row["event"] == "retraction" and row["observation_id"] in identifiers]
    require(len(worker_retractions) == len(client_retractions)
            and all(all(row.get(key) == value for key, value in old.items() if key != "at")
                    for row, old in zip(client_retractions, worker_retractions)),
            "Signed estimate retractions differ from the saved scheduler")
    finalized = {row["case_id"]: row["estimate_observation_id"] for row in saved["cases"]
                 if "estimate_observation_id" in row}
    return dict(published=len(client), retracted=len(client_retractions), finalized=len(finalized),
                retraction_reasons=dict(Counter(row["reason"] for row in client_retractions)))


def finite(value):
    return type(value) in (int, float) and isfinite(value)


def observation_sha(state):
    return sha256(json.dumps(state, sort_keys=True, allow_nan=False).encode()).hexdigest()


def verify_mission_observations(saved, events, observation_summary):
    """Rebind each published thin state and every reuse to the exact M7 observation identity."""
    records = saved["mission_result"]["records"]
    alias_count = 0
    for case_id, record in records.items():
        state, expected = record["state"], record["observation_hashes"]
        summary = observation_sha(observation_summary(state))
        full = observation_sha(state)
        require(record["id"] == case_id and summary == expected["summary"]
                and (full == summary or full == expected["full"]),
                "Thin case state differs from its bound observation identity")
        source_id = record["shared_from"]
        if record["execution"] == "reused":
            source = records.get(source_id)
            require(source is not None and source["execution"] == "dispatched"
                    and source["observation_hashes"] == expected
                    and (saved["status"] != "completed" or source_id in saved["evidence_index"]),
                    "Reused case does not bind to its original dispatched observation")
            alias_count += 1
        else:
            require(source_id is None, "Non-reused case claims another observation")
    starts, returned = {}, {}
    for event in events:
        kind = event["event"]
        if kind == "native_started":
            starts[event["attempt_id"]] = event
        elif kind == "native_finished" and event["status"] == "returned":
            returned[event["attempt_id"]] = event
        elif kind == "native_reused":
            source_id = event["source_case_id"]
            attempt = starts.get(event["source_id"])
            finish = returned.get(event["source_id"])
            require(records[event["case_id"]]["shared_from"] == source_id and attempt is not None and finish is not None
                    and attempt["case_id"] == source_id and attempt["work_id"] == finish["work_id"] == event["work_id"],
                    "Saved case reuse differs from the native client receipt or its returned source work")
    return dict(thin_states_verified=len(records), reused_sources_verified=alias_count)


def load_values(saved):
    """Expose original signs, vectors, units and source pointers for every planned case."""
    records = saved["mission_result"]["records"]
    rows = {}
    for case in saved["cases"]:
        key = case["case_id"]
        record = records.get(key, {})
        state = record.get("state") or {}
        native_load = state.get("loads") or {}
        native_moment = (state.get("avl") or {}).get("moment") or {}
        fields = ("pitch_residual_nm", "moment_body_nm", "force_body_n", "normal_residual_n", "lift_n",
                  "thrust_n", "thrust_body_n", "thrust_moment_body_nm")
        values = {name: state[name] for name in fields if name in state}
        moment = state.get("moment_body_nm")
        avl_moment = native_moment.get("body_about_cg_nm")
        link = key.replace("~", "~0").replace("/", "~1")
        dense = saved["evidence_index"].get(key, {}).get("case")
        source = record.get("shared_from")
        source_dense = saved["evidence_index"].get(source, {}).get("case")
        source_link = source.replace("~", "~0").replace("/", "~1") if source is not None else None
        rows[key] = dict(category=case["category"], support=case["support"], observation_hashes=record.get("observation_hashes"),
                         saved_case_pointer=f"/mission_result/records/{link}" if key in records else None,
                         public_case_sha256=object_sha(case),
                         native_evidence_pointer=f"/evidence_index/{link}" if key in saved["evidence_index"] else None,
                         dense_case_object_sha256=dense, reused_from_case=source, reused_dense_case_object_sha256=source_dense,
                         reused_native_evidence_pointer=f"/evidence_index/{source_link}" if source_dense else None,
                         units={name: (state.get("units") or {}).get(name) for name in values}, values=values,
                         body_y_moment_nm=moment[1] if isinstance(moment, list) and len(moment) == 3 else None,
                         avl_body_y_about_actual_cg_nm=avl_moment[1] if isinstance(avl_moment, list) and len(avl_moment) == 3 else None,
                         avl_moment=avl_moment, load_totals=native_load.get("totals"),
                         load_axes=native_load.get("axes"), load_units=native_load.get("units"),
                         avl_reference=(state.get("avl") or {}).get("reference"))
    return rows


def require_diagnostics(result, preview, workload, report):
    methods = preview["methods"]["methods_used"]
    flow_events = report["external_work_by_method"].get("flow5")
    flow = result.get("flow5")
    if workload == "b06":
        gaps = {row["case_id"]: (row["support"], row.get("reason_code")) for row in result["cases"]
                if row["category"] == "flow5"}
        require(FLOW not in methods and flow_events is None
                and (not flow or flow["enabled"] is False)
                and (result["status"] != "completed" or (flow and gaps ==
                     dict.fromkeys(("flow5.climb", "flow5.cruise"), ("excluded", "flow5_geometry_unqualified"))))
                and result["work"]["method_counts"].get("flow5", {}).get("process_starts", 0) == 0,
                "B06 attempted an ineligible Flow5 diagnostic")
    else:
        seen = flow_events is not None
        require(FLOW in methods and (not seen or result["status"] == "partial" and not flow
                or (flow and flow["enabled"] is True and flow["worker_sha256"] == FLOW_WORKER
                    and flow_events["process_starts"] == flow["counts"]["native_invocations"]
                    and flow_events["attempted_points"] == flow["counts"]["operating_points"])),
                "B19 Flow5 group work differs from the method ledger")
    return dict(flow5=flow_events, flow5_result_report_available=bool(flow),
                vsm_library_calls=result["work"]["method_counts"].get("vsm", {}).get("native_invocations"),
                flow5_gaps=[row.get("reason", row.get("reason_code")) for row in (flow or {}).get("comparisons", {}).values()
                            if row.get("reason") or row.get("reason_code")])


def read_saved(root, wire, events, *, reader=None, public=None):
    """Read ordinary saved artifacts offline through the exact installed candidate package."""
    from planeopt.fw_results_observation import observation_summary

    if reader is None or public is None:
        from planeopt.fw_successor_routine_report import public_record
        from planeopt.fw_successor_routine_store import read_parent

        reader, public = read_parent, public_record
    root = root.resolve(strict=True)
    run = wire["run_id"]
    require(re.fullmatch(r"fw_routine-[0-9a-f]{32}", run), "Malformed candidate run identity")
    saved, route, saved_sha = reader(root, run)
    require(route == (root / "runs" / run).resolve(strict=True) and route.parent == root / "runs"
            and route.name == run, "Saved candidate run leaves its staged design")
    result_path = checked_relative(route, "result.json")
    require(digest(result_path) == saved_sha, "Saved result changed after the candidate reader checked it")
    timing = wire["timing"]["committed_receipt_s"]
    require(finite(timing) and timing >= 0 and "committed_receipt_s" not in saved["timing"] and events
            and events[-1]["event"] == "committed" and events[-1]["elapsed_s"] == timing,
            "Private-only or invalid saved response timestamp")
    published_result = wire["result"]
    require(Path(published_result).is_absolute() and Path(published_result) == result_path
            and wire["result_path"] == published_result, "Client receipt does not link to this official saved run")
    expected = public(dict(saved, result=published_result, result_path=published_result))
    expected["timing"] = expected["timing"] | {"committed_receipt_s": timing}
    require(expected == wire, "Saved candidate projection differs from the client's untouched structured response")
    timeline = checked_relative(route, "scheduler.json")
    link = wire["scheduler_evidence"]
    timeline_bytes = timeline.read_bytes()
    require(link["file"] == timeline.name and sha256(timeline_bytes).hexdigest() == link["sha256"],
            "Saved candidate scheduler bytes differ from the client binding")
    files = {}
    for path in sorted(route.rglob("*")):
        require(not path.is_symlink(), "Saved run contains a symbolic link")
        if path.is_file():
            rel = path.relative_to(route).as_posix()
            files[rel] = digest(path)
    require(files.get("result.json") == saved_sha and files.get("scheduler.json") == link["sha256"]
            and all(name == f"objects/{key}" and files.get(name) == key for key, name in saved["blob_index"].items()),
            "Saved original object inventory is missing or corrupt")
    observation_verification = verify_mission_observations(saved, events, observation_summary)
    verify_saved_links(saved, files, route=route, observation_summary=observation_summary)
    scheduler = json.loads(timeline_bytes)
    estimates = signed_trace(saved, scheduler, events)
    require(estimates["published"] == wire["work"]["actual"]["estimates_published"],
            "Saved estimate ledger disagrees with native and client work counters")
    summary = dict(saved_result_sha256=saved_sha, scheduler_sha256=link["sha256"], original_file_count=len(files),
                   original_inventory_sha256=object_sha(files), evidence_object_count=len(saved["blob_index"]),
                   signed_roll=estimates, observations=observation_verification,
                   native_engine_peak_bytes=scheduler["events"]["peak_rss_bytes"],
                   concurrency=concurrency_summary(events, scheduler["events"]["pool"], complete=wire["status"] == "completed"))
    return saved, route, summary, {"original_files": files, "cases": load_values(saved)}


def verify_saved_links(saved, files, *, route=None, observation_summary=None):
    snapshots = saved["bindings"]["snapshot_hashes"]
    require(snapshots and all(files.get(f"inputs/{name}") == expected for name, expected in snapshots.items()),
            "Saved input snapshot differs from its result binding")
    for phase, comparison in (saved.get("flow5") or {}).get("comparisons", {}).items():
        require(phase in {"cruise", "climb"} and
                all(files.get(f"flow5/{phase}/{name}") == expected
                    for name, expected in comparison.get("artifacts", {}).items()),
                "Saved Flow5 native artifact differs from its comparison binding")
    objects = saved["blob_index"]
    native_attempts = 0
    for case_id, record in saved["evidence_index"].items():
        require(record["case"] in objects, "Dense case evidence lacks its verified content object")
        if route is not None:
            dense = json.loads(checked_relative(route, objects[record["case"]]).read_bytes())
            observation = saved["mission_result"]["records"][case_id]["observation_hashes"]
            full = observation_sha(dense["state"])
            summary = observation_sha(observation_summary(dense["state"]))
            require(dense["id"] == case_id and dense["observation_hashes"] == observation
                    and full == observation["full"] and summary == observation["summary"],
                    "Dense source does not belong to the retained case or its full and summary observation hashes")
        for attempt in record["attempts"].values():
            native_attempts += 1
            linked = set(attempt["native"].values()) | set(attempt.get("intermediate_states", ()))
            if "state" in attempt:
                linked.add(attempt["state"])
            require(linked <= objects.keys(), "Case attempt native or intermediate-state object is missing")
    if route is not None and saved["status"] == "completed":
        require(native_attempts == saved["work"]["method_counts"]["avl"]["native_attempts_started"],
                "Saved native attempt inventory differs from the completed AVL process ledger")


def concurrency_summary(events, pool, *, complete=True):
    in_flight, peak = 0, 0
    for row in events:
        in_flight += (row["event"] == "native_started") - (row["event"] == "native_finished")
        require(in_flight >= 0, "Native cleanup precedes the process start")
        peak = max(peak, in_flight)
    require(in_flight == 0, "Saved native processes are still in flight")
    submitted, active, finished = set(), {}, set()
    worker_peak = 0
    starts, waited = [], []
    for row in pool:
        kind, job = row["event"], row.get("job")
        if kind == "pool_submit":
            require(job and job not in submitted, "Retained pool has a repeated or unbound submission")
            submitted.add(job)
        elif kind == "pool_start":
            require(job in submitted and job not in finished and job not in active
                    and row["slot_pid"] not in active.values(), "Retained slot or job was reused while running")
            active[job] = row["slot_pid"]
            worker_peak = max(worker_peak, len(active))
            starts.append(row)
        elif kind == "pool_finish":
            require(job in active and row["slot_pid"] == active[job],
                    "Retained worker finished a different job or slot")
            del active[job]
            finished.add(job)
        elif kind == "pool_wait_host_memory":
            waited.append(row)
    require(not complete or (not active and submitted == finished), "Committed run has unfinished retained pool work")
    return dict(peak_observed_native_processes_in_flight=peak, peak_observed_busy_pool_slots=worker_peak,
                pool_slots_still_active_at_end=len(active),
                pool_start_observations=len(starts), pool_host_memory_wait_observations=len(waited),
                peak_pool_reserved_cpus=max((row["reserved_cpus"] for row in starts), default=None),
                peak_pool_reserved_memory_mib=max((row["reserved_memory_mib"] for row in starts), default=None),
                peak_pool_outstanding_host_claims_mib=max((row["outstanding_host_memory_mib"] for row in starts),
                                                          default=None),
                peak_pool_accounted_memory_mib=max((row["total_accounted_memory_mib"] for row in starts), default=None),
                min_pool_host_available_after_outstanding_claims_mib=min(
                    (row["available_host_memory_mib"] - row["outstanding_host_memory_mib"] for row in starts),
                    default=None),
                min_wait_host_available_after_active_claims_mib=min(
                    (row["available_memory_mib"] - row["outstanding_memory_mib"] for row in waited), default=None),
                min_wait_host_available_after_active_and_proposed_claim_mib=min(
                    (row["available_memory_mib"] - row["outstanding_memory_mib"] - row["additional_memory_mib"]
                     for row in waited), default=None))


def sign_delta(d, r, pairs, saved_shas):
    def sign(value):
        return copysign(1, value)

    def origin(case_id, field, row, sha):
        leaf = {"pitch_residual_nm": "pitch_residual_nm", "body_y_moment_nm": "moment_body_nm/1",
                "avl_body_y_about_actual_cg_nm": "avl/moment/body_about_cg_nm/1"}[field]
        return dict(case_id=case_id, saved_result_sha256=sha, json_pointer=row["saved_case_pointer"] + "/state/" + leaf,
                    support=row["support"], load_axes=row["load_axes"], avl_reference=row["avl_reference"],
                    native_evidence_pointer=row["native_evidence_pointer"],
                    dense_case_object_sha256=row["dense_case_object_sha256"],
                    reused_native_evidence_pointer=row["reused_native_evidence_pointer"],
                    reused_dense_case_object_sha256=row["reused_dense_case_object_sha256"])

    changes = []
    for pair in pairs:
        if not pair["physical_inputs_match"]:
            continue
        a, b = pair["d"], pair["r"]
        for field in ("pitch_residual_nm", "body_y_moment_nm", "avl_body_y_about_actual_cg_nm"):
            first = d[a].get(field) if field != "pitch_residual_nm" else d[a]["values"].get(field)
            second = r[b].get(field) if field != "pitch_residual_nm" else r[b]["values"].get(field)
            if finite(first) and finite(second) and sign(first) != sign(second):
                changes.append(dict(d_case_id=a, r_case_id=b, field=field, units="N m", d=first, r=second,
                                    delta=second - first, includes_zero=(first == 0 or second == 0),
                                    native_axes_match=pair["native_axes_match"],
                                    native_reference_match=pair["native_reference_match"],
                                    d_source=origin(a, field, d[a], saved_shas[0]),
                                    r_source=origin(b, field, r[b], saved_shas[1])))
    return sorted(changes, key=lambda row: (row["d_case_id"], row["r_case_id"], row["field"]))


def compare_saved(m7, left, right):
    """Replay the published numerical tolerances, leaving changed work and claims visible."""
    d, r = left["data"], right["data"]
    require(d["input_hashes"] == r["input_hashes"] and d["mission_declaration"] == r["mission_declaration"]
            and d["bindings"]["mission_sha256"] == r["bindings"]["mission_sha256"]
            and d["plan_fingerprint_input"]["resource_policy"] == r["plan_fingerprint_input"]["resource_policy"]
            and all(row["bindings"]["model_sha256"] == MODEL
                    and row["bindings"]["solver"]["executable_sha256"] == STOCK for row in (d, r))
            and m7.reduction_switches(d) == [] and m7.reduction_switches(r) == ["powered", "roll"],
            "Candidate saved pair differs in physical inputs, resource policy or exact stock deployment")
    result = m7.reconcile(left, right)
    evidence = [m7.case_evidence(data) for data in (d, r)]
    work = m7.work_comparison(left, right, evidence)
    status = {side: {case["case_id"]: case for case in data["cases"]} for side, data in (("d", d), ("r", r))}
    rows = []
    for pair in result["pairs"]:
        a, b = pair["first_id"], pair["second_id"]
        rows.append(dict(d=a, r=b, physical_inputs_match=pair["matched_operating_inputs"],
                         native_axes_match=pair["native_axes_match"], native_reference_match=pair["native_reference_match"],
                         support=[status["d"][a]["support"], status["r"][b]["support"]],
                         evidence_kind=[evidence[0][a]["kind"], evidence[1][b]["kind"]],
                         checks_changed=pair["checks_changed"], checks=pair["checks"], metrics=pair["metrics"]))
    requirements = result["requirement_comparison"]
    governors = result["signed_roll_governors"]
    governor_changes = []
    for key in governors[0].keys() | governors[1].keys():
        a, b = (group.get(key, {}) for group in governors)
        for name in ("diagnostic_governor", "supported_authority_governor"):
            first, second = a.get(name) or {}, b.get(name) or {}
            if (first.get("case_id"), first.get("assessment")) != (second.get("case_id"), second.get("assessment")):
                governor_changes.append(dict(group=key, kind=name, d=first, r=second))
    diagnostic = {key: [result[side][key] for side in ("first", "second")] for key in ("flow5", "vsm")}

    def flow_dispositions(arm):
        return {role: {key: case.get(key) for key in ("case_id", "status", "reason", "axial_tolerance_crossed")}
                for role, case in arm["comparisons"].items()}

    def vsm_disposition(arm):
        return (arm["status"], arm["reason"], arm["condition"],
                [(sample["id"], sample["operating_supported"], sample["numerical_status"], sample["failure_reason"])
                 for sample in arm["samples"]])

    signs = sign_delta(load_values(d), load_values(r), rows, (left["digest"], right["digest"]))
    pooled_differences = {
        "first_only": result["first_only"], "second_only": result["second_only"],
        "changed_physical_inputs": [row["d"] for row in rows if not row["physical_inputs_match"]],
        "changed_support": [row["d"] for row in rows if row["support"][0] != row["support"][1]],
        "changed_case_checks": [row["d"] for row in rows if row["checks_changed"]],
        "changed_requirements": [key for key, value in requirements.items()
                                 if value["assessment_changed"] or value["matched_governor"] is False],
        "changed_roll_governors": sorted(governor_changes, key=lambda row: (row["group"], row["kind"])),
        "changed_diagnostic_dispositions": [key for key, project in
                                           (("vsm", vsm_disposition), ("flow5", flow_dispositions))
                                           if project(diagnostic[key][0]) != project(diagnostic[key][1])],
        "metrics_requiring_review": {key: count for key, count in result["metric_status_counts"].items()
                                     if key in {"outside", "missing", "incompatible"} and count},
    }
    return (dict(matched_cases=result["matching_logical_roles"], compatible_physical_inputs=result["compatible_physical_inputs"],
                 metric_status_counts=result["metric_status_counts"], review_items=pooled_differences,
                 signed_pitch_load_changes=signs, work_reconciliation=work,
                 independent_qualification_required=True),
            dict(matched_cases=rows, requirements=requirements, diagnostic_readback=diagnostic,
                 signed_roll_governors=governors))
