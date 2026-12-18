"""Pure study model for the prospective loader-cache exception."""
from dataclasses import dataclass
import hashlib
import json
import math
import re
import stat

import first_authority

REFERENCE_SHA256 = "bf62e84c06b9691bd8d02e353f93c342587724189b892fc87c9c233e13919869"
REFERENCE_BYTES = 1_105_251
COLLECTOR_SHA256 = "09db8bd47d37b2702a376a07bd6a9733765f1a1ca229e4efda50af82b3145f88"
CACHE_PATH = "/etc/ld.so.cache"
CACHE_BYTES = 126_271
CACHE_SHA256 = "c0a0d10239fac98d5d226da51667ccda24fd743e110e0f52e084c431b6255bd9"
MANIFEST_SCHEMA = "fw-m7-ui2-static-toolchain-v1"
OBSERVATION_SCHEMA = "fw-m7-ui2-cache-observation-v1"
FIRST_SCHEMA = "fw-m7-ui2-cache-first-observation-v1"
APPROVAL_SCHEMA = "fw-m7-ui2-cache-independent-approval-v1"
MANIFEST_KEYS = ("schema status identity driver_version_slot package_status_file roles header_sets "
                 "include_directory_aliases_not_traversed package_indexes unresolved header_owners files_read bytes_read")
CLOCK_KEYS = ("utc_before_ns", "utc_after_ns", "monotonic_before_ns", "monotonic_after_ns")
IDENTITY_KEYS = "arch kernel os_release boot_id " + " ".join(CLOCK_KEYS)
STAMP_TRIPLE = (1, 7, 8)


class PolicyError(ValueError):
    """A prospective record or gate must hold."""


@dataclass(frozen=True)
class Pinned:
    """Raw bytes and an independently supplied SHA-256 pin."""

    raw: bytes
    sha256: str


def _require(test, message):
    if not test:
        raise PolicyError(message)


def _fields(doc, keys):
    _require(type(doc) is dict and set(doc) == set(keys.split()), "wrong exact record schema")


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _hex(text):
    return type(text) is str and re.fullmatch(r"[a-f0-9]{64}", text) is not None


def _boot(text):
    return type(text) is str and re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", text) is not None


def canonical(value):
    """Encode a newly proposed typed record, never replace original raw bytes."""
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def _unique(pairs):
    found = {}
    for key, value in pairs:
        _require(key not in found, "duplicate JSON key")
        found[key] = value
    return found


def _decode(pinned, *, exact=False):
    _require(type(pinned) is Pinned and type(pinned.raw) is bytes
             and _hex(pinned.sha256) and _sha(pinned.raw) == pinned.sha256, "wrong raw input digest")
    try:
        def finite(text):
            value = float(text)
            _require(math.isfinite(value), "nonfinite JSON value")
            return value

        doc = json.loads(pinned.raw.decode("utf-8"), object_pairs_hook=_unique, parse_float=finite,
                         parse_constant=lambda _: _require(False, "nonfinite JSON value"))
        # The collector uses original raw bytes. Only policy records define LF canonical form.
        if exact:
            _require(pinned.raw == canonical(doc), "wrong canonical policy record")
        return doc
    except (UnicodeError, TypeError, ValueError) as exc:
        raise PolicyError(f"invalid typed input: {exc}") from exc


def _manifest(record):
    _fields(record, MANIFEST_KEYS)
    _require(record["schema"] == MANIFEST_SCHEMA and record["status"] == "identified_static"
             and type(record["unresolved"]) is dict and not record["unresolved"],
             "static manifest provenance held")
    identity = record["identity"]
    _fields(identity, IDENTITY_KEYS)
    _require(_boot(identity["boot_id"]) and identity["arch"] == "x86_64"
             and all(type(identity[key]) is int and identity[key] > 0 for key in CLOCK_KEYS)
             and identity["utc_before_ns"] <= identity["utc_after_ns"]
             and identity["monotonic_before_ns"] <= identity["monotonic_after_ns"], "manifest clocks or boot held")
    _require(type(record["include_directory_aliases_not_traversed"]) is dict
             and len(record["include_directory_aliases_not_traversed"]) == 2, "untraversed alias roster differs")
    _require(type(record["roles"]) is dict and CACHE_PATH in record["roles"], "missing original cache role")
    role = record["roles"][CACHE_PATH]
    _fields(role, "canonical links file elf package_matches")
    _require(role["canonical"] == CACHE_PATH and role["links"] == [] and role["elf"] is None
             and role["package_matches"] == [], "cache role path, link or type differs")
    file = role["file"]
    _fields(file, "stamp sha256 md5")
    stamp = file["stamp"]
    _require(type(stamp) is list and len(stamp) == 9 and all(type(item) is int and item >= 0 for item in stamp)
             and stamp[1] > 0 and stamp[7] > 0 and stamp[8] > 0
             and stat.S_ISREG(stamp[2]) and stamp[3] == 0 and not stamp[2] & 0o022 and stamp[5] == 1
             and stamp[6] == CACHE_BYTES and file["sha256"] == CACHE_SHA256, "cache size, hash or file shape differs")
    return stamp


