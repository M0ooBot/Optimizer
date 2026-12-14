# M2 accumulated direct-reference benchmark

The [frozen protocol](accumulated-protocol.md) compared the finned B19 12 m/s warm, forward-battery, expected-mass power-off cruise reference with its NeuralFoil profile calculation in both arms. The VSM-on arm also ran the bare neutral 8 m/s diagnostic. Both arms captured native and derived evidence. The numerical and lifecycle source was a clean archive of `9b95875c79dab277daeb6aa4ade9e1be19733103` with the frozen measurement harness copied in. Subsequent review or hardening has separate verification.

## Timing and resource use

| Request | VSM | Geometry, s | VSM status, s | First loads, s | Reply, s | AVL, s | Profile, s | VSM work, s | Tree CPU, s | Peak RSS, GiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Cold | on | 3.473 | 11.631 | 38.322 | 39.465 | 34.469 | 0.541 | 8.025 | 49.340 | 1.829 |
| Cold | off | 1.604 | — | 36.275 | 37.210 | 34.455 | 0.587 | — | 39.170 | 1.536 |
| Warm 1 | on | 0.939 | 8.560 | 36.269 | 37.375 | 34.968 | 0.548 | 7.516 | 46.780 | 1.834 |
| Warm 1 | off | 1.014 | — | 35.646 | 36.569 | 34.411 | 0.588 | — | 38.540 | 1.544 |
| Warm 2 | off | 0.961 | — | 35.525 | 36.471 | 34.358 | 0.595 | — | 38.480 | 1.546 |
| Warm 2 | on | 0.994 | 8.567 | 36.424 | 37.594 | 35.078 | 0.569 | 7.466 | 46.960 | 1.856 |
| Warm 3 | on | 0.967 | 8.658 | 36.596 | 37.761 | 35.276 | 0.556 | 7.587 | 46.960 | 1.856 |
| Warm 3 | off | 0.990 | — | 38.118 | 39.083 | 36.898 | 0.610 | — | 40.830 | 1.546 |
| Warm median (range) | on | 0.967 (0.939–0.994) | 8.567 (8.560–8.658) | 36.424 (36.269–36.596) | 37.594 (37.375–37.761) | 35.078 (34.968–35.276) | 0.556 (0.548–0.569) | 7.516 (7.466–7.587) | 46.960 (46.780–46.960) | 1.856 (1.834–1.856) |
| Warm median (range) | off | 0.990 (0.961–1.014) | — | 35.646 (35.525–38.118) | 36.569 (36.471–39.083) | 34.411 (34.358–36.898) | 0.595 (0.588–0.610) | — | 38.540 (38.480–40.830) | 1.546 (1.544–1.546) |

| Warm pair | Reply Δ, s | AVL Δ, s | Reply Δ less AVL Δ, s | Tree CPU Δ, s | Peak RSS Δ, GiB | Saved bytes Δ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | +0.806 | +0.557 | +0.250 | +8.24 | +0.291 | +170,816 |
| 2 | +1.123 | +0.721 | +0.402 | +8.48 | +0.310 | +170,813 |
| 3 | −1.322 | −1.623 | +0.301 | +6.13 | +0.310 | +170,808 |

Differences in the second table are VSM on minus off. Their sign changes for raw reply and native AVL elapsed, so these pairs give no repeatable direction for VSM's effect on reply latency. VSM consistently increased time outside the measured native interval. It added about 0.16 MiB of stored evidence and 0.019–0.029 s of staging. Enabled output occupied about 11.78 MiB per request versus 11.62 MiB for the control, including the bound snapshot. The monitor reported two numerical workers on and one off, with at most one live AVL process per request. Mean warm process-tree CPU usage was 1.244–1.252 logical CPUs on and 1.045–1.055 off. The sampled worker-tree peak was 1.641–1.662 GiB on and about 1.369 GiB off.

Native AVL occupied 93.3–93.6% of the enabled warm reply and 94.1–94.4% of the control. Enabled VSM preparation took a warm median of 2.829 s and sweep 4.695 s. All VSM requests were below the provisional 15–30 s allowance. AVL reference reconstruction took 0.009–0.010 s on and 0.064–0.069 s off warm. The first physical load event followed service readiness by 0.002–0.003 s on and about 0.002 s off. The profile-to-reply interval was 0.547–0.597 s on and 0.271–0.284 s off. It includes remaining worker supervision and final publication. The explicit cleanup timer was under 1 ms. Publication including staging had warm medians of 0.104 s on and 0.085 s off. Warm lock delay was under 1 ms. Snapshot took 0.063–0.112 s and binding 0.868–0.923 s.

Server-startup elapsed was 0.050 s on and 0.054 s off, timed before submission. Cold on validation took 2.356 s versus 0.603 s off. The cold on request ran first, so this difference includes transient process and host caches. WSL used logical CPUs 0–7 and one math thread per worker. Host boundary load averages over one minute ranged from 0.799 to 2.412, available memory from 12.96 to 13.78 GiB, and swap use stayed near 0.265 GiB. The independent 100 ms sampler used 0.360–0.426 CPU seconds per request. Short memory peaks can escape sampling. Host-wide load cannot isolate contention on the pinned CPUs.

