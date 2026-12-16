# M8 split commitment

Use this offline library inside the evaluator's isolated workspace after the M7 CONTRACT is published and the scoring policy is frozen. The caller supplies bytes or in-memory data. The library does not create files, read a source tree, emit logs or send data. Publication consists of the version and salted SHA-256 digest, with the public methodology in the [M8 protocol](PROTOCOL.md).

## Private registration

Freeze the importer and support table and inventory the source population and exclusions before running or selecting by solver outcome. Record source and normalized geometry, the reviewed lineage and the family partition. Retain the record and reason for every excluded source. Bind known development relatives to the development partition. Use distinct family IDs across development, primary and reserve and across planform strata. A confirmed duplicate geometry belongs to one lineage even when the source name or export representation differs. Resolve near relatives by the private ancestry review. The row-level ancestry artifact identifies one lineage and its partition. Use the manifest-level ancestry review digest for a report shared across multiple lineages. The helper checks consistency between declared digests. The evaluator verifies what those digests represent.

The JSON manifest uses the following fields. Each field ending in SHA-256 contains a lowercase hexadecimal digest of a declared byte stream.

| Object | Fields |
|---|---|
| Manifest | `schema` equal to `fw-m8-private-split-v1`, `planning_commit`, `contract_commit`, `contract_sha256`, `support_table_sha256`, `protocol_sha256`, `evaluator_sha256`, `scoring_policy_sha256`, `ancestry_review_sha256`, `seed_hex`, `inventory`, `selection`, `edits` |
| Inventory row | `source_sha256`, `input_sha256`, `lineage_sha256`, `family_sha256`, `normalized_geometry_sha256`, `ancestry_sha256`, `source_kind` of `sourced` or `generated`, `stratum`, `split` of `development`, `primary` or `reserve`, `import_status` of `eligible` or `excluded`, `exclusion_reason` of null for eligible or a private reason for excluded |
| Selection | Ordered list of the selected `source_sha256` values from `select_private_parents` |
| Edit row | `parent_source_sha256`, `parent_input_sha256`, `variant_input_sha256`, `exact_edit_sha256`, `objective_policy_sha256`, `uncertainty_sha256`, `recomputed_bindings_sha256`, `challenges`, Boolean `coupled_stress` |

Bind the evaluation program, environment and dependencies by a frozen byte inventory. Include the predeclared comparison arms, retries, budgets, thresholds, scope and randomization in the protocol and scoring artifacts. For the exact edit, bind the requested geometric change and its canonical parent and variant material. Bind derived geometry, mass, actual CG, inertia, installation and any recomputed case inputs in the recomputed binding. Validate each actual payload against its expected hash before a private evidence operation. `verify_binding(payload, expected_sha256)` verifies one such byte stream.

`STRATA` gives the three permitted planform strata in order. `CHALLENGES` gives the five challenge axes. Two independent, eligible parents are required in each stratum, together with a distinct eligible unused reserve family. Source entries in one lineage count once. Rank eligible sourced lineages first. Where a stratum has fewer than two sourced lineages, fill the remaining slots with eligible generated lineages. Rank each population by SHA-256 of the 32 seed bytes followed by the 32 lineage digest bytes, using canonical source digest for ties. Return the selected lineages in their seeded order within each stratum. Each selected parent gets a single exact variant. The edit records collectively cover the five challenge axes and include a coupled stress condition for every selected family.

## Canonicalization and verification

Generate the seed and salt independently using the operating system's cryptographic random generator. Keep both in evaluator-only storage. Represent the 32 seed bytes as lowercase hexadecimal in the manifest. Pass the 32 salt bytes separately. Call `decode_private_manifest` for JSON input to reject duplicate keys and numeric literals. This schema stores digests and identifiers as strings, and flags as Booleans. Call `commit_split(manifest, salt)` to validate the structure and compute the public digest. The hash covers the ASCII domain tag `fw-m8-private-split-v1`, a NUL byte, the salt and canonical ASCII-escaped JSON. Canonicalization sorts object keys, places inventory by source digest and edits in selection order, sorts each edit's challenge labels and uses compact JSON separators.

Call `verify_split(manifest, salt, published_sha256)` immediately before scoring and again before disclosure. It raises `CommitmentError` on malformed structure or mismatch. Keep the expected digest from the published SPLIT, not from a private working copy. Verify each artifact and runtime input against its registered binding, and check the separate candidate FREEZE and execution restrictions. The accepted isolation, physical eligibility and ancestry adjudication still require evidence outside the hashing function.

The synthetic controls verify deterministic selection and serialization, eligible reserve and lineage separation, sourced precedence, missing challenge and edit detection, stale and reused input bindings, salted reproduction and rejection of changed policies or artifact payloads.

```powershell
python -m pytest --noconftest -q tests/test_fw_m8_commitment.py
```
