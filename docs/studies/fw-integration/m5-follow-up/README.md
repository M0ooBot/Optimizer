# M5 follow-up · B19 decisions · 16 December 2026

**Keep the five retained workers and promoted stock schedule. Advance the private AVL build to further controlled tests only.** The full warm median fell from 743.55 to 328.14 seconds with the private build. Complete CG and stability fell from 341.61 to 151.42 seconds. Both targets remain **missed**. The development engine and unproven paths stay opt-in. No change to installed AVL, default evaluation, verification authority or aircraft acceptance follows from these measurements.

[Protocol](campaign-protocol.md) · [Cold and warm results](results.md) · [Machine-readable comparisons](results.json) · [Diagnostics](diagnostics.md) · [Verification](verification.md) · [Replay and inventory](manifest.md)

## What ran

Each arm completed one cold and three warm requests in alternating order on the same eight logical CPUs. Each request covered the 147-row B19 roster, all nine grid stations and 24 cruise checks, both roll signs, the VSM sweep and both eligible flow5 diagnostics. All 16 committed. All 12 same-round comparisons passed the numerical, coverage, warning and work-count gates. Each request started 106 fresh AVL processes for 106 operating points with zero retries. Local flow5 state numbers changed in eight comparisons. The selected physical conditions and outputs were preserved. The incomplete W5 evidence remains visible.

| Warm median in seconds | Stock | Earlier cruise | Fresh workers | Private AVL | Target |
| --- | ---: | ---: | ---: | ---: | ---: |
| Bound geometry | 1.14 | 0.87 | 0.67 | 0.86 | 10 |
| First aerodynamic observation | 41.02 | 38.94 | 38.14 | 16.79 | 60 |
| Provisional CG and stability | 48.60 | 45.40 | 45.02 | 24.30 | Separate observation |
| Complete CG and stability | 341.61 | 314.86 | 330.39 | 151.42 | 90 |
| Preliminary low speed | 41.02 | 38.97 | 38.14 | 16.79 | 150 |
| Committed client receipt | 743.55 | 724.01 | 744.39 | 328.14 | 180–300 |

The [sealed M5 follow-up control](../m5/follow-up/results.md) had medians of 308.24 seconds for complete CG and 714.51 seconds for receipt. This study uses its own contemporary stock arm for paired attribution. The direct and phase-order controls remain available. Each intervention changes one factor. The measured gains cannot be added together.

## Decisions and next tests

- **Cruise scheduling** reduced the median worst parent wait from 276.64 to 147.91 seconds. Complete CG improved by 7.83%, in the review band. The last grid receipt slipped from 178.90 to 263.71 seconds, and total time improved only 2.63%. Retain the existing priorities. The next CG test should replay a bounded number of cruise promotions while reserving grid progress, then measure the selected policy with the faster solver. Check launch, slowest unrelated work and all grid and cruise outcomes again. The private arm alone still missed by 61.42 seconds. [Scheduling replay](cruise-policy-replay.md)
- **Worker lifetime** changed total time by +0.11% with 149 fresh worker processes versus five retained. Retain the pool and the separate fresh-process rule for every AVL point and retry. Keep mission-level AVL reuse disabled. Neither scheduling experiment establishes a repeatable overall gain above 5%.
- **Velocity summation** reduced median full time by 55.87%. The [isolated 24-run screen](native/velocity.md) and all four full pairs preserved the checked native evidence. Stage 8 requires resolution or explicit approval before adopting a change above 20%. Keep the measured binary experimental pending explicit adoption review, an independently reproducible build and wider geometry and condition checks. Its remaining receipt gap is 28.14 seconds. At unchanged costs, 1,473.79 summed AVL seconds divided by five workers leaves only about 5.24 seconds of a 300-second budget for imbalance and other work. Test six workers against five under the same eight-CPU and 12,288 MiB limits after checking admission and tracking actual memory. Keep the full roster and the same numerical gates. No six-worker performance claim is made here.
- **Recovery** now protects concurrent Linux worker cleanup and removes scratch even when fault evidence cannot be published. [Fault matrix](recovery/README.md) and [M6 constrained check](https://github.com/M0ooBot/Optimizer/blob/6a1d2364/docs/studies/fw-integration/m6/performance/README.md) cover different conditions. Native process-tree coverage is limited to WSL2. Windows checks cover portable behavior and controlled process outcomes.

## Limits on adoption

W6 and W12 still fail on all 24 cruise rows. The nine grid stations remain marginal. Keep the installed CG conclusion inconclusive, W5 open and the low-speed peak unresolved. W7, P1, W9 and W10 remain open. The model retains the uncut wing. A required motor or disc cutout still needs a real installation check and 15 mm post-cut clearance in CAD.

Both AVL builds reproduced the [bare B19 comparison](cfd/bare.md) against two historical OpenFOAM meshes. [Workbench review](cfd/workbench.md) records the qualification limits. No compatible finned CFD or physical dynamics validation was added. Continue with the [single M6 findings register](../m6/cfd/LEDGER.md) carried from sealed M5, with subsequent updates on the [M6 branch](https://github.com/M0ooBot/Optimizer/blob/codex/fw-solver-m6/docs/studies/fw-integration/m6/cfd/LEDGER.md). No new CFD solve was dispatched.

The follow-up experiments and recovery review are complete within the stated scope. M5 retains the two performance misses. Default adoption remains a separate decision.
