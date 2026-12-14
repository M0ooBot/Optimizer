# Study 2 | Integration and performance

Experimental plan · 14 December 2026 · Start after reviewing [Study 1](FW_STUDY_1_STALL_BRIEF.md) and [Study 1B](FW_STUDY_1B_STALL_METHODS.md)

**Decision.** Which parts of the [proposed architecture](../FW_SOLVER_ARCHITECTURE.md) preserve the required evidence while delivering useful results within 60 seconds and routine completion within 3–5 minutes? Keep experiments separate from production. Do not change an aircraft requirement as a consequence of timing results.

## Establish comparable workloads

1. Record the Study 1 disposition of each low-speed quantity and the Study 1B evidence for each design variable. Keep directional guidance separate from absolute limits. Use supported methods within their validated range. Keep unresolved questions visible. If the nonlinear model remains unqualified, continue the independent integration tests and retain the original W7 comparison.
2. Freeze versions, settings, resource mode, input manifests, direct reference methods, cases and tolerances before each comparison. Start with the [existing fixtures](../FW_RUNTIME_FIXTURES.md), [screen results](../FW_SCREEN_RESULTS.md) and frozen B19 archive identified in Study 1. Cover all six fixture roles in [the regression suite](../FW_SOLVER_ARCHITECTURE.md#8-measure-performance-from-the-first-working-component). State what a positive control actually verifies. Record unfilled roles as gaps.
3. Time the current public development request, direct calculations over the proposed cases and the proposed progressive request separately. Report both the common subset and the additional work. Keep full verification separate. A shorter screen cannot establish equal verification time.
4. Run the [early CPU and GPU comparison](FW_STUDY_2_RUNTIME.md) once the optimized CPU baseline is available. Continue the CPU experiments if an accelerator build is unavailable.

Before starting a run, declare finite experimental limits following [Stage 7](../FW_SOLVER_ARCHITECTURE.md#7-schedule-work-and-publish-progress). Record unique states, refinement steps, CG splits, inner iterations and all attempts per case and request. Distinguish numerical stopping criteria from the wall-time goal.

## Experiments

### 1. Establish a headless flow5 reference

Build a standalone C++ worker against pinned flow5 v7.58 and its matching XFOIL. Replay the existing script inputs from the frozen study. Match geometry, axes, controls, normalization, mesh and solver settings. Compare induced and profile contributions, total forces, moments, strip closure, coverage, refusals and wall time. Test multiple requests in one process, including a same-size geometry change and a clean restart. Retain the script route as the reference.

Use one polar per reference process and verify plane, polar, angle and strip identities. The previous multi-polar export overwrote strip files at shared angles. Test isolation of failed polar imports and incomplete outputs. Previously, reusing `.plr` files produced an incomplete B19 matrix and a Windows access violation on the rectangle. Start with polars generated in the same process.

For each relevant backend, replay A → B → A with a different same-size mesh, a changed polar and a failed intermediate solve. Compare with fresh processes using identical inputs and initialization. For path-dependent cases, replay opposite sweep directions separately and preserve their histories. The [archived B19 adapter report](https://github.com/M0ooBot/Optimizer/blob/7ee65fea58c91c74c5b9592afe211769bf32a6ea/docs/studies/fw3-issue-28/adapters/README.md) found 2.413 N ascending and 2.329 N descending at 4°. Confirm the scheduler never merges those paths.

### Profile drag comparison

- **A** uses XFOIL for every required profile polar.
- **C** uses NeuralFoil for broad coverage and XFOIL near important operating conditions. Define the selection rule before looking at the scores.

Match geometry, lift, flow, controls and case coverage. Use measured tunnel drag for accuracy. Test the proposed 15% relative error target at representative cruise points with positive measured drag. Also report absolute error, paired coverage and failures. On B19, include fins and deflected controls. Report differences in trimmed power and endurance as sensitivity unless independent observations exist. Include preparation and retries in elapsed time.

Prefer A if accurate, sufficiently covered and consistently within the routine time goal. Choose C only for meaningful end-to-end savings with preserved accuracy and coverage. Report remaining gaps if neither qualifies.

### 2. Check sparse characterization and coupled trim

Compare fixed-reference AVL plus matched-lift drag with direct solutions at withheld conditions. Start with the sparse samples in [Stage 3](../FW_SOLVER_ARCHITECTURE.md#3-characterize-the-wing-on-demand). Vary control sign, CG, mass, atmosphere and speed. Test the proposed 1% interpolation target on key nonzero outputs. Predeclare absolute tolerances near zero, equilibrium residual limits and bounds on force, moment and control errors. Report errors at governing conditions individually.

Check power-off pitch balance, powered equilibrium, thrust feasibility, full-throttle climb and directly recomputed residuals. Record each refinement trigger and stop reason. Test large solver disagreement, an unsupported polar and a failed refinement. Require explicit gaps and no false passes. Separate the effect of changing solvers from interpolation error by comparing direct and interpolated results from the same model first.

### 3. Check the feasible CG search

Compare the predicted intervals against the original grid and independent direct checks at boundaries, proposed CG, nearby rejected points and interior locations. Include a narrow feasible interval, disconnected intervals and missing evidence between valid points. Test moment transfer at fixed state separately from retrim. Count false exclusions and inclusions, boundary errors, missed governing cases and direct calls avoided. Inspect every changed decision before recommending adoption.

Vary transverse and vertical CG along each mass track. Rebalance thrust and evaluate stability derivatives at the new trim. Carry interpolation and model uncertainty through the equilibrium and control reserves to the CG boundaries. Directly check ambiguous margins. Require a conservative bound before excluding an unsampled interval. Keep unsupported intervals unresolved.

### 4. Replay the progressive solve

Try early fixed-speed cruise work alongside stall and independent CG calculations. Test both completion orders and a failed guard. Exercise a shared prerequisite, a solver retry, exhausted retries, memory-limited execution and cancellation. Force a response that repeatedly requests new points without converging. Verify that refinement stops within the declared work limits and independent results survive. Separately let a slow successful case run past five minutes to completion. Check provisional supersession, retained partial observations and deterministic final evidence. Confirm that no automatic investigation starts.

Distinguish a failed high-mass sibling from a valid W7 speed that exceeds its requirement. Test orderly stop-and-save with out-of-order results separately from ordinary cancellation. Inject a worker crash, stale inputs and failed cleanup. Check that each forbidden publication leaves no saved run. Timestamp client receipt of the first provisional evidence, corrections and final reply, and log server cleanup and publication order.

## Deliverables

Use the [Stage 8 timing and regression rules](../FW_SOLVER_ARCHITECTURE.md#8-measure-performance-from-the-first-working-component). Alternate build order. Report cold runs and at least three warm repeats per compared configuration, including medians and ranges. Identify the longest dependency chain and count calls, iterations, mesh or matrix rebuilds and retries. Propose numerical workload budgets and finite retry policies from those measurements.

Provide a replayable evidence package and a recommendation per component. Explain any changed aircraft decision, missing coverage, runtime regression and unresolved numerical discrepancy. Label isolated speedups separately from complete request timings. Submit the findings for review before production changes.
