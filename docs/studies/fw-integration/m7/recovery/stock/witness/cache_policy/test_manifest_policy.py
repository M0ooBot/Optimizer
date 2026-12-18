
"""Synthetic manifests and verifier stand-ins; no external process or evidence access."""
import copy
import json
import stat
import unittest
from unittest.mock import patch

import manifest_policy as policy

OLD = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
NEW = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
THIRD = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
DECISION = "d" * 64


def pinned(value):
    raw = policy.canonical(value)
    return policy.Pinned(raw, policy._sha(raw))


def synthetic(boot=OLD):
    return {"schema": policy.MANIFEST_SCHEMA, "status": "identified_static",
            "identity": {"arch": "x86_64", "kernel": "example", "os_release": "example",
                         "boot_id": boot, "utc_before_ns": 110, "utc_after_ns": 120,
                         "monotonic_before_ns": 15, "monotonic_after_ns": 25},
            "driver_version_slot": "test", "package_status_file": {"bytes": 1},
            "roles": {policy.CACHE_PATH: {"canonical": policy.CACHE_PATH, "links": [], "elf": None,
                "package_matches": [], "file": {"stamp": [42, 8, stat.S_IFREG | 0o644, 0, 0, 1,
                                                            policy.CACHE_BYTES, 101, 102],
                    "sha256": policy.CACHE_SHA256, "md5": "f" * 32}},
                "test-tool": {"file": {"uid": 0}, "links": [{"alias": "tool-alias"}]}},
            "header_sets": {"headers": {"sample": {"bytes": 3}}}, "header_owners": {"sample": ["pkg"]},
            "include_directory_aliases_not_traversed": {"alias-one": "test", "alias-two": "test"},
            "unresolved": {}, "package_indexes": {"pkg": {"version": "test"}}, "files_read": 11, "bytes_read": 100}


def stamp(doc):
    return doc["roles"][policy.CACHE_PATH]["file"]["stamp"]


