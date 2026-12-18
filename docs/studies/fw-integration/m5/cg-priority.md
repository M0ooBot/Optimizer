# Ready queue CG priority experiment

The cold direct control delivered comparable CG at 1,650.92 s. The grid itself was complete near 272 s. Cruise stability variation work waited behind other ready phases, including the warm direct roll matrix. This experiment changes how ready work competes for capacity after the protected opening and ready primary launch jobs. It keeps the dependency graph, signed roll selection, physical declarations, native call allowances and flow5 selection policy.

The experimental queue promotes ready cruise and grid cases, including relevant day and mass variations, after ready primary launch jobs. When an unrelated aerodynamic job can fit, at most three promoted dispatches precede service of the longest-ready unrelated job that fits. Flow5 remains below ready aerodynamic work. Existing opening priorities still choose the forward and aft cruise references, both launch seeds and the sweep before promoting the variation rows. The runtime switch is available on the standalone queue arms only.

    python -m tools.fw_m5_benchmark run --arm queue-direct --prioritize-cg --memory-mib 12288       --inputs "$fixture" --avl "$avl" --flow5-worker "$flow5" --output "$trial"

## Offline result

Within each cold sample, all four replay scenarios use the same measured per-job execution durations, five workers, the captured memory allowance, and the same measured preparation and publication tails. The replay verifies the committed result and worker trace hashes, mission identity, original process identities and deck bindings, a clean worker exit, complete case and diagnostic rosters, and dependency and client receipt timing. It reorders committed work without running a solver or recomputing physical observations. A model job duration spans native worker start through coordinator receipt, or the pool start through coordinator receipt for flow5. Simultaneous completion is idealized and the model does not simulate host memory pressure, context resets or scheduling jitter. Immediate aliases forward at zero modeled duration and occupy no worker. The [replay evidence](cg-priority-replay.json) records all modeled stages, maximum ready wait by phase and the original result digest.

| Cold direct scenario | First aero s | Provisional CG s | Comparable CG s | Complete receipt s | Worker jobs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frozen client measurement | 37.34 | 147.86 | 1,650.92 | 1,736.17 | 150 |
| Same priorities, replay | 36.78 | 145.17 | 1,631.99 | 1,745.09 | 150 |
| Immediate aliases only, replay | 36.78 | 43.96 | 1,631.97 | 1,745.09 | 149 |
| CG priority only, replay | 36.78 | 140.07 | 587.89 | 1,725.74 | 150 |
| CG priority and immediate aliases, replay | 36.78 | 43.96 | 594.39 | 1,712.75 | 149 |

The replay preserves the first five jobs and 273 native starts across all four scenarios. The last primary launch case finishes at 225.43 s in all four. Priority alone moves comparable CG 1,044.10 s earlier than the modeled control. In the combined arm, the final flow5 comparison finishes 21.95 s later than the modeled control and full receipt moves 32.34 s earlier. The unmodified replay's full receipt is 8.92 s later than the measurement, and its comparable CG is 18.93 s earlier. These residuals, host contention and one cold sample per arm limit any claim about the smaller receipt changes. All comparable CG estimates remain above 90 s.

| Cold powered and roll scenario | First aero s | Provisional CG s | Comparable CG s | Complete receipt s | Worker jobs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frozen client measurement | 37.58 | 68.17 | 668.39 | 715.36 | 150 |
| Same priorities, replay | 37.05 | 67.61 | 667.30 | 713.44 | 150 |
| Immediate aliases only, replay | 37.05 | 42.05 | 667.30 | 713.44 | 149 |
| CG priority only, replay | 37.05 | 64.76 | 309.35 | 710.95 | 150 |
| CG priority and immediate aliases, replay | 37.05 | 42.05 | 309.35 | 710.95 | 149 |

The powered and roll replay preserves the opening, all 106 native starts and the last primary launch receipt at 148.30 s. Priority moves comparable CG 357.95 s earlier. Aliases move the provisional update 25.56 s earlier. The combined receipt moves 2.49 s earlier in the model, close to its 1.92 s residual against the frozen control. Use the replay to choose what to measure, without treating that receipt difference as a performance finding.

## Evidence and verification

Each entry in the [portable replay artifact](cg-priority-replay.json) identifies its campaign sample by label and digest. The artifact also binds both worker traces, receipt logs and provenance records by file SHA-256. Its own SHA-256 is 15668c6c9c5317ec2843603e4128aff1738846b32467d67cecc242246260e4f4.

| Frozen campaign sample | Committed result SHA-256 |
| --- | --- |
| cold-queue-direct | c52e00d6415544b303697c888f8c525b11176d2f0b55973c2cbe2b5a9322628a |
| cold-queue-powered-roll | 5597e2f2e636daafe8446b0d6723c63f69e8e883929487c32667b46119c54d5c |

Recompute both scenarios and verify the published artifact against any unchanged copy of the frozen samples.

    OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 taskset -c 12 python -m tools.fw_m5_priority_replay "$campaign/cold-queue-direct" "$campaign/cold-queue-powered-roll" --verify docs/studies/fw-integration/m5/cg-priority-replay.json

## Follow-up decision

Before applying the priority change to routine scheduling, compare fresh standalone runs of the same queue arm with identical alias behavior and with the priority switch toggled. Continue to require exact case coverage, all nine grid rows, applicable W6/W12, expected native attempt counts, unchanged signed roll decisions and equivalent VSM and flow5 diagnostics. Check that all protected opening and launch receipts hold under contention. A persistent increase in eligible wait for unrelated jobs despite the three-dispatch service rule, a regression in launch or first aero, changed decisions or coverage, or inconsistent full receipt across pairs would invalidate the modeled tradeoff. The frozen campaign remains the measured control.

For the three sequential powered and roll configurations, budget about 35 min 38 s of request receipt time for original, aliases only, and priority plus aliases. The two follow-up configurations add about 23 min 44 s if using the frozen receipt as the original reference. Record service startup and any separate conditioning outside those estimates.