def _triple(stamp):
    return dict(zip(("inode", "mtime_ns", "ctime_ns"), (stamp[i] for i in STAMP_TRIPLE), strict=True))


def _stable(record):
    """Remove only sampled identity clocks and the three permitted cache indices."""
    roles = dict(record["roles"])
    cache = dict(roles[CACHE_PATH])
    file = dict(cache["file"])
    file["stamp"] = [value for idx, value in enumerate(file["stamp"]) if idx not in STAMP_TRIPLE]
    cache["file"] = file
    roles[CACHE_PATH] = cache
    volatile = {"boot_id", *CLOCK_KEYS}
    identity = {name: value for name, value in record["identity"].items() if name not in volatile}
    return {**record, "identity": identity, "roles": roles}


def _state(history, trusted_head, authority_id, expected_boot):
    _require(_boot(expected_boot), "missing independently verified boot")
    try:
        boots = first_authority.verify_history(history, trusted_head, authority_id=authority_id,
                                              reference_sha256=REFERENCE_SHA256)
    except first_authority.AuthorityError as exc:
        raise PolicyError(f"protected first-boot history held: {exc}") from exc
    return boots.get(expected_boot)


def _verify_evidence(approved, events, cache_reads, *, reference, search_reference, first_only, pre_dispatch_only):
    # Keep the policy and the evidence-owning implementation distinct.
    from cache_evidence import verify_evidence
    return verify_evidence(approved, events, cache_reads, reference=reference, search_reference=search_reference,
                           first_only=first_only, pre_dispatch_only=pre_dispatch_only)


