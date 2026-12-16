# Public B19 priority replay

**Retain the historical promoted queue.** None of the three prespecified variants qualifies for a live comparison at five slots. The separate conditional six-slot analysis reaches the same disposition. [Frozen selection protocol](protocol.md) · [All replay and observed traces](results.json.gz)

## Five-slot comparison

The replay covers the cold trace and all three warm private AVL B19 traces. The table shows warm medians, in seconds after first dispatch. Positive percentage reductions mean faster completion. Each guard was evaluated on every unrounded sample against the baseline replay at the same slot count.

| Policy | Complete CG | Last completion | Complete CG reduction | Last completion reduction | Disposition |
|---|---:|---:|---:|---:|---|
| Historical promoted | 151.22 | 324.77 | — | — | Reference |
| Cruise only | 151.22 | 324.77 | 0.00% | 0.00% | Improvement screen missed |
| Fast only | 166.89 | 325.54 | −10.36% | −0.23% | Cruise-parent wait and complete-CG regressions in all four rounds |
| Joint | 151.70 | 322.58 | −0.32% | 0.68% | Timing guards met, improvement screen missed |

For cruise only, no dispatch qualified as an override. The policy returned the historical choice 404 times because no fitting target met the age threshold after prior guards. It returned the historical choice another 72 times because a structural cruise parent was already running, 92 times for protected opening or launch work and 28 times for historical fairness relief. The policy counted an already-running natural baseline cruise parent toward the one-parent limit. It preserved the existing dispatch sequence on all four traces.

Fast only made five targeted promotions in each trace. The first promoted fast parent displaced a ready cruise parent in each trace. The slowest cruise parent waited 14.71–16.34 s longer, and complete CG took 14.71–16.34 s longer. Joint made four targeted promotions per trace. Its first fast promotion displaced the final powered cruise dependent while leaving its off parent in place. That displacement left the longest cruise-parent wait unchanged and increased complete CG by 0.09–0.57 s. In both variants, the final pair at five slots changed from `cold-high.fast.off` and `.level` to `cold-high.launch.established.off` and `.level`. Earlier service of the last fast dependency therefore translated into little change in the request makespan. Warm median flow5 cruise completion moved from 304.95 s to 316.79 s in fast only and 313.10 s in joint.

The five-slot launch, provisional CG and last-grid medians were 16.68, 24.16 and 75.57 s across all four policies. The baseline's worst unrelated ready wait was 296.28 s at the warm median, versus 296.59 s for fast only and 293.63 s for joint. The historical baseline remained 61.22 s over the 90 s CG target and 24.77 s over the 300 s completion target at the warm median, before the separately recorded serial preparation and receipt intervals.

## Conditional six-slot comparison

| Policy | Complete CG | Last completion | Complete CG reduction | Last completion reduction | Disposition |
|---|---:|---:|---:|---:|---|
| Historical promoted | 124.54 | 280.69 | — | — | Conditional reference |
| Cruise only | 124.54 | 280.69 | 0.00% | 0.00% | Improvement screen missed |
| Fast only | 135.80 | 272.29 | −9.04% | 2.99% | Cruise-parent wait and complete-CG regressions in all four rounds |
| Joint | 130.18 | 278.30 | −4.52% | 0.85% | Complete-CG regression in all three warm rounds and improvement screen missed |

With six modeled slots, cruise only again made no overrides. The no-age-qualified-target and natural running-target guards accounted for 356 and 106 choices respectively. Protected work and historical fairness accounted for the other 134. Fast only improved the modeled warm end time by 8.40 s and increased complete CG by 7.30–14.22 s across all four pairs. Joint left the longest cruise-parent waits unchanged. It delayed warm complete CG by 5.29–6.31 s by putting a fast parent ahead of the last powered cruise work. All variants completed the grid at a warm median of 60.94 s. Even the conditional baseline misses complete CG by 34.54 s at the warm median.

The peak declared reservations were 8,960 MiB at five slots and 10,752 MiB at six. The hypothetical sixth slot fits those charges within 12,288 MiB. Retained context, host headroom, process-tree growth and contention can change actual admission and costs. This result supplies neither a six-worker admission decision nor a client delivery result. [Archived memory feasibility](../feasibility/README.md#admission-and-resource-limits)

## Clocks, controls and reproducibility

The replay reads the four private AVL samples from the pinned portable M5 release. It reconstructs the historical roster using the current pure roster implementation after checking its functions against the archived source. It likewise checks the baseline priority function against the archived scheduler and preserves the historical stable ordering, priority-4 opening, primary launch work and oldest-phase relief. Candidate decisions receive only fitting ready work, causal dependency state and leave-one-round-out duration estimates by phase, mode and primary status. Sparse classes fall back to the other-round phase median and then the pooled other-round median. The actual held-out cost is charged only after selection.

Each of the 32 scenarios retains the 147 declared cases, 149 pool jobs including VSM and both flow5 checks, 106 recorded fresh AVL operating points, the immediate reuse edge and the observed job costs. The replay retains original dispatch-to-coordinator-completion spans, including per-job admission and return processing. The immediate alias consumes its recorded coordinator forwarding interval and occupies no worker. Each dependency releases at its modeled settlement. The unchanged five-slot control differs by at most 0.074 s from the archived dispatch-origin observations used by the selection gates. Inter-job coordinator timing, concurrent load changes and client event delivery are outside that comparison. Only the five-slot residual is a reconstruction error. The six-slot residual is a hypothetical comparison against observed five-slot data.

The trace starts at first dispatch and ends at last coordinator completion. Per-request preparation before first dispatch was 0.043–0.134 s. Elapsed time from last settlement through the archived client receipt was 3.01–3.17 s. Those observed serial intervals remain separate from every replay and threshold. All opening commitments and per-dispatch fit, priority rationale and fairness records are preserved, including rejected variants. The compressed JSON retains both clocks, distinct per-case readiness, dispatch, finish and ready wait, the grid and cruise endpoints, and all fast parent/dependent chains and final waits.

A repeat of this experiment requires only Python and the tracked public evidence. It starts no native process and publishes no service result. The M7 direct workflow changes scope relative to the historical B19 harness. These observations do not establish timings or eligibility for that service. Future client comparisons require the exact public M7 method and unchanged comparable work. [M9 service trials](../service-trials.md)

```powershell
python -B docs/studies/fw-integration/m9/schedule/replay.py --verify docs/studies/fw-integration/m9/schedule/results.json.gz
python -B -m unittest discover -s docs/studies/fw-integration/m9/schedule -p 'test_*.py' -v
```
