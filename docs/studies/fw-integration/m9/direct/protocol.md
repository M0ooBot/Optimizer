# DIRECT scheduling comparison • 16 December 2026

**Question.** Does the historical promoted-CG switch justify one live comparison against M7's actual static priority? The [first replay](../schedule/README.md) tested extra overrides on top of the M5 promoted queue. M7's [public DIRECT run](https://github.com/M0ooBot/Optimizer/blob/27ca95cee0d2f8f5aef95abc481d0092e4b7850f/docs/studies/fw-integration/m7/direct/README.md) used neither promotion switch and finished its last cruise row very late. This new protocol concerns a different workload and reference. The three previous variants remain rejected.

## Comparison frozen before testing

Use only public B19 run `fw_routine-0f04552c56704bebb3a7d23a98ee0b60` at service `ee043e14f6efc4f5504986cc68c79e04c6f133ea`. Require original scheduler SHA-256 `74a593ee5bb69f1e7e06847b06612d6c88c68153c293afbde6d03227e9a2d993` from the published archive and verify its binding to the client evidence. Compare static order to `prioritize_cg=True` with `earlier_cruise_parents=False`. Change nothing else. M7 owns any later live adoption. M8 SPLIT `3d6d3fd7a2c591cc150ab3ce5be03ec82ba200fa` applies. No hidden material or new geometry.

Replay on five slots, eight logical CPUs, one math thread, 11,904 MiB worker admission and 384 MiB coordinator reserve. Preserve all per-job claims, actual prerequisite removals for direct full-power launch, immediate reuse, 16 local gaps, diagnostic work, protected opening, oldest relief and stable roster ties. Check the 133 pool dispatches and 275 AVL starts against the real run. Keep all actual process starts distinct from attempted points and in-process VSM calls. Allow only admitted, fitting ready jobs to move. Use structural phase, priority and readiness. No case-ID matching, access to realized duration for priority or changes to numerical support.

Charge per-job recorded service spans at dispatch. Use common clock endpoints, from first dispatch through final settlement, and document local handling and any recorded overhead. Keep pre-dispatch and post-settlement client time separate. Verify the static baseline against the scheduler observations before interpreting differences. Require the same work graph and dispatch count, priority and admission feasibility, and maximum residual of 2 s per reported launch, provisional CG, last grid, complete CG and last completion milestone. Report any order divergence and withhold selection if it changes causality or breaks these bounds.

## Nomination limits

Apply the following bounds to the same-trace simulation, without rounding. This is a one-trace screen for further investigation. A single functional sample cannot establish an improvement.

| Metric | Maximum allowed in candidate |
|---|---|
| First physical launch | 80 s and reference + 1 s |
| Provisional CG endpoints | 50 s and reference + 2 s |
| Last grid | 295 s and reference + 5% |
| Longest cruise parent ready wait | 1,560 s and no increase |
| Longest ready wait outside grid and cruise | 1,800 s and reference + 90 s |
| Final pool settlement | Reference + 30 s |
| Complete grid and cruise stability | At most 80% of reference elapsed |

Opening limits protect the observed first wave. Grid can absorb at most about one twentieth of its old cost. The unrelated budget allows roughly one full additional multi-point job, and total work may slip by less than one normal single-point stock interval. Require a substantial CG improvement because even a 20% reduction leaves the 90 s target far away. Report grid, cruise, fast, launch, diagnostic and last dependency shifts along with complete CG and final pool misses against 90 and 300 s. Keep baseline if any check fails. A successful screen may justify a separately registered live test with exact workload and parity controls. Never add savings across comparisons or change production priority from this replay.
