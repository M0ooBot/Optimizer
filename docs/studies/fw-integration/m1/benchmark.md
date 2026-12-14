# M1 B19 client benchmark

The timed workload was one directly solved finned B19 cruise case, with the warm atmosphere, expected mass, forward battery and power off. Both arms used source `b32fdfc620224735af8aa746c8b66cb1bc16476b` on 2026-12-14. The [frozen protocol](benchmark-protocol.md) and [B19 fixture inventory](../m0/fixtures.md) bind the case and its comparison. The timed interval starts at experimental client submission and ends on the reply after atomic publication. One persistent service host per arm reused its evaluation lock. Numerical workers and AVL started fresh for every request.

## Live timing

| Request | Capture | Geometry, s | Loads, s | Reply, s | AVL, s | CPU, s | Peak RSS, GiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Cold | on | 1.660 | 43.669 | 44.016 | 41.805 | 45.990 | 1.520 |
| Cold | off | — | — | 42.406 | 40.230 | 44.330 | 1.520 |
| Warm 1 | on | 1.068 | 41.355 | 41.704 | 40.075 | 43.630 | 1.524 |
| Warm 1 | off | — | — | 41.641 | 40.172 | 43.540 | 1.519 |
| Warm 2 | off | — | — | 41.915 | 40.471 | 43.890 | 1.524 |
| Warm 2 | on | 1.013 | 38.429 | 38.729 | 37.219 | 40.220 | 1.527 |
| Warm 3 | on | 0.988 | 41.306 | 41.604 | 40.118 | 43.480 | 1.527 |
| Warm 3 | off | — | — | 41.919 | 40.420 | 43.790 | 1.523 |
| Warm median (range) | on | 1.013 (0.988–1.068) | 41.306 (38.429–41.355) | 41.604 (38.729–41.704) | 40.075 (37.219–40.118) | 43.480 (40.220–43.630) | 1.527 (1.524–1.527) |
| Warm median (range) | off | — | — | 41.915 (41.641–41.919) | 40.420 (40.172–40.471) | 43.790 (43.540–43.890) | 1.523 (1.519–1.524) |

The frozen sequence kept all attempts. The initial capture-on request reached geometry at 3.574 s, provisional loads at 39.651 s and the committed reply at 39.955 s. The harness then rejected the service's two additional telemetry fields, `native_s` and `trim_iterations`, because its counter check required the entire dictionary to match. The correction checks the six required integer counters and leaves the extra telemetry intact. It also stamps UTC immediately around the awaited submission. The original script, protocol, trace and completed run remain in the bundle. Both arms repeated on the same source and protocol.

The measured capture-on requests all met the 10 s geometry and 60 s first-aerodynamic targets. Separate server startup was 0.047 s on and 0.053 s off. Startup measured readiness of the experimental client host. Lazy service imports remained inside the submission clock. Across both arms, the service recorded 0–0.014 s queue wait, 0.058–0.119 s snapshot, 0.890–0.998 s worker startup and bindings, and 0.214–0.264 s cleanup. Client receipt followed provisional geometry by about 0.001 s and loads by 0.002–0.003 s. The timed chain proceeds from input freeze and binding through one native job, worker reap, evidence staging and commit, then client reply. The native process accounted for 95.0% of the cold capture-on reply and 96.1–96.4% of warm capture-on replies. Service phase counters overlap where one interval contains another.

The warm paired reply changes (on minus off) were +0.063, −3.186 and −0.315 s. The corresponding AVL changes were −0.097, −3.253 and −0.302 s. The warm median reply difference of −0.311 s (−0.74%) is smaller than the spread in AVL duration and does not establish a request-wide effect of capture. After subtracting each request's measured AVL time, the paired elapsed differences were +0.160, +0.067 and −0.013 s. Evidence staging was consistently more expensive with capture, by +0.017, +0.019 and +0.018 s per pair. The larger publication interval had medians of 0.081 s on and 0.066 s off. A capture-on run held about 2.48 MB of unique evidence objects in addition to 9.38 MB of frozen inputs, which both arms copied. Capture-off still generated and parsed native AVL outputs, carried the strip payload through worker IPC, and validated and published a summary. Its differences were provisional event delivery, artifact copying, compression, and raw and curve storage. It isolates those capture costs within one case.

The repeat ran on WSL2 kernel 6.18.33.2 with an Intel Core Ultra 9 285, Python 3.12.14, AeroSandbox 4.2.10 and one native AVL process at a time across CPUs 0–7 with math thread counts set to one. A separate test run used logical CPUs 16–23 and overlapped a warm pair. Host one-minute load averaged 1.53–3.69 across sample boundaries, available RAM was 13.99–16.35 GiB and swap use stayed at 0.265 GiB. Host-wide counters do not resolve contention on the pinned CPUs. Full-tree RSS sampled the client/service and its descendants at 100 ms, so peaks shorter than the interval could be missed and shared pages can count more than once. The tree averaged 1.038–1.047 logical CPUs including the client, worker supervision and sampler. The sampler itself consumed 0.399–0.439 CPU seconds in warm requests. The trace retains the service's distinct worker-tree RSS and CPU estimates.

