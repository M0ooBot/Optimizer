"""Independent audit of stock-direct M7 preview, dispatch and receipt linkage."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import re
from shutil import which
from subprocess import PIPE, run


REVISION = "f8bf5a88701dc2564e90684ebcd1bf7e626f5edd"
ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = "docs/studies/fw-integration/m7/contract"
ENGINE = "fw-successor-routine-v1"
CONFIGURATION = "stock-direct-v1"
COUNTERS = (
    "logical_cases_planned", "logical_cases_dispatched", "logical_cases_accounted",
    "native_processes_started", "native_processes_reaped", "native_operating_points_attempted",
    "native_operating_points_completed", "native_retries_started", "native_reuses", "estimates_published",
)
GAPS = {"missing", "excluded", "unresolved"}
SUPPORT = GAPS | {"direct", "estimated", "marginal"}
TERMINALS = {"committed", "not_started", "cancelled", "failed"}
MILESTONES = {"geometry", "aerodynamic", "launch", "low_speed", "provisional_cg", "complete_cg"}
BINDINGS = ("case_id", "category", "operation", "condition", "depends_on")
NATIVE_METHODS = {"off": "AVL", "powered": "AVL", "vsm": "VSM", "flow5": "flow5"}


class ContractError(ValueError):
    """A public exchange violates a versioned M7 invariant."""


def check(condition, message):
    if not condition:
        raise ContractError(message)


def name(value, label):
    check(type(value) is str and bool(value), f"missing or invalid {label}")
    return value


def fingerprint(value, label):
    check(type(value) is str and re.fullmatch("[0-9a-f]{64}", value), f"invalid {label}")
    return value


def read_example():
    """Read the frozen public objects without checking out files or importing M7."""
    def blob(filename):
        spec = f"{REVISION}:{EXAMPLE}/{filename}"
        for git in filter(None, (which("git"), which("git.exe"))):
            result = run([git, "cat-file", "blob", spec], cwd=ROOT, stdout=PIPE, stderr=PIPE, check=False)
            if result.returncode == 0:
                return result.stdout
        raise FileNotFoundError(f"pinned public contract Git object {spec} is unavailable")

    request, preview, result = (json.loads(blob(x)) for x in ("request.json", "preview.json", "response.json"))
    events = [json.loads(line) for line in blob("events.jsonl").splitlines()]
    return request, preview, events, result


def _rows(rows, source):
    check(type(rows) is list, f"invalid {source} cases")
    by_id = {}
    for row in rows:
        case_id = name(row.get("case_id"), f"{source} case ID")
        check(case_id not in by_id, f"duplicate {source} case {case_id}")
        check(all(key in row for key in BINDINGS) and type(row["condition"]) is dict,
              f"incomplete {source} binding for {case_id}")
        dependencies = row["depends_on"]
        check(type(dependencies) is list and len(dependencies) == len(set(dependencies))
              and set(dependencies) <= by_id.keys(), f"invalid {source} dependency order for {case_id}")
        by_id[case_id] = row
    return by_id


def _gap_map(rows, source):
    by_id = {}
    for row in rows:
        case_id = name(row.get("case_id"), f"{source} gap case")
        check(case_id not in by_id, f"duplicate {source} gap for {case_id}")
        by_id[case_id] = name(row.get("reason_code"), f"{source} gap reason")
    return by_id


def _trace(preview, planned, events, native_point_counts):
    counters = dict.fromkeys(COUNTERS, 0)
    dispatched, accounted, attempts, finished, aliases, retries = set(), {}, {}, {}, {}, set()
    observations, retracted, replacements = {}, set(), {}
    point_witnesses = set()
    bounds = preview["work_bounds"]
    ready, last, terminal = False, 0, None
    for sequence, event in enumerate(events, start=1):
        tag = event.get("event")
        check(event.get("schema") == "fw-routine-event-v1" and type(event.get("sequence")) is int
              and event["sequence"] == sequence, "invalid trace envelope or sequence")
        elapsed = event.get("elapsed_s")
        check(type(elapsed) in (int, float) and isfinite(elapsed) and elapsed >= last, "nonmonotonic trace elapsed time")
        last = elapsed
        check(terminal is None, "event follows terminal event")
        check((sequence == 1) == (tag == "submitted"), "trace must begin with exactly one submission")
        if tag == "submitted":
            check(event.get("engine") == ENGINE and event.get("configuration") == CONFIGURATION, "wrong trace method")
        elif tag == "plan_ready":
            check(not ready and event.get("plan_fingerprint") == preview["plan_fingerprint"],
                  "duplicate or inconsistent trace plan fingerprint")
            ready = True
            counters["logical_cases_planned"] = len(planned)
        elif tag in TERMINALS:
            terminal = event
            check(attempts.keys() == finished.keys(), "terminal event with unreaped native attempts")
            if tag != "committed":
                check("run_id" not in event and "result" not in event, "uncommitted event refers to a result")
                name(event.get("reason_code"), "terminal reason")
                if tag == "not_started":
                    check(not dispatched and not attempts and not aliases, "not-started trace dispatched work")
            else:
                check(ready, "commit precedes plan")
        else:
            check(ready, "case work or observation precedes plan")
            if tag in {"case_dispatched", "native_started", "native_reused", "case_accounted"}:
                case_id = name(event.get("case_id"), "event case ID")
                check(case_id in planned and case_id not in accounted, f"unknown or already accounted case {case_id}")
                case = planned[case_id]
                if tag != "case_accounted":
                    check(case.get("support") not in GAPS, f"declared omission dispatched work for {case_id}")
            if tag == "case_dispatched":
                check(case_id not in dispatched, f"duplicate logical dispatch for {case_id}")
                check(set(case["depends_on"]) <= accounted.keys(), f"dispatched case has unfinished dependencies: {case_id}")
                dispatched.add(case_id)
                counters["logical_cases_dispatched"] += 1
            elif tag == "native_started":
                check(case_id in dispatched and case_id not in aliases, f"native attempt without an eligible direct dispatch for {case_id}")
                attempt = name(event.get("attempt_id"), "attempt ID")
                work = name(event.get("work_id"), "work ID")
                method = name(event.get("method"), "native method")
                expected_method = NATIVE_METHODS.get(case["operation"]) if case["category"] != "static" else None
                check(method == expected_method, f"unbound stock-direct native method for {case_id}")
                check(attempt not in attempts, f"duplicate native attempt {attempt}")
                retry = event.get("retry_of")
                if retry is not None:
                    check(retry in finished and finished[retry] == "retryable_failure" and retry not in retries,
                          f"retry must follow one reaped retryable failure: {attempt}")
                    check(attempts[retry] == (case_id, work, method), f"retry uses different work: {attempt}")
                    retries.add(retry)
                    counters["native_retries_started"] += 1
                else:
                    check(all(work != binding[1] for binding in attempts.values()), f"duplicate fresh work ID {work}")
                attempts[attempt] = (case_id, work, method)
                counters["native_processes_started"] += 1
                if method == "AVL":
                    counters["native_operating_points_attempted"] += 1
                else:
                    counts = native_point_counts.get(attempt)
                    check(type(counts) is tuple and len(counts) == 2 and all(type(n) is int for n in counts)
                          and 0 <= counts[1] <= counts[0], f"missing independent native point counts for {attempt}")
                    point_witnesses.add(attempt)
                    counters["native_operating_points_attempted"] += counts[0]
            elif tag == "native_finished":
                attempt = name(event.get("attempt_id"), "finished attempt ID")
                check(attempt in attempts and attempt not in finished, f"unknown or duplicate native finish {attempt}")
                check(attempts[attempt][1:] == (event.get("work_id"), event.get("method")),
                      f"finish work or method changed for {attempt}")
                status = name(event.get("status"), "native finish status")
                finished[attempt] = status
                counters["native_processes_reaped"] += 1
                method = attempts[attempt][2]
                completed = int(status == "returned") if method == "AVL" else native_point_counts[attempt][1]
                check(status != "returned" or completed > 0, f"returned native work has no completed point: {attempt}")
                counters["native_operating_points_completed"] += completed
            elif tag == "native_reused":
                source = name(event.get("source_id"), "native reuse source")
                check(source in attempts and case_id not in aliases and all(case_id != binding[0] for binding in attempts.values()),
                      f"unknown source or repeated native alias for {case_id}")
                source_case, work, _ = attempts[source]
                check(source_case != case_id and work == event.get("work_id"), f"native alias work mismatch for {case_id}")
                check(finished.get(source, "pending") in {"pending", "returned"},
                      f"native alias attached to failed work for {case_id}")
                check(all(case[field] == planned[source_case][field] for field in ("operation", "condition")),
                      f"native alias changes case physics for {case_id}")
                aliases[case_id] = source
                counters["native_reuses"] += 1
            elif tag == "case_accounted":
                support = event.get("support")
                check(support in SUPPORT, f"invalid case support for {case_id}")
                sources = event.get("source_ids", [])
                check(type(sources) is list and len(sources) == len(set(sources)), f"invalid case sources for {case_id}")
                if case.get("support") in GAPS:
                    check(support == case["support"] and event.get("reason_code") == case.get("reason_code")
                          and not sources, f"declared omission changed for {case_id}")
                if support in GAPS:
                    name(event.get("reason_code"), "case gap reason")
                else:
                    check(case_id in dispatched or case_id in aliases, f"accounted supported case never dispatched: {case_id}")
                    check(set(case["depends_on"]) <= accounted.keys(), f"supported case has unfinished dependencies: {case_id}")
                own_attempts = {attempt for attempt, binding in attempts.items() if binding[0] == case_id}
                check(own_attempts <= finished.keys(), f"case accounted before native cleanup: {case_id}")
                if case_id in aliases:
                    check(sources == [aliases[case_id]] and finished.get(sources[0]) == "returned",
                          f"alias did not resolve to returned source: {case_id}")
                else:
                    check(set(sources) <= own_attempts, f"case claims a foreign native source: {case_id}")
                    needs_native = case["operation"] in {"off", "powered", "vsm", "flow5"} and case["category"] != "static"
                    if support not in GAPS and (needs_native or own_attempts):
                        check(sources and all(finished[source] == "returned" for source in sources),
                              f"supported case lacks returned native evidence: {case_id}")
                accounted[case_id] = event
                counters["logical_cases_accounted"] += 1
                counters["estimates_published"] += support == "estimated"
            elif tag == "observation":
                observation = name(event.get("observation_id"), "observation ID")
                sources = event.get("source_ids")
                check(observation not in observations and event.get("milestone") in MILESTONES
                      and type(event.get("provisional")) is bool and type(sources) is list and sources
                      and len(sources) == len(set(sources)) and set(sources) <= accounted.keys(),
                      f"invalid observation or sources for {observation}")
                if event["milestone"] == "complete_cg":
                    cg = {key for key, case in planned.items() if case["category"] == "cg"}
                    check(not event["provisional"] and cg and cg <= accounted.keys(), "complete CG before grid accounting")
                if event["milestone"] == "provisional_cg":
                    check(event["provisional"], "provisional CG observation lacks provisional flag")
                observations[observation] = event
            elif tag == "retraction":
                observation = name(event.get("observation_id"), "retracted observation ID")
                check(observation in observations and observation not in retracted,
                      f"unknown or repeated observation retraction {observation}")
                name(event.get("reason"), "retraction reason")
                retracted.add(observation)
                if event.get("replacement_id") is not None:
                    replacement = name(event["replacement_id"], "replacement observation ID")
                    check(replacement != observation, "observation cannot replace itself")
                    replacements[replacement] = observation
            else:
                raise ContractError(f"unknown event {tag}")
        reported = event.get("counters")
        check(type(reported) is dict and all(type(n) is int for n in reported.values()) and reported == counters,
              f"event {sequence} counters disagree with independently counted work")
        for limit in ("native_processes_started", "native_retries_started"):
            if limit in bounds:
                check(counters[limit] <= bounds[limit], f"trace exceeded {limit} work bound")
        if "max_native_operating_points" in bounds:
            limit = bounds["max_native_operating_points"]
            check(type(limit) is int and counters["native_operating_points_attempted"] <= limit,
                  "trace exceeded native operating-point work bound")
        workers = preview.get("resources", {}).get("workers")
        if workers is not None:
            check(len(attempts) - len(finished) <= workers, "trace exceeded planned worker capacity")
    check(terminal is not None, "trace has no terminal event")
    check(point_witnesses == native_point_counts.keys(), "unbound native operating-point witness")
    check(replacements.keys() <= observations.keys(), "missing replacement observation")
    return terminal, counters, accounted


def audit_exchange(preview, events, result, *, native_point_counts=None):
    """Audit the committed or uncommitted public stock-direct exchange."""
    check(preview.get("schema") == "fw-routine-preview-v1" and preview.get("engine") == ENGINE
          and preview.get("configuration", {}).get("id") == CONFIGURATION, "unexpected preview identity")
    fingerprint(preview.get("plan_fingerprint"), "plan fingerprint")
    fingerprint(preview["configuration"].get("fingerprint"), "configuration fingerprint")
    planned = _rows(preview.get("cases"), "preview")
    check(preview["work_bounds"].get("logical_cases") == len(planned), "preview logical work count mismatch")
    preview_gaps = _gap_map(preview.get("gaps"), "preview")
    check(preview_gaps == {key: row.get("reason_code") for key, row in planned.items() if row.get("support") in GAPS},
          "preview omitted case ledger is inconsistent")
    terminal, counters, accounted = _trace(preview, planned, events, native_point_counts or {})
    if terminal["event"] != "committed":
        check(result is None, "uncommitted terminal event has a saved receipt")
        return {"terminal": terminal["event"], "counters": counters, "case_support": {}}

    check(type(result) is dict and result.get("schema") == "fw-routine-result-v1", "committed trace lacks a receipt")
    for field in ("engine", "revision", "configuration", "plan_fingerprint"):
        check(result.get(field) == preview[field], f"receipt/preview {field} mismatch")
    for field in ("run_id", "status", "result"):
        check(name(result.get(field), f"receipt {field}") == terminal.get(field), f"receipt/commit {field} mismatch")
    rows = _rows(result.get("cases"), "receipt")
    check(list(rows) == list(planned), "receipt reordered, omitted or added planned cases")
    check(result["status"] in {"completed", "partial"}, "invalid committed receipt status")
    check(result["status"] != "completed" or accounted.keys() == planned.keys(),
          "completed receipt has unaccounted cases")
    for key, row in rows.items():
        check(all(row[field] == planned[key][field] for field in BINDINGS), f"receipt changed case binding for {key}")
        if key in accounted:
            event = accounted[key]
            for field in ("support", "reason_code", "source_ids"):
                check(row.get(field) == event.get(field), f"receipt disagrees with accounted case {key} field {field}")
        else:
            check(row.get("support") in GAPS and bool(row.get("reason_code")), f"partial receipt omitted cutoff for {key}")
    result_gaps = _gap_map(result.get("gaps"), "receipt")
    check(result_gaps == {key: row.get("reason_code") for key, row in rows.items() if row.get("support") in GAPS},
          "receipt omission ledger is inconsistent")
    check(result.get("evidence", {}).get("result") == result["result"], "receipt evidence points to a different result")
    work = result.get("work", {})
    check(work.get("bounds") == preview["work_bounds"], "receipt changed planned work bounds")
    check(work.get("actual") == counters, "receipt work ledger disagrees with trace")
    return {"terminal": terminal["event"], "counters": counters,
            "case_support": dict(Counter(row["support"] for row in rows.values()))}


def audit_public_exchange(request, preview, events, result):
    """Audit using the published example's canonical plan fingerprint preimage."""
    arguments = request["arguments"]
    check(arguments["candidate_revision"] == preview["revision"] and arguments["engine"] == ENGINE
          and arguments["configuration"] == CONFIGURATION, "example request/preview mismatch")
    identity = {key: preview[key] for key in (
        "revision", "configuration", "resources", "cases", "work_bounds", "coverage", "gaps",
    )}
    identity["mission_declaration"] = arguments["mission_declaration"]
    encoded = json.dumps(identity, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    check(sha256(encoded).hexdigest() == preview["plan_fingerprint"], "example plan fingerprint does not reproduce")
    return audit_exchange(preview, events, result)


def audit_public_example():
    return audit_public_exchange(*read_example())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    print(json.dumps(audit_public_example(), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
