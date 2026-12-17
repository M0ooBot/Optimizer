# M8 public recovery budget

Run from the Optimizer checkout. The historical command reads three small Git report blobs at the pinned M9 source revision, verifies their raw SHA-256 and uses the final structured client response. The calculator requires Python's standard library and Git only. [Recovery specification §5](../../../../../FW_SOLVER_PUBLIC_RECOVERY.md#b--independent-public-challenge-and-readiness) · [Decision policy](../../decision-policy.md#operating-envelope) · [Scorecard](../../scorecard.md)

```powershell
python docs/studies/fw-integration/m8/recovery/budget/budget.py
python -B -m unittest discover -s docs/studies/fw-integration/m8/recovery/budget -v
```

## Historical observations

One cold observation plus the warm median per arm for remaining requests reproduces the first-round planning scenarios. D and R are distinct in this historical nomination, with F identical to R. Submit-to-receipt times already include publication. The CPU-only comparison is a separate cold pair, about 109.10 minutes D and 74.22 minutes R. Its D observation exceeds the 90-minute ceiling. No warm estimate comes from that control. [First-round M8 budget](../../timed/budget.md) · [Timed disposition](../../timed/disposition.md)

| Scenario | Historical D/R requests | Three distinct arms | B19 response hours | B06 response hours |
| --- | ---: | ---: | ---: | ---: |
| Twelve registered designs | 24 | 36 | 22.34 | 11.47 |
| Add one exact review edit with its existing matched parent | 26 | 39 | 24.20 | 12.42 |
| Add a parent if required by the protocol | 28 | 42 | 26.06 | 13.38 |

B19's required-edit scenario already exceeds 24 hours before setup, independent checks, verification and contingency. B06 provides a separate public sensitivity. Both nominal campaigns had zero qualifying warm pairs. These observations supply no readiness credit and do not bound private runtimes. The per-arm saved-index gzip totals omit native and Flow5 files, scheduler and input snapshots, captures, scratch and transfer overhead. The prior 48 GiB allowance was provisional. Combined allocated bytes and sampled public disk peaks do not establish compressed evidence size or the peak scratch component. [M9 pinned source note](https://github.com/M0ooBot/Optimizer/blob/c75f42c2c4dd945723effd5b9b3b6c64c5b7a6e5/docs/studies/fw-integration/m9/recovery/SOURCES.md)

## Rebudget from TIMED 2

Pass a JSON file of independently reviewed public measurements as the only CLI argument. Use the exact candidate, workload, diagnostics, client and intended path. Keep B19 and B06 measurements separate. For each arm, use a representative cautious schedule and retain all observations behind its evidence digest. Repeat for each public workload used to challenge the envelope. Baseline times use the supplied cold planning duration and the longest measured warm receipt. Document the choice of cold count and use the longest cold observation when multiple are available. Treat a missing final receipt or incompatible measurement as an open gate. Offline replay, commit-only measurements and estimated publication savings cannot stand in for final receipt. Reserve only costs outside the measured receipt intervals as overhead.

| Input field | Required content |
| --- | --- |
| `evidence` | Literal `public-timed-2` |
| `candidate_binding_sha256`, `timed_2_sha256`, `independent_budget_review_sha256` | Public SHA-256 values binding the exact candidate, sealed measurements and M8 review |
| `role_bindings` | D, R and F with SHA-256 configuration bindings. Equal bindings collapse to the first role in D/R/F order. Supply `collapse_evidence_sha256` documenting why the configurations are identical. |
| `registered_designs`, `extra_review_parents` | At least 12 registered designs and the number of additional parent executions per distinct arm if required. The calculator always adds one exact review edit per arm. The already matched parent is counted once. |
| `arms` | Object keyed by every distinct retained arm |
| Per-arm receipt fields | `measurement_sha256`, `receipt_clock` set to `submission_to_final_structured_response`, `cold_receipt_s`, `longest_warm_receipt_s`, and `cold_requests` per arm |
| Per-arm storage fields | `archive_scope` set to `complete`, the largest measured `largest_compressed_archive_bytes` per full attempt, and `contingency_repeat_slots` for infrastructure repeats |
| `setup_s`, `independent_checks_s`, `verification_s`, `contingency_s` | Explicit positive host-time allowances. Include reviewer work, independently rebuilt governing and boundary decks, checks, recovery and incidental work as applicable. Account for each cost once. |
| `other_compressed_evidence_bytes`, `peak_live_scratch_bytes`, `host_reserve_bytes` | Complete off-request evidence, largest measured or conservatively bounded simultaneous live scratch, and the host reserve, in bytes |
| `storage` | `path_kind` set to `isolated_encrypted`, `verification` set to `independent_public_dummy_pass`, the `public_dummy_custody_recovery_sha256` record, and current `protected_free_bytes` and `physical_backing_free_bytes` |

