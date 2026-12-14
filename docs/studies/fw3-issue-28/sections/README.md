# Stock MH45 and B19 section sensitivities

Use the stock MH45 benchmark to quantify uncertainty in the section models. At Re 102,100 and 203,700 the large original lift-error gap largely closes when XFOIL uses the same fitted contour as NeuralFoil. The original fit and raw-contour runs bracket the four ascending sampled lift peaks in opposite directions and lose common drag coverage at several Reynolds numbers. B19's thicker profiles and elevons can move the predicted near-stall limit and drag enough to affect W7 and cruise. Physical evidence for those changes remains open.

![MH45 lift, drag and measured drag errors](mh45-tunnel-benchmark.png)

## Measured MH45

The clean C. Fox model is the physical reference. Its 86 as-built contour pairs come from Appendix A and were checked against the rendered page. The nominal MH45 file is the exact source named in B19's frozen definition. Both shapes were run independently at 61,400, 102,100, 203,700 and 304,900 for the four lift blocks, and at each of nine separate drag-block Reynolds numbers from 60,900 to 306,500. The drag file contains the lift and wake-averaged drag measured within each block. Five short negative-alpha runs stay separate from their neighbouring longer runs. [Physical data and input hashes](mh45-provenance.json) · [UIUC LSAT Volume 1, Appendix A](https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf#page=287)

In the original setup, XFOIL ran on the raw as-built contour and NeuralFoil used its internal smooth fit. The table records the original attached-window errors. The common-contour check below tests the effect of that difference. Both methods overpredicted the lift slope at Re 61,400. The assigned angle window was −2° to +6° and all five points per ascending block were available for both solvers. The measured positive maxima are bracketed by adjacent samples roughly 1.4–1.7° apart. They are sampled peaks, with additional uncertainty between the test angles.

| Lift Re | Measured slope per degree | XFOIL / NeuralFoil slope | XFOIL / NeuralFoil lift MAE | Measured sampled Cl peak | XFOIL / NeuralFoil peak delta |
|---:|---:|---:|---:|---:|---:|
| 61,400 | 0.098 | 0.131 / 0.121 | 0.078 / 0.047 | 1.119 | −0.022 / +0.060 |
| 102,100 | 0.091 | 0.085 / 0.097 | 0.214 / 0.037 | 1.104 | −0.037 / +0.102 |
| 203,700 | 0.107 | 0.110 / 0.112 | 0.196 / 0.020 | 1.146 | −0.069 / +0.061 |
| 304,900 | 0.112 | 0.125 / 0.117 | 0.168 / 0.015 | 1.177 | −0.083 / +0.047 |

