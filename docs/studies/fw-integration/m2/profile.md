# M2 direct NeuralFoil profile drag

14 December 2026 · [Frozen protocol](profile-protocol.md) · [Numerical replay, gzip JSON](profile-replay.json.gz)

The stock AVL 3.52, finned B19 12 m/s cruise observation supports profile drag on all 380 strips. The modeled drag sum is **0.526365 N**, combining **0.335441 N** profile and **0.190923 N** Trefftz induced drag. The profile computation took **0.552 s** at the warm median after AVL loads and geometry were available. This is the incremental cost of one fixed-speed profile calculation. [Original drag study](../../fw-drag-b/README.md)

| Numerical case | Coverage | NeuralFoil batches | Sampled polar points | First/warm median, s |
|---|---:|---:|---:|---:|
| Direct M2 finned B19 at Mach 0.03496 | 380/380 | 251 | 15,311 | 0.602 / 0.552 |
| Frozen Study 2 B19 starboard parity at Mach 0 | 190/190 | 190 | 11,590 | 0.421 / 0.419 |
| Measured clean MH45 parity at Mach 0 | 40/40 | 1 | 549 | 0.007 / 0.005 |

The direct warm medians were 0.162 s for preparation, 0.385 s for NeuralFoil and matching, and 0.0040 s for assembly. One-time fixture binding and AVL evidence recovery took 3.55 s separately. The timing included no new AVL invocation, XFOIL, or lifting-line computation. Batches share exact effective contour, Reynolds number and Mach queries within the call. The matcher uses each side's own lift demand and distinguishes signed controls. A separate signed-control test evaluates a deflected contour independently and checks the matched drag against the assembled result. [Replay](../../../../tools/fw_m2_profile_replay.py) · [Tests](../../../../tests/test_fw_successor_profile.py)

The M1 load field labels shifted three machine-readable STRP coefficients by one column. M2 verifies that loaded local lift, perpendicular lift and drag match the raw STRP entries and uses local `cl`, consistent with the Study 2 section-drag convention. Native force closure uses the independent FSB strip forces. The corrected production loads were recovered from the original raw cruise outputs. The separate Study 2 comparison retains the original inboard-rib hinge fraction and matched every archived drag coefficient bit-for-bit and reproduced the mirrored reference of 0.334209 N. The M2 power-off cruise uses its own directly solved demands, both sides and actual freestream Mach. [Original 190-strip results](../../fw-drag-b/results.json)

The direct cruise **0.087164 N** tip-blend and fin subtotal is already included in profile drag. The two-sided integrated area was 0.336406 m². Withholding the right deflected strip 132 left 379/380 strips and 99.284% area coverage. All other rows reproduced. The known subset sum was 0.332859 N and the complete profile, total and dependent power basis were unavailable. The modeled budget omits installation parasite drag, interference, slipstream, junction effects, surface roughness, gaps, separated-flow drag and the future CAD cutout. [Numerical replay](profile-replay.json.gz)

### Strip-local hinge mapping

The direct M2 profile computation interpolates the straight hinge's chordwise distance between rib stations and divides by the local chord. It uses the exported end fraction at the boundary of the last active interval. At the same direct AVL state, applying this mapping changed the hinge position on 20 deflected strips by at most 0.0000538 chord and reduced the modeled profile sum by 0.000000952 N relative to the earlier inboard-rib convention. The largest strip Cd difference was 0.00000144. The direct case kept coverage on all 380 strips. [Earlier inboard-rib calculation](profile-inboard-reference.json.gz)

### Clean MH45 accuracy

All 40 matched predictions reproduced the independently archived values. Six of ten cruise points met the per-point 15% drag target. The mean absolute relative error was 11.65%, and the four misses underpredicted measured drag. At the direct cruise condition, 18 strips at or below Re 101,100 contributed 3.99% of the modeled profile drag. Geometry, smoothness and control differences limit transfer of this tunnel comparison to the wing. [Measured comparisons](../../fw-drag-b/README.md#accuracy-limit)

| Measured Reynolds number | Measured Cl | Measured Cd | Predicted Cd | Signed error |
|---:|---:|---:|---:|---:|
| 60,900 | 0.389 | 0.0283 | 0.021632 | −23.56% |
| 60,900 | 0.534 | 0.0296 | 0.023100 | −21.96% |
| 101,100 | 0.220 | 0.0165 | 0.013943 | −15.50% |
| 101,100 | 0.338 | 0.0187 | 0.014621 | −21.81% |

### Frozen 8 m/s launch states

| Lookup and state | Profile coverage, right side | Axial balance or excess |
|---|---:|---:|
| Original −7° to +8°, full thrust at 15° flight path | 189/190 | Unresolved |
| Original −7° to +8°, independent steady 15° climb | 190/190 | −0.00459 N at 2.916 N thrust |
| Original −7° to +8°, original level attempt | 188/190, archived | Unresolved |
| +9° sensitivity, same full-thrust state | 190/190 | +4.18746 N |
| +9° sensitivity, separate corrected level state | 190/190, archived | −0.00377 N at 0.600 N thrust |

The launch replay retains the historical inboard-rib hinge convention. The paired full-thrust gaps are at ±244.53 mm. Local AVL Cl 0.72266 exceeds the primary table endpoint of 0.71097. A fresh primary calculation after the wider lookup reproduces the gap. The original steady climb preserves the historical equilibrium tolerances of 0.003 N normal, 0.0003 N m pitch and 0.01 N axial. The separate +9° level state and six roll checks retain the original sensitivity source identities. This replay makes no new launch trim or roll call. [Launch evidence](../../fw-launch-b/README.md#the-8-ms-lookup-gap) · [Corrected level state](../../fw-launch-b/window-results.json) · [Corrected roll checks](../../fw-launch-b/window-roll.json)

### Reproduction

Use the verified frozen B19 design and a Study 2 checkout at `a78b47fb`. Extract `first/` from the [stock AVL evidence archive](avl-evidence.tar.gz) and set `STOCK_CRUISE_CAPTURE` to that directory. In WSL, run from the M2 repository root. The replay records input SHA-256 identities and requires parity with the original AeroSandbox 4.2.10, NeuralFoil 0.3.3, NumPy 2.4.6 and SciPy 1.18.0 environment.

```sh
export PYTHONPATH=src:. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
taskset -c 20-23 python tools/fw_m2_profile_replay.py \
   "$B19_DESIGN" "$STOCK_CRUISE_CAPTURE" "$STUDY2" /tmp/fw-m2-profile.json
```
