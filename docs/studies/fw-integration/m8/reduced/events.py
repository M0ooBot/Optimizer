"""Offline audit of the public B19 reduced preview, wire and scheduler."""
from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
import json
from math import isclose, isfinite
from pathlib import Path
import re
from subprocess import check_output
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[5]
WORKFLOW = "docs/studies/fw-integration/m7/workflow/"
PIN = "e264bbbf376f31793f61b7fb995d38c1d47ecfdc"
NOMINATION = "3f273682a0148bfa5d7cb1e445b33dde3f928593"
RUN = "fw_routine-d619fc6cb38749a78fe510cf90aa75ae"
ARM = "stock-reduced-v1"
FINGERPRINT = "683753ce83ac707cb756831db9aa2e2c6d5b2512bc5c37fd24bcd5f63dd3fec2"
PLAN = "f5d76390694fafc0df1843c753b29ea242ee0af5311128f21863b7012ea8e925"
MODEL = "1bfe21780f626837606f393437315a5c46cfd68c5d70b26fd3d4be2b3668f6ce"
AVL = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
WHEEL = "07b3c5265e29604fbbe16bacc003808d93f1b6120f8dc3fb291c9bff4f85bfb5"
CHANGED = "Signed roll estimate authorizing evidence or selection changed"
DIRECT = "Direct roll evidence superseded a provisional estimate"
NEAR_TIE = "Limiting or near-tied launch trim for this speed, sign and pitch setting"
COUNTERS = ("logical_cases_planned", "logical_cases_dispatched", "logical_cases_accounted",
            "native_processes_started", "native_processes_reaped", "native_operating_points_attempted",
            "native_operating_points_completed", "native_retries_started", "native_reuses", "estimates_published")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def canonical(obj):
    return digest(json.dumps(obj, sort_keys=True, allow_nan=False).encode())


def blob(pin, path):
    return check_output(["git", "cat-file", "blob", f"{pin}:{path}"], cwd=ROOT)


def indexed(rows, key):
    result = {}
    for row in rows:
        item = key(row)
        check(item not in result, f"duplicate identity {item}")
        result[item] = row
    return result


def load():
    folder = WORKFLOW + "b19/reduced/"
    manifest = blob(PIN, folder + "manifest.json")
    check(digest(manifest) == "4ea7ea56a6b443b683a6cc4fe300f055397a273044ad772586f71a2797d1e149", "manifest hash")
    manifest = json.loads(manifest)
    archive = blob(PIN, folder + manifest["archive"]["file"])
    check(digest(archive) == manifest["archive"]["sha256"], "archive hash")
    with ZipFile(BytesIO(archive)) as package:
        check(len(package.namelist()) == len(manifest["files"]) and set(package.namelist()) == manifest["files"].keys(),
              "archive member inventory")
        contents = {name: package.read(name) for name in manifest["files"]}
    for name, raw in contents.items():
        check(manifest["files"][name] == {"length": len(raw), "sha256": digest(raw)}, f"archive member {name}")
    captures = []
    for kind, prefix in (("preview", "preview03-b19-reduced"), ("screen", "reduced03-b19")):
        request, result, receipt, events = [contents[prefix + "/" + name] for name in
                                           ("request.json", "response.json", "receipt.json", "events.jsonl")]
        check(request == blob(PIN, WORKFLOW + f"requests/b19-reduced-{kind}.json"), f"published {kind} request")
        receipt = json.loads(receipt)
        check(not receipt["is_error"] and receipt["tool"] == "screen_design"
              and receipt["request_sha256"] == digest(request) and receipt["response_sha256"] == digest(result),
              f"{kind} client receipt hashes")
        captures.append((json.loads(request), json.loads(result), receipt, [json.loads(line) for line in events.splitlines()]))
    saved, scheduler = [contents[f"designs/flying-wing-1/runs/{RUN}/{name}.json"] for name in ("result", "scheduler")]
    check(digest(blob(NOMINATION, "docs/studies/fw-integration/m7/candidate/planeopt-0.1.0-py3-none-any.whl")) == WHEEL,
          "candidate wheel hash")
    return captures, json.loads(saved), json.loads(scheduler), digest(scheduler)