def _sample(reference_raw, manifest, observation, evidence_profile, events, cache_reads, search_reference,
            expected_boot, expected_search_sha, *, first_only, pre_dispatch_only=False):
    _require(type(first_only) is type(pre_dispatch_only) is bool and not (first_only and pre_dispatch_only)
             and _boot(expected_boot), "invalid phase or missing independently verified boot")
    _require(type(reference_raw) is bytes and len(reference_raw) == REFERENCE_BYTES, "wrong immutable reference size")
    reference = _decode(Pinned(reference_raw, REFERENCE_SHA256))
    current = _decode(manifest)
    before, after = _manifest(reference), _manifest(current)
    _require(current["identity"]["boot_id"] == expected_boot, "observed manifest belongs to a different boot")
    _require(canonical(_stable(reference)) == canonical(_stable(current)), "difference outside the cache identity exception")
    changed = _triple(before) != _triple(after)
    reference_boot = reference["identity"]["boot_id"]
    _require(not changed or expected_boot != reference_boot, "same-boot cache replacement")
    approved = _decode(evidence_profile, exact=True)
    checks = _decode(events, exact=True)
    search = _decode(search_reference, exact=True)
    _require(search_reference.sha256 == expected_search_sha, "substituted independently anchored search commitment")
    _require(type(checks) is list and checks and type(checks[0]) is dict and checks[0].get("gate") == "initial",
             "missing original initial gate")
    initial = _sha(canonical(checks[:1]))
    _fields(approved, "boot_id namespaces mounts source_sha256 cache mappings targets search schedule")
    cache = approved["cache"]
    _fields(cache, "path identity sha256")
    _fields(cache["identity"], "canonical mount_id stamp links")
    _require(cache["path"] == cache["identity"]["canonical"] == CACHE_PATH
             and cache["identity"]["links"] == [], "decoded evidence uses a different cache path or alias")
    schedule = approved["schedule"]
    _fields(schedule, "not_before_utc_ns gates")
    _fields(schedule["gates"], "initial pre_dispatch post_wait closure")
    start, stop = schedule["not_before_utc_ns"], schedule["gates"]["initial"]
    _require(type(start) is int and type(stop) is int and 0 < start <= current["identity"]["utc_before_ns"]
             <= current["identity"]["utc_after_ns"] < stop, "manifest is outside the approved initial clock window")
    original = _decode(observation, exact=True)
    _fields(original, "schema boot_id collector_sha256 manifest_sha256 profile_sha256 initial_event_sha256")
    _require(original == {"schema": OBSERVATION_SCHEMA, "boot_id": expected_boot, "collector_sha256": COLLECTOR_SHA256,
                          "manifest_sha256": manifest.sha256, "profile_sha256": evidence_profile.sha256,
                          "initial_event_sha256": initial}, "original observation, source or initial evidence join differs")
    try:
        proof = _verify_evidence(approved, checks, cache_reads, reference=reference, search_reference=search,
                                 first_only=first_only, pre_dispatch_only=pre_dispatch_only)
    except ValueError as exc:
        raise PolicyError(f"cache evidence held: {exc}") from exc
    _fields(proof, "boot_id scope_sha256 cache_sha256 cache_stamp mapping_sha256 search_sha256 gates phase")
    phases = {1: "first", 2: "pre_dispatch", 4: "through_close"}
    count = 1 if first_only else 2 if pre_dispatch_only else 4
    gates = ["initial", "pre_dispatch", "post_wait", "closure"][:count]
    _require(proof["boot_id"] == expected_boot and proof["cache_sha256"] == CACHE_SHA256
             and canonical(proof["cache_stamp"]) == canonical(after) and proof["gates"] == gates
             and proof["phase"] == phases[count]
             and all(_hex(proof[name]) for name in ("scope_sha256", "mapping_sha256", "search_sha256"))
             and _hex(approved["source_sha256"]), "cache evidence refers to a different boot, object or gate set")
    low, high = (checks[0][name] for name in ("before", "after"))
    clocks = current["identity"]
    _require(low["utc_ns"] <= clocks["utc_before_ns"] <= clocks["utc_after_ns"] <= high["utc_ns"]
             and low["monotonic_after_ns"] <= clocks["monotonic_before_ns"]
             <= clocks["monotonic_after_ns"] <= high["monotonic_before_ns"],
             "manifest clocks are outside the original initial observation bracket")
    return {
        "schema": FIRST_SCHEMA,
        "reference_sha256": REFERENCE_SHA256,
        "reference_boot_id": reference_boot,
        "collector_sha256": COLLECTOR_SHA256,
        "observation_sha256": observation.sha256,
        "manifest_sha256": manifest.sha256,
        "profile_sha256": evidence_profile.sha256,
        "events_sha256": events.sha256,
        "initial_event_sha256": initial,
        "search_reference_sha256": search_reference.sha256,
        "initial_gate_clock": {"before": low, "after": high},
        "manifest_clock": {name: current["identity"][name] for name in CLOCK_KEYS},
        "original_triple": _triple(before),
        "observed_triple": _triple(after),
        "exception_required": changed,
        "continuity": {"boot_id": expected_boot, "cache_sha256": CACHE_SHA256, "cache_stamp": after,
                       "mapping_source_sha256": approved["source_sha256"],
                       **{name: proof[name] for name in ("scope_sha256", "mapping_sha256", "search_sha256")}},
    }



def _not_after(first, second):
    return (first["utc_ns"] <= second["utc_ns"]
            and first["monotonic_after_ns"] <= second["monotonic_before_ns"])


def propose_first(*, reference_raw, manifest, observation, evidence_profile, events, cache_reads, search_reference,
                  history, trusted_head, authority_id, expected_boot):
    """Prepare inert first-observation bytes for the exclusive protected claim."""
    state = _state(history, trusted_head, authority_id, expected_boot)
    _require(state is not None and set(state) == {"claimed"}, "missing exclusive claim or first attempt already recorded")
    claim = state["claimed"]
    proposed = _sample(reference_raw, manifest, observation, evidence_profile, events, cache_reads, search_reference,
                       expected_boot, claim["search_reference_sha256"], first_only=True)
    _require(_not_after(claim["clock"], proposed["initial_gate_clock"]["before"]),
             "original initial sample predates exclusive authority claim")
    return canonical(proposed)


