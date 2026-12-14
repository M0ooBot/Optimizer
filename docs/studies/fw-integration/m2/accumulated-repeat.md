# M2 accumulated timing repeat

The repeat ran a second complete B19 block under the [frozen repeat protocol](accumulated-repeat-protocol.md) with the same fixtures, mission, solver build, capture, request order and CPU limits as the [initial benchmark](accumulated.md). It measured `e7e2b061bba323207ed048b5e377830ce7226530` after lifecycle hardening. The initial block measured `9b95875c79dab277daeb6aa4ade9e1be19733103`. Later validation and fixed-polar controls have their own evidence.

## Measured results

| Request | VSM | Geometry, s | VSM status, s | Loads, s | Reply, s | AVL, s | Profile, s | VSM, s | CPU, s | RSS, GiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| cold | on | 3.795 | 12.357 | 38.033 | 39.294 | 33.932 | 0.568 | 8.545 | 49.630 | 1.829 |
| cold | off | 1.805 | — | 38.261 | 39.296 | 36.208 | 0.570 | — | 41.320 | 1.536 |
| warm-1 | on | 1.100 | 8.889 | 39.639 | 40.820 | 38.222 | 0.596 | 7.772 | 50.570 | 1.855 |
| warm-1 | off | 1.036 | — | 39.865 | 40.828 | 38.611 | 0.585 | — | 43.130 | 1.544 |
| warm-2 | off | 0.988 | — | 41.207 | 42.201 | 40.011 | 0.606 | — | 44.440 | 1.545 |
| warm-2 | on | 1.139 | 8.965 | 41.963 | 43.150 | 40.524 | 0.569 | 7.805 | 52.650 | 1.836 |
| warm-3 | on | 1.156 | 9.049 | 41.107 | 42.360 | 39.655 | 0.625 | 7.873 | 52.250 | 1.856 |
| warm-3 | off | 0.991 | — | 39.374 | 40.383 | 38.163 | 0.620 | — | 42.610 | 1.546 |
| Warm median (range) | on | 1.139 (1.100–1.156) | 8.965 (8.889–9.049) | 41.107 (39.639–41.963) | 42.360 (40.820–43.150) | 39.655 (38.222–40.524) | 0.596 (0.569–0.625) | 7.805 (7.772–7.873) | 52.250 (50.570–52.650) | 1.855 (1.836–1.856) |
| Warm median (range) | off | 0.991 (0.988–1.036) | — | 39.865 (39.374–41.207) | 40.828 (40.383–42.201) | 38.611 (38.163–40.011) | 0.606 (0.585–0.620) | — | 43.130 (42.610–44.440) | 1.545 (1.544–1.546) |

| Warm pair | Reply Δ, s | AVL Δ, s | Outside AVL Δ, s | CPU Δ, s | RSS Δ, GiB | Saved bytes Δ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| warm-1 | -0.008 | -0.389 | +0.381 | +7.440 | +0.311 | +171,139 |
| warm-2 | +0.949 | +0.513 | +0.436 | +8.210 | +0.290 | +171,134 |
| warm-3 | +1.977 | +1.491 | +0.486 | +9.640 | +0.311 | +171,139 |


The pairs are VSM on minus off. Final reply changed by −0.008, +0.949 and +1.977 s. Across the first and repeat blocks, reply latency moved in both directions. The native interval explains much of that variation. In all six warm pairs, the elapsed time outside the measured AVL interval increased with the sweep enabled. The repeat added 0.381–0.486 s outside AVL, 7.44–9.64 CPU seconds, 0.290–0.311 GiB of sampled process-tree RSS and 171,134–171,139 bytes of stored evidence.