The service delivered VSM method status before the finned loads on the enabled arm. The VSM status event gives method counts and support status. The first live event containing a physical aerodynamic value was the AVL loads event. The critical path ran through mission validation, snapshot and binding, native AVL, its output and moment assembly, profile calculation, evidence staging and atomic publication. VSM ran alongside AVL. No enabled reply waited for VSM to finish after the profile result became ready. Timing phases overlap, and the component durations should be compared to the critical path using timestamps.

Every request reached geometry within 10 s and provisional loads within 60 s. The like-for-like cruise observations arrived 0.123 s (11.3%) earlier for geometry and 0.540 s (1.5%) earlier for loads than in the refreshed M1 capture-on warm medians. The geometry change crosses the investigation band in relative terms, but the absolute difference is small and the M2 request took a different preparation path. AVL itself took 0.531 s less. The 0.322 s difference in committed reply compares different workloads. The expanded M2 request establishes its own baseline. Preliminary CG and stability, full low-speed requirements and the complete 180–300 s routine are outside this timed roster. [Refreshed M1 capture-on timing](refresh.md).

## Planned and completed work

| Planned | Completed and verified |
| --- | --- |
| Matched direct references | The B19 cruise state agrees with refreshed M1 across both arms. AVL returned 5.89444° wing angle, 4.86756° symmetric elevon, 9.014245 N lift and approximately 0 N·m pitching moment about CG. Stock AVL drag was 0.208241 N, including 0.190923 N Trefftz drag. Per-strip force and moment evidence closes within the recorded native tolerances. M2 corrects the M1 strip-column mapping for CLnorm, cl and cd and includes CDvis and CDind in the coefficient record. Geometry, forces, trim and the coefficients both versions report agree. |
| Actual-strip profile drag | 380/380 supported strips and full modeled area coverage on every request. NeuralFoil used 251 batches and 15,311 points per request. Profile drag was 0.335441 N and the Trefftz-plus-profile subtotal was 0.526365 N. Installation, cutout, junction and other viscous omissions remain in the evidence. Tip blend and fin profile contributed 0.087164 N, included once. |
| Low-speed diagnostic | Four enabled runs completed the same nine angles from 0° to 16° at 2° spacing. Each run made 17 VSM native calls with no refinements. The 0°–6° states have full operating coverage. At 6° the bare wing produced 2.492999 N lift against 9.014231 N installed weight, with 0.220260 N drag and 0.023205 N·m pitching moment about CG. The local section limit and wing peak remain unresolved. A section-support break precedes the endpoint. Both terminal outcomes preserve cruise evidence. |
| Solver workload | Each request had one AVL invocation and one operating point with four trim iterations. There were zero retries, XFOIL calls and lifting-line attempts. On-arm NeuralFoil table preparation for VSM used 13 additional calls with 182,689 polar points. |
| Installation and unresolved work | The uncut installed mass was 0.919196 kg. CG was x = 306.494 mm and z = 7.493 mm. The motor origin was x = 394.7 mm with the thrust point and 254 mm disc at x = 427 mm. Overlap remains possible and W9 remains open pending the CAD cutout and 15 mm post-cut disc clearance. W10 stays open. The VSM result leaves W7, P1, launch speed and other mission conclusions unchanged. |

## Reproduce and replay

Use a clean Git archive of the measured commit and the [verified B19 inputs](../m0/fixtures.md). Use the pinned VSM installation and source verification from the [VSM component report](vsm.md), plus stock AVL 3.52 with SHA-256 `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a`. The bundle includes the exact benchmark and helper, protocol, mission and trace manifest. The measured revision predates the benchmark harness and frozen protocol. Before running, copy `tools/fw_m2_accumulated_benchmark.py` and `docs/studies/fw-integration/m2/accumulated-protocol.md` into the archived source tree from the release checkout or extracted evidence bundle, keeping their relative paths. The manifest binds the source file, fixture, dependency and solver identities.

```sh
uv sync --frozen --all-extras
export PYTHONPATH="src:.:$VSM_TARGET"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 MKL_NUM_THREADS=1
export NUMBA_NUM_THREADS=1 BLIS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 NUMEXPR_NUM_THREADS=1
taskset -c 0-7 .venv/bin/python tools/fw_m2_accumulated_benchmark.py \
  "$B19_INPUTS" "$AVL" "$FRESH_OUTPUT_DIRECTORY" \
  docs/studies/fw-integration/m2/accumulated-protocol.md \
  docs/studies/fw-integration/m0/plan-b19.json \
  9b95875c79dab277daeb6aa4ade9e1be19733103
```

The [evidence bundle](accumulated-evidence.tar.gz) has SHA-256 `0a96a47aae9901a934463737ef54c8df3f01c50ba2c349350b57714b52a0a58c`. It contains all eight committed runs with hashed pages, raw AVL artifacts and snapshots. Export deduplicates identical files with hard links. The [offline verification result](accumulated-replay.json) records each run, storage, the drag budget and VSM lift curve. Verification recovered all 380 native, moment and profile rows on each run and all nine VSM samples and 576 VSM panel rows per enabled run without invoking solvers.

```sh
PYTHONPATH=src:tools .venv/bin/python tools/fw_m2_accumulated_replay.py verify \
  docs/studies/fw-integration/m2/accumulated-evidence.tar.gz \
  0a96a47aae9901a934463737ef54c8df3f01c50ba2c349350b57714b52a0a58c \
  docs/studies/fw-integration/m1/benchmark-replay.json
```
