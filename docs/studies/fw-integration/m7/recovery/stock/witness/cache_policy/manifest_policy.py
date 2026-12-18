"""Pure study model for the prospective loader-cache exception."""
from dataclasses import dataclass
import hashlib
import json
import math
import re
import stat

REFERENCE_SHA256 = "bf62e84c06b9691bd8d02e353f93c342587724189b892fc87c9c233e13919869"
REFERENCE_BYTES = 1_105_251
COLLECTOR_SHA256 = "09db8bd47d37b2702a376a07bd6a9733765f1a1ca229e4efda50af82b3145f88"
CACHE_PATH = "/etc/ld.so.cache"
CACHE_BYTES = 126_271
CACHE_SHA256 = "c0a0d10239fac98d5d226da51667ccda24fd743e110e0f52e084c431b6255bd9"
MANIFEST_SCHEMA = "fw-m7-ui2-static-toolchain-v1"
OBSERVATION_SCHEMA = "fw-m7-ui2-cache-observation-v1"
FIRST_SCHEMA = "fw-m7-ui2-cache-first-observation-v1"
REGISTRY_SCHEMA = "fw-m7-ui2-cache-first-registry-v1"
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


def _registry(registry):
    doc = _decode(registry, exact=True)
    _fields(doc, "schema reference_sha256 entries")
    _require(doc["schema"] == REGISTRY_SCHEMA and doc["reference_sha256"] == REFERENCE_SHA256
             and type(doc["entries"]) is list, "wrong independently pinned registry")
    boots, first_pins, approval_pins = {}, set(), set()
    for row in doc["entries"]:
        _fields(row, "boot_id first_observation_sha256 approval_sha256")
        boot, first, approval = (row[k] for k in ("boot_id", "first_observation_sha256", "approval_sha256"))
        _require(_boot(boot) and _hex(first) and boot not in boots and first not in first_pins
                 and (approval is None or (_hex(approval) and approval not in approval_pins)),
                 "repeated, conflicting or malformed registry entry")
        boots[boot] = row
        first_pins.add(first)
        if approval is not None:
            approval_pins.add(approval)
    return boots


def _verify_evidence(approved, events, cache_reads, *, first_only):
    # Keep the policy and the evidence-owning implementation distinct.
    from cache_evidence import verify_evidence
    return verify_evidence(approved, events, cache_reads, first_only=first_only)


def _sample(reference_raw, manifest, observation, evidence_profile, events, cache_reads, expected_boot, *, first_only):
    _require(type(first_only) is bool and _boot(expected_boot), "missing independently verified boot")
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
    _fields(original, "schema boot_id collector_sha256 manifest_sha256 profile_sha256 events_sha256")
    _require(original == {"schema": OBSERVATION_SCHEMA, "boot_id": expected_boot, "collector_sha256": COLLECTOR_SHA256,
                          "manifest_sha256": manifest.sha256, "profile_sha256": evidence_profile.sha256,
                          "events_sha256": events.sha256}, "original observation, source or evidence join differs")
    try:
        proof = _verify_evidence(approved, checks, cache_reads, first_only=first_only)
    except ValueError as exc:
        raise PolicyError(f"cache evidence held: {exc}") from exc
    _fields(proof, "boot_id scope_sha256 cache_sha256 cache_stamp mapping_sha256 search_sha256 gates phase")
    gates = ["initial"] if first_only else ["initial", "pre_dispatch", "post_wait", "closure"]
    _require(proof["boot_id"] == expected_boot and proof["cache_sha256"] == CACHE_SHA256
             and canonical(proof["cache_stamp"]) == canonical(after) and proof["gates"] == gates
             and proof["phase"] == ("first" if first_only else "through_close")
             and all(_hex(proof[name]) for name in ("scope_sha256", "mapping_sha256", "search_sha256"))
             and _hex(approved["source_sha256"]), "cache evidence refers to a different boot, object or gate set")
    return {
        "schema": FIRST_SCHEMA,
        "reference_sha256": REFERENCE_SHA256,
        "reference_boot_id": reference_boot,
        "collector_sha256": COLLECTOR_SHA256,
        "observation_sha256": observation.sha256,
        "manifest_sha256": manifest.sha256,
        "profile_sha256": evidence_profile.sha256,
        "events_sha256": events.sha256,
        "initial_event_sha256": _sha(canonical(checks[:1])),
        "manifest_clock": {name: current["identity"][name] for name in CLOCK_KEYS},
        "original_triple": _triple(before),
        "observed_triple": _triple(after),
        "exception_required": changed,
        "continuity": {"boot_id": expected_boot, "cache_sha256": CACHE_SHA256, "cache_stamp": after,
                       "mapping_source_sha256": approved["source_sha256"],
                       **{name: proof[name] for name in ("scope_sha256", "mapping_sha256", "search_sha256")}},
    }


