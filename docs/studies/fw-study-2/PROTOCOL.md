# Study 2 experiment register • 14 December 2026

The [integration brief](plan/FW_STUDY_2_INTEGRATION.md), [hardware brief](plan/FW_STUDY_2_RUNTIME.md) and [architecture](plan/FW_SOLVER_ARCHITECTURE.md) are snapshots of the designer's working planning checkout at bddcbb05 plus local edits. Their links retain the original planning paths. Use the study directories for results. Base commit 017941d6db8f1be0701a93a53c988eed50cbd285 pins all earlier evidence. The parent verification passed before comparison, including 102 archive, 272 Study 1 and 515 Study 1B hashes and 24 recomputed tables.

## What carries forward

[Study 1](../fw-study-1/README.md) permits secondary attached lift only for the demonstrated FX 100k range. For B19 keep AVL as an attached numerical reference. Local section loading, trim residuals and pitch and roll responses are diagnostics. Maximum lift, separation onset and progression, minimum controllable speed and remaining control authority lack physical support. [Study 1B](../fw-study-1b/README.md) finds no qualified directional or absolute stall criterion for sweep, washout, taper or section change. Preserve the bare neutral LL16 W7 estimate of 9.054 m/s and its 1.2× launch basis for continuity, including the extrapolation gap. Keep P1, all aircraft decisions and production unchanged. B19 remains uncut. No assumed motor or disc relief, no W9 closure.

## Cases and controls

| Role | Pinned input or result | Comparison |
|---|---|---|
| Rectangle | [flow5 script archive](../fw3-issue-28/adapters/flow5-raw.zip) git blob 89eb9e0404eb208343d6722f9fc5829eac457974 | AR4 NACA 0012, 1 m by 0.25 m, neutral. Numerical reference, signs and closure. |
| B06 | [screen evidence](../../../tools/data/fw3-runtime/fw-screen-results.json) git blob 2130b242e0ced58fcaac82533a18f43897567ff4 | Historical 17 stations blocked. A screen alone cannot refresh full verification. |
| B19 | [frozen archive](../fw3-issue-28/baseline/b19-frozen.tar.gz) SHA-256 170576000436dcd8c06dc44837729d69726936da0dc85816e167ea2d6520e4e8 | Separate bare neutral and installed command cases with their own force, moment and area conventions. |
| Feasible numerical control | Same screen file, compact-light indices 0–4 | Five full CG passes. W8/W9 still open. |
| Infeasible numerical control | Same file, aerodynamic-end indices 2, 3 and 30 | Survive screen but fail deeper checks. A retained point need not pass. |
| Numerical challenge | [path comparison](../fw3-issue-28/adapters/README.md) and missing polar, narrow interval and disconnected synthetic probes | 4° histories differ, about 2.413 vs 2.329 N. Preserve history and unresolved evidence. |

Separate archived controls from newly run cases. Each experiment records cases, finite limits and settings before comparison. No wall-time target stops a solve. Keep cold and three warm repeats distinct and alternate configurations. Use the architecture's Stage 8 regression bands on comparable evidence only. Shared-host timing is exploratory. Record missing coverage and treat an unsupported decision as unresolved.

## Profile drag and geometry gate

This is a retrospective comparison. Use the [original clean C. Fox MH45 blocks](../fw3-issue-28/sections/mh45-provenance.json) and [Study 1 matched-lift rules](../fw-study-1/sections/PROTOCOL.md). Include all nine Reynolds blocks and all 40 eligible points. Primary cruise subset has positive Cd and 0.2 ≤ measured Cl ≤ 0.6, chosen for moderate positive section loading. Require at least 80% paired coverage in each represented block and absolute relative Cd error ≤15% at each scored cruise point. Report every miss, absolute errors, denominators and gaps, including individual wake variation. No transfer from a two-dimensional tunnel model to whole-aircraft drag accuracy.

A uses XFOIL throughout. C uses NeuralFoil broadly and XFOIL where target Cl is 0.30–0.50 inclusive, on deflected controls or below 0.50 NeuralFoil confidence. Use at most one targeted XFOIL path per requested operating branch and Reynolds number, no filling over gaps or model averaging. Freeze any further B19 station selection before computing new predictions. Keep preparation, unsupported states and failed retries in the comparison. Prefer A only if accurate, covered and on time. C needs the same evidence and at least 15% repeatable complete-request savings to recommend a switch.

Compare the measured midspan contour with the common analytic fit and actual solver panels. Check the raw closed edge separately at matched lift. Quantify how many classifications or support decisions change. Exclude geometry-sensitive claims where the variants straddle the target or a required variant is unsupported. Report section fit, wake scatter and unknown spanwise shape separately. No tuning to observed drag. Use Study 1's 160-panel, 160-iteration XFOIL settings and medium NeuralFoil, Mach 0, Ncrit 9 and free transition. Limit each geometry and Reynolds path to 121 angles and two attempts per state, at most 1,024 paths per strategy per trial. No CG splits or equilibrium iterations in section scoring.

## Progressive fault replay

Exercise both completion orders, guard failures, high-mass failures vs valid over-limit speeds, dependency sharing, retries, memory admission, cancellation, orderly stop, crash, stale inputs, cleanup failure and nonconverging refinement. Use at most 16 unique states per case and 64 per request, four refinements, four CG splits, 12 equilibrium iterations per state and two attempts per state including initial work. Cap attempts at 32 per case and 128 per request. A slow success must actually pass 300 seconds without a goal cutoff. Record evidence receipts, cleanup and publication ordering. Disallow automatic investigations and publication after cancellation, crash, stale inputs or failed cleanup. Keep orderly partial saves visibly incomplete.
