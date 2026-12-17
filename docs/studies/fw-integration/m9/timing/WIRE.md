# Candidate wire evidence and local replay

The original `wire.jsonl` and `capture.jsonl` files contain process identifiers, process start ticks, identifiers derived from those fields, and an absolute operator result location in committed progress. The separate resource stream contains root and descendant process identities. These originals stay in the sealed local capture. Compressing them preserves those fields. No original progress stream or raw process snapshot was added to Git.

Every original wire and capture digest matched the corresponding attempt in the published attribution. The raw progress messages and monotonic arrival stamps also matched between the wire log and the normalized capture for every attempt. Each resource stream matched its original audit digest.

| Campaign | Verified attempts | Wire progress records | Capture records |
| --- | ---: | ---: | ---: |
| B19 nominal | 8 | 7,448 | 7,464 |
| B06 nominal | 8 | 6,148 | 6,164 |
| B19 constrained | 2 | 1,874 | 1,878 |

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

The public histories retain observation sources, support, replacement links and signed-roll estimate retractions. They supply derived milestones and work summaries. The complete ordered native attempt and case-accounting events, the client receipt clock at ordinary milestone retraction, raw wire payloads and original process observations require the sealed files. Public delivery of the original client event traces remains outstanding under this privacy boundary.