def bind(captures, saved, scheduler_hash):
    (preview_request, preview, _, preview_events), (request, response, _, _) = captures
    args = request["arguments"]
    check(preview_request["arguments"] == {**args, "preview": True}
          and preview_request["name"] == request["name"] == "screen_design" and "time_limit_s" not in args,
          "preview and dispatched request differ")
    check(args["compute"] == {"mode": "custom", "cpu_limit": 8, "use_accelerators": False}
          and args["candidate_revision"] == "b19" and args["configuration"] == ARM
          and args["mission_declaration"] == response["mission_declaration"], "request versus candidate")
    binding = preview["plan_fingerprint_input"]
    check(canonical(binding) == PLAN and binding["cases"] == preview["cases"]
          and binding["mission_sha256"] == canonical(response["mission"])
          and preview["work_bounds"] == binding["work_bounds"]
          and preview["configuration"] == binding["configuration"]
          and all(preview["resources"][key] == value for key, value in binding["resource_policy"].items()),
          "plan preimage or planned roster")
    for item in (preview, response, saved):
        check(item["engine"] == args["engine"] == "fw-successor-routine-v1"
              and item["configuration"] == {"id": ARM, "fingerprint": FINGERPRINT}
              and item["plan_fingerprint"] == PLAN and item["plan_fingerprint_input"] == binding
              and item["revision"] == "b19", "candidate arm/plan binding")
    for key in ("run_id", "status", "result", "cases", "coverage", "gaps", "work", "counts", "bindings",
                "mission", "mission_declaration", "scheduler_evidence"):
        check(response[key] == saved[key], f"saved and client disagree on {key}")
    check(response["run_id"] == RUN and response["status"] == "completed" and response["parent_run_id"] is None
          and response["scheduler_evidence"] == {"file": "scheduler.json", "sha256": scheduler_hash}
          and response["bindings"]["model_sha256"] == MODEL
          and response["bindings"]["solver"]["executable_sha256"] == AVL
          and saved["solver_deployment"]["avl"]["sha256"] == AVL, "saved deployment identity")
    policy, resources = preview["policy"], preview["resources"]
    check(policy["reductions"] == ["powered", "roll"] and policy["roll"]["command_band_deg"] == 0.25
          and policy["roll"]["selection_scope"] == ["speed", "sign", "pitch setting"]
          and [resources[k] for k in ("workers", "cpu_slots", "memory_mib", "math_threads_per_worker")] == [5, 8, 12288, 1],
          "nominated reduced policy and resources")
    actual_resources = response["work"]["resources"]
    check(actual_resources["numerical_workers"] == resources["workers"]
          and actual_resources["math_threads_per_worker"] == resources["math_threads_per_worker"]
          and len(set(actual_resources["allowed_cpus"])) == resources["cpu_slots"], "realized stock resources")
    check([e["event"] for e in preview_events] == ["submitted", "plan_ready"]
          and [e["sequence"] for e in preview_events] == [1, 2]
          and preview_events[1]["plan_fingerprint"] == PLAN and preview_events[1]["work_bounds"] == preview["work_bounds"]
          and preview_events[0]["counters"] == dict.fromkeys(COUNTERS, 0)
          and preview_events[1]["counters"] == dict(dict.fromkeys(COUNTERS, 0), logical_cases_planned=len(preview["cases"])),
          "preview emitted work or a different plan")
    return preview, response


