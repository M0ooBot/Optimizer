"""Capture and check the public M7 routine instrumentation from the client side."""

import argparse
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import re
from statistics import median
from time import monotonic_ns


HERE = Path(__file__).resolve().parent
FIXTURE_SHA = {
    "events.jsonl": "a2c0fed735489b834d8ea6a573ed6410b72f453ee8e118742832d781277a8303",
    "request.json": "2ef395ea1bd6268a5098155653c782b95b77445a6f768913deed47dcfbf45941",
    "preview.json": "49196a819bf5ae70f2d0fef3b77f1ac229735ddd24ba5aae9dba4168799a53de",
    "response.json": "948a9ad38ad6b0b1608af24bfc11eeefd2fc6d93a825cab75a5164f629c5cb3d",
}
EXAMPLE_PLAN = "3f22d7f8040182fe281ec71119b1824fcf065bc1e6660bff3ec5c515cd6e4eec"
SCHEMA = "fw-m9-client-capture-v1"
ROUTINE = "fw-successor-routine-v1"
COUNTERS = ("logical_cases_planned", "logical_cases_dispatched", "logical_cases_accounted",
            "native_processes_started", "native_processes_reaped", "native_operating_points_attempted",
            "native_operating_points_completed", "native_retries_started", "native_reuses", "estimates_published")
TARGETS = {"geometry": 10, "aerodynamic": 60, "launch": None, "low_speed": 150,
           "provisional_cg": None, "complete_cg": 90, "committed_receipt": 300}
TERMINAL = {"committed", "not_started", "failed", "cancelled"}
SUPPORT = {"direct", "estimated", "marginal", "unresolved", "excluded", "missing"}
USABLE = {"direct", "estimated", "marginal"}
PHASES = {"geometry": {"geometry"}, "aerodynamic": {"cg", "grid", "cruise", "launch", "fast", "roll"},
          "launch": {"launch", "roll"}, "low_speed": {"low_speed", "low-speed", "vsm", "launch", "roll"},
          "provisional_cg": {"cg", "grid", "cruise"}, "complete_cg": {"cg", "grid", "cruise"}}
WORK_BOUNDS = {"logical_cases_planned": "logical_cases", "logical_cases_accounted": "logical_cases",
               "logical_cases_dispatched": "task_dispatches", "native_processes_started": "native_processes_started",
               "native_operating_points_attempted": "max_native_operating_points",
               "native_retries_started": "native_retries_started"}
NATIVE_STATUS = {"returned", "retryable_failure", "failed", "cancelled", "timeout", "unresolved", "no_point"}
REDUCED = "stock-reduced-v1"
SIGNED_ESTIMATE = "signed-roll-estimate"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def hash_bytes(data):
    return sha256(data).hexdigest()


def object_sha(obj):
    return hash_bytes(canonical(obj))


def decode(raw):
    return [json.loads(line) for line in raw.splitlines()]


class ReceiptLog:
    """Wrap an instrumented client's individual request and progress callbacks."""

    def __init__(self, path, request, preview, *, kind, delivery, clock_id=None):
        require(kind in {"normal", "synthetic"} and delivery in {"ordinary", "measurement_sink"},
                "Unknown client capture kind or delivery mode")
        self.path = Path(path)
        self.request_sha = object_sha(request)
        self.preview_sha = object_sha(preview)
        self.kind = kind
        self.delivery = delivery
        self.clock_id = clock_id
        self.stream = None
        self.closed_request = False

    def __enter__(self):
        self.stream = self.path.open("xb")
        self._append(dict(schema=SCHEMA, record="submission", clock="monotonic_ns", at_ns=monotonic_ns(),
                          request_sha256=self.request_sha, preview_sha256=self.preview_sha,
                          kind=self.kind, delivery=self.delivery, clock_id=self.clock_id))
        return self

    def _append(self, record):
        self.stream.write(canonical(record) + b"\n")
        self.stream.flush()

    def received(self, event):
        at_ns = monotonic_ns()
        require(not self.closed_request, "Client progress arrived after the final reply or transport failure")
        self._append(dict(record="event", at_ns=at_ns, event=event))

    def response(self, result):
        at_ns = monotonic_ns()
        require(not self.closed_request, "Duplicate final client reply")
        self._append(dict(record="response", at_ns=at_ns, result_sha256=object_sha(result)))
        self.closed_request = True

    def transport_failed(self, reason):
        at_ns = monotonic_ns()
        require(not self.closed_request and isinstance(reason, str) and reason, "Invalid client transport ending")
        self._append(dict(record="transport_failed", at_ns=at_ns, reason=reason))
        self.closed_request = True

    def __exit__(self, *_):
        self.stream.close()


def cases_by_id(cases):
    ids = {item["case_id"]: item for item in cases}
    require(len(ids) == len(cases), "Repeated logical case")
    return ids


def logical_case(row):
    return {key: row[key] for key in ("case_id", "category", "operation", "condition", "depends_on")}


def plan_preimage(preview):
    preimage = preview.get("plan_fingerprint_input")
    if preimage is not None:
        encoded = json.dumps(preimage, sort_keys=True, allow_nan=False).encode()
        require(hash_bytes(encoded) == preview["plan_fingerprint"]
                and all(preimage[key] == preview[key] for key in ("configuration", "cases", "work_bounds"))
                and all(preview["resources"].get(key) == value for key, value in preimage["resource_policy"].items()),
                "Plan fingerprint preimage differs from its published plan")
    return preimage


