"""Original-shaped controller records from invented actors, clocks and bytes."""
import copy
import json
from posixpath import join
import unittest

from cache_evidence import BUILD_SOURCE_SHA256, build_wrapper_argv
import operator_policy as op


BOOT = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
EPOCH = 1_767_225_600 * op.NS
GUEST = 100 * op.NS
HOST = 700 * op.NS
HOST_EPOCH = "d" * 64
ATTEMPT = "synthetic-build"


def clock(at, *, bump=0):
    tick = GUEST + at * op.NS + bump
    return {"utc_ns": EPOCH + at * op.NS + bump, "monotonic_before_ns": tick, "monotonic_after_ns": tick + 1}


def host_clock(at, *, mono=None, bump=0):
    ticks = HOST + (at if mono is None else mono) * op.NS + bump
    return {"epoch": HOST_EPOCH, "utc_ns": EPOCH + at * op.NS + bump, "qpc_before_ticks": ticks, "qpc_after_ticks": ticks + 1}


def fixture(*, ready=-1, go=6, dispatch=(7, 8), wait=(18, 19), post=(20, 21),
            close_limit=50, dispatch_limit=15, bad_stream=False, oversized_stream=False, tool_code=0,
            late_host=False, absent_wrong=False, boot_changed=False, wrong_elf=False, caller_return=21,
            wrong_driver=False, original_evidence=None, bind_authority=None,
            host_open=None, host_close=None, scope_change=False, roster_omission=False, scope_rebind=None,
            collision=None, membership=None, reuse=None, command_variant=None, dispatch_source_changed=False):
    records, pins = {}, {}
    scope = {"boot_id": BOOT, "namespaces": {"mnt": "mnt:[101]", "pid": "pid:[102]", "user": "user:[103]"},
             "mounts": [{"mount_id": 1, "target": "/synthetic"}]}
    if original_evidence is not None:
        profile, observations = copy.deepcopy(original_evidence)
        scope = {name: profile[name] for name in ("boot_id", "namespaces", "mounts")}
    else:
        observations = [{**scope, "source_sha256": "a" * 64} for _ in op.GATES]
        profile = {**scope, "source_sha256": "a" * 64, "schedule": {
            "not_before_utc_ns": clock(-8)["utc_ns"],
            "gates": dict(zip(op.GATES, [clock(t)["utc_ns"] for t in (-4, 15, 28, 50)]))},
            "search": {"programs": {"driver": {"path": "/synthetic/driver", "sha256": "a" * 64}}, "working_directory": "/synthetic",
                       "environment": {"LC_ALL": "C", "PATH": "/synthetic", "HOME": "/synthetic/home",
                                       "TMPDIR": "/synthetic/tmp"}, "interpreter": "/synthetic/loader",
                       "dependencies": {"library.so": "/synthetic/library.so"}, "negative_checks": []}}
    scope_sha = op.digest_scope(scope)
    holder, owner, child, outsider, off_lock, descendant = ({"pid": n, "start_ticks": n * 100} for n in range(5, 11))

    def put(name, row):
        raw = row if isinstance(row, bytes) else op.canonical(row)
        records[name], pins[name] = raw, op.sha(raw)

    put("profile", profile)
    commands = {role: {"argv": ["/synthetic/" + role, "--exact"], "cwd": "/synthetic",
                       "environment": {"LC_ALL": "C"}, "source_sha256": "a" * 64}
                for role in op.ROLES}
    search = profile["search"]
    commands["sample"]["source_sha256"] = profile["source_sha256"]
    driver = search["programs"]["driver"]
    cwd, environment = search["working_directory"], search["environment"]
    unit = "synthetic-build.scope"
    args = build_wrapper_argv(driver["path"], cwd, environment, unit)
    build_source = {"path": join(cwd, "leader_sibling.c"), "sha256": BUILD_SOURCE_SHA256}
    artifact_path = join(cwd, "leader_sibling")
    if wrong_driver:
        args.insert(args.index(driver["path"]), "/synthetic/other-driver")
    if command_variant == "direct":
        args = args[args.index(driver["path"]):] + ["-DUNREVIEWED"]
    if command_variant == "flags":
        args[args.index("-O2")] = "-O3"
    if command_variant == "output":
        artifact_path = args[-1] = join(cwd, "other-output")
    if command_variant == "source":
        build_source["path"] = args[-3] = join(cwd, "other.c")
    if command_variant == "source_hash":
        build_source["sha256"] = "f" * 64
    commands["compiler"].update(argv=args, cwd=cwd, environment=environment, source_sha256=driver["sha256"])
    plan = {"schema": "fw-m7-cache-operator-plan-v1", "attempt_id": ATTEMPT, "boot_id": scope["boot_id"],
            "scope_sha256": scope_sha, "profile_sha256": pins["profile"], "search_reference_sha256": "b" * 64,
            "authority_state_sha256": "c" * 64, "dispatch_decision_sha256": "e" * 64,
            "holder_path": "/synthetic/lock", "holder_owner": "synthetic first owner",
            "physical_scope": "/synthetic/" + unit, "commands": commands, "build_source": build_source,
            "host_clock_policy": {"epoch": HOST_EPOCH, "qpc_frequency_hz": op.NS},
            "elf_expected": {"architecture": "x86_64", "interpreter": search["interpreter"],
                             "needed": sorted(search["dependencies"]), "artifact_path": artifact_path},
            "cutoffs": {k: EPOCH + v * op.NS for k, v in
                        {"dispatch": dispatch_limit, "wait": 30, "close": close_limit, "release": 60}.items()}}

    def origin(phase, role, who, **facts):
        return {"schema": "fw-m7-cache-operator-origin-v1", "phase": phase,
                "attempt_id": None if phase in {"initial", "collector_initial"} else ATTEMPT,
                "boot_id": scope["boot_id"], "scope_sha256": scope_sha, "command": commands[role], "actor": who, **facts}

    put("initial_plan", {"schema": "fw-m7-cache-operator-initial-plan-v1", "boot_id": scope["boot_id"],
                         "scope_sha256": scope_sha, "profile_sha256": pins["profile"], "command": commands["sample"]})
    plan["initial_plan_sha256"] = pins["initial_plan"]
    marker = {"host": "synthetic", "owner": plan["holder_owner"],
              "pid": holder["pid"], "start_utc": "2026-01-01T00:00:00Z"}
    put("holder_marker", marker)
    put("holder_reserved_tool", {"session_id": 514, "output": op.canonical(
        {"state": "reserved", "path": plan["holder_path"], **marker}).decode()})
    put("holder", origin("acquired", "holder", holder, start=clock(0),
                         host_before=host_open or host_clock(-1), host_after=host_clock(1),
                         marker_sha256=pins["holder_marker"], reserved_tool_sha256=pins["holder_reserved_tool"]))

    def live(phase, role, who, before, after, hold):
        put(phase, origin(phase, role, who, before={"actor": who, "clock": before},
                          after={"actor": who, "clock": after}, holder_sha256=hold))

    live("observer_ready", "observer", outsider, clock(2), clock(3), pins["holder"])
    events = []
    before_dispatch = (4, 5) if ready == -1 else (ready - 1, ready)
    for original, phase, (before, after) in zip(observations, op.GATES, ((-6, -5), before_dispatch, post, (30, 31))):
        evidence = {k: v for k, v in original.items() if k != "evidence_sha256"}
        evidence.update(gate=phase, before=clock(before), after=clock(after))
        role, live_actor = {"initial": ("sample", off_lock), "pre_dispatch": ("caller", owner),
                            "post_wait": ("observer", outsider), "closure": ("observer", outsider)}[phase]
        hold = None if phase == "initial" else pins["holder"]
        live("collector_" + phase, role, live_actor, clock(before, bump=-2), clock(after, bump=2), hold)
        facts = {"build_source": build_source} if phase == "pre_dispatch" else {}
        put(phase, origin(phase, "sample", live_actor,
                          holder_sha256=hold, collector_sha256=pins["collector_" + phase], event=evidence, **facts))
        events.append({**evidence, "evidence_sha256": pins[phase]})
    put("events_initial", events[:1])
    put("events_ready", events[:2])
    put("events_closed", events)
    prefix = {key: plan[key] for key in ("boot_id", "scope_sha256", "profile_sha256",
                                         "search_reference_sha256", "authority_state_sha256")}
    proof = {**prefix, "first_observation_sha256": "d" * 64, "manifest_sha256": "1" * 64,
             "observation_sha256": "2" * 64, "approval_sha256": "3" * 64, "decision_sha256": "4" * 64,
             "initial_event_sha256": op.sha(op.canonical(events[:1])), "approval_clock": clock(-3)}
    if bind_authority is None:
        ready_proof = {**proof, "status": "verified_pre_dispatch", "events_sha256": pins["events_ready"]}
        close_proof = {**proof, "status": "verified_through_closure", "events_sha256": pins["events_closed"]}
    else:
        ready_proof, close_proof = bind_authority(profile, events, select(records, pins, op.INITIAL))
        for name in ("authority_state_sha256", "search_reference_sha256"):
            plan[name] = ready_proof[name]
    put("plan", plan)
    put("authority_ready", ready_proof)
    put("authority_closed", close_proof)

    def host_phase(phase, original, upper):
        put("host_" + phase, {"schema": "fw-m7-cache-operator-host-phase-v1", "phase": phase,
                              "attempt_id": ATTEMPT, "boot_id": scope["boot_id"], "holder_sha256": pins["holder"],
                              "original_sha256": pins[original], "clock": upper})

    host_phase("ready", "pre_dispatch", host_clock(before_dispatch[1], bump=4))
    expected_ready = {"status": "eligible_for_separate_dispatch", "plan_sha256": pins["plan"], "holder_sha256": pins["holder"],
                      "pre_dispatch_sha256": pins["pre_dispatch"], "authority_sha256": pins["authority_ready"],
                      "collector_sha256": pins["collector_pre_dispatch"], "observer_sha256": pins["observer_ready"],
                      "host_ready_sha256": pins["host_ready"]}
    put("go", origin("go", "caller", owner, clock=clock(go), ready_sha256=op.sha(op.canonical(expected_ready)),
                    decision_sha256=plan["dispatch_decision_sha256"]))
    host_phase("go", "go", host_clock(go, bump=-2))
    physical_scope = {"path": plan["physical_scope"], "device": 37, "inode": 81,
                      "pid_namespace": scope["namespaces"]["pid"], "mount_namespace": scope["namespaces"]["mnt"]}
    dispatched_source = {**build_source, "sha256": "0" * 64} if dispatch_source_changed else build_source
    put("dispatch", origin("dispatch", "compiler", child, before=clock(dispatch[0]), after=clock(dispatch[1]),
                          owner=owner, go_sha256=pins["go"], build_source=dispatched_source))
    host_phase("dispatch", "dispatch", host_clock(dispatch[1], bump=2))
    put("scope_launch", origin("scope_launch", "observer", outsider, before=clock(dispatch[1], bump=3),
                               after=clock(dispatch[1], bump=6), physical_scope=physical_scope, child=child,
                               dispatch_sha256=pins["dispatch"], holder_sha256=pins["holder"]))
    if scope_rebind == "inode":
        physical_scope = {**physical_scope, "inode": 82}
    if scope_rebind == "device":
        physical_scope = {**physical_scope, "device": 38}
    if scope_rebind == "pid_namespace":
        physical_scope = {**physical_scope, "pid_namespace": "pid:[991]"}
    put("stdout", b"x" * 65_537 if oversized_stream else b"synthetic compiler output\n")
    put("stderr", b"")
    streams = {name: {"bytes": len(records[name]), "sha256": pins[name], "eof": True, "overflow": False, "error": None}
               for name in ("stdout", "stderr")}
    streams["stdout"]["eof"] = not bad_stream
    members = [child, descendant]
    if collision:
        reserved = {"holder": holder, "caller": owner, "observer": outsider, "child": child}[collision]
        members.append({**reserved, "start_ticks": reserved["start_ticks"] + 1})

    def sample(generations, bump):
        return {"before": clock(wait[0], bump=bump), "after": clock(wait[0], bump=bump + 20),
                "physical_scope": physical_scope, "members": [
                    {"actor": generation, "clock": clock(wait[0], bump=bump + 2 + i * 2), "live": True}
                    for i, generation in enumerate(generations)]}

    sampled = [sample(members, 200)]
    retirements = []
    if reuse:
        older, newer = descendant, {**descendant, "start_ticks": descendant["start_ticks"] + 1}
        sampled.append(sample([child, newer], 500))
        if reuse != "unproved":
            begin = 550 if reuse == "overlap" else 300
            retirements.append({"actor": older, "before": clock(wait[0], bump=begin),
                                "after": clock(wait[0], bump=begin + 20),
                                "pid_namespace": scope["namespaces"]["pid"], "original_absent": True})
        members = [*members, newer]
    roster_begin = clock(wait[0], bump=2)
    if membership == "untimed":
        roster_begin = clock(wait[1], bump=-2)
        sampled = []
    if membership == "after_wait":
        sampled[0]["after"] = clock(wait[1], bump=2)
    if membership == "child_missing":
        sampled[0]["members"] = sampled[0]["members"][1:]
    if membership == "member_outside":
        sampled[0]["members"][0]["clock"] = clock(wait[0], bump=300)
    if membership == "not_live":
        sampled[0]["members"][0]["live"] = False
    tracked = [owner, *[member for member in members if not roster_omission or member != descendant]]
    put("scope_roster", origin("scope_roster", "observer", outsider, before=roster_begin,
                               after=clock(wait[1], bump=2), launch_scope_sha256=pins["scope_launch"],
                               samples=sampled, retirements=retirements, coverage="sampled_only"))
    put("compiler_wait", origin("compiler_wait", "compiler", child, before=clock(wait[0]), after=clock(wait[1]),
                                owner=owner, dispatch_sha256=pins["dispatch"], exit_code=0, streams=streams,
                                tracked_generations=tracked, scope_roster_sha256=pins["scope_roster"]))
    put("compiler_tool", {"exit_code": tool_code, "output": "W " + pins["compiler_wait"] + "\n"})

    def scan(lo, hi, release):
        return {"before": clock(lo), "after": clock(hi), "scope_sha256": scope_sha,
                "physical_scope": physical_scope.copy(), "scope_present": False,
                "checked_generations": tracked + ([holder] if release else []),
                "known_remaining": [], "lock_present": not release, "marker_present": not release,
                "holder_present": not release}

    scans = [scan(23, 24, False), scan(25, 26, False)]
    if absent_wrong:
        scans[1]["checked_generations"] = [owner]
    if scope_change is True:
        scans[1]["physical_scope"]["inode"] += 1
    put("physical_close", origin("physical_close", "observer", outsider, before=clock(22), after=clock(27),
                                scans=scans, wait_sha256=pins["compiler_wait"], tool_sha256=pins["compiler_tool"],
                                scope_roster_sha256=pins["scope_roster"], caller_return_clock=host_clock(caller_return)))
    elf_report = {"schema": "fw-m7-cache-tested-static-elf-v1", "status": "verified_static",
                  **plan["elf_expected"], "artifact_sha256": "5" * 64, "dispatch_sha256": pins["dispatch"],
                  "search_reference_sha256": plan["search_reference_sha256"]}
    if wrong_elf:
        elf_report["needed"] = ["different.so"]
    put("elf_report", elf_report)
    put("elf", origin("elf", "observer", outsider, before=clock(28), after=clock(29),
                     physical_sha256=pins["physical_close"], report_sha256=pins["elf_report"]))
    put("holder_tool", {"exit_code": 0, "output": json.dumps({"state": "released", "path": plan["holder_path"]}) + "\n"})
    put("holder_release", origin("holder_release", "holder", holder, before=clock(41), after=clock(44),
                                host_before=host_clock(42), host_after=host_clock(43),
                                marker_sha256=pins["holder_marker"], tool_sha256=pins["holder_tool"], exit_code=0))
    final_scans = [scan(46, 47, True), scan(48, 49, True)]
    if scope_change == "release":
        final_scans[1]["physical_scope"]["inode"] += 1
    actual_check = origin("release_check", "observer", outsider, before=clock(45), after=clock(51),
                          scans=final_scans, release_sha256=pins["holder_release"],
                          scope_roster_sha256=pins["scope_roster"])
    if boot_changed:
        actual_check["boot_id"] = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
    put("release_check", actual_check)
    put("observer_tool", {"exit_code": 0, "output": json.dumps(
        {"event": "observer_release", "status": "verified", "sha256": pins["release_check"]}) + "\n"})
    put("observer_return", origin("observer_return", "observer", outsider, tool_sha256=pins["observer_tool"],
                                  host_clock=host_close or host_clock(52, mono=60 if late_host else 52)))
    return records, pins


