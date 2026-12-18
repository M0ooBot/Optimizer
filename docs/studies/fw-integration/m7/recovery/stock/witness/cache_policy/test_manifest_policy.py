
"""Synthetic manifests and verifier stand-ins; no external process or evidence access."""
import copy
import json
import stat
import unittest
from unittest.mock import patch

import manifest_policy as policy
from test_first_authority import ATTEMPT, OWNER, FakeAuthority, at, digest, objects

OLD = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
NEW = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
THIRD = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"


def pinned(value):
    raw = policy.canonical(value)
    return policy.Pinned(raw, policy._sha(raw))


def synthetic(boot=OLD):
    return {"schema": policy.MANIFEST_SCHEMA, "status": "identified_static",
            "identity": {"arch": "x86_64", "kernel": "example", "os_release": "example",
                         "boot_id": boot, "utc_before_ns": 110, "utc_after_ns": 120,
                         "monotonic_before_ns": 504, "monotonic_after_ns": 510},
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


def fake_evidence(profile, events, cache_reads, *, reference, search_reference, first_only, pre_dispatch_only):
    phase = "first" if first_only else "pre_dispatch" if pre_dispatch_only else "through_close"
    gates = ["initial", "pre_dispatch", "post_wait", "closure"][:{"first": 1, "pre_dispatch": 2, "through_close": 4}[phase]]
    if [row["gate"] for row in events] != gates or len(cache_reads) != len(events) or not all(cache_reads):
        raise ValueError("synthetic missing or changed open-file evidence")
    digest = lambda data: policy._sha(policy.canonical(data))
    return {"boot_id": profile["boot_id"], "scope_sha256": digest(profile["namespaces"]),
            "cache_sha256": policy.CACHE_SHA256, "cache_stamp": profile["cache"]["identity"]["stamp"],
            "mapping_sha256": digest(profile["mappings"]), "search_sha256": digest(profile["search"]),
            "gates": gates, "phase": phase}



def journal_args(backend):
    return {"history": backend.history, "trusted_head": backend.latest, "authority_id": OWNER}


def claim_first(sample, backend=None):
    backend = backend or FakeAuthority(policy.REFERENCE_SHA256)
    low = json.loads(sample["events"].raw)[0]["before"]
    backend.append("claimed", at(low["utc_ns"] - 1, low["monotonic_before_ns"] - 2),
                   boot=sample["expected_boot"], search=sample["search_reference"].raw)
    return backend


def retain_first(sample, *, approve=True):
    backend = claim_first(sample)
    first_raw = policy.propose_first(**sample, **journal_args(backend))
    raw_map = {key: sample[key].raw for key in ("manifest", "observation", "search_reference")}
    raw_map.update(profile=sample["evidence_profile"].raw, initial_events=sample["events"].raw,
                   initial_cache=sample["cache_reads"][0], first_observation=first_raw)
    original = objects(ATTEMPT, raw_map)
    high = json.loads(sample["events"].raw)[0]["after"]
    keep_clock = at(high["utc_ns"] + 1, high["monotonic_after_ns"] + 1)
    subject = {"boot": sample["expected_boot"], "search": sample["search_reference"].raw}
    backend.append("retained", keep_clock, original, **subject)
    decision = (f"synthetic independent decision for {sample['expected_boot']}").encode()
    if approve:
        approval_clock = at(keep_clock["utc_ns"] + 1, keep_clock["monotonic_after_ns"] + 1)
        approval = pinned({"schema": policy.APPROVAL_SCHEMA, "boot_id": sample["expected_boot"],
                           "first_observation_sha256": digest(first_raw), "decision_sha256": digest(decision),
                           "approval_clock": approval_clock})
        authorized = objects(ATTEMPT, {"approval": approval.raw, "decision": decision})
        backend.append("approved", approval_clock, authorized, **subject)
        original.update(authorized)
    return backend, {"reopened": original, "decision_sha256": digest(decision), **journal_args(backend)}


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.history = pinned(synthetic())
        self.addCleanup(patch.stopall)
        patch.multiple(policy, REFERENCE_SHA256=self.history.sha256, REFERENCE_BYTES=len(self.history.raw),
                       _verify_evidence=fake_evidence).start()

    def inputs(self, current, *, phase="first", profile=None, gates=None):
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
            gates = ["initial", "pre_dispatch", "post_wait", "closure"][:{"first": 1, "pre": 2, "all": 4}[phase]]
        rows = [{"gate": gate, "before": at(109 + i*30, 501 + i*20),
                 "after": at(121 + i*30, 512 + i*20)} for i, gate in enumerate(gates)]
        events = pinned(rows)
        observation = pinned({"schema": policy.OBSERVATION_SCHEMA, "boot_id": boot,
                              "collector_sha256": policy.COLLECTOR_SHA256, "manifest_sha256": observed.sha256,
                              "profile_sha256": approved.sha256, "initial_event_sha256": pinned(rows[:1]).sha256})
        return {"reference_raw": self.history.raw, "manifest": observed, "observation": observation,
                "evidence_profile": approved, "events": events, "cache_reads": [b"synthetic"]*len(gates),
                "search_reference": pinned({"study": "synthetic independent commitment"}), "expected_boot": boot}

    def propose(self, inputs, backend=None):
        if backend is None:
            backend = claim_first(inputs)
        return policy.propose_first(**inputs, **journal_args(backend))

    @staticmethod
    def replacement(boot=NEW):
        data = synthetic(boot)
        for i in (1, 7, 8):
            stamp(data)[i] += 1
        return data


    def test_exact_input_supported_in_each_explicit_phase(self):
        sample = synthetic()
        backend, binding = retain_first(self.inputs(sample))
        for phase, options, status in (("first", {"first_only": True}, "verified_initial"),
                                       ("pre", {"pre_dispatch_only": True}, "verified_pre_dispatch"),
                                       ("all", {}, "verified_through_closure")):
            with self.subTest(phase=phase):
                result = policy.check(**self.inputs(sample, phase=phase), **binding, **options)
                self.assertEqual(result["status"], status)
                self.assertEqual(result["authority_state_sha256"], backend.latest.sha256)
        with self.assertRaisesRegex(policy.PolicyError, "already recorded"):
            self.propose(self.inputs(sample), backend)

    def test_three_fields_on_distinct_boot_require_retained_approval(self):
        sample = self.replacement()
        _, pending = retain_first(self.inputs(sample), approve=False)
        with self.assertRaisesRegex(policy.PolicyError, "missing approved first observation"):
            policy.check(**self.inputs(sample), **pending, first_only=True)
        _, approved = retain_first(self.inputs(sample))
        self.assertEqual(policy.check(**self.inputs(sample), **approved, first_only=True)["status"], "verified_initial")
        first = json.loads(approved["reopened"]["first_observation"].raw)
        self.assertEqual(set(first["observed_triple"]), {"inode", "mtime_ns", "ctime_ns"})

    def test_resealed_monotonic_999999_rejected_at_initial_and_close(self):
        for phase, options in (("first", {"first_only": True}), ("all", {})):
            with self.subTest(phase=phase):
                original = self.replacement()
                _, binding = retain_first(self.inputs(original))
                replaced = copy.deepcopy(original)
                replaced["identity"].update(monotonic_before_ns=999999, monotonic_after_ns=1000000)
                with self.assertRaisesRegex(policy.PolicyError, "outside the original initial observation bracket"):
                    policy.check(**self.inputs(replaced, phase=phase), **binding, **options)

    def test_resealed_clocks_still_inside_original_bracket_cannot_replace_raw_bytes(self):
        original = self.replacement()
        _, binding = retain_first(self.inputs(original))
        other = copy.deepcopy(original)
        other["identity"]["monotonic_before_ns"] += 1
        with self.assertRaisesRegex(policy.PolicyError, "original manifest, observation"):
            policy.check(**self.inputs(other, phase="all"), **binding)

    def test_same_boot_replacement_at_first_and_after_recording(self):
        with self.assertRaisesRegex(policy.PolicyError, "same-boot cache replacement"):
            self.propose(self.inputs(self.replacement(OLD)))
        sample = self.replacement()
        _, binding = retain_first(self.inputs(sample))
        stamp(sample)[1] += 1
        with self.assertRaisesRegex(policy.PolicyError, "original manifest"):
            policy.check(**self.inputs(sample), **binding, first_only=True)


    def test_changed_content_metadata_or_non_cache_roles(self):
        for alter in (lambda row: row["roles"][policy.CACHE_PATH]["file"].update(sha256="0"*64),
                      lambda row: stamp(row).__setitem__(0, 43),
                      lambda row: row["roles"].update(extra={"absent": True}),
                      lambda row: row["roles"]["test-tool"]["file"].update(uid=False),
                      lambda row: row["identity"].update(kernel="unexpected"),
                      lambda row: row["include_directory_aliases_not_traversed"].update({"alias-one": "different"})):
            with self.subTest(change=alter):
                sample = self.replacement()
                alter(sample)
                with self.assertRaises(policy.PolicyError):
                    self.propose(self.inputs(sample))

    def test_missing_reopened_bytes_or_incomplete_gates(self):
        sample = self.replacement()
        _, binding = retain_first(self.inputs(sample))
        broken = {**binding, "reopened": {k: v for k, v in binding["reopened"].items() if k != "manifest"}}
        with self.assertRaisesRegex(policy.PolicyError, "missing original protected"):
            policy.check(**self.inputs(sample), **broken, first_only=True)
        with self.assertRaisesRegex(policy.PolicyError, "missing or changed open-file"):
            policy.check(**self.inputs(sample), **binding)

    def test_stale_or_substituted_decision_denied(self):
        sample = self.replacement()
        _, binding = retain_first(self.inputs(sample))
        binding["decision_sha256"] = "e" * 64
        with self.assertRaisesRegex(policy.PolicyError, "approval is stale"):
            policy.check(**self.inputs(sample), **binding, first_only=True)

    def test_independent_search_pin_and_exact_cache_path(self):
        sample = self.replacement()
        args = self.inputs(sample)
        backend = claim_first(args)
        args["search_reference"] = pinned({"study": "injected profile commitment"})
        with self.assertRaisesRegex(policy.PolicyError, "substituted independently anchored search"):
            self.propose(args, backend)
        profile = json.loads(self.inputs(sample)["evidence_profile"].raw)
        profile["cache"]["path"] = "/synthetic/cache"
        with self.assertRaisesRegex(policy.PolicyError, "different cache path"):
            self.propose(self.inputs(sample, profile=profile))

    def test_relaxed_deadline_or_independent_initial_event_cannot_replace_original(self):
        sample = self.replacement()
        _, binding = retain_first(self.inputs(sample))
        profile = json.loads(self.inputs(sample)["evidence_profile"].raw)
        profile["schedule"]["gates"]["closure"] += 10
        with self.assertRaisesRegex(policy.PolicyError, "original manifest, observation"):
            policy.check(**self.inputs(sample, profile=profile), **binding, first_only=True)
        args = self.inputs(sample, phase="all")
        rows = json.loads(args["events"].raw)
        rows[0]["observation"] = "different same-boot event"
        args["events"] = pinned(rows)
        original = json.loads(args["observation"].raw)
        original["initial_event_sha256"] = pinned(rows[:1]).sha256
        args["observation"] = pinned(original)
        with self.assertRaisesRegex(policy.PolicyError, "original manifest, observation or initial gate"):
            policy.check(**args, **binding)


    def test_manifest_and_observation_original_pin_required(self):
        args = self.inputs(self.replacement())
        raw = b'{"schema":"first","schema":"second"}'
        with self.assertRaisesRegex(policy.PolicyError, "duplicate JSON key"):
            self.propose({**args, "manifest": policy.Pinned(raw, digest(raw))})
        with self.assertRaisesRegex(policy.PolicyError, "wrong raw input digest"):
            self.propose({**args, "manifest": policy.Pinned(raw, "0"*64)})
        original = json.loads(args["observation"].raw)
        original["collector_sha256"] = "b"*64
        with self.assertRaisesRegex(policy.PolicyError, "source or initial evidence join"):
            self.propose({**args, "observation": pinned(original)})

    def test_initial_observation_requires_earlier_exclusive_claim(self):
        args = self.inputs(self.replacement())
        backend = FakeAuthority(policy.REFERENCE_SHA256)
        with self.assertRaisesRegex(policy.PolicyError, "missing exclusive claim"):
            self.propose(args, backend)
        backend.append("claimed", at(110, 510), boot=args["expected_boot"], search=args["search_reference"].raw)
        with self.assertRaisesRegex(policy.PolicyError, "predates exclusive"):
            self.propose(args, backend)

    def test_preserved_cache_bytes_required_through_close(self):
        sample = self.replacement()
        _, binding = retain_first(self.inputs(sample))
        args = self.inputs(sample, phase="all")
        args["cache_reads"][-1] = b""
        with self.assertRaisesRegex(policy.PolicyError, "missing or changed open-file"):
            policy.check(**args, **binding)