def physical_point(event):
    method = event["method"].lower()
    ordinal = event.get("operating_point") if method == "avl" else None
    require(ordinal is None or (type(ordinal) is int and ordinal > 0), "Invalid AVL operating point ordinal")
    return method, event["work_id"], ordinal


def launch_binding(declaration, roster):
    if declaration is None or "launch" not in declaration:
        return None, []
    points = declaration["launch"]
    require(isinstance(points, list) and all(isinstance(point, dict) and isinstance(point.get("id"), str) and point["id"] for point in points),
            "Declared launch points lack stable IDs")
    requested = {point["id"]: point.get("speed_m_s") for point in points}
    require(len(requested) == len(points), "Duplicate launch declaration ID")
    require(all(speed is None or (type(speed) in (int, float) and isfinite(speed) and speed > 0)
                for speed in requested.values()), "Invalid declared launch speed")
    bound = {key: [] for key in requested}
    missing = []
    for key, row in roster.items():
        if row["category"] != "launch":
            continue
        condition = row["condition"]
        explicit = condition.get("launch_id")
        # The published example encodes the role in launch.<id>.<power setting>.
        legacy = re.search(r"(?:^|\.)launch\.(.+)\.(?:off|full|steady|level)$", key)
        inferred = legacy[1] if legacy else None
        require(explicit is None or (isinstance(explicit, str) and explicit and (inferred is None or explicit == inferred)),
                f"Conflicting preview launch identity for {key}")
        launch_id = explicit or inferred
        if launch_id is None:
            missing.append(f"unknown preview launch identity for {key}")
            continue
        require(launch_id in requested, f"Launch preview role {launch_id} is absent from the declaration")
        speed, planned = requested[launch_id], condition.get("speed_m_s")
        if speed is not None and planned is not None:
            require(type(planned) in (int, float) and planned == speed,
                    f"Declared launch speed for {launch_id} differs from preview case {key}")
        elif speed is not None:
            missing.append(f"no preview speed for {key}")
        bound[launch_id].append(key)
    missing.extend(f"no preview case for declared launch role {key}" for key, cases in bound.items() if not cases)
    return bound, missing


def validate_signed_estimate(event, roster, accounted, active):
    case, sources = event["case_id"], event["source_ids"]
    row = roster[case]
    condition, dependencies = row["condition"], row["depends_on"]
    target, sign = condition.get("signed_helix_target"), event["sign"]
    common = event["diagnostic_common_roll_deg"]
    require(row["category"] == "roll" and case not in accounted
            and all(previous["case_id"] != case for previous in active.values())
            and dependencies and sources == [dependencies[0]] and sources[0] in accounted
            and roster[sources[0]]["category"] == "launch"
            and re.fullmatch(r"[a-f0-9]{64}", event["source_sha256"])
            and event["support"] == "estimated" and event["provisional"] is True and "milestone" not in event
            and isinstance(event["estimate"], dict) and isinstance(event["authority_basis"], (str, dict))
            and type(common) in (int, float) and isfinite(common) and common >= 0
            and type(sign) is int and sign in {-1, 1} and type(target) in (int, float)
            and isfinite(target) and target * sign > 0
            and all(event[key] == condition[key] for key in ("role", "pitch_setting", "speed_m_s")),
            "Signed roll estimate loses its provisional or physical plan binding")