def propose_first(*, reference_raw, manifest, observation, evidence_profile, events, cache_reads, registry, expected_boot):
    """Return inert first-observation bytes for an unseen independently observed boot."""
    entries = _registry(registry)
    _require(_boot(expected_boot) and expected_boot not in entries, "first observation already recorded for this boot")
    return canonical(_sample(reference_raw, manifest, observation, evidence_profile, events,
                             cache_reads, expected_boot, first_only=True))


def check(*, reference_raw, manifest, observation, evidence_profile, events, cache_reads, registry, expected_boot,
          first_observation, approval=None, decision_sha256=None, first_only=False):
    """Evaluate against the recorded first observation and any required independent approval."""
    _require(_boot(expected_boot), "missing independently verified boot")
    entry = _registry(registry).get(expected_boot)
    _require(entry is not None, "no independently recorded first observation for this boot")
    first = _decode(first_observation, exact=True)
    _require(first_observation.sha256 == entry["first_observation_sha256"], "different first observation")
    current = _sample(reference_raw, manifest, observation, evidence_profile, events,
                      cache_reads, expected_boot, first_only=first_only)
    _fields(first, " ".join(current))
    stable = ("schema", "reference_sha256", "reference_boot_id", "collector_sha256", "profile_sha256", "initial_event_sha256",
              "original_triple", "observed_triple", "exception_required", "continuity")
    _require(all(canonical(first[k]) == canonical(current[k]) for k in stable),
             "recorded boot, scope, cache identity, mapping or search changed, or original initial event differs")
    _require(all(_hex(first[k]) for k in ("observation_sha256", "manifest_sha256", "profile_sha256", "events_sha256")),
             "missing original manifest or evidence fingerprints")
    _require(first["events_sha256"] == first["initial_event_sha256"], "first observation lacks the original single gate")
    clocks = first["manifest_clock"]
    _fields(clocks, " ".join(CLOCK_KEYS))
    _require(all(type(clocks[key]) is int and clocks[key] > 0 for key in CLOCK_KEYS)
             and clocks["utc_before_ns"] <= clocks["utc_after_ns"]
             and clocks["monotonic_before_ns"] <= clocks["monotonic_after_ns"], "invalid first manifest clocks")
    if first["exception_required"]:
        _require(_hex(decision_sha256) and approval is not None, "separate independent approval missing")
        authorized = _decode(approval, exact=True)
        _require(approval.sha256 == entry["approval_sha256"] and authorized == {
            "schema": APPROVAL_SCHEMA, "boot_id": expected_boot, "first_observation_sha256": first_observation.sha256,
            "decision_sha256": decision_sha256}, "approval is stale, changed or bound to another boot")
    else:
        _require(entry["approval_sha256"] is None and approval is None and decision_sha256 is None,
                 "unexpected cache exception approval")
    return {"status": "verified_initial" if first_only else "verified_through_closure",
            "boot_id": expected_boot, "first_observation_sha256": first_observation.sha256,
            "approval_sha256": entry["approval_sha256"], "manifest_sha256": current["manifest_sha256"],
            "profile_sha256": current["profile_sha256"], "events_sha256": current["events_sha256"]}
