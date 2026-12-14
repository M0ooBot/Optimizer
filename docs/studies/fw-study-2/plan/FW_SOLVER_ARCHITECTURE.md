# Flying-wing solver architecture

Design decisions · 14 December 2026 · Proposed successor to the current development screen

**Start with a useful aerodynamic result within 60 seconds. Aim to finish a routine solve in 3–5 minutes on the designer's device. Let slower solves finish and explain the delay.** Preserve the evidence needed to judge whether the aircraft works.

The current [aircraft requirements](PLAN-FLYING-WING.md), [development screen](FW_DEVELOPMENT_SPEC.md), [CG screen](FW_CG_SCREEN_SPEC.md) and full evaluator remain in force during the studies. This document specifies future behavior. A study result alone cannot change a requirement, the release process or an old evaluation.

| Decision | Next evidence |
|---|---|
| Which low-speed quantities can we trust? | [Study 1 findings](https://github.com/M0ooBot/Optimizer/blob/e5315509e90fca25a7b00b40b761a79d5dc65e8e/docs/studies/fw-study-1/README.md) leave minimum controllable speed unresolved. |
| Can the optimizer identify changes that improve stall resistance? | [Study 1B · Compare three section-limit methods](studies/FW_STUDY_1B_STALL_METHODS.md). Review absolute and directional evidence separately before Study 2. |
| How should we integrate those quantities within the time goal? | [Study 2 · Integration and performance](studies/FW_STUDY_2_INTEGRATION.md). Include the [CPU and GPU comparison](studies/FW_STUDY_2_RUNTIME.md). |
| When can a new calculation govern a verdict? | Review accuracy, supported conditions, failure behavior, complete evaluation time and changes to historical decisions. Adopt each validated quantity explicitly. Retain the reference method and original evidence for comparison. |

## What happens when the designer presses Solve

The optimizer freezes one revision and starts independent work immediately. The eight sections below assign responsibilities. They do not impose eight sequential waits.

| Work ready to run | What can start next | What must wait |
|---|---|---|
| Bound geometry, workbook, catalog and mission | Mass and inertia, packaging, meshes, section preparation and propulsion data in parallel | Any calculation missing its actual inputs |
| AVL geometry and reference state | Attached derivatives, preliminary CG limits and a power-off cruise estimate at the declared speed | A cruise verdict needs valid speed and model coverage |
| Supported section data | Neutral nonlinear sweep, followed by selected trimmed low-speed states | Launch calculations depending on the launch speed need its validated basis |
| Required lift, control estimate and viscous data | Matched-lift drag, powered equilibrium and power demand | Direct checks of a proposed equilibrium need the actual solved state |
| Each completed case | Publish its evidence, update dependent estimates and schedule necessary checks | A full-day or common control verdict waits for its entire required roster |

For example, the archived B19 screen spent about 106 s on stall, then 34 s on power-off cruise and 63 s on powered cruise. Other CG samples ran during the first 31 s. Test starting the nominal fixed-speed calculation alongside them and sharing the identical CG sample. Measure the resulting completion time. CPU contention, memory and later launch work may absorb the apparent saving. The archived 203 s ended before final publication. See the [B19 timing evidence](https://github.com/M0ooBot/Optimizer/blob/7ee65fea58c91c74c5b9592afe211769bf32a6ea/docs/studies/fw3-issue-28/cruise/README.md) and [current scheduler](../src/planeopt/mvp_fw_development.py).

## 1. Prepare the aircraft once

Bind the light export, workbook, component catalog, intent, geometry and installation to the request. Compute the applicable mass, CG and inertia for each placement and variation. Start geometry, print, spar, packaging and propulsion checks independently. Share one definition of coordinates, forces, moments, control signs, reference area, span and mean aerodynamic chord (MAC). Generate each required mesh once per distinct geometry, control representation and resolution. Record deviations from the export.

For FW1 B, the centreline pusher may move forward. Show motor, thrust point and propeller disc stations in Plane UI with interference and required cutout for both motor and swept disc. Overlap with the uncut wing alone cannot eliminate a candidate. Preserve the uncut aerodynamic and mass models and the original optimizer evidence. Leave W9 open until final CAD verifies the actual installation and 15 mm disc clearance after cutting.

## 2. Prepare section data where needed

Group identical normalized sections by contour, thickness, camber, hinge and control geometry. Share compatible data across chords at matched flow conditions. Cover local Reynolds number, Mach number, angle, transition assumptions and control deflection. Batch NeuralFoil calculations. Test representative-section interpolation against withheld sections before relying on it. Store coverage, confidence, convergence and any clamping for each queried state. Never treat an unsupported extrapolation as a measured or verified value.

For flow5 profile data, prefer XFOIL throughout if accuracy, coverage and runtime permit. [Compare it with selective XFOIL](studies/FW_STUDY_2_INTEGRATION.md#profile-drag-comparison) before choosing. Avoid a full Cartesian product of sections, Reynolds numbers, angles and deflections.

## 3. Characterize the wing on demand

| Calculation | Initial work | Refinement and limits |
|---|---|---|
| AVL, attached flow | Use a fixed reference point. Obtain forces, moments, span loading and stability and control derivatives. | Check linear predictions against direct solves at cruise, elevated lift and symmetric and differential control settings. Reuse matrix data only if every dependency matches. |
| Vortex Step Method (VSM), experimental | Characterize the bare neutral wing, then selected finned and trimmed states. | Refine near changing gradients, local peaks, loss of control response and uncertain boundaries. Track local coverage, convergence, resolution and dependence on sweep direction. |
| Thick-panel flow5, experimental drag | Use a separate headless C++ executable with pinned flow5 and XFOIL libraries. Compare against the original script-mode results. | Sample relevant launch, climb, cruise and fast conditions at matched lift, flow state and control geometry. Require complete strip coverage. Account for induced, profile, fin and installation drag once each. Report omitted effects. |

Start sparse. For Study 2, test whether a neutral AVL case plus cruise, elevated lift, two symmetric and one differential control cases are necessary. For VSM, test initial speed factors 0.85, 1.0 and 1.25 times `sqrt(2W / (rho S))` with seven angles from 0° to 18° where supported. These are sampling experiments, not required solver counts. Study 1 may change them. Reuse exact states and refine only where the decision requires more support.

## 4. Solve equilibrium without nested expensive searches

**AVL governs both lift and pitching moment in attached flight.** Use the validated drag model at matching lift and controls. Record the flow5 angle required for that match. Check for incompatible loading or attitudes before accepting a combined solution. Retain the current drag path for production while validation is pending. Do not substitute VSM lift into an AVL moment calculation. Nonlinear corrections to AVL are deferred.

1. Start with an available power-off estimate. For steady level powered flight solve simultaneously for angle of attack, symmetric elevon and thrust. Balance lift plus vertical thrust against weight, forward thrust against drag, and aerodynamic plus installed thrust moments about the CG. Check that the propulsion system can deliver the demand.
2. Evaluate residuals using validated local responses. Include thrust axis and application point. For full throttle, use available thrust and solve the appropriate climb or acceleration condition. Label power-off fixed-speed pitch balance separately from steady level flight.
3. When a state lacks coverage, request the missing direct sample once and update the local response. Avoid an external solve per inner iteration. Stop refinement on convergence, inadequate support or exhausted declared numerical attempts. Record the reason and residuals.
4. Recheck governing states directly at the solved conditions. If a check disagrees beyond the validated tolerance, refine locally or mark the affected conclusion unresolved. Never report equilibrium from an unsupported low-speed branch.

## 5. Limit the routine workload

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

### Find the feasible CG regions

Use the [installed CG tracks](FW_CG_SCREEN_SPEC.md#1-reproduce-the-installed-grid). Preserve the full XYZ vector on each mass track and distinguish nominal installed cases from the common longitudinal interval. Intersect the installed range with each requirement's supported intervals. At fixed state transfer moments by `M_CG = M_ref + (r_ref − r_CG) × F` in one frame, including each force once. Rebalance trim at the new CG. Find boundaries analytically where possible, sampling adaptively for nonlinear regions, interior failures and disconnected intervals. Never join intervals across unsupported states.

Report the governing constraints, margins, battery locations, provisional recommended CG and verified points. Propagate model and interpolation uncertainty through retrim, control reserves and boundary estimates. Directly check boundaries, ambiguous margins, the recommendation and suspect interior points. Isolated checks alone cannot verify a continuous interval. Require a conservative bound to exclude unsampled regions. Compare against the existing discrete grid and full reference evaluator before changing their roles.

## 6. Assess control and stability

- **Low speed.** The future goal is minimum controllable speed at or below 8 m/s at warm-day takeoff mass. Local inboard stall above 8 m/s may be acceptable given sustained weight support, trim, gentle progression, tip-stall resistance and sufficient pitch and roll authority. Report first local limit, global peak and remaining authority separately. Retain original W7, P1 and launch-speed basis pending explicit replacement. A disputed W7 alone warrants review before discarding a design.
- **Launch.** Model the intended full-throttle running release with negligible extra throw. The current 1.2 × W7 reference speed is an evaluation point. Actual release airspeed and transition to sustained flight remain unverified. Keep W10 open for designer review, including grip and disc clearance. Defer the transient simulation.
- **Controls.** Retain W2 static margin with its uncertainty band, W3 pitch travel, W4 common mixing limit and W5 signed roll checks. Report remaining mechanical travel separately from aerodynamic authority. Show which condition limits each surface. A partial roster supports only a local diagnostic.
- **Dynamics.** Preserve directional stability, dihedral effect, Dutch roll, spiral and roll modes. Add short-period and phugoid diagnostics only when derivatives and inertia are credible and costs are measured. Show missing evidence explicitly.

### Interpret results consistently

| Assessment | Meaning and follow-up |
|---|---|
| Pass | Supported evidence meets the requirement over the relevant uncertainty range and stated scope. |
| Marginal | Supported bounds include both compliant and noncompliant outcomes. Show both margins and sensitivity. |
| Fail | Validated evidence demonstrates a violation even at the favorable bound. Identify the governing case. |
| Unresolved | Missing support, invalid inputs, failed numerics or material unexplained disagreement. Preserve the candidate and identify what would resolve the issue. |

Apply each criterion's original tolerances and inclusive or strict limits. For the existing inclusive W2 and W3 checks, a nonnegative worst margin passes, a negative best margin fails and an overlap is marginal. Keep preliminary, direct and verified evidence distinct from the assessment. Preserve original verdicts and open requirements. Avoid averaging conflicting solvers. Escalate selectively through numerical checks, section data or independent models, then explicitly chosen CFD or physical measurements. Prefer robust alternatives where uncertainty persists.

## 7. Schedule work and publish progress

**Start ready work immediately.** Prioritize prerequisites on the longest dependency chain, first evidence across categories, required refinement and direct checks, then requested supplementary work. Within an investigation prioritize the chosen questions. Keep independent branches running when one fails. Extra capacity does not authorize additional investigations.

- **Resource modes.** Balanced reserves interactive headroom. Maximum performance can use the full efficient budget. Custom respects user limits. Account for affinity, available memory, worker reservations and native math threads together. Calibrate competing jobs and individual solves. Keep a CPU-only path. Study 2 tests GPU concurrency early. Production GPU support remains deferred.
- **Sessions.** Keep compatible solvers alive within a request. Share identical pending and completed calculations. Key reuse on actual geometry, mesh, controls, flow, polar content, numerical settings and model versions. Include continuation direction, initial circulation and predecessor state for path-dependent solves. Matching array dimensions alone is insufficient. Reset affected state after failure or a dependency change. Defer persistent cross-revision and cross-project caching.
- **Retries.** Define a finite recovery list per failure class before dispatch. Count fallbacks and retries together across scheduler and solver layers. Record root cause, changed input or numerical strategy, outcome and elapsed cost. Stop when the list is exhausted. Do not retry physical failures or unsupported data as numerical failures. Report unresolved cases without blocking independent work.
- **Adaptive work.** Before each experiment declare finite limits per case and request on new solver states, refinement steps, CG interval subdivisions, equilibrium iterations and total attempts. Count newly generated points as well as retries. Reserve work for independent categories. Stop extending a branch when more samples cannot change its assessment or its allowance is exhausted. Finish valid work already running, retain supported results and leave remaining gaps unresolved. Record the stop reason. Use Study 2 measurements to set production limits independently of elapsed time.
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

**Every evaluation produces a timing report.** Save time to first result per category, progress times, total wall time, longest dependency chain with waits, peak RAM, CPU and available GPU utilization, device memory and warnings. Per solver show requested states, actual calls, batch sizes, iterations, matrix builds, polar generation, shared results, fallbacks, retries and their costs. Keep overlapping task durations separate from elapsed time. Study 2 sets workload budgets from measured counts.

**Regression suite.** Freeze a simple rectangle, B06, B19, a known feasible case, a known infeasible case and a numerical challenge. Record expected evidence and input hashes. Benchmark each component when it first runs, then repeat at integration milestones and before solver upgrades. Compare numerical outputs, margins, decisions, coverage, peak memory and workload alongside cold and repeated warm times. Recheck noisy results and report the range. Apply the following rules to repeatable median slowdowns against the accepted baseline.

| Slowdown | Action |
|---|---|
| Under 5% | Accept normal variation if results and coverage agree. |
| 5% to under 10% | Flag for review. |
| 10% through 20% | Investigate and document the justification. |
| Over 20% | Resolve or obtain explicit approval before adoption. |

These are adoption rules. They never stop an active evaluation. Report absolute goal misses even when the regression threshold is clear.

## Scope after the studies

Keep ranking changes, Pareto selection, persistent caching, nonlinear AVL corrections, production GPU support and transient launch simulation deferred. Leave maximum allowable mass for later candidate selection. A detailed performance envelope is an optional future investigation. Routine solves stay mission-specific.
