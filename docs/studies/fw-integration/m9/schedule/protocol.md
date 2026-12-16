# Scheduling replay protocol • 16 December 2026

Approved after [M8 SPLIT](https://github.com/M0ooBot/Optimizer/blob/3d6d3fd7a2c591cc150ab3ce5be03ec82ba200fa/docs/studies/fw-integration/m8/SPLIT.md), before any new candidate replay. The public commitment at `3d6d3fd7a2c591cc150ab3ce5be03ec82ba200fa`, status `097a9d6919a4ed38b5fb8e4f6fa655b5717998e6`, binds planning `af00dada76fa7b86069274c3127081b4c7b7c4c1` and M7 CONTRACT `f8bf5a88701dc2564e90684ebcd1bf7e626f5edd`. The proposed experiment changes only priority. Keep private inputs, the physical domain, workloads, diagnostics, binaries, production interfaces and defaults untouched.

## Workload and interpretation

Replay each of the four public [M5 private AVL B19 traces](../../m5-follow-up/README.md) at recorded job costs. Compare the promoted historical queue to each variant on the same graph from first dispatch to last completion. Include the initial cold trace as a guard and report three warm rounds separately. The primary analysis has five slots. Report a separate hypothetical six-slot analysis at the same fixed costs with a 12,288 MiB admission budget. Six slots do not imply feasibility on the live machine. Show priority, readiness, waits, durations, grid, cruise, opening, final parent and dependent, diagnostic completion, slowest unrelated job, total occupancy and applicable absolute misses. Retain aliases and count the provider once. Record residuals against the actual trace, including omitted coordinator and delivery time. Preserve every rejection.

Use a common deterministic simulator. Charge job durations from the trace only after dispatch. Estimate duration for ranking from the other archived rounds by structural phase, mode and primary status, with an explicit independent fallback for sparse classes. Keep actual run IDs, names and future measured durations out of policy choices. An identifier may link a dependency or trace entry. The adapter may reorder only fitting ready work after M7 admission and cannot create work, change dependencies or increase limits.

## Candidate definitions

Reference is the unchanged promoted priority, including oldest-job relief. Preserve opening precedence through priority 4, primary launch work through priority 6 and baseline selection while protected opening or primary launch work runs. Test exactly three variants with identical constraints, in tie order of cruise only, fast only and both. A targeted parent needs an unfinished same-phase dependent and must have waited at least twice its estimated duration. Prefer oldest, then larger estimate, then stable roster order. Allow at most one additional promotion in flight, counting running eligible nonopening parents conservatively. When an override could fire and a grid job fits but no grid job is running, serve the oldest fitting grid job first. Limit additional overrides to two when unrelated aerodynamic work fits, then serve the oldest such job before another override. Baseline fairness relief remains authoritative.

## Selection rules for this replay

Use unrounded seconds measured on the replay clock and apply **both** caps on every trace, including cold. The reference is the corresponding baseline simulation at the same worker count. These are experiment selection limits for the public B19 private traces. The 20 s and 30 s observation caps allow a small buffer over the archived initial wave. The grid must finish within the 90 s CG target and cannot absorb another large delay like the historical 85 s slip. The 135 s and 335 s wait caps reflect the slowest archived private rounds with roughly one extra job of headroom or less. The comparison caps further limit the cost of moving a ready parent forward.

| Observation | Maximum elapsed or wait | Maximum increase vs reference |
|---|---:|---:|
| First physical launch | 20 s | 1 s |
| Provisional CG | 30 s | 2 s |
| Last grid | 90 s | 10 s |
| Longest ready-to-dispatch cruise parent wait | 135 s | 5 s |
| Longest ready-to-dispatch wait outside cruise and grid | 335 s | 15 s |
| Complete CG | Report miss beyond 90 s | 3 s |
| Last job completion | Report miss beyond 300 s | 5 s |

Require identical work, protected opening precedence, admission and fairness. To nominate a variant for a live comparison, require every gate above plus at least 5% improvement in warm median complete CG or at least 2% improvement in warm median total pool elapsed time. Compare like-for-like medians. Prefer the largest percentage reduction in warm median complete CG, then total completion, then the tie order above. Decide independently by worker count. With no qualifying variant, retain the baseline and publish the failed tests. The 2% pool screen can justify a measurement, never an adoption claim. A replay excludes contention changes and cannot measure service speed. DIRECT, explicit M7 support, a separately reserved host window and actual paired execution remain required.
