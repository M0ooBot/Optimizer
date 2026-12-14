# Retrospective wing measurements

The three methods disagree with much of the measured S8036 taper response, including some signs. The small accepted change to the reconstructed planform does not change those signs. This study has one correlated taper experiment and unresolved pointwise total uncertainty. It does not establish directional reliability for wing design changes. [Frozen study protocol](../PROTOCOL.md) · [Matched taper directions](summary/s8036-pair-directions.csv)

## True-size FX 63-137

The archived [G01–G06 geometry audit and matched variants](../../fw-study-1/fx_geometry/README.md) already compare the specified Appendix A section, Solver shapes and native planforms at the true 88.9 mm chord. No specimen metrology was available. The conditional tolerance-sized shape perturbations, nominal tip hypothesis and 6/7 sensitivity do not explain the VSM Re 80k error or produce a bounded VSM peak. On the nominal attached grid VSM CL MAE is 0.112 and 0.016 at Re 80k and 100k, compared with LL 0.224 and 0.087 and AVL 0.469 and 0.280. Both at Re 100k and independently by direction, VSM meets the proposed attached comparison target, while none of its four branch/Re cases gives a bounded sampled peak. At Re 100k the LL bounded peaks miss the observed value by 30% ascending and 24% descending, and lie 8° and 4° earlier. Induced-only AVL remains outside the total-drag comparison. [Recomputed branch scores](summary/fx-recomputed-scores.csv) · [Peak gates](summary/fx-peak-gates.csv) · [Original residual ranges](../../fw-study-1/fx_geometry/sensitivity/geom-residual-ranges.csv)

## S8036 taper comparison

The [prior geometry reconstruction](../../fw-study-1/taper/README.md) documents the 209 mm spanwise reflection plane, 75 mm nominal mean chord, straight quarter-chord and blunt tips. Figure 2 supplies the illustrative outline. No as-built section survey is available. Its illustrated and dimension-derived chords differ by up to 2.77 mm at the root and 2.39 mm at the tip. Nominal and printed aspect ratio geometries use the same section contours, flow and normalized references. Using 418 mm divided by 5.56 changes the geometric mean chord from 75.000 to 75.180 mm. The new audit records actual LL geometry before its influence calculation and AVL emitted AFIL and native deck geometry. LL's and VSM's thin geometry omit the physical cap and wall boundary layer, and internal AVL camber coefficients are not extracted. Unknown as-built contour and transition remain unresolved. [A/B audited planform references](s8036-geometry/geometries.csv) · [Section metrics](s8036-geometry/native-section-metrics.csv) · [LL and submitted AVL stations](s8036-geometry/native-stations.csv)

| Method | Mean attached CL MAE across tapers, Re 100k / 150k | Apparent same / opposite / abstained taper directions |
|---|---:|---:|
| LL | 0.0845 / 0.0684 | 1 / 1 / 38 |
| AVL | 0.0543 / 0.0408 | 1 / 1 / 38 |
| VSM | 0.0587 / 0.0368 | 2 / 3 / 35 |

Every method pairs at all 50 nominal attached samples. The apparent direction test takes each taper minus the rectangle at the specified corrected incidence and Reynolds number. It uses the predeclared ±0.02 CL band and includes observation digitization spread without cancelling errors. The 40 opportunities share the same experiment and baselines. The measured interval clears the band at 29 opportunities. Of those, zero receive a signed comparison from all three methods. An apparent opposite lift sign is specific to attached lift at fixed incidence; no measured separation or first-local-limit speed change is available to score false reassurance. [Absolute scores by method and condition](summary/s8036-condition-scores.csv) · [Direction counts](summary/s8036-direction-scores.csv) · [Point inclusion and exclusions](summary/s8036-points.csv)

