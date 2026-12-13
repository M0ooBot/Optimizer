# Where the flying-wing solver spends its time

13 December 2026 · [Optimizer main at 8df8db3](https://github.com/M0ooBot/Optimizer/tree/8df8db36d5e9518bb0b888ee623b2bcad8de4622) · [Issue #24](https://github.com/M0ooBot/Optimizer/issues/24)

**Build a short path to the first decisive failure and optimize the CPU velocity calculation first.** B06 spent almost 96% of its full evaluation on CG. One required cruise trim already disqualified the tested installation, given a known stall guard. For cases that do need roll verification, a change to two matrix products reduced a four-state AVL replay from 45.36 s to under 7 s on either CPU or GPU. The RTX 5060 Laptop beat one optimized CPU thread but lost to eight in this isolated replay.

These are separate improvements. A short search answers a narrower question. Faster math could preserve the full answer, subject to validation. No measured run has delivered the complete B06 evaluation or its full CG evidence within 60 seconds.

## Decisions for the next implementation

Use the [development implementation contract](FW_DEVELOPMENT_SPEC.md) for initial coverage, investigation selection, scheduling, comparison and publication. The [CG contract](FW_CG_SCREEN_SPEC.md) defines conditional evidence and the optional time limit. The remaining sections report experiments and potential later work. The contracts take precedence over exploratory suggestions.

* **CPU scheduling.** Start with CPU only. Select the number of workers and math threads per worker together, respecting process affinity, the user's ceiling and memory reservations. Calibrate with both a single latency-sensitive solve and batches of independent work. Retain a manual override. Keep GPU execution as a future option. No eight-thread ceiling belongs in the product.
* **Development mode.** Give the design agent an initial assessment of every category. Show signed margins, previous comparable results, coverage, unresolved evidence and the runs that produced them. A failed requirement can make deeper work unnecessary within a check. Keep independent categories visible so that a change intended to improve one cannot hide a regression in another. Let the agent select further investigations singly or in groups. No automatic refinement after the initial screen.
* **Ready work.** During development, favor first results across categories and the prerequisites that unlock them. Dispatch a check when its own inputs are ready. For example, a warm-day cruise trim need not await a cold-day stall result. Raise the priority of explicitly requested investigations and reuse queued or running work when inputs match. Preserve the CPU and memory budgets, deterministic report order and error handling.
* **Time and continuation.** Aim for 60 seconds. Continue the planned screen beyond that target when needed. Only a separately requested hard limit should stop new work on elapsed time. In that case return available evidence and the unfinished checks for the agent to choose from. Keep normal fault handling and cancellation separate.
* **AVL.** Retain the stock binary as a reference. In a versioned fork, first test direct matrix multiplication (B1), then independently test precomputed velocity responses (B2). Make each change independently switchable and validate it against stock before promotion. Defer changing the moment reference to share work across different CG positions (B3). A future in-house vortex lattice solver can use the same interface once the optimizer is stable.
* **Roll symmetry.** Investigate mirrored inference in development only after validating the actual geometry and mesh, reference, control mapping and limits, flow, propulsion and loading. Tie each inferred result to its direct source and mark the direction as inferred. Compare against direct positive and negative cases across the supported envelope before enabling it. Run both directions on any failed or uncertain symmetry check. Always solve both signs directly in full verification.
* **Stall and powered trim.** Prioritize scoped airfoil preparation reuse for the next W7 implementation trial. Keep the original speed search as the reference. The [stall probe results](FW_STALL_PROBES.md) explain the remaining risks. Leave Reynolds-based scaling for future work. Defer powered-trim investigations until the AVL and stall changes are stable.

### Why eight threads is only one measurement

The current [runtime](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/mvp_runtime.py#L134-L190) sizes its process pool from the CPUs available to the process and any lower user limit. It constrains native math libraries to one thread per worker. The experimental settings below vary threads in one solver's velocity products.

Three follow-up 16-thread trials on the same 19-state sequence took 18.968, 21.540 and 18.297 s. The median was **18.968 s**, versus 13.518 s on one thread and 10.590 s on eight. OpenBLAS reported 16 active threads. All three coefficient files matched the eight-thread control byte for byte and reproduced the archived W5 calculation. The trial groups ran at different times. These results do not establish an optimal worker configuration on this or any other host.

## What the optimizer actually needs to decide

| Decision | Least work justified by the evidence | B06 result |
| --- | --- | --- |
| Can this exact installation meet every mandatory requirement? | For this narrow question, check static constraints and one valid required cruise trim. Stop only this inquiry on a decisive failure. Keep independent development categories running. | One AVL call exposed two failures. The three solver scopes took **14.37, 14.58 and 14.96 s**. |
| Could moving the battery rescue it? | Check the same necessary condition at every original installed grid point. | **17 calls**, 34.34–40.49 s including setup. Every point failed both checks. Between-point behaviour remains unknown. |
| Which designs have promising stall performance? | Use the existing W7 trial workflow, retaining the chosen test mass and atmosphere. Prefer inexpensive feasibility checks first when many candidates fail them. | The full six-condition W7 batch alone took **93.05 s**. |
| What does the complete evaluator say about this design? | Preserve all governing cases, uncertainty, diagnostic evidence, and the connected CG search. | **6,841.22 s** total, of which **6,559.26 s** was CG. |

Choose the question first. The nominal pack-forward station at 238.246 mm lies outside the common 238.851–246.177 mm grid. A failed installed design can still have a better pack placement. Do not discard an entire wing family on the strength of its present installation. If the caller already wants the CG grid, go straight to that screen and avoid paying for both probes.

### New single-trim experiment

Using the [frozen B06 inputs](https://github.com/M0ooBot/Optimizer/tree/c7c3b0230b6b21e902b2f5cf82d6e5cb559fa9f1/designs/fw1-b) and the stock AVL 3.52 binary from the [baseline](https://github.com/M0ooBot/Optimizer/blob/4ca52f0828f96556e402e0db3fb40ca20e7377d9/docs/FW_B06_CG.md), the probe repeated the actual forward-pack, warm-day, expected-mass, 12 m/s power-off case from the workbook. At a mass of 0.814642 kg, static margin was −8.424% MAC and pitch trim was +10.84749°. Even the favourable model-band edges missed W2 by 9.424 percentage points of MAC and W3 by 2.181°. All 20 recomputed trim fields, including the 96 AVL fields, and both labelled verdict rows matched the full record exactly.

| Run | Frozen input and model setup | Solver scope with teardown | Python process wall |
| --- | ---: | ---: | ---: |
| 1 | 0.223 s | 14.369 s | 16.386 s |
| 2 | 0.167 s | 14.576 s | 15.703 s |
| 3 | 0.161 s | 14.957 s | 16.042 s |

Both short experiments used the archived 8.789 m/s stall speed for the cruise validity guard. Neither ran fresh W7, a full MCP request or publication. The 17-point measurements come from [the earlier screen study](https://github.com/M0ooBot/Optimizer/pull/26). A standalone tool must label unverified stall validity. Never invent a guard, declare an unresolved case failed, or infer eligibility from a surviving subset. A useful next test is a cold public request with a supported positive light export as well as B06.

## Cost of the current evaluation

The benchmark source matches main under `src/`. The review used the saved full baseline, the earlier instrumented replay and focused probes. No new two-hour evaluation was needed for the stage accounting.

| B06 baseline stage | Wall seconds | Interpretation |
| --- | ---: | --- |
| W7, six stall cases | 93.05 | All six currently complete before nominal trim submission. |
| Nominal OFF/ON trims | 81.05 | Eight pairs. Their common mixer limit feeds launch roll. |
| W5 nominal roll | 103.96 | 24 signed settings, 72 AVL calls. |
| CG | 6,559.26 | 17 stations, 306 OFF/ON pairs, 612 trims, 4,746 AVL and 1,072 lifting-line calls. |
| W10 screens / full throttle / cruise evidence | 81.57 / 100.05 / 126.50 | Background batch intervals overlap other work. Adding them would double-count elapsed time. |

The first four stages account for about 6,837 s of the 6,841 s request. CG alone took **95.9%**. Removing the CG stage would still leave the stall, trim and nominal roll sequence. On the [C5 replay](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/docs/FW_C5_EVALUATION.md#full-stock-replays), the CG domain was empty and the same three stages occupied 674.4 s of 693.4 internal seconds. B06 and C5 have different geometries and compute limits. Use C5 to identify the next bottleneck, not to predict B06 latency.

## Findings by decision and module

### High impact for design iteration

1. **Eligibility is determined late.** [The evaluator](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/mvp_evaluate.py#L815-L907) computes the full flight record before it reduces mandatory failures. This is appropriate for the report. A separate search call should expose an early, resolved blocker. Run W1 dimensional constraints and the wing-tip and fin Reynolds checks before W7. [Tip Reynolds](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/mvp_fw_study.py#L1162-L1180) only needs geometry, cruise speed and atmosphere. All four B06 values passed. Test mass-track overlap early when a CG interval is required. An empty overlap rules out a window, not every flight requirement.
2. **Work continues at blocked stations.** [Station planning](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/mvp_fw_study.py#L791-L949) schedules whole groups before checking the results. Use the [proposed screen](https://github.com/M0ooBot/Optimizer/pull/26) for exploration. On survivors, check likely limiting OFF conditions, then powered trims and finally W5 at the actual W4 command. One negative worst-case margin can mean an open band. Require a resolved failure before discarding a point. Report all skipped work. Full evaluation must still expose missing or unresolved evidence elsewhere.
3. **The expensive stall screen can run on designs that are already blocked.** W7's six loading jobs used 205.35 summed task-seconds. Attached-flow checks used 38.01 and 66 polar evaluations used 303.66. B06 failed stall *location*. Expected first stall occurred at 79.1% of semispan versus a 60% limit. Speed stayed open because 7.523–10.383 m/s spans the 8 m/s limit. The existing [trial tool](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/tools/screen_fw_trials.py#L148-L212) already shares identical W7 solves and uses a single declared condition. The [six-case stall probes](FW_STALL_PROBES.md) distinguish geometry reuse from changes to the speed search.
4. **Diagnostics remain active on light exports.** The automatic setting already skips the optional pitch comparison on finned light designs. [Cruise evidence](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/mvp_fw_study.py#L1182-L1236) separately computes a 16-strip span loading and three bare-wing roll probes per successful cruise case. The 12 roll probes used 134.83 summed task-seconds. They ran concurrently with other work, so that figure cannot be subtracted from wall time. Keep these diagnostics in the full record and off the screening path. W6 and W12 already consume stored derivatives and W11 consumes the powered cruise result. Rewriting those three checks is unlikely to help.

### Opportunities that retain full evidence

* **Release a day only after its W7 cases settle.** [The study schedule](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/mvp_fw_study.py#L1343-L1455) waits for all six W7 results. In verification, each day can advance independently after its own three mass cases finish. An expected-mass result alone cannot release the day's dependent work. A later sibling error invalidates that day's stall set under the [current rules](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/mvp_fw_study.py#L540-L555). Preserve the original day setup, launch availability, cruise and fast guards and deterministic error priority. Within [the split stall batch](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/mvp_fw_study.py#L308-L325), dispatch a ready polar job promptly and assemble results in original order. Test both sibling completion orders before adoption.
* **Refine the two CG boundaries concurrently.** [The boundary loops](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/mvp_fw_cg.py#L136-L181) currently refine forward then aft. Both brackets are known once a connected passing grid has been found. Batch the next required point on each side together. Retain bisection, 0.05 mm tolerance, inward rounding and reported station checks. This saves nothing on B06. In the [aerodynamic-end fixture](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/docs/FW_RUNTIME_PROFILE.md#aerodynamically-limited-cg-ends) eight bisection points took 96.85 s of one 274.20 s scan. A single point already uses many workers, so a twofold improvement is not guaranteed.
* **Match reservations to actual work.** [The scheduler](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/mvp_runtime.py#L589-L677) budgets memory as well as CPUs. The original B06 scan averaged 9.52 active station pairs on 16 available CPUs. A finned OFF-only probe can use an AVL-only reservation because it never runs powered drag or the diagnostic meshes. The measured 17-point probe conservatively used the whole-pair reservation and peaked at 11 workers. Validate actual process memory before changing limits. A lower reservation is inappropriate for a combined OFF/ON task.
* **Count the work being optimized.** Label the [span-loading solve](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/mvp_fw_checks.py#L320-L333) separately. It calls the lattice directly, so the 1,118 recorded lifting-line calls are a count of labelled calls. Capture queue time, per-point failure, skipped work, solver state and kernel timings separately. The saved runtime ends before the last file write. Use client round trips for performance claims.

### Lower priorities and other solver paths

Input snapshot, workbook parsing, geometry read, W1, W8, W9 and report preparation together cost well under one second on the light B06 export. Repeated mass construction and rereading authenticated files on full finalist exports are cleanup candidates. Preserve snapshot and hash checks. Structural strength is outside the B06 evaluator's stated scope.

The two launch days reuse the same full-power operating conditions in W10 and the corresponding nominal full-throttle check. Each day's full-throttle cruise also asks for the same power point at both pack positions. Four repeated power lookups could share immutable results on B06. The trims still depend on CG. There is no evidence that the lookup cost warrants priority. W10 already checks the climb-angle limit before solving a potentially unnecessary climb equilibrium. It remains open for designer approval. P1 already reuses W7.

The separate [SAE payload search](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/mvp_study.py#L620-L683) already checks fixed limits, empty mass, runway and stall before costly loaded trim. It also memoizes operating points. The general [mission optimizer](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/solve.py#L2598-L2647) already screens selected discrete options and gates expensive sensitivity analysis on mesh quality. It requests the same +20 g perturbation again [for the final design](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/solve.py#L2928-L2965). Investigate reusing a successful solve only if the complete optimization problem, starting point and final configuration are identical and provenance is preserved. Never carry a price across a changed design. These two paths were reviewed in source only. Neither contributed to B06 timings.

## Does the GPU help?

**Today's evaluator uses CPU only.** Both Windows and Ubuntu WSL can see the RTX 5060 Laptop GPU (8,151 MiB reported). The CUDA driver initialized successfully. [Compute settings](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/mvp_runtime.py#L341-L362) record hardware inventory but no GPU backend consumes the flag. [The benchmark CLI](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/tools/benchmark_mvp.py#L287-L300) explicitly disables accelerators when a CPU limit is supplied. Make those options independent before future tests. All 3,268 recorded baseline stage rows were CPU.

### Where the time goes inside AVL

An instrumented copy of AVL 3.52 replayed a B06 forward-pack warm launch power-off trim, then three roll commands at the same reference, pitch +10.64666° and helix −0.07. These are four real solver states. They cover one pitch/helix combination within a W5 check. The harness reused the original compiled solver objects with timing and data-capture hooks. Production binaries remained unchanged.

The first state factored a 3,408 × 3,408 influence matrix once. The later three reused its factors. Across all four, AVL called `VELSUM` 17 times. The first profile spent 39.45 s there in 45.51 s of state intervals, including about 0.31 s of capture overhead in the intervals. The three warm states each spent 9.20–9.30 s in velocity accumulation and zero time refactoring the large matrix. Porting only LU would miss the largest repeated cost.

In the upstream AVL 3.52 source, see `aoper.f` lines 1027–1087 and 1357–1378 and `asetup.f` lines 147–256 and 373–493. For each combination of vortex and vector component, the inner loop walks a large Fortran array along its last dimension. This reads widely separated memory locations. For this wing there are nine vectors for each of two velocity influence arrays. The same work can be laid out as two dense matrix products. This change also benefits a CPU.

### Captured-matrix benchmark

On an Intel Core Ultra 9 285H with 16 logical CPUs available in Ubuntu WSL, the probe ran double-precision SciPy OpenBLAS, NVIDIA cuBLAS and cuSOLVER against the captured B06 arrays. The table reports medians of nine warm runs, in milliseconds. The GPU host-to-host timings include synchronization and transfers of inputs and results. The resident row uploads the two large arrays once outside the timer. CPU columns are individual kernel tests with explicit thread limits. Eight threads on every simultaneous worker would exceed this machine's budget.

| Operation | CPU 1 thread | CPU 4 threads | CPU 8 threads | RTX 5060 Laptop |
| --- | ---: | ---: | ---: | ---: |
| Factor and solve the first 18 independent right-hand sides together | 446.51 | 130.30 | 115.43 | 141.80 |
| Solve the same 18 together with factors retained | 13.99 | 8.04 | 11.35 | 9.57 |
| Two velocity products, matrices already on device | 49.58 | 19.86 | 17.31 | 21.37 |
| Same products, uploading both matrices each time | 49.58 | 19.86 | 17.31 | 66.23 |

The two compact influence arrays occupy 557.5 MB (531.7 MiB). Reusing them cuts host traffic per call to 1.72 MB. Loading CUDA libraries, initializing the device and creating the two handles took another 276 ms in this test. Host packing and allocations are outside the table. The GPU solution differed from the original AVL solution by 1.99 × 10⁻¹⁴ relative. For both velocity products, GPU and direct CPU results differed by less than 2.4 × 10⁻¹⁴ relative. The eight-thread velocity timing varied from 16.56 to 30.75 ms, versus 21.10 to 22.16 ms for the resident GPU. The CPU wins on medians here. Shared use across concurrent solver processes remains unmeasured.

### What changed inside a real solver session

Two research builds replaced only the expensive part of `VELSUM`, using either CPU OpenBLAS or GPU cuBLAS double-precision matrix multiplication. Both retained the original CPU factorization and Newton loop. The GPU kept the two matrices in device memory. The short sequence above was extended to all three pitch settings, both helix signs and three roll commands per setting for **one** warm forward-pack launch condition. The first trim started a new session. The W5 calculation used the archived launch inputs and 4.72067° W4 limit.

| Solver math | Trim + 3 roll calls | Trim + 18 roll calls | Range for 19 calls | 18 warm roll calls alone |
| --- | ---: | ---: | ---: | ---: |
| Original loops, instrumented | 45.365 s | Unmeasured | — | — |
| CPU, 1 BLAS thread | 6.817 s | 13.518 s | 13.267–13.554 s | 8.096 s |
| CPU, 8 BLAS threads | **6.136 s** | **10.590 s** | 10.549–10.775 s | **5.421 s** |
| RTX 5060 Laptop | 6.599 s | 11.454 s | 11.369–11.637 s | 5.816 s |

Each optimized cell is the median of three fresh runs. The instrumented control ran once with matrix capture off. Times sum the elapsed Python solver calls including parsing and first setup. They exclude surrounding study work, teardown and publication. The full GPU sequence includes a median 0.311 s to initialize cuBLAS, allocate buffers and upload matrices. The separate kernel startup timing above is a different experiment.

The eight-thread CPU was **7.39× faster** than the original loops on the short sequence. On the longer sequence the GPU took **15.3% less time than one CPU thread** and **8.2% more time than eight**. All 520 parsed coefficient values in each short trial agreed numerically with the control, including five signed-zero changes in the single-thread CPU result. Across the nine longer trials, the 2,470 values agreed with the first optimized CPU run and the iteration counts matched. Each W5 calculation matched the archived signed settings, verdict and −2.153035° margin. The comparison excluded explanatory text added by the study wrapper. These checks cover printed precision. Internal residuals and other cases remain unverified.

**The full scheduler could change the ranking.** The replay kept all states serial in one process. [Nominal W5](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/src/planeopt/mvp_fw_study.py#L690-L715) dispatches three pairs per condition and can overlap them. One GPU could free cores for simultaneous lifting-line work. Sixteen copies of the influence arrays alone would exceed 8,151 MiB. Test a bounded GPU queue against several CPU worker and BLAS thread combinations at equal budgets. This prototype only checks buffer dimensions. Reusing matrices after a same-size change in lattice or influence data would be incorrect.

### Why a faster AVL alone cannot establish 60 seconds

Even if all AVL work became free, 8,267.54 summed task-seconds of lifting-line work remained in the original B06 CG stage. At unchanged costs with 16 perfectly occupied worker slots that alone represents about **517 seconds**. In a separate estimate, retaining 306 cold factorizations at the measured 3.74 s each would require about 72 s on the same idealized budget. These estimates assume unchanged work and per-task costs. Removing competing processes can change those costs. Neither estimate is an unconditional lower bound. Remeasure session reuse after accelerating velocity accumulation because the relative cost of starting a session will increase.

### More work that could disappear even on CPU

1. **Precompute the fixed responses.** At a fixed lattice, Mach and moment reference, `GUCALC` solves six free-stream and rotation responses, each with a base and two control terms. `GAMSUM` combines those 18 vectors using the current controls and flow. Applying each fixed velocity matrix to all 18 vectors once and combining the smaller results at each iteration is algebraically equivalent in exact arithmetic. For the four-state trace, each matrix would see 18 columns once instead of 17 × 9 = 153 column applications. That is a reduction in this operation count, not an elapsed-time forecast. Preserve source/body contributions, derivatives, symmetry settings, active controls and designs. Rebuild on reference or geometry changes. Check cancellation, rounding, residuals and Newton convergence against direct evaluation.

   A one-state feasibility probe fitted coefficients to captured strengths using the 18 responses (rank 16). The eight-thread CPU precomputed the products in 21.72 ms and combined them in 0.063 ms per iteration. GPU precomputation with matrices resident took 21.69 ms. The worst relative deviation from direct multiplication was 2.85 × 10⁻¹⁴. These timings exclude fitting. Production code would need to form the exact coefficients from the solver equations and demonstrate equivalence across changes of state. The probe did not perform a trim using this shortcut.
2. **Investigate redundant backsolves.** The same 18 unit responses are recalculated on every execution even at unchanged reference. In the Newton loop, `GDCALC` also solves for control derivatives immediately before `GAMSUM` writes them again. Trace all side effects and aliases before removal. The full trace contains 26 large backsolves for the initial trim and 24 per warm state. Only the first 18 in each state form an immediately independent batch.
3. **Treat mirror symmetry as a hypothesis.** In the original observer logs, 1,740 matched opposite-sign roll pairs had equal printed lift and pitch moment and opposite rolling moment. The grouped-session replay had 1,813 such pairs. Matching used rounded output fields, and the observer did not capture every state. Symmetric, validated cases could potentially halve W5 effort in a screen. Do not infer this from the nominal wing outline alone. Check the actual lattice, reference, controls, signed limits, flow, thrust and numerical tolerances. Preserve both signs and all pitch settings in final verification under the [current solver rules](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/docs/FW_3_READINESS_SPEC.md#pitch-authority-and-recommended-cg).

## How to decide what ships

Use the installed stock solver as the reference. Keep trial binaries opt-in and record their hashes. The existing [readiness rules](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/docs/FW_3_READINESS_SPEC.md#runtime-and-the-190-mm-discrepancy) require a deliberate change to adopt a modified solver. Keep screening and final verification as separate outputs.

For every proposed backend run the exact same state sequences with matched input bytes and precision. Check converged and unresolved cases, abrupt changes in reference, both roll directions, pitch-band edges, asymmetric controls, finless fallback and solver failures. Compare every returned field, raw residual, governing case and W1–W12, P1 and CG verdict. Require exact categorical agreement. Start numerical investigation at absolute tolerance 1e−12 and relative tolerance 1e−8. Explain any difference before accepting it.

Then time at least three cold complete requests per backend on B06, a passing compact design and an aerodynamically bounded design. Include CPU and GPU startup, matrix packing and transfers, concurrent worker contention, peak RAM and VRAM, cleanup and result publication. Compare against optimized CPU at the same host budget. Publish all results and separate time to first decisive failure, time to screen the grid and time to complete verification. A timeout or a skipped case does not count as acceleration.