def select(records, pins, chosen):
    return {key: records[key] for key in chosen}, {key: pins[key] for key in chosen}


class OperatorPolicyTests(unittest.TestCase):
    def test_exact_ready_go_and_closed(self):
        records, pins = fixture()
        initial, expected = select(records, pins, op.INITIAL)
        self.assertEqual(op.check_initial(initial, trusted_sha256=expected)["status"], "authenticated_off_lock_initial")
        ready, expected = select(records, pins, op.READY)
        self.assertEqual(op.check_ready(ready, trusted_sha256=expected)["status"], "eligible_for_separate_dispatch")
        original_go, expected = select(records, pins, op.GO)
        self.assertEqual(op.check_go(original_go, trusted_sha256=expected)["status"], "verified_original_go")
        closed = op.check_closed(records, trusted_sha256=pins)
        self.assertEqual(closed["status"], "verified_sampled_through_release")
        self.assertEqual(closed["scope_membership"], "sampled_only")
        self.assertEqual(closed["between_sample_membership"], "unknown")

    def test_resealed_gates_cannot_replace_original_envelope(self):
        records, pins = fixture()
        events = json.loads(records["events_ready"])
        events[1]["before"] = clock(3)
        records["events_ready"] = op.canonical(events)
        pins["events_ready"] = op.sha(records["events_ready"])
        proof = json.loads(records["authority_ready"])
        proof["events_sha256"] = pins["events_ready"]
        records["authority_ready"] = op.canonical(proof)
        pins["authority_ready"] = op.sha(records["authority_ready"])
        ready, trusted = select(records, pins, op.READY)
        with self.assertRaisesRegex(op.OperatorHold, "independently pinned original"):
            op.check_ready(ready, trusted_sha256=trusted)

    def test_independent_raw_pin_is_required(self):
        records, pins = fixture()
        records["pre_dispatch"] += b" "
        ready, trusted = select(records, pins, op.READY)
        with self.assertRaisesRegex(op.OperatorHold, "raw digest"):
            op.check_ready(ready, trusted_sha256=trusted)

    def test_initial_only_proof_cannot_report_ready(self):
        records, pins = fixture()
        proof = json.loads(records["authority_ready"])
        proof["status"] = "verified_initial"
        records["authority_ready"] = op.canonical(proof)
        pins["authority_ready"] = op.sha(records["authority_ready"])
        ready, trusted = select(records, pins, op.READY)
        with self.assertRaisesRegex(op.OperatorHold, "authority proof"):
            op.check_ready(ready, trusted_sha256=trusted)

    def test_earlier_approved_deadline_and_runway(self):
        for kwargs, pattern in [({"dispatch_limit": 5}, "deadline"), ({"close_limit": 39}, "runway")]:
            with self.subTest(kwargs=kwargs):
                records, pins = fixture(**kwargs)
                ready, trusted = select(records, pins, op.READY)
                with self.assertRaisesRegex(op.OperatorHold, pattern):
                    op.check_ready(ready, trusted_sha256=trusted)

    def test_runway_rechecked_at_go_and_actual_dispatch(self):
        records, pins = fixture(go=7, close_limit=41)
        go, trusted = select(records, pins, op.GO)
        with self.assertRaisesRegex(op.OperatorHold, "runway"):
            op.check_go(go, trusted_sha256=trusted)
        records, pins = fixture(close_limit=42)
        go, trusted = select(records, pins, op.GO)
        op.check_go(go, trusted_sha256=trusted)
        with self.assertRaisesRegex(op.OperatorHold, "runway"):
            op.check_closed(records, trusted_sha256=pins)

    def test_known_host_runway_rejected_before_approval_or_dispatch(self):
        for earliest, phase, roles, method in ((-40, "ready", op.READY, op.check_ready),
                                               (-9, "go", op.GO, op.check_go),
                                               (-7, "dispatch", op.CLOSED, op.check_closed)):
            with self.subTest(phase=phase):
                records, pins = fixture(host_open=host_clock(earliest, bump=-10))
                chosen, trusted = select(records, pins, roles)
                with self.assertRaisesRegex(op.OperatorHold, f"host {phase} runway"):
                    method(chosen, trusted_sha256=trusted)

    def test_compiler_limits_and_order_checked_against_actual_wait(self):
        for kwargs, pattern in [({"wait": (22, 23), "post": (24, 25)}, "15 seconds"),
                                ({"post": (16, 17)}, "phase order")]:
            with self.subTest(kwargs=kwargs):
                records, pins = fixture(**kwargs)
                with self.assertRaisesRegex(op.OperatorHold, pattern):
                    op.check_closed(records, trusted_sha256=pins)

    def test_missing_original_completion_or_scope_stays_held(self):
        for kwargs, pattern in [({"bad_stream": True}, "stream custody"), ({"tool_code": 2}, "attached tool"),
                                ({"absent_wrong": True}, "absence unresolved"), ({"boot_changed": True}, "scope differs"),
                                ({"late_host": True}, "UTC/QPC elapsed"),
                                ({"wrong_elf": True}, "raw independent ELF result"),
                                ({"oversized_stream": True}, "digest or bound differs: stdout"),
                                ({"caller_return": 24}, "attached caller return"),
                                ({"dispatch_source_changed": True}, "actual dispatch, parent or build source"),
                                ({"wrong_driver": True}, "native compiler driver")]:
            with self.subTest(kwargs=kwargs):
                records, pins = fixture(**kwargs)
                with self.assertRaisesRegex(op.OperatorHold, pattern):
                    op.check_closed(records, trusted_sha256=pins)


if __name__ == "__main__":
    unittest.main()