def validate_events(events, request, preview, result):
    args = request["arguments"]
    engine, config = args["engine"], args["configuration"]
    require(request["name"] == "screen_design" and not args.get("preview") and engine == ROUTINE,
            "Expected a routine screen request")
    require(preview["schema"] == "fw-routine-preview-v1" and preview["engine"] == engine
            and preview["revision"] == args["candidate_revision"] and preview["configuration"]["id"] == config,
            "Submitted request differs from its frozen preview")
    declaration = args.get("mission_declaration")
    if declaration is not None:
        require(declaration["schema"] == "fw-routine-declaration-v1" and declaration["revision"] == preview["revision"],
                "Mission declaration revision differs from the frozen preview")
    plan = preview["plan_fingerprint"]
    preimage = plan_preimage(preview)
    roster = cases_by_id(preview["cases"])
    visited, visiting = set(), set()

    def visit(case):
        require(case in roster and case not in visiting, "Plan has a cyclic or unbound dependency")
        if case in visited:
            return
        visiting.add(case)
        for dependency in roster[case]["depends_on"]:
            visit(dependency)
        visiting.remove(case)
        visited.add(case)

    for case in roster:
        visit(case)
    if declaration is not None:
        for role in ("cruise", "fast", "low_speed"):
            declared = declaration.get(role)
            if declared and declared.get("speed_m_s") is not None:
                categories = {role, role.replace("_", "-")}
                if role == "low_speed":
                    categories.add("vsm")
                related = [row for row in roster.values() if row["category"] in categories]
                require(any(row["condition"].get("speed_m_s") == declared["speed_m_s"] for row in related),
                        f"Declared {role} speed has no matching preview case")
    launch_cases, unbound_launch = launch_binding(declaration, roster)
    counters = dict.fromkeys(COUNTERS, 0)
    dispatched, retried = set(), set()
    attempts, finished, reused, accounted, observations, retractions = {}, {}, {}, {}, {}, {}
    active_estimates = {}
    work_points, eligible_observations, method_counts = set(), set(), {}
    case_processes = {}
    plan_seen, terminal, server_time = False, None, 0
    for sequence, event in enumerate(events, 1):
        kind, elapsed = event["event"], event["elapsed_s"]
        require(event["schema"] == "fw-routine-event-v1" and type(event["sequence"]) is int
                and event["sequence"] == sequence and type(elapsed) in (int, float)
                and isfinite(elapsed) and elapsed >= server_time and terminal is None,
                f"Invalid event or sequence at {sequence}")
        if config == REDUCED:
            require(event.get("configuration") == config, "Reduced event differs from its configuration binding")
        server_time = elapsed
        new = event["counters"]
        require(new.keys() >= counters.keys() and all(type(new[k]) is int and new[k] >= counters[k] for k in counters),
                f"Invalid cumulative work counters at event {sequence}")
        case = event.get("case_id")
        if case is not None:
            require(plan_seen and case in roster, f"Unplanned case event for {case}")
        delta = {}
        if kind == "submitted":
            require(sequence == 1 and event["engine"] == engine and event["configuration"] == config,
                    "Submission differs from expected request")
        elif kind == "plan_ready":
            require(not plan_seen and event["plan_fingerprint"] == plan, "Duplicate or changed plan_ready")
            require(preimage is None or event.get("work_bounds") == preview["work_bounds"],
                    "Published plan_ready bounds differ from the plan fingerprint")
            plan_seen = True
            delta["logical_cases_planned"] = len(roster)
        elif kind == "case_dispatched":
            require(case in roster and case not in dispatched and case not in accounted, "Duplicate or invalid dispatch")
            dispatched.add(case)
            delta["logical_cases_dispatched"] = 1
        elif kind == "native_started":
            attempt, work, method = (event[key] for key in ("attempt_id", "work_id", "method"))
            require(attempt and work and method and attempt not in attempts and case in dispatched
                    and case not in accounted, "Duplicate or unbound fresh native attempt")
            point = physical_point(event)
            if "retry_of" in event:
                parent = event["retry_of"]
                require(parent in finished and finished[parent]["status"] == "retryable_failure" and parent not in retried
                        and physical_point(attempts[parent]) == point and attempts[parent]["case_id"] == case
                        and all(attempts[parent].get(key) == event.get(key)
                                for key in ("command_sha256", "lattice_sha256")),
                        "Retry did not follow a unique failed and reaped attempt at the same work")
                retried.add(parent)
                delta["native_retries_started"] = 1
            else:
                require(point not in work_points, "Duplicate physical work lacks a retry")
                work_points.add(point)
            attempts[attempt] = event
            delta["native_processes_started"] = 1
            case_processes[case] = case_processes.get(case, 0) + 1
            if "max_native_invocations" in roster[case]:
                require(case_processes[case] <= roster[case]["max_native_invocations"],
                        "A logical case exceeded its planned native process bound")
            points = event.get("operating_points", 1 if method.lower() == "avl" else None)
            require(type(points) is int and points > 0 and (method.lower() != "avl" or points == 1),
                    "Native process start lacks its operating point count")
            delta["native_operating_points_attempted"] = points
            method_work = method_counts.setdefault(method.lower(), dict(process_starts=0, process_reaps=0,
                                                                       attempted_points=0, completed_points=0))
            method_work["process_starts"] += 1
            method_work["attempted_points"] += points
        elif kind == "native_finished":
            attempt = event["attempt_id"]
            require(attempt in attempts and attempt not in finished and event["status"]
                    and all(attempts[attempt][key] == event[key] for key in ("work_id", "method")),
                    "Unbound or repeated native process cleanup")
            started = attempts[attempt]
            require(all(key not in event or started.get(key) == event[key] for key in
                        ("case_id", "operating_point", "command_sha256", "lattice_sha256", "pid", "start_ticks")),
                    "Native process cleanup differs from start identity")
            finished[attempt] = event
            delta["native_processes_reaped"] = 1
            method = event["method"].lower()
            attempted = started.get("operating_points", 1)
            default = int(event["status"] == "returned") if method == "avl" else (
                0 if event["status"] in {"cancelled", "timeout"} else None)
            completed = event.get("operating_points_completed", default)
            require(type(completed) is int and 0 <= completed <= attempted
                    and (method != "avl" or (completed == default
                         and event.get("point_returned", bool(completed)) is bool(completed))),
                    "Native process cleanup lacks a valid returned point count")
            delta["native_operating_points_completed"] = completed
            method_counts[method]["process_reaps"] += 1
            method_counts[method]["completed_points"] += completed
        elif kind == "native_reused":
            owner = event["source_id"]
            pair = (case, event["work_id"])
            require(case in roster and case not in accounted and pair not in reused and owner in attempts
                    and attempts[owner]["work_id"] == event["work_id"] and attempts[owner]["case_id"] != case,
                    "Repeated or unbound native reuse")
            reused[pair] = owner
            delta["native_reuses"] = 1
        elif kind == "case_accounted":
            require(case in roster and case not in accounted and event["support"] in SUPPORT,
                    "Unbound, duplicate or unsupported case accounting")
            require(all(a in finished for a, source in attempts.items() if source["case_id"] == case),
                    "Case accounted before its native attempt reaped")
            linked = {a for a, owner in attempts.items()
                      if owner["case_id"] == case or reused.get((case, owner["work_id"])) == a}
            sources = set(event.get("source_ids", []))
            require(all(source in linked and source in finished and finished[source]["status"] == "returned"
                        for source in sources & attempts.keys()), "Case uses unfinished or unbound native evidence")
            if linked and event["support"] in USABLE:
                require(sources & linked, "Native-backed case has no bound attempt source")
            accounted[case] = event
            delta["logical_cases_accounted"] = 1
            if config == REDUCED and event["support"] == "estimated":
                estimate = active_estimates.pop(event.get("estimate_observation_id"), None)
                require(estimate is not None and estimate["case_id"] == case
                        and event["source_ids"] == estimate["source_ids"],
                        "Estimated case has no matching live signed estimate")
            elif config == REDUCED:
                require("estimate_observation_id" not in event
                        and all(est["case_id"] != case for est in active_estimates.values()),
                        "Direct or unsupported case retains a live signed estimate")
            elif preimage is not None and event["support"] == "estimated":
                delta["estimates_published"] = 1
        elif kind == "observation" and event.get("observation_kind") == SIGNED_ESTIMATE:
            key = event["observation_id"]
            require(config == REDUCED and plan_seen and isinstance(key, str) and key and key not in observations,
                    "Signed estimate only belongs to the explicit reduced request")
            validate_signed_estimate(event, roster, accounted, active_estimates)
            observations[key] = active_estimates[key] = event
            delta["estimates_published"] = 1
        elif kind == "observation":
            key, milestone, sources = (event[name] for name in ("observation_id", "milestone", "source_ids"))
            require(plan_seen and key and key not in observations and milestone in TARGETS.keys() - {"committed_receipt"}
                    and type(event["provisional"]) is bool and sources and len(set(sources)) == len(sources),
                    "Unbound or duplicate observation")
            require(set(sources) <= accounted.keys()
                    and any(roster[case]["category"] in PHASES[milestone] for case in sources),
                    "Observation lacks bound and applicable case evidence")
            usable = any(roster[case]["category"] in PHASES[milestone] and accounted[case]["support"] in USABLE
                         for case in sources)
            diagnostic = milestone == "low_speed" and any(
                roster[case]["category"] == "vsm" and accounted[case]["support"] == "unresolved"
                and accounted[case].get("counts", {}).get("supported_states", 0) > 0 for case in sources)
            require(usable or milestone == "complete_cg" or diagnostic,
                    "Observation lacks bound and applicable case evidence")
            if milestone == "geometry":
                require(usable and not event["provisional"], "Bound geometry cannot be unsupported or provisional")
            if milestone == "complete_cg":
                cg = {k for k, row in roster.items() if row["category"] in PHASES[milestone]}
                require(cg <= accounted.keys() and not event["provisional"],
                        "Complete CG is missing accounted grid or cruise evidence")
            if milestone == "provisional_cg":
                require(event["provisional"], "Provisional CG must carry provisional support")
            if preimage is None and event.get("support") == "estimated":
                delta["estimates_published"] = 1
            if milestone == "complete_cg" or (usable and event.get("support") in USABLE | {None}):
                eligible_observations.add(key)
            observations[key] = event
        elif kind == "retraction":
            key = event["observation_id"]
            require(key in observations and key not in retractions and event["reason"],
                    "Retraction has no current observation or reason")
            if observations[key].get("observation_kind") == SIGNED_ESTIMATE:
                estimate = active_estimates.pop(key, None)
                require(estimate is not None and estimate["case_id"] == case,
                        "Signed estimate retraction is not bound to an active case")
            retractions[key] = event
        elif kind in TERMINAL:
            terminal = event
            if kind != "committed":
                require("run_id" not in event and event["reason_code"], "Noncommitted terminal event carries a committed run")
                if kind == "not_started":
                    require(not attempts and all(roster[key]["category"] == "geometry" for key in dispatched | accounted.keys())
                            and all(item.get("milestone") == "geometry" for item in observations.values()),
                            "Not-started request performed work beyond geometry preparation")
        else:
            raise ValueError(f"Unrecognized contract event {kind!r}")
        require((sequence > 1 or kind == "submitted")
                and all(new[k] == counters[k] + delta.get(k, 0) for k in counters)
                and new["native_operating_points_completed"] <= new["native_operating_points_attempted"],
                f"Event and work delta disagree at {sequence}")
        counters = {key: new[key] for key in COUNTERS}
    replacements_pending = []
    for key, info in retractions.items():
        replacement = info.get("replacement_id")
        if replacement in observations:
            require(observations[replacement]["sequence"] > observations[key]["sequence"],
                    "Retraction points to an earlier or identical observation")
            if observations[key].get("observation_kind") == SIGNED_ESTIMATE:
                require(observations[replacement].get("observation_kind") == SIGNED_ESTIMATE
                        and observations[replacement]["case_id"] == observations[key]["case_id"],
                        "Signed estimate replacement points to another physical case or milestone")
        elif replacement is not None:
            replacements_pending.append(replacement)
    if terminal and terminal["event"] == "committed":
        require(plan_seen and attempts.keys() == finished.keys() and not replacements_pending and not active_estimates,
                "Commit precedes cleanup, frozen plan or promised observation replacement")
        require(terminal["status"] in {"completed", "partial"} and terminal["run_id"] and terminal["result"],
                "Invalid committed event")
        if terminal["status"] == "completed":
            require(accounted.keys() == roster.keys(), "Completed commit is missing planned cases")
    if result is not None:
        reconcile_result(result, preview, terminal, counters, accounted, method_counts)
    return dict(terminal=terminal, counters=counters, accounted=accounted, observations=observations,
                retractions=retractions, pending_replacements=replacements_pending,
                pending_attempts=sorted(attempts.keys() - finished.keys()), plan=plan,
                eligible_observations=eligible_observations, method_counts=method_counts,
                declared_launch_cases=launch_cases, unbound_launch=unbound_launch,
                unsupported_native_methods=sorted(method_counts.keys() - {"avl", "flow5"}),
                unsupported_native_statuses=sorted({e["status"] for e in finished.values()} - NATIVE_STATUS))


