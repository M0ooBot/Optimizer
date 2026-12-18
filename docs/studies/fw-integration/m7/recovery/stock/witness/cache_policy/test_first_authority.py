
"""Synthetic authority and rollback controls. No file, process or operational adapter."""
import hashlib
import unittest

import first_authority as authority

OWNER = "a" * 64
REF = "b" * 64
BOOT = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
OTHER_BOOT = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
ATTEMPT = "c" * 64
SEARCH = b"synthetic independent search commitment"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def at(utc, mono):
    return {"utc_ns": utc, "monotonic_before_ns": mono, "monotonic_after_ns": mono + 1}


def objects(attempt, raws):
    return {key: authority.Artifact(digest(f"{attempt}:{key}".encode()), data) for key, data in raws.items()}


class FakeAuthority:
    """Synthetic model of the external atomic head, history and immutable object store."""

    def __init__(self, reference=REF):
        self.latest = authority.Head(OWNER, reference, 0, authority.ZERO)
        self.history = ()
        self.objects = {}
        self.transactions = 0

    def compare_and_append(self, expected, raw, artifacts):
        if expected != self.latest or any(x.object_id in self.objects for x in artifacts.values()):
            raise authority.AuthorityError("external atomic conflict")
        self.history = (*self.history, raw)
        self.objects.update({x.object_id: x for x in artifacts.values()})
        self.latest = authority.Head(OWNER, expected.reference_sha256, expected.sequence + 1, digest(raw))
        self.transactions += 1
        return self.latest

    def append(self, kind, clock, artifacts=None, *, boot=BOOT, attempt=ATTEMPT, search=SEARCH,
               history=None, trusted=None):
        return authority.append(self, self.history if history is None else history,
                                self.latest if trusted is None else trusted, authority_id=OWNER,
                                reference_sha256=self.latest.reference_sha256, boot_id=boot, attempt_id=attempt,
                                kind=kind, clock=clock, search_reference_sha256=digest(search), artifacts=artifacts or {})

    def current(self):
        return authority.verify_history(self.history, self.latest, authority_id=OWNER,
                                        reference_sha256=self.latest.reference_sha256)


def captured(attempt=ATTEMPT):
    return objects(attempt, {**{name: name.encode() for name in authority.CAPTURE}, "search_reference": SEARCH})


class FirstAuthorityTests(unittest.TestCase):
    def test_stale_writer_and_pending_claim_prevent_second_attempt(self):
        backend = FakeAuthority()
        old = backend.latest
        backend.append("claimed", at(1, 1))
        with self.assertRaisesRegex(authority.AuthorityError, "external atomic conflict"):
            backend.append("claimed", at(2, 2), history=(), trusted=old, attempt="d" * 64)
        with self.assertRaisesRegex(authority.AuthorityError, "already claimed"):
            backend.append("claimed", at(2, 2), attempt="d" * 64)
        self.assertEqual(backend.transactions, 1)
        self.assertEqual(set(backend.current()[BOOT]), {"claimed"})

    def test_held_partial_bytes_stay_and_boot_cannot_reenroll(self):
        backend = FakeAuthority()
        backend.append("claimed", at(1, 1))
        partial = objects(ATTEMPT, {"manifest": b"", "failure": b"synthetic incomplete capture"})
        backend.append("held", at(2, 3), partial)
        authority.reopen(backend.current()[BOOT]["held"], partial)
        with self.assertRaisesRegex(authority.AuthorityError, "already claimed"):
            backend.append("claimed", at(3, 5), attempt="d" * 64)
        with self.assertRaisesRegex(authority.AuthorityError, "closed first attempt"):
            backend.append("retained", at(3, 5), captured("d" * 64))

    def test_independent_head_detects_deletion_reorder_and_replacement(self):
        backend = FakeAuthority()
        backend.append("claimed", at(1, 1))
        backend.append("retained", at(2, 3), captured())
        for bad in (backend.history[:1], tuple(reversed(backend.history)),
                    backend.history[:1] + (backend.history[1].replace(b"retained", b"held"),)):
            with self.subTest(records=len(bad)):
                with self.assertRaises(authority.AuthorityError):
                    authority.verify_history(bad, backend.latest, authority_id=OWNER, reference_sha256=REF)

    def test_protected_reopen_denies_alias_and_changed_bytes(self):
        backend = FakeAuthority()
        backend.append("claimed", at(1, 1))
        initial = captured()
        aliased = {**initial, "manifest": initial["profile"]}
        with self.assertRaisesRegex(authority.AuthorityError, "duplicate protected object identity"):
            backend.append("retained", at(2, 3), aliased)
        backend.append("retained", at(2, 3), initial)
        for replacement in (authority.Artifact("e" * 64, initial["manifest"].raw),
                            authority.Artifact(initial["manifest"].object_id, b"different")):
            with self.assertRaisesRegex(authority.AuthorityError, "aliased or changed"):
                authority.reopen(backend.current()[BOOT]["retained"], {**initial, "manifest": replacement})


    def test_independent_approval_cannot_be_reused_for_another_boot(self):
        backend = FakeAuthority()
        proof = {"approval": b"one approval", "decision": b"one independent decision"}
        backend.append("claimed", at(1, 1))
        backend.append("retained", at(2, 3), captured())
        backend.append("approved", at(3, 5), objects(ATTEMPT, proof))
        second = "d" * 64
        backend.append("claimed", at(4, 1), boot=OTHER_BOOT, attempt=second)
        backend.append("retained", at(5, 3), captured(second), boot=OTHER_BOOT, attempt=second)
        with self.assertRaisesRegex(authority.AuthorityError, "independent approval reused"):
            backend.append("approved", at(6, 5), objects(second, proof), boot=OTHER_BOOT, attempt=second)
        self.assertNotIn("approved", backend.current()[OTHER_BOOT])

    def test_no_approval_without_complete_retention_and_distinct_time(self):
        backend = FakeAuthority()
        backend.append("claimed", at(100, 500))
        proof = objects(ATTEMPT, {"approval": b"unique approval", "decision": b"unique decision"})
        with self.assertRaisesRegex(authority.AuthorityError, "lacks a retained"):
            backend.append("approved", at(110, 510), proof)
        with self.assertRaisesRegex(authority.AuthorityError, "chronology is reversed"):
            backend.append("retained", at(100, 500), captured())
        backend.append("retained", at(120, 520), captured())
        backend.append("approved", at(121, 522), proof)
        self.assertEqual(backend.transactions, 3)
