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
from test_operator_policy import clock, fixture, select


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