def reconcile_result(result, preview, terminal, counters, accounted, method_counts):
    if terminal is not None and terminal["event"] == "not_started":
        require(result.get("status") == "not_started" and result.get("engine") == preview["engine"]
                and result.get("revision") == preview["revision"]
                and result.get("configuration") == preview["configuration"]["id"]
                and isinstance(result.get("reason_code"), str) and result["reason_code"] == terminal["reason_code"]
                and {"run_id", "result"} <= result.keys() and result["run_id"] is None and result["result"] is None,
                "Not-started response differs from its event or frozen request")
        require_actual_counters(result, counters, "Not-started work ledger differs from client events")
        return
    require(terminal is not None and terminal["event"] == "committed" and result["schema"] == "fw-routine-result-v1"
            and all(result[key] == terminal[key] for key in ("run_id", "status", "result"))
            and result["evidence"]["result"] == terminal["result"]
            and all(result[key] == preview[key] for key in ("engine", "configuration", "plan_fingerprint", "revision")),
            "Committed response differs from its event or frozen plan")
    require(preview.get("plan_fingerprint_input") == result.get("plan_fingerprint_input"),
            "Committed plan fingerprint preimage differs from preview")
    preview_rows, result_rows = (cases_by_id(document["cases"]) for document in (preview, result))
    require(list(preview_rows) == list(result_rows)
            and all(logical_case(preview_rows[k]) == logical_case(result_rows[k]) for k in preview_rows),
            "Committed logical order, conditions or dependencies differ from preview")
    require_actual_counters(result, counters, "Committed work ledger differs from client events")
    bounds, preview_bounds = result["work"]["bounds"], preview["work_bounds"]
    require(bounds == preview_bounds and bounds["logical_cases"] == len(result_rows)
            and all(type(bounds[name]) is int and counters[counter] <= bounds[name]
                    for counter, name in WORK_BOUNDS.items() if name in bounds),
            "Committed work exceeds or differs from the frozen bounds")
    native = result["work"].get("method_counts", {})
    comparisons = (("avl", "native_attempts_started", "process_starts"), ("avl", "native_attempts_reaped", "process_reaps"),
                   ("flow5", "process_starts", "process_starts"))
    for method, reported, recorded in comparisons:
        if reported in native.get(method, {}):
            require(native[method][reported] == method_counts.get(method, {}).get(recorded, 0),
                    f"Committed {method} {reported} differs from process events")
    vsm_calls = native.get("vsm", {}).get("native_invocations")
    if vsm_calls is not None and "vsm_native_invocations" in bounds:
        require(type(vsm_calls) is int and 0 <= vsm_calls <= bounds["vsm_native_invocations"],
                "VSM library calls exceed the diagnostic work bound")
    for key, row in result_rows.items():
        if key in accounted:
            event = accounted[key]
            require(all(row.get(k) == event.get(k) for k in ("support", "source_ids", "reason_code")),
                    f"Committed support or evidence differs from accounting for {key}")
            if result["configuration"]["id"] == REDUCED and row["support"] == "estimated":
                require(row.get("estimate_observation_id") == event["estimate_observation_id"]
                        and row.get("estimate_run_id") == result["run_id"],
                        "Committed estimate differs from its active receipt or run")
            elif result["configuration"]["id"] == REDUCED:
                require("estimate_observation_id" not in row and "estimate_run_id" not in row,
                        "Unestimated result carries a signed estimate binding")
        else:
            require(result["status"] == "partial" and row.get("support") in {"missing", "unresolved", "excluded"}
                    and row.get("reason_code"), f"Unfinished partial case lacks its omission: {key}")
    coverage = result["coverage"]
    require({row["requirement"] for row in preview["coverage"]} <= {row["requirement"] for row in coverage}
            and all(set(row["source_ids"]) <= result_rows.keys() for row in coverage),
            "Committed coverage loses a planned requirement or refers to an unknown case")
    gaps = {row["case_id"]: row["reason_code"] for row in result["gaps"]}
    require(len(gaps) == len(result["gaps"]) and gaps.keys() <= result_rows.keys()
            and all(gaps.get(k) == row.get("reason_code") and k in gaps for k, row in result_rows.items()
                    if row.get("support") in {"missing", "excluded"} or k not in accounted),
            "Missing or inconsistent committed gap inventory")


