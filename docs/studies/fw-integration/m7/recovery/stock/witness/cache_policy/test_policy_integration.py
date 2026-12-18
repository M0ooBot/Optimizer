"""Exercise the actual policy-to-evidence join with synthetic inputs only."""

import copy
import unittest
from unittest.mock import patch

import manifest_policy as policy
from cache_evidence import EvidenceError, verify_evidence
from test_cache_evidence import example, read
from test_manifest_policy import DECISION, pinned, stamp, synthetic


class CachePolicyIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.profile, self.events, self.cache_reads = example()
        self.boot = self.profile["boot_id"]
        cache = self.profile["cache"]
        cache["path"] = policy.CACHE_PATH
        cache["identity"]["canonical"] = policy.CACHE_PATH
        for event in self.events:
            event["cache_read"] = read(cache)

        self.current = synthetic(self.boot)
        self.current["identity"].update(utc_before_ns=1001, utc_after_ns=1004)
        stamp(self.current)[:] = cache["identity"]["stamp"]
        self.current["roles"][policy.CACHE_PATH]["file"]["sha256"] = cache["sha256"]
        reference = copy.deepcopy(self.current)
        reference["identity"]["boot_id"] = synthetic()["identity"]["boot_id"]
        stamp(reference)[1] -= 1
        stamp(reference)[7] -= 1
        stamp(reference)[8] -= 1
        self.reference = policy.canonical(reference)
        constants = patch.multiple(
            policy,
            REFERENCE_BYTES=len(self.reference),
            REFERENCE_SHA256=policy._sha(self.reference),
            CACHE_BYTES=len(self.cache_reads[0]),
            CACHE_SHA256=cache["sha256"],
        )
        constants.start()
        self.addCleanup(constants.stop)
        self.registry = {"schema": policy.REGISTRY_SCHEMA, "reference_sha256": policy.REFERENCE_SHA256, "entries": []}

    def inputs(self, profile, events, cache_reads):
        manifest, evidence_profile, gates = pinned(self.current), pinned(profile), pinned(events)
        observation = pinned({
            "schema": policy.OBSERVATION_SCHEMA,
            "boot_id": self.boot,
            "collector_sha256": policy.COLLECTOR_SHA256,
            "manifest_sha256": manifest.sha256,
            "profile_sha256": evidence_profile.sha256,
            "events_sha256": gates.sha256,
        })
        return dict(reference_raw=self.reference, manifest=manifest, observation=observation,
                    evidence_profile=evidence_profile, events=gates, cache_reads=cache_reads,
                    registry=pinned(self.registry), expected_boot=self.boot)

    def approve_first(self):
        raw = policy.propose_first(**self.inputs(self.profile, self.events[:1], self.cache_reads[:1]))
        first = policy.Pinned(raw, policy._sha(raw))
        approval = pinned({"schema": policy.APPROVAL_SCHEMA, "boot_id": self.boot,
                           "first_observation_sha256": first.sha256, "decision_sha256": DECISION})
        self.registry["entries"].append({"boot_id": self.boot, "first_observation_sha256": first.sha256,
                                         "approval_sha256": approval.sha256})
        return dict(first_observation=first, approval=approval, decision_sha256=DECISION)

    def test_real_join_first_and_through_closure(self):
        authority = self.approve_first()
        initial = policy.check(**self.inputs(self.profile, self.events[:1], self.cache_reads[:1]),
                               **authority, first_only=True)
        closed = policy.check(**self.inputs(self.profile, self.events, self.cache_reads), **authority)
        self.assertEqual(initial["status"], "verified_initial")
        self.assertEqual(closed["status"], "verified_through_closure")

    def test_consistent_evidence_for_another_cache_path_cannot_bind(self):
        profile, events = copy.deepcopy(self.profile), copy.deepcopy(self.events[:1])
        cache = profile["cache"]
        cache["path"] = cache["identity"]["canonical"] = "/sample/other-cache"
        events[0]["cache_read"] = read(cache)
        self.assertEqual(verify_evidence(profile, events, self.cache_reads[:1], first_only=True)["phase"], "first")
        with self.assertRaisesRegex(policy.PolicyError, "different cache path"):
            policy.propose_first(**self.inputs(profile, events, self.cache_reads[:1]))

    def test_valid_relaxed_schedule_cannot_reuse_first_approval(self):
        authority = self.approve_first()
        profile, events = copy.deepcopy(self.profile), copy.deepcopy(self.events)
        profile["schedule"]["gates"]["closure"] += 1000
        events[-1]["after"]["utc_ns"] += 200
        with self.assertRaises(EvidenceError):
            verify_evidence(self.profile, events, self.cache_reads)
        self.assertEqual(verify_evidence(profile, events, self.cache_reads)["phase"], "through_close")
        with self.assertRaises(policy.PolicyError):
            policy.check(**self.inputs(profile, events, self.cache_reads), **authority)
