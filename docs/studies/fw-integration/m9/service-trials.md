# Public service measurement plan

This is a preparation record under [M9](../../../FW_SOLVER_SPEED_TRIALS.md) and [M7 CONTRACT](https://github.com/M0ooBot/Optimizer/blob/f8bf5a88701dc2564e90684ebcd1bf7e626f5edd/docs/studies/fw-integration/m7/contract/CONTRACT-v1.md). The [status log](STATUS.md) records which handoffs actually arrived. No integrated experiment has been run under this plan.

## What each comparison can answer

| Question | Reference | One change | Before starting |
|---|---|---|---|
| Does the integrated workflow preserve the direct workload? | Fresh stock exhaustive study reference on the same host | Installed M7 stock direct client | DIRECT. Reconcile authenticated export, declaration, limits, work IDs and diagnostics, then label unmatched work separately. |
| What does evidence capture cost? | Full workload with normal publication | Same numerical work with a measurement-only sink outside the service | Compare per-case work and outcomes before interpreting the difference. The sink has no committed receipt and cannot meet any delivery target. |
| Do reductions change answers? | D, exhaustive stock direct | R, stock with each selected method | Same worker limits, priority and stock binary. Record every estimate and omitted dispatch and check the direct answers. M7 owns supported method IDs. |
| Does the binary change any output? | R | F, matching work on the exact private binary | Isolated gates, approved binding, matching deck and evidence fingerprints. Every fresh native point has the same outputs and diagnostics. |
| Does another worker help? | Five retained workers | Six retained workers | Separate M7-approved ceiling, same methods, binary and policy, measured headroom and actual mesh admission. Reject a six-worker claim if only five ran. |
| Can priority reduce waits without starving other work? | Unchanged ready queue | One reviewed policy on admitted jobs | SPLIT, M7 adapter, public duration replay and frozen numerical limits on waits and regressions before the live comparison. Keep worker count and binary fixed. |
| How long does the proposed release take? | Stock control and declared fallback if different | Exact integrated CANDIDATE through the normal client | Bind every revision, configuration and binary. Rerun if the selected combination changes. TIMED follows the evidence. |

The original B19 harness has fixture-specific controls. If another wing has no matching historical harness, identify that gap. Do not adapt the wing to fit a B19 assertion or present a changed workload as integration overhead. A projected six-worker gain and an isolated native improvement cannot be combined to predict a service result.

## Workload and timing register

Use the M0 B19 export and M0 B06 light export confirmed at CONTRACT. Their offline CG counts are nine and 17. Bind the full intent, workbook, catalog, mission and eligibility for each workload again before execution. Preview and actual declaration have to agree, including gaps for unsupported diagnostics. Include every applicable signed control, powered state, variation, grid and cruise check, VSM sweep and eligible flow5 evaluation. Preserve original alias links, operating points, retries and estimates. Keep the uncut installation, W9 open and the legacy default.

For each compatible pair, designate reference A and change B. Use separate per-arm server lifetimes with one fresh-server cold sample, then three paired warm samples on the same servers. Reset numerical state between requests. No overlapping requests. Use the order below before any repeat of a contaminated pair.

| Workload | Cold | Warm 1 | Warm 2 | Warm 3 |
|---|---|---|---|---|
| B19 | A, B | B, A | A, B | B, A |
| B06 | B, A | A, B | B, A | A, B |

Reserve CPUs 0–7, one math thread and up to 12,288 MiB for the entire service allocation. Recheck admission at each launch. Include the client, coordinator, retained contexts, concurrent diagnostics, active process trees and unspent claims. Record the minimum of budget headroom and host-available headroom, sampling cadence, pressure, peak RSS and actual maximum concurrency. A separate constrained control uses two retained workers on CPUs 14–17 and 4,096 MiB if support and admission allow, tracking the [M6 reference](../m6/performance/README.md). Keep it out of nominal medians. No OpenFOAM or lifting-line dispatch. Check machine storage and do not delete someone else's evidence to make room.

Start the monotonic request clock at client submission. Record the server start separately. Record receipt of geometry, first case-specific aerodynamics, launch, low speed, provisional CG, complete grid and cruise evidence, and committed delivery. Preserve the original receipt when an observation is retracted, its replacement and final support. Distinguish client timestamps from event production. Include queue, preparation, capture, cleanup, publication and transport in elapsed time. Keep interrupted and failed attempts outside successful comparisons and expose each reason. Record paired changes, ranges, warm medians, absolute target misses and all work changes. Keep cold and warm samples separate. Repeat both arms after contamination. Recondition restarted servers and preserve the extra warm-up.

## Required run-specific decisions

Before dispatch, publish the source and build identities, configuration hashes, mission and plan digests, expected counts and evidence, workload eligibility and exclusions, admitted resource profile, attempt order, host window and comparison tolerances. Derive them from the actual DIRECT or CANDIDATE handoff. Before testing any priority policy, publish the maximum launch, last-grid, unrelated-ready and oldest-job waits and permitted changes from its matching reference, plus the policy's dependency and duration inputs. Observe final cruise, final parent and dependent completion. Selection by trace replay alone carries no speed claim.

M7 controls the public configuration registry and dispatch. Under CONTRACT only `stock-direct-v1` is initially allowed. M8's evaluator owns independent correctness. Offline timing arithmetic cannot establish aircraft eligibility, scientific parity or adoption. The complete [M9 gates](README.md) and the [decision rules](../../../FW_SOLVER_GENERALIZATION.md#83--independent-checks-and-decision-rules) apply to their respective comparisons.

## CANDIDATE measurement register · 16 December 2026

**Scope.** Use M7 [CANDIDATE at `3f273682a0148bfa5d7cb1e445b33dde3f928593`](https://github.com/M0ooBot/Optimizer/blob/3f273682a0148bfa5d7cb1e445b33dde3f928593/docs/studies/fw-integration/m7/candidate/README.md), source `de3bd999c077e7c7dbba3ab9d10bd3a967fa283a`, Plane UI `ab64350cd9e9277579e2417f2d2068f5659f8c9e`, unmodified wheel SHA-256 `07b3c5265e29604fbbe16bacc003808d93f1b6120f8dc3fb291c9bff4f85bfb5`, runtime model `1bfe21780f626837606f393437315a5c46cfd68c5d70b26fd3d4be2b3668f6ce`. Follow the deployment and diagnostic digests in that handoff. Require the recorded CPython 3.12.14 runtime and stock AVL `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a`. The corrected earlier pilot and its study controls stay separate. M8 SPLIT and EVALUATOR READY remain the public dependencies. No blind data.

| Arm | Request and configuration fingerprint | Server selection |
|---|---|---|
| D, reference A | `stock-direct-v1` • `e62d6d94ef330a172f78012d244aecdca7413bc2ee2dbf6f29798711d1e3206c` | Static, stock only. Measure independently as the proposed fallback. |
| R, change B | `stock-reduced-v1` • `683753ce83ac707cb756831db9aa2e2c6d5b2512bc5c37fd24bcd5f63dd3fec2` | Static, stock, explicitly enable `--routine-experiment stock-reduced-v1`. Evaluate the two policies together. |

M7 nominated no distinct F. Exclude private executables, promoted priority, six workers and the individual reductions from this comparison. Preserve the standing cold and warm order above. Run B19 first, then B06. For each workload independently verify installation, matched physical inputs, preview and the per-arm plan. Bind B19 D to `4207a0c04bf336a9b07c06548d7c0ef45412073abe62295353622e43137346ea`, R to `f5d76390694fafc0df1843c753b29ea242ee0af5311128f21863b7012ea8e925`, and B06 D to `31b685aafd41e9a68ad3752a9b8b6a26cae7defdfc1a6179cc7cfd0009f83da4`. Derive B06 R by preview and publish its fingerprint before measurement. Expect 151 logical entries on B19 and 159 on B06. Retain B06's two excluded flow5 translations. M7's B19 sample had 275 versus 178 AVL starts, four flow5 processes on each arm, and no terminal estimates in R despite 168 provisional ones. Reconcile the actual ledger in each attempt. Do not assume a fixed number of replacements or infer savings from announcements.

**Separate constraint.** The installed service exposes no 4,096 MiB memory ceiling. Do not induce memory pressure or modify admission. Use one cold B19 D then R pair on CPUs 14–17 with the server and request CPU limit set to two. Require two workers, two admitted slots, one math thread and the normal 12,288 MiB admission in matching previews. Record as a CPU-only control. It supplies no M6 memory comparison, warm median or independent timing claim. Other eligibility, instrumentation, exclusion and delivery rules above remain in force.

**Capacity and sequencing.** The 16 nominal requests and two cold constrained controls run serially. One B19 D and R pair at the prior independent durations would take about 51 minutes. Four would take about 3 h 24 min. Two B06 arms at the original B06 D duration give about 1 h 41 min for four pairs. B06 R costs and two-worker behavior are unknown. Multiplying the B19 single-pair cost by 5/2 gives a rough 2 h 8 min planning allowance for the separate constraint. Allow extra time for preflight, archival checks, pressure and contaminated pairs. These figures are scheduling estimates only.

B19 public records used about 776 MiB for D and 539 MiB for R, plus client evidence. Four pairs alone could retain over 5 GiB. Budget separately for overlapping working files and publication, resource logs and the remaining workloads. Inspect actual host storage between workloads. Retain full raw artifacts outside Git and publish verified compact indices with hashes. Move only verified public archives to separate storage, with private operator files isolated. Pause before an unsafe submission. Preserve every attempt. Report an incomplete campaign as incomplete, without filling missing rows from development runs.

For these 18 CANDIDATE submissions, use separate public design copies on the same exFAT volume through WSL 9p for every arm, Linux disk-backed private capture and scratch, and the same installed wheel. Keep the 9p cost inside the observed request. This choice avoids filling the host volume and limits delivery claims to the tested storage configuration. The four earlier corrected-wheel development arms use their own common Linux filesystem. Never combine or subtract timings across those two groups. Require at least 2 GiB per planned submission free on the public destination before each workload, and at least 2 GiB available on each of the public destination, Linux scratch and actual Windows backing volume before each submission. Monitor changing capacity. Report footprint observations as sampled lower bounds on peaks.