Enabled VSM took a warm median of 7.805 s, with median preparation of 2.924 s and sweep of 4.911 s. VSM status reached the client before the first direct cruise loads in all eight enabled requests across the two blocks. The B19 cruise AVL and subsequent profile work stayed on the critical path. Native AVL took 93.6–93.9% of the enabled warm reply and 94.5–94.8% of the control. Warm evidence staging had medians of 0.046 s on and 0.028 s off. Publication including staging had medians of 0.109 s and 0.084 s. The warm sampler consumed 0.428–0.461 CPU seconds on and tracked mean tree CPU usage of 1.220–1.239 logical CPUs. Startup before submission was about 0.05 s on and 0.06 s off.

On the repeat, all geometry and provisional direct cruise loads met the 10 s and 60 s targets. The repeat's warm enabled reply median was 42.360 s versus 37.594 s in the initial block. The corresponding AVL medians were 39.655 s and 35.078 s. The two revisions ran at different times under different host load. Isolated integration tests on CPUs 8–23 overlapped the early repeat requests. Boundary one-minute load ran from 2.14 to 6.83 versus 0.80–2.41 initially. Available memory was 10.59–12.74 GiB, with swap at 0.265 GiB. This comparison measures run-to-run variability alongside changed runtime and host conditions. It establishes no causal latency change from the lifecycle hardening or a timing result for the complete routine.

## Offline audit and reproduction

Use a fresh WSL Git archive of `e7e2b061bba323207ed048b5e377830ce7226530` and the [dependency and fixture setup](accumulated.md#reproduce-and-replay). The measured revision includes the harness and predates the frozen repeat protocol. Set `RELEASE_CHECKOUT` to the absolute path of the release checkout or of the extracted repeat evidence bundle, which both contain the protocol at the path below. The harness creates `FRESH_OUTPUT_DIRECTORY`, so direct stdout and stderr to files alongside that directory.

```sh
taskset -c 0-7 .venv/bin/python tools/fw_m2_accumulated_benchmark.py \
  "$B19_INPUTS" "$AVL" "$FRESH_OUTPUT_DIRECTORY" \
  "$RELEASE_CHECKOUT/docs/studies/fw-integration/m2/accumulated-repeat-protocol.md" \
  docs/studies/fw-integration/m0/plan-b19.json \
  e7e2b061bba323207ed048b5e377830ce7226530 \
  > "$FRESH_OUTPUT_DIRECTORY.stdout" 2> "$FRESH_OUTPUT_DIRECTORY.stderr"
```

The solve clock ends at client receipt after publication. Export, hashing and offline validation run afterward.

The [repeat archive](accumulated-repeat-evidence.tar.gz) retains all eight committed runs, both process streams, the protocol, the exact harness, the mission and source subsets from both revisions. Its SHA-256 is `306fa521229cdf3892c4593582cf2c83952c32ce258333419bc04792d3f9980f`. The original evidence archive is unchanged. The [audit output](accumulated-repeat-audit.json) re-derives each timing row, warm median and range, pair difference and saved bytes from the committed records and live client trace. It verifies the source bytes and lock against the pinned Git archives, both arm bindings, VSM source and installed package versions, event order and provisional content, ready-to-receipt timing, staged and committed clock arithmetic, and process-tree resource figures. Each resource sampler's CPU and RSS remain independently sampled values.

```sh
PYTHONPATH=src:tools .venv/bin/python tools/fw_m2_accumulated_audit.py verify \
  docs/studies/fw-integration/m2/accumulated-evidence.tar.gz \
  docs/studies/fw-integration/m2/accumulated-repeat-evidence.tar.gz \
  306fa521229cdf3892c4593582cf2c83952c32ce258333419bc04792d3f9980f \
  docs/studies/fw-integration/m1/benchmark-replay.json
```

Add `--markdown` to regenerate timing tables for both blocks. The replay invokes zero solvers. All requests preserved the finned cruise and profile result, and each enabled request retained the same nine-point bare-neutral curve with four fully supported operating states. The B19 local limit and wing peak remain open. A separate [fixed-polar control](wing-peak.md) qualified a native wing peak for its own geometry and flow setup. W7, W9, W10 and routine adoption remain open.
