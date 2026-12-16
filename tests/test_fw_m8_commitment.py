"""Synthetic tests for the offline split commitment."""

from copy import deepcopy
import hashlib
import json

import pytest

from tools.fw_m8.commitment import (
    CHALLENGES, SCHEMA, STRATA, CommitmentError, commit_split, decode_private_manifest,
    select_private_parents, verify_binding, verify_split,
)


SEED_HEX = "4a" * 32
SALT = bytes.fromhex("be" * 32)


def digest(label):
    return hashlib.sha256(label.encode()).hexdigest()


def source(label, stratum, *, split="primary", kind="sourced", reason=None, lineage=None):
    return {
        "source_sha256": digest(f"source/{label}"),
        "input_sha256": digest(f"input/{label}"),
        "lineage_sha256": digest(f"lineage/{lineage or label}"),
        "family_sha256": digest(f"family/{split}/{stratum}"),
        "normalized_geometry_sha256": digest(f"geometry/{label}"),
        "ancestry_sha256": digest(f"ancestry/{label}"),
        "source_kind": kind,
        "stratum": stratum,
        "split": split,
        "import_status": "excluded" if reason else "eligible",
        "exclusion_reason": reason,
    }


def edit(parent, index):
    return {
        "parent_source_sha256": parent["source_sha256"],
        "parent_input_sha256": parent["input_sha256"],
        "variant_input_sha256": digest(f"variant/{index}"),
        "exact_edit_sha256": digest(f"edit/{index}"),
        "objective_policy_sha256": digest(f"objective/{index}"),
        "uncertainty_sha256": digest(f"uncertainty/{index}"),
        "recomputed_bindings_sha256": digest(f"dependent-inputs/{index}"),
        "challenges": sorted(CHALLENGES),
        "coupled_stress": True,
    }


@pytest.fixture
def manifest():
    inventory = [
        source(f"primary/{index}/{number}", stratum)
        for index, stratum in enumerate(STRATA)
        for number in range(3 - (index == 2))
    ]
    inventory[-1]["source_kind"] = "generated"
    inventory.extend((
        source("reserve", STRATA[0], split="reserve"),
        source("development", STRATA[0], split="development"),
        source("excluded", STRATA[1], reason="synthetic rejected import"),
    ))
    selection = select_private_parents(inventory, SEED_HEX)
    by_id = {row["source_sha256"]: row for row in inventory}
    return {
        "schema": SCHEMA,
        "planning_commit": "1" * 40,
        "contract_commit": "2" * 40,
        "contract_sha256": digest("contract"),
        "protocol_sha256": digest("protocol"),
        "evaluator_sha256": digest("evaluator"),
        "scoring_policy_sha256": digest("scoring"),
        "support_table_sha256": digest("support"),
        "ancestry_review_sha256": digest("ancestry review"),
        "seed_hex": SEED_HEX,
        "inventory": inventory,
        "selection": selection,
        "edits": [edit(by_id[parent], number) for number, parent in enumerate(selection)],
    }


def test_commit_round_trip_and_canonical_reordering(manifest):
    published = commit_split(manifest, SALT)
    assert len(published) == 64
    reordered = deepcopy(manifest)
    reordered["inventory"].reverse()
    reordered["edits"].reverse()
    reordered["edits"][1]["challenges"].reverse()
    reloaded = decode_private_manifest(json.dumps(reordered, indent=2).encode())
    assert commit_split(reloaded, SALT) == published
    assert verify_split(reloaded, SALT, published) is None
    assert commit_split(manifest, b"c" * 32) != published
    assert verify_binding(b"protocol", manifest["protocol_sha256"]) is None


def test_seeded_lineages_and_generated_only_when_sourced_short(manifest):
    inventory = manifest["inventory"]
    first = [row for row in inventory if row["split"] == "primary" and row["stratum"] == STRATA[0]]
    ranked_sources = sorted(first, key=lambda row: (
        hashlib.sha256(bytes.fromhex(SEED_HEX + row["lineage_sha256"])).digest(), row["source_sha256"],
    ))
    assert manifest["selection"][:2] == [row["source_sha256"] for row in ranked_sources[:2]]
    generated = source("extra generated", STRATA[0], kind="generated")
    duplicate_lineage = source("alternate within lineage", STRATA[0], lineage="primary/0/0")
    extended = [generated, duplicate_lineage, *inventory]
    selected = select_private_parents(extended, SEED_HEX)
    assert generated["source_sha256"] not in selected
    by_id = {row["source_sha256"]: row for row in extended}
    assert len({by_id[parent]["lineage_sha256"] for parent in selected}) == 6
    assert {by_id[parent]["source_kind"] for parent in selected[-2:]} == {"sourced", "generated"}


