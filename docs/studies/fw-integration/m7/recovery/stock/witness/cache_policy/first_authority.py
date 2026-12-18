"""Study-only first-boot journal.

The caller obtains the latest head independently of the reopened journal. A
digest of a supplied snapshot alone gives no freshness. An external authority
must protect immutable original objects and their native identities, detect
path aliases and replacements, and atomically commit objects, the new journal
entry and the independent head. Clock and decision provenance also belong to
independent observation. This module supplies no live storage adapter.
"""
from dataclasses import dataclass
import hashlib
import json
import re
from typing import Protocol

SCHEMA = "fw-m7-ui2-cache-authority-event-v1"
ZERO = "0" * 64
CAPTURE = frozenset(("manifest", "observation", "profile", "initial_events", "initial_cache",
                     "first_observation", "search_reference"))
APPROVAL = frozenset(("approval", "decision"))


class AuthorityError(ValueError):
    """The first-boot history or custody is incomplete or conflicting."""


@dataclass(frozen=True)
class Head:
    authority_id: str
    reference_sha256: str
    sequence: int
    sha256: str


@dataclass(frozen=True)
class Artifact:
    """Bytes from one protected open and its stable native storage object ID."""

    object_id: str
    raw: bytes


class AtomicAuthority(Protocol):
    def compare_and_append(self, expected: Head, record: bytes, artifacts: dict[str, Artifact]) -> Head:
        """Atomically preserve raw objects, append the event and advance the independent head."""


def _require(test, message):
    if not test:
        raise AuthorityError(message)