def require_actual_counters(result, counters, message):
    actual = result["work"]["actual"]
    require(all(actual.get(key) == value and type(actual[key]) is int for key, value in counters.items()), message)


def client_envelope(records, receipt, request):
    """Use receipt offsets retained by the M7 client without constructing a clock epoch."""
    received = receipt["received_s"]
    startup = receipt["startup_s"]
    require(receipt["schema"] == "fw-routine-client-receipt-v1" and receipt["tool"] == request["name"]
            and receipt["is_error"] is False and type(startup) in (int, float) and isfinite(startup)
            and startup >= 0 and type(received) in (int, float) and isfinite(received) and received >= 0,
            "Invalid M7 client receipt")
    previous = 0.
    offsets, first = {}, {}
    for sequence, event in enumerate(records, 1):
        at = event["received_s"]
        require(type(at) in (int, float) and isfinite(at) and previous <= at <= received,
                "Nonmonotonic M7 client receipts or receipt outside the response interval")
        name = event.get("milestone", "observation") if event["event"] == "observation" else event["event"]
        offsets[sequence] = at
        first.setdefault(name + "_s", at)
        previous = at
    require(first == receipt["progress_received_s"], "M7 receipt progress does not rebind to the event stream")
    return offsets, received, startup


def attempt_report(records, request, preview, result=None, *, server_only=False, client_receipt=None):
    startup_elapsed = None
    require(not (server_only and client_receipt is not None), "Request must use one receipt clock basis")
    if server_only:
        events, elapsed, response_elapsed = records, {}, None
        basis, delivery, capture_error = "server_only", None, None
        clock_id = epoch = latest = None
    elif client_receipt is not None:
        require(result is not None, "Published client receipt requires its original response")
        events = records
        elapsed, response_elapsed, startup_elapsed = client_envelope(events, client_receipt, request)
        basis, delivery, capture_error = "published_client_relative", "ordinary", None
        clock_id = epoch = latest = None
    else:
        header, *body = records
        require(header.get("record") == "submission" and header.get("schema") == SCHEMA
                and header["clock"] == "monotonic_ns" and header["kind"] in {"normal", "synthetic"}
                and header["delivery"] in {"ordinary", "measurement_sink"}
                and header["request_sha256"] == object_sha(request) and header["preview_sha256"] == object_sha(preview),
                "Client log lacks its bound monotonic submission")
        clock_id = header.get("clock_id")
        previous = epoch = header["at_ns"]
        require(type(epoch) is int and epoch >= 0, "Invalid client submission timestamp")
        basis, delivery, capture_error = header["kind"], header["delivery"], None
        events, elapsed, response_elapsed = [], {}, None
        for row in body:
            now = row["at_ns"]
            require(type(now) is int and now >= previous and response_elapsed is None and capture_error is None,
                    "Nonmonotonic client receipts or a receipt after transport ended")
            previous = now
            seconds = (now - epoch) / 10**9
            key = row["record"]
            if key == "event":
                events.append(row["event"])
                elapsed[len(events)] = seconds
            elif key == "response":
                require(result is not None and row["result_sha256"] == object_sha(result),
                        "Client reply digest differs from the retained result")
                response_elapsed = seconds
            elif key == "transport_failed":
                require(row.get("reason"), "Missing transport failure reason")
                capture_error = row["reason"]
            else:
                raise ValueError(f"Unknown client record {key!r}")
        latest = previous
    audit = validate_events(events, request, preview, result)
    terminal = audit["terminal"] or {}
    state = terminal["status"] if terminal.get("event") == "committed" else terminal.get("event", "incomplete")
    observations = {name: None for name in TARGETS}
    history, signed_roll_history = [], []
    for key, event in audit["observations"].items():
        retracted = audit["retractions"].get(key)
        received = elapsed.get(event["sequence"])
        if event.get("observation_kind") == SIGNED_ESTIMATE:
            case = audit["accounted"].get(event["case_id"], {})
            signed_roll_history.append(dict(
                id=key, case_id=event["case_id"], received_s=received, server_s=event["elapsed_s"],
                source_id=event["source_ids"][0], source_sha256=event["source_sha256"], sign=event["sign"],
                estimate_sha256=object_sha(event["estimate"]), retraction=retracted,
                retraction_received_s=elapsed.get(retracted["sequence"]) if retracted else None,
                finalized=case.get("estimate_observation_id") == key,
            ))
            continue
        milestone = event["milestone"]
        event_time = dict(id=key, milestone=milestone, received_s=received, server_s=event["elapsed_s"],
                          provisional=event["provisional"], sources=event["source_ids"], retraction=retracted,
                          source_support={source: audit["accounted"][source]["support"] for source in event["source_ids"]},
                          qualified_for_milestone=key in audit["eligible_observations"])
        history.append(event_time)
        if (key in audit["eligible_observations"] and observations[milestone] is None and received is not None
                and (retracted is None or milestone == "provisional_cg")
                and (milestone != "complete_cg" or not event["provisional"])):
            observations[milestone] = received
    commit_event_s = elapsed.get(terminal.get("sequence")) if terminal.get("event") == "committed" else None
    if commit_event_s is not None and response_elapsed is not None:
        observations["committed_receipt"] = max(commit_event_s, response_elapsed)
    synthetic = (preview["revision"] == "example-wing-r1" or preview["plan_fingerprint"] == EXAMPLE_PLAN
                 or terminal.get("run_id") == "fw_successor-contract-example"
                 or any(gap.get("reason_code", "").startswith("example_") for gap in preview["gaps"]))
    reasons = []
    if basis in {"server_only", "synthetic"} or synthetic:
        reasons.append("synthetic_or_server_clock_only")
    if basis == "published_client_relative":
        reasons.append("published_receipt_outside_reviewed_timing_campaign")
    if delivery != "ordinary":
        reasons.append("ordinary_delivery_unverified")
    if state != "completed" or result is None or observations["committed_receipt"] is None:
        reasons.append("no_completed_client_receipt")
    if capture_error:
        reasons.append("transport_failed")
    if audit["counters"]["native_processes_started"] == 0:
        reasons.append("no_observed_native_work")
    if audit["unsupported_native_statuses"]:
        reasons.append("unclassified_native_status")
    if audit["unsupported_native_methods"]:
        reasons.append("unclassified_native_method")
    if audit["unbound_launch"]:
        reasons.append("declared_launch_unbound_to_preview")
    plan_seen = next((elapsed.get(event["sequence"]) for event in events if event["event"] == "plan_ready"), None)
    report = dict(status=state, clock_basis=basis, delivery=delivery, exclusion_reasons=reasons, plan_seen_s=plan_seen,
                terminal=terminal or None, transport_error=capture_error, plan_fingerprint=audit["plan"],
                client_clock_id=clock_id, submission_ns=epoch, last_receipt_ns=latest,
                unsupported_native_statuses=audit["unsupported_native_statuses"],
                unsupported_native_methods=audit["unsupported_native_methods"],
                declared_launch_cases=audit["declared_launch_cases"], unbound_launch=audit["unbound_launch"],
                work=audit["counters"], external_work_by_method=audit["method_counts"],
                accounted=list(audit["accounted"]), pending_attempts=audit["pending_attempts"],
                pending_replacements=audit["pending_replacements"], observations_s=observations,
                observation_history=history, commit_event_s=commit_event_s, final_response_s=response_elapsed,
                server_startup_s=startup_elapsed,
                target_miss_s={k: max(0., observations[k] - target)
                               if observations[k] is not None and (k != "committed_receipt" or state == "completed") else None
                               for k, target in TARGETS.items() if target is not None})
    if preview["configuration"]["id"] == REDUCED:
        report["signed_roll_history"] = signed_roll_history
    return report