@pytest.mark.parametrize("field", (
    "contract_sha256", "protocol_sha256", "evaluator_sha256", "scoring_policy_sha256", "support_table_sha256",
))
def test_digest_valid_tampering_does_not_verify(manifest, field):
    published = commit_split(manifest, SALT)
    manifest[field] = digest("altered")
    with pytest.raises(CommitmentError, match="does not match"):
        verify_split(manifest, SALT, published)


@pytest.mark.parametrize(("fault", "message"), [
    ("reserve lineage reused", "lineage crosses"),
    ("family shared across strata", "family crosses"),
    ("shared ancestry artifact", "ancestry artifact"),
    ("quarantined duplicate geometry", "normalized geometry"),
    ("missing reserve", "reserve family"),
    ("source shortfall", "fewer than two"),
    ("excluded without reason", "exclusion reason"),
    ("selection reordered", "registered seeded order"),
    ("missing edit", "requires one exact edit"),
    ("stale parent", "stale parent"),
    ("reused revision", "reuses a bound"),
    ("missing challenges", "missing|required challenge axes"),
    ("missing coupled family", "lacks a coupled"),
])
def test_structural_split_faults_fail_closed(manifest, fault, message):
    rows = manifest["inventory"]
    edits = manifest["edits"]
    reserve = next(row for row in rows if row["split"] == "reserve")
    if fault == "reserve lineage reused":
        reserve["lineage_sha256"] = rows[0]["lineage_sha256"]
    elif fault == "family shared across strata":
        rows[0]["family_sha256"] = next(row["family_sha256"] for row in rows if row["stratum"] == STRATA[1])
    elif fault == "shared ancestry artifact":
        reserve["ancestry_sha256"] = rows[0]["ancestry_sha256"]
    elif fault == "quarantined duplicate geometry":
        rows[-1]["normalized_geometry_sha256"] = rows[0]["normalized_geometry_sha256"]
    elif fault == "missing reserve":
        rows.remove(reserve)
    elif fault == "source shortfall":
        rows[:] = [row for row in rows if row["stratum"] != STRATA[-1] or row["source_kind"] != "generated"]
    elif fault == "excluded without reason":
        rows[-1]["exclusion_reason"] = None
    elif fault == "selection reordered":
        manifest["selection"].reverse()
    elif fault == "missing edit":
        edits.pop()
    elif fault == "stale parent":
        edits[0]["parent_input_sha256"] = digest("stale")
    elif fault == "reused revision":
        edits[0]["variant_input_sha256"] = reserve["input_sha256"]
    elif fault == "missing challenges":
        for entry in edits:
            entry["challenges"].remove("model-support")
    else:
        for entry in edits[:2]:
            entry["coupled_stress"] = False
    with pytest.raises(CommitmentError, match=message):
        commit_split(manifest, SALT)


def test_invalid_salt_private_decoding_and_bound_artifact_fail_closed(manifest):
    for salt in (b"", bytes.fromhex(SEED_HEX)):
        with pytest.raises(CommitmentError, match="salt"):
            commit_split(manifest, salt)
    with pytest.raises(CommitmentError, match="duplicate private manifest key"):
        decode_private_manifest(b'{"inventory":[{"marker":"sensitive", "marker":"sensitive2"}]}')
    with pytest.raises(CommitmentError, match="payload does not match"):
        verify_binding(b"changed protocol", manifest["protocol_sha256"])


@pytest.mark.parametrize("literal", [b"NaN", b"Infinity", b"1e500", b"9"*5000])
def test_private_json_numeric_literals_are_redacted(literal):
    with pytest.raises(CommitmentError, match="cannot contain literal numbers") as exception:
        decode_private_manifest(b'{"private":' + literal + b'}')
    assert literal.decode() not in str(exception.value)
