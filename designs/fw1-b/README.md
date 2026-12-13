# FW1 B · B06 CG scan replay

**B06 failed six mandatory checks.** The optimizer found no passing centre of gravity across the installed pack range. The 1.204 m projected span includes both capped fins and meets the 1.30 m limit. The light export leaves CAD fit, spar clearance and skin fidelity open. The sampled spar engages only 3.09 mm of the required 30 mm.

[Full saved evaluation](flying-wing-1/runs/evaluation-cfbdc213877d4857a1a080f7148207c1/result.json) · [W1–W12 and stall estimates](flying-wing-1/runs/evaluation-cfbdc213877d4857a1a080f7148207c1/b06-checks.md) · [Six-propeller screen](flying-wing-1/runs/evaluation-cfbdc213877d4857a1a080f7148207c1/propellers.csv) · [Performance issue #24](https://github.com/M0ooBot/Optimizer/issues/24)

## Measured baseline

| Measurement | B06 |
| --- | ---: |
| Optimizer wall time | 8,021.29 s |
| CG scan, inclusive | 7,773.19 s (96.9% of wall time) |
| Shared CG interval from the nose | 238.851–246.177 mm |
| Distinct CG stations | 17 |
| Power-off/on pairs | 306 (18 per station) |
| AVL calls across the entire evaluation | 4,881 |
| CPU ceiling / peak concurrent workers | 18 / 12 |

The CG scan overlapped other tasks. Subtracting its inclusive time from the total does not predict the savings from a faster scan. The [earlier benchmark](../../docs/FW_C5_EVALUATION.md#full-stock-replays) had no common interval and ran no station trims. Some preliminary screening overlapped the first minutes of this run. Use a same-device baseline for speed comparisons.

The saved record contains the 16 nominal trims and eight full-throttle cases. Automatic mode skipped the optional lifting-line pitch comparison for this light export. The expected warm stall speed was 8.789 m/s. First stall occurred at 79.1% of semispan against a 60% limit. The aft CG case reached −12.01% static margin, and the worst pitch trim left just 4.72° for roll. Yaw stiffness and Dutch roll damping also failed.

The CSV is a separate calculation using B06 forward-pack speeds and drag. It adjusts for propeller mass and estimates the CG shift. The 8×4 uses an APC proxy. The Z blades use predecessor data. Values above the table range use the study's hold-top-Re policy. The duty columns cover a fresh pack at 20 °C static and 0 °C launch. The lowR columns use the lower motor resistance estimate. The min column is estimated cruise endurance in minutes. W10 remains open and launch speed failed on both days.

## Reproduce from the repository root

Use Python 3.12 and stock AVL 3.52 on PATH. See [AVL setup](../../docs/MVP_SPIKE_AVL.md). Run in a clean checkout. The command writes the full MCP timing record to b06-timing.jsonl and the native evaluation to flying-wing-1/runs/ under this directory. Use a separate output file per build. The benchmark requests detailed output for profiling.

```sh
uv sync --locked --extra mcp --extra cad
avl_path=$(command -v avl) && echo "$avl_path" || exit 1
uv run --locked --extra mcp --extra cad python tools/benchmark_mvp.py \
  designs/fw1-b data/catalog flying-wing-1 b06 b06-timing.jsonl \
  --repeats 1 --cpu-limit 18 --pitch-cross-check auto --timeout-minutes 480
```

The nested design root keeps the schema's flying-wing-1 identifier separate from other studies. The 71-file light bundle is ready to read. Replay needs neither Wing Builder nor the original vendor STEP files. Preserve the workbook and geometry bytes. The catalog comes from this Optimizer commit.

| Input | Version or digest |
| --- | --- |
| Optimizer base | 8df8db36d5e9518bb0b888ee623b2bcad8de4622 |
| Wing Builder tol-floor-0p01mm | 06946dcab3d137175d2a87506b2701c41cf45dd1 |
| Airfoil Converter | d77bbdf45a8c0aa92efbc2a3d3007cfe4f904105 |
| Stock AVL on the original WSL2 host | fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a |
| candidate.json SHA-256 | a27f20f31ffdd8af9959c35631270acd795d107455a33374903351dfe0a6773d |
| workbook.xlsx SHA-256 | 937e65bfa54eb0bcdd8c8ce2026ab02ba48097291d56019d429c2674b6421812 |
| intent.yaml SHA-256 | 68b6d88d2a02881855e626bd41e98c430791bf553d0c0ab2217af9a18602374b |

To regenerate the design, use [B06 parameters](b06.parameters.json) with Wing Builder fw_create_candidate, revision b06, then fw_export_candidate in light mode with source and output revision b06 in a fresh study and export directory. Use the packaged workbook and the repository catalog. The 12 m/s cruise case gives lift margin above the 8 m/s stall target. The 16 m/s case checks trim at higher dynamic pressure.

## Compare a new timing record

The saved native result has SHA-256 `c6346fcc2fb3d31ad9be43886a23dd17b84513c95861bd7e97970f159dbb823c`. The workbook, intent and geometry are in the parent design directory. Audit the replay against it from the repository root. Use the model-change flag only when comparing a changed solver implementation.

```sh
uv run --locked --extra mcp --extra cad python tools/benchmark_mvp.py audit \
  --compare-to designs/fw1-b/flying-wing-1/runs/evaluation-cfbdc213877d4857a1a080f7148207c1/result.json \
  b06-timing.jsonl
```

Check the distinct `cg_mm` labels and calls under `runtime.stages` for `cg_station_pair`, plus the `cg_scan` elapsed time. An open CG result alone does not establish equivalent coverage.
