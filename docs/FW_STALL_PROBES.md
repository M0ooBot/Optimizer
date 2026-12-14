# First-section stall performance on B06

13 December 2026 · [Reference solver](https://github.com/M0ooBot/Optimizer/tree/8df8db36d5e9518bb0b888ee623b2bcad8de4622) · [B06 input revision](https://github.com/M0ooBot/Optimizer/tree/c7c3b0230b6b21e902b2f5cf82d6e5cb559fa9f1/designs/fw1-b) · [Issue 24](https://github.com/M0ooBot/Optimizer/issues/24)

**Pursue C1 first, starting with airfoil geometry preparation. Keep the existing full-wing speed search as the default.** The C1 prototype preserved the original computations after reusing geometric data. C2 saved evaluations with a prior answer available, but adds dependencies to a cold screen. Predicting the critical strip was faster and failed numerical counterexamples. Leave C3, predicting performance by scaling between conditions, for future work. No production changes were made in these experiments.

## What W7 actually solves

The [study planner](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/mvp_fw_study.py#L506-L588) uses a bare main wing with neutral elevons. It tests two atmospheres (1.182845 and 1.269453 kg/m³) at three paired mass and section lift assumptions. The warm and cold days each use the following combinations.

| Level | Mass (kg) | Multiplier on section maximum lift |
| --- | ---: | ---: |
| Low | 0.654216 | 1.10 |
| Expected | 0.814642 | 1.00 |
| High | 1.017123 | 0.90 |

1. [Prepare the loading](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/aero.py#L1241-L1321) using two AeroSandbox lifting-line calculations at 0° and 4°. Both use 1.25 times the speed corresponding to an aircraft lift coefficient of one for that mass and atmosphere. Each B06 calculation resolves 3,040 strips. The AVL fork proposed for trim and roll does not accelerate this path.
2. [Validate attached flow](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/aero.py#L1213-L1230) for both samples at every strip. Reject separated or invalid samples before fitting the section loads against aircraft lift coefficient.
3. [Search for the speed](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/aero.py#L1323-L1402) where the largest local ratio of required lift to available lift reaches one. For each trial speed, compute local Reynolds and Mach numbers and use NeuralFoil at 177 angles from −20° to 24°. The stock Brent search spans 0.3–3 times the unit-lift speed, with an absolute speed tolerance of 0.00001 m/s. Identical speeds within a solve and exact duplicate strip inputs within a polar call already share work.
4. [Return section evidence](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/mvp_fw_checks.py#L268-L298) including the critical strip, span position and lift fraction at elevon midspan. The first strip within 1e−10 of the maximum wins a tie. W7 checks speed on the warm day and location on both days. The speeds also affect launch cases and the validity of cruise and fast checks.

### Where the original 93.05-second W7 batch spent time

| Phase | Calls | Sum of elapsed task times | Warm expected case |
| --- | ---: | ---: | ---: |
| Loading, two lifting-line runs per case | 6 | 205.35 s | 34.54 s |
| Attached-flow validation | 6 | 38.01 s | 6.30 s |
| Full-wing lift limits during speed search | 66 | 303.66 s | 50.46 s |

These are the original B06 evaluation's recorded stages. All six loading tasks finished within a 35.45 s batch. Much of the work overlapped. Selecting only the warm expected case would still leave about 91 s of work at that run's per-task timings. Dedicated single-case measurements can differ. A warm-start strategy that waits for a reference case can add a second sequential stage even if it reduces total calculations.

## Fresh reference on the six conditions

The probes reconstructed the case roster from the pinned export, workbook and catalog, checked the input hashes and used the same AeroSandbox 4.2.10 and NeuralFoil 0.3.3. These are new solver runs on the Core Ultra 9 285H under Ubuntu WSL, with one native math thread per worker. The tests ran alongside other probes. The program under study matches the source at the reference revision. No forked AVL calculation participates in W7.

| Atmosphere | Mass | Speed (m/s) | First strip index | Semispan | Elevon midspan lift fraction |
| --- | --- | ---: | ---: | ---: | ---: |
| Warm | Low | 7.522688 | 1455 | 84.325% | 96.696% |
| Warm | Expected | 8.788985 | 1439 | 79.108% | 97.287% |
| Warm | High | 10.383358 | 1439 | 79.108% | 97.614% |
| Cold | Low | 7.254271 | 1445 | 80.518% | 97.073% |
| Cold | Expected | 8.504358 | 1439 | 79.108% | 97.414% |
| Cold | High | 10.059130 | 1439 | 79.108% | 97.596% |

All six fresh searches required 11 full-wing evaluations each. The complete expected-mass rows for both atmospheres matched the archived results. So did the published W7 margins and verdicts. Warm stall speed remains open because the band crosses 8 m/s. Location fails on both days. All six exceed both limits of 60% semispan and 90% elevon midspan lift fraction. The warm low-mass case stalls farther outboard than the expected case even though it stalls at a lower speed.

## C1 · Reuse the geometry

One warm expected-mass solve made 12,160 airfoil calls while preparing the loading and another 19,760 during validation and the speed search. The same 1,520 distinct airfoil geometries recur. Every standard airfoil call normally normalizes the coordinates and fits a Kulfan shape before computing the flow response. The probe cached those geometric transformations and still evaluated the actual coordinates, controls, angle, Reynolds and Mach inputs required by each case.

After existing query grouping, a separate inventory of the six stock polar finishes found **no additional identical points** among 17,756,640 speed-search and 984,960 attached-flow inputs. The inventory compared airfoil identity and coordinates, controls, model, angle, Reynolds and Mach. Caching complete polar results across these conditions has no demonstrated benefit here. Geometry preparation has a different reuse pattern.

Three instrumented processes started together on the same machine, each with one native math thread. The table sums the two separately timed stages of one warm expected-mass condition per variant. The polar finish includes attached-flow validation.

| Scope of reuse | Loading | Polar finish | Sum | Change from control |
| --- | ---: | ---: | ---: | ---: |
| Original computation | 29.82 s | 49.61 s | 79.43 s | — |
| Airfoil normalization and Kulfan fit | 26.73 s | 45.38 s | 72.11 s | −9.2% |
| Above plus airfoil blending and dense geometric influence terms | 20.86 s | 47.19 s | 68.04 s | −14.3% |

All three reproduced the 27 published fields of that case exactly. Two earlier runs under different competing loads took 87.51 s and 83.53 s for the original and airfoil-only variants. They also matched exactly, including the rejection of a deliberately invalid 90° attached-flow sample. The matched trial was a shared-host experiment. No measured timing here is a complete six-condition scheduler run. Production normally separates loading and polar validation into different tasks, so their caches may be cold on different workers.

The combined variant reproduced the prepared load data for all six cases, comparing every numerical sample array byte for byte. The five further loading stages took 12.96–13.65 s each in the same process after reuse became possible. Only the warm expected case went through the complete modified polar finish. The three saved warm expected result files were byte-identical. Tests with altered foil coordinates, vortex strengths, points, direction and core radius matched their unmodified references.

The dense probe cached velocity influence terms before applying the current strengths. It retained the original sums, freestream-dependent system assembly and linear solves. The extra arrays alone require about 423 MiB per process at this mesh size. A process cache replicated across workers can reduce concurrency. Count it against the memory reservation and measure total throughput before adopting it.

### What to implement in C1

Limit the first change to immutable normalization and Kulfan fitting for ordinary AeroSandbox airfoils within a single job. Key on airfoil type and identity, exact coordinate bytes, shape, precision, transformation arguments and solver versions. Retain the original normalization metadata. Preserve rotation of angle of attack, Reynolds scaling, translation, moment-reference corrections and all existing controls, Mach and model inputs. Evaluate the flow afresh. When the supported interface cannot preserve those semantics, including for custom foil or control behavior, use the entire stock call. Do not swallow numerical errors or share mutable objects.

The 9.2% trial isolates these two transformations. The 14.3% trial includes both blending and dense geometry reuse. It cannot show how much either contributes alone. Leave blending out until a separate blend-only experiment measures it. The loading trace also found 3,040 distinct scalar pre-solve queries among 6,080 calls and 6,079 distinct post-solve queries among 6,080. Treat complete identical pre-solve query reuse as a separate future experiment. These differ from the attached-flow and root queries counted above.

Defer dense caches, C2 bracket seeding, the strip shortcut and C3 scaling. Retain both stock load solves, attached-flow validation, full-wing speed search, tie rule and refusal behavior. Exercise translated, rotated, scaled and perturbed shapes, transformed moment coefficients, changed controls and changed operating points. Verify misses on every changed key and isolation across workers and requests. Compare every returned polar field, prepared array, final case and failure against stock. Require exact agreement on the pinned same-build fixtures. If a supported path cannot meet it, keep stock and report the gap.

The scratch scripts intercept library calls to isolate the opportunity. Use supported upstream interfaces in production. If deeper reuse requires a library change, review that separately against the [solver integration rules](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/docs/FW_3_READINESS_SPEC.md#runtime-and-the-190-mm-discrepancy). Avoid global runtime patches. Dense reuse additionally depends on mesh vertices, evaluation points, trailing direction, core radius and numeric precision. Never reuse solved strengths or the assembled linear system solely because the wing shape matches.

### Opt-in C1 polar trial

Call `planeopt.stall_airfoil_probe.probe_stall_airfoil_preparation(airplane, weight_n, ...)` to compare one case with `planeopt.aero.critical_stall_speed`. Both accept the same atmosphere, section factor, spanwise resolution and control deflections. The probe returns the ordinary stall result and counts of preparations, hits and whole stock polar calls. Each invocation starts with an empty cache. The normal stall solver and screen continue to use stock polars.

Reuse applies to the attached-flow checks and full-wing speed search with AeroSandbox 4.2.10 and NeuralFoil 0.3.3. It keys on the airfoil type and name, coordinate shape, dtype and bytes, preparation arguments and library versions. The probe retains normalization metadata and fits through the public `Airfoil` API, then uses the public `KulfanAirfoil` polar with the pinned coordinate and moment-reference corrections. Foil subclasses, custom controls and unverified versions use the whole stock polar call. Both loading solves use stock code because `LiftingLine` builds and evaluates the strip airfoils internally and exposes no public polar callback in 4.2.10. [AeroSandbox 4.2.10 Airfoil API source](https://github.com/petersharpe/AeroSandbox/blob/v4.2.10/aerosandbox/geometry/airfoil/airfoil.py) · [AeroSandbox 4.2.10 LiftingLine source](https://github.com/petersharpe/AeroSandbox/blob/v4.2.10/aerosandbox/aerodynamics/aero_3D/lifting_line.py)

Run `python -m pytest tests/test_stall_airfoil_probe.py` on the pinned build to reproduce byte-for-byte agreement on every polar array, including `CM` for translated, rotated and scaled foils. The tests also compare the prepared numerical arrays and complete stall result for a small wing with asymmetric control deflections, and the rejection of a separated load sample. Scheduler parity, speed and memory on the six B06 conditions remain to be measured for this probe.

## C2 · Use a prior solve to guide the next speed search

The direct lifting-line solve and NeuralFoil have no iterative state to resume. The opportunity is the scalar search for stall speed. This test gave the next condition a previously computed speed and the local slope of the preceding residual curve. The probe evaluated both original endpoints, tried two new full-wing speeds and used the narrower bracket only when the residual was positive at the lower speed and negative at the upper speed. The fallback was the original search.

| Full-wing search variant | Warm low / expected / high | Cold low / expected / high | Total |
| --- | --- | --- | ---: |
| Original | 11 / 11 / 11 | 11 / 11 / 11 | 66 |
| Prior speed and slope | 11 / 9 / 9 | 8 / 8 / 8 | 53 |

All five seeded cases found a narrower bracket. The critical indices and W7 verdicts agreed with stock. The largest speed change was 0.000000783 m/s. A simpler trial using just the previous speed took 10 full-wing evaluations on warm expected and 8 on cold expected. Both retain the wide search endpoints.

**The 19.7% reduction in trial speeds is conditional.** Each seeded case read a freshly computed stock predecessor. This isolates the effect of the guess and does not measure a chained production run. Warm low supplied warm expected, warm expected supplied warm high, and each warm result supplied its cold counterpart. Starting from scratch would put warm low, warm expected, warm high and cold high in sequence. At the observed counts, that path would require 37 successive full-wing passes where the independent reference paths each require 11. This is a dependency comparison, not a latency forecast. The work can pay off when an agent later requests another condition and its predecessor already exists.

Narrowing a bracket can select a different crossing. It can also omit invalid strips encountered at other speeds. In the probe, the fallback can catch an invalid trial and retry the original bracket. A production design must keep that failure visible, check the final residual, preserve the governing case and test sensitivity to the order of requests. Keep cold independent solves as the reference.

### Predict the governing strip

The second experiment chose the maximum-ratio strip at the low-speed endpoint, solved for that strip, checked the entire wing at the proposed speed and switched strips if another governed. Both original endpoints and the attached-flow checks remained. No archived strip index is needed for this version.

Each of the six B06 cases took four full-wing checks and two single-strip root searches. Per case, the public airfoil calls in the speed search fell from 16,720 to 6,098. The total full-wing calls fell from 66 to 24. The largest speed shift was 0.000000078 m/s. The reported strips matched in all cases, including both changes at low mass. A separate small wing with a changed tip airfoil also recovered the new critical strip after receiving the previous one as its starting guess.

In a separate paired warm expected trial with the same instrumentation on one CPU, the speed search fell from 38.04 to 14.02 s. The polar finish including validation fell from 43.22 to 18.54 s. Neither time includes lifting-line loading. B06 kept its W7 verdicts and the same cruise and fast speed validity outcomes. This is insufficient evidence for adopting the shortcut.

Synthetic tests explain why checking the whole wing only at the endpoints and proposed answer is insufficient. In one, the original full-wing search found a higher-speed crossing near 2.801 in normalized units. The shortcut accepted 1.000. In another, a strip returned an invalid lift limit at an intermediate speed. The original search refused the calculation while the shortcut returned a number. Identical strip curves preserved the tie rule. Two different strip curves crossed unity at exactly the same speed, yet the methods reported different stations despite a difference of less than 0.000001 in normalized speed. These are constructed numerical counterexamples. They show a failure mode even if a specific aircraft happens to agree.

## Development behavior and verification

Aim for useful initial evidence across all performance categories. **60 seconds is a performance goal.** If the initial work takes longer, keep going and record the elapsed time. If the caller sets an explicit time limit, stop dispatching new work at the cutoff, preserve completed evidence and leave the choice of continuation to the agent. Keep insufficient coverage visible. A faster screen cannot make a release decision.

The agent can select [follow-up checks](FW_DEVELOPMENT_SPEC.md#agent-selected-work) after seeing the initial screen. Cache transformations within the current job only. Do not reuse calculations across requests or design revisions. Earlier results can be displayed as history with their original scope. A change of mass can leave geometry intact while invalidating the loading, stall speed and launch case.

Before adopting a solver change, compare the six-case wall time and peak memory with the production scheduler on matched hardware and CPU budgets. Include at least three cold repeats, worker startup, serialization and cleanup. Exercise one worker, many workers and memory-limited concurrency. Validate alternate airfoils, twist, asymmetric controls, shifts in critical strip, mirrored ties, near-limit verdicts, invalid polars and separated flow. Check all per-strip fields and downstream launch speeds alongside the W7 and P1 decisions.
