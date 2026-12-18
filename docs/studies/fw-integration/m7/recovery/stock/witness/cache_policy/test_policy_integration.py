"""Exercise the real cache, first authority and operator joins on synthetic bytes."""
import copy
import json
import unittest
from unittest.mock import patch

import manifest_policy as policy
import operator_policy as operator
from cache_evidence import verify_evidence
from test_cache_evidence import example, read, reference_inputs
from test_manifest_policy import OLD, pinned, retain_first, stamp, synthetic
from test_operator_policy import clock, fixture, host_clock, select


class CachePolicyIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.profile, self.gate_shapes, self.cache_reads = example()
        self.profile["schedule"] = {
            "not_before_utc_ns": clock(-8)["utc_ns"],
            "gates": {gate: clock(at)["utc_ns"] for gate, at in zip(operator.GATES, (-4, 15, 28, 50))}}
        cache = self.profile["cache"]
        cache["path"] = cache["identity"]["canonical"] = policy.CACHE_PATH
        for gate in self.gate_shapes:
            gate["cache_read"] = read(cache)
        native_reference, search_reference = reference_inputs(self.profile)
        self.current = synthetic(self.profile["boot_id"])
        self.current.update(native_reference)
        row = self.current["roles"][policy.CACHE_PATH]
        row["package_matches"] = []
        row["file"]["md5"] = "f" * 32
        self.current["identity"].update(
            utc_before_ns=clock(-6)["utc_ns"]+2, utc_after_ns=clock(-5)["utc_ns"]-1,
            monotonic_before_ns=clock(-6)["monotonic_after_ns"]+1,
            monotonic_after_ns=clock(-5)["monotonic_before_ns"]-1)
        reference = copy.deepcopy(self.current)
        reference["identity"]["boot_id"] = OLD
        for index in policy.STAMP_TRIPLE:
            stamp(reference)[index] -= 1
        self.reference = reference
        self.reference_raw = policy.canonical(reference)
        self.search_reference = pinned(search_reference)
        constants = patch.multiple(policy, REFERENCE_BYTES=len(self.reference_raw),
                                   REFERENCE_SHA256=policy._sha(self.reference_raw),
                                   CACHE_BYTES=len(self.cache_reads[0]), CACHE_SHA256=cache["sha256"])
        constants.start()
        self.addCleanup(constants.stop)

    def inputs(self, profile, events):
        manifest, expected_profile = pinned(self.current), pinned(profile)
        observation = pinned({"schema": policy.OBSERVATION_SCHEMA, "boot_id": profile["boot_id"],
                              "collector_sha256": policy.COLLECTOR_SHA256, "manifest_sha256": manifest.sha256,
                              "profile_sha256": expected_profile.sha256, "initial_event_sha256": pinned(events[:1]).sha256})
        return dict(reference_raw=self.reference_raw, manifest=manifest, observation=observation,
                    evidence_profile=expected_profile, events=pinned(events),
                    cache_reads=self.cache_reads[:len(events)], expected_boot=profile["boot_id"],
                    search_reference=self.search_reference)

    def bind(self, profile, events, initial):
        authenticated = operator.check_initial(initial[0], trusted_sha256=initial[1])
        self.assertEqual(authenticated["initial_event_sha256"], pinned(events[:1]).sha256)
        _, authority = retain_first(self.inputs(profile, events[:1]))
        before = policy.check(**self.inputs(profile, events[:2]), **authority, pre_dispatch_only=True)
        after = policy.check(**self.inputs(profile, events), **authority)
        return before, after

    def test_real_first_authority_evidence_and_operator_through_release(self):
        original, pins = fixture(original_evidence=(self.profile, self.gate_shapes), bind_authority=self.bind)
        ready, ready_pins = select(original, pins, operator.READY)
        self.assertEqual(operator.check_ready(ready, trusted_sha256=ready_pins)["status"],
                         "eligible_for_separate_dispatch")
        self.assertEqual(operator.check_closed(original, trusted_sha256=pins)["status"],
                         "verified_sampled_through_release")

    def test_resealed_late_gates_cannot_use_compiler_or_holder(self):
        saved = {}

        def bind(profile, events, initial):
            self.assertEqual(operator.check_initial(initial[0], trusted_sha256=initial[1])["status"],
                             "authenticated_off_lock_initial")
            _, saved["authority"] = retain_first(self.inputs(profile, events[:1]))
            return (policy.check(**self.inputs(profile, events[:2]), **saved["authority"], pre_dispatch_only=True),
                    policy.check(**self.inputs(profile, events), **saved["authority"]))

        original, original_pins = fixture(original_evidence=(self.profile, self.gate_shapes), bind_authority=bind)
        wanted_ready = select(original, original_pins, operator.READY)
        readiness = operator.canonical(operator.check_ready(wanted_ready[0], trusted_sha256=wanted_ready[1]))
        for role in ("compiler_wait", "holder"):
            for reseal_lifetime in (False, True):
                with self.subTest(role=role, reseal_lifetime=reseal_lifetime):
                    records, pins = original.copy(), original_pins.copy()

                    def update(name, row):
                        records[name] = operator.canonical(row)
                        pins[name] = operator.sha(records[name])

                    events = json.loads(records["events_closed"])
                    replacement = json.loads(records[role])["actor"]
                    for index, name in enumerate(operator.GATES[2:], 2):
                        gate = json.loads(records[name])
                        gate["actor"] = replacement
                        if reseal_lifetime:
                            witness_name = "collector_" + name
                            witness = json.loads(records[witness_name])
                            witness["actor"] = witness["before"]["actor"] = witness["after"]["actor"] = replacement
                            update(witness_name, witness)
                            gate["collector_sha256"] = pins[witness_name]
                        update(name, gate)
                        events[index]["evidence_sha256"] = pins[name]
                    update("events_closed", events)
                    update("authority_closed", policy.check(**self.inputs(self.profile, events), **saved["authority"]))
                    ready = select(records, pins, operator.READY)
                    self.assertEqual(ready, wanted_ready)
                    self.assertEqual(operator.canonical(operator.check_ready(ready[0], trusted_sha256=ready[1])), readiness)
                    pattern = "retained independent observer" if reseal_lifetime else "gate collector role"
                    with self.assertRaisesRegex(operator.OperatorHold, pattern):
                        operator.check_closed(records, trusted_sha256=pins)

    def test_host_disagreement_old_anchor_and_strict_elapsed_edge(self):
        original, pins = fixture(original_evidence=(self.profile, self.gate_shapes), bind_authority=self.bind)
        want_ready = select(original, pins, operator.READY)
        # B's 321/22 and 31/79 intervals. Also check a coherent 60-second lower-to-upper bound.
        for kwargs, pattern in (
            ({"host_open": host_clock(-300, mono=-1), "host_close": host_clock(52, mono=100)}, "UTC/QPC elapsed"),
            ({"host_close": host_clock(52, mono=100)}, "UTC/QPC elapsed"),
            ({"host_open": host_clock(-6), "host_close": host_clock(54)}, "QPC reached the earlier cutoff"),
        ):
            with self.subTest(kwargs=kwargs):
                changed, changed_pins = fixture(original_evidence=(self.profile, self.gate_shapes),
                                                bind_authority=self.bind, **kwargs)
                self.assertEqual(select(changed, changed_pins, operator.INITIAL),
                                 select(original, pins, operator.INITIAL))
                if "host_open" not in kwargs:
                    self.assertEqual(select(changed, changed_pins, operator.READY), want_ready)
                with self.assertRaisesRegex(operator.OperatorHold, pattern):
                    operator.check_closed(changed, trusted_sha256=changed_pins)

    def test_resealed_close_cannot_replace_physical_scope_or_omit_observed_generation(self):
        original, pins = fixture(original_evidence=(self.profile, self.gate_shapes), bind_authority=self.bind)
        for kwargs, pattern in (({"scope_change": True}, "absence unresolved"),
                                ({"scope_change": "release"}, "absence unresolved"),
                                ({"roster_omission": True}, "generation roster differs")):
            with self.subTest(kwargs=kwargs):
                changed, changed_pins = fixture(original_evidence=(self.profile, self.gate_shapes),
                                                bind_authority=self.bind, **kwargs)
                self.assertEqual(select(changed, changed_pins, operator.READY | {"scope_roster"}),
                                 select(original, pins, operator.READY | {"scope_roster"}))
                with self.assertRaisesRegex(operator.OperatorHold, pattern):
                    operator.check_closed(changed, trusted_sha256=changed_pins)

    def test_resealed_live_roster_cannot_reuse_an_active_roles_pid(self):
        original, pins = fixture(original_evidence=(self.profile, self.gate_shapes), bind_authority=self.bind)
        fixed = operator.GO | {"dispatch", "scope_launch", "authority_closed"}
        for role in ("holder", "caller", "observer", "child"):
            with self.subTest(role=role):
                changed, changed_pins = fixture(original_evidence=(self.profile, self.gate_shapes),
                                                bind_authority=self.bind, collision=role)
                self.assertEqual(select(changed, changed_pins, fixed), select(original, pins, fixed))
                with self.assertRaisesRegex(operator.OperatorHold, "incompatible process generations"):
                    operator.check_closed(changed, trusted_sha256=changed_pins)

    def test_materialized_launch_identity_and_timed_child_observation_remain_independent(self):
        original, pins = fixture(original_evidence=(self.profile, self.gate_shapes), bind_authority=self.bind)
        fixed = operator.GO | {"dispatch", "scope_launch", "authority_closed"}
        for kwargs, pattern in (
            ({"scope_rebind": "inode"}, "live scope sample differs"),
            ({"scope_rebind": "device"}, "live scope sample differs"),
            ({"scope_rebind": "pid_namespace"}, "live scope sample differs"),
            ({"membership": "untimed"}, "individually timed live membership"),
            ({"membership": "child_missing"}, "lacks a timed live scope observation"),
            ({"membership": "after_wait"}, "phase order"),
            ({"membership": "member_outside"}, "phase order"),
            ({"membership": "not_live"}, "lacks a positive live generation observation"),
        ):
            with self.subTest(kwargs=kwargs):
                changed, changed_pins = fixture(original_evidence=(self.profile, self.gate_shapes),
                                                bind_authority=self.bind, **kwargs)
                self.assertEqual(select(changed, changed_pins, fixed), select(original, pins, fixed))
                with self.assertRaisesRegex(operator.OperatorHold, pattern):
                    operator.check_closed(changed, trusted_sha256=changed_pins)

    def test_sequential_pid_reuse_requires_actual_retirement_and_stays_sampled(self):
        original, pins = fixture(original_evidence=(self.profile, self.gate_shapes),
                                 bind_authority=self.bind, reuse="timed")
        result = operator.check_closed(original, trusted_sha256=pins)
        self.assertEqual(result["scope_membership"], "sampled_only")
        self.assertEqual(result["between_sample_membership"], "unknown")
        fixed = operator.GO | {"dispatch", "scope_launch", "authority_closed"}
        for kind, pattern in (("unproved", "lacks original retirement"), ("overlap", "lifetimes overlap")):
            with self.subTest(kind=kind):
                changed, changed_pins = fixture(original_evidence=(self.profile, self.gate_shapes),
                                                bind_authority=self.bind, reuse=kind)
                self.assertEqual(select(changed, changed_pins, fixed), select(original, pins, fixed))
                with self.assertRaisesRegex(operator.OperatorHold, pattern):
                    operator.check_closed(changed, trusted_sha256=changed_pins)

    def test_real_profile_does_not_admit_direct_or_modified_build_commands(self):
        original, pins = fixture(original_evidence=(self.profile, self.gate_shapes), bind_authority=self.bind)
        fixed = operator.INITIAL | {"observer_ready", "holder", "holder_marker"}
        for variant in ("direct", "flags", "output", "source", "source_hash"):
            with self.subTest(variant=variant):
                changed, changed_pins = fixture(original_evidence=(self.profile, self.gate_shapes),
                                                bind_authority=self.bind, command_variant=variant)
                self.assertEqual(select(changed, changed_pins, fixed), select(original, pins, fixed))
                before = json.loads(original["authority_ready"])
                after = json.loads(changed["authority_ready"])
                self.assertEqual({k: v for k, v in before.items() if k != "events_sha256"},
                                 {k: v for k, v in after.items() if k != "events_sha256"})
                self.assertEqual(json.loads(changed["plan"])["dispatch_decision_sha256"],
                                 json.loads(original["plan"])["dispatch_decision_sha256"])
                ready, expected = select(changed, changed_pins, operator.READY)
                with self.assertRaisesRegex(operator.OperatorHold, "native compiler driver"):
                    operator.check_ready(ready, trusted_sha256=expected)

    def test_consistent_evidence_for_another_cache_path_cannot_bind(self):
        profile, shapes = copy.deepcopy(self.profile), copy.deepcopy(self.gate_shapes)
        cache = profile["cache"]
        cache["path"] = cache["identity"]["canonical"] = "/sample/other-cache"
        for shape in shapes:
            shape["cache_read"] = read(cache)

        def reject(other_profile, events, initial):
            alternate_reference, commitment = reference_inputs(other_profile)
            valid = verify_evidence(other_profile, events[:1], self.cache_reads[:1], reference=alternate_reference,
                                    search_reference=commitment, first_only=True)
            self.assertEqual(valid["phase"], "first")
            retain_first(self.inputs(other_profile, events[:1]))

        with self.assertRaisesRegex(policy.PolicyError, "different cache path"):
            fixture(original_evidence=(profile, shapes), bind_authority=reject)

    def test_valid_relaxed_schedule_cannot_reuse_first_approval(self):
        def reject(profile, events, initial):
            _, authority = retain_first(self.inputs(profile, events[:1]))
            changed = copy.deepcopy(profile)
            changed["schedule"]["gates"]["closure"] += operator.NS
            valid = verify_evidence(changed, events, self.cache_reads,
                                    reference=self.reference, search_reference=json.loads(self.search_reference.raw))
            self.assertEqual(valid["phase"], "through_close")
            policy.check(**self.inputs(changed, events), **authority)

        with self.assertRaisesRegex(policy.PolicyError, "bytes differ from protected first observation"):
            fixture(original_evidence=(self.profile, self.gate_shapes), bind_authority=reject)
