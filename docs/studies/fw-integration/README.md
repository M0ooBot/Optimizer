# Flying-wing successor integration

**[M6 saved evaluations and adoption review](m6/README.md)** covers offline inspection, the Plane UI report, blind design exercises and rollback. The default development engine remains unchanged. See the [M5 timing decision](m5/README.md) and [follow-up campaign](m5-follow-up/campaign-protocol.md) for the performance controls.

M0 freezes the reference fixtures and plans a bounded routine workload. M1 measures one real case through the experimental request lifecycle and preserves evidence that can be read offline. See the [implementation milestones and measurement rules](../../FW_SOLVER_IMPLEMENTATION.md).

## M0 fixture and planner evidence

- The [fixture inventory and verifier](m0/fixtures.md) reconstruct the pinned Study 2 B19 inputs, control cases and archived comparisons. Each control's established scope and unresolved labels are recorded.
- The [v2 dry-run planner](m0/plan.md) derives cases and dependencies from the mission and reserves finite work for primary cases and applicable diagnostics. Its replay covers the compressed ledger, workload variants and paired planner timing without starting a solver.

## M1 native case and lifecycle evidence

- The [native protocol](m1/native-protocol.md) and [finned and bare results](m1/native-results.md) document AVL trim, native strip geometry, force closure and lifting-line exclusion.
- The [experimental client](m1/client.md) shows how to submit the case, receive provisional output, cancel or explicitly stop-and-save, and read stored arrays. The [lifecycle fault replay](m1/faults.md) records injected-failure, deadline, cleanup and publication tests.
- The [client benchmark and replay](m1/benchmark.md) covers the finned B19 power-off cruise at source `b32fdfc620224735af8aa746c8b66cb1bc16476b`. It records two fresh servers, cold and paired warm requests, and a capture-off control. The compressed evidence bundle preserves two complete saved runs and every timing sample. Later lifecycle hardening has separate verification. Full-routine performance remains unmeasured.

## M2 direct reference evidence

The [M2 status and evidence](m2/README.md) covers refreshed M1, isolated AVL, profile and VSM checks, the opt-in client and the paired accumulated M2 reference workload.

## M3 direct mission evidence

The [M3 status and evidence](m3/README.md) covers the expanded direct B19 mission, its controls, and the scope of the numerical and physical checks.
