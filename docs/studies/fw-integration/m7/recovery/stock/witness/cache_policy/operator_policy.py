"""Source-only model. Verify independently retained originals without performing actions."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import PurePosixPath
import re

from cache_evidence import verify_compiler_selection
from host_clock import HostClockHold, verify_acquisition, verify_callback


NS = 10**9
GATES = ("initial", "pre_dispatch", "post_wait", "closure")
ROLES = ("sample", "holder", "caller", "compiler", "observer")
LIMITS = {"dispatch": 15 * NS, "wait": 30 * NS, "close": 50 * NS, "release": 60 * NS}
RESERVES = {"wait": 15 * NS, "close": 35 * NS, "release": 45 * NS}
INITIAL = {"initial_plan", "profile", "events_initial", "initial", "collector_initial"}
READY = INITIAL | {"plan", "authority_ready", "holder", "holder_marker", "holder_reserved_tool",
                   "events_ready", "pre_dispatch", "collector_pre_dispatch", "observer_ready", "host_ready"}
GO = READY | {"go", "host_go"}
CLOSED = GO | {"authority_closed", "events_closed", "dispatch", "host_dispatch", "compiler_wait", "compiler_tool",
                  "stdout", "stderr", "post_wait", "physical_close", "elf", "elf_report", "closure",
                  "collector_post_wait", "collector_closure", "scope_launch", "scope_roster", "holder_release", "holder_tool",
                  "release_check", "observer_tool", "observer_return"}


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
         "authority_state_sha256 dispatch_decision_sha256 initial_plan_sha256 holder_path holder_owner physical_scope "
         "commands build_source cutoffs elf_expected host_clock_policy")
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
    try:
        verify_compiler_selection(compiler, search, scope_path=plan["physical_scope"],
                                  build_source=plan["build_source"], artifact_path=expected["artifact_path"])
    except ValueError as exc:
        raise OperatorHold("exact native compiler driver, command or effective environment differs from approved search") from exc
    require(expected["interpreter"] == search["interpreter"]
            and set(expected["needed"]) <= search["dependencies"].keys(),
            "exact static ELF scope differs from approved search")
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
    """Bind the event to its original bytes and independently observed live generation."""
    name, count = {"initial": ("events_initial", 1), "ready": ("events_ready", 2), "closed": ("events_closed", 4)}[phase]
    events, gates = docs[name], GATES[:count]
    require(type(events) is list and len(events) == len(gates), "unexpected original gate sequence")
    brackets, collectors = {}, {}
    for name, event in zip(gates, events):
        raw = docs[name]
        off_lock = name == "initial"
        witness_name = "collector_" + name
        extra = "holder_sha256 collector_sha256 event"
        if name == "pre_dispatch":
            extra += " build_source"
            require(canonical(raw["build_source"]) == canonical(plan["build_source"]),
                    "pre-dispatch source observation differs from approved build source")
        who = envelope(raw, plan, name, "sample", extra, initial=off_lock)
        holder_pin = None if off_lock else pins["holder"]
        require(type(event) is dict and event["gate"] == name and event["boot_id"] == plan["boot_id"]
                and event["source_sha256"] == plan["commands"]["sample"]["source_sha256"] and event["evidence_sha256"] == pins[name]
                and digest_scope(event) == plan["scope_sha256"]
                and canonical(raw["event"]) == canonical({k: v for k, v in event.items() if k != "evidence_sha256"})
                and raw["holder_sha256"] == holder_pin and raw["collector_sha256"] == pins[witness_name],
                "gate does not join its independently pinned original, source, scope and holder")
        brackets[name] = timing(event["before"], event["after"])
        role = {"initial": "sample", "pre_dispatch": "caller", "post_wait": "observer", "closure": "observer"}[name]
        witness = docs[witness_name]
        live = live_generation(witness, plan, witness_name, role, holder_pin, initial=off_lock)
        require(who == actor(witness["before"]["actor"]), "gate collector role or generation differs")
        ordered(live[0], *brackets[name], live[1])
        collectors[name] = who
    ordered(*(point for pair in brackets.values() for point in pair))
    return events, brackets, collectors


def live_generation(row, plan, name, role, holder_pin, *, initial=False):
    original = envelope(row, plan, name, role, "before after holder_sha256", initial=initial)
    for edge in ("before", "after"):
        sample = row[edge]
        keys(sample, "actor clock")
        require(actor(sample["actor"]) == original, "collector generation changed across the live bracket")
    require(row["holder_sha256"] == holder_pin, "collector belongs to a different holder")
    interval = timing(row["before"]["clock"], row["after"]["clock"])
    require(interval[0][2] < interval[1][1], "collector lifetime observations do not advance")
    return interval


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
    events, bracket, _ = authenticate_gates(plan, docs, pins, phase="initial")
    low, high = bracket["initial"]
    live = docs["collector_initial"]
    witnessed_before, witnessed_after = (clock(live[name]["clock"]) for name in ("before", "after"))
    schedule = profile["schedule"]
    require(positive(schedule["not_before_utc_ns"]) and positive(schedule["gates"]["initial"])
            and schedule["not_before_utc_ns"] <= witnessed_before[0] <= low[0] <= high[0]
            <= witnessed_after[0] < schedule["gates"]["initial"],
            "off-lock initial original did not fall within its approved absolute window")
    return initial, events


def _check_initial(records, pins):
    docs = original_bundle(records, pins, INITIAL)
    initial_context(docs, pins)
    return {"status": "authenticated_off_lock_initial", "initial_event_sha256": pins["events_initial"],
            "initial_origin_sha256": pins["initial"], "initial_collector_sha256": pins["collector_initial"]}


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


def host_runway(anchor, docs, pins, plan, phase, original):
    row = docs["host_" + phase]
    keys(row, "schema phase attempt_id boot_id holder_sha256 original_sha256 clock")
    require(row["schema"] == "fw-m7-cache-operator-host-phase-v1" and row["phase"] == phase
            and row["attempt_id"] == plan["attempt_id"] and row["boot_id"] == plan["boot_id"]
            and row["holder_sha256"] == pins["holder"] and row["original_sha256"] == pins[original],
            "host runway observation does not bind the actual phase")
    absolute = min(plan["cutoffs"]["dispatch"], *(plan["cutoffs"][p] - reserve for p, reserve in RESERVES.items()))
    relative = min(LIMITS["dispatch"], *(LIMITS[p] - reserve for p, reserve in RESERVES.items()))
    try:
        return verify_callback(anchor, row["clock"], absolute_cutoff_utc_ns=absolute, relative_limit_ns=relative)
    except HostClockHold as exc:
        raise OperatorHold(f"host {phase} runway held: {exc}") from exc


def ready_context(docs, pins):
    plan = docs["plan"]
    approved_plan(plan, pins, docs["profile"])
    initial, original_events = initial_context(docs, pins)
    require(initial["scope_sha256"] == plan["scope_sha256"] and initial["boot_id"] == plan["boot_id"]
            and canonical(initial["command"]) == canonical(plan["commands"]["sample"]), "operator initial role changed")
    events, brackets, collectors = authenticate_gates(plan, docs, pins, phase="ready")
    require(canonical(events[:1]) == canonical(original_events), "ready gate substituted the off-lock initial event")
    approved_at = admitted_proof(docs["authority_ready"], plan, events, pins, closed=False)
    holder = docs["holder"]
    original = envelope(holder, plan, "acquired", "holder", "start host_before host_after marker_sha256 reserved_tool_sha256")
    marker = docs["holder_marker"]
    keys(marker, "host owner pid start_utc")
    start = clock(holder["start"])
    require(holder["marker_sha256"] == pins["holder_marker"] and type(marker["pid"]) is int
            and marker["pid"] == original[0] and marker["owner"] == plan["holder_owner"]
            and isinstance(marker["host"], str) and marker["host"] and start[0] == utc_ns(marker["start_utc"]),
            "live original holder or marker differs")
    initial_end = clock(docs["collector_initial"]["after"]["clock"])
    ordered(initial_end, approved_at, start, *brackets["pre_dispatch"])
    require(approved_at[0] < start[0] and approved_at[2] < start[1], "approval must precede actual acquisition")
    observer = docs["observer_ready"]
    observed = live_generation(observer, plan, "observer_ready", "observer", pins["holder"])
    outsider = actor(observer["actor"])
    ordered(start, *observed, brackets["pre_dispatch"][0])
    require(len({generation[0] for generation in (original, outsider, *collectors.values())}) == 4,
            "incompatible collector and holder generation reuse")
    receipt = docs["holder_reserved_tool"]
    require(holder["reserved_tool_sha256"] == pins["holder_reserved_tool"] and "exit_code" not in receipt
            and type(receipt["session_id"]) is int and positive(receipt["session_id"])
            and isinstance(receipt["output"], str), "original reserved callback has no attached owner")
    reserved = marker_frame(receipt["output"].splitlines(), lambda row: row.get("state") == "reserved")
    require(reserved == {"state": "reserved", "path": plan["holder_path"], **marker},
            "original reserved callback differs from the raw holder marker")
    host = verify_acquisition(holder["host_before"], holder["host_after"], reserved_utc_ns=start[0],
                              policy=plan["host_clock_policy"])
    caller_live = docs["collector_pre_dispatch"]
    require(holder["host_after"]["utc_ns"] <= clock(caller_live["before"]["clock"])[0],
            "predispatch collector starts before the original reserved callback")
    runway(clock(caller_live["after"]["clock"]), plan, start)
    host = host_runway(host, docs, pins, plan, "ready", "pre_dispatch")
    require(clock(caller_live["after"]["clock"])[0] <= docs["host_ready"]["clock"]["utc_ns"],
            "host readiness observation precedes the original collector")
    ready = {"status": "eligible_for_separate_dispatch", "plan_sha256": pins["plan"], "holder_sha256": pins["holder"],
             "pre_dispatch_sha256": pins["pre_dispatch"], "authority_sha256": pins["authority_ready"],
             "collector_sha256": pins["collector_pre_dispatch"], "observer_sha256": pins["observer_ready"],
             "host_ready_sha256": pins["host_ready"]}
    return plan, original, start, host, brackets, collectors["pre_dispatch"], outsider, ready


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


def scope_identity(row, plan, namespaces):
    keys(row, "path device inode pid_namespace mount_namespace")
    require(row["path"] == plan["physical_scope"] and type(row["device"]) is int and row["device"] >= 0
            and positive(row["inode"]) and row["pid_namespace"] == namespaces["pid"]
            and row["mount_namespace"] == namespaces["mnt"], "original physical scope identity differs")
    return row


def scans(rows, plan, begin, end, phase, tracked, identity):
    require(type(rows) is list and len(rows) == 2, "two genuine independent absence observations required")
    last = begin
    for row in rows:
        keys(row, "before after scope_sha256 physical_scope scope_present checked_generations known_remaining lock_present marker_present holder_present")
        pair = timing(row["before"], row["after"])
        ordered(last, *pair, end)
        require(last[2] < pair[0][1] and row["scope_sha256"] == plan["scope_sha256"]
                and canonical(row["physical_scope"]) == canonical(identity)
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


def sequential_generations(sightings, retirements, pid_namespace):
    """Accept repeated numeric PIDs only with positive, separately timed retirement."""
    require(type(retirements) is list and len(retirements) <= 128, "invalid original retirement observations")
    by_pid, verified = {}, {}
    for generation in sightings:
        by_pid.setdefault(generation[0], []).append(generation)
    for row in retirements:
        keys(row, "actor before after pid_namespace original_absent")
        generation = actor(row["actor"])
        require(generation not in verified and row["pid_namespace"] == pid_namespace and row["original_absent"] is True,
                "original generation retirement is not independently established")
        interval = timing(row["before"], row["after"])
        require(interval[0][2] < interval[1][1], "original retirement observation did not advance")
        verified[generation] = interval
    used = set()
    for series in by_pid.values():
        series.sort()
        for old, new in zip(series, series[1:]):
            require(old in verified, "sequential PID reuse lacks original retirement")
            start, end = verified[old]
            last, next_first = sightings[old][1], sightings[new][0]
            require(last[0] <= start[0] <= end[0] <= next_first[0]
                    and last[2] < start[1] and end[2] < next_first[1],
                    "process generation lifetimes overlap or retirement is not separated")
            used.add(old)
    require(used == verified.keys(), "unjoined original generation retirement")


def sampled_scope(docs, pins, plan, *, outside, child, active_roles, dispatched, waited):
    """Join the independently materialized scope to actual pre-retirement membership reads."""
    namespaces = docs["profile"]["namespaces"]
    launch = docs["scope_launch"]
    require(envelope(launch, plan, "scope_launch", "observer",
                     "before after physical_scope child dispatch_sha256 holder_sha256") == outside
            and launch["dispatch_sha256"] == pins["dispatch"] and launch["holder_sha256"] == pins["holder"]
            and actor(launch["child"]) == child, "independent materialized scope does not bind the launch")
    identity = scope_identity(launch["physical_scope"], plan, namespaces)
    launch_clock = timing(launch["before"], launch["after"])
    ordered(dispatched, *launch_clock, waited)
    require(launch_clock[0][2] < launch_clock[1][1] and launch_clock[1][2] < waited[1],
            "materialized scope was not observed before retirement")

    roster = docs["scope_roster"]
    require(envelope(roster, plan, "scope_roster", "observer",
                     "before after launch_scope_sha256 samples retirements coverage") == outside
            and roster["launch_scope_sha256"] == pins["scope_launch"] and roster["coverage"] == "sampled_only",
            "independent scope roster provenance or sampling limits differ")
    roster_begin, roster_end = timing(roster["before"], roster["after"])
    ordered(dispatched, roster_begin, waited, roster_end)
    samples = roster["samples"]
    require(type(samples) is list and 0 < len(samples) <= 128, "missing bounded individually timed live membership samples")
    by_generation, last = {}, roster_begin
    reserved_pids = {generation[0] for generation in active_roles}
    for row in samples:
        keys(row, "before after physical_scope members")
        at = timing(row["before"], row["after"])
        ordered(last, *at, waited)
        require(at[0][2] < at[1][1] and at[1][2] < waited[1]
                and canonical(row["physical_scope"]) == canonical(identity),
                "live scope sample differs from the materialized original scope or spans retirement")
        members = row["members"]
        require(type(members) is list and 0 < len(members) <= 128, "missing bounded timestamped member observations")
        sample_pids = set()
        for member in members:
            keys(member, "actor clock live")
            generation = actor(member["actor"])
            pid, _ = generation
            require(pid not in reserved_pids | sample_pids and (pid != child[0] or generation == child),
                    "incompatible process generations in active PID namespace")
            require(member["live"] is True, "scope member lacks a positive live generation observation")
            seen = clock(member["clock"])
            ordered(at[0], seen, at[1])
            first, _ = by_generation.get(generation, (seen, seen))
            by_generation[generation] = (first, seen)
            sample_pids.add(pid)
        last = at[1]
    require(child in by_generation, "original launched child lacks a timed live scope observation")
    initial = docs["collector_initial"]
    original_initial = actor(initial["actor"])
    require(original_initial not in by_generation, "incompatible collector reused as a scope member")
    sequential_generations({**by_generation, original_initial: (
        clock(initial["before"]["clock"]), clock(initial["after"]["clock"]))},
        roster["retirements"], namespaces["pid"])
    return identity, set(by_generation), roster_end


def actual_go(docs, plan, pins, start, host, ready, bracket_end):
    go = docs["go"]
    owner = envelope(go, plan, "go", "caller", "clock ready_sha256 decision_sha256")
    require(go["ready_sha256"] == sha(canonical(ready)) and go["decision_sha256"] == plan["dispatch_decision_sha256"],
            "original GO is for different readiness evidence or approval")
    approved_at = clock(go["clock"])
    ordered(bracket_end, approved_at)
    runway(approved_at, plan, start)
    host = host_runway(host, docs, pins, plan, "go", "go")
    require(docs["host_go"]["clock"]["utc_ns"] <= approved_at[0],
            "host GO check follows the original guest GO")
    return owner, approved_at, host


def _check_go(records, pins):
    docs = original_bundle(records, pins, GO)
    plan, _, start, host, _, caller, _, ready = ready_context(docs, pins)
    owner, _, _ = actual_go(docs, plan, pins, start, host, ready, clock(docs["collector_pre_dispatch"]["after"]["clock"]))
    require(owner == caller, "actual GO recipient differs from the approved compiler collector")
    return {"status": "verified_original_go", "go_sha256": pins["go"], "host_go_sha256": pins["host_go"],
            "ready_sha256": sha(canonical(ready))}


def _check_closed(records, pins):
    docs = original_bundle(records, pins, CLOSED)
    plan, original_holder, start, host, ready_brackets, caller, outside, ready = ready_context(docs, pins)
    events, brackets, collectors = authenticate_gates(plan, docs, pins, phase="closed")
    require(collectors["post_wait"] == collectors["closure"] == outside,
            "post-wait or closure collector differs from the retained independent observer")
    approval = admitted_proof(docs["authority_closed"], plan, events, pins, closed=True)
    _require_same_authority(docs["authority_ready"], docs["authority_closed"])
    require(brackets["initial"] == ready_brackets["initial"] and brackets["pre_dispatch"] == ready_brackets["pre_dispatch"]
            and canonical(events[:2]) == canonical(docs["events_ready"]), "original pre-dispatch prefix changed")

    launch, wait = docs["dispatch"], docs["compiler_wait"]
    owner, go_clock, host = actual_go(docs, plan, pins, start, host, ready, clock(docs["collector_pre_dispatch"]["after"]["clock"]))
    child = envelope(launch, plan, "dispatch", "compiler", "before after owner go_sha256 build_source")
    require(actor(launch["owner"]) == owner == caller and child not in {*collectors.values(), original_holder}
            and child[0] not in {owner[0], outside[0], original_holder[0]}
            and launch["go_sha256"] == pins["go"]
            and canonical(launch["build_source"]) == canonical(plan["build_source"]),
            "actual dispatch, parent or build source differs")
    dispatched = timing(launch["before"], launch["after"])
    ordered(approval, brackets["pre_dispatch"][1], go_clock, *dispatched)
    runway(dispatched[1], plan, start)
    host = host_runway(host, docs, pins, plan, "dispatch", "dispatch")
    require(dispatched[1][0] <= docs["host_dispatch"]["clock"]["utc_ns"],
            "host dispatch observation precedes the original launch")

    require(envelope(wait, plan, "compiler_wait", "compiler",
                     "before after owner dispatch_sha256 exit_code streams tracked_generations scope_roster_sha256") == child
            and actor(wait["owner"]) == owner and wait["dispatch_sha256"] == pins["dispatch"]
            and wait["scope_roster_sha256"] == pins["scope_roster"], "original compiler wait generation or roster differs")
    zero(wait["exit_code"], "compiler")
    waited = timing(wait["before"], wait["after"])
    ordered(dispatched[1], waited[0])
    identity, scoped, roster_end = sampled_scope(docs, pins, plan, outside=outside, child=child,
                                                active_roles={owner, outside, original_holder},
                                                dispatched=dispatched[1], waited=waited[1])
    tracked = generations(wait["tracked_generations"])
    require(tracked == scoped | {owner}, "original compiler generation roster differs")
    ordered(roster_end, clock(docs["collector_post_wait"]["before"]["clock"]), *brackets["post_wait"])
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
    require(envelope(physical, plan, "physical_close", "observer",
                     "before after scans wait_sha256 tool_sha256 caller_return_clock scope_roster_sha256") == outside
            and physical["wait_sha256"] == pins["compiler_wait"] and physical["tool_sha256"] == pins["compiler_tool"]
            and physical["scope_roster_sha256"] == pins["scope_roster"],
            "independent outside observation lacks the original waits or scope roster")
    physical_clock = timing(physical["before"], physical["after"])
    caller_return = physical["caller_return_clock"]
    host = verify_callback(host, caller_return, absolute_cutoff_utc_ns=plan["cutoffs"]["close"],
                           relative_limit_ns=LIMITS["close"])
    require(waited[1][0] <= caller_return["utc_ns"] <= physical_clock[0][0],
            "physical closure precedes the original attached caller return")
    scans(physical["scans"], plan, *physical_clock, "close", tracked, identity)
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
    post_end = clock(docs["collector_post_wait"]["after"]["clock"])
    closure = docs["collector_closure"]
    closure_begin, closure_end = (clock(closure[name]["clock"]) for name in ("before", "after"))
    ordered(post_end, *physical_clock, *elf_clock, closure_begin, *brackets["closure"], closure_end)
    in_time(closure_end, plan, start, "close")

    release, final = docs["holder_release"], docs["release_check"]
    require(envelope(release, plan, "holder_release", "holder",
                     "before after host_before host_after marker_sha256 tool_sha256 exit_code") == original_holder
            and release["marker_sha256"] == pins["holder_marker"] and release["tool_sha256"] == pins["holder_tool"],
            "actual holder release generation or callback differs")
    zero(release["exit_code"], "holder")
    released = marker_frame(callback(docs["holder_tool"]), lambda row: row.get("state") == "released")
    require(released == {"state": "released", "path": plan["holder_path"]}, "original released marker differs")
    released_clock = timing(release["before"], release["after"])
    for name in ("host_before", "host_after"):
        host = verify_callback(host, release[name], absolute_cutoff_utc_ns=plan["cutoffs"]["release"])
    require(released_clock[0][0] <= release["host_before"]["utc_ns"]
            <= release["host_after"]["utc_ns"] <= released_clock[1][0], "original holder return bracket differs")
    require(envelope(final, plan, "release_check", "observer", "before after scans release_sha256 scope_roster_sha256") == outside
            and final["release_sha256"] == pins["holder_release"] and final["scope_roster_sha256"] == pins["scope_roster"],
            "final outside release observation differs")
    final_clock = timing(final["before"], final["after"])
    scans(final["scans"], plan, *final_clock, "release", tracked | {original_holder}, identity)
    ordered(closure_end, *released_clock, *final_clock)
    in_time(final_clock[1], plan, start, "release")

    returned = docs["observer_return"]
    require(envelope(returned, plan, "observer_return", "observer", "tool_sha256 host_clock") == outside
            and returned["tool_sha256"] == pins["observer_tool"], "original observer identity or callback differs")
    host_end = returned["host_clock"]
    verify_callback(host, host_end, absolute_cutoff_utc_ns=plan["cutoffs"]["release"])
    require(final_clock[1][0] <= host_end["utc_ns"], "final observer callback precedes the original release scans")
    observed = marker_frame(callback(docs["observer_tool"]), lambda row: row.get("event") == "observer_release")
    require(observed.get("status") == "verified" and observed.get("sha256") == pins["release_check"],
            "observer callback does not bind the original release proof")
    return {"status": "verified_sampled_through_release", "scope_membership": "sampled_only",
            "between_sample_membership": "unknown",
            "plan_sha256": pins["plan"], "observer_return_sha256": pins["observer_return"]}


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
    except HostClockHold as exc:
        raise OperatorHold(str(exc)) from exc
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
