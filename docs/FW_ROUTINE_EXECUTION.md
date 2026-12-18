# What happens after Solve

Working proposal for the first integration benchmark · [Solver architecture](FW_SOLVER_ARCHITECTURE.md) · [Implementation milestones](FW_SOLVER_IMPLEMENTATION.md)

The designer requests one routine development assessment on an exported revision. The clock starts when the client submits it. This walkthrough uses B19, a warm day, expected mass, the nine installed CG stations and an eight-logical-CPU test budget. FW1 B specifies 8 m/s for initial climb and 10 m/s for established climb. Earlier B19 examples used 12 and 16 m/s for cruise and fast flight. Full verification and separately requested investigations have their own workloads.

## Opening policy A · Broad coverage first

Build the work list from the [selected aircraft and mission](FW_SOLVER_ARCHITECTURE.md#decision-1d--set-test-speeds-independently-of-stall-predictions). Give distinct ready phases a chance to start before filling all workers with CG samples or refinements. Assign spare capacity to the next ready work. If the mission has no launch assessment, omit those jobs. When several checks share an airspeed, retain each purpose and share a solve only if all physical and numerical inputs match.

**Scheduler acceptance test.** Replay FW1 B, a second mission with a single different launch speed, and a mission without launch checks. Verify the requested conditions, generated tasks, roll counts and displayed labels. Remove a required speed and verify an explicit gap without inheriting FW1 B values. Repeat with fewer workers and check that only the order and concurrency change.

## First ten seconds

1. Snapshot the revision, geometry, mass inputs, component definitions, mission and solver versions. Record the actual available memory and CPU budget. Start the evidence index and timing log.
2. As each input becomes ready, prepare the installed mass tracks and CG grid, geometry checks, propulsion model, full-geometry AVL lattice, and bare-wing VSM geometry and section data. Preserve the uncut mass and aerodynamic geometry. Show interference and keep W9 open.
3. Publish geometry, mass and CG positions as soon as available. Calculate static thrust and electrical limits independently of aerodynamic trim. Share identical requested states before dispatch. Build no preliminary table of all speed, angle and control combinations.

## First minute on B19

For the M5 comparison use the M4 control of five workers on eight logical CPUs, one math thread per library. The table lists ready jobs in priority order. Admit them as inputs, memory and workers become available. Keep CPU headroom in balanced mode. Measure each native process and its lattice separately.

| First assignment | Why it starts early | What its output unlocks |
|---|---|---|
| 1. Forward cruise, power off | Likely first useful direct observation | Trim, static margin, strip loads, the identical grid point and initial powered-cruise estimate |
| 2. Aft cruise, power off | Covers the aft workbook placement | Second stability and pitch estimate, aft powered seed. Check the distinct aft grid endpoint separately. |
| 3–4. Full thrust at 8 and 10 m/s on the 15° path | Starts both launch branches independently | Normal and pitch balance, then drag, axial excess and the appropriate steady-climb check |
| 5. Neutral VSM sweep | Independent nonlinear diagnostic | Supported low-speed curves and explicit gaps |
| 6. Aft grid endpoint | Direct checks can run alongside other phases | Early CG evidence and the complete grid. Share exact matches only. |
| 7–8. Power-off references at 8 and 10 m/s | Independent of the full-thrust solution | Reference trim and powered-level seeds |

Queue the remaining grid stations independently of mass and day variations. Let short preparation and publication jobs run as soon as ready. Reserve early capacity for the aft grid endpoint when the first worker frees up. Avoid holding a worker idle for inputs. Under memory pressure on B19, protect forward cruise and the two launch branches. Defer the remaining heavy jobs in readiness order. Do not reserve eight processes unconditionally. A slow sweep or a missing stall limit cannot block fixed-speed results.

## When a worker finishes

**Decision 2B · Session-aware scheduling.** Publish the observation, update dependencies and return the worker to the shared queue immediately. An identical completed calculation can satisfy multiple tasks. Attach consumers of an identical pending calculation to that job. A different operating point still needs its own calculation even when it can use the same running process.

For example, forward power-off cruise can supply an identical CG sample and seed powered cruise. Keep the seed and verified observations on the worker. Start a fresh stock AVL process for every new operating point and retry under the [M5 process rule](FW_SOLVER_IMPLEMENTATION.md#m5--integrate-scheduling-recovery-and-publication). Apply session preference only to solvers qualified for reuse. If a required profile is still being prepared, dispatch other ready work.

The [current AVL adapter](../src/planeopt/mvp_fw_avl.py) scopes a session to a case task and binds its lattice to the moment reference. A changed CG that changes this reference requires a new lattice under that adapter. Test the proposed fixed-reference approach independently. Recompute moments at each CG and retrim before reporting a balanced state. Preserve solver-specific resets and continuation histories.

**Benchmark.** Alternate the same mission with and without the session preference. Keep case coverage, CPU and memory limits, numerical settings and retry policy fixed. Compare client milestones, final elapsed time, peak memory, solver calls and outcomes. Test a changed reference, a same-size geometry change, a failed intermediate state, competing ready branches and a memory-constrained run. Match numerical results against fresh processes and verify cleanup on completion and cancellation.

## As the first solutions return

**Track two CG observations.** Start the clock at submission and timestamp both at client receipt. Preserve the [M4 measurement definition](https://github.com/M0ooBot/Optimizer/blob/e717be8c511b586253650d4dc3cea6f73b42ba0b/docs/studies/fw-integration/m4/campaign-protocol.md) for like-for-like timing.

| Observation | Evidence required |
|---|---|
| First useful provisional CG update | Show the warm expected direct grid endpoints, their W2 results and available cruise W6/W12 evidence. Label unfinished stations and variations pending. Stream individual results earlier when possible. |
| Comparable CG and stability result, target 90 s | Deliver all nine B19 grid outcomes and applicable cruise W6/W12 assessments, including explicit unsupported outcomes with reasons. Pending or merely queued work cannot count. Report the time for this evidence even if the provisional view arrived earlier. |

Use the full direct grid in the M5 comparison. Keep the [selective grid experiment](FW_SOLVER_ARCHITECTURE.md#decision-3a--estimate-the-grid-and-directly-check-selected-stations) disabled. Do not promote a provisional result to a station proposal or a full-day assessment. Supersede stale observations when dependencies change.

**Aim for a preliminary low-speed picture by 150 seconds.** Show available power-off and full-thrust results at the declared test points, along with the independent VSM sweep. Separate full-thrust excess from a steady climb. A missing strip blocks the affected drag total. It does not erase valid lift and pitch observations.

**Run powered work whenever ready.** Follow [Decision 4A](FW_SOLVER_ARCHITECTURE.md#decision-4a--local-prediction-with-direct-verification). Use compatible trim data to predict equilibrium locally. Queue one direct check per powered condition and return the result immediately if it passes. Queue a correction only when needed, with at most two directly checked corrections in the first benchmark. Reuse an equilibrium only when its physical and numerical inputs match.

Use AVL Trefftz induced drag and NeuralFoil profile drag matched to actual strip demand through direct verification. Publish supported trim and power results immediately. Under [Decision 5B](FW_SOLVER_ARCHITECTURE.md#decision-5b--two-routine-flow5-checks), queue each selected flow5 point behind ready primary aerodynamic work once its phase selection is settled. Cruise and climb need not wait for each other. Attach the [diagnostic comparison](FW_SOLVER_ARCHITECTURE.md#decision-5a--selective-induced-drag-checks) and its residual separately when available.

**Run control checks as the required trims arrive.** Update the provisional common travel limit with every relevant trim. Retain both signed estimates at each pitch setting. Once the eligible parents for that speed are known, directly test the most limiting predicted trim at each launch speed, both signs and all three pitch settings. If a later trim tightens the limit, reassess the previous commands against it. Flag displaced or untested cases. A local result cannot close W5.

## Work to count in the first benchmark

For M5, compare current direct with the opt-in powered and roll reductions on the same B19 roster. Keep variation and CG shortcuts off in both arms. Derive counts from the actual mission roster for every request. The rows count different kinds of work. Log the resulting solver calls, internal iterations, new factorizations, refusals and retries separately.

| Work | Initial plan |
|---|---|
| Launch | Two speeds × four conditions, including the steady-climb follow-up. The primary trial used 30 direct AVL states for these eight cases. |
| Cruise CG | Account for all nine stations directly. Share the exact forward cruise match, schedule the other eight solves independently and retain the distinct aft workbook placement. |
| Powered cruise and fast flight | Start with powered cruise at both endpoints and power-off and powered fast flight at the aft placement. List additional required placements separately. |
| Induced drag | Check the highest-demand powered cruise and smallest-margin steady climb. Count selected points, bracket calls and direct matches separately. The [three-point B19 trial](studies/fw-flow-b/README.md) suggests about 15 seconds for two sequential fine-mesh brackets and matches. Its timer excluded a separate mesh replay. Capture mesh vectors in the direct call and time reconstruction, evidence storage and publication. Compare complete request times with and without the checks. |
| Direct roll probes | Two speeds × one selected trim × three pitch settings × two signs gives 12 initial command checks. Count corrections separately. The [M3 direct reference](https://github.com/M0ooBot/Optimizer/blob/ff8a8a5ff3849fbbca2e9c11f4ec24dd981317bf/docs/studies/fw-integration/m3/expanded/expanded-results.md#expanded-cold) used 96 fresh AVL starts for 48 settings. The earlier launch study used 136 calls. |
| Low speed | One VSM sweep at 8 m/s to start. Freeze angles and refinement allowances before timing. The 15–30 second planning allowance has no stopping effect. |
| Other days and masses | Preserve M4 direct variation coverage and declared gaps. Recompute CG, inertia, section conditions, balance and margins. Apply powered prediction only in the opt-in arm. Include W6 and W12 in the [cruise summary](FW_RESULTS_AND_DIAGNOSTICS.md#cruise-stability-summary). |

Before running, freeze numerical tolerances, finite attempt and refinement budgets and the required case roster. Count planned and completed cases separately. Run direct and reduced versions in alternating order. Compare control margins, missed limiting conditions, coverage, time to first result, completion and memory. Include near-limit, asymmetric and failing fixtures. The first workload excludes automatic full verification and unrequested investigations.

**Separate CG experiment, if revisited.** Compare the selective run with direct retrims across the same complete grid, using identical speed and coverage rules. Freeze uncertainty thresholds before testing. Compare margins, changed proposals, missed governing stations, false exclusions, actual calls and elapsed time. Include a proposed endpoint, a changed interior choice, missing derivative support, all-ambiguous and fully blocked grids. On [Study 2 B19](https://github.com/M0ooBot/Optimizer/blob/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw-study-2/trim/README.md#feasible-cg-search) all nine original outcomes were unresolved. Keep that uncertainty visible even if estimates reproduce every label.

**Powered-trim benchmark.** Compare local prediction against direct iteration with the same drag method, conditions, support rules and tolerances. Include a first-check success, a corrected case, an exhausted allowance, unsupported strip data and insufficient thrust. Verify that inner iterations dispatch no aerodynamic solves. Count direct checks and native calls separately and include seed preparation in elapsed time. Report changes in trim, residuals, electrical demand, coverage and time to final publication.

**Independent drag check.** Vary the mission speeds, CG with highest cruise demand and climb targets. Include ties, a negative margin, missing coverage and a mission without climb. Reverse the solver completion order. Verify the same selections for identical inputs, at most one point per phase and no extra points for other CGs or speeds. Repeat a supported case with flow5 disabled, delayed, failed and reporting a discrepancy large enough to cross the axial tolerance. Verify that the same AVL and NeuralFoil results, verdicts and retrim counts survive each replay. Check that the comparison status and warnings reflect each outcome in Plane UI and agent results.

## Completion target of three to five minutes

Include the applicable VSM sweep and each eligible flow5 comparison in the timed routine roster. Stream provisional results while checks run. Account for each outcome before final publication, including unresolved diagnostics. Runs with diagnostics disabled are experimental controls only. Retain raw evidence and generate plots on demand. Include cleanup, binding checks and atomic publication in elapsed time. If the target is missed, show the active dependency and its elapsed cost. Let valid work finish.

The [progressive B19 experiment](https://github.com/M0ooBot/Optimizer/blob/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw-study-2/runtime/README.md#progressive-development) first delivered aerodynamic evidence in 39.25–41.60 seconds. Its 209.01-second warm median used the previous workload. The [launch experiment](studies/fw-launch-b/README.md#control-margins-and-cost) exercised a larger control roster separately. Neither establishes the timing of this proposed schedule.
