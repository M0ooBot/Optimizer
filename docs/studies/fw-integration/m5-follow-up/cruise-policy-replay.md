# Earlier cruise dispatch replay

This replay uses the four sealed campaign02 promoted-stock traces. It retains their measured job durations, dependencies, worker capacity and memory charges. The replay excludes native execution and models only dispatch, so the estimates cannot establish a runtime gain.

| Sample | Stock complete CG (s) | Earlier cruise complete CG (s) | Stock receipt (s) | Earlier cruise receipt (s) |
|---|---:|---:|---:|---:|
| Cold | 300.61 | 301.52 | 694.68 | 690.86 |
| Warm 1 | 315.77 | 307.78 | 707.89 | 707.86 |
| Warm 2 | 306.88 | 307.07 | 710.82 | 713.83 |
| Warm 3 | 318.40 | 309.86 | 714.19 | 710.78 |

All ten non-opening cruise parents entered service earlier on all four traces. The longest waits fell from 237–253 s to 140–145 s. Opening work retained precedence. The maximum promotion streak with fitting non-CG work ready was three in each replay with earlier cruise dispatch. See the JSON for the launch completion, last grid, flow5 and per-parent observations. The full CG estimate exceeds the 90 s target throughout.

From the checkout root, point the four folder arguments at the original promoted campaign02 samples in cold and warm order.

```bash
python -m tools.fw_m5_priority_replay --cruise-study \
  --verify docs/studies/fw-integration/m5-follow-up/cruise-policy-replay.json \
  /path/to/campaign02/{cold,warm-1,warm-2,warm-3}-immediate-alias-promoted-cg
```
