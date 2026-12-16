# B06 candidate measurements

**Reject the reduced configuration for equivalent decisions.** Across the cold pair and three alternating warm pairs, the same six roll settings changed support and eight governor entries changed. The check for `design-high.launch.initial.level` also differed. All pairs show 17 nonzero pitch sign reversals. Direct remains a separate reference. Both arms missed complete CG and delivery.

[Registration](../../candidate/README.md) · [Audit with exact signed values](report.json) · [Case and file detail](details.jsonl.gz) · [Delivery phases](attribution.json) · [Requests and previews](handoff/manifest.json) · [Disk](disk.jsonl.gz) · [Observer close](tree-end.json)

## Observed client receipts

Actual order, seconds from submission. The last case and commit columns record progress received by the client. The staging column is a separate internal duration included in delivery. The final column is the structured response after commitment. No supported low-speed milestone was recorded. Provisional CG was retracted. All geometry and initial aerodynamic receipts met 10 s and 60 s respectively.

| Pair | Arm | Geometry | Aero | Launch | Provisional CG | Complete CG | Last case | Staging | Commit | Final |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Cold | R | 8.09 | 26.29 | 28.30 | 41.67 | 454.68 | 476.07 | 878.72 | 1,357.00 | 1,359.95 |
| Cold | D | 6.96 | 24.57 | 42.14 | 39.81 | 678.24 | 738.51 | 1,375.95 | 2,116.71 | 2,118.27 |
| Warm 1 | D | 7.95 | 26.49 | 43.94 | 41.63 | 678.65 | 738.20 | 1,377.35 | 2,117.07 | 2,118.65 |
| Warm 1 | R | 7.90 | 26.91 | 28.90 | 41.84 | 448.82 | 470.31 | 877.19 | 1,348.56 | 1,349.98 |
| Warm 2 | R | 8.13 | 26.63 | 28.67 | 41.99 | 448.14 | 469.29 | 870.53 | 1,341.99 | 1,343.41 |
| Warm 2 | D | 7.42 | 25.38 | 42.65 | 40.18 | 670.90 | 728.88 | 1,351.15 | 2,082.24 | 2,083.78 |
| Warm 3 | D | 8.61 | 27.13 | 44.44 | 42.15 | 680.71 | 736.23 | 1,354.42 | 2,091.91 | 2,093.27 |
| Warm 3 | R | 8.58 | 27.64 | 29.57 | 42.65 | 443.25 | 464.27 | 870.42 | 1,336.78 | 1,338.24 |

The median warm CG miss was 588.65 s for D and 358.14 s for R. Median delivery exceeded 300 s by 1,793.27 s and 1,043.41 s respectively. Median paired changes of −33.87% for complete CG and −36.07% for final receipt warrant review. Both the native work and retained evidence changed, and the last accounted case already exceeded 300 s on every request. No qualifying warm pairs.

## Numerical work

Each arm accounted for 159 entries with 141 dispatches. Both ran 15 VSM calls and preserved both ineligible flow5 translations without a flow5 process. D started and reaped 236 AVL processes, R 144. D used 110 electrical solves and 363 trim iterations, R 95 and 341. R also used 57 powered prediction direct checks. There were no native retries or reuses. The per-pair reconciliation in the audit records the additional prediction work.

D dispatched 48 signed roll settings. R dispatched 42 and retained six estimates. Two settings per arm stopped at a travel precheck, leaving 46 versus 40 roll AVL starts. R published 80, 80, 86 and 80 estimates in chronological order and retracted 74, 74, 80 and 74 respectively.

Of 94 missing metric comparisons per pair, 54 lacked a value on both sides, 28 lacked a launch value in R, and six lacked each of a direct roll margin in R and an estimated roll margin in D. See the [launch and roll analysis](LAUNCH_ROLL.md) for the prechecks, seed gaps and changed governors. Of the other comparisons, 803 were within bounds and 1,165 were compared without a declared tolerance. In 155 matched physical cases, the 17 changed pitch signs are duplicated in body-axis Y moment, for 34 fields per pair. Absolute changes in the first pair span 3.51 × 10⁻⁶ to 1.86 × 10⁻⁴ N·m. The audit retains full precision, reference points, axes, units, checks and governing cases.

## Resource observations

Five workers and eight CPU slots. Peak sampled tree RSS was 7,651.76 MiB, leaving 4,636.24 MiB before unused claims. No continuous claim-adjusted headroom was available. All tracked processes disappeared. The 30 s disk observer recorded a combined peak of 5,356,441,600 allocated bytes. The eight published records retained 4,946,657,280 allocated bytes. D wrote 2,279 files per run and R wrote 1,581. These are observations from the registered 9p/exFAT path.

The decoded details SHA-256 is `30410a5ed6c80422dc7eef29c9342a3502061295157bb0b9a47166bcc2c466c1`. The original resource stream digest is `31cc288e49e9c2dcd513e07dd493e0e3b7fbc425c931fda1aaa35cf80974fc92`. The [exchange procedure](../SAVED_RESULT_EXCHANGE.md) keeps the original path-bearing records outside Git.