def fake_evidence(profile, events, cache_reads, *, first_only):
    gates = ["initial"] if first_only else ["initial", "pre_dispatch", "post_wait", "closure"]
    if [row["gate"] for row in events] != gates or len(cache_reads) != len(events) or not all(cache_reads):
        raise ValueError("synthetic missing or changed open-file evidence")
    digest = lambda data: policy._sha(policy.canonical(data))
    return {"boot_id": profile["boot_id"], "scope_sha256": digest(profile["namespaces"]),
            "cache_sha256": policy.CACHE_SHA256, "cache_stamp": profile["cache"]["identity"]["stamp"],
            "mapping_sha256": digest(profile["mappings"]), "search_sha256": digest(profile["search"]),
            "gates": gates, "phase": "first" if first_only else "through_close"}


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.history = pinned(synthetic())
        self.addCleanup(patch.stopall)
        patch.multiple(policy, REFERENCE_SHA256=self.history.sha256, REFERENCE_BYTES=len(self.history.raw),
                       _verify_evidence=fake_evidence).start()

    def registry(self, *rows):
        return pinned({"schema": policy.REGISTRY_SCHEMA, "reference_sha256": self.history.sha256, "entries": list(rows)})

    def inputs(self, current, *, first=True, profile=None, gates=None):
        observed = pinned(current)
        boot = current["identity"]["boot_id"]
        if profile is None:
            profile = {"boot_id": boot, "source_sha256": "e"*64, "namespaces": {"mnt": "sample"},
                       "mounts": [], "cache": {"path": policy.CACHE_PATH, "sha256": policy.CACHE_SHA256,
                           "identity": {"canonical": policy.CACHE_PATH, "mount_id": 7, "stamp": stamp(current), "links": []}},
                       "mappings": {}, "targets": {}, "search": {},
                       "schedule": {"not_before_utc_ns": 100, "gates": {
                           "initial": 150, "pre_dispatch": 200, "post_wait": 300, "closure": 400}}}
        approved = pinned(profile)
        if gates is None:
            gates = ["initial"] if first else ["initial", "pre_dispatch", "post_wait", "closure"]
        events = pinned([{"gate": gate} for gate in gates])
        observation = pinned({"schema": policy.OBSERVATION_SCHEMA, "boot_id": boot,
                              "collector_sha256": policy.COLLECTOR_SHA256, "manifest_sha256": observed.sha256,
                              "profile_sha256": approved.sha256, "events_sha256": events.sha256})
        return {"reference_raw": self.history.raw, "manifest": observed, "observation": observation,
                "evidence_profile": approved, "events": events, "cache_reads": [b"synthetic"]*len(gates),
                "expected_boot": boot}

    def establish(self, sample, *, approved=True):
        args = self.inputs(sample)
        first_raw = policy.propose_first(**args, registry=self.registry())
        first = policy.Pinned(first_raw, policy._sha(first_raw))
        boot = args["expected_boot"]
        approval = None
        if json.loads(first_raw)["exception_required"] and approved:
            approval = pinned({"schema": policy.APPROVAL_SCHEMA, "boot_id": boot,
                               "first_observation_sha256": first.sha256, "decision_sha256": DECISION})
        row = {"boot_id": boot, "first_observation_sha256": first.sha256,
               "approval_sha256": approval.sha256 if approval else None}
        return row, {"first_observation": first, "registry": self.registry(row),
                     "approval": approval, "decision_sha256": DECISION if approval else None}

    @staticmethod
    def replacement(boot=NEW):
        data = synthetic(boot)
        for i in (1, 7, 8):
            stamp(data)[i] += 1
        return data


    def test_exact_input_and_repeated_first(self):
        sample = synthetic()
        _, binding = self.establish(sample)
        self.assertEqual(policy.check(**self.inputs(sample, first=False), **binding)["status"],
                         "verified_through_closure")
        with self.assertRaisesRegex(policy.PolicyError, "already recorded"):
            policy.propose_first(**self.inputs(sample), registry=binding["registry"])

    def test_three_fields_on_distinct_boot_requires_independent_approval(self):
        sample = self.replacement()
        _, pending = self.establish(sample, approved=False)
        with self.assertRaisesRegex(policy.PolicyError, "approval missing"):
            policy.check(**self.inputs(sample), **pending, first_only=True)
        row, approved = self.establish(sample)
        result = policy.check(**self.inputs(sample), **approved, first_only=True)
        self.assertEqual(result["approval_sha256"], row["approval_sha256"])
        first = json.loads(approved["first_observation"].raw)
        self.assertEqual(set(first["observed_triple"]), {"inode", "mtime_ns", "ctime_ns"})

    def test_same_boot_replacement_at_first_and_after_recording(self):
        with self.assertRaisesRegex(policy.PolicyError, "same-boot cache replacement"):
            policy.propose_first(**self.inputs(self.replacement(OLD)), registry=self.registry())
        sample = self.replacement()
        _, binding = self.establish(sample)
        stamp(sample)[1] += 1
        with self.assertRaisesRegex(policy.PolicyError, "cache identity"):
            policy.check(**self.inputs(sample), **binding, first_only=True)

    def test_changed_bytes_or_other_stat_fields(self):
        sample = self.replacement()
        sample["roles"][policy.CACHE_PATH]["file"]["sha256"] = "0"*64
        with self.assertRaisesRegex(policy.PolicyError, "cache size, hash"):
            policy.propose_first(**self.inputs(sample), registry=self.registry())
        for idx in (0, 2, 4, 6):
            with self.subTest(index=idx):
                sample = self.replacement()
                stamp(sample)[idx] += 1
                with self.assertRaises(policy.PolicyError):
                    policy.propose_first(**self.inputs(sample), registry=self.registry())

    def test_role_alias_platform_and_typed_extra_drift(self):
        for alter in (lambda row: row["roles"].update({"extra": {"absent": True}}),
                      lambda row: row["roles"]["test-tool"]["file"].update(uid=False),
                      lambda row: row["identity"].update(kernel="unexpected"),
                      lambda row: row["include_directory_aliases_not_traversed"].update({"alias-one": "different"})):
            with self.subTest(alter=alter):
                sample = synthetic(NEW)
                alter(sample)
                with self.assertRaisesRegex(policy.PolicyError, "difference outside"):
                    policy.propose_first(**self.inputs(sample), registry=self.registry())

    def test_missing_evidence_and_bad_registry(self):
        sample = synthetic()
        _, binding = self.establish(sample)
        with self.assertRaisesRegex(policy.PolicyError, "missing or changed open-file"):
            policy.check(**self.inputs(sample, first=False, gates=["initial"]), **binding)
        binding["registry"] = self.registry()
        with self.assertRaisesRegex(policy.PolicyError, "no independently recorded"):
            policy.check(**self.inputs(sample), **binding, first_only=True)


    def test_stale_cross_boot_approval_and_conflicting_entries(self):
        old, earlier = self.establish(self.replacement())
        row, current = self.establish(self.replacement(THIRD))
        row["approval_sha256"] = earlier["approval"].sha256
        current["approval"] = earlier["approval"]
        current["registry"] = self.registry(row)
        with self.assertRaisesRegex(policy.PolicyError, "stale, changed or bound to another boot"):
            policy.check(**self.inputs(self.replacement(THIRD)), **current, first_only=True)
        current["registry"] = self.registry(old, row)
        with self.assertRaisesRegex(policy.PolicyError, "repeated, conflicting"):
            policy.check(**self.inputs(self.replacement(THIRD)), **current, first_only=True)

    def test_source_pin_and_aliased_cache_rejected(self):
        sample = self.replacement()
        args = self.inputs(sample)
        envelope = json.loads(args["observation"].raw)
        envelope["collector_sha256"] = "b"*64
        args["observation"] = pinned(envelope)
        with self.assertRaisesRegex(policy.PolicyError, "source or evidence join"):
            policy.propose_first(**args, registry=self.registry())
        profile = json.loads(self.inputs(sample)["evidence_profile"].raw)
        profile["cache"]["path"] = "/synthetic/cache"
        with self.assertRaisesRegex(policy.PolicyError, "different cache path"):
            policy.propose_first(**self.inputs(sample, profile=profile), registry=self.registry())

    def test_stale_manifest_and_relaxed_schedule(self):
        sample = self.replacement()
        _, binding = self.establish(sample)
        stale = copy.deepcopy(sample)
        stale["identity"]["utc_before_ns"] -= 20
        with self.assertRaisesRegex(policy.PolicyError, "initial clock window"):
            policy.check(**self.inputs(stale), **binding, first_only=True)
        profile = json.loads(self.inputs(sample)["evidence_profile"].raw)
        profile["schedule"]["gates"]["closure"] += 10
        with self.assertRaisesRegex(policy.PolicyError, "mapping or search changed"):
            policy.check(**self.inputs(sample, profile=profile), **binding, first_only=True)

    def test_cross_wired_file_identity_or_boot(self):
        sample = self.replacement()
        profile = json.loads(self.inputs(sample)["evidence_profile"].raw)
        profile["cache"]["identity"]["stamp"][1] += 1
        with self.assertRaisesRegex(policy.PolicyError, "boot, object or gate set"):
            policy.propose_first(**self.inputs(sample, profile=profile), registry=self.registry())
        profile["cache"]["identity"]["stamp"] = stamp(sample)
        profile["boot_id"] = THIRD
        with self.assertRaisesRegex(policy.PolicyError, "boot, object or gate set"):
            policy.propose_first(**self.inputs(sample, profile=profile), registry=self.registry())

    def test_available_bytes_fail_if_read_changes(self):
        sample = self.replacement()
        _, binding = self.establish(sample)
        args = self.inputs(sample, first=False)
        args["cache_reads"][-1] = b""
        with self.assertRaisesRegex(policy.PolicyError, "missing or changed open-file"):
            policy.check(**args, **binding)

    def test_closure_cannot_replace_approved_initial_event(self):
        sample = self.replacement()
        _, binding = self.establish(sample)
        args = self.inputs(sample, first=False)
        events = json.loads(args["events"].raw)
        events[0]["observation"] = "different initial event at same boot"
        args["events"] = pinned(events)
        original = json.loads(args["observation"].raw)
        original["events_sha256"] = args["events"].sha256
        args["observation"] = pinned(original)
        with self.assertRaisesRegex(policy.PolicyError, "original initial event differs"):
            policy.check(**args, **binding)

    def test_duplicate_keys_and_false_pin(self):
        sample = self.replacement()
        args = self.inputs(sample)
        duplicate = b'{"schema":"first","schema":"second"}'
        args["manifest"] = policy.Pinned(duplicate, policy._sha(duplicate))
        with self.assertRaisesRegex(policy.PolicyError, "duplicate JSON key"):
            policy.propose_first(**args, registry=self.registry())
        args["manifest"] = policy.Pinned(duplicate, "0"*64)
        with self.assertRaisesRegex(policy.PolicyError, "wrong raw input digest"):
            policy.propose_first(**args, registry=self.registry())
