# M9 · Performance trials for the integrated solver

Draft · 16 December 2026 · [Integration](FW_SOLVER_INTEGRATION.md) · [Independent evaluation](FW_SOLVER_GENERALIZATION.md) · [Measurement rules](FW_SOLVER_IMPLEMENTATION.md#2-measurement-and-advancement-rules)

Follow the [three-session master spec](FW_SOLVER_PARALLEL_PLAN.md) for permitted work before SPLIT, CG feasibility, host reservations, integrated measurement and fallback qualification.

**Goal.** Deliver useful evidence early and shorten the complete development request while preserving the same engineering decisions. Start on the public development set. Keep M8 aircraft, answers and timings unavailable to people selecting settings.

## Starting point

The [M5 follow-up](https://github.com/M0ooBot/Optimizer/blob/6608412a2b4af704bde5066227737d0f7b31fdac/docs/studies/fw-integration/m5-follow-up/README.md) measured these B19 warm medians in the study harness. Both columns used the same powered prediction and selective roll settings with five retained workers and 106 fresh AVL processes.

| Observation | Stock AVL | Private VELSUM | Target |
|---|---:|---:|---:|
| First aerodynamic result | 41.02 s | 16.79 s | 60 s |
| Provisional CG | 48.60 s | 24.30 s | Report separately |
| Complete CG and stability | 341.61 s | 151.42 s | 90 s |
| Final receipt | 743.55 s | 328.14 s | 180–300 s |

The private build still needs 61.42 s off complete CG and 28.14 s off delivery. Summed private AVL time of 1,473.79 s implies idealized floors of 294.76 s with five workers and 245.63 s with six at unchanged cost. Resource contention and dependency waits can erase the difference. The last grid result already slipped from 178.90 to 263.71 s in the earlier cruise experiment. A faster first endpoint cannot satisfy the complete assessment target.

## Trial order

1. **Measure the integration cost.** Reproduce the public control through M7 and the study harness on the same host with identical methods. Keep a separate full direct stock run for correctness. Explain changes in case identities, support, call counts and delivery cost. Measure capture costs on full workloads by pairing normal publication with a measurement-only sink on the same numerical work. Label the sink incomplete, ineligible for performance targets and never available through the design service.
2. **Rebuild the private binary.** Have a second operator reproduce the [velocity-only change](https://github.com/M0ooBot/Optimizer/blob/6608412a2b4af704bde5066227737d0f7b31fdac/docs/studies/fw-integration/m5-follow-up/native/protocol.md) from identified stock sources. Record source hashes, patch, compiler, libraries, flags, object order, CPU features and executable hashes. Explain any non-identical build and independently qualify each binary. Use private paths. Do not replace installed AVL, combine the pivot experiment or enable native process reuse.
3. **Check numerical equivalence first.** Repeat the archived trim and both signed commands. Exercise new public geometry, multiple control surfaces, offsets, nonzero rates and control signs. Include target counts below, at and above 64 and a nonmultiple in a larger matrix using a kernel test if necessary. Check complete coverage and preserved source order. Compare stock and private on new full native decks. Retain raw outputs, status, warnings, strips, CPOML, loads, derivatives, trim history and process counts. Apply the frozen isolated timing and RSS gates. Require byte agreement on the specified native numerical outputs for this same-toolchain optimization. Classify any difference before further use. Do not loosen tolerances after inspection.
4. **Vary worker count alone.** On the numerically qualified binary compare five and six retained workers on eight logical CPUs, one math thread per library and 12,288 MiB total. Include coordinator, workers, native processes, retained state and concurrent diagnostics in admission. Recheck reservations for the actual mesh. Record peak process-tree memory, minimum headroom, queuing, occupancy, affinity and pressure. Reduce concurrency when necessary and label the effective configuration. No claim for six workers if only five fit.
5. **Test scheduling separately.** Use public duration traces to explore earlier service for long-waiting cruise parents and the last fast-flight dependency chain. Base priority on dependencies, wait and estimated duration without matching B19 names. Preserve the opening launch work, oldest-job fairness and grid progress. Freeze maximum allowed waits and regressions against the reference before running. Compare the selected policy with the unchanged policy using the same binary and worker count. Record the slowest unrelated job, last grid result, cruise completion, final parent and dependent. A trace replay selects an experiment and cannot establish a speedup.
6. **Measure the actual combination.** Repeat stock versus the chosen package through the normal M7 client. Record direct, reduced and accelerated outcomes separately. If a change fails, retain the last eligible configuration and rerun the combined check with that exact fingerprint. Hand one frozen candidate to M8. Never add gains measured in different arms.

## Rules for every timing claim

- Predeclare eligible public cases, settings, cold startup, warm conditioning, alternation, exclusions and evidence gates. Use B19 and at least one different public wing for complete service claims. Report a constrained run separately. Apply one cold request per arm and at least three alternating warm pairs per workload and configuration. Preserve all attempts, ordered samples, medians, ranges and paired changes. Rotate the starting arm across workloads.
- Clock from submission through committed client receipt, including queue, preparation, diagnostics, serialization, publication, cleanup and delivery. Report first geometry, aerodynamic result, launch result, low-speed evidence, provisional CG, complete CG and final receipt. Use the [original target definitions](FW_SOLVER_IMPLEMENTATION.md#2-measurement-and-advancement-rules). Keep failures and partial runs visible outside the successful timing sample. Let valid work finish beyond five minutes.
- Isolate timing windows from other heavy jobs. Log overlapping computation, host pressure, thermal or frequency information where available and resource allocation. Retain contaminated results and repeat both arms in a clean window. Leave the ongoing CFD investigation running independently. No OpenFOAM dispatch inside optimizer timings.
- For native, worker and scheduling changes require unchanged physical case and evidence bindings, numerical outputs, warnings, classifications, support, governing cases and work counts except the intended worker changes. Normalize only documented nonphysical IDs and timing fields. A change to workload requires its own direct comparison and explicit accounting for every omitted or estimated result. Apply [M8 decision gates](FW_SOLVER_GENERALIZATION.md#83--independent-checks-and-decision-rules).
- Apply the existing advancement bands and review any large apparent improvement as carefully as a regression. In particular, the measured 55.87% gain requires an explicit investigation before promotion. Quantify absolute misses even when relative gains are large. Keep provisional and complete observations distinct.

**Exit.** Publish the build recipe, reproducibility results, paired numerical and timing reports, raw traces, decision table per change, failure cases, resource limits and exact candidate configuration for M8 and M10. If the private build fails, continue evaluating the stock service and withhold the private path. A missed timing goal can lead to a documented experimental release. It cannot be reported as a pass.