Across the 50 attached observations, the maximum CL change from the printed-AR interpretation is 0.00164 for LL, 0.00116 for AVL and 0.00194 for VSM. The tested range approaches the central observation without spanning it at four, six and seven of the respective observations. One AVL range also spans the central observation. None of the fixed-angle taper-direction classifications changes when the rounded representation is added. There is no basis to attribute the wider lift residuals to this rounding difference. Figure 7 ends before a full supportable peak and has no measured pitch moment. [Signed geometry residuals](summary/s8036-geometry-residuals.csv)

![Observed and predicted changes in attached lift with taper, by solver](summary/s8036-paired-directions.png)

The separately approved exploratory inverse uses CL 0.25, 0.50 and 0.75 with adjacent supported data between 0° and 8°. All printed-AR direction classifications match nominal. Out of 24 taper-pair opportunities per solver, observations and both model geometries supply an inverse on 16 for LL, 17 for AVL and 17 for VSM. The largest geometry-induced change in the paired incidence difference is 0.0044°, 0.00060° and 0.0057°, respectively, versus the 0.5° direction band. Both LL and VSM predict increased required incidence for taper 0.2 at Re 100k and CL 0.50 (+0.543° and +0.803° nominal), while the central observed change is −0.369°. The observed digitization interval crosses the band boundary, so this comparison is inconclusive. The other paired model changes are inside the band. [Equal-lift nominal and rounded directions](summary/s8036-matched-lift-directions.csv)

The separate [raster outline stress test](drawing-summary/README.md) uses the illustrated root and tip chord and quarter-chord offset as exploratory inputs. Its larger shifts change several tie calls without providing evidence of manufacturing error.

## RPI oil-flow sequence

Five published specimens give three two-sided onset-angle intervals and two left-censored observations. Two of the three two-sided observations include a coarse span interval near midspan. No observed span interval meets the registered 0.10 semispan resolution gate. The three methods attempt both nominal and rounded trailing-edge sweep geometry for each specimen. None of the 30 model representations supports a whole-wing event comparison. A and B leave the section peak or operating branch unresolved. C has no continuous supported first passage on the same strip. The published surface reverse flow and the modeled local limit are distinct observables. [Paired interval and censoring table](rpi-intervals.csv) · [Frozen measurement criteria](../VALIDATION.md)

## Other physical scope

The [TN 2284 attached geometry and moment check](../../fw-study-1/naca/README.md) supports the original higher-Re swept loading comparison. It does not establish low-Re B19 onset. The [MH45 section audit](../../fw-study-1/mh45/README.md) retains matched contour and transition assumptions and substantial trailing-edge-fitting sensitivity in 2D. It cannot establish a finite-wing stall ranking.

## Replay

The native taper runner uses the original AVL 3.52 binary with the archived checksum and stock AeroSandbox lifting-line extraction. The previously verified VSM curves, geometry and digitized markers are read from Study 1. The matched flow uses their stated warm atmosphere and nominal 0.075 m Reynolds chord. The Mach-zero native AVL coefficient is solved once per setting and explicitly reused at the other Reynolds number. Both methods' nominal replay completes before the printed-AR counterpart. Across five workers the native run took 54.7 s including preparation and extraction, ranging from 5.0–5.2 s for LL and 19.6–20.5 s for AVL per geometry. Windows worker peak was 259.5 MiB, excluding the Linux AVL process. This is a retrospective validation batch and separate from the timed B19 candidate workload. [Native inputs, coefficients and source builds](s8036-native/native-s8036-timing.json)

```powershell
$env:PYTHONPATH = 'src'
& $py -m tools.fw_study_1b.measurements.s8036_geometry --output $env:TEMP/study1b-taper-geometry
& $py -m tools.fw_study_1b.measurements.s8036_native --output $env:TEMP/study1b-taper-native --wsl C:/Windows/System32/wsl.exe --avl /home/m0obot/.local/bin/avl --workers 5
& $py -m tools.fw_study_1b.measurements.reduce --native $env:TEMP/study1b-taper-native/native-s8036.csv --output $env:TEMP/study1b-taper-summary --plots
```
