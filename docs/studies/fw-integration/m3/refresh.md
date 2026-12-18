# M2 workload on the M3 starting revision

The standard comparison used a clean Git archive of `f70728d37383ebdd43f738e96f16a53393c40ead`, default Python bytecode settings, stock AVL 3.52 and the unchanged M2 workload. The harness ran one cold on/off pair and three warm pairs in alternating order on CPUs 0–7 with one numerical library thread per worker. The finned 12 m/s cruise ran in both arms. The on arm also ran the bare neutral 8 m/s VSM diagnostic. [M2 protocol](../m2/accumulated-protocol.md)

| Request | VSM | Geometry, s | VSM status, s | Loads, s | Reply, s | AVL, s | Profile, s | VSM work, s | Tree CPU, s | RSS, GiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| cold | on | 3.441 | 11.579 | 46.455 | 47.742 | 42.728 | 0.576 | 8.114 | 58.020 | 1.832 |
| cold | off | 1.715 | — | 42.325 | 43.328 | 40.371 | 0.599 | — | 45.700 | 1.539 |
| warm-1 | on | 1.095 | 8.924 | 43.065 | 44.406 | 41.632 | 0.591 | 7.811 | 54.250 | 1.858 |
| warm-1 | off | 1.079 | — | 46.488 | 47.498 | 45.188 | 0.614 | — | 50.140 | 1.547 |
| warm-2 | off | 1.035 | — | 45.328 | 46.334 | 44.078 | 0.588 | — | 48.850 | 1.549 |
| warm-2 | on | 1.061 | 8.841 | 44.112 | 45.252 | 42.771 | 0.557 | 7.752 | 55.090 | 1.859 |
| warm-3 | on | 1.041 | 8.892 | 45.152 | 46.418 | 43.824 | 0.574 | 7.832 | 56.510 | 1.860 |
| warm-3 | off | 1.065 | — | 45.461 | 46.453 | 44.170 | 0.602 | — | 48.850 | 1.549 |

The standard warm reply medians were 45.252 s enabled and 46.453 s disabled. The earlier matched blocks measured 37.594 and 36.569 s initially and 42.360 and 40.828 s in the repeat. The corresponding enabled warm AVL medians were 42.771, 35.078 and 39.655 s. In the standard refresh, enabled-minus-disabled warm reply differences were −3.092, −1.082 and −0.036 s. Time outside the measured AVL interval increased by 0.225–0.465 s in the same pairs. The enabled arm also used 4.11–7.66 extra CPU seconds, about 0.31 GiB extra sampled process-tree RSS and 171,125–171,161 extra saved bytes. All geometry arrived within 10 s and loads within 60 s. Server startup before cold submission took 0.049 s with VSM enabled and 0.056 s with it disabled. [Original comparison](../m2/accumulated-repeat.md)

Against the M2 repeat, the standard refresh had a +6.83% enabled warm reply change, which falls in the Stage 8 review band, and +13.78% disabled, which falls in the investigation and justification band. The enabled/disabled AVL medians increased by 3.116/5.559 s, while the separately computed medians outside AVL moved by −0.033/+0.066 s. This locates the observed differences chiefly within the AVL interval. The earlier repeat and standard block had different host conditions, and the two earlier same-revision runs showed substantial timing spread. The measured changes do not establish a causal runtime regression or support adoption. [Stage 8 thresholds](../../../FW_SOLVER_ARCHITECTURE.md#8-measure-performance-from-the-first-working-component)

Host one-minute load at the standard request boundaries was 2.35–4.28, available memory 9.60–13.44 GiB, and swap usage 1.28 GiB. Two earlier runs on the same revision used `PYTHONDONTWRITEBYTECODE=1` and measured enabled/disabled warm reply medians of 38.557/38.244 s and 42.979/47.358 s. The second overlapped higher memory pressure with available memory down to 5.75 GiB. Their enabled/disabled server startups were 0.073/0.072 s and 0.082/0.066 s. Both runs are retained for context. The overlap in individual timings and the spread across same-revision blocks limit causal interpretation. The standard comparison only covers the M2 workload. Expanded M3 timing and full-routine performance need their own evidence. [First earlier block](refresh-nocache-1.tar.gz) · [Second earlier block](refresh-nocache-2.tar.gz)

The offline audit verified all 32 frozen M2 artifacts and reproduced the earlier two-block audit byte for byte. All 24 refreshed requests agreed with the archived M2 cruise drag budget. All 12 enabled requests also reproduced the nine-point VSM curve, with support through 6°, 17 native solves, zero refinements and both stall events unresolved. The audit checks Git source and lock hashes, inputs, per-arm startup timings, event chronology, committed curves and raw artifacts, force and moment closure, and process-tree measurements. It invokes zero solvers. [Standard archive](refresh-evidence.tar.gz) · [Exact source subset](refresh-source.tar.gz) · [Standard stdout](refresh-standard.stdout) · [Standard stderr](refresh-standard.stderr) · [Audit output](refresh-replay.json)

```sh
PYTHONPATH=src:.:tools python tools/fw_m3_history_refresh.py /tmp/refresh-replay.json
```
