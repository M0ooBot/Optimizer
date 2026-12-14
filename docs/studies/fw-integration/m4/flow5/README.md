# M4 selective flow5 checks

Both eligible B19 checks completed with four native invocations, 12 operating points and zero retries. The native worker exported the trailing vectors during each direct match. Reconstructing the wake term from those vectors closed the strip forces against the native totals. The saved comparison did not alter trim, power, retrim counts or requirement verdicts.

## Matched lift

| Selected state | Selection metric | AVL / flow5 incidence (°) | Symmetric command (°) | Lift error (N) | AVL / flow5 induced drag (N) | Change | Axial residual with flow5 (N) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Warm expected, aft powered cruise at 12 m/s | 17.8673 W | 5.59587 / 4.91032 | +5.96621 | +0.003638 | 0.192294 / 0.191238 | −0.55% | −0.001109 |
| Warm expected, 8 m/s steady climb at the 15° path cap | +0.570552 m/s | 12.25553 / 11.88990 | −2.37407 | +0.003340 | 0.315037 / 0.316711 | +0.53% | −0.005327 |

The comparisons hold AVL's incidence-independent inputs, including density, viscosity, speed, mass, CG, references and control command. The 48 × 8 flow5 surface uses the historical B19 contour translation with bent tip blends and fins. Its deflected contours approximate the AVL control geometry. The mass and geometry remain at the uncut installation. A different contour or unsupported lateral command requires a separately qualified translation.

| Selected state | Strip lift closure (µN) | Strip induced-drag closure (µN) | Largest half-wing cumulative lift difference (percentage points) | Hypothetical pitch residual (N·m) |
|---|---:|---:|---:|---:|
| Aft powered cruise | +10.17 | +0.12 | 1.00 | −0.19670 |
| 8 m/s steady climb | +2.15 | +0.38 | 0.95 | −0.10203 |

The separated induced term leaves both axial residuals within 0.015 N. The pitch values combine the pressure moment at the matched flow5 incidence and the original thrust moment about the actual CG. Both exceed the 0.002 N·m check threshold. The pitch disagreement remains open. The plots and alternate geometry in the historical trial give context for this sensitivity. [Historical flow5 trial](../../../fw-flow-b/README.md)

## Isolated timing

| Request | Disabled control (s) | Enabled with capture (s) | Added time (s) |
|---|---:|---:|---:|
| Fresh-process cold | 3.538 | 18.705 | 15.167 |
| Warm pair 1 | 0.369 | 15.406 | 15.037 |
| Warm pair 2 | 0.381 | 15.183 | 14.802 |
| Warm pair 3 | 0.387 | 15.329 | 14.942 |
| Warm median | 0.381 | 15.329 | 14.942 |

Timed requests run from client submission through reply after atomic evidence publication. Both arms read the same M3 data and prepare the same bound geometry. The disabled arm uses zero native calls. Enabled requests include native export, reconstruction, hashing, packaging, cleanup and publication. Fresh server startup adds 1.04–1.05 s outside the request clock. Warm measurements used one persistent client and server after the two recorded conditioning requests. Each numerical invocation still starts a fresh C++ process. This is an isolated component increment over an archival control. End-to-end mission timing and provisional observations are covered by the combined M4 benchmark.

Across the warm enabled runs, peak sampled process-tree RSS reached 459.8 MiB and process-tree CPU was 15.26–15.44 s per request. Up to one native worker was live. The largest duration is the four native calls. Native calls in the cold enabled request totalled 15.20 s, with reconstruction under 2 ms for both checks, archive creation about 15 ms and atomic publication about 1.5 ms. CPUs 0–7 were reserved for the timed subprocesses on an Intel Core Ultra 9 285 in WSL2. The test run was pinned to separate CPUs. Available memory before timed requests was 12.67–12.91 GiB and the recorded one-minute system load ranged from 0.71 to 1.17. [Complete timing records](timing/timing.json)

## Evidence and verification

The [protocol](protocol.md) records the bounded schedule, numerical checks and bracket amendment. [Correctness](correctness/result.json) and each enabled timing run retain their binding, native bracket and direct CSVs, foil and XML inputs, native worker logs, raw mesh, AVL projected loads, and reconstructed freestream and wake distributions. The M3 request retains the original raw AVL evidence and full powered states. All ten saved observations use the same primary result digest. Sixteen tests cover selection under reordered completion, ties, partial and absent phases, signed climb margins, diagnostic failure and independence, wake closure, a crashed or hung worker, and failed cleanup preventing publication.

After capture, the implementation added guards for the B19 section export and in-memory contour digests, the worker executable digest before each dispatch, and the returned bracket and direct incidences at native CSV precision. An unqualified contour leaves the comparison unresolved with zero native calls. Offline replay rederives the bracket and direct incidence for the original archives. All six saved evidence sets passed with the new guards. The recorded timings and timed source snapshot are from before these guards.

The initial setup attempts were excluded from timing. A bare-wing hinge list caused an out-of-range lookup before solving. The next attempt's steady-climb endpoint exceeded the pinned worker's accepted range, as recorded in Amendment 1. An instrumentation defect during the first timing attempt raised a Python error after a bracket. Its enabled request failed before publication. The [retained disabled result](failed-pair/result.json) belongs to that abandoned timing pair. Both timing arms were repeated after the fix. The earlier passing correctness request was preserved.

Offline replay verifies the archive and artifact digests and reconstructs each direct distribution from its own saved mesh and operating point. It makes zero native solver calls. Use the Python project environment and set the working directory to the repository root.

```bash
export PYTHONPATH=src:.
B=docs/studies/fw-integration/m4/flow5
(cd "$B" && sha256sum -c manifest.sha256)
python -B -m tools.fw_m4_flow replay "$B/correctness"
for run in "$B"/timing/*-enabled; do
    python -B -m tools.fw_m4_flow replay "$run"
done
python -B -m pytest -q tests/test_fw_m4_flow.py
```

To repeat the measurement, supply the pinned Study 2 worktree and its flow5 build. The build adapter verifies original worker sources and library hashes before compiling the worker in a fresh folder. The M3 inputs are the B19 input bundle with the catalog and design tree. STOCK_AVL refers to the M3 executable and is read to bind the source identity. [Study 2 native build](https://github.com/M0ooBot/Optimizer/tree/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw-study-2/flow) · [M3 fixture and raw evidence](../../m3/expanded/expanded-results.md#offline-replay-and-raw-retrieval)

```bash
export PYTHONPATH=src:.
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export NUMBA_NUM_THREADS=1 BLIS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
python -B -m tools.fw_m4_flow_build "$STUDY2" "$FLOW5_SOURCE" "$FLOW5_BUILD" "$WORKER_BUILD"
taskset -c 0-7 python -B -m tools.fw_m4_flow measure \
    --reference docs/studies/fw-integration/m3/expanded/requests/expanded-cold \
    --inputs "$M3_INPUTS" --avl "$STOCK_AVL" \
    --worker "$WORKER_BUILD/worker/fw2_flow5_worker" --output "$MEASUREMENT_OUTPUT"
```

[Source and binary identities](provenance.json) · [Exact timed component source](timed-source.tar.gz) · [SHA-256 evidence inventory](manifest.sha256)
