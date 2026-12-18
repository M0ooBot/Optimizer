# M6 adoption review

**Keep the successor experimental.** Continue to use the legacy evaluator by default. The saved-results tools and the companion Plane UI view are suitable for supervised inspection of existing records. They confer no verification authority. The first practical use is to inspect the governing cases, check the raw evidence, and propose a separate revision. No solver change has been accepted for routine design decisions.

This 16 December 2026 review covers Optimizer `8d0049cf`, the [Plane UI implementation](https://github.com/M0ooBot/Plane-UI/tree/ab64350cd9e9277579e2417f2d2068f5659f8c9e/ui/spec), the [constrained timing source](performance/source-check.md) and the [M5 follow-up protocol](../m5-follow-up/campaign-protocol.md). All 16 nominal requests completed. **None met the 90 s complete CG or 300 s final reply targets.** No partial or fault trial enters the paired comparison.

## Timing and disposition

These are warm medians in seconds for three alternating repeats, with observed ranges for the two missed targets. The [complete table](../m5-follow-up/results.md) includes each cold observation, all ranges, geometry, first launch and low speed. The [machine-readable report](../m5-follow-up/results.json) retains each client receipt, work counters, seven held-out cases, the critical paths and all 12 paired checks.

| Configuration | First aero | Provisional CG | Complete CG and stability | Committed reply |
|---|---:|---:|---:|---:|
| Stock, five retained workers | 41.02 | 48.60 | 341.61 (338.09–362.23) | 743.55 (706.49–755.04) |
| Earlier cruise dispatch | 38.94 | 45.40 | 314.86 (307.17–320.96) | 724.01 (695.08–739.85) |
| Fresh request workers | 38.14 | 45.02 | 330.39 (317.50–346.30) | 744.39 (724.44–750.77) |
| Private AVL velocity build | 16.79 | 24.30 | 151.42 (145.79–156.76) | 328.14 (323.97–347.88) |

All arms met the geometry, first aerodynamic observation and low-speed targets. Each run accounted for 147 cases with 91 supported, 20 unresolved and 36 estimate-only. All had 106 fresh AVL processes, 48 electrical solves, 300 trim iterations and no lifting-line attempts. All 12 comparisons passed the exact count, report, case evidence, attempt inventory, VSM and flow5 checks. No disagreement in decision, support, applicability or compared numerical quantities emerged. Seven samples overlapped other AVL work on the host. The [per-window telemetry](../m5-follow-up/host/rollup.json) recorded no competing AVL, flow5 or OpenFOAM process pinned to campaign CPUs. The lowest sampled available memory was 7.53 GiB. Treat small timing differences cautiously.

1. **Keep stock and five retained workers as the experimental reference.** Fresh workers changed the warm reply by +0.11% and required 149 worker processes instead of five. Worker retention never licenses reuse of native AVL processes. The old M5 median was 714.51 s. The new 743.55 s is 4.06% higher. The 341.61 s complete CG median is 10.83% above the old 308.24 s. These cross-campaign observations warrant investigation, without attributing causality to the source changes or host load.
2. **Keep earlier cruise dispatch available as a separate test.** Median maximum cruise-parent wait fell from 276.64 to 147.91 s. Complete CG improved 7.83%, but the last grid result moved from 178.90 to 263.71 s. The final reply improved only 2.63%, within the normal variation band. The grid delay and the absolute CG miss rule out promotion. Test a bounded parent priority with explicit grid and launch wait limits before revisiting it.
3. **Keep the private AVL binary isolated.** The 55.87% improvement warrants separate review under the advancement bands. It still misses complete CG by 61.42 s and final delivery by 28.14 s. In every stock and private warm trial the cold high-mass fast power-off case and its level-flight dependent closed the critical path. Median dispatch wait for that first case was 670.3 s stock and 296.3 s private. Summed native time divided by five gives ideal floors of 693.99 and 294.76 s. Median stock publication took only 0.107 s. Prioritize verified native cost reduction and earlier release of the final dependency chain. Repeat against the same physical cases and check signed controls, full coverage and both stability governors. No installation or default change is authorized.

## Decisions for the designer

| Evidence | Decision and scope |
|---|---|
| [Saved B19 review](review/A-repeat.md) | Preserve the original W7 failure and identify the unsupported extrapolation. The 4° bare replay moves 28.94 percentage points of lift share into ±150 mm between methods. Check loading and trimmed weight support before reshaping the wing. Neither historical method establishes stall. |
| [Finned cruise](cfd/REPLAY.md) | All 24 cruise conditions fail both modeled stability criteria. The warm high-mass aft power-off state governs. Prioritize a matched signed sideslip check and independent inertia and rate-derivative evidence. Do not infer dynamic damping from steady CFD. |
| [Roll and launch](../m5/diagnostics.md) | Retain both directions and the 10 m/s nominal-pitch setting that the low-pitch estimate missed. The reduced roster leaves 36 settings estimate-only. W5, W7, P1 and W10 remain open. No incomplete check can reject a candidate. |
| [Geometry and installation](README.md#what-this-sample-tells-the-designer) | Keep the centreline motor and disc stations visible. Preserve the uncut aerodynamic and mass models and all original optimizer evidence. Allow motor and disc overlap during study. W9 requires actual CAD relief for both and a 15 mm swept-disc clearance check. |
| [Design changes](review/README.md) | Require an independently reproducible edit, recomputed inputs and matched cases before interpreting a change. The controlled fin trial demonstrates the process. Its dimensions are not recommendations for B19. Advice stays separate from scoring. |

## Methods and rollback

| Method | Eligible use | Restriction |
|---|---|---|
| Saved read API and Plane UI | Read existing runs, inspect support, compare matched loads and examine explicit parent revisions | No recomputation on read. A changed shape needs its own revision. Unverified comparisons withhold numerical deltas. |
| Legacy development, full evaluator and finalist workflow | Existing policy and prerequisite rules | No promotion of development evidence to verification. Historical reads preserve the original verdict. |
| Explicit `fw-successor-m1` | Single finned warm forward expected power-off cruise and compatible child on Linux or WSL | Experimental. Other selections require the appropriate study harness. No silent fallback or mixed-engine lineage. |
| M5 queue and reductions | Reproducible B19 studies with the declared settings | Keep direct and phase-order controls. Leave variation and selective-grid reductions off. No prefix or failed attempt counts as routine completion. |
| VSM sweep and flow5 | Diagnostic evidence with state and coverage checks | Four of nine VSM states are supported. Preserve both pitch warnings independently of axial closure. Do not add flow5 drag to reported drag. |
| Native AVL experiments | Isolated comparisons only | Stock AVL remains the reference. Every operating point and retry starts a fresh process. Native process reuse stays disabled. |
| Archived lifting-line and independent CFD data | Historical and cross-method diagnosis | Zero successor lifting-line calls. No OpenFOAM inside routine scoring, no new CFD run in this review and no transfer of accuracy from unmatched cases. |

To roll back, omit the engine selector or explicitly choose `legacy` on the **next** request. Keep the saved parent with its original engine. The [rehearsal](compatibility.md) exercised both switch directions, a real deduplicated child, stale and invalid selections, and readback of both generations. A default change requires a separate explicit approval. Disabling the optional Plane UI bridge leaves the saved data and agent access intact.

## Evidence and replay

- [Diagnostic acceptance](acceptance.md), [regression runs](verification.md) and [four independent reviews](review/README.md) preserve the initial failures, corrected cases and unassessed questions.
- [Real capture pairs](cost/README.md) and [synthetic storage pairs](cost/SYNTHETIC-PAIRS.md) separate read and storage overhead from aircraft runtime. A full-routine capture-off reference remains unmeasured. The complete routine clock includes publication and client delivery.
- [The reduced-resource run](performance/README.md) and the [M5 recovery matrix](../m5-follow-up/recovery/README.md) distinguish a slow complete run from injected faults, cancellation, an invalid request and partial evidence. Linux supervision is required. Windows exercised portable logic and process outcome classification. Whole-VM loss was not induced.
- The [ten-item register](cfd/LEDGER.md) and [offline handoff](cfd/rehearsal/README.md) preserve the evidence boundary. Review newly published studies at the next checkpoint and reopen only affected decisions. FW-4 remains separate.