def _original_objects(state, reopened):
    _require(type(reopened) is dict and set(reopened) == first_authority.CAPTURE | first_authority.APPROVAL,
             "missing original protected evidence or approval")
    try:
        for stage, roles in (("retained", first_authority.CAPTURE), ("approved", first_authority.APPROVAL)):
            first_authority.reopen(state[stage], {name: reopened[name] for name in roles})
    except first_authority.AuthorityError as exc:
        raise PolicyError(f"original evidence reopening held: {exc}") from exc


def check(*, reference_raw, manifest, observation, evidence_profile, events, cache_reads, search_reference,
          history, trusted_head, authority_id, expected_boot, reopened, decision_sha256,
          first_only=False, pre_dispatch_only=False):
    """Evaluate a phase against immutable original bytes and the current external authority head."""
    state = _state(history, trusted_head, authority_id, expected_boot)
    _require(state is not None and set(state) == {"claimed", "retained", "approved"} and _hex(decision_sha256),
             "missing approved first observation in the protected latest history")
    _original_objects(state, reopened)
    current = _sample(reference_raw, manifest, observation, evidence_profile, events, cache_reads, search_reference,
                      expected_boot, state["claimed"]["search_reference_sha256"],
                      first_only=first_only, pre_dispatch_only=pre_dispatch_only)
    original = {name: pinned.raw for name, pinned in
                (("manifest", manifest), ("observation", observation), ("profile", evidence_profile),
                 ("search_reference", search_reference))}
    original["initial_events"] = canonical(_decode(events, exact=True)[:1])
    original["initial_cache"] = cache_reads[0]
    _require(all(reopened[name].raw == raw for name, raw in original.items()),
             "original manifest, observation or initial gate bytes differ from protected first observation")
    first_pin = Pinned(reopened["first_observation"].raw, state["retained"]["artifacts"]["first_observation"]["sha256"])
    first = _decode(first_pin, exact=True)
    _fields(first, " ".join(current))
    original_phase = {**current, "events_sha256": current["initial_event_sha256"]}
    _require(canonical(first) == canonical(original_phase), "recorded first observation or its exact clock binding differs")
    initial = first["initial_gate_clock"]
    _require(_not_after(state["claimed"]["clock"], initial["before"])
             and _not_after(initial["after"], state["retained"]["clock"]),
             "initial capture is outside the protected claim and retention clocks")


    approval_digest = state["approved"]["artifacts"]["approval"]["sha256"]
    approval_clock = state["approved"]["clock"]
    approval = _decode(Pinned(reopened["approval"].raw, approval_digest), exact=True)
    _require(_sha(reopened["decision"].raw) == decision_sha256 and approval == {
        "schema": APPROVAL_SCHEMA, "boot_id": expected_boot, "first_observation_sha256": first_pin.sha256,
        "decision_sha256": decision_sha256, "approval_clock": approval_clock,
    }, "approval is stale, changed or bound to another boot")
    deadline = _decode(evidence_profile, exact=True)["schedule"]["gates"]["pre_dispatch"]
    _require(approval_clock["utc_ns"] < deadline, "approval passed the immutable pre-dispatch cutoff")
    if not first_only:
        _require(_not_after(approval_clock, _decode(events, exact=True)[1]["before"]),
                 "pre-dispatch observation predates independent approval")
    return {"status": ("verified_initial" if first_only else
                       "verified_pre_dispatch" if pre_dispatch_only else "verified_through_closure"),
            "boot_id": expected_boot, "authority_state_sha256": trusted_head.sha256,
            "first_observation_sha256": first_pin.sha256, "approval_sha256": approval_digest,
            "initial_event_sha256": first["initial_event_sha256"], "manifest_sha256": first["manifest_sha256"],
            "observation_sha256": first["observation_sha256"], "profile_sha256": first["profile_sha256"],
            "scope_sha256": first["continuity"]["scope_sha256"], "search_reference_sha256": search_reference.sha256,
            "decision_sha256": decision_sha256, "approval_clock": approval_clock, "events_sha256": events.sha256}