def audit_estimate(event, plan, records, available, active, generation, stops, expected_cap):
    key = event["case_id"]
    check(key in plan, f"estimate for unplanned case {key}")
    case = plan[key]
    condition = case["condition"]
    parent = key.split(".roll.")[0]
    record = records[parent]
    state, estimate = record["state"], event["estimate"]
    check(canonical(state) == record["observation_hashes"]["summary"], f"estimate parent compact observation {parent}")
    check(case["category"] == "roll" and case["method_bounds"]["estimate_possible"]
          and case["depends_on"][0] == parent and parent in available and key not in available and key not in active
          and event["source_ids"] == [parent] and event["source_sha256"] == record["observation_hashes"]["full"],
          f"estimate authorizer {key}")
    check(event["observation_id"] == f"roll-estimate:{key}:{generation[key] + 1}"
          and event["support"] == estimate["status"] == "estimated" and event["provisional"] is True
          and event["sign"] == (-1 if condition["signed_helix_target"] < 0 else 1)
          and all(event[field] == condition[field] for field in ("speed_m_s", "role", "pitch_setting"))
          and estimate["helix"] == condition["signed_helix_target"]
          and estimate["band_offset_deg"] == condition["pitch_offset_deg"]
          and estimate["pitch_deg"] == state["elevator_deg"] + condition["pitch_offset_deg"],
          f"estimate signed settings or generation {key}")
    cap = event["diagnostic_common_roll_deg"]
    check(cap == expected_cap, f"estimate cap exceeds or misses currently observed travel premise {key}")
    lower, upper = estimate["available_roll_range_deg"]
    command = estimate["required_roll_deg"]
    left, right = stops["left"], stops["right"]
    pitch = estimate["pitch_deg"]
    local_low = max(right[0] - pitch, pitch - left[1])
    local_high = min(right[1] - pitch, pitch - left[0])
    check(event["authority_basis"] == "direct aerodynamic diagnostic"
          and event["direct_candidate_reason"] in (None, NEAR_TIE)
          and cap == estimate["diagnostic_common_roll_deg"] and isfinite(cap) and cap >= 0
          and estimate["command_band_deg"] == 0.25 and lower <= upper
          and estimate["local_roll_range_deg"] == [local_low, local_high]
          and [lower, upper] == [max(local_low, -cap), min(local_high, cap)]
          and isclose(estimate["local_travel_margin_deg"], min(command-local_low, local_high-command), abs_tol=1e-9)
          and isfinite(command) and isclose(estimate["travel_margin_deg"], min(command-lower, upper-command), abs_tol=1e-9),
          f"estimate travel or decision basis {key}")
    generation[key] += 1
    active[key] = event


def scheduler_join(events, scheduler):
    tags = {"native_started", "native_finished", "observation", "retraction", "case_accounted", "case_dispatched"}
    retained = scheduler["events"]["native_and_observations"]

    def key(row):
        return row["event"], row.get("attempt_id") or row.get("observation_id") or row["case_id"]

    def relevant(row):
        return row["event"] in tags and row.get("case_id") != "geometry" and row.get("milestone") != "geometry" and (
            row.get("observation_id") != "provisional_cg" or row["event"] != "retraction"
        )

    wire = indexed((row for row in events if relevant(row)), key)
    internal = indexed((row for row in retained if relevant(row)), key)
    # The coordinator synthesizes the CG replacement retraction and geometry milestones.
    check(list(wire) == list(internal), "scheduler/wire ordered event inventory")
    for identity, raw in internal.items():
        published = wire[identity]
        for field, value in raw.items():
            if field in ("at", "observation_sha256") or field not in published and field in ("returncode", "reason"):
                continue
            check(published.get(field) == value, f"scheduler/wire differing {field} at {identity}")
    return retained