def example():
    blobs = {name: (HERE / "fixture" / name).read_bytes().replace(b"\r\n", b"\n") for name in FIXTURE_SHA}
    require({k: hash_bytes(raw) for k, raw in blobs.items()} == FIXTURE_SHA, "Pinned M7 example digest differs")
    example_result = attempt_report(decode(blobs["events.jsonl"]), *(json.loads(blobs[k]) for k in
                                    ("request.json", "preview.json", "response.json")), server_only=True)
    return dict(source_commit="f8bf5a88701dc2564e90684ebcd1bf7e626f5edd", fixture_sha256=FIXTURE_SHA, **example_result)


def open_bound(root, artifact):
    filename = (root / artifact["path"]).resolve()
    require(filename.is_relative_to(root), "Campaign artifact is outside the campaign directory")
    data = filename.read_bytes()
    require(hash_bytes(data) == artifact["sha256"], f"Campaign artifact digest differs: {artifact['path']}")
    return data


def stats(values):
    return dict(n=len(values), minimum=min(values), median=median(values), maximum=max(values))


def band(change):
    for upper, label in ((5, "normal_variation"), (10, "review"), (20, "investigation_and_justification")):
        if abs(change) < upper or (upper == 20 and abs(change) == 20):
            return label
    return "resolution_or_explicit_approval"