This establishes a baseline for the one-case M1 workload. The older Study 2 progressive timing used a different roster. A like-for-like routine speed claim or application of the advancement bands awaits a complete routine baseline. The AVL duration dominates any future improvement to the first-aerodynamic observation on this slice.

## Coverage and replay

| Planned work | Observed |
| --- | --- |
| Geometry and installation | The capture-on client received uncut dimensions, 0.919196 kg installed mass, CG at (0.306494, 0, 0.007493) m and interference status. The motor origin was x = 394.7 mm. The thrust point and nominal 254 mm diameter disc were both at x = 427 mm. The root-chord screen flagged possible overlap for both the motor and the disc. Actual cutout sizing and verification of 15 mm post-cut disc clearance remain open under W9. W10 stays open. |
| Direct cruise observation | Each request scheduled one case with one AVL invocation, one requested operating point, four reported trim iterations, zero retries and zero lifting-line attempts. Provisional and saved capture-on summaries agreed. Native raw inputs and outputs, body and wind forces, positive lift and drag conventions, and native strip boundaries are retained. |
| Cleanup and atomic publication | All eight benchmark replies followed clean worker teardown and record publication. Capture-on saved completed records. Capture-off published inconclusive control indexes with no strip pages or raw objects. [Lifecycle fault replay](faults.md) covers failure semantics and includes real finned and bare cases. |
| Additional routine categories | Stability, a discrete CG region, low-speed, powered mission work, profile drag, VSM and flow5 are outside this single-case benchmark. Their associated targets and the 180–300 s complete routine target remain unmeasured. |

The compared cases returned the same trim, totals and force closure as each other. At 12 m/s, the observed lift was 9.014245 N, AVL drag was 0.208241 N, Trefftz induced drag was 0.190923 N, angle of attack was 5.89444° and symmetric elevon command was 4.86756°. The maximum force closure residual was 0.000079904 N against 0.001089124 N allowed. The 380-strip capture-on page descriptors matched across the original and repeated benchmark. The native attached-flow result balances weight and pitch moment at a fixed speed with an axial drag imbalance. No mission or flight requirement is closed by this result.

The benchmark and updated [native report](native-results.md) give a 9.014245 N wind-axis total from `CLtot` scaled by dynamic pressure and reference area. The native report originally listed 9.01417 N for the finned case, which matches rotating the rounded AVL body-axis coefficients into wind axes (9.014165 N). The raw finned `totals.txt` matches the earlier native run byte for byte. The 0.000079904 N difference is the vertical component of the axes closure residual. Independently, the strip-integrated wind-axis lift is 9.014210 N and the trim target weight is 9.014231 N.

## Reproduce the measurement

Use Linux or WSL, the measured revision's `uv.lock`, the [verified B19 input unpack](../m0/fixtures.md), and a stock AVL 3.52 binary with the hash in the protocol. Copy [the benchmark harness](../../../../tools/fw_successor_benchmark.py) and the protocol into the measured source tree if starting from that revision. The trace header records the byte hashes of the benchmark, protocol, package source, exact fixture input files, lockfile and solver, plus package versions and machine configuration. Both scripts and the frozen protocol are also bundled.

```sh
uv sync --frozen --all-extras
export PYTHONPATH=src
export OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export BLIS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 NUMEXPR_NUM_THREADS=1
taskset -c 0-7 .venv/bin/python tools/fw_successor_benchmark.py measure \
  B19_INPUTS AVL_BINARY FRESH_OUTPUT_DIRECTORY \
  docs/studies/fw-integration/m1/benchmark-protocol.md \
  b32fdfc620224735af8aa746c8b66cb1bc16476b
```

The benchmark copies inputs to separate arm directories and writes JSONL with UTC submission/reply and monotonic client receipts. It retains the complete arm output folders and writes each attempt before checking coverage. Compare the byte hashes in the rerun header, since a checkout that converts the source files' line endings may change the source hashes.

## Replay without solvers

The [compressed evidence bundle](benchmark-evidence.tar.gz) is 3,398,827 bytes. Its SHA-256 is `7629868823e9502f09ebe31c455c20eb466bbb44d5f7212a38df82e1ae4590e2`. It contains the original and repeated timing traces, the two exact harness versions and frozen protocol, and two complete capture-on runs with bound inputs, pages and native artifacts. The saved indexes and client traces use a portable executable label in place of its original path. Executable identity remains bound by SHA-256. Captured input and native artifact bytes remain intact.

```sh
PYTHONPATH=src python -S tools/fw_successor_benchmark_replay.py \
  docs/studies/fw-integration/m1/benchmark-evidence.tar.gz \
  7629868823e9502f09ebe31c455c20eb466bbb44d5f7212a38df82e1ae4590e2
```

Replay was checked against a clean Git archive of the measured revision on system Python 3.14.4 with site packages disabled and an empty executable search path. It took 0.79 s and peaked at 32,900 KiB RSS. The verifier checked the archive hash, then each run's 96 bound input files, 391 raw artifact references and all six hash-verified curve pages. It reconstructed 380 strips per run, checked force closure directly from the recovered arrays and made zero solver calls. The [replay record](benchmark-replay.json) preserves the first and last strip values, both physical summaries, and the original and final capture-on run IDs.
