# FX 63-137 full-size wing replay

VSM reproduces the archived rib-aligned run for the 88.9 mm chord by 355.6 mm span CHK-STD-1 wing. Both repeats attempted all 52 states. All states converged and 41 passed the original final lookup and confidence screen. All statuses match the archived run. Absolute coefficient changes from the archive are below 5 × 10⁻¹⁵. The result uses the independent Appendix A geometry check and remains a retrospective benchmark. [Geometry audit](../fx_geometry/README.md) · [Archive parity](replay/replay-vs-archive.csv) · [Cold/warm parity](replay/replay-vs-warm.csv)

| Re | Branch | VSM attached CL MAE | Frozen LL | Frozen AVL | VSM high-angle lift support |
|---|---|---:|---:|---:|---:|
| 80,000 | Ascending | 0.11091 | 0.223 | 0.468 | 6/6 |
| 80,000 | Descending | 0.11213 | 0.224 | 0.470 | 1/6 |
| 100,000 | Ascending | 0.01815 | 0.086 | 0.279 | 6/6 |
| 100,000 | Descending | 0.01397 | 0.088 | 0.281 | 0/6 |

Every branch has five supported attached angles. VSM improves on the archived LL and AVL lift scores on those matched points. It meets the proposed 0.05 CL MAE target at 100k and misses it at 80k. The mean bias over both measured branches is +0.112 at 80k and −0.012 at 100k. Worst magnitude is 0.209 and 0.050 respectively. LL and AVL each reuse one independent solution on both measured branches. VSM carries a fresh circulation trajectory for each direction. At 4°, VSM captures part of the measured Reynolds response. [Scores by direction and regime](replay/fx-scores.csv) · [Paired scores](replay/fx-paired.csv) · [Point residuals](replay/fx-points.csv)

Matched-lift drag remains diagnostic. At 80k, VSM CD MAE is 0.03102 and LL is 0.02985 on the same ten pairs. At 100k, VSM CD MAE is 0.01012 and LL is 0.0076 on eight common points. Raw induced-only AVL drag is excluded. VSM reproduces the positive attached pitch slope sign at both Reynolds numbers. Its dCm/dCL is about 0.00554 and 0.00422, compared with measured 0.031–0.035 and 0.040–0.054. Its attached Cm MAE is 0.0414 and 0.0472. [Matched-lift drag comparison](replay/fx-drag-paired-with-ll.csv) · [Common-point moment slopes](replay/fx-moment-slopes.csv)

The 80k tunnel curve ends near a plateau on the locked grid. At 100k, the measured sampled maxima are bounded at CL 1.576 at 18° ascending and 1.464 at 14° descending. No VSM branch has a bounded sampled maximum. The 100k ascending VSM value at 20° is still rising to 1.539, and the largest supported descending sample at 8° lacks its adjacent higher-angle flank. Both 100k LL peaks at 10° miss the two proposed peak targets. Prediction differences by direction do not establish physical hysteresis. The oil-flow figure at Re 90k and 9° depicts local features at one distinct condition. The benchmark cannot establish measured first-separation span, progression across the two branches, trim deflection or control authority. [Peak validity and discrepancies](replay/fx-peaks.csv) · [Measurement source and digitization](../../fw3-issue-28/tunnel/README.md#p02--uiuc-rectangular-fx-63-137-wing)

![FX bench replay at 80k and 100k, measured force and moments and screened solver states](replay/fx-replay.png)

## Scope and replay

Use the [pinned original requirements](../../fw3-issue-28/adapters/README.md#replay) with the repository's psutil and openpyxl dependencies. Preserve the archived native LL and AVL files and the nominal physical references. The cold run starts a new Python process with any existing installed JIT disk cache. The warm repeat rebuilds the polar table in that process. Cold preparation and first write total 10.88 s from module startup. The first complete solve and write pass is 8.4 s after module imports and geometry preparation, versus 5.9 s on the warm pass. Peak working set is 336.9 MiB, with one process and one math thread. The archived native timings use a different run environment and accounting basis. [Input hashes, versions and timing](replay/timing.json) · [Installed solver build verification](build-provenance.json)

```powershell
$env:PYTHONPATH = 'src'
& $py -m tools.fw_study_1.fx.run --output $env:TEMP/fx-benchmark
& $py -m unittest tools.fw_study_1.fx.test_fx
```

[Cold raw states and strips](replay/vsm-cold-raw.jsonl.gz) · [Warm raw states and strips](replay/vsm-warm-raw.jsonl.gz) · [Geometry perturbation and scoring protocol](../fx_geometry/G05-G06-PROTOCOL.md)
