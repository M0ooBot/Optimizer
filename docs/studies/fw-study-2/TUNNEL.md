# Which MH45 was tested?

**Use the C. Fox model for the section check.** The authors warn specifically that their MH45 was thicker than intended and that the measured polars cannot readily establish the design section's performance. The measured model, the analytic curve supplied to the solvers and B19 are three distinct geometries. [UIUC Volume 1, printed p. 40](https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf#page=65)

## Independent source check for Study 2

I inspected the rendered original report and the archived data file before the new drag comparison. The local Volume 1 PDF SHA-256 was `da6e1b71723a20c66ef6450011e42f3af26fc99147203daf2b2233ce14089de8`. Both the original download and the checked-in [drag file](../fw3-issue-28/sections/sources/MH45.DRG) had SHA-256 `37dda91233cfd15acca342bcf9ecf2957b4a7c3d59dff263ca177100fc2a744f`. The [86-point contour](../fw3-issue-28/sections/sources/mh45-as-built.dat) had SHA-256 `288b6bfe500406ec4ed81fae4b438e0f40abc30fc4861cee38ca2ab8b1e7a738`. All three match the [source record](../fw3-issue-28/sections/mh45-provenance.json).

- [Tables 3.1 and 3.5](https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf#page=50) identify a smooth Fox model with a 0.0384 inch average discrepancy, or 0.97536 mm. [The clean configuration](https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf#page=64) and [plotted polar](https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf#page=160) agree with the drag file heading. Use its actual block Reynolds numbers. The four rounded labels on the plot combine nine blocks.
- I checked the two MH45 columns on [printed p. 264](https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf#page=287). The first and last points both read (1, −0.00012). The nose runs from (0.00086, 0.00247) through (0.00004, 0.00053) to (0.00631, −0.00670). The continuation across columns goes from (0.18046, −0.03405) to (0.21002, −0.03435) and ends above the NACA 0009 heading. These checks agree with [Study 1's complete coordinate comparison](../fw-study-1/mh45/geometry.json).
- [Model dimensions](https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf#page=32) give 12 inches of chord and 33⅝ inches of span. The ±1/64 inch dimension tolerance cannot bound local contour errors. The model has mounting tubes and endplates. A two-dimensional calculation omits them. The spanwise survey and mounted incidence zero are unknown.
- [Four traverses](https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf#page=35) measure profile drag across the central 12 inches. Keep their published average as the target. At Re 60,900 and Cl 0.534 the individual Cd values span 0.0248–0.0343 around the published 0.0296. The 0.0095 spread exceeds twice the ±15% allowance of 0.00444. This illustrates real variation in the readings. It is neither a confidence interval nor a reason to select a favorable wake.
- The facility [corrected its measurements](https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf#page=42). Match Cl from the same drag row. Avoid a second correction, a lift-only substitute or treating its computed moment as a measured pitch response. The [uncertainty discussion](https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf#page=43) bases span estimates on a different airfoil and cautions against a general low-Re accuracy estimate.

## How the solver geometry can change the result

At the published chord the [inherited contour analysis](../fw-study-1/mh45/README.md) gives these dimensions in mm.

| Section | Maximum thickness | Maximum camber | Trailing-edge gap |
|---|---:|---:|---:|
| Nominal coordinates | 30.008 | 5.202 | 0 |
| Measured midspan | 31.648 | 5.847 | 0 |
| Shared Kulfan fit | 31.665 | 5.853 | 0.679 |
| Raw XFOIL panels, 160 nodes | 31.702 | 5.844 | 0 |
| Fitted XFOIL panels, 160 nodes | 31.664 | 5.854 | 0.679 |

![Measured and numerical MH45 contours, including the leading and trailing edges](../fw-study-1/mh45/contour-overlays.png)

The fit closely reproduces maximum thickness but changes the edge and shifts the lower surface by up to 0.804 mm near x/c = 0.0016. Sparse nose sampling matters there. A raw versus fitted XFOIL comparison changes the entire representation. It cannot isolate an edge effect. Earlier lift-only tests with the aft region changed reduced the signed bias by 0.177 and 0.185 in Cl. Those changes cannot be applied as corrections to Cd.

Keep the original 40 points and the ten moderate positive lift comparisons in the [protocol](PROTOCOL.md). Treat geometry-dependent support and a change across the 15% threshold as unresolved. Evaluate both solvers on the same fitted geometry and repeat XFOIL on the measured profile. A NeuralFoil prediction re-fitted from the raw file would not provide a second independent raw-contour check. Use the results solely for section drag. No wind-tunnel observation here validates the uncut B19 planform, fins, control gaps, motor installation, CG or flight performance.

## Observed effect at the same lift

The following [measured and fitted XFOIL comparisons](drag/mh45.json) hold the solver and requested flow fixed. The raw contour is still repaneled by XFOIL. A difference measures the effect of representation and associated numerical behavior, including convergence.

| Re | Section Cl | Measured Cd | Error using measured coordinates | Error using the common fit |
|---:|---:|---:|---:|---:|
| 60,900 | 0.247 | 0.0216 | +1.3% | −7.4% |
| 60,900 | 0.389 | 0.0283 | −20.8% | −19.5% |
| 60,900 | 0.534 | 0.0296 | −18.7% | −15.4% |
| 101,100 | 0.220 | 0.0165 | −10.6% | −11.3% |
| 101,100 | 0.338 | 0.0187 | −22.6% | −17.0% |
| 101,100 | 0.513 | 0.0170 | −9.1% | −6.3% |
| 201,900 | 0.304 | 0.0109 | +3.7% | −10.0% |
| 201,900 | 0.492 | 0.0115 | −4.4% | −9.5% |
| 302,600 | 0.314 | 0.0085 | +9.7% | −4.7% |
| 302,600 | 0.488 | 0.0094 | +2.0% | No bracket |

Of ten cruise comparisons, nine have both predictions. Six are inside the proposed ±15% band for both representations and three miss it for both. The fit loses the last point. A small error on the measured input does not restore that missing bracket. The error changes sign at three of the six shared passes. Even the direction of a correction based on those residuals would depend on the chosen contour.

Across all 40 eligible observations, 24 have both predictions, eight only the measured representation, four only the fitted representation and four neither. Three of the 24 change sides of the 15% threshold. They are outside the cruise subset, at Re 101,100 and Cl 0.916, Re 201,900 and Cl 0.803, and Re 302,600 and Cl −0.030. These counts describe this specific clean model, with no adjustment for an unknown as-mounted shape elsewhere along the span.
