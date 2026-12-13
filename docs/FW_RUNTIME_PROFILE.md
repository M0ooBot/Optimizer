# FW-3 evaluation runtime

Issue #21 follows the full FW-3 candidate cycle, including 30 W7 trial
shapes and a complete C5 evaluation. [C5 workflow, parity and measured cycle time](FW_C5_EVALUATION.md)

The earlier evaluation-only target was **30 seconds for a complete `evaluate_candidate` MCP round trip**. The client starts its timer after MCP initialization and stops when the completed tool response arrives. The server snapshots input bytes, evaluates the required cases and diagnostics, and publishes the full run before returning. The [benchmark client](../tools/benchmark_mvp.py) records every trial and can require both the normal flight matrix and a bounded CG scan. See [the runtime fixtures](FW_RUNTIME_FIXTURES.md) for the original and controlled inputs.

**Status, 2026-12-12.** The ~60 s figure in this report is for the **compact test wing**, which has 6 wing cross-sections. It is not the time of a real candidate. The real candidate A (`fw3l1-a-light`, 100 wing and 24 fin cross-sections) took **2,441 s** with 3 workers at most, although it had no cruise speed and no CG scan. A candidate with both does more work. The lifting-line pitch cross-check, about 70% of A's solver time, is now optional and skipped for light exports. A is estimated at about 10 minutes without it, which has not been measured end to end. See [Real candidate A and the optional cross-check](#real-candidate-a-and-the-optional-cross-check).

