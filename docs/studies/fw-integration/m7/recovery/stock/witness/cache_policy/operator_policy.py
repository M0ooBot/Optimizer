"""Source-only model. Verify independently retained originals without performing actions."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import PurePosixPath
import re


NS = 10**9
GATES = ("initial", "pre_dispatch", "post_wait", "closure")
ROLES = ("sample", "holder", "compiler", "observer")
LIMITS = {"dispatch": 15 * NS, "wait": 30 * NS, "close": 50 * NS, "release": 60 * NS}
RESERVES = {"wait": 15 * NS, "close": 35 * NS, "release": 45 * NS}
INITIAL = {"initial_plan", "profile", "events_initial", "initial"}
READY = INITIAL | {"plan", "authority_ready", "holder", "holder_marker", "events_ready", "pre_dispatch"}
CLOSED = READY | {"authority_closed", "events_closed", "go", "dispatch", "compiler_wait", "compiler_tool",
                  "stdout", "stderr", "post_wait", "physical_close", "elf", "elf_report", "closure",
                  "holder_release", "holder_tool", "release_check", "observer_tool", "observer_return"}


class OperatorHold(ValueError):
    """A required original record, identity or clock could not be verified."""


def require(ok, message):
    if not ok:
        raise OperatorHold(message)


def keys(value, names):
    require(type(value) is dict and set(value) == set(names.split()), "unexpected exact record fields")


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, "duplicate raw JSON field")
        obj[key] = value
    return obj


def decode(raw):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                          parse_constant=lambda _: require(False, "nonfinite raw JSON"))
    except (ValueError, UnicodeError) as exc:
        raise OperatorHold("invalid original raw JSON") from exc


def hex64(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def positive(value):
    return type(value) is int and value > 0


def clock(row):
    keys(row, "utc_ns monotonic_before_ns monotonic_after_ns")
    require(all(positive(v) for v in row.values())
            and row["monotonic_before_ns"] <= row["monotonic_after_ns"], "invalid paired clock")
    return row["utc_ns"], row["monotonic_before_ns"], row["monotonic_after_ns"]


def ordered(*points):
    require(all(a[0] <= b[0] and a[2] <= b[1] for a, b in zip(points, points[1:])),
            "original UTC/monotonic phase order differs")


def timing(before, after):
    interval = clock(before), clock(after)
    ordered(*interval)
    return interval


def actor(row):
    keys(row, "pid start_ticks")
    require(positive(row["pid"]) and row["pid"] > 1 and positive(row["start_ticks"]),
            "invalid original process generation")
    return row["pid"], row["start_ticks"]


def posix(value):
    return isinstance(value, str) and value.startswith("/") and not value.startswith("//") and (
        str(PurePosixPath(value)) == value and ".." not in PurePosixPath(value).parts
        and "\x00" not in value)


def utc_ns(text):
    match = re.fullmatch(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,9}))?(?:Z|\+00:00)", text)
    require(match is not None, "original holder UTC text differs")
    delta = datetime.fromisoformat(match[1]).replace(tzinfo=timezone.utc) - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (delta.days * 86400 + delta.seconds) * NS + int((match[2] or "").ljust(9, "0") or "0")


def original_bundle(records, pins, expected):
    require(set(records) == set(pins) == expected, "missing, extra or unpinned original bytes")
    decoded = {}
    for key, raw in records.items():
        limit = 65_536 if key in {"stdout", "stderr"} else 2 * 1024**2
        require(type(raw) is bytes and len(raw) <= limit and hex64(pins[key]) and sha(raw) == pins[key],
                f"independent raw digest or bound differs: {key}")
        if key not in {"stdout", "stderr"}:
            decoded[key] = decode(raw)
    return decoded


def command_shape(command):
    keys(command, "argv cwd environment source_sha256")
    require(type(command["argv"]) is list and command["argv"] and posix(command["argv"][0])
            and all(isinstance(x, str) and x and "\x00" not in x for x in command["argv"])
            and posix(command["cwd"]) and type(command["environment"]) is dict
            and all(isinstance(x, str) and "\x00" not in x for x in command["environment"].values())
            and hex64(command["source_sha256"]), "invalid exact selected command")


def approved_plan(plan, pins, profile):
    keys(plan, "schema attempt_id boot_id scope_sha256 profile_sha256 search_reference_sha256 "
         "authority_state_sha256 dispatch_decision_sha256 initial_plan_sha256 holder_path holder_owner physical_scope commands cutoffs elf_expected")
    require(plan["schema"] == "fw-m7-cache-operator-plan-v1"
            and isinstance(plan["attempt_id"], str) and re.fullmatch(r"[a-z0-9-]{1,64}", plan["attempt_id"])
            and isinstance(plan["boot_id"], str) and re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", plan["boot_id"])
            and all(hex64(plan[k]) for k in ("scope_sha256", "search_reference_sha256", "authority_state_sha256", "dispatch_decision_sha256"))
            and plan["profile_sha256"] == pins["profile"] and plan["initial_plan_sha256"] == pins["initial_plan"]
            and posix(plan["holder_path"]) and posix(plan["physical_scope"])
            and isinstance(plan["holder_owner"], str) and plan["holder_owner"], "independent operator plan differs")
    keys(plan["commands"], " ".join(ROLES))
    for command in plan["commands"].values():
        command_shape(command)
    expected = plan["elf_expected"]
    keys(expected, "architecture interpreter needed artifact_path")
    require(expected["architecture"] == "x86_64" and posix(expected["interpreter"]) and posix(expected["artifact_path"])
            and type(expected["needed"]) is list and all(isinstance(x, str) and x for x in expected["needed"])
            and len(expected["needed"]) == len(set(expected["needed"])), "independent static ELF expectations differ")
    keys(plan["cutoffs"], "dispatch wait close release")
    compiler, search = plan["commands"]["compiler"], profile["search"]
    driver = search["programs"]["driver"]["path"]
    require(posix(driver) and compiler["argv"].count(driver) == 1
            and compiler["cwd"] == search["working_directory"]
            and canonical(compiler["environment"]) == canonical(search["environment"])
            and expected["interpreter"] == search["interpreter"]
            and set(expected["needed"]) <= search["dependencies"].keys(),
            "exact native compiler driver, effective environment or static ELF scope differs from approved search")
    times = [plan["cutoffs"][name] for name in LIMITS]
    require(all(positive(x) for x in times) and all(x < y for x, y in zip(times, times[1:])),
            "approved absolute cutoffs differ")
    require(profile["boot_id"] == plan["boot_id"] and profile["source_sha256"] == plan["commands"]["sample"]["source_sha256"],
            "approved profile source or boot differs")


def envelope(row, plan, name, role, extra, *, initial=False):
    keys(row, "schema phase attempt_id boot_id scope_sha256 command actor " + extra)
    require(row["schema"] == "fw-m7-cache-operator-origin-v1" and row["phase"] == name
            and row["attempt_id"] == (None if initial else plan["attempt_id"])
            and row["boot_id"] == plan["boot_id"] and row["scope_sha256"] == plan["scope_sha256"]
            and canonical(row["command"]) == canonical(plan["commands"][role]), "raw role, command or scope differs")
    return actor(row["actor"])


def authenticate_gates(plan, docs, pins, *, phase):
    """Tie each normalized event to the exact original record without a recursive hash."""
    name, count = {"initial": ("events_initial", 1), "ready": ("events_ready", 2), "closed": ("events_closed", 4)}[phase]
    events, gates = docs[name], GATES[:count]
    require(type(events) is list and len(events) == len(gates), "unexpected original gate sequence")
    brackets = {}
    for name, event in zip(gates, events):
        raw = docs[name]
        envelope(raw, plan, name, "sample", "holder_sha256 event", initial=name == "initial")
        require(type(event) is dict and event["gate"] == name and event["boot_id"] == plan["boot_id"]
                and event["source_sha256"] == plan["commands"]["sample"]["source_sha256"] and event["evidence_sha256"] == pins[name]
                and digest_scope(event) == plan["scope_sha256"]
                and canonical(raw["event"]) == canonical({k: v for k, v in event.items() if k != "evidence_sha256"})
                and raw["holder_sha256"] == (None if name == "initial" else pins["holder"]),
                "gate does not join its independently pinned original, source, scope and holder")
        brackets[name] = timing(event["before"], event["after"])
    ordered(*(point for pair in brackets.values() for point in pair))
    return events, brackets


def initial_context(docs, pins):
    initial = docs["initial_plan"]
    profile = docs["profile"]
    keys(initial, "schema boot_id scope_sha256 profile_sha256 command")
    command_shape(initial["command"])
    require(initial["schema"] == "fw-m7-cache-operator-initial-plan-v1"
            and initial["boot_id"] == profile["boot_id"] and initial["scope_sha256"] == digest_scope(profile)
            and initial["profile_sha256"] == pins["profile"]
            and initial["command"]["source_sha256"] == profile["source_sha256"], "independent off-lock initial plan differs")
    plan = {**initial, "commands": {"sample": initial["command"]}}
    events, bracket = authenticate_gates(plan, docs, pins, phase="initial")
    low, high = bracket["initial"]
    schedule = profile["schedule"]
    require(positive(schedule["not_before_utc_ns"]) and positive(schedule["gates"]["initial"])
            and schedule["not_before_utc_ns"] <= low[0] <= high[0] < schedule["gates"]["initial"],
            "off-lock initial original did not fall within its approved absolute window")
    return initial, events


def _check_initial(records, pins):
    docs = original_bundle(records, pins, INITIAL)
    initial_context(docs, pins)
    return {"status": "authenticated_off_lock_initial", "initial_event_sha256": pins["events_initial"],
            "initial_origin_sha256": pins["initial"]}


def digest_scope(event):
    members = {key: event[key] for key in ("boot_id", "namespaces", "mounts")}
    return sha(canonical(members)[:-1])


def admitted_proof(proof, plan, events, pins, *, closed):
    status = "verified_through_closure" if closed else "verified_pre_dispatch"
    event_pin = pins["events_closed" if closed else "events_ready"]
    require(proof["status"] == status and all(proof[key] == plan[key] for key in
            ("boot_id", "scope_sha256", "profile_sha256", "search_reference_sha256", "authority_state_sha256"))
            and proof["events_sha256"] == event_pin
            and proof["initial_event_sha256"] == sha(canonical(events[:1]))
            and all(hex64(proof[key]) for key in
                    ("first_observation_sha256", "manifest_sha256", "observation_sha256", "approval_sha256", "decision_sha256")),
            "independent first observation, original gate or authority proof differs")
    return clock(proof["approval_clock"])


def edge(plan, start, phase):
    elapsed = min(LIMITS[phase], plan["cutoffs"][phase] - start[0])
    return start[0] + elapsed, start[1] + elapsed


def in_time(point, plan, start, phase):
    utc, mono = edge(plan, start, phase)
    require(start[0] <= point[0] < utc and start[1] <= point[1] <= point[2] < mono,
            f"actual {phase} evidence is outside the intersected deadline")


def runway(point, plan, start):
    in_time(point, plan, start, "dispatch")
    for phase, reserve in RESERVES.items():
        utc, mono = edge(plan, start, phase)
        require(point[0] + reserve <= utc and point[2] + reserve <= mono,
                f"insufficient actual runway through {phase}")


def ready_context(docs, pins):
    plan = docs["plan"]
    approved_plan(plan, pins, docs["profile"])
    initial, original_events = initial_context(docs, pins)
    require(initial["scope_sha256"] == plan["scope_sha256"] and initial["boot_id"] == plan["boot_id"]
            and canonical(initial["command"]) == canonical(plan["commands"]["sample"]), "operator initial role changed")
    events, brackets = authenticate_gates(plan, docs, pins, phase="ready")
    require(canonical(events[:1]) == canonical(original_events), "ready gate substituted the off-lock initial event")
    approved_at = admitted_proof(docs["authority_ready"], plan, events, pins, closed=False)
    holder = docs["holder"]
    original = envelope(holder, plan, "acquired", "holder", "start host_before marker_sha256")
    marker = docs["holder_marker"]
    keys(marker, "host owner pid start_utc")
    start = clock(holder["start"])
    require(holder["marker_sha256"] == pins["holder_marker"] and type(marker["pid"]) is int
            and marker["pid"] == original[0] and marker["owner"] == plan["holder_owner"]
            and isinstance(marker["host"], str) and marker["host"] and start[0] == utc_ns(marker["start_utc"]),
            "live original holder or marker differs")
    ordered(brackets["initial"][1], approved_at, start, *brackets["pre_dispatch"])
    require(approved_at[0] < start[0] and approved_at[2] < start[1], "approval must precede actual acquisition")
    runway(brackets["pre_dispatch"][1], plan, start)
    ready = {"status": "eligible_for_separate_dispatch", "plan_sha256": pins["plan"], "holder_sha256": pins["holder"],
             "pre_dispatch_sha256": pins["pre_dispatch"], "authority_sha256": pins["authority_ready"]}
    host = clock(holder["host_before"])
    require(host[0] <= start[0], "host start bracket follows actual acquisition")
    return plan, original, start, host, brackets, ready


def _check_ready(records, pins):
    docs = original_bundle(records, pins, READY)
    return ready_context(docs, pins)[-1]


def zero(value, name):
    require(type(value) is int and value == 0, f"original {name} exit held or unresolved")


def callback(doc):
    zero(doc["exit_code"], "attached tool")
    require("session_id" not in doc and isinstance(doc["output"], str), "original attached tool has not returned")
    return doc["output"].splitlines()


def marker_frame(lines, match):
    frames = []
    for line in lines:
        if not line.startswith("{"):
            continue
        try:
            value = decode(line.encode())
        except OperatorHold:
            continue
        if isinstance(value, dict) and match(value):
            frames.append(value)
    require(len(frames) == 1, "missing or repeated original tool terminal frame")
    return frames[0]


def scans(rows, plan, begin, end, phase, tracked):
    require(type(rows) is list and len(rows) == 2, "two genuine independent absence observations required")
    last = begin
    for row in rows:
        keys(row, "before after scope_sha256 physical_scope scope_present checked_generations known_remaining lock_present marker_present holder_present")
        pair = timing(row["before"], row["after"])
        ordered(last, *pair, end)
        require(last[2] < pair[0][1] and row["scope_sha256"] == plan["scope_sha256"]
                and row["physical_scope"] == plan["physical_scope"]
                and row["scope_present"] is False and row["known_remaining"] == []
                and generations(row["checked_generations"]) == tracked
                and all(row[k] is (phase != "release") for k in ("lock_present", "marker_present", "holder_present")),
                "physical scope, generations or holder absence unresolved")
        last = pair[1]


def generations(rows):
    require(type(rows) is list and 0 < len(rows) <= 128, "invalid original generation roster")
    members = {actor(row) for row in rows}
    require(len(members) == len(rows), "repeated process generation")
    return members


def actual_go(docs, plan, pins, start, ready, bracket_end):
    go = docs["go"]
    owner = envelope(go, plan, "go", "compiler", "clock ready_sha256 decision_sha256")
    require(go["ready_sha256"] == sha(canonical(ready)) and go["decision_sha256"] == plan["dispatch_decision_sha256"],
            "original GO is for different readiness evidence or approval")
    approved_at = clock(go["clock"])
    ordered(bracket_end, approved_at)
    runway(approved_at, plan, start)
    return owner, approved_at


def _check_go(records, pins):
    docs = original_bundle(records, pins, READY | {"go"})
    plan, holder, start, _, brackets, ready = ready_context(docs, pins)
    owner, _ = actual_go(docs, plan, pins, start, ready, brackets["pre_dispatch"][1])
    require(owner != holder, "actual GO recipient is the holder")
    return {"status": "verified_original_go", "go_sha256": pins["go"], "ready_sha256": sha(canonical(ready))}


def _check_closed(records, pins):
    docs = original_bundle(records, pins, CLOSED)
    plan, original_holder, start, host_start, ready_brackets, ready = ready_context(docs, pins)
    events, brackets = authenticate_gates(plan, docs, pins, phase="closed")
    approval = admitted_proof(docs["authority_closed"], plan, events, pins, closed=True)
    _require_same_authority(docs["authority_ready"], docs["authority_closed"])
    require(brackets["initial"] == ready_brackets["initial"] and brackets["pre_dispatch"] == ready_brackets["pre_dispatch"]
            and canonical(events[:2]) == canonical(docs["events_ready"]), "original pre-dispatch prefix changed")

    launch, wait = docs["dispatch"], docs["compiler_wait"]
    owner, go_clock = actual_go(docs, plan, pins, start, ready, brackets["pre_dispatch"][1])
    child = envelope(launch, plan, "dispatch", "compiler", "before after owner go_sha256")
    require(actor(launch["owner"]) == owner and child not in {owner, original_holder}
            and owner != original_holder and launch["go_sha256"] == pins["go"], "actual dispatch or parent differs")
    dispatched = timing(launch["before"], launch["after"])
    ordered(approval, brackets["pre_dispatch"][1], go_clock, *dispatched)
    runway(dispatched[1], plan, start)

    require(envelope(wait, plan, "compiler_wait", "compiler", "before after owner dispatch_sha256 exit_code streams tracked_generations") == child
            and actor(wait["owner"]) == owner and wait["dispatch_sha256"] == pins["dispatch"], "original compiler wait generation differs")
    zero(wait["exit_code"], "compiler")
    tracked = generations(wait["tracked_generations"])
    require({child, owner} <= tracked and original_holder not in tracked, "original compiler generation roster differs")
    waited = timing(wait["before"], wait["after"])
    ordered(dispatched[1], *waited, *brackets["post_wait"])
    in_time(waited[1], plan, start, "wait")
    require(waited[1][0] - dispatched[0][0] < 15 * NS and waited[1][2] - dispatched[0][1] < 15 * NS,
            "actual compiler wait exceeded 15 seconds")
    keys(wait["streams"], "stdout stderr")
    for name, frame in wait["streams"].items():
        keys(frame, "bytes sha256 eof overflow error")
        require(type(frame["bytes"]) is int and frame["bytes"] == len(records[name]) and frame["sha256"] == pins[name]
                and frame["eof"] is True and frame["overflow"] is False and frame["error"] is None,
                "original compiler stream custody incomplete")
    require([line for line in callback(docs["compiler_tool"]) if line.startswith("W ")] == ["W " + pins["compiler_wait"]],
            "attached caller callback does not bind the original compiler wait")

    physical, elf = docs["physical_close"], docs["elf"]
    outside = envelope(physical, plan, "physical_close", "observer", "before after scans wait_sha256 tool_sha256 caller_return_clock")
    require(outside not in {child, owner, original_holder} and physical["wait_sha256"] == pins["compiler_wait"]
            and physical["tool_sha256"] == pins["compiler_tool"], "independent outside observation lacks the original waits")
    physical_clock = timing(physical["before"], physical["after"])
    caller_return = clock(physical["caller_return_clock"])
    ordered(host_start, caller_return)
    require(waited[1][0] <= caller_return[0] <= physical_clock[0][0],
            "physical closure precedes the original attached caller return")
    require(outside not in tracked, "independent observer appears in compiler roster")
    scans(physical["scans"], plan, *physical_clock, "close", tracked)
    require(envelope(elf, plan, "elf", "observer", "before after physical_sha256 report_sha256") == outside
            and elf["physical_sha256"] == pins["physical_close"] and elf["report_sha256"] == pins["elf_report"],
            "static ELF proof differs")
    report = docs["elf_report"]
    keys(report, "schema status architecture interpreter needed artifact_path artifact_sha256 dispatch_sha256 search_reference_sha256")
    require(report["schema"] == "fw-m7-cache-tested-static-elf-v1" and report["status"] == "verified_static"
            and hex64(report["artifact_sha256"]) and report["dispatch_sha256"] == pins["dispatch"]
            and report["search_reference_sha256"] == plan["search_reference_sha256"]
            and all(canonical(report[k]) == canonical(v) for k, v in plan["elf_expected"].items()),
            "raw independent ELF result differs from selected build or approved declaration")
    elf_clock = timing(elf["before"], elf["after"])
    ordered(brackets["post_wait"][1], *physical_clock, *elf_clock, *brackets["closure"])
    in_time(brackets["closure"][1], plan, start, "close")

    release, final = docs["holder_release"], docs["release_check"]
    require(envelope(release, plan, "holder_release", "holder", "before after marker_sha256 tool_sha256 exit_code") == original_holder
            and release["marker_sha256"] == pins["holder_marker"] and release["tool_sha256"] == pins["holder_tool"],
            "actual holder release generation or callback differs")
    zero(release["exit_code"], "holder")
    released = marker_frame(callback(docs["holder_tool"]), lambda row: row.get("state") == "released")
    require(released == {"state": "released", "path": plan["holder_path"]}, "original released marker differs")
    released_clock = timing(release["before"], release["after"])
    require(envelope(final, plan, "release_check", "observer", "before after scans release_sha256") == outside
            and final["release_sha256"] == pins["holder_release"], "final outside release observation differs")
    final_clock = timing(final["before"], final["after"])
    scans(final["scans"], plan, *final_clock, "release", tracked | {original_holder})
    ordered(brackets["closure"][1], *released_clock, *final_clock)
    in_time(final_clock[1], plan, start, "release")

    returned = docs["observer_return"]
    require(envelope(returned, plan, "observer_return", "observer", "tool_sha256 host_clock") == outside
            and returned["tool_sha256"] == pins["observer_tool"], "original observer identity or callback differs")
    host_end = clock(returned["host_clock"])
    ordered(host_start, caller_return, host_end)
    final_utc = edge(plan, start, "release")[0]
    require(final_clock[1][0] <= host_end[0] < final_utc
            and host_end[2] - host_start[1] < final_utc - host_start[0],
            "original observer return is outside independently anchored host UTC or monotonic deadline")
    observed = marker_frame(callback(docs["observer_tool"]), lambda row: row.get("event") == "observer_release")
    require(observed.get("status") == "verified" and observed.get("sha256") == pins["release_check"],
            "observer callback does not bind the original release proof")
    return {"status": "verified_sampled_through_release", "plan_sha256": pins["plan"], "observer_return_sha256": pins["observer_return"]}


def _require_same_authority(ready, closed):
    for name in ("boot_id", "first_observation_sha256", "approval_sha256", "initial_event_sha256",
                 "manifest_sha256", "observation_sha256", "profile_sha256", "decision_sha256",
                 "authority_state_sha256", "search_reference_sha256", "approval_clock"):
        require(canonical(ready[name]) == canonical(closed[name]), "first approval or raw authority changed during attempt")


def _check(function, records, trusted_sha256):
    try:
        return function(records, trusted_sha256)
    except OperatorHold:
        raise
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise OperatorHold("malformed controller evidence") from exc


def check_initial(records, *, trusted_sha256):
    """Authenticate the off-lock original before first proposal and independent approval."""
    return _check(_check_initial, records, trusted_sha256)


def check_ready(records, *, trusted_sha256):
    """Report eligibility for a separate operator decision. This function cannot dispatch."""
    return _check(_check_ready, records, trusted_sha256)


def check_go(records, *, trusted_sha256):
    """Verify the original approved GO and remaining runway immediately before dispatch."""
    return _check(_check_go, records, trusted_sha256)


def check_closed(records, *, trusted_sha256):
    """Verify sampled outcomes through original holder and independent observer returns."""
    return _check(_check_closed, records, trusted_sha256)
