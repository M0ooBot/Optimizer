# M6 adoption review

**Keep the successor experimental.** Continue to use the legacy evaluator by default. The saved-results tools and the companion Plane UI view are suitable for supervised inspection of existing records. They confer no verification authority. The first practical use is to inspect the governing cases, check the raw evidence, and propose a separate revision. No solver change has been accepted for routine design decisions.

This checkpoint covers Optimizer `a25e429e`, the [Plane UI implementation](https://github.com/M0ooBot/Plane-UI/tree/74ce839f89933338de98eea7414c026a97354d01/ui/spec), the [constrained timing source](performance/source-check.md) and the [M5 follow-up protocol](../m5-follow-up/campaign-protocol.md). The nominal campaign is still running at this checkpoint. No partial timing result enters a paired comparison.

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
