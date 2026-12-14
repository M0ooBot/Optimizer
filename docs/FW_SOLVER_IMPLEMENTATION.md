# Flying-wing optimizer implementation specification

Draft for the successor development solver · 14 December 2026

**M0 and M1 are complete for their defined scope.** Start M2 from the [implementation handoff](#4-m2-implementation-handoff). Measure each increment on the designer's machine before tuning the next one. Aim for the first useful aerodynamic observation within 60 seconds and a complete routine assessment in 180–300 seconds. Let valid work finish beyond five minutes.

The [architecture](FW_SOLVER_ARCHITECTURE.md) defines the engineering decisions. The [execution walkthrough](FW_ROUTINE_EXECUTION.md) defines the routine experiments. The [results contract](FW_RESULTS_AND_DIAGNOSTICS.md) defines what must survive every calculation. This document orders implementation and defines the evidence required to advance. Milestone numbers describe delivery order. At runtime independent calculations overlap.

## 1. Scope and boundaries

Start with a separately selectable experimental development path, disabled by default. Keep the [existing development and investigation calls](FW_DEVELOPMENT_SPEC.md#caller-contract), saved records, comparison views, full evaluator, finalist checks and other aircraft workflows working. Identify the engine and evidence schema on every run. Never switch engines mid-request or silently recompute a historical result. An unsupported successor case stays visible. Rollback changes the engine for future requests and preserves both generations of evidence.

Extend the [parent compatibility check](../src/planeopt/mvp_screen_service.py#L47) to bind engine identity, development and CG policy versions, input and snapshot hashes, solver and model fingerprints on both parent and child. Resolve the engine once per request. Reject incompatible follow-ups before numerical dispatch, identify the mismatch and preserve read access. Keep legacy records in their original policy scope.

The successor makes **zero lifting-line attempts**, including seeds, investigations, fallbacks, error paths and regression jobs. Use archived outputs for historical comparisons. Isolate existing evaluator compatibility tests from successor benchmarks. Preserve the current full evaluator's day-level prerequisite rules. A development result cannot grant verification, change a requirement, establish W7 or P1, or reject a design from incomplete evidence. A future full-verification migration needs its own equivalence review and explicit adoption.

Keep the uncut aerodynamic and mass models. Record the motor, thrust point, propeller disc, interference and required cutout in the evidence and Plane UI. FW1 B overlap alone cannot exclude a candidate. W9 stays open for the actual installation and 15 mm post-cut CAD clearance. W10 and actual release behavior remain open. Preserve all other criteria and the [deferred scope](FW_SOLVER_ARCHITECTURE.md#scope-after-the-studies).

### Integration points

| Existing area | Responsibility in the successor |
|---|---|
| [MCP server](../src/planeopt/mvp_server.py) and [screen service](../src/planeopt/mvp_screen_service.py) | Validate the request, own the queue, lock and snapshot, deliver provisional events, supervise cleanup and commit the result. Preserve caller deadlines and cancellation. |
| [Development plan](../src/planeopt/mvp_fw_development_plan.py) and [development logic](../src/planeopt/mvp_fw_development.py) | Resolve the finite mission roster. Keep selection, eligibility, dependencies and assessment rules testable independently from numerical workers. |
| [AVL](../src/planeopt/mvp_fw_avl.py), [flight](../src/planeopt/mvp_fw_flight.py), [CG](../src/planeopt/mvp_fw_cg.py) and [checks](../src/planeopt/mvp_fw_checks.py) | Expose bounded calculations and typed evidence. The coordinator owns new operating points, retries and scheduling. Account for all internal solver work. |
| [Evidence](../src/planeopt/mvp_fw_evidence.py), [history](../src/planeopt/mvp_screen_history.py) and [fingerprints](../src/planeopt/fingerprint.py) | Share one versioned evidence index between saved-run readers, Plane UI and agents. Bind every derived value to its source cases and methods. |

These are seams to inspect. Keep the experimental path isolated where changing a shared function would alter the existing evaluator. Keep benchmark-only dependencies and reference data out of production imports.

## 2. Measurement and advancement rules

Apply these rules from the first working component. Maintain a versioned manifest, machine-readable run records and a short report per milestone under a dedicated integration study directory. Store large artifacts by content hash with retrieval and verification instructions. Include the exact source revision and any local patch, dependency and binary identities, fixture hashes, commands, environment, test outcomes and unresolved issues. A fresh checkout must support replay of the evidence without starting a solve.

1. **Freeze the comparison before testing.** Specify fixture, mission, expected cases and exclusions, reference method, quantities, units, tolerances, support rules, finite work allowances, resource mode and pass criteria. Distinguish pre-existing requirements from experimental thresholds. Preserve the first result if a protocol changes and repeat both arms on the revised protocol.
2. **Test correctness first.** Use deterministic doubles for policy, frozen cases for replay and native runs for numerical and resource claims. Compare direct and reduced routes on identical physical inputs. Record differences in loads, margins, classifications, supported areas, missing cases, governing conditions and evidence. No silent loss of coverage, false pass, false exclusion or unreported change of limiting case is acceptable. Treat known method differences explicitly.
3. **Time the work.** For each changed component measure isolated cost and replay the accumulated request. For a paired timing claim use at least one fresh-server cold request per arm and three warm pairs, alternating order. Reset numerical state between requests. Preserve within-request reuse. Record all samples, cold results, warm medians and ranges. Repeat noisy comparisons. Log affinity, math threads, memory pressure and competing work. Use the same eight logical CPUs for the B19 comparison where available and record device differences.
4. **Count everything.** Time with a monotonic clock from client submission through reply after publication. Record server startup separately. Track lock wait, preparation, first visible values by category, progress delivery, longest dependency chain with waits, retries, cleanup, evidence writes and publication. Record peak process-tree memory, CPU utilization, worker occupancy, actual calls and internal operating points. Do not sum concurrent timings as elapsed time. Check timestamps at the client.
5. **Decide whether to advance.** Compare repeatable warm median changes against the last accepted like-for-like baseline using the [Stage 8 bands](FW_SOLVER_ARCHITECTURE.md#8-measure-performance-from-the-first-working-component). Under 5% accepts normal variation with equal evidence, 5% to under 10% needs review, 10% through 20% needs investigation and justification, and over 20% needs resolution or explicit approval for adoption. Report absolute misses independently. A new workload gets its own baseline, a separate incremental-cost comparison and a list of added or lost evidence. A partial result cannot win a timing comparison.

At each milestone publish a table of planned versus completed work, measured changes, defects, decisions and remaining time risks. If a component misses its goal, identify the largest contributor on the critical path and test a bounded change against the same inputs. Preserve the slower reference. Keep an unproven shortcut disabled while independent work proceeds. Never hide work outside the clock or stop an evaluation to meet a target.

| Client observation | Routine target | What counts |
|---|---:|---|
| Geometry and installation | 10 s | Bound dimensions, mass and CG, with interference status |
| First aerodynamic observation | 60 s | A case-specific physical value, units, method and support status |
| Preliminary CG and stability | 90 s | Direct stations and justified estimates or explicit gaps |
| Preliminary low speed | 150 s | Available loading and control observations, with model limitations |
| Complete routine assessment | 180–300 s | Every applicable category accounted for, required work finished, evidence committed and reply received |

Report unresolved physics separately from incomplete execution. A finished calculation can return unresolved. Missing mandatory dispatches, interrupted work, broken evidence or a deliberately smaller roster cannot count as complete. Faster results with equal coverage are welcome.

Include the applicable VSM sweep and every eligible flow5 check in the nominal timed roster. A lower scheduling priority does not make them optional. Stream provisional observations while diagnostics run. Record their outcomes before final publication. A cleanly returned numerical gap leaves the diagnostic unresolved. A worker crash, hang or failed cleanup prevents publication under M1. Runs with diagnostics disabled are timing controls only.

## 3. Delivery milestones

### M0 · Establish the baseline and workload

Read the pinned [Study 2 report](https://github.com/M0ooBot/Optimizer/blob/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw-study-2/README.md), [work limits](https://github.com/M0ooBot/Optimizer/blob/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw-study-2/LIMITS.md) and the [drag](studies/fw-drag-b/README.md), [launch](studies/fw-launch-b/README.md) and [flow5](studies/fw-flow-b/README.md) replays. Study artifacts live on separate revisions. Verify their manifests in isolated checkouts before importing fixtures. Keep the planning checkout and prior evidence intact.

- Freeze the rectangle, B06, B19, known feasible and infeasible controls and a numerical challenge. Identify which requirement each control exercises. Add unequal meshes, asymmetric controls, near-limit and disconnected CG examples, a changed-speed mission and a mission without airborne launch. Record missing artifacts or unestablished labels. The nine unresolved Study 2 B19 stations cannot serve as a known feasible reference.
- Use the [B19 fixture manifest](https://github.com/M0ooBot/Optimizer/blob/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw3-issue-28/baseline/manifest.json) and adjacent `b19-frozen.tar.gz` via the pinned checkout's `tools.aero29.baseline.freeze.unpack`. Verify all input hashes. The [Study 2 controls](https://github.com/M0ooBot/Optimizer/blob/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw-study-2/controls/README.md) identify the B06 revision and compact CG pass and failure examples. Their labels apply only to the archived checks.
- Build a planner-only dry run for the [routine case list](FW_ROUTINE_EXECUTION.md#work-to-count-in-the-first-benchmark). Each row carries the physical condition, requirement, parent dependencies, method, support needed, expected outputs, priority, resource estimate and allowable refinements. Separate a requested case, scheduled task, native invocation, operating point and retry in the counters. A five-angle batch is one invocation and five operating points.
- Reserve the required roster before allocating additional work. Freeze numerical limits per case and request in the manifest, including VSM samples, CG direct checks, roll corrections, trim iterations, recovery attempts and memory reservations. Derive the request maximum from the roster and bounded expansions, including simultaneous worst cases. Reject an internally inconsistent plan before timing. Keep the Study 2 24-call ceiling confined to its old workload. The later launch reference alone used 30 direct AVL states.
- Import historical timing as context. Study 2 observed 39.25–41.60 s to first aerodynamic evidence and a 209.01 s warm median for its previous progressive workload. Neither measures this successor. Establish fresh component controls as they become available. Record timing and memory overhead of instrumentation itself.

**Exit evidence.** Reproducible fixture inventory, dry-run case and cost ledger, automated completeness and limit checks, and an explicit difference report against the archived workload. Altering an archived stall estimate must leave the mission and dispatch plan unchanged.

### M1 · Make one real case observable end to end

Implement the request lifecycle, worker isolation, immutable bindings, telemetry and versioned evidence store first. Run a directly solved power-off AVL cruise case from an exported B19 revision through the experimental client. Deliver geometry and provisional loads, then save a readable record. Include a raw distribution with native strip boundaries, body and wind axes, sign conventions, totals, force closure and solver identity. Use the same mechanism for subsequent components.

Test out-of-order completion, duplicate requests, stale revisions, bad bindings, missing outputs, cancellation, worker crash, hang, insufficient disk and cleanup failure. Recheck cancellation and bindings after cleanup and immediately before atomic publication. Ordinary cancellation, crash, hang, stale bindings or failed cleanup must leave no published run. Exercise the [explicit deadline contract](FW_CG_SCREEN_SPEC.md#explicit-time-limit) including an expired lock waiter and single-CPU native work. Clean stop-and-save is a distinct user action with scoped, incomplete evidence. Never automatically resume it.

**Exit evidence.** A client trace from submission to committed reply, a verified saved curve readable without solvers, injected-failure results and cold/warm timings including capture overhead. Test zero lifting-line calls on both finned and bare paths. An early single-case result cannot establish full-request performance.

### M2 · Establish direct aerodynamic references

Refresh the single-case M1 benchmark alongside the direct reference work. Follow the [M2 handoff](#4-m2-implementation-handoff) for the starting revision, timing protocol and AVL investigation.

Build the reference path before introducing selective checks. Resolve test speeds from the aircraft mission. Preserve geometry, control deflections, CG, atmosphere and force and moment conventions through every adapter. Test reference-point transfer, signs, symmetry where applicable, strip integration and mesh changes. Compare to archived native evidence at compatible states. Include independent fixtures withheld from calibration.

- **AVL** supplies attached loads, trim, derivatives and Trefftz induced drag. Test separate fresh sessions before trusting reuse. Keep sparse response tables outside the first-result dependency chain.
- **NeuralFoil** supplies profile drag at actual strip demand. Validate the matched local lift, geometry, Reynolds number, confidence and area coverage. Use the [190-strip B19 replay](studies/fw-drag-b/README.md), a missing deflected strip and measured MH45 error cases. A partial sum cannot support total drag or dependent power. Count fin and installation contributions once and disclose omissions. No automatic XFOIL fallback.
- **VSM** supplies the [bare neutral low-speed diagnostic](FW_SOLVER_ARCHITECTURE.md#decision-1b--routine-low-speed-diagnostic-sweep). Freeze sweep direction, starting state, samples and refinement allowance. Exercise a real interior peak, an endpoint, a missing flank and incompatible continuation histories. Keep unsupported brackets open. Report the provisional 15–30 s planning allowance against measured preparation plus solve time. No stall-based change to fixed-speed cases.

**Exit evidence.** Direct force, moment, drag and coverage tables, lift curves and native call counts, isolated timing for each method and accumulated timing through M2. Report the refreshed M1 comparison, the measured AVL share and the cost of the additional M2 work separately. Replay an unsupported profile and failed low-speed sweep while unrelated fixed-speed work finishes.

### M3 · Close the direct mission calculations

Build a bounded direct reference for each applicable phase. For B19 include static full thrust, the four conditions at each of the two airborne launch speeds, declared cruise and fast cases and the direct grid and roll references in the walkthrough. Derive other missions from their declarations. Keep warm expected mass first and account for required variations and other days. Reserve exhaustive reference sweeps for the test harness. Time them separately.

Verify force and moment balance about the actual CG, installed thrust vector and moment, available power, electrical limits, control travel and profile coverage. Separate full-thrust axial excess at a held path from steady climb. Exercise the reduced-thrust path-limit follow-up, insufficient thrust, unsupported strips, bad seeds and exhausted allowances. Preserve W2–W5 rules, common travel, both roll signs and all three pitch settings. Report stability and dynamics with derivative and inertia support. Test the full-day guard independently.

**Keep the [8 m/s lookup variants](studies/fw-launch-b/README.md#the-8-ms-lookup-gap) separate throughout M2–M4.** The original −7° to +8° section table covers 189/190 full-thrust strips and leaves the level attempt incomplete. Retain the full-thrust axial gap. Test the supported steady-climb state independently without using it to infer full-thrust excess. The +9° sensitivity has a distinct polar identity, a new level trim and new roll evidence. Verify that neither cache reuse nor result assembly can import its axial excess, trim or roll rows into the primary run. Preserve the launch replay's own numerical tolerances separately from the flow5 sensitivity limits.

**Exit evidence.** Reproducible direct state tables and a mission-level reference for each shortcut below. Compare the reference against the launch replay including the missing-strip case. Verify the [assessment rules](FW_SOLVER_ARCHITECTURE.md#interpret-results-consistently), marginal boundaries and unresolved dependencies. Report which direct checks dominate elapsed time and memory.

### M4 · Reduce work one change at a time

Keep a switch for each experiment. Compare the same request with each change enabled and disabled, then test all accepted changes together. Freeze thresholds before evaluating withheld cases. Separate numerical agreement from agreement of labels.

| Experiment | Required checks |
|---|---|
| Local powered prediction | Use existing compatible data. No external aerodynamic calls inside local iterations. One direct verification and at most two directly checked corrections per powered condition. Charge new support points to the same allowance. Exercise first-pass success, correction and exhaustion. Compare equilibrium, thrust, controls, electrical demand and margins against M3. |
| Selective discrete CG | Estimate each station, directly solve endpoints, a distinct proposal and decision-critical ambiguities. Compare with direct retrims at every station including a displaced proposal, interior reversal, all-ambiguous and blocked grids. Preserve uncertainty. No exclusion from an estimate. |
| Selective roll | Estimate signed demand at every relevant trim. Directly test the limiting trim per launch speed at both signs and three pitch settings. For B19 that starts at 12 commands. Test a later tighter common travel limit. Compare missed governing cases against the full local matrix. Local coverage cannot close W5. |
| Selective flow5 | Apply [Decisions 5A and 5B](FW_SOLVER_ARCHITECTURE.md#decision-5a--selective-induced-drag-checks). Use pinned headless C++ thick panels at up to two mission-selected points. Check matched lift, controls, reference geometry, strip closure, attitude and pitch discrepancy. Keep AVL and NeuralFoil authoritative. |

For flow5 select the highest electrical demand in powered cruise and the smallest signed steady climb-rate margin independently. Use frozen mission order for ties. Test the same selections with reversed completion order, partial coverage and absent phases. No replacement work for an unused check. Compare disabled, delayed, numerically unresolved and materially discrepant checks. The trim, verdicts and number of retrims must be unchanged.

**Measure the complete flow5 check.** For each eligible point plan one bracket batch and one direct match when supported. Export the trailing vectors from the direct worker's own mesh. Reconstruct the wake contribution and verify force closure from that same attempt. Include export, reconstruction, serialization and publication in the elapsed time. Assert that no replay is needed to save or read the distribution. Missing mesh evidence leaves the comparison unresolved.

The [three-case trial](studies/fw-flow-b/README.md) suggests roughly 15 s of sequential bracket and direct calls for two fine-mesh checks. Its [timer](studies/fw-flow-b/verify.py#L113) excluded a [separate mesh replay](studies/fw-flow-b/audit.py). Run script parity, alternate meshes, control sensitivities and any independent replay only as validation experiments. Report their costs separately.

**Exit evidence.** Paired accuracy, coverage, calls, peak memory and elapsed time for each change and the combined request. Keep an unsafe shortcut out of the candidate configuration. Report unsupported branches and the cost of the remaining direct work. No implicit expansion into an investigation.

### M5 · Integrate scheduling, recovery and publication

Use the [opening schedule](FW_ROUTINE_EXECUTION.md#first-minute-on-b19) with real worker and memory reservations. Exercise a constrained single worker, balanced mode, the eight-CPU control and a memory-constrained replay. Include native math threads and idle sessions in resource accounting. Compare fresh sessions with within-request reuse. Retain identical pending work once. Test a changed mesh of the same size, polar or control changes, predecessor-dependent VSM, a failed session and a changed CG. Log every reset and wait.

Schedule ready primary work before lower-priority routine diagnostics. Stream provisional evidence across phases and invalidate dependent estimates when guards fail. Charge every retry across all layers to the same counters. Distinguish temporary contention, a job that cannot fit alone, recoverable numerical failure and unsupported data. Test duplicate and out-of-order results, exhausted budgets, runaway refinement and worker shutdown with real processes. Repeat M1 publication and deadline tests under concurrency. Verify ordered final results regardless of worker completion order.

**Exit evidence.** Alternating runs with and without session preference, complete dependency timelines, worst observed resource use, client-visible milestones and fault traces. Demonstrate no starvation, budget reset, hidden solver call, orphan worker or false completion. Document the bottleneck and any absolute timing miss before expanding the workload.

### M6 · Complete the user experience and adoption review

Finish Plane UI and read-only agent access using the M1 store. Deliver the [six diagnostics acceptance tests](FW_RESULTS_AND_DIAGNOSTICS.md#6-acceptance-tests), including the legacy B19 centre trough, matched replay, missing data, round trip, cost and low-speed bracket withdrawal. Confirm that a saved run can be inspected with Plane UI closed. Every read and plot makes zero solver calls. Check that an agent receives warnings, case identifiers, underlying arrays and plot links even when the summary is compact.

Exercise selected child investigations, invalid and stale requests, deduplication, scoped prerequisites and immutable parent comparisons. Test engine switches and rollback in both directions. Verify compatible child requests succeed, incompatible requests make zero solver calls and both generations remain readable. Run the existing service, scheduling, aerodynamic, history and unrelated-aircraft regression suites. Repeat the complete routine matrix on the target device with capture, publication and client delivery enabled. Include cold and warm trials, difficult fixtures, clean early stops and adverse resource conditions. Separate fault and partial trials from normal timing claims.

**Exit evidence.** Publish a release recommendation with changed decisions and coverage, timing distributions, current limitations, provenance, exact replay instructions and rollback rehearsal. List which methods are eligible for adoption and which remain diagnostic. A missed target requires an explicit performance finding and follow-up decision, never a timed abort. Keep the path experimental until correctness, complete workload, performance and compatibility have been reviewed and the switch is explicitly accepted.

## 4. M2 implementation handoff

**Branch from the completed implementation.** Create the M2 branch from `codex/fw-solver-m0-m1` at [`c39fdf29`](https://github.com/M0ooBot/Optimizer/commit/c39fdf29f8279d7d9eeeb65528e42c3b8e242c1c). Carry this updated specification into the new branch. The planning checkout lacks the implementation. Preserve the [M0 planner, fixtures and M1 evidence](https://github.com/M0ooBot/Optimizer/tree/c39fdf29f8279d7d9eeeb65528e42c3b8e242c1c/docs/studies/fw-integration) and record new results under `docs/studies/fw-integration/m2/`.

**Refresh the M1 baseline.** The [original benchmark](https://github.com/M0ooBot/Optimizer/blob/c39fdf29f8279d7d9eeeb65528e42c3b8e242c1c/docs/studies/fw-integration/m1/benchmark.md) used `b32fdfc6`, before the final lifecycle fixes. Repeat the [frozen protocol](https://github.com/M0ooBot/Optimizer/blob/c39fdf29f8279d7d9eeeb65528e42c3b8e242c1c/docs/studies/fw-integration/m1/benchmark-protocol.md) on unchanged `c39fdf29` for the finned B19 power-off cruise at 12 m/s. Run one cold request per capture setting and three alternating warm pairs. Verify trim, force closure and offline recovery of all 380 strips with capture enabled. Compare geometry, first loads and committed reply against the original capture-on warm medians of 1.013 s, 41.306 s and 41.604 s respectively. Use this comparison only for the same single case. The expanded M2 workload needs its own baseline, and full-routine performance remains unmeasured.

**Investigate AVL first.** Native AVL occupied 96.1–96.4% of the original warm capture-on request time. Measure its share again and separate native execution from preparation, evidence capture, cleanup and publication. Establish direct results in fresh AVL sessions before testing any speed change. If AVL still dominates, identify the most expensive operation and compare one bounded change at a time against the preserved reference under §2. Keep any shortcut disabled until the comparison establishes equivalent results and evidence.
