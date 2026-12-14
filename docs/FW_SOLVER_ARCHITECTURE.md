# Flying-wing solver architecture

Design decisions · 14 December 2026 · Proposed successor to the current development screen

**Start with a useful aerodynamic result within 60 seconds. Aim to finish a routine solve in 3–5 minutes on the designer's device. Let slower solves finish and explain the delay.** Preserve the evidence needed to judge whether the aircraft works.

The current [aircraft requirements](PLAN-FLYING-WING.md), [development screen](FW_DEVELOPMENT_SPEC.md), [CG screen](FW_CG_SCREEN_SPEC.md) and full evaluator remain in force during the studies. This document specifies future behavior. A study result alone cannot change a requirement, the release process or an old evaluation.

Follow the [phased implementation specification](FW_SOLVER_IMPLEMENTATION.md) for delivery order, benchmarks and adoption checks.

| Decision | Evidence and follow-up |
|---|---|
| Which low-speed quantities can we trust? | [Study 1 findings](https://github.com/M0ooBot/Optimizer/blob/e5315509e90fca25a7b00b40b761a79d5dc65e8e/docs/studies/fw-study-1/README.md) leave minimum controllable speed unresolved. |
| Can the optimizer identify changes that improve stall resistance? | [Study 1B results](https://github.com/M0ooBot/Optimizer/blob/017941d6db8f1be0701a93a53c988eed50cbd285/docs/studies/fw-study-1b/README.md) did not qualify a method for ranking. Retain scoped diagnostics. |
| How should we integrate those quantities within the time goal? | [Study 2 results](https://github.com/M0ooBot/Optimizer/blob/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw-study-2/README.md) support testing progressive scheduling. Measure the complete successor workload separately. |
| When can a new calculation govern a verdict? | Review accuracy, supported conditions, failure behavior, complete evaluation time and changes to historical decisions. Adopt each validated quantity explicitly. Retain the reference method and original evidence for comparison. |

## What happens when the designer presses Solve

The optimizer freezes one revision and starts independent work immediately. The nine sections below assign responsibilities that can overlap. Evidence capture begins with the first calculation.

| Work ready to run | What can start next | What must wait |
|---|---|---|
| Bound geometry, workbook, catalog and mission | Mass and inertia, packaging, meshes, section preparation and propulsion data in parallel | Any calculation missing its actual inputs |
| AVL geometry and declared flight conditions | Fixed-speed trim, control, stability and CG calculations as their inputs become available | Each assessment needs support at its actual operating point |
| Supported section data | Routine neutral VSM sweep, with trimmed VSM cases reserved for a requested investigation | Only conclusions requiring a stall limit wait for a qualified limit |
| Required lift, control estimate and viscous data | Matched-lift drag, powered equilibrium and power demand | Direct checks of a proposed equilibrium need the actual solved state |
| Each completed case | Publish its evidence, update dependent estimates and schedule necessary checks | A full-day or common control verdict waits for its entire required roster |

For example, the archived B19 screen spent about 106 s on stall, then 34 s on power-off cruise and 63 s on powered cruise. Other CG samples ran during the first 31 s. Test starting the nominal fixed-speed calculation alongside them and sharing the identical CG sample. Measure the resulting completion time. CPU contention, memory and later launch work may absorb the apparent saving. The archived 203 s ended before final publication. See the [B19 timing evidence](https://github.com/M0ooBot/Optimizer/blob/7ee65fea58c91c74c5b9592afe211769bf32a6ea/docs/studies/fw3-issue-28/cruise/README.md) and [current scheduler](../src/planeopt/mvp_fw_development.py).

## 1. Prepare the aircraft once

Bind the light export, workbook, component catalog, intent, geometry and installation to the request. Compute the applicable mass, CG and inertia for each placement and variation. Start geometry, print, spar, packaging and propulsion checks independently. Share one definition of coordinates, forces, moments, control signs, reference area, span and mean aerodynamic chord (MAC). Generate each required mesh once per distinct geometry, control representation and resolution. Record deviations from the export.

For FW1 B, the centreline pusher may move forward. Show motor, thrust point and propeller disc stations in Plane UI with interference and required cutout for both motor and swept disc. Overlap with the uncut wing alone cannot eliminate a candidate. Preserve the uncut aerodynamic and mass models and the original optimizer evidence. Leave W9 open until final CAD verifies the actual installation and 15 mm disc clearance after cutting.

## 2. Prepare section data where needed

Group identical normalized sections by contour, thickness, camber, hinge and control geometry. Share compatible data across chords at matched flow conditions. Cover local Reynolds number, Mach number, angle, transition assumptions and control deflection. Batch NeuralFoil calculations. Test representative-section interpolation against withheld sections before relying on it. Store coverage, confidence, convergence and any clamping for each queried state. Never treat an unsupported extrapolation as a measured or verified value.

**Decision 1A · Start with B, NeuralFoil alone for profile drag.** The [isolated replay](studies/fw-drag-b/README.md) supported all 190 B19 cruise strips. Four of ten measured MH45 cruise points missed the drag target, all on the low side. Show coverage and low-Reynolds-number uncertainty alongside power and endurance. Preserve gaps without automatic XFOIL fallback. Retain all-XFOIL A as a reference and defer selective XFOIL C until a measured accuracy or coverage gain justifies the added work. Avoid a full Cartesian product of sections, Reynolds numbers, angles and deflections.

## 3. Characterize the wing on demand

| Calculation | Initial work | Refinement and limits |
|---|---|---|
| AVL, attached flow | Preserve the M3 actual-CG reference. Obtain forces, moments, span loading and stability and control derivatives. | Check linear predictions against direct solves at cruise, elevated lift and symmetric and differential control settings. Test fixed-reference transfers separately. Start a fresh AVL process per point. |
| Vortex Step Method (VSM), routine diagnostic | Sweep the bare neutral wing at low speed. | Refine locally within declared limits. Track coverage, convergence, resolution and sweep history. |
| Thick-panel flow5, independent drag check | Use a separate headless C++ executable at selected conditions under [Decision 5A](#decision-5a--selective-induced-drag-checks). Compare against the pinned script reference. | Compare induced drag at matched lift, flow state and control geometry. Keep the viscous flow5/XFOIL route for reference checks. |

Start with the cases needed for the mission. Keep the Study 2 characterization sweep outside the routine request. Reuse exact states and refine only where the decision requires more support.

### Decision 1B · Routine low-speed diagnostic sweep

**Choose option B for every routine development solve.** Sweep increasing wing angle of attack at selected low speeds. For the first FW1 B integration trial, start at 8 m/s on the warm day at expected mass. Freeze the angle grid, refinement limits and any additional speeds before timing. Reserve extended speed sweeps, finned and trimmed VSM cases and control perturbations for an explicitly requested investigation. Missing support never starts that investigation automatically.

Report separate model estimates for the first local section limit and the bare-wing lift peak. Give a wing-angle range only for the event the samples bracket. Show the speed, reference axis, lift against weight and source points. Apply these rules to both [Plane UI and agent results](FW_RESULTS_AND_DIAGNOSTICS.md#3-plane-ui-views).

- **Local limit.** Require a supported interior peak in the section polar and consecutive supported wing states bracketing the local effective-angle crossing. Identify the station. Claim the earliest limit across the wing only with continuous coverage of all relevant stations from the lower control through the crossing.
- **Wing peak.** Require a resolved rise and fall in wing CL across consecutive supported states. Report the flanking angles. A table endpoint, failed solve, confidence loss or gap cannot bound a peak. Mark the affected event unresolved and state why.
- **Interpretation.** Preserve available curves even when an event is unresolved. Neither event establishes physical separation, progression, minimum controllable speed or remaining authority. VSM cannot change W7, P1, launch speed, candidate ranking or rejection.

**Budget 15–30 seconds provisionally** for the diagnostic work. [Study 1B](https://github.com/M0ooBot/Optimizer/blob/017941d6db8f1be0701a93a53c988eed50cbd285/docs/studies/fw-study-1b/README.md#cost-of-one-candidate) measured 9.52 seconds warm for nine isolated VSM solves at one speed. Run alongside independent work when resources allow. Compare matched requests with and without the sweep, including section preparation, evidence capture, contention and time to final publication. Preserve the 3–5 minute goal. Neither timing target terminates a solve.

### Decision 1C · Retire lifting line entirely

**The successor flying-wing optimizer makes zero lifting-line solver calls.** This covers development, investigations, full verification, retries, fallbacks, cross-checks and regression runs. Remove its tasks, settings, resource reservations and runtime dependencies from the successor. Keep frozen results readable for historical comparisons only. Never import a historical estimate as a new calculation, seed, guard or verdict. This supersedes earlier plans to rerun legacy W7 or the previous drag calculation for comparison.

| Former dependency | Successor behavior |
|---|---|
| Attached loads, trim, stability, pitch and roll | Use direct AVL on the modeled geometry, including wings without fins. Retain the existing tolerances. Where a required independent check lacks an approved replacement, report the gap and leave the affected verdict open. |
| Powered trim, power and endurance | Use AVL Trefftz induced drag with the Stage 2 NeuralFoil profile sum. Require a supported drag budget and direct equilibrium checks before relying on dependent results. |
| W7 first-section speed, P1 and cruise lift margin | Preserve the requirements. Report unresolved until a replacement is qualified. Neither an AVL weight match nor a VSM warning supplies the missing stall speed or lift limit. |
| Launch trim, climb and roll | Evaluate at a declared launch test speed. Keep static thrust independent. The historical launch-speed formula remains a separate requirement check. |
| Cruise, fast and CG checks | Use the declared speeds and local evidence rules in Decision 1D. Preserve the full-day prerequisites for verification. |

## 4. Solve equilibrium without nested expensive searches

**AVL governs lift, pitching moment and trim in attached flight.** Combine AVL Trefftz induced drag with NeuralFoil profile drag at the solved strip loads and controls. Require complete strip coverage. Count each contribution, including modeled fin and installation effects, once. Report omitted effects. Do not substitute VSM lift into an AVL moment calculation. Nonlinear corrections to AVL are deferred.

### Decision 4A · Local prediction with direct verification

**Option B for powered trim.** Use operating points already needed by the mission. Keep a comprehensive response surface off the routine solve path.

1. **Initialize.** For powered level flight, start from compatible power-off trim, estimate drag at the required lift and compute thrust forces and moments from the installed axis and application point. For full throttle, start from available thrust and the specified flight condition. Independent climb work need not wait for power-off trim.
2. **Predict locally.** Use available aerodynamic derivatives and supported local drag estimates. Iterate angle of attack, symmetric elevon and thrust together for steady level flight. For steady full-throttle climb, hold thrust at its available value and solve for path angle within the model domain. Inner iterations make no external aerodynamic solver calls. Bound the iteration count and record any unsupported step.
3. **Verify directly.** Recompute aerodynamic loads and matched drag at the predicted state. Check normal and axial force balance, pitching moment about the actual CG, available thrust, electrical limits, control travel and model coverage. Use the direct values for the reported equilibrium and downstream power estimates. A held-path full-thrust test reports axial excess separately under Decision 1E. Power-off pitch balance alone cannot establish steady powered flight.
4. **Correct selectively.** If the direct residuals exceed tolerance, update the local prediction from the measured discrepancy and directly check the corrected state. A missing sample may be requested once within the work allowance. Never extrapolate across a support gap or retry a demonstrated physical limit as numerical failure.

For the first benchmark, allow **one initial direct check and up to two directly checked corrections per powered condition**. Stop at the first supported solution. Count any new direct operating point used for refinement against the same allowance. Track initialization, native solver calls and retries separately. A check can involve several solvers. Neither a retry nor a session change resets the allowance. If support or convergence is still missing, leave that condition and dependent claims unresolved, retain the evidence and continue independent cases. Benchmark these limits before adopting production defaults.

### Decision 5A · Selective induced drag checks

**Option B is the agreed design.** Use AVL and NeuralFoil for both initial and directly verified powered trim, including the drag used for power and endurance. At selected governing conditions, queue a headless thick-panel flow5 check at matched aerodynamic lift. Keep flow5 out of the local iterations and the routine CG sweep. Record the reason for each selection, including a change in the limiting condition.

1. Bind the same revision, wing, fins, control geometry, flow state, reference dimensions and CG. Require a supported profile sum. Bracket lift without extrapolation, then solve directly at the estimated matching incidence. Record both incidences, the match error, mesh and method.
2. Verify strip forces against the native totals, compare spanwise loading and report geometry and moment discrepancies. For the pinned flow5 triangle method include the wake term in the strip comparison.
3. In a separate sensitivity calculation, replace only the AVL induced term with the flow5 value. Report the change in axial residual and flag any tolerance crossing or potential decision change for review. A discrepancy alone cannot trigger a retrim, replace a reported result or change a verdict. If the comparison fails, mark it unresolved and retain independently supported results. A gap in the governing model still blocks the affected claim.

The [B19 trial](studies/fw-flow-b/README.md) found small induced-drag differences and a large pitch discrepancy. Before expanding flow5's role, investigate moment signs and axes, the reference point, control geometry and mesh sensitivity. Review wider case coverage and complete runtime before a separate adoption decision.

### Decision 5B · Two routine flow5 checks

**Option B.** Select at most two operating points per aircraft across the whole routine request. Use the declared mission and directly verified, supported states already computed for it. Give primary aerodynamic work priority over these diagnostics. Include each eligible check in the routine workload and final timing.

| Phase | Select one point |
|---|---|
| Powered cruise | Highest electrical power demand in watts across the assessed cruise conditions and CG placements. |
| Steady climb | Smallest signed climb-rate margin in m/s, calculated as achieved rate minus the applicable mission target. Include a supported steady climb at the path limit. Exclude held-path full-thrust excess and level-flight references. |

Select each phase independently once its required results or gaps are known. Use the frozen mission order to break exact ties and record the tied cases. If coverage is partial, identify the selection as limited to the supported cases. Skip an absent phase. Report a required phase with no supported point as unresolved. Leave unused checks unused. Reserve additional comparisons for a requested investigation.

## 5. Limit the routine workload

### Decision 1D · Set test speeds independently of stall predictions

**Operating points belong to the aircraft and mission.** Resolve each applicable phase into named conditions before dispatch. Record each condition's purpose, airspeed in m/s, source, power setting, mass, CG and atmosphere. Freeze the resolved conditions and applicable requirements with the revision. Changing a speed must invalidate dependent results. Never use FW1 B numbers as defaults for another aircraft.

A mission can request any number of airborne launch points, including none when launch is inapplicable. Distinguish an omitted phase from a required point with missing or invalid inputs. In the latter case report the gap and continue independent work. Keep evaluation speeds separate from acceptance limits even when their values coincide.

The [B19 replay](https://github.com/M0ooBot/Optimizer/blob/017941d6db8f1be0701a93a53c988eed50cbd285/docs/studies/fw-study-1b/README.md) found only 4.79 N of lift at the largest direct sample against 9.01 N required at the fitted W7 speed. Neither that fit nor a VSM warning selects a test speed or gates the fixed-speed calculations.

- **Low speed.** Evaluate the declared low-speed target directly. Report lift against weight, trim residuals, control response and model coverage separately. A force balance alone cannot establish attachment, minimum controllable speed or physical stall.
- **Launch.** Use each declared airborne test point and record its rationale. Keep actual release airspeed separate from low-speed targets and launch-speed ceilings.
- **Cruise, fast and CG.** Use the declared mission speeds. Evaluate each point against its own model coverage, equilibrium, control and stability prerequisites. Report supported point results even when W7 is unresolved. Limit any CG conclusions to the checked conditions. A missing required case prevents a conclusion about the full roster.

The existing stall-relative launch criterion, cruise lift margin, W7 and P1 remain open without qualified inputs. Preserve full verification rules and historical verdicts. Regression tests must show that changing an archived stall estimate or failing the VSM sweep cannot change the requested speeds or invalidate independent fixed-speed results. Missing support at an actual operating point must still block the affected conclusion.

### Decision 1E · Static thrust and two airborne launch checks

**Option B for FW1 B.** Start with the warm day, expected mass and forward CG. At zero airspeed calculate installed full-throttle thrust, thrust-to-weight and electrical limits. At 8 m/s assess initial climb. At 10 m/s assess established climb. For each, retain the power-off reference, powered level trim, full-thrust response, pitch travel and local signed roll checks across the pitch band. Share identical work with other cases. Preserve the complete W4 roster requirement for a W5 verdict.

Use the existing 15° climb-path model limit. If full throttle gives positive excess axial force at that angle, check that reduced thrust can hold steady flight there, including trim, drag, travel and electrical limits. Report the supported rate at the limit and full-thrust excess separately. Otherwise solve for a supported steady angle within the model range or leave climb unresolved. Compare against the 1.5 m/s target. Keep model coverage gaps visible.

The [B19 launch trial](studies/fw-launch-b/README.md) is a diagnostic reference for integration. Apply Decision 1F to the roll workload. Keep the 5–6 m/s region and transient release simulation outside routine work.

| Mode | Coverage | Decision |
|---|---|---|
| Routine development | Expected mass on the warm day first. Assess both atmospheres and low and high variations using compatible data and inexpensive calculations. Report missing coverage. | Preliminary assessment of every category with signed margins. |
| Selected investigation | Run named questions and prerequisites. Revalidate inputs and attribute previous evidence. | Resolve a specific uncertainty without automatic escalation. |
| Full verification | All required placements, days, variations, control and power cases. Retain direct verification, day-level prerequisites and light-to-full CAD matching. | Only the existing verification process can establish eligibility. |

For FW1 use the declared warm and cold atmospheres. Recompute density, Reynolds effects, mass, inertia and paired section-limit assumptions where applicable. Reusing coefficients requires compatible nondimensional states. A mass change can change trim and required operating points even when the geometry is identical.

| Routine condition | Requested evidence |
|---|---|
| Low speed | Power-off and powered controllability where supported |
| Launch | Full-throttle steady climb and control priority, plus power-off reference and powered level trim |
| Cruise | Power-off and powered trim, stability, drag, power and endurance |
| Fast | Power-off and powered trim at the specified fast speed |
| Static | Full-throttle performance |

These are questions to answer, not separate full solver sweeps. Preserve W3 launch at the forward placement, cruise at required placements and fast at the aft placement. Record which estimates, direct checks and gaps cover each question. Other full-throttle changes remain in the required verification roster.

### Decision 3A · Estimate the grid and directly check selected stations

**Option B for routine development.** Preserve the [installed discrete grid](FW_CG_SCREEN_SPEC.md#1-reproduce-the-installed-grid) and each mass track's full XYZ vector. Keep required battery placements distinct from grid endpoints when their positions differ. Apply Decision 1D to operating speeds. The existing public screen and full verification keep their own rules.

1. Directly solve both grid endpoints. Reuse an existing direct result only for an identical state. At fixed state transfer moments by `M_CG = M_ref + (r_ref − r_CG) × F` in one frame, including each force once. Use available local derivatives to estimate retrim, static margin and pitch demand at every station. Propagate model and approximation uncertainty. Show gaps outside supported conditions.
2. Directly retrim the proposed station and every ambiguous station that could change the proposed location, governing constraint or decision. Include suspect interior reversals and competing limiting cases. Recompute stability derivatives at the new trim and rebalance thrust for powered cases. A transferred moment is only a starting point.
3. Reassess the grid after each direct check. If the preferred station changes, directly check its replacement before proposing it. If a discrepancy exceeds the validated error allowance, withdraw affected estimates and prioritize direct checks within the declared work limits. Leave any outstanding decision unresolved and identify the missing evidence.

Report battery location, CG, governing margins and evidence type at each station. An estimate alone cannot eliminate a station or justify a recommendation. Blocking the sampled grid requires a direct, supported failure at every station. Keep claims limited to the conditions checked. Neither connected feasible intervals nor exclusions between samples follow from this screen. Continuous CG search remains deferred.

## 6. Assess control and stability

- **Low speed.** The FW1 B goal is minimum controllable speed at or below 8 m/s at warm-day takeoff mass. Local inboard stall above 8 m/s may be acceptable given sustained weight support, trim, gentle progression, tip-stall resistance and sufficient pitch and roll authority. Report first local limit, global peak and remaining authority separately. Preserve the candidate when W7 is unresolved.
- **Launch.** The intended FW1 B launch is a full-throttle running release with negligible extra throw. Assess airborne performance at the two declared test speeds. Report the existing 1.2 × W7 criterion separately when a qualified W7 input exists. Actual release airspeed and transition to sustained flight remain unverified. Keep W10 open for designer review, including grip and disc clearance. Defer the transient simulation.
- **Controls.** Retain W2 static margin with its uncertainty band, W3 pitch travel, W4 common mixing limit and W5 signed roll checks. Report remaining mechanical travel separately from aerodynamic authority. Show which condition limits each surface. A partial roster supports only a local diagnostic.
- **Dynamics.** Preserve directional stability, dihedral effect, Dutch roll, spiral and roll modes. Report [W6 and W12 at mission level](FW_RESULTS_AND_DIAGNOSTICS.md#cruise-stability-summary) with their governing cruise cases. Add short-period and phugoid diagnostics only when derivatives and inertia are credible and costs are measured. Show missing evidence explicitly.

### Decision 1F · Estimate roll demand first

Use the launch points declared for the selected mission. Reuse saved AVL derivatives at each supported trim to estimate the differential elevon command for both signs of the required helix. Express the rates, moments and derivatives in compatible axes and units. Compare demand with available travel at nominal pitch and both edges of its uncertainty band. A nominal derivative estimate cannot distinguish aerodynamic changes across the band.

| Mode | Roll work |
|---|---|
| Routine development | Report estimated demand and margins. Directly probe selected limiting cases at each applicable speed. Keep both helix signs. Report missing coverage and any disagreement. No automatic exhaustive sweep. |
| Selected investigation | Directly solve requested governing cases, close margins, ties, unsupported estimates and unexpected responses across the relevant pitch settings. Check lift matching, damping, command limits and rolling-moment residuals. |
| Full verification | Establish the common W4 command from the complete required roster. Directly check every required W5 case at both helix signs and all pitch settings. |

Keep estimates, direct checks and untested settings distinct in Plane UI and agent responses. A missing derivative, weak control response, adverse damping, unsupported trim or exhausted check allowance leaves the affected result open. Estimates alone cannot establish W5, exclude a CG or reject the aircraft.

**Integration benchmark.** Start by testing the smallest estimated travel margin at each speed across all three pitch settings and both signs. Try the predicted command directly before a bounded correction. Record close competitors and untested conditions. Compare against the [saved roll matrix](studies/fw-launch-b/README.md#offline-roll-estimate) and independent geometries including near-limit, asymmetric and failing cases. Freeze selection rules, ambiguity bounds, residual tolerances and work limits before testing. Measure missed governing cases, false confidence, calls and complete request timing under Stage 8 before enabling the shortcut.

### Interpret results consistently

| Assessment | Meaning and follow-up |
|---|---|
| Pass | Supported evidence meets the requirement over the relevant uncertainty range and stated scope. |
| Marginal | Supported bounds include both compliant and noncompliant outcomes. Show both margins and sensitivity. |
| Fail | Validated evidence demonstrates a violation even at the favorable bound. Identify the governing case. |
| Unresolved | Missing support, invalid inputs, failed numerics or material unexplained disagreement. Preserve the candidate and identify what would resolve the issue. |

Apply each criterion's original tolerances and inclusive or strict limits. For the existing inclusive W2 and W3 checks, a nonnegative worst margin passes, a negative best margin fails and an overlap is marginal. Keep preliminary, direct and verified evidence distinct from the assessment. Preserve original verdicts and open requirements. Avoid averaging conflicting solvers. Escalate selectively through numerical checks, section data or independent models, then explicitly chosen CFD or physical measurements. Prefer robust alternatives where uncertainty persists.

## 7. Schedule work and publish progress

**Decision 2A · Broad coverage first.** Start independent work across the applicable mission phases as soon as inputs and resources permit. The [routine execution walkthrough](FW_ROUTINE_EXECUTION.md) illustrates this policy with B19. Worker assignments and counts are benchmark proposals. The elapsed milestones are targets. No stage waits for a clock boundary.

**Decision 2B · Session-aware scheduling.** Use a shared queue of ready work. After satisfying dependencies and resource limits, prioritize the longest remaining dependency chain and early evidence across phases. Prefer a compatible running session when it reduces expected completion time. Compare the wait for that worker plus its next solve against starting on another available worker. Without reliable timings, use compatibility to break priority ties. Track waiting time so repeated reuse cannot starve other required work.

Retain sessions within the request only for solvers with demonstrated safe reuse. **Stock AVL 3.52 is excluded.** [M3 found that CPOML overwrites shared factorization data](https://github.com/M0ooBot/Optimizer/blob/ff8a8a5ff3849fbbca2e9c11f4ec24dd981317bf/docs/studies/fw-integration/m3/direct.md). Start a fresh AVL process for every operating point and retry, even on a retained worker. Keep identical pending or completed observations shareable within the request. Charge idle sessions against the memory budget and release them when they block higher-priority work. Record queue wait, process starts, session reuse, matrix rebuilds where observable, result reuse and reset reasons separately. Follow the [dispatch and validation rules](FW_ROUTINE_EXECUTION.md#when-a-worker-finishes) before extending reuse beyond current task boundaries.

**Start ready work immediately.** Prioritize prerequisites on the longest dependency chain, first evidence across categories, required refinement and direct checks, then requested supplementary work. Within an investigation prioritize the chosen questions. Keep independent branches running when one fails. Extra capacity does not authorize additional investigations.

- **Resource modes.** Balanced reserves interactive headroom. Maximum performance can use the full efficient budget. Custom respects user limits. Account for affinity, available memory, worker reservations and native math threads together. Calibrate competing jobs and individual solves. Keep a CPU-only path. Study 2 found variable GPU performance. Production GPU support remains deferred.
- **Sessions.** Apply the solver exclusions in Decision 2B. Share identical pending and completed calculations. Key reuse on actual geometry, mesh, controls, flow, polar content, numerical settings and model versions. Include continuation direction, initial circulation and predecessor state for path-dependent solves. Matching array dimensions alone is insufficient. Reset affected state after failure or a dependency change. Defer persistent cross-revision and cross-project caching.
- **Retries.** Define a finite recovery list per failure class before dispatch. Count fallbacks and retries together across scheduler and solver layers. Record root cause, changed input or numerical strategy, outcome and elapsed cost. Stop when the list is exhausted. Do not retry physical failures or unsupported data as numerical failures. Report unresolved cases without blocking independent work.
- **Adaptive work.** Before each experiment declare finite limits per case and request on new solver states, refinement steps, direct CG checks, equilibrium iterations and total attempts. Count newly generated points as well as retries. Reserve work for independent categories. Stop extending a branch when more samples cannot change its assessment or its allowance is exhausted. Finish valid work already running, retain supported results and leave remaining gaps unresolved. Record the stop reason. Use Study 2 measurements to set production limits independently of elapsed time.
- **Progress.** Plane UI should show elapsed time, active cases, waiting reasons, solver counts, retries, provisional values and remaining checks. Stream provisional observations with stable task, run, input and method identifiers. Supersede dependent estimates when a guard fails. Preserve the [day-level rule](FW_DEVELOPMENT_SPEC.md#scheduling-deadlines-and-publication) for full-day results. Keep earlier observations visible with their scope.
- **Stop and save.** Offer a separate development action to stop dispatch and retain completed validated tasks, including out-of-order completions. Mark gaps and dependencies, assemble in stable order and label partial records incomplete. Never promote them to verification or resume them automatically. Leave existing cancellation and [explicit caller deadlines](FW_CG_SCREEN_SPEC.md#explicit-time-limit) distinct from that future action and from performance targets.
- **Publication.** Keep the lock and snapshot through publication. After confirmed worker and solver cleanup, recheck cancellation, snapshot and solver bindings immediately before atomic publication. Ordinary cancellation, a crash, a hang, stale bindings or failed cleanup must publish nothing. Live observations cannot serve as saved evidence.

### Reproduce and update solvers

Extend the [current fingerprints](../src/planeopt/fingerprint.py). Save the optimizer code digest, solver and adapter versions, source commits or build hashes, executable and linked-library identities, model weights, solver settings, relevant dependencies and hardware configuration. Bind or archive the exact inputs, versioned builds and replay instructions. Record the method used by each result.

Pin flow5 and its matching XFOIL together, starting with benchmarked flow5 v7.58. Isolate the C++ interface from the Python optimizer. Keep upstream changes separate. An installed desktop update must not change the chosen build. For any solver upgrade, build side by side, replay frozen tests, review accuracy, coverage, changed decisions, runtime and memory, then explicitly select or roll back the version. Keep historical results immutable and suppress comparisons that silently mix methods.

## 8. Measure performance from the first working component

**No automatic five-minute cutoff.** Measure request submission to visible evidence and final publication on the designer's device. Include queueing, snapshot, initialization, preparation, numerical work, retries, cleanup and publication. Break out queue time and record export or CAD preprocessing separately if outside the request. Compare like workloads with the same resource mode and coverage.

| Routine development milestone | Elapsed goal |
|---|---:|
| Geometry, mass and installation results | 10 s |
| First useful aerodynamic result with condition, value and method | 60 s |
| Preliminary stability and CG assessment | 90 s |
| Preliminary low-speed assessment | 150 s |
| Complete routine assessment | 180–300 s |
| Longer-term aspiration | Under 120 s |

Faster completion with equal evidence is welcome. A progress indicator, an empty category or an error cannot count as a useful result. Report missed goals and missing evidence separately. Never improve the measured time by skipping required work or shifting it outside the timer.

**Every evaluation produces a timing report.** Save time to first result per category, progress times, total wall time, longest dependency chain with waits, peak RAM, CPU and available GPU utilization, device memory and warnings. Per solver show requested states, actual calls, batch sizes, iterations, matrix builds, polar generation, shared results, fallbacks, retries and their costs. Keep overlapping task durations separate from elapsed time. Derive workload budgets from the current roster and measured counts.

**Retirement check.** Run finned and bare fixtures with lifting-line entry points disabled. Assert zero attempted calls, including on failure and retry. Verify that missing speed or drag support leaves dependent conclusions unresolved, independent tasks finish and archived B19 data cannot satisfy a new prerequisite. Report lost coverage alongside timing. Skipping checks cannot establish an equal-work speedup.

**Regression suite.** Freeze a simple rectangle, B06, B19, a known feasible case, a known infeasible case and a numerical challenge. Record expected evidence and input hashes. Benchmark each component when it first runs, then repeat at integration milestones and before solver upgrades. Compare numerical outputs, margins, decisions, coverage, peak memory and workload alongside cold and repeated warm times. Recheck noisy results and report the range. Apply the following rules to repeatable median slowdowns against the accepted baseline.

| Slowdown | Action |
|---|---|
| Under 5% | Accept normal variation if results and coverage agree. |
| 5% to under 10% | Flag for review. |
| 10% through 20% | Investigate and document the justification. |
| Over 20% | Resolve or obtain explicit approval before adoption. |

These are adoption rules. They never stop an active evaluation. Report absolute goal misses even when the regression threshold is clear.

## 9. Make the evidence visible to designers and agents

**Plane UI is the interactive engineering report.** Each published run includes a versioned evidence index shared by Plane UI and read-only agent tools. Return the key observations, warnings, gaps and links automatically. Expose the underlying plots, tables, distributions and solver diagnostics by case without rerunning solvers. Preserve the original verdict and distinguish direct calculations, fitted values and extrapolations.

Follow the [results and diagnostics specification](FW_RESULTS_AND_DIAGNOSTICS.md) for the capture rules, agent review workflow, Plane UI views and B19 acceptance tests. Include evidence capture and publication in Stage 8 timings. Reading a saved result must work without Plane UI running. No separate HTML report is required for routine evaluations.

## Scope after the studies

Keep ranking changes, Pareto selection, persistent caching, nonlinear AVL corrections, production GPU support and transient launch simulation deferred. Leave maximum allowable mass for later candidate selection. A detailed performance envelope is an optional future investigation. Routine solves stay mission-specific.