The full ascending sweep comparison includes 65 paired points of 68 observed. The 304,900 sweep accounts for the three missing ascending XFOIL points. Ascending and descending sweep scores are available separately in the per-block JSON. NeuralFoil was trained on XFOIL. The signed peak errors describe two related models. [NeuralFoil](https://github.com/peterdsharpe/NeuralFoil)

Of 50 drag observations, 40 fell in the −7° to +8° attached screening window. The primary as-built runs supported 32 of those 40 points on both solver branches. Across the paired values, XFOIL had mean bias −0.00128 and MAE 0.00210 in Cd, and NeuralFoil had bias −0.00092 and MAE 0.00169. Three short negative-angle runs lacked a common branch because the XFOIL branch from zero was cut off by a failed point or non-increasing lift. All nine Reynolds numbers were run, including the short extensions.

| Drag Re | Paired / eligible | XFOIL Cd bias / MAE | NeuralFoil Cd bias / MAE |
|---:|---:|---:|---:|
| 60,900 | 8 / 8 | −0.00091 / 0.00252 | −0.00168 / 0.00294 |
| 61,600 | 2 / 2 | −0.00590 / 0.00590 | −0.00071 / 0.00071 |
| 101,100 | 8 / 8 | −0.00137 / 0.00257 | −0.00104 / 0.00182 |
| 102,500 | 2 / 2 | −0.00097 / 0.00137 | +0.00206 / 0.00206 |
| 201,900 | 4 / 8 | −0.00131 / 0.00151 | −0.00119 / 0.00119 |
| 204,700 | 0 / 1 | | |
| 204,200 | 0 / 1 | | |
| 302,600 | 8 / 8 | −0.00048 / 0.00073 | −0.00068 / 0.00069 |
| 306,500 | 0 / 2 | | |

The tunnel reported less than 0.1% freestream turbulence. The published coefficients and angles include solid and wake blockage and streamline-curvature corrections. The lift-only runs applied a wake correction with assumed Cd 0.04. Their tabulated Cm of −0.006 is a computed constant used in the angle correction. There is no pitching-moment measurement in these runs. [UIUC LSAT Volume 1, Chapter 2](https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf#page=42)

The facility estimated 1.5% lift coefficient and 0.08° angle uncertainties. The drag instrument and repeatability contributions were below 1% and 1.5% respectively. Its indicative span-sampling estimates of 3% near Re 100,000 and 1.5% at and above Re 200,000 come from one E374 mid-polar test. At Re 60,000 it reported no reliable general drag-uncertainty estimate due to strong spatial variation. The four physical wakes in every MH45 row remain available. The figure's error bars show their full spanwise range. The separate lift return sweep can reflect hysteresis and is compared at matched angle within the attached fit window. Median wake ranges for the four main blocks were 0.0083, 0.0039, 0.0016 and 0.0014 Cd at increasing Reynolds number. These spatial ranges are larger than the corresponding average model biases. At Re 60,900, the wake ranges reach 0.0154 Cd. Across the four lift blocks the mean absolute return-sweep differences in the attached fit window range from 0.0018 to 0.0150 Cl. [Scored observations](mh45-scored-points.csv) · [Per-block errors, coverage and measured scatter](mh45-errors.json) · [Facility uncertainty analysis](https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf#page=43)

The tabulated as-built and nominal contours give maximum vertical thicknesses of 10.38% and 9.84% chord, and maximum vertical cambers of 1.92% and 1.71% chord respectively. On the 24 observations common to both geometries at Ncrit 9, the nominal contour increased the negative drag bias from −0.00091 to −0.00139 in XFOIL and from −0.00086 to −0.00115 in NeuralFoil. Transition sensitivity was larger on its eight-point common set. Moving Ncrit from 7 to 11 changed XFOIL's signed Cd bias from −0.00393 to +0.00464 and NeuralFoil's from −0.00381 to +0.00214. There was no calibration to these observations.

XFOIL returned 4,090 of 4,376 requested stock points across 52 case/settings combinations. Six passes timed out at 15 seconds. The driver recovered 224 already-stored points from their console logs and preserved the remaining gaps. NeuralFoil returned every requested value. The point CSV records its confidence alongside each prediction. [Stock solver coverage and timings](mh45-solves.json)

### As-built contour sensitivity

A second visual reading of both MH45 columns on p. 264 matched all 86 archived coordinate pairs at the printed precision. The XFOIL load log warns “Poor input coordinate distribution” and reports a 63.8° input corner at point 47. That point is `(0.00004, 0.00053)` at the leading edge, followed by the lower-surface point `(0.00631, −0.00670)`. The jump is present in the printed table. The original runs already called `PANE` after loading this contour. [UIUC LSAT Volume 1, Appendix A](https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf#page=287) · [Original XFOIL logs](mh45-xfoil-raw.tar.gz)

The standard NeuralFoil call uses the normalized eight-weight Kulfan fit from AeroSandbox 4.2.10. The common-contour check sampled that same fit at 200 points per side and reversed AeroSandbox’s normalization before passing it to XFOIL. The largest computed vertical displacement from the raw contour is 0.160% chord on the upper side at x/c = 0.00086, and 0.111% chord on the lower side at the trailing edge. The XFOIL `CADD` sensitivity inserted four arclength-spline points near the nose using a 12° angle criterion over −0.002 ≤ x/c ≤ 0.03. All runs used Ncrit 9, Mach 0 and the original transition and angle protocol through the attached window.

| Model input and panel nodes | Re 102,100 bias / MAE | Re 203,700 bias / MAE |
|---|---:|---:|
| XFOIL, raw 160 | +0.2142 / 0.2142 | +0.1955 / 0.1955 |
| XFOIL, raw 240 | +0.2916 / 0.2916 | +0.2378 / 0.2378 |
| XFOIL, leading-edge CADD 160 | +0.2025 / 0.2025 | +0.1858 / 0.1858 |
| XFOIL, common Kulfan 160 | +0.0393 / 0.0393 | +0.0100 / 0.0203 |
| XFOIL, common Kulfan 240 | +0.0397 / 0.0397 | +0.0101 / 0.0206 |
| NeuralFoil, same Kulfan fit | +0.0340 / 0.0365 | +0.0106 / 0.0196 |

Each column uses the same five measured ascending points. The raw 160-node replay reproduces the original values to the polar file’s precision. The common fitted contour removes about 82% and 95% of the raw XFOIL bias at Re 102,100 and 203,700. Changing the raw panel count worsens the bias despite reducing the largest saved leading-edge turn from 23.8° to 16.3°. The local CADD change reduces the raw bias by about 0.01 Cl. The original solver ranking on those two sweeps was therefore mainly a contour representation effect. The fit modifies both the nose and trailing edge. The contribution of each region remains unresolved. The common-contour follow-up scores attached lift only at these two Reynolds numbers. The archived peak and matched-lift drag comparisons retain contour and paneling uncertainty. [Follow-up scores](mh45-contour-summary.json) · [Matched lift points](mh45-contour-lift-points.csv) · [All requested points](mh45-contour-polar-points.csv) · [Raw follow-up runs and panel coordinates](mh45-contour-xfoil-raw.tar.gz)

## B19 section sensitivities

![B19 section lift and attached profile drag sensitivities](b19-section-sensitivities.png)

The section Reynolds estimates use the exported streamwise chord and freestream speed with the frozen atmosphere. They deliberately leave induction and sweep projection to the wing analyses. The sampled geometry follows the archive with 1.26× centre thickness, outer profile definitions of 1.32× to 1.16×, and the exported neutral contours including their blend and trailing-edge treatment. Where the elevon is active, the explicit flap rotates about its local hinge using the saved +4.86756° down command. That contour feeds both solvers. The independently labelled production NeuralFoil control model maps the command to an effective angle shift and drag multiplier. The comparison uses a two-dimensional zero-gap contour. No physical deflected B19 section data are available. [B19 geometry and solver record](b19-section-summary.json)

| Speed and station | Streamwise Re | Exported t/c | Stock nominal coverage |
|---|---:|---:|---|
| 12 m/s, centreline | 375,712 | 12.45% | Above both measured ranges |
| 12 m/s, inboard W7 station (84.4 mm) | 254,746 | 12.85% | Within both ranges |
| 12 m/s, centre-panel joint (150.0 mm) | 194,118 | 13.07% | Within both ranges |
| 12 m/s, elevon midpoint (346.3 mm) | 177,113 | 12.45% | Within both ranges |
| 16 m/s, centreline | 500,950 | 12.45% | Above both measured ranges |
| 16 m/s, elevon midpoint | 236,151 | 12.45% | Within both ranges |

At 12 m/s and matched Cl 0.5, the exported neutral contour raises modelled Cd above nominal by 0.00060 to 0.00116 over the eight 12 m/s station/solver combinations. The four exported neutral stations also raise the sampled model lift peaks by 0.095 to 0.175. The 16 m/s centreline result is farther beyond the stock Reynolds envelope, and the primary XFOIL contour has no contiguous attached match at Cl 0.5.

At the 12 m/s elevon midpoint the explicit deflection raises the sampled Cl peak from 1.330 to 1.442 in XFOIL and from 1.288 to 1.404 in NeuralFoil. NeuralFoil with its production control model gives a peak of 1.298, and at Cl 0.5 gives Cd 0.01312 versus 0.01238 for its explicit-deflection geometry. The equivalent XFOIL point is 0.01275. At zero section angle the explicit-geometry displacement in Cm is −0.058 for both solvers. The production control model gives −0.006. These predictions use the section reference. Full-wing trim verification requires comparable physical data with a common moment datum. [Station and case summaries](b19-section-summary.json) · [Solver coverage and timings](b19-section-solves.json)

## Replay

Use the Python package versions in [provenance](mh45-provenance.json), including AeroSandbox 4.2.10 and NeuralFoil 0.3.3. The XFOIL evidence uses upstream 6.99, built in double precision with GCC/GFortran 16 on Ubuntu 26.04. The distro binary was tested first and aborted on a floating-point trap at the first viscous sample. The upstream build retains the native solver and writes the in-memory polar with PWRT to support current Fortran file handling. The build command requires a C compiler, GNU Fortran, make and X11 development libraries. [XFOIL distribution](https://web.mit.edu/drela/Public/web/xfoil/)

Run from the checkout root. Use an empty scratch directory for the build and fresh output directories for the cases.

```bash
study_root=$PWD
mkdir -p /tmp/aero29-xfoil
(cd /tmp/aero29-xfoil && bash "$study_root/tools/aero29/sections/build-xfoil.sh")
export PYTHONPATH=src:. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
xfoil_path=/tmp/aero29-xfoil/Xfoil/bin/xfoil
python -m tools.aero29.sections.benchmark --xfoil "$xfoil_path" --out /tmp/aero29-stock
python -m tools.aero29.sections.score /tmp/aero29-stock
python -m tools.aero29.sections.plot stock /tmp/aero29-stock
python -m tools.aero29.sections.contour --xfoil "$xfoil_path" --out /tmp/aero29-contour
python -m tools.aero29.sections.b19 --xfoil "$xfoil_path" --out /tmp/aero29-b19
python -m tools.aero29.sections.plot b19 /tmp/aero29-b19
python -m pytest -q tools/aero29/sections/test_sections.py
```

The plan records the scoring window, repeat rules and geometry controls. The raw run archives contain XFOIL inputs, contours, stdout/error logs and any written polar. The CSVs retain every requested point, including failed results, transition outputs and NeuralFoil confidence. [Scoring protocol](protocol.md) · [Stock XFOIL raw files](mh45-xfoil-raw.tar.gz) · [B19 XFOIL raw files](b19-section-xfoil-raw.tar.gz) · [Stock points](mh45-polar-points.csv) · [B19 points](b19-section-points.csv)