def summarize_pairs(pairs):
    summary = {}
    for milestone in TARGETS:
        values = [(row["baseline"].get(milestone), row["candidate"].get(milestone)) for row in pairs]
        values = [(left, right) for left, right in values if left is not None and right is not None]
        if not values:
            continue
        baseline, candidate = zip(*values)
        delta = stats([b - a for a, b in values])
        relative = [100 * (b / a - 1) for a, b in values if a > 0]
        change = 100 * (median(candidate) / median(baseline) - 1) if median(baseline) > 0 else None
        target = TARGETS[milestone]
        misses = {arm: stats([max(0., value - target) for value in values])
                  for arm, values in (("baseline", baseline), ("candidate", candidate))} if target is not None else None
        summary[milestone] = dict(baseline_s=stats(baseline), candidate_s=stats(candidate),
                                  target_s=target, absolute_miss_s=misses, seconds_change=delta,
                                  paired_percent_change=stats(relative) if relative else None,
                                  percent_change_of_medians=change, band=band(change) if change is not None else None)
    return summary


def direct_approval(path, expected_sha256, manifest_hash):
    if path is None or expected_sha256 is None:
        return None, "awaiting_reviewed_direct_handoff"
    try:
        raw = path.read_bytes()
        require(hash_bytes(raw) == expected_sha256, "Approval differs from independently supplied digest")
        document = json.loads(raw)
        require(document["schema"] == "fw-m9-direct-timing-approval-v1" and document["decision"] == "approved"
                and document["handoff"] in {"DIRECT", "CANDIDATE"}
                and document["manifest_sha256"] == manifest_hash
                and re.fullmatch(r"[0-9a-f]{40}", document["handoff_commit"])
                and re.fullmatch(r"[0-9a-f]{40}", document["service_revision"])
                and re.fullmatch(r"[0-9a-f]{64}", document["service_package_sha256"]),
                "Approval does not bind this campaign to an immutable service handoff")
    except (OSError, TypeError, KeyError, ValueError) as error:
        return None, f"invalid_direct_handoff_approval: {error}"
    return dict(sha256=expected_sha256, document=document), None