The designer parked the 30-second goal on 2026-12-11, after the persistent AVL session round. The final compact all-compute round trips are **60.03–60.37 s** at `41d6f9f9`, with the complete case matrix, stock AVL and the public AeroSandbox API. See [Persistent stock AVL session](#persistent-stock-avl-session).

This report preserves historical measurements by source commit and solver digest. Trials linked to the experimental solver integration and private OpenBLAS build are development history. The OpenBLAS archived-A trial was stopped before it returned and has no wall-time or physics result. The adopted service path uses installed stock solver executables and the public AeroSandbox API.

## C5 stock and OpenBLAS AVL comparison

C5's saved nominal launch trim reports 4,752 vortices in 396 strips with 12 chordwise panels. The earlier A lattice had 3,216 vortices, so C5 has 2.18 times as many vortex pairs and 3.23 times the cubic factorization work. C5's evaluation recorded 213 AVL calls and 171 completed states that reused a session. The 165 AVL calls and 3,584 task-seconds labelled only by launch speed include W5 and W10. The W10 batch spanned 1,874 s and the W5 batch spanned 497 s, including scheduling and overlapping worker time. Session reuse avoids rebuilding and factoring the AIC when the lattice and Mach are unchanged. Each new state still solves the unit-flow and control circulation right-hand sides and recomputes the induced velocity sums and forces.

The probe used the fine finned lattice from the C5 light export frozen in `evaluation-a98640351aea43c1a0bcac408357a177`. On the WSL2 Intel Core Ultra 9 285 host, the pre-change evaluator at `f08c72a1` ran seven states first with installed stock AVL 3.52 and then with the upstream OpenBLAS build compiled at `-O3`. A fresh Python AVL session for each executable held the same lattice and CG throughout the sequence. The probe pinned Python and its child to logical CPU 2 and set `OPENBLAS_NUM_THREADS`, `GOTO_NUM_THREADS` and `OMP_NUM_THREADS` to one. Other machine workloads varied across the sequence. Each time includes the normal production lattice preparation, execution, parsing and validation for that state.

| C5 warm-day launch state | Stock AVL (s) | OpenBLAS AVL (s) |
|---|---:|---:|
| First prescribed alpha and pitch, including lattice factorization | 31.46 | 23.86 |
| Prescribed alpha and pitch from the W10 climb bound | 17.69 | 19.72 |
| W10 climb-bound alpha +0.1° | 17.56 | 19.27 |
| W10 climb-bound pitch +0.1° | 17.41 | 21.80 |
| Native trim to launch CL and zero Cm | 28.61 | 33.53 |
| Matched lift, positive helix and negative roll command | 32.13 | 25.03 |
| Matched lift, negative helix and positive roll command | 22.14 | 26.43 |
| Seven states | 167.02 | 169.65 |

Every parsed output field was numerically equal across builds for these states. The first state took 7.60 s less with OpenBLAS. The three following W10 states averaged 17.56 s in stock and 20.26 s with OpenBLAS on this sequence. The seven-state probe showed little overall difference. These timings cover the AVL driver alone. [AVL source, executable and library SHA-256 values](FW_AVL_OPENBLAS.md)

To repeat, load the frozen `inputs/designs/flying-wing-1/geometry/fw3l1-c5-light` with `read_candidate` and instantiate `FlyingWingAVL(candidate, executable)` separately for each executable. At Mach zero and the saved warm-day atmosphere, use the nominal pack-forward launch speed and CG, about 9.62808 m/s and (0.1889932272, 0, 0.0018228760) m. Run all seven `FlyingWingAVL.run` states in order in one `avl_session_scope()`, timing each with `perf_counter`. Start with (`alpha=5`, `pitch=-3`). Read the exact alpha and deflection for the next state from `requirements.W10.screens.climb_rate.climb` in the saved result, and add each 0.1° perturbation to that state independently. Use the nominal warm pack-forward power-off launch `aircraft_cl` as `cl` in the last three states, with `cm=0` for native trim. For the last two, prescribe the nominal power-off launch pitch, set `helix` to +0.07 and −0.07 and set `roll` to −6° and +6° respectively. Compare every parsed scalar and vector.

For consecutive states that prescribe the same pitch and roll, the driver now retains those two control values. AVL sets the other prescribed operating variables directly before it iterates, so the existing controls save a Newton update from zero. Solved lift or moment constraints still start from zero. On stock AVL the C5 W10 alpha perturbation took 18.00 and 19.17 s with the usual reset and 12.30 and 12.83 s when retaining the two controls, in the same warm session. AVL's raw stability files and all parsed coefficients and forces were identical. This comparison measures the saving on eligible states. The number of eligible states depends on the case and trim sequence.

On the benchmark host the stock executable is resolved through `~/.local/bin/avl`. The OpenBLAS executable can be selected for a single full evaluation by putting `$HOME/opt/avl-3.52-openblas-o3/elf-bin` first on that command's `PATH`, with `$HOME/opt/avl-3.52-openblas-o3/lib` first on its `LD_LIBRARY_PATH`. The evaluator then records the ELF's SHA-256. The stock executable stays the default.

Reproduce the selected light export, verdict table and Plane UI import with the saved C5 inputs. [C5 handoff replay](FW_C5_HANDOFF.md)

## Real candidate A and the optional cross-check

`evaluation-e89de4121330455292a1b99add2c9636` evaluated the light export `fw3l1-a-light` on 2026-12-12 with a custom limit of 12 CPUs. Its wall time was 2,441 s. The candidate declares no cruise or fast speed, so only the four launch trims resolved, and there was no cruise evidence and no CG scan.

| Solver stage on A | Task-seconds | Share |
|---|---:|---:|
| Cross-check, finned wing at 16 strips | 2,631 | 52% |
| Cross-check, finned wing at 8 strips | 912 | 18% |
| Cross-check, bare wing at 8 strips | 60 | 1% |
| AVL | 597 | 12% |
| W7 polars and section loads | 522 | 10% |
| Other lifting line (drag in trims and climb screens) | 317 | 6% |

The first three rows are the cross-check. For a wing with tip fins, AVL alone has pitch authority and no check reads them. The designer made them optional on 2026-12-12 ([ruling](../designs/flying-wing-1/DESIGN_RECORD.md#lifting-line-pitch-cross-check-optional-2026-12-12), [setting](MVP_USAGE.md#lifting-line-pitch-cross-check)). The solver grid is unchanged.

**Memory.** Every task of a batch reserves the same memory. Before this change all batches except W7 and the CG pairs reserved for the cross-check's finest finned mesh, whether or not they solved it. On A that was 5.06 GB a task, so after W7 only two tasks fitted A's 12.30 GB budget at once. Each batch now reserves for its own meshes, plus the AVL process that a trimming task holds beside its worker. These are the peaks of single tasks on A's geometry, sampled every 10 ms over the spawned worker and its AVL:

| Task on A | Measured peak (MiB) | Reserved before (MiB) | Reserved now (MiB) | Margin | Fit at once in 12.30 GB, before → now |
|---|---:|---:|---:|---:|---:|
| Nominal trim pair | 1,556 (worker 944, AVL 611) | 4,826 | 1,945 | 25% | 2 → 6 |
| Hand-launch climb screen | 1,557 (worker 945, AVL 611) | 4,826 | 1,945 | 25% | 2 → 6 |
| Full-throttle trim | 773 (worker 161, AVL 611) | 4,826 | 1,945 | 152% | 2 → 6 |
| W5 roll setting | 772 (worker 161, AVL 611) | 4,826 | 1,945 | 152% | 2 → 6 |
| CG station pair | 1,555 (worker 944, AVL 611) | **1,329** | 1,945 | 25% | 8 → 6 |
| Cruise evidence | 3,017 | 4,826 | 3,397 | 13% | 2 → 3 |
| W7 stall | 3,020 | 3,397 | 3,397 | 12% | 3 → 3 |
| Cross-check, finned wing at 16 strips | 4,452 | 4,826 | 4,826 | 8% | 2 → 2 |

The CG pairs' old reservation left out the AVL process, which is small on the compact wing (about 70 MiB) but 611 MiB on A, so it was below the measured peak. Correcting it lets fewer CG pairs run at once when memory is the limit. W7 and the cruise evidence still solve the bare wing at 16 strips, 3,168 panels on A, and hold about 3 GiB each, so three at a time is their real limit in this budget. The cross-check's own batch keeps the finned 16-strip reservation, so a full export's run is still limited by it.

**Idle workers.** The budget counts 256 MiB for each idle worker. After a CG station pair on A a worker kept 713 MiB, because glibc holds freed solver arrays for reuse. Each worker now returns freed memory after every task, which leaves 160–187 MiB, and 216 MiB after the finned cross-check mesh. The pair's result is byte-identical with and without this. Windows and macOS have no such call and are unchanged.

**AVL time per state on A.** A session state may take 45 s and a fresh run 60 s. The session limit was 20 s when this table was measured. The first state of a session takes longest, because AVL loads the lattice and factors its matrix. The table runs launch station pairs on A, one per worker. The larger lattices are A's geometry with more AVL strips, set in the probe only.

| Vortices | AVL processes at once | Slowest first state (s) | Slowest later state (s) | States over 20 s |
|---:|---:|---:|---:|---:|
| 3,216 (A) | 1 | 14.1–15.2 | 8.6 | 0 |
| 3,216 (A) | 6 | 12.2 | 6.6 | 0 of 56, in two runs |
| 3,216 (A), W5 roll states | 6 | 12.8 | 9.0 | 0 of 32 |
| 3,576 | 1 | 19.5 | 10.7 | 0 |
| 3,576 | 4 | 16.6 | 8.7 | 0 |
| 3,888 | 4 | **over 20** | 10.6 | 4 of 16 |

Running six at once does not slow AVL measurably. The lattice size does: the time grows with about its cube, and a first state passes 20 s somewhere between 3,576 and 3,888 vortices on this device. A busier device gets there sooner. The session limit therefore went from 20 to 45 s on 2026-12-12. The 60 s limit of a fresh run is unchanged.

A state past the session limit runs again in a fresh AVL process, which took 20.6–21.7 s at 3,888 vortices. The next state starts a new session, which can hit the limit again. A fresh run that also passes 60 s fails the whole evaluation, which saves nothing. A state can therefore take about 110 s before that: 45 s in the session, up to 5 s to close it and 60 s in the fresh run. No task, batch or evaluation in the Optimizer has a shorter deadline around it. An MCP client's own call limit still applies to the whole evaluation.

**Estimate for A without the cross-check: about 10 minutes, not measured end to end.** It adds the recorded W7 batch (175 s), the recorded nominal trims (55 s) and one climb screen, which took 372 s alone. The two climb screens follow the trims, fit side by side with the full-throttle trims and then form the longest chain. That would save about 30 of A's 41 minutes. It does not cover a candidate with a cruise speed, whose CG scan adds AVL work that this change does not reduce.

**Parity on the compact wing.** Four MCP calls at `98ab5937`, limited to four CPUs beside another evaluation, ran the compact wing as a full export and as a synthetic light export, each with and without the cross-check. Outside `runtime`, `run_id` and `created_at`, the results of each pair are exactly equal apart from `pitch_cross_check`, `tracked.pitch_authority.lifting_line` and the trims' `ll_full` and `ll_main` reports. This includes every verdict and margin, the W4 command, W5, the recommended CG, P1 and the library checks.

| Compact wing, four CPUs | Cross-check | Round trip (s) | Lifting-line calls | AVL calls |
|---|---|---:|---:|---:|
| Light, `auto` | Not run | 289.62 | 726 | 2,960 |
| Light, `on` | Run | 359.81 | 1,347 | 2,960 |
| Full, `auto` | Run | 279.59 | 1,158 | 2,191 |
| Full, `off` | Not run | 214.57 | 543 | 2,191 |

At `c678687f` the full export was also run against `origin/main` (`87123c26`) with 12 CPUs. It took 92.78 s against 92.43 s, and 69.97 s with the cross-check off. The records of the first two are exactly equal apart from the model digests, the source commit and the new setting and outcome text.

The two exports carry different spar mass estimates, so their CG scans differ in length.

## Solve device and controls

Benchmarks ran in WSL2 (kernel 6.18.33.2) on an Intel Core Ultra 9 285 with 24 logical CPUs available to the process and 23 GiB of guest RAM. Python was 3.12.14, with AeroSandbox 4.2.10, NeuralFoil 0.3.3, NumPy 2.4.6, SciPy 1.18.0, CadQuery 2.8.0, MCP 1.30.0 and AVL 3.52. The resolved AVL binary was `~/fw0-avl-build/AVL3.52rel09032025/bin/avl`, SHA-256 `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a`. The source and frozen inputs were on the guest filesystem. Windows and Plane-Slicer were active on the same device, including an independent eight-worker workload. Wall times include resource contention on this device.

Each evaluation starts with fresh solver state. Geometry and exact solver results can be shared only within one evaluation. Repeated client trials can benefit from the operating-system page cache and libraries already loaded by the service. The baseline source is `4c2f56f5913324aa7d90405b7b4257ac687b6ee0`. The first optimized archive uses `6a7792bf`. The archived candidate has the 12 and 18 m/s study speeds. Its manifest, section file, workbook, intent and catalog hashes are `ad755106e9f09c13b58b296f51993fa046174b3ca7301c82236b05ca42e11caa`, `7d7ec54ec6207945d97b6a1c07bc4e0583eb804e2691eb60f9ad6c3988b75629`, `fb1f8ce07fef98f71497c892cb844f6507131e0829bfe563f9d0fab30e2bb7d2`, `1521d0759f02dbe5d7bed4785800226100541966b0d469f74f22729146aa79ad` and `28dbd225a8d97f9b605de5e93224285e1a9fabf893e410bac32e3cdf44fb87a6` respectively.

Compute mode **all** uses the process CPU limit as a ceiling. Mode **custom** accepts a positive limit. Loaded BLAS pools and native solver children use one native thread per active task. Since `2389a140` the case work of an evaluation runs in one pool of spawned workers. Since `179cdce0` every solver batch, including the CG pairs of a wing without fins, goes through that pool, and no stage threads remain. A task starts when a CPU slot is free and its memory reservation fits beside the running tasks and idle workers, within the Windows process-pool limit. Critical batches start before background batches, whose evidence no other check reads. The run records the settings, peak active workers, native thread limits and CPU backend. The current stages use no hardware accelerator.

The native Windows scheduler smoke used CPython 3.12.14 and the locked runtime libraries. Custom limit 2 ran four jobs across exactly two spawned worker processes with `OMP_NUM_THREADS=1` in every child. Effective and peak concurrency both recorded two. The hardware inventory reported an NVIDIA RTX 5070. The aerodynamic timings in this report were measured in WSL2, except the [native Windows evaluation](#native-windows-evaluation).

Stage counters distinguish inclusive task time from exclusive work. Independent tasks can overlap. The batch's inclusive time includes its dispatch, waits and shutdown. Its exclusive time removes the union of measured worker spans. Use the client timer for elapsed time including the atomic result publication and response.

## Stock solver verification

The stock-solver service uses the installed AVL 3.52 binary and AeroSandbox 4.2.10 through its public API. The fin junction offset is supplied through geometry inputs. Twenty-four independent finned coefficient cases reproduced the archived CL, CD and Cm exactly with stock AeroSandbox.

W7 now groups identical section airfoil coordinates, controls and hinge fractions and sends the corresponding alpha, Reynolds and Mach vectors through the public `Airfoil.get_aero_from_neuralfoil` call. The production search and per-section report fields stay in the caller. On one CPU, the measured warm expected-mass W7 case took 3.423 s after grouping, from 5.026 s for the compact fixture. The archived A case took 33.954 s, from 38.531 s. All section records and stall results matched the ungrouped public calls within a 1e−12 absolute and relative tolerance. These measurements cover one W7 case per fixture.

### Public-API reference before the W7 grouping

One complete compact call at `d7b299af` took **498.982 s**. It used stock AVL and stock AeroSandbox. The coordinator's single-core coefficient check overlapped the start of this trial. The strict compact audit passed with 16 nominal trims, 48 mesh reports including eight unresolved launch balance reports, all six W7 jobs, and eight verified stations within a bounded CG result. The remaining table covers elapsed stages and parallel task sums from this run.

| Compact reference stage | Seconds | Work |
|---|---:|---:|
| W7 batch elapsed | 6.436 | Six calls |
| Nominal lifting-line comparisons elapsed | 33.471 | 48 mesh reports |
| CG scan elapsed | 370.223 | Eight verified stations |
| AVL task sum | 1,064.600 | 2,192 states |
| Lifting-line task sum | 1,071.492 | 1,164 states |

The run allowed 24 CPUs and observed 18 peak workers. [Stock runtime reference data](../tools/data/fw_runtime_stock_reference_d7b299af.json)

### Final stock-solver compact trials

The `c7136fba` public-API evaluator made three all-compute calls on the frozen compact fixture. The frozen MCP QA replay ran at low priority with four-CPU affinity during this set. The measured round trips were **488.760, 494.793 and 493.025 s**. The median was 493.025 s, and the fastest result remained 458.760 s above the target.

| Compact run | Round trip (s) | W7 batch (s) | Nominal LL (s) | CG scan (s) | AVL task sum (s) | LL task sum (s) |
|---|---:|---:|---:|---:|---:|---:|
| `evaluation-71a6743284734e0092c51b160caca7ea` | 488.760 | 5.005 | 33.657 | 360.695 | 1,070.191 | 1,048.267 |
| `evaluation-e2adb1f8919f4bd4a069c1c4e2aace3b` | 494.793 | 4.911 | 34.601 | 366.567 | 1,068.604 | 1,044.077 |
| `evaluation-a896df146a654cf789ce8455d942cb4f` | 493.025 | 4.616 | 31.767 | 367.849 | 1,078.532 | 1,013.812 |

Each trial made 2,192 AVL and 1,164 lifting-line calls, with 18 peak workers. All six W7 jobs and 16 nominal trims returned. Both finned meshes and the bare-wing diagnostic were reported for every trim. Eight launch mesh reports recorded an unresolved full-aircraft balance, and 40 other mesh reports were valid. All eight CG stations verified, including the rounded recommended range of 132.7–134.3 mm. The strict audit found zero differences between the final runs. Comparison against the public pre-grouping reference reported only the two expected model-digest fields. This fixture leaves the missing CAD-bound checks open. [Final compact stock trial data](../tools/data/fw_runtime_stock_compact_c7136fba.json)

The lowest measured nominal lifting-line batch took 31.767 s on its own. For the fastest complete trial, W7 and nominal lifting-line consumed 38.662 s between them on the measured schedule. The same trial spent an average of 0.488 s per AVL state, which would take 44.59 s over 24 slots at perfect occupancy. A budget of 30 s with 24 slots would allow at most 0.328 s per AVL state if all other costs were zero. Keeping the measured 5.005 s W7 batch further reduces that allowance to 0.274 s, even with instant lifting-line and other work. These estimates hold the observed work counts and per-state timing assumptions fixed.

### Shared CG pair pool

At `c7136fba` each coarse CG layer ran its stations as separate thread tasks, and each station then solved its 18 OFF→ON pairs in order. The compact scan's first layer has three stations and its second has two, so those layers kept two or three AVL processes busy on 24 allowed CPUs. `7fffe8a6` plans the pairs of every pending station in a coarse layer and sends them to one thread batch under the existing per-worker memory reservation. Station checks are still assembled in station order, and the first unresolved station ends the layer with the same reason. Isolated stations, endpoint bisection and the rounded confirmations keep the per-station pair batch. Evaluations without AVL pitch authority keep the per-station schedule.

Three all-compute calls on the frozen compact fixture returned in **320.355, 317.140 and 318.343 s**. A single same-source `c7136fba` control on the same device state took 499.478 s. Only one evaluation ran at a time, and no other benchmark or replay was active.

| Compact run | Source | Round trip (s) | CG scan (s) | Coarse layers (s) | Rounded confirmations (s) | Peak workers | AVL task sum (s) | LL task sum (s) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `evaluation-3b02a6ebe727460ca5196786f5b4829d` | `7fffe8a6` | 320.355 | 195.541 | 119.667 | 75.870 | 24 | 1,108.658 | 2,070.944 |
| `evaluation-b6c9ecc64f5346e3bdca930734d62651` | `7fffe8a6` | 317.140 | 192.360 | 117.579 | 74.777 | 24 | 1,102.070 | 1,985.635 |
| `evaluation-483779c7374046dcb660068e53ea1321` | `7fffe8a6` | 318.343 | 193.456 | 117.625 | 75.826 | 24 | 1,107.846 | 2,003.713 |
| `evaluation-3d8ad2f0b93e45f58995b37e7d78e067` | `c7136fba` control | 499.478 | 374.813 | 299.628 | 75.182 | 18 | 1,073.888 | 971.911 |

Each trial made 2,192 AVL and 1,164 lifting-line calls. Compared with the `c7136fba` compact reference, the strict audit reported only the two expected model-digest fields for all three records. The three new records matched each other with zero differences, and the control matched the reference with zero differences. All 16 trims, 48 mesh reports and six W7 jobs returned, and all eight CG stations verified the 132.7–134.3 mm range.

A sampler counted live AVL processes every 0.25 s. Over the CG scan, the mean rose from 2.58 in the control to 4.82–4.92. The share of time with two or fewer AVL processes fell from 56.2% to 34.0–35.5%, and idle AVL slots fell from 89.2% to 79.5–79.9%. The two coarse layers fell from 299.628 s to 117.579–119.667 s. The confirmations stayed at about 75 s. The fastest trial saved 182.34 s against the same-day control and 171.62 s against the fastest reference trial. It finished **287.14 s above the target**. The shared pool is kept. [Shared CG pool data](../tools/data/fw_runtime_compact_7fffe8a6_shared_cg_pool.json)

The lifting-line task sum doubled with an unchanged call count. The 446 LL drag calls inside CG powered trims took 1,678.1 task-seconds, or 3.762 s per call, compared with 1.486 s in the control. The same bare-wing call took 0.204 s on one thread in isolation. These pair tasks run as threads in the service process. In the control, the service process never exceeded 1.16 cores while AVL children ran beside it. An isolated probe of that call reached 3.76–3.95 calls/s with 3, 6, 12 or 18 threads, at 1.08–1.12 cores. Six and 18 spawned processes reached 31.42 and 64.92 calls/s. At that per-call cost, about 91 s of the 192.360 s scan is LL work that runs one call at a time, whatever the number of thread workers. In each coarse layer the longest launch pair took 20.2–20.6 s in the control and 30.5–30.9 s in the fastest shared-batch trial.

| Fastest shared-pool trial | Elapsed (s) | Measured schedule |
|---|---:|---|
| W7 batch | 4.400 | Six spawned stall calculations |
| Warm and cold flight days | 56.636 | Days in sequence; one AVL process and one busy core for most of the span |
| W4 command and launch W5 rows | 33.0 | 64 AVL calls in sequence on the evaluation thread |
| Nominal lifting-line comparisons | 30.506 | 16 spawned cases; the longest launch case made 69 LL calls in 29.4 s |
| CG coarse layers | 117.579 | Five thread batches of up to 24 pairs, each waiting for its slowest launch pair |
| CG rounded confirmations | 74.777 | Three stations in sequence, 18 pairs each |

The CG scan remains the largest stage at 60.7% of the round trip. Its pair tasks are limited by single-interpreter LL work and by batch barriers. The 124.8 s before the scan runs unchanged code. In the control's CPU trace, that span kept about one core busy for roughly 80 s.

### Spawned CG pair workers

The `7fffe8a6` CG pairs ran as threads in the service process. Each powered trim calls the bare-wing lifting line for drag, and that call is mostly interpreter work. In the shared-pool trials the 446 CG drag calls averaged 3.76 s against 0.204 s alone. `65083b1c` sends the independent OFF→ON pairs of coarse layers, isolated stations and the rounded reporting stations to spawned processes through the existing memory-aware process batch. Each worker receives the station trim state and the two day models once per batch. Launch pairs start first. Results return in job order and are assembled in station order with the same reasons. The three reporting stations share one batch once the grid has a connected range. They are still checked forward, aft, then balance. A blocked forward station therefore ends the check before the aft station is read, although its pairs were already solved. One CPU and nested case workers keep the in-order solve. A failing process task now stops new submissions, and the batch raises the earliest failure in input order. `465a0eaa` also caps OpenMP in each thread case worker, because the evaluation scope's limit applied only to the evaluation thread.

Three all-compute calls on the frozen compact fixture returned in **188.08, 189.02 and 188.10 s**. A same-source `7fffe8a6` control on the same device state took 321.76 s. Only one evaluation ran at a time, and no other benchmark or test suite was active.

| Compact run | Source | Round trip (s) | CG scan (s) | Peak workers | AVL task sum (s) | LL task sum (s) |
|---|---|---:|---:|---:|---:|---:|
| `evaluation-58235e390c0440beb2672a8363409c3e` | `465a0eaa` | 188.078 | 61.303 | 24 | 1,069.14 | 442.13 |
| `evaluation-ef0b2cd2458444cf820b9ee87e906abf` | `465a0eaa` | 189.015 | 61.464 | 24 | 1,068.81 | 444.42 |
| `evaluation-241a42b7a3fc4d2490dd6e21d239b861` | `465a0eaa` | 188.098 | 61.220 | 24 | 1,070.56 | 443.28 |
| `evaluation-7d8425a4e78e470280e6a5a189f006d1` | `465a0eaa`, custom six CPUs | 320.663 | 181.383 | 6 | 1,061.94 | 367.94 |
| `evaluation-ceb9573a625f424d8e84611959608fe4` | `7fffe8a6` control | 321.759 | 195.550 | 24 | 1,118.76 | 2,024.28 |

Each trial made 2,192 AVL and 1,164 lifting-line calls. Compared with the `c7136fba` compact reference, the strict audit reported only the two model-digest fields for all four `465a0eaa` records. The four records matched each other with zero differences, and the control matched the earlier `7fffe8a6` record with zero differences. All 16 trims, 48 mesh reports and six W7 jobs returned, and all eight CG stations verified the 132.7–134.3 mm range.

The 446 CG drag calls took 130.8 task-seconds, or 0.293 s per call, compared with 3.84 s in the control. Over the CG scan the mean count of live AVL processes rose from 4.90 to 15.82–15.92. Idle AVL slots fell from 79.6% to 33.7–34.1%. The scan now runs three process batches: the two coarse layers and the reporting stations. Each lasts about as long as its slowest launch pair, which took 18.2–19.4 s in the fastest trial. The five process batches of a trial, including W7 and the nominal LL comparisons, spent 6.28 s in total with no task running while workers started and the last tasks finished.

The six-CPU call never exceeded six live AVL processes or six workers. Its CG scan took 181.38 s. On the native Windows scheduler the batch uses the same spawn start method and 61-worker cap as the W7 and nominal LL batches. The workers rebuild the AVL file lock, lattice files and measured-state AeroSandbox atmosphere after unpickling. Shared worker state travels with each task, so starting a worker does not wait for the previous worker's imports. These points were checked in code only. The Windows path was not run.

| Process | Peak memory |
|---|---:|
| Spawned case worker, high-water RSS | 198 MiB |
| AVL child | 70 MiB |
| Service process | 264 MiB |
| Whole benchmark process tree | 6,041 MiB |
| Lowest available system memory | 18,203 MiB |

The batch reserves 672,931,840 bytes per worker, about 2.4 times the measured worker and AVL child together. The fastest trial saved 133.68 s against the same-day control. It finished **158.08 s above the target**. The spawned pair workers are kept. [Spawned CG pair data](../tools/data/fw_runtime_compact_465a0eaa_process_cg_pairs.json)

| Fastest spawned-pair trial | Elapsed (s) | Measured schedule |
|---|---:|---|
| W7 batch | 4.41 | Six spawned stall calculations |
| Warm and cold flight days | 57.77 | Days in sequence. Each runs a 5.6 s thread batch, then 27–38 AVL and 34–45 LL calls on the evaluation thread |
| W4 command and launch W5 rows | 33.29 | 64 AVL calls in sequence on the evaluation thread |
| Nominal lifting-line comparisons | 30.94 | 16 spawned cases; the longest launch case made 69 LL calls in 29.81 s |
| CG scan | 61.30 | Three process batches, each waiting for its slowest launch pair |

The CG scan is now 32.6% of the round trip. The 126.4 s of study time before it runs unchanged code. Apart from the W7 and nominal LL process batches and two 5.6 s thread batches, that span runs on the evaluation thread. The 1,069.14 AVL task-seconds averaged 0.488 s per state. Spread perfectly across 24 slots they would take 44.55 s, and with the lifting-line task time 63.0 s. A 30-second call at perfect packing has 720 slot-seconds. With lifting-line and W7 work unchanged, that leaves 257 s for AVL: 0.117 s per state for all 2,192 states, or at most 527 states at the measured cost. The longest dependent chains are already near the target on their own: a launch pair takes 18–19 s, the four W5 launch rows 33.29 s in sequence and the longest nominal LL case 29.81 s. Reaching 30 s requires cheaper AVL states and shorter dependent chains, in addition to running the independent flight days, W5 rows and LL comparisons concurrently.

### Overlapped pre-scan work

At `465a0eaa` the 126 s before the CG scan ran in sequence: the W7 batch, each flight day's trim batch followed by its cruise evidence and hand-launch screen on the evaluation thread, the W4 command and the four W5 launch rows with 64 AVL calls in order, then the nominal LL batch. The measured data dependencies are narrower.

| Work | Needs | Read by |
|---|---|---|
| W7 first-section stall, 6 tasks | Masses and atmospheres | Launch speeds, stall speeds, W7 rows, cruise lift margin, CG station validity |
| Nominal OFF→ON trim pair, 8 tasks | W7 launch or stall speed. Powered trim starts from the OFF trim | W2 and W3 rows, W4, W5, LL diagnostics, cruise evidence, CG trim contexts |
| Full-throttle trim, 8 tasks | W7 speed and power | Throttle row only, used once the OFF trim succeeds |
| Hand-launch screen, 2 tasks | W7 launch speed, forward mass and power | Its own row only |
| Cruise evidence, 4 tasks | The cruise OFF and powered trims | W6, W11, W12, I24 and LL roll rows only |
| Nominal LL diagnostics, 16 cases × 3 meshes | Each case's trim | The report only. Under AVL authority no check, W4, W5 or CG reads them. Optional since 2026-12-12 |
| W4 command | All 16 nominal trims | W4 rows, W5 and CG launch limits |
| W5 rows, 4 cases × 6 settings | W4 and the launch trims. Settings are independent | The CG gate |
| CG scan | W4, W7 speeds, trim contexts and resolved W2, W3 and W5 rows | Recommended CG. Coarse layers, boundaries and reported stations depend on earlier layers |

The critical chain is therefore W7, the nominal trim pairs, W5 and the CG scan. `2389a140` runs the pairs of both days in one process batch. Full-throttle trims and the hand-launch screens start beside them. Cruise evidence and the LL diagnostics, now one task per mesh, start when the trims return and run on background priority beside W5 and the CG scan. W5 solves the 24 roll settings in one batch. Each row reads its settings in order and stops where the in-order solve stops. Rows and tracked evidence are added in the original case order, so the record and the first reported error are unchanged. All of it runs in one spawned worker pool per evaluation, so later batches reuse the workers' imports. One CPU and nested case workers run the same work in place and in order. `924176e2` also reports a process batch failure in job order when launch pairs start first, keeps a failed case worker's timings with a failed label, and counts a CG station read as reuse only after its first read. The compact count fell from 9 to 1, the balance station's second read, as on one CPU.

Three all-compute calls on the frozen compact fixture returned in **83.64, 83.52 and 84.20 s**. A same-day `465a0eaa` control took 189.77 s. Only one evaluation ran at a time.

| Compact run | Source | Round trip (s) | CG scan (s) | Peak workers | AVL task sum (s) | LL task sum (s) |
|---|---|---:|---:|---:|---:|---:|
| `evaluation-2b4faf8e3ccc425cb6e500f44f4f6111` | `2389a140` | 83.64 | 71.90 | 24 | 1,125.1 | 527.3 |
| `evaluation-1518aa134027400f82b69969942bd19b` | `2389a140` | 83.52 | 72.00 | 24 | 1,122.5 | 526.0 |
| `evaluation-f794b79178b84d629989283668eee404` | `2389a140` | 84.20 | 72.27 | 24 | 1,128.1 | 529.2 |
| `evaluation-59dce2c198d244ce866cfe264bb75351` | `2389a140`, custom six CPUs | 243.20 | 206.92 | 6 | 1,062.8 | 354.8 |
| `evaluation-bf4124ff4678447b84fa16defbd7c7df` | `465a0eaa` control | 189.77 | 61.63 | 24 | — | — |

Each `2389a140` trial made 2,194 AVL and 1,164 lifting-line calls. The two extra AVL calls are the hand-launch climb trims' first states, which the full-throttle trims solved first in the same process at `465a0eaa`. Compared with the `c7136fba` compact reference and with the `465a0eaa` records, the strict audit reported only the two model-digest fields for all four `2389a140` records. The four records matched each other with zero differences, and the control matched the earlier `465a0eaa` record with zero differences. All 16 trims, 48 mesh reports and six W7 jobs returned, and all eight CG stations verified the 132.7–134.3 mm range.

| Fastest overlapped trial | Elapsed (s) | Measured schedule |
|---|---:|---|
| W7 batch | 4.25 | Six spawned stall calculations |
| Nominal trim pairs | 3.23 | Eight OFF→ON pairs of both days in one batch |
| W5 launch rows | 3.24 | 24 roll settings in one batch |
| CG scan | 72.00 | Three process batches, sharing slots with the background work |
| Background: nominal LL diagnostics | 40.84 | 48 mesh tasks beside W5 and the CG scan |
| Background: hand-launch screens | 30.90 | Two climb trims beside everything from the trim pairs on |
| Background: full-throttle trims and cruise evidence | 2.12 and 1.66 | Beside the trim pairs and W5 |

The span before the CG scan fell from 128.0 s to 11.4–11.8 s. The CG scan grew from 61.6 s in the control to 72.0 s because the background diagnostics share its CPU slots. The six-CPU call took 243.20 s, against 320.66 s at `465a0eaa`, and kept six workers and six AVL processes. Its CG scan ran first, and the LL diagnostics finished 18 s after it. Each evaluation started 24 workers, against 87 in the control. The workers peaked at 195 MiB, AVL children at 70 MiB and the service at 232 MiB. The whole process tree peaked at 6,400 MiB, and available memory never fell below 17,990 MiB. The overlap saved 106.25 s against the same-day control and is kept. [Overlapped schedule data](../tools/data/fw_runtime_compact_2389a140_overlap.json)

**Boundary bisection.** The compact range ends are physical limits, so the benchmark never bisects a boundary. When an aerodynamic limit sets an end, each bisection step evaluates one isolated station as its own batch of 18 pairs, and up to four steps run in sequence per end. An in-process probe ran the compact study to its CG scan and then evaluated three off-grid stations in sequence. With a fresh process batch per station at `924176e2` each took 18.83–19.17 s. With the persistent pool at `2389a140`, after the background work had finished, each took 18.08–18.22 s. Each step waits for its slowest launch pair, so a fixture with two aerodynamic ends can add about 73 s per end.

**Remaining costs.** In the fastest trial the solver calls took 1,648.5 task-seconds. CG AVL states took 1,035.8 s over 2,013 calls at 0.515 s each. The nominal LL diagnostics took 363.1 s over 615 calls, the CG drag lifting line 133.1 s over 446 calls, the W5 rows and hand-launch climb trims 65.9 s of AVL and 20.4 s of LL, the nominal trims 26.2 s and cruise evidence 4.1 s. Spread perfectly over 24 slots after the W7 batch, which every later stage waits for, this work takes 4.25 + 68.69 = **72.9 s**. The measured 83.52 s is 10.6 s above that floor. On the critical chain each CG batch also waits for a launch pair of about 18 s: an OFF trim, six roll settings in order, the powered trim and six more settings. A 30-second call would leave 618 slot-seconds after W7. The lifting line alone uses 526 of them, so all 2,194 AVL states would have to cost 0.042 s each. At the current workload, cheaper AVL states cannot reach the target alone.

**Persistent stock AVL session, measured only.** On the compact lattice with the same AVL binary, 20 recorded states took 0.486–0.489 s each as fresh subprocesses. One session fed the same AeroSandbox keystrokes without the menu prefix. Its first state took 0.48–0.50 s, and later states averaged 0.296–0.303 s: 0.34–0.36 s for CL-matched roll states with helix, and 0.17–0.27 s for stationary and native trim states. Every raw field AVL printed matched the fresh result exactly, and `quit` closed the session in 3–7 ms. Loading a lattice with a moved moment reference inside the session took 0.47 s and kept the old reference: Cm, Cma, Cmq and CLq differed in proportion to the shift. A session therefore serves one lattice and CG, such as a CG pair task's trims and roll checks. If about 85% of states reused a session, AVL work would fall to about 750 task-seconds, the floor to about 57 s, and a CG launch-pair chain to about 11 s. Before adoption, the next step must verify every parsed field and the AeroSandbox derived forces for all production state kinds; reset of every run-case setting between states, including the toggling body-axis option and native trim constraints; the moment reference across CG changes; the output handshake and unique file names, since an existing output file adds an overwrite prompt; timeouts, crashes and a non-converged trim, each giving today's error message and a fresh session afterwards; and Windows stdin newlines, output-file locking, shutdown and cleanup of sessions in spawned workers. The strict audit over complete trials remains the acceptance test.

### Persistent stock AVL session

**Scheduling fixes first.** `179cdce0` submits every process batch from the evaluation thread and reads it later, so no stage threads remain. A batch pickles its shared state and tasks when it is submitted. A wing without AVL pitch authority now sends its CG station pairs to the same workers, so its stations no longer run AVL and the lifting line in threads of the service process beside background batches. Leaving an evaluation closes its runtime, so a late batch raises instead of starting an unclosed pool. Critical batches are submitted before the background work beside them: the nominal trims before the full-throttle trims, and the W5 settings before cruise evidence, LL diagnostics and the hand-launch screens. W5 settings and full-throttle trims a check never reads are labelled `case_outcome: unused`, or never run on one CPU, so the remaining call counts match the in-order study. An unexpected error is raised in the in-order case order. On the six-CPU call the nominal trims fell from 5.03 to 2.75 s and the W5 rows from 9.08 to 4.42 s. Two all-compute trials at `179cdce0` returned in 88.45 and 82.85 s against a same-day `2389a140` control of 80.83 s, and a later `179cdce0` control took 82.93 s. Call counts were unchanged, and the strict audit found only the two model-digest fields against the reference.

**Session.** `41d6f9f9` keeps one stock AVL process per case task for its lattice and moment reference. AVL reads the moment reference from the lattice when it loads it, so a different lattice or CG starts a new process. The session sends AeroSandbox's graphics, OPER and body-axis keystrokes once. Each state then replays the run-case settings and every operating constraint, clears the operating variables, executes, and writes its stability output under a new file name. A saved run-case file then marks the end of the state. AVL writes stability output only for a solution but saves run cases either way, so a marker without output means AVL found no solution, as an unconverged trim does, and a fresh subprocess then decides the state. The output goes through the same parsing and derived forces as AeroSandbox's `AVL.run`. `PLANEOPT_AVL_SESSIONS=0` restores a fresh subprocess per state, and the run record's `provenance.avl_execution` names the mode.

Three all-compute calls on the frozen compact fixture returned in **60.37, 60.09 and 60.03 s**. On the same device state the `179cdce0` control took 82.93 s, and the same commit with sessions switched off took 82.47 s. Only one evaluation ran at a time.

| Compact run | Source | Round trip (s) | CG scan (s) | Peak workers | AVL task sum (s) | LL task sum (s) |
|---|---|---:|---:|---:|---:|---:|
| `evaluation-ff61eb3f10a9495ca91dfc419d41fa9f` | `41d6f9f9` | 60.37 | 50.66 | 24 | 659.9 | 512.3 |
| `evaluation-cb201aeec18f44c6b903443fec9a3c1e` | `41d6f9f9` | 60.09 | 50.58 | 24 | 663.2 | 507.4 |
| `evaluation-ccc91c4ffc5141bc8dc14b8fb38532bf` | `41d6f9f9` | 60.03 | 50.65 | 24 | 663.2 | 509.7 |
| `evaluation-94ee697e3bbe4d6e9720d33237ad1bd5` | `41d6f9f9`, custom six CPUs | 176.98 | 143.72 | 6 | 670.5 | 352.5 |
| `evaluation-a5ab6b02d62f44b6bcc8bb4be9577e2f` | `41d6f9f9`, sessions off | 82.47 | 71.87 | 24 | 1,095.8 | 505.5 |
| `evaluation-261e5239fa274681ac164697f322bd69` | `179cdce0` control | 82.93 | 72.33 | 24 | 1,094.7 | 509.6 |

Each trial made 2,194 AVL and 1,164 lifting-line calls. Sessions served 2,008 of the AVL states, 91.5%, from 186 AVL processes per evaluation. The AVL task sum fell by 39%, to 0.30 s per state. Compared with the `c7136fba` reference and with the `2389a140` records, the strict audit reported only `comparison_conditions.model_digest` and `model_sha256` for every record. The session records, the six-CPU record and the sessions-off record of the same commit matched with zero differences. The switch changes only `provenance.avl_execution`, which the audit does not compare. All 16 trims, 48 mesh reports and six W7 jobs returned, and all eight CG stations verified the 132.7–134.3 mm range. The six-CPU call took 176.98 s, against 243.20 s at `2389a140`. Its background LL diagnostics took 169.50 s and finished after the CG scan.

| Process, session trials | Peak memory |
|---|---:|
| Spawned case worker, high-water RSS | 195 MiB |
| AVL session process | 70 MiB |
| Service process | 241 MiB |
| Whole benchmark process tree | 6,436 MiB, against 6,346 MiB in the control |
| Lowest available system memory | 17,873 MiB, against 18,078 MiB in the control |

The session saved 22.90 s against the same-day control and is kept. [Persistent session data](../tools/data/fw_runtime_compact_41d6f9f9_avl_session.json)

| Verification | Outcome |
|---|---|
| Parsed fields and derived forces | Every key and value identical to the fresh subprocess, including arrays, for stationary states, native CL/Cm trims and CL-matched roll states at both helix signs, in an order that changes speed, density and every constraint (`tests/test_mvp_fw_avl_session.py`). The lateral checks use stationary states. Complete trials pass the strict audit |
| State reset | Each state resends the run-case settings and every operating variable's constraint, then OPER `I` zeroes alpha, beta, the rates and the control deflections without a solve, as in a freshly loaded AVL. The body-axis toggle is sent once per process, and the session refuses to replay a changed AeroSandbox prefix |
| Moment reference | A session is keyed by the lattice text, which carries the CG, and raises for any other. Changing the CG starts a new process after the old one quits. Results at forward, aft and forward CG match fresh runs |
| Output handshake | Each state writes new file names, so AVL never asks to overwrite. An existing name raises |
| Timeouts, crashes, unconverged trims | A state the session cannot finish closes the session and runs in a fresh subprocess, so its result or message is identical to sessions-off. Since 2026-12-12 an AVL that also dies, can't start or times out in the fresh run fails the whole evaluation instead of leaving the check open, and only a run that AVL finishes without a solution gives a message. That covers AVL not starting, stopping or timing out, and a state AVL finishes without a solution, such as an unconverged trim. The end-of-state marker shows a missing solution at once, so such a state goes to one fresh subprocess without waiting for the session timeout, 20 s at the time: the unreachable lift target test takes about 2 s instead of 22 s. `d765a098` raised the missing-output message from the session instead of running the state fresh. Before each state cleared its operating variables, a session trim started from the previous state's solution and could fail where a fresh start converges: on the MH45 test wing at 12 m/s, a CL 2.76, Cm 0 trim converged fresh but not after a warm state at alpha 10°, pitch -5° or alpha -5°, pitch 5°, nor CL 2.70 and 2.75 after alpha -20°, pitch 20°. The session now solves them, as the iteration-start row shows. The session's input stays in step after an unsolved state: with the session held open, a valid state that follows matches a fresh run exactly. Tests cover a stand-in AVL that exits before its setup keystrokes and a silent one, each matching the sessions-off message and an unreachable lift target, with no AVL left running. One compact all-compute call at `d765a098` returned in 62.52 s with the same 2,008 session states, and the strict audit against the `41d6f9f9` session and sessions-off records reported only the model digests |
| Iteration start | AVL's EXEC (`aoper.f` 995–1410) runs its Newton loop from the current alpha, beta, body rates and control deflections. Before iterating it sets alpha, beta and the body rates that a constraint fixes directly (1050–1056); a directly constrained control deflection reaches its value in the first Newton step. After a solution they keep its values (1348–1355). A fresh process starts from VARINI's zeros (`avl.f` 909–926, called after the lattice loads, 97–100). Every other input to the first iteration is either rebuilt from these variables, as GAMSUM rebuilds the control circulations from them (`asetup.f` 373–444), or is a lattice matrix that depends only on the geometry, Mach number and moment reference. Since `eb8ab9e1`, each session state therefore sends OPER `I` before `X`. `I` zeroes the same variables and design changes as VARINI (`aoper.f` 331–345) and solves nothing, so every state starts exactly where a fresh process starts. Without `I`, a seeded probe of 459 random warm-start pairs whose target ran in the session the warm state left found one converged trim on another root: alpha −86.5° and an elevon command of 8,631° instead of the fresh −5.4° and 8.4°, at the same CL and Cm, so it passed the consistency check. It also found a CL-matched roll state whose CDff differed by 1e−7, and four trims the session could not solve although a fresh start did. With `I`, all 470 such pairs, 234 on the MH45 test wing and 236 on the compact lattice, matched the fresh outcome. Their targets were 134 stationary states, 224 CL/Cm trims, a third of them near or beyond the lift limit, and 112 CL-matched roll states. The session solved 450 targets, and every parsed field equalled the fresh result. The other 20 found no solution fresh either and gave the fresh error. The four reviewer trims now converge in the session. Over 300 states per run, a session state took 289–294 ms on the test wing and 292–300 ms on the compact lattice with `I`, against 287–293 ms and 283–298 ms without it, within run-to-run noise. Tests run those five trims in the session without a fresh run, and 20 seeded random pairs against fresh results. One compact all-compute call at `eb8ab9e1` returned in 60.01 s with the same 2,008 session states, and the strict audit against the `41d6f9f9` session and sessions-off records and the `d765a098` record reported only the model digests |
| Shutdown and worker exit | Sessions close when their case task ends. AVL quits at the end of its input, so a worker that exits takes its AVL with it (tested) |
| CPU accounting | One session per case task, so a worker has at most one AVL child, and it waits while the worker computes |
| Windows | The session uses AeroSandbox's text-mode pipe, so its line endings match the fresh run. Output is read only after AVL has closed it, and the directory is removed after AVL exits. Spawned workers close sessions in the task, and AVL exits at the end of its input. Native Windows runs at `e3bba2d4` matched sessions-off exactly, left no AVL processes or files, and a session whose AVL was killed between two states gave the fresh result: the next state's write failed in `_send`. No test kills AVL while a state waits for its output marker, where `poll()` notices the exit. See [Native Windows evaluation](#native-windows-evaluation) |

**Remaining costs.** In the fastest session trial the solver calls took 1,172.8 task-seconds: CG AVL states 611.1 s over 2,013 calls, the nominal LL diagnostics 351.5 s, the CG drag lifting line 129.3 s, the W5 rows and hand-launch climb trims 58.3 s, and the other nominal work 22.6 s. Spread perfectly over 24 slots after the 4.16 s W7 batch, this work takes **53.0 s**. The measured 60.03 s is 7.0 s above that floor.

### Aerodynamically limited CG ends

When W2, W3 or W5 sets an end of the recommended range, `cg_interval` bisects that end one isolated station at a time. The compact fixture never reaches that path, because its pack travel sets both ends. The [aerodynamic CG-end fixture](FW_RUNTIME_FIXTURES.md#aerodynamically-limited-cg-ends) widens the installed domain to 120.8–135.9 mm and keeps every other input. At `af82901d` every trial returned the bounded range 122.6–134.7 mm. W3 set the forward end in the warm power-off launch at the low level, at −4.67° nominal trim. W2 set the aft end in warm powered fast flight at the low level, at 7.00% MAC static margin. The scan verified 44 stations: 33 grid stations 0.471 mm apart, four bisection stations at each end and three rounded reporting stations. Only one evaluation ran at a time.

| Aerodynamic CG-end run | AVL execution | Round trip (s) | CG scan (s) | Eight bisection stations (s) | AVL task sum (s) | LL task sum (s) |
|---|---|---:|---:|---:|---:|---:|
| `evaluation-e392783a43c74191816730e51ea8ca43` | Sessions | 285.01 | 274.20 | 96.85 | 3,694.3 | 1,156.3 |
| `evaluation-70f5e85285464fdda7a9de3714d73b32` | Sessions | 284.05 | 273.58 | 97.11 | 3,650.9 | 1,186.9 |
| `evaluation-0c5f4a660edc468291df6cdf8d090891` | Sessions | 287.47 | 277.44 | 97.96 | 3,714.7 | 1,200.8 |
| `evaluation-e75c9bbae079416db5d9ff6ceb6a64e7` | Sessions off | 431.85 | 419.20 | 155.64 | 5,951.9 | 1,170.2 |

Each trial made 11,371 AVL and 3,263 lifting-line calls with 24 peak workers. Sessions served 10,537 AVL states, 92.7%. The bisection stations run in sequence. Each took 11.5–13.0 s with sessions and 18.8–20.1 s with them off, so the eight took 35–37% of the scan. The 33 grid stations in shared pair batches and the rounded stations in one batch took the remaining 176–179 s with sessions. Against the median session trial `e392783a`, switching sessions off added 146.8 s to the round trip, 58.8 s of it in the bisection (155.64 s against 96.85 s). The strict audit with `--require-aerodynamic-cg-ends` found zero differences among the three session trials and the sessions-off trial. The compared sections were also identical as sorted JSON. [Aerodynamic CG-end data](../tools/data/fw_runtime_compact_aero_cg_af82901d.json)

### Native Windows evaluation

The compact fixture also ran on native Windows 11 (build 26300) on the same Intel Core Ultra 9 285, with 24 logical CPUs and 31.7 GiB of host RAM, 12.2 GiB of it free before the runs. The checkout was a separate clone at `e3bba2d4`, with uv-managed CPython 3.12.14 and the locked environment from `uv.lock`: AeroSandbox 4.2.10, NeuralFoil 0.3.3, NumPy 2.4.6, SciPy 1.18.0, CadQuery 2.8.0 and MCP 1.30.0. AVL was MIT's AVL 3.52 Windows executable `avl352.exe`, SHA-256 `443520d255408491222a8df9060bd000f78da95a68845a2f6efdbc67e203f07a`. The benchmark client ran the stdio MCP server from WSL through a hidden console, and only one evaluation ran at a time on the device.

The first Windows call never returned. The MCP server reads requests from its stdin pipe, and every child that inherited that pipe blocked at start-up behind the server's pending read. `git` timed out while recording the source commit, and `subprocess.run` then waited forever for the pipes that the Git wrapper's own child still held. The git and `nvidia-smi` helpers now get a null stdin (`bae0d586`), and a git call that reaches its timeout now kills Git's whole process tree, so its pipes close and the call returns. The spawned case workers inherited the same pipe as descriptor 0 and hung likewise, so the server now reads requests from a duplicate descriptor and gives descriptor 0 the null device (`e3bba2d4`). Both regression tests run on Linux and fail without their fix. A minimal FastMCP server with a two-worker spawn pool reproduced the worker hang on Windows and returned in 0.09 s with the null descriptor 0.

| Windows compact run | Setting | Round trip (s) | CG scan (s) | Peak workers | Peak AVL processes | AVL task sum (s) | LL task sum (s) |
|---|---|---:|---:|---:|---:|---:|---:|
| `evaluation-1b96ed6d9a724eb9a0cd9f50bcc89200` | All compute, sessions | 106.76 | 88.8 | 11 | 11 | 615.5 | 439.4 |
| `evaluation-e169e41c853c401e89d73892a7605221` | All compute, sessions off | 138.55 | 123.9 | 11 | 11 | 957.9 | 441.5 |
| `evaluation-1817d150fb9a47bf96a9297f1940dfd5` | Custom six CPUs, sessions | 180.55 | 141.6 | 6 | 6 | 626.0 | 398.4 |

Each run made 2,194 AVL and 1,164 lifting-line calls, and sessions served the same 2,008 states as in WSL. All 16 trims, 48 mesh reports and six W7 jobs returned, and all eight CG stations verified the 132.7–134.3 mm range. Per call, AVL and the lifting line took no longer than in WSL. The all-compute calls admitted at most 11 workers out of 24 allowed. These runs predate the runtime record's `worker_memory` field, so the memory limit is inferred, not recorded. The budget is 12.21 GiB free less max(1 GiB, 15% × 31.71 GiB), about 7.45 GiB (`available_worker_memory` in `mvp_runtime`). Each case task reserves 640 MiB + 288·p² bytes, about 654 MiB at about 224 lifting-line panels. Eleven tasks take about 7.0 GiB and fit, while twelve would take about 7.7 GiB. Later records carry the budget, the task reservations and the peak reserved total under `runtime.worker_memory`. A sampler of the benchmark process tree every 0.5 s never saw more than six spawned workers or six AVL processes under the six-CPU limit. Three seconds after each run no AVL or Optimizer Python process remained, and the temporary directory held no AVL files.

The three Windows records matched each other exactly, including sessions on against off. Against the WSL `41d6f9f9` session and sessions-off records and the `d765a098` confirmation, the strict audit with `--allow-avl-build-difference` reported only the two model-digest fields. No verdict, reason, case label, CG range, governor or W4 command differs. 6,650 of the 16,502 compared numbers differ in their last bits. The largest absolute difference is 2.9e−11, one or two units in the last place of Reynolds numbers between 88,700 and 133,000. The largest relative difference above 1e−9 in magnitude is 2.4e−7, on a lifting-line residual of 7.05e−9. A WSL call at `50cd7438` after the fixes took 67.59 s and matched the `41d6f9f9` session record exactly.

Natively, `tests/test_mvp_fw_avl_session.py`, `test_mvp_runtime.py`, `test_mvp_fw_cg.py`, `test_mvp_service.py` and `test_benchmark_mvp.py` gave 73 passes and 6 skips. Two skips are the POSIX stand-in AVL error paths, one is the new POSIX stand-in command test, and three need the symbolic-link privilege. A real session AVL killed between two states now has a test on both platforms (`50cd7438`). The next state's write to the dead AVL fails in `_send`, so the test covers the Windows broken-pipe path. It does not cover AVL exiting while a state waits for its output marker, where `poll()` notices the exit, and no test covers that path on either platform. [Native Windows data](../tools/data/fw_runtime_compact_windows_e3bba2d4.json)

## Historical optimization measurements

The baseline dense STEP comparison was serial at the archived section count. Its inputs and witness are described in the [STEP fidelity diagnosis](FW_CENTRE_SAMPLING.md). The evaluator now carries the validated export evidence and retains every source hash check. W1 omits the whole-centre orientation search under the split-centre ruling. AVL reuses its immutable lattice bytes and sidecar airfoils while writing the exact reference point for each solve. Scout timings isolated the following numerical work on the archived A geometry at one native thread.

| Archived A baseline stage | Calls | Elapsed |
|---|---:|---:|
| Input snapshot | 1 | 0.208 s |
| Candidate read, exclusive of the distance check | 1 | 0.425 s |
| Dense STEP skin-distance check | 1 | 3,553.908 s over 3,157 points |
| W1 print-fit check | 1 | 9.110 s |
| Hand-launch study | 1 | 3,036.155 s inclusive |
| Lifting-line coefficient solves captured by `_run_ll` | 479 | 2,308.680 s |
| AVL calls | 134 | 266.950 s |
| Trim searches | 37 | 569.740 s inclusive |
| Report persistence | 1 | 0.592 s |

The baseline MCP call returned in **6,602.417 s** (110 min 2.42 s), with saved run `evaluation-ad8fa249e89644a48d42256baebf6c1e`. The candidate read totaled 3,554.333 s including the dense check. Inclusive flight and trim times overlap solver time. The flight study's 460.446 exclusive seconds include W7 load and stall calculations and evaluator overhead. Historical authority left W2–W5 open when the independent trim could not be established, so the CG scan stopped at its evidence gate. The baseline trace records the complete device run. [Archived A baseline data](../tools/data/fw_runtime_archived_a_baseline_4c2f56f5.json)

| Operation | Before | After | Numerical check |
|---|---:|---:|---|
| W7 expected mass, one atmosphere | 77.39 s | 39.66 s | Same stall speed of 6.771910364372177 m/s, critical strip, section lift limits, section loads, Reynolds numbers and limit ratios |
| Full lifting line, 8 strips, 3° alpha | 7.04 s | 2.67 s | CL, CD and Cm unchanged to 6e−17 over the four states |
| Full lifting line, 8 strips, 5° alpha | 4.72 s | 1.07 s | Same coefficients to the measured precision |
| Full lifting line, 16 strips, 3° alpha | 12.38 s | 6.02 s | Same coefficients to the measured precision |
| Full lifting line, 16 strips, 5° alpha | 12.90 s | 4.23 s | Same coefficients to the measured precision |

The W7 calculation retained the root bracket, polar angle grid, lift-limit search and selected mesh. Batching only identical-geometry polar calls took 42.28 s, a 35.11 s reduction in the one-atmosphere sample. Batching heterogeneous airfoils with the same AeroSandbox polar took another 2.62 s off that sample. The lifting-line comparison held 12 m/s, −5° elevator and the same moment reference. Its four states were solved in order within one evaluation context. Reuse saved repeated foil blends and Kulfan preparation, and the batch passed each strip's control, Reynolds and Mach inputs to the same model. The four-state total went from 37.04 s to 13.99 s.

The final W7 batch sizes also account for the CPU cache. In a controlled one-thread pass the smaller array batches took 39.05 s down from 58.09 s, with exact agreement in all 1,216 reported stations. Those passes used a different background load from the W7 optimization table.

The public lifting-line velocity method also reuses the three unit-influence arrays for the same fixed panel centers, vortex legs and core radius. Tests compared two repeated points per mesh. The 8-strip times dropped from 1.07/1.28 s to 0.54/0.62 s and the 16-strip times from 3.73/3.69 s to 1.85/1.84 s. Coefficient differences remained below 1e−16. The solver retains a 128 MiB cache for those arrays, with a fresh computation for larger meshes and other point queries.

An independent AVL subprocess took 2.60–2.98 s per state on this lattice. A persistent stock AVL experiment returned the same key CL, CD, Cm, Cl, CLa, Cma, roll derivative, angle and command values. After initialization it took 1.39 s for the second stationary solve and 1.79 s for each matched-CL roll state. The experiment established the saving available from retaining the loaded lattice and assembly. The production path continues to use isolated calls until the persistent protocol and portable shutdown behavior are verified.

An overlapping A run spawned eleven 16-strip diagnostic workers. The maximum observed working set was 1,287,032 KiB per process, approximately 1.23 GiB. WSL available memory fell to about 210 MiB and the A process group was stopped during the diagnostic stage. The earlier per-worker estimate was 1.06 GiB. Commit `2a62f2b9` reserves about 1.65 GiB per worker on the same mesh, including the 128 MiB influence cache, and retains the greater of 1 GiB or 15% of system RAM for other work. Oversized serial meshes return unresolved diagnostics with the required and available memory. Both schedules use the same solver inputs, numerical tolerances and case matrix.

### Incomplete archived A scout

An intermediate build did not recover the spar CG station after detecting that the archived result predated the W8 socket floor. Its MCP trial times were **124.62 s, 123.84 s and 115.42 s**. The earlier no-dense prototype took **613.62 s** under the same missing-spar workload. These are W7 and service-path measurements. The intermediate workload omitted the nominal AVL trims, full lifting-line trim comparisons and CG scan. The final reader retains the authenticated measured spar geometry for mass while leaving W8 open for the missing socket-floor rule.

The 124.62 s trial evaluated six W7 stall cases. The two successive day batches took 114.09 s elapsed. Within them, 72 CL-limit polar iterations took 251.24 s summed over workers. Six attached-flow section-load calculations took 59.18 s summed over workers, including their 12 section polar passes. W1 took 5.05 s, snapshotting 0.23 s, geometry and bound-input reads 0.25 s, and report preparation 1.54 s. The effective CPU limit was 24 and the observed peak was three. The final version batches the W7 cases for both days together when memory allows.

## Historical MCP trials

The trials require all reported launch, cruise and fast trims on both days and both power modes. The compact fixture covers the complete aerodynamic and CG workload, including both finned lifting-line meshes and the separate bare-wing diagnostics. Its benchmark gate also requires a verified connected CG range and records the number of verified stations. It carries the historical benchmark-only propulsion inputs, and has no bound STEP, spar or envelope evidence for W1, W8 and W9. Archived A exercises the CAD input and print-fit paths.

### Archived candidate A

The first complete archived A run on `2a62f2b9` returned in **1,310.84 s**, **1,280.84 s above the goal**. It saved `evaluation-9204ae71c1ce40078ff166385a866572`. With the same input hashes and stock AVL executable, this was a 5.04× wall-time speedup over the baseline. The run closed all 16 reported trims with both propulsion modes, nominal warm/cold launch speeds of 8.303/7.937 m/s and the frozen 12/18 m/s cruise/fast speeds. It returned 32 full-mesh results, one at each required mesh for each trim. Twenty-four reported an unresolved equilibrium at +20° installed travel and eight launch results reported an unresolved balance. All 16 separate bare-wing sensitivities resolved. The 21-station CG scan found no passing station in the common installed domain of 239.412–248.860 mm aft of the adapted root leading edge.

W1 passed. W2–W7 and W12 failed. The worst reported AVL pitch reached +33.99° nominal and +35.99° at the band edge. The resulting W4 differential command was 0°, and the launch roll screen failed. W6's directional result, W7's first stall location and W12's Dutch roll result remain physical design findings. W8 stayed open because the original bundle predates the required centre-socket floor entry. W9 stayed open for its older catalog binding, W10 remained a designer decision and W11 passed.

| Archived A first trial stage | Measured time | Work |
|---|---:|---|
| MCP round trip | 1,310.840 s wall | 24 allowed CPUs, peak 8 active workers |
| Snapshot and geometry read | 0.417 s wall | Read and hash the original stored candidate inputs |
| W1 print-fit | 3.223 s wall | Outer-panel fit and both capped fins |
| W7 batch | 20.574 s wall | Six day/weight stall calculations, 66 lift-limit polar iterations |
| Flight-day blocks after W7 | 231.267 s wall | Nominal trims and day-level power checks |
| Nominal lifting-line comparisons | 134.341 s wall | 32 full-mesh and 16 bare-wing reports |
| CG scan | 918.259 s wall | 21 stations, zero passing |
| AVL calls | 3,775.313 s summed over workers | 1,835 direct solver calls |
| Lifting-line calls | 1,182.038 s summed over workers | 2,093 solver calls |
| Report preparation | 0.772 s wall | Encode evidence and stage the frozen input directory |

The CG scan made 1,699 AVL calls. Launch made 802, cruise 519 and fast 378. Independent coarse groups waited for the previous group's case evidence before advancing. No endpoint refinement or confirmation was necessary because every grid station was blocked. The device still ran the original baseline evaluation and unrelated session work during this run. [Archived A first-trial data](../tools/data/fw_runtime_archived_a_2a62f2b9.json)

A's W7 and nominal LL stages took 154.915 s on the measured schedule. W7 supplies the launch speeds. The LL reports need the resulting force and moment conditions from the nominal trims. At the measured W7 time of 20.574 s, a 30-second budget would leave 9.426 s for everything else. That would require cutting the 134.341 s LL batch by at least 14.25× even with zero AVL, CG, input and reporting time. A's direct AVL calls also accounted for 3,775.313 task-seconds, equivalent to 157.30 s spread perfectly across all 24 slots at the measured costs. The measured schedule and call costs are assumptions in these projections. Faster native state solves would address only part of the remaining work.

The two repeat trials at `336a4125` used the same frozen A inputs and default AVL 3.52 binary. Both passed strict numerical parity for the complete cases and recorded eight peak workers with 24 CPUs allowed.

| Archived A stock AVL repeat | Round trip (s) | W7 batch (s) | Nominal LL (s) | CG scan (s) | AVL summed seconds |
|---|---:|---:|---:|---:|---:|
| `evaluation-ff80bb662e0744349219a7699725948a` | 1,240.742 | 12.072 | 78.782 | 931.203 | 3,920.025 |
| `evaluation-4a19162ae53e44c1a970cdfcd57d9d90` | 1,238.427 | 12.659 | 78.196 | 927.528 | 3,921.965 |

Each trial ran 1,835 AVL calls and 2,093 lifting-line calls, and included all six W7 jobs, 16 nominal trims, 32 full-mesh records, 16 valid bare-wing diagnostics, and the 21-station CG scan. The 32 full-mesh records identify their unresolved balance conditions. Every CG station remained blocked. The best of these stock A trials took 20 min 38.43 s, approximately 5.33× faster than the original archived A evaluation. The original benchmark had stopped before the CG scan under historical trim authority and did less flight work. [Archived A stock-repeat data](../tools/data/fw_runtime_archived_a_336a4125_stock.json)

### Compact bounded-CG fixture

The compact workbook puts the expected forward and aft CG at 132.113 mm and 134.801 mm from the root leading edge at 0.611858 kg. The three-level common installed domain is 132.681–134.397 mm. The low/high masses are 0.608176 and 0.616561 kg. Those values describe the installed search domain before W2, W3 and W5 screening. The physical checks and release decisions in the original design record govern flight eligibility.

The first complete compact run on `982182b2` returned in **933.50 s**, **903.50 s above the goal**. It saved `evaluation-317a123e940b4f4b90ae35bbf9dc34c1`. The run evaluated all 16 reported trims on the warm and cold days, with 9.379 and 9.071 m/s nominal launch speeds, 12 m/s cruise and 18 m/s fast study speeds. Both full meshes ran for every case. Twelve cases resolved both meshes. Four launch cases reported unavailable equilibria at both meshes with their numerical reason. All 16 bare-main-wing diagnostics resolved at the held AVL state.

W2–W5 passed. W4 used 15.025581° for every roll command. The left elevon reached its +20° stop at the pitch-band edge in cold, aft, fast, powered flight. The worst direct W5 allowance remained +10.529481° at the target helix. The CG scan verified five grid stations and the three rounded reporting stations. It returned **132.7–134.3 mm** with **133.5 mm** balance and **+1.272941°** expected cold-day powered cruise trim. W6 and W7 failed. W1, W8, W9, W10 and W12 remained open in this controlled geometry.

| Compact first trial stage | Measured time | Work |
|---|---:|---|
| MCP round trip | 933.502 s wall | 24 allowed CPUs, peak 14 workers across all stages |
| Snapshot and geometry read | 0.007 s wall | Exact compact input snapshot and sample geometry |
| W1 print-fit evaluation | 0.012 s wall | Sampled outer panel fit and unavailable print-orientation evidence |
| W7 batch | 5.765 s wall | Six day/weight stall calculations and 66 lift-limit polar iterations |
| Flight-day blocks after W7 | 57.128 s wall | Nominal trims and day-level power checks |
| Independent nominal lifting-line comparisons | 7.288 s wall | All 16 trim reports, including both full meshes and bare-wing sensitivity |
| CG scan | 819.361 s wall | Five grid stations and three reporting stations |
| Rounded forward, aft and balance verification | 430.711 s wall, inside CG scan | 138.313 s, 144.703 s and 147.695 s respectively |
| AVL calls across the study | 1,485.928 s summed over workers | 2,192 actual solver calls |
| Lifting-line calls across the study | 36.627 s summed over workers | 1,164 actual solver calls |
| Report preparation | 0.020 s wall | Encode evidence and stage the frozen input directory |

The CG station calls accounted for 2,013 AVL solves. Launch used 1,725 of these, with 1,168.520 s summed over workers. Cruise used 144, with 111.021 s summed, and fast used 144, with 86.090 s summed. Nominal and other flight stages used 179 additional calls. The benchmark summary records input binding, stage counts and timings, cache hits and the resolved CG evidence. [Compact first-trial data](../tools/data/fw_runtime_compact_982182b2.json)

The launch checks must establish a trim before testing its roll command in both directions at the pitch-band edges. Powered trim uses the off-power state and rebalances thrust and aerodynamic loads. Those within-case dependencies limit parallel work. Distinct day/phase/mass pairs can run concurrently. The serialized rounded endpoints and balance are independent once the grid establishes a connected range. Even a parallel confirmation batch at the measured per-station durations would leave substantial AVL work before the 30-second target. The initial trial shared the device with the canceled A run and independent session work. Repeat trials should use the revised memory budget with one candidate service evaluation active at a time.

### Isolated CG station case scheduling

The compact fixture's reported 133.5 mm balance station was re-evaluated with the frozen inputs from `evaluation-317a123e940b4f4b90ae35bbf9dc34c1`. The probe rebuilt the mass tracks and installed propulsion from those inputs, used the recorded production W4 cap and W7 launch speeds for each day and mass level, then ran production `station_checks` with a fresh study and runtime for each setting. Each run computed all W2, W3 and W5 case evidence, including powered equilibrium and both W5 roll directions. The saved balance-station cruise trims matched exactly. All runs produced the same ordered evidence (JSON SHA-256 `8b1b15fbecfb55d07f99c9063395753014bde0d70aa20cce8b6dbe9ce7505d61`) and each made 251 AVL calls and 18 powered trim solves.

| Compute setting | Effective CPU limit | Peak workers | Station wall time | Speedup vs. one CPU |
|---|---:|---:|---:|---:|
| Custom, one CPU | 1 | 1 | 149.447 s | 1.00× |
| Custom, six CPUs | 6 | 6 | 63.873 s | 2.34× |
| All available compute | 24 | 5 | 92.012 s | 1.62× |

The runs shared the device with the locked archived A trial. The station budget reserved 672,931,840 bytes per worker. Available memory limited the all-compute run to five workers during that attempt. These are isolated-stage measurements, separate from end-to-end MCP timing and the 30-second target. The implementation keeps coarse multi-station batches and uses the shared budget for independent OFF→ON pairs at isolated stations, including boundary and rounded reporting checks. A station that already holds a worker reservation evaluates its pairs serially. Forward and aft cruise labels share a solve when their physics matches.

Spreading the measured 1,485.928 AVL task-seconds perfectly across the 24 available CPU slots gives an idealized 61.91 s of AVL slot time for this fixture. CG launch alone accounts for 48.69 s under the same arithmetic. These estimates assume the observed per-call costs and perfect scheduling. The measured task times include subprocess overhead and background load. The MCP round trip also carries lifting-line work, within-case dependencies, input reads and report persistence. Approaching 30 seconds therefore requires reducing the cost of each direct AVL state as well as scheduling more independent cases.

### Full compact check with isolated-station parallelism

The first end-to-end trial on `feaf7184` returned in **446.73 s**, **416.73 s above the goal**. It saved `evaluation-9de6b80d41784875afe3e4957812dd70`, with 24 CPUs allowed and a peak of 18 active workers. The comparison with `982182b2` found agreement within the benchmark tolerance in every reported case, requirement verdict, W4 command, independent mesh report and CG result. The two recorded model digests changed with the scheduling revision. All 2,192 AVL and 1,164 lifting-line calls remained in the workload.

The CG scan took 359.444 s. Its three rounded confirmations took 22.168, 22.761 and 24.807 s, for 69.736 s in total. The five grid stations used the outer multi-station schedule and took 289.705 s of the scan. The original baseline was the only concurrent evaluator. Independent device workloads remained active.

| Stock AVL all-compute trial | Complete MCP wall time | CG scan | Rounded confirmations | Peak workers |
|---|---:|---:|---:|---:|
| 1 | 446.73 s | 359.44 s | 69.74 s | 18 |
| 2 | 450.57 s | 362.98 s | 73.42 s | 18 |
| 3 | 418.42 s | 333.08 s | 58.55 s | 18 |

The three trials produced the same frozen-input evidence within the strict audit tolerance. The original baseline completed during the third trial, which had the shortest round trip at 418.42 s. That leaves a 388.42 s gap to the target for this full aerodynamic and CG workload. [Compact all-compute trial data](../tools/data/fw_runtime_compact_feaf7184_all.json)

| Complete stock compact setting | Observed peak workers | MCP wall time | CG scan | Speedup from one CPU |
|---|---:|---:|---:|---:|
| Custom, one CPU | 1 | 1,117.66 s | 1,016.80 s | 1.00× |
| Custom, six CPUs | 6 | 451.73 s | 373.73 s | 2.47× |
| All available, median of three | 18 | 446.73 s | 359.44 s | 2.50× |
| All available, fastest of three | 18 | 418.42 s | 333.08 s | 2.67× |

The strict audit compared the five complete `feaf7184` records and found matching input hashes, solver provenance, W1–W12 verdicts, trim and mesh evidence, W4 command and CG result within tolerance. Both custom runs made the same 2,192 AVL and 1,164 lifting-line calls as the all-compute trials. Their measured native BLAS pools used one thread each. The six-CPU rounded checks took 38.830, 38.895 and 39.002 s. The historical baseline had already completed when the custom calls began. [Compact compute-mode trial data](../tools/data/fw_runtime_compact_feaf7184_modes.json)

### Stock and OpenBLAS builds on the same evaluator

The `336a4125` trials used the same frozen compact inputs, model code, checks, both LL meshes and eight CG stations. The optional binary builds AVL 3.52 with OpenBLAS and records ELF SHA-256 `c9dc0d4116c7d4bc57af9edeadc9f0880b1b725e4c7c82d640ba2ebc26752e88` and library SHA-256 `be2e7d119279836105e0361be92c78dbcd8a6e7357e74339bdbb32a5195ee35e`. The versioned files and single-thread solver policy are documented in the [AVL OpenBLAS build notes](FW_AVL_OPENBLAS.md).

| Compact all-compute build | MCP wall time | CG scan | Summed AVL task time |
|---|---:|---:|---:|
| Stock reference | 380.14 s | 306.88 s | 1,079.55 s |
| OpenBLAS 1 | 307.59 s | 246.26 s | 847.44 s |
| OpenBLAS 2 | 306.58 s | 246.53 s | 849.09 s |
| OpenBLAS 3 | 306.05 s | 245.86 s | 847.25 s |

The build-aware audit found matching evidence at all three repetitions. Each made 2,192 AVL and 1,164 lifting-line calls, with 18 peak workers. The best result saved 74.09 s against the same-source stock trial and finished 276.05 s above the target. [Compact solver-build trial data](../tools/data/fw_runtime_compact_336a4125_builds.json)

The best compact OpenBLAS run averaged 0.387 s per AVL state. Its 847.25 summed AVL seconds would occupy 35.30 s at perfect 24-slot utilization. The measured W7 and nominal LL batches took 2.292 and 2.364 s. A 30-second budget with those batches and 24 slots would allow about 0.277 s per AVL state if every slot stayed busy and all other costs were zero. Independent cases run in parallel, while each powered trim and direct roll check still has dependent solves. The 30-second budget requires further reductions in both the per-state cost and idle solver time.
