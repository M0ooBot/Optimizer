# How much of the tunnel discrepancy could be geometry?

**For the tapered wings, the two published interpretations of chord give the same directional decisions.** For the MH45 section, changing how the solver represents the trailing edge changes the apparent error substantially. The distinction matters when deciding whether to trust a comparison.

Three shapes enter the question. The physical article includes its manufactured surface, mounted alignment, tips, wall or support. The reconstruction uses the dimensions and coordinates the authors reported. Each solver then samples or fits those inputs, sometimes projecting the chord or discarding thickness. The comparison below separates those steps wherever the evidence permits.

For a fixed observation, compute the signed residual as prediction minus measurement. Re-run the alternative geometry at matching conditions with the same coefficient references. If both residuals have the same sign, the tested change can at most narrow the gap. If the range includes zero, it can reproduce that point. Either outcome still needs independent evidence of the actual shape before assigning cause. Check the design question again with *both* wings reconstructed under the same convention.

## S8036 · A paired example

The [tunnel drawing and dimensions](../fw-study-1/taper/README.md) give a reflected span of 418 mm, a 75 mm mean chord and a printed aspect ratio of 5.56. Using span divided by printed aspect ratio gives 75.180 mm. We ran both readings at the original speeds, tapers and corrected angles. The table counts the 50 common 0–8° points per method. All three use the same [measured markers](../fw-study-1/taper/figure7-observations.csv).

| Method | Largest absolute CL change | Gap narrowed without crossing | Range contains measured centre | No reduction |
|---|---:|---:|---:|---:|
| A · Lifting line | 0.00164 | 4 | 0 | 46 |
| B · AVL | 0.00116 | 6 | 1 | 43 |
| C · VSM | 0.00194 | 7 | 0 | 43 |

For example, at Re 100,000 and 0°, changing taper from 1 to 0.2 increased measured CL by 0.0442. Lifting line predicted a decrease of 0.0415 under either reading. The sign conflict survives the chord check. Total tunnel uncertainty, surface finish, transition and incidence alignment remain open. This is a lift comparison at fixed incidence. These data cannot tell us which wing separates first.

[Signed residuals for each specimen](measurements/summary/s8036-geometry-residuals.csv) · [Effect on each taper difference](measurements/summary/s8036-pair-directions.csv) · [Source experiment, Fig. 7](https://www.emiliobotero.com/publications/low_re_taper.pdf#page=8)

## Cross-checks from the frozen Study 1 archive

| Case | What changed | What remains |
|---|---|---|
| [FX 63-137](../fw-study-1/fx_geometry/README.md) | At Re 80,000, section perturbations up to 0.127 mm changed VSM CL by −0.0198 to +0.0171. At Re 100,000 the range was −0.0092 to +0.0075. | The ranges contain 0/10 and 3/10 measured attached values, respectively. The process capability describes the fabrication method. The mounted wing's actual contour and incidence are unknown. The separate historical 6/7 scale replay preserves matched Re and cannot explain the main error. |
| [TN 2284, +45°](../fw-study-1/naca/README.md) | Moving only the pitch datum shifted AVL dCm/dCL by +0.02697 and reversed the residual sign. Tip and oblique-section reconstructions shifted the corrected slope by at most 0.00054. | The reference point matters more here. Deleting the documented root filler can span the test slope but conflicts with the article description. Keep the installed filler and the original blind result. |
| [MH45 measured midspan](../fw-study-1/mh45/README.md) | Replacing just the aft part of the measured contour with the fit reduced XFOIL lift bias by 0.1774 and 0.1852 at Re 102,100 and 203,700 on shared points. | The fitted edge opens a measured closed edge. The apparent solver ranking depends on the input and paneling. A better match after that change cannot establish the physical edge shape. |

These checks reuse the original sensitivity runs and exclusions. They supply no independent repetitions.

## What would resolve the ambiguity?

For each wing in the same tunnel campaign, retain the as-mounted incidence zero, measured sections across the span including the nose and trailing edge, twist, tip and wall gap, and the measurement uncertainty. Repeat the force sweep in both directions with synchronized span-calibrated surface observations from before the first persistent reversal. A paired test with one design change, repeated on the same rig, would distinguish a shift in loading from a change in where separation starts.
