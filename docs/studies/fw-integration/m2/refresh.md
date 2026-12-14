# Refreshed M1 B19 baseline

The refresh repeated the [frozen M1 protocol](../m1/benchmark-protocol.md) on an unmodified Git archive of `c39fdf29f8279d7d9eeeb65528e42c3b8e242c1c` in a fresh WSL directory. The single case was finned B19 at 12 m/s, warm atmosphere, expected installed mass, forward battery and power off. Capture-on included provisional events and committed strip and raw evidence. Capture-off published the protocol's inconclusive cost control. Each arm kept one service host, with separate input copies and a new worker and AVL process on each request. The archives retain both arms' committed indexes, the measurement trace and its versioned manifest, the exact benchmark script and frozen protocol.

## Timing and advancement

| Request | Capture | Geometry, s | Loads, s | Reply, s | AVL, s | CPU, s | Peak RSS, GiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Cold | on | 3.466 | 38.967 | 39.381 | 35.260 | 41.220 | 1.552 |
| Cold | off | — | — | 36.961 | 34.763 | 38.830 | 1.535 |
| Warm 1 | on | 1.090 | 37.063 | 37.413 | 35.758 | 39.360 | 1.556 |
| Warm 1 | off | — | — | 36.150 | 34.501 | 37.930 | 1.534 |
| Warm 2 | off | — | — | 37.871 | 36.360 | 39.820 | 1.538 |
| Warm 2 | on | 1.130 | 36.964 | 37.272 | 35.609 | 39.160 | 1.559 |
| Warm 3 | on | 0.997 | 36.825 | 37.111 | 35.608 | 38.980 | 1.559 |
| Warm 3 | off | — | — | 37.389 | 35.863 | 39.310 | 1.538 |
| Warm median (range) | on | 1.090 (0.997–1.130) | 36.964 (36.825–37.063) | 37.272 (37.111–37.413) | 35.609 (35.608–35.758) | 39.160 (38.980–39.360) | 1.559 (1.556–1.559) |
| Warm median (range) | off | — | — | 37.389 (36.150–37.871) | 35.863 (34.501–36.360) | 39.310 (37.930–39.820) | 1.538 (1.534–1.538) |

| Capture-on warm median | Original M1 | Refresh | Change | Section 2 band |
| --- | ---: | ---: | ---: | --- |
| Geometry | 1.013 s | 1.090 s | +0.077 s (+7.63%) | Review |
| First loads | 41.306 s | 36.964 s | −4.342 s (−10.51%) | Investigation and justification |
| Committed reply | 41.604 s | 37.272 s | −4.332 s (−10.41%) | Investigation and justification |

All capture-on requests met the absolute 10 s geometry and 60 s first-aerodynamic targets. Geometry arrived about 0.001 s after service readiness of that event. Warm service binding took 0.936–1.055 s with capture-on. The 0.077 s geometry change is inside the refresh's 0.133 s warm spread and all geometry values agree with the original. The service startup clock was separate, at 0.067 s on and 0.053 s off. Cold submission to geometry included 2.334 s of lazy input validation.

The largest interval was native AVL. Its capture-on warm median fell from 40.075 s to 35.609 s, a 4.466 s difference on the same stock binary and trimmed physical inputs. It accounted for 89.5% of the cold capture-on reply and 95.5–96.0% of the warm capture-on replies. After subtracting each warm request's native interval, median client elapsed time changed from about 1.510 s to 1.655 s. That interval includes preparation, native output handling, event delivery, worker cleanup and publication. The refresh demonstrates the timing on the lifecycle-fixed revision. The unchanged solver bytes and lower host load do not establish a causal speedup from the lifecycle changes. The critical path runs from validation and input snapshot through worker startup and bindings, then the direct invocation, result delivery, worker cleanup, evidence staging and atomic publication before reply.

Warm paired differences (on minus off) were +1.263, −0.599 and −0.278 s for reply, and +1.257, −0.751 and −0.255 s for AVL. Subtracting the measured native intervals gives +0.006, +0.152 and −0.023 s. Evidence staging consistently added +0.015, +0.019 and +0.010 s, respectively. Warm publication medians were 0.081 s on and 0.067 s off. Across warm samples, queue delay rounded to 0.000 s, input snapshot took 0.059–0.080 s and cleanup took 0.214–0.264 s. Client receipt followed the provisional loads event by 0.003–0.006 s across capture-on trials. Stage timings can include nested intervals. Capture overhead in this slice is small relative to variability in native time.

