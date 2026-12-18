# Study 2 | Early CPU and GPU concurrency benchmark

Planning note for the [integration study](FW_STUDY_2_INTEGRATION.md). Run after review of Study 1 and [Study 1B](FW_STUDY_1B_STALL_METHODS.md). Keep the production optimizer unchanged during this experiment.

## Question

On the designer's laptop, can offloading part of one solve to the GPU shorten the wait for useful results or completion while the CPU does other required work?

The [previous B06 replay](../FW_SOLVER_PERFORMANCE_REVIEW.md#does-the-gpu-help) measured 10.590 s with eight CPU math threads and 11.454 s with GPU-assisted AVL across 19 sequential states. Both used the CPU for factorization and iteration. The replay left simultaneous independent work untested.

## First experiment

Use an isolated instrumented harness. The [existing screen benchmark](../../tools/benchmark_fw_screen.py) disables acceleration with an explicit CPU limit and starts request timing after session initialization. Keep CPU limits and GPU selection independent. Record cold process startup separately, then use identical client request and receipt boundaries. Require evidence of actual device operations and transfers. Label silent CPU fallbacks and exclude them from GPU timings.

1. Freeze the same inputs, cases, solver settings and numerical checks for both configurations. Use the same power mode and CPU and memory limits. Record hardware, software versions, worker counts and math threads.
2. Run the optimized CPU baseline with independent tasks scheduled concurrently. Compare it with the same work using one GPU worker for the AVL velocity products while the CPU runs independent calculations such as section polar generation. Reuse the earlier research build if available and verify the matrices belong to the current geometry. Record any missing backend. Keep this an exploratory benchmark.
3. Check that a new same-size lattice refreshes the GPU buffers. Replay the original after the change and compare both against independent fresh references. If a compatible GPU batch implementation is readily available, separately try offloading NeuralFoil while AVL stays on the CPU. Leave a new GPU implementation for a later decision.
4. Start with a small representative replay. If the integration path is available, repeat the best configuration and CPU baseline through the same B19 development request. Label partial replays separately. A replay alone cannot establish a complete solve speedup.

## Measurement and decision

- Alternate the order of configurations. Record a cold run and at least three warm runs each. Include startup, transfers, synchronization, retries, cleanup and result publication where applicable.
- Report time to first useful aerodynamic result, elapsed time to completion, median and range, peak RAM and GPU memory, and the intervals in which useful CPU and GPU work overlapped. Identify which task delayed completion.
- Compare raw results within predeclared numerical tolerances, coverage, convergence, margins and decisions. Flag any missing cases or differences. Faster runs with less evidence do not count as speedups.
- Report seconds saved and percentage reduction against the optimized CPU baseline. A repeatable 15–20% improvement in complete solve time is a proposed reason to investigate further. GPU support remains optional. The 3–5 minute development target never terminates a run.

Use the same timing boundaries for the [flow5 profile drag comparison](FW_STUDY_2_INTEGRATION.md#profile-drag-comparison). Hold the drag strategy fixed when comparing hardware.
