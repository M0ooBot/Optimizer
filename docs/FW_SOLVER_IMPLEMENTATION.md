# Flying-wing optimizer implementation specification

Draft for the successor development solver · 16 December 2026

**Starting a session?** Use the [three-session master spec](FW_SOLVER_PARALLEL_PLAN.md) for the common starting commit, session prompts, order, file ownership and acceptance gates.

**Start the next implementation from [M6 at 6608412a](https://github.com/M0ooBot/Optimizer/tree/6608412a2b4af704bde5066227737d0f7b31fdac).** The M5 follow-up and M6 review are complete within their recorded scope. The [release decision](https://github.com/M0ooBot/Optimizer/blob/6608412a2b4af704bde5066227737d0f7b31fdac/docs/studies/fw-integration/m6/RELEASE.md) keeps the legacy default. The full routine still uses study tools. The faster private build missed both the 90 s complete CG and 300 s final reply targets. Treat the M0–M6 sections below as the historical implementation contract.

| Next milestone | Deliverable |
|---|---|
| [M7 · Integrate the experimental solver](FW_SOLVER_INTEGRATION.md) | Run a real exported revision through the development service, inspect it and request follow-up work. |
| [M8 · Evaluate unseen designs](FW_SOLVER_GENERALIZATION.md) | Independently test the implementation, decision accuracy and limits on new aircraft families. Begin test design before tuning. |
| [M9 · Qualify performance changes](FW_SOLVER_SPEED_TRIALS.md) | Rebuild and test native changes, worker limits and scheduling individually. Measure the selected combination through the service. |
| [M10 · Decide what to release](FW_SOLVER_INTEGRATION.md#m10--release-decision) | Review a frozen integrated build, list permitted uses and rehearse rollback. Changing the default requires explicit acceptance. |

The [architecture](FW_SOLVER_ARCHITECTURE.md) defines the engineering decisions. The [execution walkthrough](FW_ROUTINE_EXECUTION.md) defines the routine experiments. The [results contract](FW_RESULTS_AND_DIAGNOSTICS.md) defines what must survive every calculation. M7 implementation, M8 test preparation and M9 public experiments can start together. Freeze the combined candidate before blind M8 scoring. M10 reviews the same build.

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
| Preliminary CG and stability | 90 s | [Grid and cruise checks](FW_ROUTINE_EXECUTION.md#as-the-first-solutions-return) with supported results or explicit gaps. Time the early provisional view separately. |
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

The [M2 evidence](https://github.com/M0ooBot/Optimizer/blob/f70728d37383ebdd43f738e96f16a53393c40ead/docs/studies/fw-integration/m2/README.md) includes the single-case M1 refresh, direct references and AVL runtime investigation specified in the [original M2 handoff](https://github.com/M0ooBot/Optimizer/blob/f70728d37383ebdd43f738e96f16a53393c40ead/docs/FW_SOLVER_IMPLEMENTATION.md#4-m2-implementation-handoff).

Build the reference path before introducing selective checks. Resolve test speeds from the aircraft mission. Preserve geometry, control deflections, CG, atmosphere and force and moment conventions through every adapter. Test reference-point transfer, signs, symmetry where applicable, strip integration and mesh changes. Compare to archived native evidence at compatible states. Include independent fixtures withheld from calibration.

- **AVL** supplies attached loads, trim, derivatives and Trefftz induced drag. Test separate fresh sessions before trusting reuse. Keep sparse response tables outside the first-result dependency chain.
- **NeuralFoil** supplies profile drag at actual strip demand. Validate the matched local lift, geometry, Reynolds number, confidence and area coverage. Use the [190-strip B19 replay](studies/fw-drag-b/README.md), a missing deflected strip and measured MH45 error cases. A partial sum cannot support total drag or dependent power. Count fin and installation contributions once and disclose omissions. No automatic XFOIL fallback.
- **VSM** supplies the [bare neutral low-speed diagnostic](FW_SOLVER_ARCHITECTURE.md#decision-1b--routine-low-speed-diagnostic-sweep). Freeze sweep direction, starting state, samples and refinement allowance. Exercise a real interior peak, an endpoint, a missing flank and incompatible continuation histories. Keep unsupported brackets open. Report the provisional 15–30 s planning allowance against measured preparation plus solve time. No stall-based change to fixed-speed cases.

**Exit evidence.** Direct force, moment, drag and coverage tables, lift curves and native call counts, isolated timing for each method and accumulated timing through M2. Report the refreshed M1 comparison, the measured AVL share and the cost of the additional M2 work separately. Replay an unsupported profile and failed low-speed sweep while unrelated fixed-speed work finishes.

### M3 · Close the direct mission calculations

The [M3 report](https://github.com/M0ooBot/Optimizer/blob/ff8a8a5ff3849fbbca2e9c11f4ec24dd981317bf/docs/studies/fw-integration/m3/README.md) records the completed direct reference and its limits. The [original M3 handoff](https://github.com/M0ooBot/Optimizer/blob/ff8a8a5ff3849fbbca2e9c11f4ec24dd981317bf/docs/FW_SOLVER_IMPLEMENTATION.md#4-m3-implementation-handoff) preserves the starting revision and comparison protocol.

**Reconcile the planner with native calls.** Track requested VSM angles, refinements, native solves and retries separately. Each Reynolds-number update that calls the solver consumes a native invocation. Replay the [B19 sweep](https://github.com/M0ooBot/Optimizer/blob/f70728d37383ebdd43f738e96f16a53393c40ead/docs/studies/fw-integration/m2/vsm.md#cost-and-replay) and recover nine angles, zero refinements and 17 native calls. With four possible refinements and [up to eight solves per angle](https://github.com/M0ooBot/Optimizer/blob/f70728d37383ebdd43f738e96f16a53393c40ead/docs/studies/fw-integration/m2/vsm-protocol.json), reserve up to 104 VSM calls across 13 angles. Derive these bounds from the active protocol. Update the per-case and request ledgers, enforce the limits before dispatch and test exhaustion. Preserve the original M0 ledger for comparison.

**Use the corrected AVL strip fields.** Apply the [M2 STRP mapping](https://github.com/M0ooBot/Optimizer/blob/f70728d37383ebdd43f738e96f16a53393c40ead/docs/studies/fw-integration/m2/avl.md#published-strip-coefficient-caveat) in every direct case, replay and derived calculation. Verify the native header and map `cl`, `cl_perp` and `cd` to `cl_local`, `cl_normal` and `cd_local` respectively. Match profile drag to `cl_local`. Recover affected M1 fields from raw STRP files and leave them unsupported if those files are missing. Test that stale mappings cannot enter the power calculation. Keep the original records intact.

**Keep stock AVL 3.52 and the 12-panel chordwise mesh as the B19 reference.** Run the [six-panel sensitivity](https://github.com/M0ooBot/Optimizer/blob/f70728d37383ebdd43f738e96f16a53393c40ead/docs/studies/fw-integration/m2/avl.md#direct-references) as a separate experiment under §2. Hold the spanwise mesh and physical inputs fixed. Compare trim, strip loads, moments, derivatives, drag, support, mission margins and elapsed time across cruise, launch and signed roll cases. Freeze tolerances before testing withheld cases. Keep the reduced mesh out of the mission reference and report its timing separately.

**Carry model limits into the mission report.** The [bare neutral B19 sweep](https://github.com/M0ooBot/Optimizer/blob/f70728d37383ebdd43f738e96f16a53393c40ead/docs/studies/fw-integration/m2/vsm.md) at 8 m/s lost full operating support above 6°. Keep the local limit, wing peak and W7 open. Confirm that the gap leaves fixed-speed dispatch unchanged. In the [clean MH45 comparison](https://github.com/M0ooBot/Optimizer/blob/f70728d37383ebdd43f738e96f16a53393c40ead/docs/studies/fw-integration/m2/profile.md#clean-mh45-accuracy), six of ten cruise points met the 15% drag target and all four misses underpredicted drag. Flag that uncertainty alongside dependent power and mission margins. Keep the measured errors specific to the tested conditions. Missing strip support still leaves total drag and dependent power unresolved.

Build a bounded direct reference for each applicable phase. For B19 include static full thrust, the four conditions at each of the two airborne launch speeds, declared cruise and fast cases and the direct grid and roll references in the walkthrough. Derive other missions from their declarations. Keep warm expected mass first and account for required variations and other days. Reserve exhaustive reference sweeps for the test harness. Time them separately.

Verify force and moment balance about the actual CG, installed thrust vector and moment, available power, electrical limits, control travel and profile coverage. Separate full-thrust axial excess at a held path from steady climb. Exercise the reduced-thrust path-limit follow-up, insufficient thrust, unsupported strips, bad seeds and exhausted allowances. Preserve W2–W5 rules, common travel, both roll signs and all three pitch settings. Report stability and dynamics with derivative and inertia support. Test the full-day guard independently.

**Keep the [8 m/s lookup variants](studies/fw-launch-b/README.md#the-8-ms-lookup-gap) separate throughout M2–M4.** The original −7° to +8° section table covers 189/190 full-thrust strips and leaves the level attempt incomplete. The M3 two-sided reference covers 378/380 strips at full thrust and 376/380 at level power for warm expected mass. Retain the full-thrust axial gap. Test the supported steady-climb state independently without using it to infer full-thrust excess. The +9° sensitivity has a distinct polar identity, a new level trim and new roll evidence. Verify that neither cache reuse nor result assembly can import its axial excess, trim or roll rows into the primary run. Preserve the launch replay's own numerical tolerances separately from the flow5 sensitivity limits.

**Exit evidence.** Publish reproducible direct state tables and a mission-level reference for each shortcut below. Include planned versus observed calls and exhaustion tests, strip-mapping regression results, the separate mesh comparison and the effect of model limitations on each dependent result. Compare the reference against the launch replay including the missing-strip case. Verify the [assessment rules](FW_SOLVER_ARCHITECTURE.md#interpret-results-consistently), marginal boundaries and unresolved dependencies. Report which direct checks dominate elapsed time and memory.

### M4 · Reduce work one change at a time

The [M4 handoff and results](https://github.com/M0ooBot/Optimizer/blob/e717be8c511b586253650d4dc3cea6f73b42ba0b/docs/studies/fw-integration/m4/README.md) record the completed experiments. The [original implementation handoff](https://github.com/M0ooBot/Optimizer/blob/e717be8c511b586253650d4dc3cea6f73b42ba0b/docs/FW_SOLVER_IMPLEMENTATION.md#4-m4-implementation-handoff) preserves the entry protocol. Production adoption remains open.

**Start with variation and roll costs.** In the [M3 cold reference](https://github.com/M0ooBot/Optimizer/blob/ff8a8a5ff3849fbbca2e9c11f4ec24dd981317bf/docs/studies/fw-integration/m3/expanded/expanded-results.md#expanded-cold), the mass and day variations took 899.1 s and signed roll took 684.8 s. Together they accounted for about 79% of the 1,996.14 s receipt. Measure each reduction separately on the same roster before combining them. Retain stock AVL 3.52 with 12 chordwise panels and a fresh process per operating point. The [six-panel trial](https://github.com/M0ooBot/Optimizer/blob/ff8a8a5ff3849fbbca2e9c11f4ec24dd981317bf/docs/studies/fw-integration/m3/mesh.md) missed 17 of 21 retrim tolerances, including all three withheld cases.

**Expose cruise stability before reducing coverage.** Implement the [mission summary checks](FW_RESULTS_AND_DIAGNOSTICS.md#cruise-stability-summary) on the direct reference first. Reproduce the W6 and W12 failures in all 24 cruise cases. Compare the reduced and direct paths case by case, including missing support, worst margins and governing cases. A missed failure or unsupported pass disqualifies the shortcut. Keep the frozen M3 evidence intact.

Include the [recurring cross-checks](#5-recurring-cross-checks-after-m3) for each experiment and the combined configuration. Distinguish an approximation error against M3 from a disagreement shared by both implementations with CFD.

Keep a switch for each experiment. Compare the same request with each change enabled and disabled, then test all accepted changes together. Freeze thresholds before evaluating withheld cases. Separate numerical agreement from agreement of labels.

| Experiment | Required checks |
|---|---|
| Mass and day variations | Recompute local conditions, CG, inertia, section support and margins for each declared variation. Use an estimate only within tested bounds. Directly check limiting, ambiguous or incompatible states within the frozen allowance. Report remaining gaps. Compare with M3 on both days and all three masses, including the cold expected aft W2 case and the warm high-mass aft W6/W12 case. Preserve the full-day guard. |
| Local powered prediction | Use existing compatible data. No external aerodynamic calls inside local iterations. One direct verification and at most two directly checked corrections per powered condition. Charge new support points to the same allowance. Exercise first-pass success, correction and exhaustion. Compare equilibrium, thrust, controls, electrical demand and margins against M3. |
| Selective discrete CG | Estimate each station, directly solve endpoints, a distinct proposal and decision-critical ambiguities. Compare with direct retrims at every station including a displaced proposal, interior reversal, all-ambiguous and blocked grids. Preserve uncertainty. No exclusion from an estimate. |
| Selective roll | Estimate signed demand at every relevant trim. Directly test the limiting trim per launch speed at both signs and three pitch settings. For B19 that starts at 12 commands. Test a later tighter common travel limit. Compare missed governing cases against the full local matrix. Local coverage cannot close W5. |
| Selective flow5 | Apply [Decisions 5A and 5B](FW_SOLVER_ARCHITECTURE.md#decision-5a--selective-induced-drag-checks). Use pinned headless C++ thick panels at up to two mission-selected points. Check matched lift, controls, reference geometry, strip closure, attitude and pitch discrepancy. Keep AVL and NeuralFoil authoritative. |

For flow5 select the highest electrical demand in powered cruise and the smallest signed steady climb-rate margin independently. Use frozen mission order for ties. Test the same selections with reversed completion order, partial coverage and absent phases. No replacement work for an unused check. Compare disabled, delayed, numerically unresolved and materially discrepant checks. The trim, verdicts and number of retrims must be unchanged.

**Measure the complete flow5 check.** For each eligible point plan one bracket batch and one direct match when supported. Export the trailing vectors from the direct worker's own mesh. Reconstruct the wake contribution and verify force closure from that same attempt. Include export, reconstruction, serialization and publication in the elapsed time. Assert that no replay is needed to save or read the distribution. Missing mesh evidence leaves the comparison unresolved.

The [three-case trial](studies/fw-flow-b/README.md) suggests roughly 15 s of sequential bracket and direct calls for two fine-mesh checks. Its [timer](studies/fw-flow-b/verify.py#L113) excluded a [separate mesh replay](studies/fw-flow-b/audit.py). Run script parity, alternate meshes, control sensitivities and any independent replay only as validation experiments. Report their costs separately.

**Exit evidence.** Publish paired accuracy, coverage, calls, peak memory and elapsed time for each change and the combined request. Show variation and roll costs separately, plus the W6/W12 summary and any changed or missed decisions. Record the recurring cross-check findings and evidence gaps. Keep an unsafe shortcut out of the candidate configuration. Report unsupported branches and the cost of the remaining direct work. No implicit expansion into an investigation.

### M5 · Integrate scheduling, recovery and publication

**Deliver useful CG evidence earlier and reduce total work.** Follow the [M5 handoff](#4-m5-implementation-handoff). The [M4 combined experiment](https://github.com/M0ooBot/Optimizer/blob/e717be8c511b586253650d4dc3cea6f73b42ba0b/docs/studies/fw-integration/m4/results/results.md#combined) reduced warm median receipt from 1,920.86 to 858.70 s and AVL starts from 273 to 106. Preliminary CG and stability still took 645.88 s at the median. Every timed request missed the 90 s target and every complete routine missed 300 s.

**Separate scheduling gains from solver gains.** Use the [M4 campaign conditions](https://github.com/M0ooBot/Optimizer/blob/e717be8c511b586253650d4dc3cea6f73b42ba0b/docs/studies/fw-integration/m4/campaign-protocol.md) for the first comparison. Run five workers on eight logical CPUs with one math thread per library. Keep all reduction switches off by default. Test only local powered prediction plus selective roll as the opt-in combination. Keep grid and variation reductions disabled. Both saved zero AVL states and the serial grid experiment increased warm receipt by 13.39%.

| Comparison | Hold fixed | Decision |
|---|---|---|
| Current direct versus powered plus roll | Same scheduler, fixture, limits, VSM, eligible flow5 and capture | Reproduce the M4 accuracy and coverage checks before attributing a speedup to the reductions. |
| M4 phase order versus the ready queue | Same powered plus roll configuration and work allowances | Isolate changes in waits, critical path, first useful results and committed receipt. Exercise direct mode under the new scheduler as a correctness control. |
| Native cost experiment versus fresh stock AVL | Same queue, 12-panel mesh, physical inputs, outputs and acceptance bands | Measure the isolated operation first, then repeat the complete paired request for a candidate that preserves numerical evidence. |

**Dispatch by dependency.** Replace the warm, variation, grid and roll barriers with a bounded queue. In M4 the grid started about 570 s after submission. Make individual direct stations eligible as soon as their inputs are ready. Publish the [early and complete CG observations](FW_ROUTINE_EXECUTION.md#as-the-first-solutions-return) separately. Test a delayed variation, a slow grid station and reversed completion order. Independent branches must progress without changing final case identities or conclusions.

**Investigate AVL cost alongside scheduling.** M4 recorded a median of about 3,345 summed AVL worker-seconds for the combined arm. At unchanged per-call cost, perfect utilization of five workers would still require about 669 s for AVL alone. This estimate assumes constant costs and excludes other work. Profile repeated native operations and test one bounded change at a time, such as isolating CPOML pivot storage before attempting factorization reuse. Track native time, process starts, memory and evidence cost separately. Report any remaining gap to 300 s and the next measured opportunity. Keep scheduling work independent of the remedy.

Repeat the [cross-checks](#5-recurring-cross-checks-after-m3) across fresh workers, retained workers and concurrent runs. Verify that the comparison attaches to the same physical case and preserves the same warnings regardless of completion order.

**Keep AVL process reuse disabled.** [M3 isolated a stock AVL 3.52 defect](https://github.com/M0ooBot/Optimizer/blob/ff8a8a5ff3849fbbca2e9c11f4ec24dd981317bf/docs/studies/fw-integration/m3/direct.md) after CPOML surface extraction. Resetting the inputs still changed pitch moment by about 0.00019 N·m against a 0.0001 N·m tolerance and changed a pitch-rate derivative. Test that each distinct operating point and retry starts a fresh AVL process. A worker may retain its request context and share exactly matched observations. Test any proposed remedy separately against fresh processes with repeated and reordered states, changed references, signed controls and CPOML enabled. Require parity in loads, moments, derivatives, trims, evidence and verdicts before considering reuse.

Use the [opening schedule](FW_ROUTINE_EXECUTION.md#first-minute-on-b19) with real worker and memory reservations. Exercise a constrained single worker, balanced mode, the eight-CPU control and a memory-constrained replay. Include native math threads and idle sessions in resource accounting. Compare fresh sessions with within-request session reuse only for eligible solvers. For stock AVL, compare fresh workers with retained workers that each launch a new AVL process per point. Retain identical pending work once. Test a changed mesh of the same size, polar or control changes, predecessor-dependent VSM, a failed session and a changed CG. Log every reset and wait.

Schedule ready primary work before lower-priority routine diagnostics. Stream provisional evidence across phases and invalidate dependent estimates when guards fail. Charge every retry across all layers to the same counters. Distinguish temporary contention, a job that cannot fit alone, recoverable numerical failure and unsupported data. Test duplicate and out-of-order results, exhausted budgets, runaway refinement and worker shutdown with real processes. Repeat M1 publication and deadline tests under concurrency. Verify ordered final results regardless of worker completion order.

**Exit evidence.** Report the paired results under §2, both CG milestones, full receipt, per-point AVL process identities, dependency timelines, resource peaks and fault traces. Compare eligible session preference on and off where applicable. Demonstrate no starvation, budget reset, hidden solver call, orphan worker or false completion. Include coverage changes, held-out results, open discrepancies and the next action for each missed target. Keep a change disabled if it loses a governing case, masks a failure or breaks the evidence contract.

#### M5 follow-up protocol

The [completed follow-up](https://github.com/M0ooBot/Optimizer/blob/6608412a2b4af704bde5066227737d0f7b31fdac/docs/studies/fw-integration/m5-follow-up/README.md) records the outcomes and platform limits. The table below preserves the original assignment.

Verify the sealed `docs/studies/fw-integration/m5/` inventory before and after the follow-up. Store new evidence in the sibling `docs/studies/fw-integration/m5-follow-up/` directory. Start M6 interface, review and compatibility work in parallel. Use the promoted five-worker queue, exact request-scoped power sharing, immediate verified matches, opt-in powered prediction and selective roll as the comparison configuration. Keep the direct and phase-order controls.

| Outstanding work | Evidence required |
|---|---|
| Complete CG and stability | The warm median was 308.24 s against 90 s. Test earlier dispatch for long-waiting cruise cases that unlock powered cases. Record waits, complete nine-station and cruise evidence, time to first launch results and fairness. The 42.90 s provisional view cannot satisfy this target. |
| Complete evaluation | The warm median was 714.51 s against a 300 s upper target. At unchanged costs, 3,337 summed AVL seconds need about 667 s on five workers even at perfect utilization. Measure one native cost change, starting with velocity summation, or one separately verified reduction in operating points. Compare the isolated change and eligible full requests with fresh stock AVL. Preserve the numerical and decision checks in the original handoff. |
| Worker lifetime | Repeat the full routine with fresh versus retained workers under matched workloads. Both arms must start a fresh stock AVL process per point and retry. The private pivot change demonstrated numerical agreement on fresh B19 runs. Its speed and mission-level process reuse remain unproven. Keep process reuse disabled. |
| Recovery across platforms | Complete the fault matrix on each supported platform. Include concurrent cancellation, deadlines, worker loss, resource pressure, stale inputs and publication failures. Record cleanup, partial evidence, retry accounting and proof of no false completion. Identify untested environments explicitly. |

**Closure.** Publish paired results under §2, repeat affected cross-checks, resolve correctness and recovery gaps, and record a decision for each performance experiment. For any remaining miss, quantify the gap and document the next action or explicit disposition. Keep the target marked missed. M6.4 can supply shared evidence if it covers the same conditions. Account for outstanding M5 items in the adoption decision and keep unproven paths experimental.

### M6 · Complete the user experience and adoption review

The designer should be able to ask “What do you think of this aircraft, and what specifically would you change to make it better?” and get a critical assessment, concrete shape proposals and a way to test them. Deliver the following work within M6. Performance work and the CFD investigation can proceed in parallel.

#### M6.1 · Inspect saved evaluations

Finish Plane UI and read-only agent access using the M1 store. Deliver the [six diagnostics acceptance tests](FW_RESULTS_AND_DIAGNOSTICS.md#6-acceptance-tests), including the legacy B19 centre trough, matched replay, missing data, round trip, cost and low-speed bracket withdrawal. Confirm that a saved run can be inspected with Plane UI closed. Every read and plot makes zero solver calls. Check that an agent receives warnings, case identifiers, underlying arrays and plot links even when the summary is compact.

#### M6.2 · Engineering review and design recommendations

Implement the [engineering review](FW_RESULTS_AND_DIAGNOSTICS.md#engineering-review-and-design-recommendations) as a repeatable agent workflow. Supply the agent with the modeled shape, editable dimensions, evidence and comparison tools. Require independent plausibility checks even with no alerts. Prioritize specific geometry changes, explain competing effects and compare evaluated variants against the original. Keep agent advice separate from saved verdicts and routine scoring.

Pass the [agent acceptance exercises](FW_RESULTS_AND_DIAGNOSTICS.md#7-agent-acceptance-exercises) in addition to the six diagnostics tests. Deliver the reusable review instructions, blind test materials, evidence actually inspected, recommendations, variant comparisons and scored outcomes. A tool demonstration alone cannot close M6.2.

#### M6.3 · Compatibility and rollback

Exercise selected child investigations, invalid and stale requests, deduplication, scoped prerequisites and immutable parent comparisons. Test engine switches and rollback in both directions. Verify compatible child requests succeed, incompatible requests make zero solver calls and both generations remain readable. Run the existing service, scheduling, aerodynamic, history and unrelated-aircraft regression suites.

#### M6.4 · Performance and recovery

Repeat the complete routine matrix on the target device with capture, publication and client delivery enabled. Include cold and warm trials, difficult fixtures, clean early stops and adverse resource conditions. Separate fault and partial trials from normal timing claims. Link results to the [M5 follow-up](#m5-follow-up-protocol). Report provisional CG separately from complete CG.

#### M6.5 · Adoption review

Include the [cross-check history](#5-recurring-cross-checks-after-m3) and follow the [CFD review at release](studies/FW_CFD_DEVELOPMENT_CHECKS.md#optimizer-closure-and-later-cfd-results). M6 can close with a documented decision to adopt eligible methods, restrict their use or remain experimental while CFD is still running. Carry unresolved questions into the release record and identify the affected conclusions. No pending computation counts as agreement or physical validation.

**Exit evidence.** Publish a release recommendation with changed decisions and coverage, timing distributions, current limitations, provenance, exact replay instructions and rollback rehearsal. List which methods are eligible for adoption and which remain diagnostic. A missed target requires an explicit performance finding and follow-up decision, never a timed abort. Keep the path experimental until correctness, complete workload, performance and compatibility have been reviewed and the switch is explicitly accepted.

## 4. M5 implementation handoff

Create the M5 branch from `codex/fw-solver-m4` at [`e717be8c`](https://github.com/M0ooBot/Optimizer/commit/e717be8c511b586253650d4dc3cea6f73b42ba0b). Carry the updated implementation, routine execution and CFD cross-check documents into the branch. Preserve the [M0–M4 evidence](https://github.com/M0ooBot/Optimizer/tree/e717be8c511b586253650d4dc3cea6f73b42ba0b/docs/studies/fw-integration). Record new protocols, runs and comparisons under `docs/studies/fw-integration/m5/`.

Verify the [M4 inventory](https://github.com/M0ooBot/Optimizer/blob/e717be8c511b586253650d4dc3cea6f73b42ba0b/docs/studies/fw-integration/m4/manifest.md), [replay the combined request](https://github.com/M0ooBot/Optimizer/blob/e717be8c511b586253650d4dc3cea6f73b42ba0b/docs/studies/fw-integration/m4/publication.md) and repeat the [stability replay](https://github.com/M0ooBot/Optimizer/blob/e717be8c511b586253650d4dc3cea6f73b42ba0b/docs/studies/fw-integration/m4/stability/README.md). The timed campaign used `608769b0`. Establish fresh paired controls on the implementation under test. Apply the [frozen reduction checks](https://github.com/M0ooBot/Optimizer/blob/e717be8c511b586253650d4dc3cea6f73b42ba0b/docs/studies/fw-integration/m4/reduction-protocol.md) to all 147 B19 records, including the 16 declared gaps and seven held-out cases. Keep the four unresolved dispatched cases visible and preserve the 8 m/s primary lookup gaps separately from the +9° sensitivity.

**Preserve the decision evidence.** Reproduce all 24 W6 and W12 cruise failures and their warm high-mass aft power-off governor. Keep all nine marginal grid stations and the inconclusive proposal. For selective roll, retain all 48 estimates and the 12 initial direct settings. Mark the other 36 as estimate-only. Directly recover both signed governors at each speed, including the 10 m/s nominal-pitch pair that estimates ranked below the low-pitch pair. Recheck decisions affected by tighter travel within the original 48 settings. W5 remains open.

Keep the VSM sweep and both eligible flow5 checks in the timed B19 request. Preserve the four supported VSM states out of nine and the unresolved peak. Recompute the flow5 selections from the roster. Expect warm aft powered cruise and 8 m/s steady climb on B19. Preserve the [flow5 pitch warnings](https://github.com/M0ooBot/Optimizer/blob/e717be8c511b586253650d4dc3cea6f73b42ba0b/docs/studies/fw-integration/m4/flow5/README.md) even when axial residuals are within tolerance. Keep W7, P1, W9 and W10 open.

## 5. Recurring cross-checks after M3

Continue the [OpenFOAM review schedule](studies/FW_CFD_DEVELOPMENT_CHECKS.md#review-schedule) with the [M7 register handoff](FW_SOLVER_INTEGRATION.md#handoff-and-ownership). Keep OpenFOAM outside routine dispatch, timing and scoring. Record any overlapping host load during benchmarks. Repeat affected comparisons when either method changes and carry open findings into each design batch.
