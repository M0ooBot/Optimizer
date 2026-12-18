# M5 decision · 15 December 2026

**Keep the successor experimental.** For the next B19 comparison, use a five-worker ready queue, share exact available-power results within one request, deliver verified grid matches immediately, and prioritize the remaining cruise and CG work. Enable powered prediction and selective roll explicitly. Leave variation and selective-grid reductions off. Retain stock AVL 3.52 with a fresh process at every operating point. Keep the phase-order and direct controls available.

The user gets useful aerodynamic evidence in **38.26 s** and an early view of the two CG endpoints in **42.90 s** at the warm median. The complete nine-station and cruise stability assessment takes **308.24 s**. The final committed reply takes **714.51 s**. All 28 timed requests finished. Every one missed the complete CG and routine targets. These results support further development and leave production adoption open.

[Diagnostic annex](diagnostics.md) · [First comparison](original/results.md) · [Matched follow-up](follow-up/results.md) · [Physical discrepancies](cfd/LEDGER.md) · [Regression and replay checks](verification.md) · [Offline inventory](manifest.md)

## What changed the result

| Question | Matched observation | Decision |
| --- | --- | --- |
| Did the reductions preserve decision evidence? | On the same ready queue, warm receipt fell from 1,760.76 to 712.64 s. Starts fell from 273 to 106. All four pairs met the reduction gates. | Keep both reductions opt-in. Report 36 estimate-only roll settings alongside the 12 direct commands. |
| Can scheduling alone explain the first timing comparison? | Only one of four phase-versus-queue pairs passed equal-work checks. Job placement changed how often workers filled their local electrical caches. | Preserve [the failed comparisons](campaign01-electrical-audit.md). Repeat both controls with a shared request cache. |
| Does the queue help at equal work? | With 48 electrical solves and 106 AVL starts in every follow-up request, changing phase order to the queue with worker-served aliases reduced warm receipt from 850.17 to 714.95 s. | The 15.91% reduction cleared all four paired comparisons. The queue still delivered complete CG later than phase order. |
| Can the client see the two endpoints earlier? | Forwarding an exact match directly moved provisional CG from 67.70 to 42.38 s. | Deliver the verified match when its source settles. Keep the direct readout and its source identity. |
| What improved complete CG? | Promoting ready cruise and grid jobs moved complete CG from 666.41 to 308.24 s, a 53.75% reduction. Warm receipt moved from 718.88 to 714.51 s. | Preserve the opening and ready primary launch work, then give an unrelated fitting job a turn after three promoted jobs. The sub-1% receipt difference is within ordinary variation. |

The original and follow-up schedules both ran one cold and three warm requests per arm. The [original protocol](campaign-protocol.md) has three arms. The [executed follow-up protocol](cg-follow-up-v2-protocol.md) has four. Its 16 comparisons passed the decision, numerical, diagnostic and work gates. The [three-arm draft](cg-follow-up-protocol.md) and [fixed-duration priority replay](cg-priority.md) document intermediate experiments. Use the measured four-arm comparison for the decision. Reversing order leaves inner and outer positions paired. Treat the ranges as descriptive.

## Remaining work

The complete CG observation overshoots 90 s by 218.24 s at the warm median. In the slowest promoted warm run, cold high-mass aft power-off cruise waited about 280 s before dispatch. Its powered child finished at 346.09 s. Test earlier service for long-waiting cruise parents while retaining the launch and starvation checks. A proposed station still needs every required piece of evidence.

The full reply overshoots 300 s by 414.51 s. The promoted arm used a median 3,337 summed native AVL seconds. Even perfect occupancy of five workers would need about 667 s if per-call cost stayed unchanged. At that cost, a five-worker 300 s budget fits under half the observed native work before other operations. The [measured component costs](native/attribution.md) point first to velocity summation, then factorization. Test one native cost or directly verified state-count change against the retained controls. The [isolated pivot experiment](native/pivots.md) distinguishes the stock CPOML fault from scheduling. In the [complete cold numerical pair](native/private-pivot-pair.md), the private build matched stock across 147 case rows, all 106 fresh AVL attempts, VSM and both flow5 checks. That qualifies the isolated numerical change on B19. Performance and safe mission-level process reuse remain unproven.

The real [worker and deadline controls](faults/README.md) cover fresh and retained contexts, concurrency, changed references, geometry and polar inputs, and constrained memory. No eligible solver had a separate inter-job session-preference opportunity on this roster. VSM continuation remains internal to its sweep. The standalone worker matrix supplies numerical checks. A full routine comparison of fresh versus retained workers and a full fault matrix across supported platforms remain open. Keep the experimental path isolated during M6 compatibility work.

The [decision checkpoint](cfd/CHECKPOINT.md) retains all 24 modeled W6 and W12 failures, the nine marginal grid stations and inconclusive proposal, four dispatched gaps, 16 declared gaps and seven held-outs. Both flow5 pitch warnings remain visible. W5, W7, P1, W9 and W10 remain open. No OpenFOAM work entered routine dispatch. The original uncut mass and aerodynamic models remain in force. The centreline motor is at x = 394.7 mm, with thrust point and disc centre at x = 427.0 mm, all at z = 16 mm. Both the motor and nominal 254 mm disc may overlap the uncut wing. The actual relief and 15 mm post-cut disc clearance require final CAD. See the [recorded installation](../m4/installation.png).

## Evidence and replay

The branch starts at e717be8c. The [entry record](entry.md) verifies the M4 evidence and repeats the stability and combined replays. Both campaigns used clean LF checkouts, the same B19 export, the matched M4 Python environment, one math thread per library, CPUs 0–7 and a 12,288 MiB request cap. Temporary files were on the Linux home filesystem because the WSL temporary volume was almost full. The host also ran background Windows work and intermittent offline development checks. Linux swap was already occupied. No host-memory wait was recorded during the nominal requests. The per-request pressure snapshots and traces travel with the samples. The isolated native study, native worker controls and diagnostic pair were outside the timed comparisons.

| Study | Frozen revision | Replay and audit evidence |
| --- | --- | --- |
| Original | 8c3c5a06bd97cba9174868c8375c95cbfd46ccd4 | [12 sample release](original/release/release.json) · [Machine-readable report](original/results.json) |
| Follow-up | 8205c98985991719ced151c1ec7f6c2b8fa8a5c4 | [16 sample release](follow-up/release/release.json) · [Machine-readable report](follow-up/results.json) |

Use the [inventory instructions](manifest.md) to verify a fresh checkout. Use the [publication instructions](publication.md) with the selected release directory and campaign name m5 to replay the frozen request, its native data and the comparison gates. The original controls include cold-queue-direct. The follow-up includes cold-immediate-alias-promoted-cg. Neither offline verification nor saved evidence inspection requires a new aerodynamic solve.
