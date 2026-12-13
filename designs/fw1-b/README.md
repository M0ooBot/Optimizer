# FW1 B · B06 CG scan replay

B06 is the first evaluated shape in the independent FW1 B study. This snapshot captures the inputs while the run is in progress. The 1.204 m projected span includes both capped fins. W1 limits span to 1.30 m. The design tests a shorter span and smaller fins to reduce mass. The sampled fin print check found a fit. The light spar estimate flags short socket engagement (about 3.1 mm against 30 mm). No build or flight verdict is claimed.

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

## Profile the CG scan

The installed CG travel intervals overlap at approximately 238.85–246.18 mm from the centre nose. At 0.5 mm spacing this schedules 17 grid stations if the scan completes without an early exit. Boundary refinement can add more. Inspect cg_scan, cg_station, solved AVL states, trim cases and the recommended CG evidence. An open CG verdict can still involve an expensive scan. Check the actual station work before comparing timings. The [earlier benchmark](../../docs/FW_C5_EVALUATION.md#where-the-time-went) had no common interval.
