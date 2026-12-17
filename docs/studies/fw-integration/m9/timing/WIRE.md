# Candidate progress archives and local replay

The public archives preserve all 15,470 progress payloads in receipt order, with their exact client monotonic nanosecond timestamps. They are deterministic JSONL projections of 18 sealed attempts. The original `wire.jsonl` and `capture.jsonl` contain process identifiers, process start ticks, derived identities and absolute committed result locations. These originals and the resource observer streams stay in the sealed local capture.

Every original wire and capture digest matched the corresponding attempt in the published attribution. The raw progress messages and monotonic arrival stamps also matched between the wire log and the normalized capture for every attempt. Each resource stream matched its original audit digest.

| Campaign | Attempts | Progress records | Public gzip SHA-256 |
| --- | ---: | ---: | --- |
| [B19 nominal](b19/wire.jsonl.gz) | 8 | 7,448 | `7fe4b137d0f732bac4595511852067334b4a8722a38f6d3c850e71cc15960876` |
| [B06 nominal](b06/wire.jsonl.gz) | 8 | 6,148 | `ff81490d6eabcc1ceb35d8794f6f4efbe1f512f2d7f0182313a83e31072b5f47` |
| [B19 constrained](constrained/wire.jsonl.gz) | 2 | 1,874 | `ddf9c5a53671340eaebafd8ef6f874ed29dfc6be64d2d5b2f79dd7d8032ed415` |

Each campaign header binds the audit report, attribution, decoded audit details and original capture index. Each attempt header binds the two sealed original progress files and records the client submission and structured-response timestamps. Payloads retain the public case IDs, conditions represented in progress, counters, estimate and replacement links, diagnostics, server-relative clocks and evidence digests. The projection removes `committed.result`. It replaces the run ID, including its occurrence in the geometry observation identifier, with the same token throughout each attempt. Process IDs and process start ticks receive separate attempt-scoped tokens. The AVL and Flow5 attempt IDs and their source references use those same process tokens. Anonymized identity fields have string values. Use the outer export schema `fw-m9-public-progress-wire-v1` to interpret this projection.

The exporter rejects unreviewed payload fields, vocabulary or identifier formats. It uses canonical JSON with one record per line and gzip with zero modification time and an empty original-name field. The reviewed compression runtime was the WSL Python 3.12.14 environment. A different zlib release can compress the same decoded stream differently. Standalone verification checks the supplied archive digest, canonical payloads, case and work-counter reconciliation, native start/reap and reuse joins, and audited observation and commit clocks.

```sh
m9=docs/studies/fw-integration/m9
"$SERVER_PYTHON" -I -B "$m9/timing/wire_export.py" verify "$m9/timing/$KEY" \
  "$m9/timing/$KEY/wire.jsonl.gz" --expected-sha256 "$PUBLIC_WIRE_SHA256"
```

Set `KEY` to `b19`, `b06` or `constrained` and use the corresponding public gzip digest. For byte-for-byte local reproduction with the sealed originals, add `--capture "$PRIVATE_CANDIDATE_ROOT/$KEY/live-01"` to the verification command.

## Verify and replay the private originals

Set `PRIVATE_CANDIDATE_ROOT` to the sealed local campaign area. Choose `KEY` and the digests from the table below. Run from the repository root. The attribution command checks the published audit, decoded detail digest, disk stream and sealed campaign files, including each original wire, normalized capture and ordinary result. It emits a path-free report and reads no saved D: result index. The separate checksum command verifies the original process samples without exposing their contents.

```sh
m9=docs/studies/fw-integration/m9
"$SERVER_PYTHON" -I -B "$m9/timing/attribution.py" "$PRIVATE_CANDIDATE_ROOT/$KEY/live-01" \
  --evidence "$m9/timing/$KEY" --report-sha256 "$REPORT_SHA256" --disk-sha256 "$DISK_SHA256"

printf '%s  %s\n' "$SAMPLES_SHA256" "$PRIVATE_CANDIDATE_ROOT/$KEY/live-01-samples.jsonl" |
  sha256sum --check --status
```

| `KEY` | `REPORT_SHA256` | `DISK_SHA256` | `SAMPLES_SHA256` |
| --- | --- | --- | --- |
| `b19` | `159ef1981e7ae5e9aa2c26c9789ca75b88a75fe20183199ea77b0701d38bd2ce` | `99460b3a3042223db039d306cd17468aa5fa2667d47984fc73999cce9c457322` | `6934ba71dc712e14d3ec8ffd4305e7ca1a029ae7ec85762cb8d42263093d10b7` |
| `b06` | `dea6e2890ef700e6163491c408e384260eaa50d0963111cf93181224f4dedfbd` | `d4dafac44e28dd742092729c05c47db24a2ca007efb259f962b7e7b3e6c41dc0` | `31cc288e49e9c2dcd513e07dd493e0e3b7fbc425c931fda1aaa35cf80974fc92` |
| `constrained` | `a84a33529efb3e160d13a7ed74302ca37f69c3c291bd9e869cb7403daac0968c` | `fe9ada554a27125728719155e2a9a5d2992721996d0e88470c3763e7de2d13ba` | `b6290209014b0968eb91c2959747228f8542b9484c055e0e645c8792f1d7d7a5` |

## What the public ledgers can replay

The published ledgers reproduce the reported milestone table for all 18 attempts. Match each attempt in `report.json` to its `kind: attempt` row in `details.jsonl.gz`. Start with every key in `client.milestones_s` unset. In `observation_history` order, retain the first qualified receipt for each milestone. Keep a retracted provisional CG observation for its original provisional milestone. Require the complete CG observation to be final and unretracted. Reconstruct committed delivery from the later of `client.commit_event_s` and `client.response_s`. This replay reproduced the entire milestone table exactly for each attempt. [Client reconstruction](../client/measure.py)

The public histories retain observation sources, support, replacement links and signed-roll estimate retractions. The existing `details.jsonl.gz` files retain the original public service run identifier inside the geometry observation identifier. The new progress archives map that compound identifier and supply the ordered native and case-accounting events and exact client receipt timestamps at ordinary milestone retractions. The sealed originals are required to verify original payload bytes and formatting, real process identities, the result path, the structured MCP result body and raw observer measurements. The standalone checker validates the public projection and its audit links. Access to the sealed originals is required to reproduce every projected record directly from the original wire.