def _hex(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _boot(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", value) is not None


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _canonical(record):
    return (json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def _fields(record, keys):
    _require(type(record) is dict and set(record) == set(keys.split()), "wrong authority record fields")


def _clock(row):
    _fields(row, "utc_ns monotonic_before_ns monotonic_after_ns")
    a, b, c = (row[k] for k in ("utc_ns", "monotonic_before_ns", "monotonic_after_ns"))
    _require(type(a) is type(b) is type(c) is int and 0 < a and 0 < b <= c, "invalid authority clock")


def _later(previous, current):
    _require(previous["utc_ns"] <= current["utc_ns"]
             and previous["monotonic_after_ns"] <= current["monotonic_before_ns"], "authority chronology is reversed")


def _descriptor(artifact):
    _require(type(artifact) is Artifact and _hex(artifact.object_id)
             and type(artifact.raw) is bytes, "missing protected original object")
    return {"object_id": artifact.object_id, "sha256": _sha(artifact.raw)}


def _unique(pairs):
    row = {}
    for key, value in pairs:
        _require(key not in row, "duplicate authority JSON key")
        row[key] = value
    return row


def _read(raw):
    _require(type(raw) is bytes, "authority record must be original bytes")
    try:
        row = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        _require(_canonical(row) == raw, "authority record is not canonical")
    except (UnicodeError, ValueError, TypeError) as exc:
        raise AuthorityError(f"invalid authority record: {exc}") from exc
    return row


def _record_artifacts(items, object_ids):
    _require(type(items) is dict, "wrong authority artifact roster")
    for row in items.values():
        _fields(row, "object_id sha256")
        _require(_hex(row["object_id"]) and _hex(row["sha256"]) and row["object_id"] not in object_ids,
                 "aliased, replaced or duplicate protected object identity")
        object_ids.add(row["object_id"])


def verify_history(records, trusted_latest, *, authority_id, reference_sha256):
    """Reopen a journal against the latest head supplied by independent external custody."""
    head = trusted_latest
    _require(type(head) is Head and _hex(authority_id) and _hex(reference_sha256)
             and head.authority_id == authority_id and head.reference_sha256 == reference_sha256
             and _hex(head.sha256) and type(head.sequence) is int and head.sequence >= 0
             and type(records) is tuple and len(records) == head.sequence, "untrusted or stale authority head")
    boots, attempts, object_ids, approval_digests = {}, set(), set(), set()
    previous = ZERO
    for sequence, raw in enumerate(records, 1):
        row = _read(raw)
        _fields(row, "schema authority_id reference_sha256 sequence previous_sha256 boot_id attempt_id kind clock artifacts search_reference_sha256")
        _require(row["schema"] == SCHEMA and row["authority_id"] == authority_id
                 and row["reference_sha256"] == reference_sha256 and type(row["sequence"]) is int
                 and row["sequence"] == sequence and row["previous_sha256"] == previous,
                 "journal chain changed, reordered or replaced")
        boot, attempt, kind, items = (row[k] for k in ("boot_id", "attempt_id", "kind", "artifacts"))
        _require(_boot(boot) and _hex(attempt) and _hex(row["search_reference_sha256"]), "invalid authority attempt identity")
        _clock(row["clock"])
        _record_artifacts(items, object_ids)
        if kind == "claimed":
            _require(boot not in boots and attempt not in attempts and not items,
                     "boot already claimed or attempt reused")
            attempts.add(attempt)
            boots[boot] = {"claimed": row}
        else:
            state = boots.get(boot)
            _require(state is not None and state["claimed"]["attempt_id"] == attempt
                     and state["claimed"]["search_reference_sha256"] == row["search_reference_sha256"]
                     and "held" not in state and "approved" not in state, "stale, conflicting or closed first attempt")
            _later(state.get("retained", state["claimed"])["clock"], row["clock"])
            _advance(state, row, approval_digests)
        previous = _sha(raw)
    _require(previous == head.sha256, "journal differs from the independently anchored latest head")
    return boots


def _advance(state, row, approval_digests):
    kind, items = row["kind"], row["artifacts"]
    if kind == "retained":
        _require("retained" not in state and set(items) == CAPTURE
                 and items["search_reference"]["sha256"] == row["search_reference_sha256"],
                 "second first record or missing exact original inputs")
    elif kind == "held":
        allowed = {"failure"} if "retained" in state else CAPTURE | {"failure"}
        _require("failure" in items and set(items) <= allowed, "held attempt lacks its original failure")
        if "search_reference" in items:
            _require(items["search_reference"]["sha256"] == row["search_reference_sha256"],
                     "held attempt substituted independent search commitment")
    elif kind == "approved":
        _require("retained" in state and set(items) == APPROVAL, "approval lacks a retained first observation")
        digests = {item["sha256"] for item in items.values()}
        _require(len(digests) == len(APPROVAL) and not digests & approval_digests, "independent approval reused")
        approval_digests.update(digests)
    else:
        raise AuthorityError("unknown authority transition")
    state[kind] = row


def append(authority, records, trusted_latest, *, authority_id, reference_sha256, boot_id, attempt_id, kind,
           clock, search_reference_sha256, artifacts):
    """Validate one proposed transition, then call the external atomic authority once."""
    verify_history(records, trusted_latest, authority_id=authority_id, reference_sha256=reference_sha256)
    _require(type(artifacts) is dict, "missing exact original artifacts")
    artifacts = dict(artifacts)
    sequence = trusted_latest.sequence + 1
    raw = _canonical({"schema": SCHEMA, "authority_id": authority_id, "reference_sha256": reference_sha256,
                      "sequence": sequence, "previous_sha256": trusted_latest.sha256,
                      "boot_id": boot_id, "attempt_id": attempt_id, "kind": kind, "clock": clock,
                      "search_reference_sha256": search_reference_sha256,
                      "artifacts": {name: _descriptor(value) for name, value in artifacts.items()}})
    next_head = Head(authority_id, reference_sha256, sequence, _sha(raw))
    verify_history((*records, raw), next_head, authority_id=authority_id, reference_sha256=reference_sha256)
    actual = authority.compare_and_append(trusted_latest, raw, artifacts)
    _require(type(actual) is Head and actual == next_head, "atomic authority did not return the exact committed head")
    return actual


def reopen(record, artifacts):
    """Verify original bytes and object identities supplied by the protected external reader."""
    _require(type(artifacts) is dict and {k: _descriptor(item) for k, item in artifacts.items()} == record["artifacts"],
             "protected object missing, aliased or changed on reopen")