def audit(captures, saved, scheduler, scheduler_hash):
    preview, result = bind(captures, saved, scheduler_hash)
    plan = indexed(preview["cases"], lambda row: row["case_id"])
    rows = indexed(result["cases"], lambda row: row["case_id"])
    check(list(plan) == list(rows), "terminal roster changed")
    for key, case in plan.items():
        check(all(rows[key].get(field) == value for field, value in case.items()), f"terminal plan changed {key}")
    records = saved["mission_result"]["records"]
    check(records == result["mission_result"]["records"] and len(records) == 147, "saved/wire mission records")
    _, _, receipt, events = captures[1]
    check(all(capture[2]["routine_experiments"] == [ARM] for capture in captures),
          "operator did not explicitly enable the R experiment")
    planned_joins = {key: case.get("alias_of") for key, case in plan.items() if case.get("alias_of")}
    accounted, dispatched, starts, finished, active, last, aliases = {}, set(), {}, {}, {}, {}, {}
    generation, changes, per_case, per_method = Counter(), Counter(), Counter(), Counter()
    direct_previous, changed_pending = set(), set()
    flow_work = set()
    cg_retracted = False
    points_started, points_completed = Counter(), Counter()
    local_travel = {}
    mission = result["mission"]
    stops = mission["signed_control_stops_deg"]
    pitch_band = mission["quantities"]["pitch_trim_throw"]["pitch_trim_band"]
    work = Counter(dict.fromkeys(COUNTERS, 0))
    milestones = {}
    previous = 0
    check([e["event"] for e in events[:2]] == ["submitted", "plan_ready"] and events[-1]["event"] == "committed",
          "screen event boundary")
    for sequence, event in enumerate(events, 1):
        tag = event["event"]
        key = event.get("case_id")
        now = event["received_s"]
        check(event["sequence"] == sequence and event["configuration"] == ARM
              and previous <= now <= receipt["received_s"], "ordered event identities and client clock")
        previous = now
        if tag == "plan_ready":
            check(sequence == 2 and event["plan_fingerprint"] == PLAN and event["work_bounds"] == preview["work_bounds"],
                  "screen plan differs from preview")
            work["logical_cases_planned"] = len(plan)
        elif tag == "case_dispatched":
            check(key in plan and key not in dispatched and key not in accounted and not plan[key].get("gap")
                  and key not in planned_joins, f"unexpected dispatch {key}")
            check(set(plan[key]["depends_on"]) <= accounted.keys(), f"dispatch before prerequisite accounting {key}")
            dispatched.add(key)
            work["logical_cases_dispatched"] += 1
        elif tag == "native_started":
            attempt = event["attempt_id"]
            method = event["method"]
            check(key in dispatched and key not in accounted and attempt not in starts and method in {"avl", "flow5"}
                  and (method == "flow5") == key.startswith("flow5."), f"native start {attempt}")
            starts[attempt] = event
            per_case[key] += 1
            per_method[method] += 1
            work["native_processes_started"] += 1
            points = event.get("operating_points", 1)
            check(type(points) is int and points > 0, f"invalid operating point allocation {attempt}")
            if method == "avl":
                check(type(event["pid"]) is int and type(event["start_ticks"]) is int
                      and type(event["worker_pid"]) is int and event["pid"] > 0 and event["start_ticks"] > 0
                      and attempt == f"avl:{event['pid']}:{event['start_ticks']}" and event["work_id"] == key
                      and all(isinstance(event.get(field), str) and re.fullmatch("[0-9a-f]{64}", event[field]) for field in
                              ("command_sha256", "lattice_sha256")) and points == 1,
                      f"AVL attempt identity {attempt}")
            else:
                _, phase = key.split(".")
                work_id = event["work_id"]
                stage = work_id.rsplit(".", 1)[-1]
                check(stage in {"bracket", "direct"} and work_id == f"{key}.{stage}" and work_id not in flow_work
                      and attempt == f"flow5:{phase}:{stage}:{event['pid']}" and points == (5 if stage == "bracket" else 1)
                      and (stage == "bracket" or f"{key}.bracket" in flow_work),
                      f"Flow5 attempt identity or bracket work {attempt}")
                flow_work.add(work_id)
                source = event["source_case_id"]
                check(source in accounted and accounted[source]["support"] == "direct"
                      and source == saved["flow5"]["selection"][key.split(".")[1]]["selected"]["case_id"],
                      f"Flow5 source support or selected case {key}")
            points_started[key] += points
            work["native_operating_points_attempted"] += points
            check(work["native_processes_started"] - work["native_processes_reaped"] <= preview["resources"]["workers"],
                  "concurrent process work limit")
        elif tag == "native_finished":
            attempt = event["attempt_id"]
            check(attempt in starts and attempt not in finished and key not in accounted, f"native finish {attempt}")
            begin = starts[attempt]
            for field in ("method", "case_id", "pid", "worker_pid", "work_id", "command_sha256", "lattice_sha256",
                          "operating_point", "operating_points", "source_case_id", "start_ticks"):
                check(event.get(field) == begin.get(field), f"native attempt changed {field}")
            points = event.get("operating_points_completed", int(event.get("point_returned") is True))
            check(event["status"] == "returned" and event["returncode"] == 0
                  and 0 < points <= begin.get("operating_points", 1), f"native point completion {attempt}")
            finished[attempt] = event
            work["native_processes_reaped"] += 1
            points_completed[key] += points
            work["native_operating_points_completed"] += points
        elif tag == "native_reused":
            source = event["source_id"]
            check(key in planned_joins and key not in aliases and key not in accounted and source in finished
                  and event["source_case_id"] == planned_joins[key] == finished[source]["case_id"]
                  and event["work_id"] == finished[source]["work_id"], "exact reuse lineage")
            aliases[key] = source
            work["native_reuses"] += 1
        elif tag == "case_accounted":
            check(key in plan and key not in accounted and key not in active, f"duplicate accounting or active estimate {key}")
            sources = event["source_ids"]
            support = event["support"]
            terminal = rows[key]
            check(support == terminal["support"] and sources == terminal["source_ids"]
                  and event.get("reason_code") == terminal.get("reason_code")
                  and (key == "low-speed.vsm" or event.get("reason") == terminal.get("reason"))
                  and (support != "direct" or bool(sources) or plan[key]["category"] in {"geometry", "static"})
                  and len(sources) == len(set(sources)) and support in {"direct", "unresolved", "excluded"}
                  and all(source in finished and (finished[source]["case_id"] == key or aliases.get(key) == source)
                          for source in sources)
                  and all(attempt in finished for attempt, begin in starts.items() if begin["case_id"] == key),
                  f"terminal support or native source {key}")
            if key in planned_joins:
                check(sources == [aliases.get(key)] and key not in dispatched, f"alias produced native work {key}")
            if key in records:
                record = records[key]
                wanted = "excluded" if record["execution"] == "declared-gap" else (
                    "direct" if record["state"]["status"] == "supported" else "unresolved")
                check(support == wanted and event["execution"] == record["execution"], f"terminal record support {key}")
                state = record["state"]
                pitch = state.get("elevator_deg")
                area = plan[key]["category"]
                condition = plan[key]["condition"]
                nominal = condition["mass_case"] == "expected" and area in {"launch", "fast", "cruise"} and (
                    plan[key]["mode"] in {"off", "level"})
                primary_launch = area == "launch" and record["context"] == mission["primary"]["id"]
                if (nominal or primary_launch) and state.get("aero_status", state["status"]) == "supported" and pitch is not None:
                    local_travel[key] = min(min(pitch-low, high-pitch) for low, high in stops.values()) - pitch_band
                if area == "roll":
                    check(key in direct_previous and per_case[key] > 0 and sources and support == "direct",
                          f"roll estimate was promoted without direct evidence {key}")
                    parent = plan[key]["depends_on"][0]
                    check(record["state"]["parent_supported"] == (accounted[parent]["support"] == "direct"),
                          f"signed requirement authority disagrees with parent {key}")
            accounted[key] = event
            work["logical_cases_accounted"] += 1
        elif tag == "observation" and event.get("observation_kind") == "signed-roll-estimate":
            check(local_travel, "no observed local travel for an estimate")
            audit_estimate(event, plan, records, accounted, active, generation, stops, max(0, min(local_travel.values())))
            check(key not in direct_previous, f"estimate after direct replacement {key}")
            if key in changed_pending:
                check(any(last[key][field] != event[field] for field in
                          ("estimate", "direct_candidate_reason", "source_sha256", "diagnostic_common_roll_deg")),
                      f"unchanged estimate republished {key}")
                changed_pending.remove(key)
            work["estimates_published"] += 1
        elif tag == "observation":
            milestone = event["milestone"]
            sources = event["source_ids"]
            check(milestone not in milestones and len(sources) == len(set(sources)) > 0
                  and set(sources) <= accounted.keys() and event["provisional"] == (milestone == "provisional_cg")
                  and now == receipt["progress_received_s"][f"{milestone}_s"], "milestone support or receipt clock")
            if milestone == "complete_cg":
                cg = {key for key, case in plan.items() if case["category"] in ("grid", "cruise")}
                check(cg_retracted and set(sources) == cg, "complete CG source denominator")
            milestones[milestone] = now
        elif tag == "retraction" and key:
            check(key in active and active[key]["observation_id"] == event["observation_id"]
                  and key not in accounted and event["reason"] in (CHANGED, DIRECT), f"estimate retraction lineage {key}")
            last[key] = active.pop(key)
            changes[event["reason"]] += 1
            if event["reason"] == DIRECT:
                check(key not in direct_previous and any(begin["case_id"] == key and attempt in finished
                      for attempt, begin in starts.items()), f"direct replacement before probes {key}")
                direct_previous.add(key)
            else:
                changed_pending.add(key)
        elif tag == "retraction":
            check(event["observation_id"] == "provisional_cg" and event["replacement_id"] == "complete_cg"
                  and not cg_retracted and "provisional_cg" in milestones and "complete_cg" not in milestones,
                  "CG replacement lineage")
            cg_retracted = True
        elif tag == "committed":
            check(sequence == len(events) and event["run_id"] == RUN and event["status"] == result["status"]
                  and event["result"] == result["result"], "terminal receipt identity")
        else:
            check(tag == "submitted" and sequence == 1, f"unexpected wire event {tag}")
        check(event["counters"] == work, f"wire work counters at sequence {sequence}")
    roll = {key for key, row in plan.items() if row["category"] == "roll"}
    check(flow_work == {f"flow5.{phase}.{step}" for phase in ("cruise", "climb") for step in ("bracket", "direct")},
          "incomplete Flow5 work sequence")
    check(not active and not changed_pending and roll == direct_previous == set(last) and set(accounted) == set(plan)
          and set(starts) == set(finished) and set(aliases) == set(planned_joins), "unfinished work or estimate")
    groups = defaultdict(list)
    for key, estimate in last.items():
        check(estimate["direct_candidate_reason"] == NEAR_TIE, f"last estimate was not selected for recheck {key}")
        groups[estimate["speed_m_s"], estimate["sign"], estimate["pitch_setting"]].append(
            estimate["estimate"]["travel_margin_deg"])
    check(len(groups) == 12 and all(len(values) == 4 and max(values) - min(values) <= 0.25
                                     for values in groups.values()), "observed near-tie group inventory or span")
    gaps = indexed(result["gaps"], lambda row: row["case_id"])
    unresolved = {key for key, row in rows.items() if row["support"] in {"excluded", "unresolved"}}
    check(gaps.keys() == unresolved and all(
        all(gaps[key].get(field) == rows[key].get(field) for field in ("reason", "reason_code"))
        for key in unresolved), "terminal reason and gap ledger")
    for requirement in result["coverage"]:
        sources = requirement["source_ids"]
        check(len(sources) == len(set(sources)) and set(sources) <= accounted.keys()
              and requirement["case_support"] == {key: accounted[key]["support"] for key in sources},
              f"requirement support denominator {requirement['requirement']}")
    retained = scheduler_join(events, scheduler)
    source_hashes = {event["case_id"]: event["observation_sha256"] for event in retained
                     if event["event"] == "case_accounted" and "observation_sha256" in event}
    for parent in {key.split(".roll.")[0] for key in roll}:
        check(source_hashes.get(parent) == records[parent]["observation_hashes"]["full"],
              f"estimate parent full hash not bound to retained scheduler {parent}")
    counts = result["work"]["method_counts"]
    vsm_progress = [event for event in retained if event["event"] == "vsm_progress"]
    vsm = len(vsm_progress)
    check(all(event["case_id"] == "low-speed.vsm" and event["method"] == "vsm"
              and event["count"] == event["dispatch"]["native_invocations"] == number
              for number, event in enumerate(vsm_progress, 1)), "VSM work accounting sequence")
    check(vsm == counts["vsm"]["native_invocations"] and counts["avl"]["process_starts"] == per_method["avl"]
          and counts["flow5"]["process_starts"] == per_method["flow5"] and result["work"]["actual"] == work
          and counts["selective_roll"] == {"direct_settings": len(roll), "estimate_only": 0}, "final work reconciliation")
    bounds = preview["work_bounds"]
    check(work["logical_cases_dispatched"] <= bounds["task_dispatches"]
          and work["native_processes_started"] <= bounds["native_processes_started"]
          and work["native_operating_points_attempted"] <= bounds["max_native_operating_points"]
          and all(number <= plan[key]["max_native_invocations"] for key, number in per_case.items())
          and all(number <= plan[key]["max_native_operating_points"] for key, number in points_started.items())
          and points_started == points_completed, "realized work exceeds preview or points unfinished")
    powered = Counter(dict.fromkeys(("cases", "supported_cases", "direct_checks", "native_points",
                                     "electrical_lookups", "local_iterations"), 0))
    for key, case in plan.items():
        limits = case.get("method_bounds") or {}
        if "local_iterations" not in limits:
            continue
        state = records[key]["state"]
        prediction = state["powered_prediction"]
        use = {"direct_checks": state["direct_evaluations"], "native_points": points_completed[key],
               "electrical_lookups": prediction["power_lookups"], "local_iterations": prediction["local_iterations"]}
        check(all(type(value) is int and value >= 0 for value in use.values())
              and use["native_points"] <= use["direct_checks"] <= limits["native_points"]
              and use["electrical_lookups"] <= limits["electrical_lookups"]
              and use["local_iterations"] <= limits["local_iterations"], f"bounded powered work {key}")
        powered.update(use)
        powered["cases"] += 1
        powered["supported_cases"] += state["status"] == "supported"
    check(powered == counts["powered_prediction"], "powered prediction work ledger")
    check(saved["vsm"]["solver"]["source_sha256"] == "4f5203a6d8474d185fffd950db5a25fcb2e95caf696318142b2b8e937e6b441a"
          and saved["flow5"]["worker_sha256"] == "81baaa552947b28ef28917190967eff3c4000c7bddc31f5939ef8ff15765af75",
          "candidate diagnostic binaries")
    check(set(milestones) == {"geometry", "low_speed", "aerodynamic", "launch", "provisional_cg", "complete_cg"},
          "milestone inventory")
    w5 = result["mission_result"]["report"]["requirements"]["W5"]
    without_authority = sum(not records[key]["state"]["parent_supported"] for key in roll)
    check(w5["assessment"] == "unresolved" and without_authority > 0, "W5 promoted without qualifying evidence")
    return {"configuration": ARM, "run_id": RUN, "wire_events": len(events), "work": dict(work),
            "case_support": dict(Counter(row["support"] for row in accounted.values())),
            "native_by_method": dict(per_method), "roll_processes": sum(per_case[key] for key in roll),
            "flow5_operating_points": sum(points_completed[key] for key in plan if key.startswith("flow5.")),
            "powered_prediction_work": dict(powered), "vsm_in_process_calls": vsm, "estimate_changed": changes[CHANGED], "estimate_replaced_by_direct": changes[DIRECT],
            "terminal_estimate_only": 0, "direct_roll_without_parent_authority": without_authority, "near_tie_groups": len(groups), "client_milestones_s": milestones,
            "client_final_s": receipt["received_s"], "historical_projection": "separate unmeasured workload",
            "solver_dispatches": 0}


if __name__ == "__main__":
    print(json.dumps(audit(*load()), indent=2, sort_keys=True))
