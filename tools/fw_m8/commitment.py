"""Offline, salted commitments for the private M8 qualification split."""

import hashlib
import hmac
import json
import re


STRATA = ("compact-broad-centre", "swept-or-tapered", "different-tip-or-control")
CHALLENGES = frozenset({
    "geometry-mapping", "mission-propulsion", "stability-control",
    "model-support", "service-presentation",
})
SCHEMA = "fw-m8-private-split-v1"
_DOMAIN = b"fw-m8-private-split-v1\x00"
_SHA256 = re.compile(r"[0-9a-f]{64}")
_GIT_SHA = re.compile(r"[0-9a-f]{40}")


class CommitmentError(ValueError):
    """A private split could not be certified. Error messages omit private data."""


def _require(condition, message):
    if not condition:
        raise CommitmentError(message)


def _record(value, keys, label):
    _require(type(value) is dict and value.keys() == keys, f"invalid {label} fields")


def _hex(value, pattern, label):
    _require(isinstance(value, str) and pattern.fullmatch(value) is not None, f"invalid {label}")


def _digest(value, label):
    _hex(value, _SHA256, label)


def _list(value, label):
    _require(type(value) is list, f"invalid {label} list")


def _choice(value, options, label):
    _require(isinstance(value, str) and value in options, f"invalid {label}")


def _literal(value, limit, label):
    _require(isinstance(value, str) and value == value.strip() and 0 < len(value) <= limit, f"invalid {label}")


def _decode_pairs(pairs):
    record = {}
    for key, value in pairs:
        _require(key not in record, "duplicate private manifest key")
        record[key] = value
    return record


def _no_number(_value):
    raise CommitmentError("private manifest JSON cannot contain literal numbers")


def decode_private_manifest(data: bytes) -> dict:
    """Read the private JSON structure in memory, rejecting ambiguous keys."""
    _require(type(data) is bytes, "private manifest JSON must be bytes")
    try:
        manifest = json.loads(
            data, object_pairs_hook=_decode_pairs,
            parse_int=_no_number, parse_float=_no_number, parse_constant=_no_number,
        )
    except CommitmentError:
        raise
    except (ValueError, RecursionError, TypeError):
        raise CommitmentError("invalid private manifest JSON") from None
    _require(type(manifest) is dict, "private manifest must be an object")
    return manifest


def _inventory(records):
    _list(records, "inventory")
    sources = {}
    lineages = {}
    families = {}
    geometries = {}
    inputs = {}
    ancestry_artifacts = {}
    for row in records:
        _record(row, {
            "source_sha256", "input_sha256", "lineage_sha256", "family_sha256",
            "normalized_geometry_sha256", "ancestry_sha256", "source_kind",
            "stratum", "split", "import_status", "exclusion_reason",
        }, "inventory row")
        for field in (
            "source_sha256", "input_sha256", "lineage_sha256", "family_sha256",
            "normalized_geometry_sha256", "ancestry_sha256",
        ):
            _digest(row[field], field)
        _choice(row["source_kind"], ("sourced", "generated"), "source kind")
        _choice(row["stratum"], STRATA, "stratum")
        _choice(row["split"], ("development", "primary", "reserve"), "split")
        _choice(row["import_status"], ("eligible", "excluded"), "import status")
        if row["import_status"] == "excluded":
            _literal(row["exclusion_reason"], 2000, "exclusion reason")
        else:
            _require(row["exclusion_reason"] is None, "eligible source has an exclusion reason")

        source = row["source_sha256"]
        lineage = row["lineage_sha256"]
        family = row["family_sha256"]
        geometry = row["normalized_geometry_sha256"]
        scope = (family, row["stratum"], row["split"])
        _require(source not in sources, "duplicate canonical source")
        _require(lineages.setdefault(lineage, scope) == scope, "lineage crosses a partition")
        _require(families.setdefault(family, scope[1:]) == scope[1:], "family crosses a partition")
        _require(geometries.setdefault(geometry, lineage) == lineage,
                 "equivalent normalized geometry has different lineages")
        ancestry = row["ancestry_sha256"]
        _require(ancestry_artifacts.setdefault(ancestry, lineage) == lineage,
                 "source ancestry artifact binds contradictory lineages")
        _require(inputs.setdefault(row["input_sha256"], (lineage, geometry)) == (lineage, geometry),
                 "equivalent bound inputs have contradictory ancestry")
        sources[source] = row
    eligible = [row for row in sources.values() if row["import_status"] == "eligible"]
    _require(any(row["split"] == "reserve" for row in eligible), "eligible disjoint reserve family required")
    return sources


def _select(inventory, seed):
    selected = []
    for stratum in STRATA:
        rows = [
            row for row in inventory.values()
            if row["stratum"] == stratum and row["split"] == "primary" and row["import_status"] == "eligible"
        ]
        def rank(row):
            lineage = bytes.fromhex(row["lineage_sha256"])
            return hashlib.sha256(seed + lineage).digest(), row["source_sha256"]

        # Eligible sourced designs fill the quota before a generated design can enter.
        ranked = sorted(rows, key=lambda row: (row["source_kind"] != "sourced", *rank(row)))
        representatives = {}
        for row in ranked:
            representatives.setdefault(row["lineage_sha256"], row)
            if len(representatives) == 2:
                break
        _require(len(representatives) == 2, "primary stratum has fewer than two independent eligible lineages")
        selected.extend(row["source_sha256"] for row in sorted(representatives.values(), key=rank))
    return selected


