"""Original-shaped controller records from invented actors, clocks and bytes."""
import copy
import json
import unittest

import operator_policy as op


BOOT = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
EPOCH = 1_767_225_600 * op.NS
GUEST = 100 * op.NS
HOST = 700 * op.NS
ATTEMPT = "synthetic-build"


def clock(at, *, mono=None, host=False):
    tick = (HOST if host else GUEST) + (at if mono is None else mono) * op.NS
    return {"utc_ns": EPOCH + at * op.NS, "monotonic_before_ns": tick, "monotonic_after_ns": tick + 1}


def fixture(*, ready=-1, go=6, dispatch=(7, 8), wait=(18, 19), post=(20, 21),
            close_limit=50, dispatch_limit=15, bad_stream=False, oversized_stream=False, tool_code=0,
            late_host=False, absent_wrong=False, boot_changed=False, wrong_elf=False, caller_return=21,
            wrong_driver=False, original_evidence=None, bind_authority=None):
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
            "search": {"programs": {"driver": {"path": "/synthetic/driver"}}, "working_directory": "/synthetic",
                       "environment": {"LC_ALL": "C"}, "interpreter": "/synthetic/loader",
                       "dependencies": {"library.so": "/synthetic/library.so"}}}
    scope_sha = op.digest_scope(scope)
    holder, owner, child, outsider = ({"pid": n, "start_ticks": n * 100} for n in (5, 6, 7, 8))

    def put(name, row):
        raw = row if isinstance(row, bytes) else op.canonical(row)
        records[name], pins[name] = raw, op.sha(raw)

    put("profile", profile)
    commands = {role: {"argv": ["/synthetic/" + role, "--exact"], "cwd": "/synthetic",
                       "environment": {"LC_ALL": "C"}, "source_sha256": "a" * 64}
                for role in op.ROLES}
    search = profile["search"]
    commands["sample"]["source_sha256"] = profile["source_sha256"]
    commands["compiler"].update(cwd=search["working_directory"], environment=search["environment"])
    commands["compiler"]["argv"].append("/synthetic/other-driver" if wrong_driver else search["programs"]["driver"]["path"])
    plan = {"schema": "fw-m7-cache-operator-plan-v1", "attempt_id": ATTEMPT, "boot_id": scope["boot_id"],
            "scope_sha256": scope_sha, "profile_sha256": pins["profile"], "search_reference_sha256": "b" * 64,
            "authority_state_sha256": "c" * 64, "dispatch_decision_sha256": "e" * 64,
            "holder_path": "/synthetic/lock", "holder_owner": "synthetic first owner",
            "physical_scope": "/synthetic/scope", "commands": commands,
            "elf_expected": {"architecture": "x86_64", "interpreter": search["interpreter"],
                             "needed": sorted(search["dependencies"]), "artifact_path": "/synthetic/build/output"},
            "cutoffs": {k: EPOCH + v * op.NS for k, v in
                        {"dispatch": dispatch_limit, "wait": 30, "close": close_limit, "release": 60}.items()}}

    def origin(phase, role, who, **facts):
        return {"schema": "fw-m7-cache-operator-origin-v1", "phase": phase,
                "attempt_id": None if phase == "initial" else ATTEMPT,
                "boot_id": scope["boot_id"], "scope_sha256": scope_sha, "command": commands[role], "actor": who, **facts}

    put("initial_plan", {"schema": "fw-m7-cache-operator-initial-plan-v1", "boot_id": scope["boot_id"],
                         "scope_sha256": scope_sha, "profile_sha256": pins["profile"], "command": commands["sample"]})
    plan["initial_plan_sha256"] = pins["initial_plan"]
    put("holder_marker", {"host": "synthetic", "owner": plan["holder_owner"],
                          "pid": holder["pid"], "start_utc": "2026-01-01T00:00:00Z"})
    put("holder", origin("acquired", "holder", holder, start=clock(0),
                         host_before=clock(-1, host=True), marker_sha256=pins["holder_marker"]))
    events = []
    before_dispatch = (4, 5) if ready == -1 else (ready - 1, ready)
    for original, phase, (before, after) in zip(observations, op.GATES, ((-6, -5), before_dispatch, post, (30, 31))):
        evidence = {k: v for k, v in original.items() if k != "evidence_sha256"}
        evidence.update(gate=phase, before=clock(before), after=clock(after))
        origin_actor = outsider if phase in {"post_wait", "closure"} else owner
        put(phase, origin(phase, "sample", origin_actor,
                          holder_sha256=None if phase == "initial" else pins["holder"], event=evidence))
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
    expected_ready = {"status": "eligible_for_separate_dispatch", "plan_sha256": pins["plan"], "holder_sha256": pins["holder"],
                      "pre_dispatch_sha256": pins["pre_dispatch"], "authority_sha256": pins["authority_ready"]}
    put("go", origin("go", "compiler", owner, clock=clock(go), ready_sha256=op.sha(op.canonical(expected_ready)),
                    decision_sha256=plan["dispatch_decision_sha256"]))
    put("dispatch", origin("dispatch", "compiler", child, before=clock(dispatch[0]), after=clock(dispatch[1]),
                          owner=owner, go_sha256=pins["go"]))
    put("stdout", b"x" * 65_537 if oversized_stream else b"synthetic compiler output\n")
    put("stderr", b"")
    streams = {name: {"bytes": len(records[name]), "sha256": pins[name], "eof": True, "overflow": False, "error": None}
               for name in ("stdout", "stderr")}
    streams["stdout"]["eof"] = not bad_stream
    tracked = [owner, child]
    put("compiler_wait", origin("compiler_wait", "compiler", child, before=clock(wait[0]), after=clock(wait[1]),
                                owner=owner, dispatch_sha256=pins["dispatch"], exit_code=0, streams=streams,
                                tracked_generations=tracked))
    put("compiler_tool", {"exit_code": tool_code, "output": "W " + pins["compiler_wait"] + "\n"})

    def scan(lo, hi, release):
        return {"before": clock(lo), "after": clock(hi), "scope_sha256": scope_sha,
                "physical_scope": plan["physical_scope"], "scope_present": False,
                "checked_generations": tracked + ([holder] if release else []),
                "known_remaining": [], "lock_present": not release, "marker_present": not release,
                "holder_present": not release}

    scans = [scan(23, 24, False), scan(25, 26, False)]
    if absent_wrong:
        scans[1]["checked_generations"] = [owner]
    put("physical_close", origin("physical_close", "observer", outsider, before=clock(22), after=clock(27),
                                scans=scans, wait_sha256=pins["compiler_wait"], tool_sha256=pins["compiler_tool"],
                                 caller_return_clock=clock(caller_return, host=True)))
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
                                marker_sha256=pins["holder_marker"], tool_sha256=pins["holder_tool"], exit_code=0))
    actual_check = origin("release_check", "observer", outsider, before=clock(45), after=clock(51),
                          scans=[scan(46, 47, True), scan(48, 49, True)], release_sha256=pins["holder_release"])
    if boot_changed:
        actual_check["boot_id"] = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
    put("release_check", actual_check)
    put("observer_tool", {"exit_code": 0, "output": json.dumps(
        {"event": "observer_release", "status": "verified", "sha256": pins["release_check"]}) + "\n"})
    put("observer_return", origin("observer_return", "observer", outsider, tool_sha256=pins["observer_tool"],
                                  host_clock=clock(52, mono=60 if late_host else 52, host=True)))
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
        original_go, expected = select(records, pins, op.READY | {"go"})
        self.assertEqual(op.check_go(original_go, trusted_sha256=expected)["status"], "verified_original_go")
        self.assertEqual(op.check_closed(records, trusted_sha256=pins)["status"], "verified_sampled_through_release")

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
        go, trusted = select(records, pins, op.READY | {"go"})
        with self.assertRaisesRegex(op.OperatorHold, "runway"):
            op.check_go(go, trusted_sha256=trusted)
        records, pins = fixture(close_limit=42)
        go, trusted = select(records, pins, op.READY | {"go"})
        op.check_go(go, trusted_sha256=trusted)
        with self.assertRaisesRegex(op.OperatorHold, "runway"):
            op.check_closed(records, trusted_sha256=pins)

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
                                ({"late_host": True}, "host UTC or monotonic"),
                                ({"wrong_elf": True}, "raw independent ELF result"),
                                ({"oversized_stream": True}, "digest or bound differs: stdout"),
                                ({"caller_return": 24}, "attached caller return"),
                                ({"wrong_driver": True}, "native compiler driver")]:
            with self.subTest(kwargs=kwargs):
                records, pins = fixture(**kwargs)
                with self.assertRaisesRegex(op.OperatorHold, pattern):
                    op.check_closed(records, trusted_sha256=pins)


if __name__ == "__main__":
    unittest.main()