def campaign(manifest_path, approval_path=None, approval_sha256=None):
    data = manifest_path.read_bytes()
    manifest = json.loads(data)
    require(manifest["schema"] == "fw-m9-client-campaign-v1", "Unexpected campaign schema")
    root = manifest_path.resolve().parent
    manifest_hash = hash_bytes(data)
    approval, eligibility_error = direct_approval(approval_path, approval_sha256, manifest_hash)
    schedule = manifest["attempts"]
    labels = [item["id"] for item in schedule]
    require(schedule and len(labels) == len(set(labels)) and set(manifest["arms"]) == {"baseline", "candidate"},
            "Invalid attempt labels or experimental arms")
    before = None
    attempt_summaries, indexed, blocks = [], {}, {}
    for step in schedule:
        label = step["id"]
        start = step["started_utc_ns"]
        require(type(start) is int and (before is None or start > before), "Campaign attempts are not in recorded start order")
        before = start
        block = (step["workload"], step["round"])
        blocks.setdefault(block, []).append(label)
        artifacts = step["artifacts"]
        try:
            capture = decode(open_bound(root, artifacts["capture"]))
            docs = {name: json.loads(open_bound(root, entry)) for name, entry in artifacts.items() if name != "capture"}
            preview = docs["preview"]
            arm = manifest["arms"][step["arm"]]
            require(preview["configuration"]["fingerprint"] == arm["configuration_fingerprint"]
                    and preview["revision"] == manifest["workloads"][step["workload"]]["revision"]
                    and docs["request"]["arguments"]["design_folder"] == manifest["workloads"][step["workload"]]["design_folder"],
                    "Attempt configuration or revision differs from campaign")
            report = attempt_report(capture, docs["request"], preview, docs.get("result"))
            indexed[label] = docs
        except (KeyError, TypeError, ValueError, IndexError, OSError) as error:
            report = {"status": "invalid_capture", "exclusion_reasons": ["failed_capture_validation"], "error": str(error)}
        if step.get("exclusion_reason"):
            report["exclusion_reasons"].append(step["exclusion_reason"])
        attempt_summaries.append(dict(**step, audit=report))
    by_label = {item["id"]: item for item in attempt_summaries}
    for left, right in zip(attempt_summaries, attempt_summaries[1:]):
        a, b = left["audit"], right["audit"]
        if (a.get("client_clock_id") and a["client_clock_id"] == b.get("client_clock_id")
                and a["last_receipt_ns"] > b["submission_ns"]):
            b["exclusion_reasons"].append("overlaps_previous_campaign_client_attempt")
    summaries = {}
    for workload, protocol in manifest["workloads"].items():
        order = protocol["rounds"]
        require(order and order[0] == "cold" and len(set(order)) == len(order), "Predeclare cold then ordered warm rounds")
        actual_order = [group for design, group in blocks if design == workload]
        errors = [] if actual_order == order else ["observed_round_order_differs_from_protocol"]
        output = []
        for number, round_name in enumerate(order):
            identifiers = blocks.get((workload, round_name), [])
            arms = protocol["starting_arm"], {"baseline": "candidate", "candidate": "baseline"}[protocol["starting_arm"]]
            expected = arms if number % 2 == 0 else arms[::-1]
            pair = [by_label[key] for key in identifiers]
            reasons = [*errors, *(f"{run['id']}: {reason}" for run in pair for reason in run["audit"]["exclusion_reasons"])]
            entry = dict(round=round_name, attempts=identifiers, exclusion_reasons=reasons)
            if tuple(run["arm"] for run in pair) != expected:
                reasons.append("missing_or_nonalternating_scheduled_pair")
                output.append(entry)
                continue
            baseline, candidate = sorted(pair, key=lambda item: item["arm"])
            if not reasons:
                first, second = (run["audit"] for run in pair)
                if (not first["client_clock_id"] or first["client_clock_id"] != second["client_clock_id"]
                        or first["last_receipt_ns"] > second["submission_ns"]):
                    reasons.append("pair_shares_no_verified_sequential_client_clock")
                a, b = (indexed[run["id"]]["result"] for run in (baseline, candidate))
                same_work = (a["work"]["actual"] == b["work"]["actual"]
                             and [logical_case(c) for c in a["cases"]] == [logical_case(c) for c in b["cases"]])
                same_coverage = (a["coverage"] == b["coverage"] and a["gaps"] == b["gaps"]
                                 and [(c["case_id"], c["support"]) for c in a["cases"]]
                                 == [(c["case_id"], c["support"]) for c in b["cases"]])
                if not same_work or not same_coverage:
                    reasons.append("changed_work_or_coverage")
                milestones = protocol.get("required_milestones", list(TARGETS))
                require(set(milestones) <= TARGETS.keys() and {"geometry", "aerodynamic", "complete_cg", "committed_receipt"} <= set(milestones),
                        "Campaign required milestones omit routine core observations")
                for observation in milestones:
                    if any(run["audit"]["observations_s"].get(observation) is None for run in pair):
                        reasons.append(f"missing_required_client_observation: {observation}")
                attestation = protocol.get("pair_parity", {}).get(round_name)
                if attestation is None:
                    reasons.append("missing_independent_parity_record")
                else:
                    try:
                        parity = json.loads(open_bound(root, attestation))
                        require(parity.get("decision") == "passed" and parity.get("synthetic") is False
                                and parity.get("result_sha256") == [object_sha(a), object_sha(b)],
                                "Independent parity record is unbound or unsuccessful")
                    except (ValueError, TypeError, KeyError, OSError) as error:
                        reasons.append(f"invalid_parity_record: {error}")
            if eligibility_error:
                reasons.append(eligibility_error)
            if not reasons:
                entry.update(baseline=baseline["audit"]["observations_s"], candidate=candidate["audit"]["observations_s"])
            output.append(entry)
        valid_warm = [row for row in output[1:] if not row["exclusion_reasons"]]
        summaries[workload] = dict(pairs=output, usable_warm_pairs=len(valid_warm),
                                   timing_sample_complete=not output[0]["exclusion_reasons"] and len(valid_warm) >= 3,
                                   warm=summarize_pairs(valid_warm))
    return dict(manifest_sha256=manifest_hash, direct_approval=approval, timing_eligibility_error=eligibility_error,
                attempts=attempt_summaries, workloads=summaries)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--example", action="store_true")
    modes.add_argument("--campaign", type=Path)
    parser.add_argument("--approval", type=Path, help="Externally reviewed DIRECT or CANDIDATE campaign binding")
    parser.add_argument("--approval-sha256", help="Approval digest acquired from the reviewer or immutable handoff")
    args = parser.parse_args()
    result = example() if args.example else campaign(args.campaign, args.approval, args.approval_sha256)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