def _edits(rows, selected, inventory):
    _list(rows, "edits")
    by_parent = {}
    child_ids = {row["input_sha256"] for row in inventory.values()}
    covered = set()
    coupled_families = set()
    for row in rows:
        _record(row, {
            "parent_source_sha256", "parent_input_sha256", "variant_input_sha256",
            "exact_edit_sha256", "objective_policy_sha256", "uncertainty_sha256",
            "recomputed_bindings_sha256", "challenges", "coupled_stress",
        }, "edit row")
        for field in row.keys() - {"challenges", "coupled_stress"}:
            _digest(row[field], field)
        parent = row["parent_source_sha256"]
        variant = row["variant_input_sha256"]
        _require(parent in selected and parent not in by_parent, "edit must bind one selected parent")
        _require(inventory[parent]["input_sha256"] == row["parent_input_sha256"], "edit uses stale parent inputs")
        _require(variant not in child_ids, "edit reuses a bound input revision")
        child_ids.add(variant)
        tags = row["challenges"]
        _list(tags, "edit challenge")
        for challenge in tags:
            _choice(challenge, CHALLENGES, "edit challenge")
        _require(tags and len(tags) == len(set(tags)), "edit challenges must be distinct and nonempty")
        _require(type(row["coupled_stress"]) is bool, "invalid coupled stress flag")
        if row["coupled_stress"]:
            _require(len(tags) >= 2, "coupled stress must bind at least two challenge axes")
            coupled_families.add(inventory[parent]["family_sha256"])
        covered.update(tags)
        by_parent[parent] = {**row, "challenges": sorted(tags)}
    _require(by_parent.keys() == set(selected), "each selected parent requires one exact edit")
    _require(covered == CHALLENGES, "the edits do not cover the required challenge axes")
    _require(coupled_families == {inventory[parent]["family_sha256"] for parent in selected},
             "a selected family lacks a coupled stress case")
    return [by_parent[parent] for parent in selected]


def _canonical_split(manifest):
    _record(manifest, {
        "schema", "planning_commit", "contract_commit", "contract_sha256", "protocol_sha256",
        "evaluator_sha256", "scoring_policy_sha256", "support_table_sha256",
        "ancestry_review_sha256", "seed_hex", "inventory", "selection", "edits",
    }, "manifest")
    _require(manifest["schema"] == SCHEMA, "unsupported private manifest version")
    for key in ("planning_commit", "contract_commit"):
        _hex(manifest[key], _GIT_SHA, key)
    for key in ("contract_sha256", "protocol_sha256", "evaluator_sha256", "scoring_policy_sha256",
                "support_table_sha256", "ancestry_review_sha256", "seed_hex"):
        _digest(manifest[key], key)
    seed = bytes.fromhex(manifest["seed_hex"])
    inventory = _inventory(manifest["inventory"])
    selected = _select(inventory, seed)
    _list(manifest["selection"], "selection")
    _require(manifest["selection"] == selected, "selection differs from the registered seeded order")
    edits = _edits(manifest["edits"], selected, inventory)
    return {**manifest, "inventory": [inventory[source] for source in sorted(inventory)], "edits": edits}


def select_private_parents(inventory: list, seed_hex: str) -> list[str]:
    """Return the protocol order for use only inside the private workspace."""
    _digest(seed_hex, "seed_hex")
    return _select(_inventory(inventory), bytes.fromhex(seed_hex))


def commit_split(manifest: dict, salt: bytes) -> str:
    """Return only the public SHA-256 commitment; caller retains private inputs."""
    _require(type(salt) is bytes and len(salt) == 32, "salt must contain exactly 32 bytes")
    canonical = _canonical_split(manifest)
    _require(not hmac.compare_digest(salt, bytes.fromhex(canonical["seed_hex"])), "salt must be independent of seed")
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(_DOMAIN + salt + encoded.encode("ascii")).hexdigest()


def verify_split(manifest: dict, salt: bytes, published_sha256: str) -> None:
    """Raise on invalid inputs or a mismatch; return only on successful validation."""
    _digest(published_sha256, "published commitment")
    valid = hmac.compare_digest(commit_split(manifest, salt), published_sha256)
    _require(valid, "private split does not match the published commitment")


def verify_binding(payload: bytes, expected_sha256: str) -> None:
    """Verify one declared byte-level binding before a private evidence operation."""
    _require(type(payload) is bytes, "bound payload must be bytes")
    _digest(expected_sha256, "payload commitment")
    valid = hmac.compare_digest(hashlib.sha256(payload).hexdigest(), expected_sha256)
    _require(valid, "payload does not match its registered binding")