The run used WSL2 kernel 6.18.33.2, an Intel Core Ultra 9 285, Python 3.12.14 and AeroSandbox 4.2.10. The host one-minute load at request boundaries ranged from 0.63 to 2.33, available memory ranged from 11.94 to 13.68 GiB, and swap use stayed at 0.265 GiB. Host-wide load cannot identify contention on the pinned CPUs. The 100 ms full-tree sampler recorded 358–385 samples per request, used 0.351–0.432 CPU seconds and measured 1.047–1.052 logical CPUs on average across the client and its descendants. The separate worker-tree sampler recorded 1.367–1.369 GiB peak RSS. Samples can miss shorter peaks or CPU time from a child that exits between samples.

## Planned and completed work

| Planned | Completed and verified |
| --- | --- |
| Frozen paired comparison | One cold request per capture setting and three alternating warm pairs. All submissions reached committed replies and clean teardown. |
| One AVL trim per request | Eight AVL invocations and eight requested operating points. Each invocation reported four trim iterations. The trace shows zero retries and zero lifting-line attempts. |
| Live and stored capture-on evidence | Received geometry and installation, then first loads, then the committed reply. All four saved capture-on cases recovered all 380 native strips across six pages, along with 391 raw artifact references and 96 hashed input files per run. Capture-off completed the same solve and saved summary indexes. |
| Equal physics and force closure | All eight arms reproduced the original lift of 9.014245 N, AVL drag of 0.208241 N, Trefftz induced drag of 0.190923 N, angle of attack of 5.89444°, and symmetric elevon command of 4.86756°. Pitching moment about the CG rounded to 0 N·m in the native output. The maximum force closure residual was 0.000079904 N against 0.001089124 N allowed. The offline verifier also integrated body and wind forces from recovered strip pages. |
| Installation status | The uncut geometry is unchanged, with installed mass 0.919196 kg and CG at (0.306494, 0, 0.007493) m. The motor origin is x = 394.7 mm. The thrust point and 254 mm propeller disc are at x = 427 mm. Possible overlap for both remains. W9 is open for CAD verification of the cutout and 15 mm post-cut disc clearance. W10 remains open. |
| Additional M2 and routine coverage | The refresh covers one fixed-speed cruise trim. The expanded M2 workload, additional stages, and complete 180–300 s routine require their own measurements. Low-speed and CG and stability observations are outside the refresh. |

The numerical result remains a fixed-speed attached-flow observation with an axial drag imbalance. It establishes no mission or flight verdict. The [original M1 report](../m1/benchmark.md) and its evidence remain available.

## Reproduce and replay

Use a clean Linux or WSL archive of the measured commit, the [verified B19 inputs](../m0/fixtures.md), and the stock AVL 3.52 binary with SHA-256 `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a`. The versioned manifest in `measurements.jsonl` binds the source and protocol hashes, all fixture files, `uv.lock`, the solver and installed dependency versions. The measured source had no local patch.

```sh
uv sync --frozen --all-extras
export PYTHONPATH=src
export OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export BLIS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 NUMEXPR_NUM_THREADS=1
taskset -c 0-7 .venv/bin/python tools/fw_successor_benchmark.py measure \
  B19_INPUTS AVL_BINARY FRESH_OUTPUT_DIRECTORY \
  docs/studies/fw-integration/m1/benchmark-protocol.md \
  c39fdf29f8279d7d9eeeb65528e42c3b8e242c1c
```

The [evidence bundle](refresh-evidence.tar.gz) is 3,536,042 bytes. Its SHA-256 is `2e843487d7c673f237e89241b96e802dd6738cd53f6bbf8f990ac6bdfbfb5fa8`. The exporter deduplicates identical content, labels executable locations `avl` in the JSON, and retains the original binary fingerprint. Native output and input snapshot bytes are preserved. Replay checks the archive hash, trace roster and both arms' saved records. It then verifies each capture-on page, native artifact and bound input hash. The saved [replay result](refresh-replay.json) records the recovered coverage and comparison values. In the test against the measured revision's source archive, system Python 3.14.4 with site packages disabled and an empty executable search path took 1.60 s and used 39,512 KiB peak RSS.

```sh
PYTHONPATH=src python -S tools/fw_m2_refresh_replay.py \
  docs/studies/fw-integration/m2/refresh-evidence.tar.gz \
  2e843487d7c673f237e89241b96e802dd6738cd53f6bbf8f990ac6bdfbfb5fa8 \
  docs/studies/fw-integration/m1/benchmark-replay.json
```