The registered budget roles are D for exhaustive stock direct, R for stock with the candidate reductions and F for the candidate binary on R's workload and settings. Retain all three when the nomination combines reductions and acceleration. AD is the accelerated-direct public comparison on matched D work and has no separate registered budget row. Its timing does not qualify a reduced F. [Registered matrix](../../../../../FW_SOLVER_PARALLEL_PLAN.md#shared-compute-and-qualification-rules) · [Public recovery comparisons](../../../../../FW_SOLVER_PUBLIC_RECOVERY.md#sequence-and-restart-rules)

The calculator checks the 90-minute limit on the longest observation and the 24-hour envelope on serial first attempts, time outside receipts and reserved repeat slots at 90 minutes each. The slots only size contingency. The protocol permits one identical repeat per affected attempt for a documented external interruption and requires retaining the first attempt. The storage calculation doubles the compressed evidence for all first attempts, reserved repeats and off-request evidence, then adds live scratch and host reserve. Include native objects, eligible Flow5 evidence, committed results, scheduler and exact inputs, and public captures where applicable. Put reviewers' records and independent decks in the off-request allowance if held separately. Compare against the smaller measured free capacity of the protected allocation and its physical backing. For a split-volume plan also verify every volume's peak allocation and shared backing independently. [Capacity and stopping rules](../../PROTOCOL.md#capacity-and-stopping-rules)

The program checks arithmetic and input shape. An independent reviewer must authenticate the named digests, eligibility and scope. Even with all three budget checks true, READINESS requires the separate public candidate and TIMED 2 reviews. Private execution additionally requires explicit M7 FREEZE, split verification in custody, verified resource and isolation prerequisites, and an exclusive reservation. Preserve the registered denominator and disclose incomplete work at the permitted scope. [Recovery sequence](../../../../../FW_SOLVER_PUBLIC_RECOVERY.md#sequence-and-restart-rules) · [Custody rules](../../PROTOCOL.md#selection-and-custody)

## Required custody and recovery trial on disposable public data

1. Provision the intended encrypted isolated path after checking current physical backing capacity. Use disposable public files with a representative file count and size distribution and a complete inventory of relative file names, lengths and SHA-256 digests. Confirm the intended evaluator can write and recover and other accounts cannot browse or read restricted bytes. Exercise the reviewer account with parent-only access. Check caches, logs, telemetry, working and temporary files, backups, recovery keys and publication locations. Verify the absence of synced, shared or Git-backed copies. Keep paths, identities and keys out of public records.
2. Stage, compress and durably publish through the intended path. Time preparation, hashing, compression, write, flush, independent reopen and final client receipt separately. Record file and byte totals, compressed archive sizes, sustained throughput, and simultaneous scratch and destination high-water marks, including staging, transfer, verification and recovery copies. Check the guest filesystem, actual physical backing and each storage destination. Explain any sampling gap or bound it conservatively.
3. Use disposable copies for corruption, interrupted transfer, cancellation and storage exhaustion. Verify each case rejects completion or exposes an incomplete state and leaves prior committed evidence recoverable. Read back on both clients. Recover clean evidence from the separate protected copy, compare every length and digest, and verify the recovered file set has no missing or extra entries. Record handling time and overlap and repeat an interrupted transfer until verified final receipt.
4. Seal a public, path-redacted inventory and the verified result for each check, including failures. Use that record for the custody and recovery digest only after independent verification. Recheck free space, peak allowance and throughput on the same intended path. A shared exFAT free-space reading gives no custody credit.
