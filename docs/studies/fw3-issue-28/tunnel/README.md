# Physical tunnel comparisons · P02 and P05

The two experiments support different decisions. AVL reproduced the measured change in span loading and pitching-moment slope as the TN 2284 model wings were swept. The native lifting line developed a large inboard load deficit there. In the low-Reynolds-number Ananda experiment both methods overpredicted lift through 0–8°, and the leading results changed with Reynolds number and sweep direction.

## P02 · UIUC rectangular FX 63-137 wing

The UIUC balance measured a full rectangular AR 4 wing with 88.9 mm (3.5 in) chord, 355.6 mm (14 in) span, 0.03161284 m² area and the pitching-moment datum at the quarter chord. The associated thesis identifies this check standard as CHK-STD-1 and lists its dimensions in Table 5.1 and section coordinates in Appendix A. The model was made by stereolithography, with a quoted tolerance of ±0.005 in. The study applied 3D tunnel corrections and removed the measured sting tare. The authors' sting-interference tests were at Re 30k and 60k. Transition was natural in a low-turbulence tunnel and the flow sensitivity changed sharply around Re 90k. The thesis's worked uncertainty example at Re 90k and 5° gives 3.3% lift, 2.7% drag and 4.6% moment. These figures illustrate the uncertainty calculation at that condition. [Ananda, Sukumar & Selig, AIAA 2012-3026, §II–V](https://m-selig.ae.illinois.edu/pubs/AnandaSukumarSelig-2012-AIAA-2012-3026.pdf) · [Ananda thesis, §3.9.2, Table 5.1 and Appendix A](https://hdl.handle.net/2142/42319)

The published paper vectors preserve the measured ascending and descending branches. Figure 5(a,b) provides lift at Re 80k and 100k. Figure 6's caption names 80k, and its legend and page 8 text identify measured curves for both 80k and 100k. Figure 7(a) provides Re 100k moment. Figure 9(b) supplies the Re 80k moment squares and separate checks on lift and Re 100k moment. The historical and two-dimensional series are excluded. Some overlapping vertices were suppressed during vector export. Each coefficient is interpolated within its own measured alpha series. Approximate extraction allowances of ±0.03° and ±0.002 CL or ±0.001 CD and Cm cover graph quantization and calibration. Experimental uncertainty is additional. A second reader checked the original Figure 5(b), Figure 6 and Figure 7(a) at 4° and read approximately 0.71 CL, 0.08 CD and −0.14 to −0.15 Cm. Four indexed rows per Reynolds number from thesis Appendices B and C independently check both branches of the vector extraction at 4°. The maximum absolute differences were 0.0008 CL, 0.00012 CD and 0.00007 Cm. [Re 80k table rows](ananda-indexed-80k.csv) · [Re 100k table rows](../cfd/fx63137-ananda-holdout.csv) · [Branch cross-check at 4°](ananda-4deg-numeric-crosscheck.csv) · [Thesis Appendix B, physical pages 138–139](https://fileserver-az.core.ac.uk/download/pdf/10208582.pdf#page=138) · [Appendix C, physical pages 168–169](https://fileserver-az.core.ac.uk/download/pdf/10208582.pdf#page=168)

The numerical models use the same [Appendix A coordinates](../cfd/fx63137-ananda-coordinates.csv) as the companion CFD geometry and ideal square tips. Section shape enters the LL polar and AVL mean camber surface. LL uses its native NeuralFoil polar and 32 span subdivisions per half. AVL uses 12 chordwise × 96 spanwise panels per half with zero viscous drag, forced Mach 0 and the native camber treatment. The original coefficient sweeps use a 76.2 mm chord and 304.8 mm span (6/7-scale matched-Re geometry). The comparison uses the nominal Reynolds numbers and an assumed 20 °C, 101325 Pa dry-air state. Because the paper gives Reynolds number and the coefficients, dimensional tunnel forces cannot be recovered from the assumed state. The 6/7-scale solver speeds are 15.81 and 19.76 m/s. The companion CFD uses the same 6/7 geometry at a different air state and matched Reynolds number. No spanwise lift or sectional separation locations were available from the force data to score.

A 4° rerun at the published dimensions used 13.55 and 16.94 m/s. It changed LL results by at most 0.00035 CL, 0.00006 CD and 0.00009 Cm relative to the 6/7-scale models. The inviscid AVL results were identical to the precision shown. [True-size solver output](ananda-full-size-predictions.csv) · [True-size geometry](ananda-full-size-geometry.csv) · [True-size environment](ananda-full-size-provenance.json) · [True-size raw output](ananda-full-size-raw.tar.gz)

| Re | Source at 4° | CL | CD | Cm |
|---:|---|---:|---:|---:|
| 80k | Tunnel, both directions | 0.529–0.535 | 0.0849–0.0855 | −0.134 |
| 80k | LL, true size | 0.773 | 0.0827 | −0.179 |
| 80k | AVL, true size | 1.011 |  | −0.211 |
| 100k | Tunnel, both directions | 0.710–0.716 | 0.0779–0.0791 | −0.151 to −0.143 |
| 100k | LL, true size | 0.821 | 0.0809 | −0.196 |
| 100k | AVL, true size | 1.011 |  | −0.211 |

Over measured ascending samples from 0° to 8°, mean lift errors at Re 80k and 100k were +0.214 and +0.094 for LL and +0.461 and +0.286 for AVL. LL's CD bias at matched CL was −0.0283 and −0.0090 over the supported monotonic overlap. Its close drag value at fixed 4° coincided with excessive lift. LL's matched-alpha Cm mean errors were −0.042 and −0.049. AVL's were −0.071 and −0.065 and its inviscid drag was excluded from the total-drag score. Comparable descending and detailed coverage results are in the error CSV. Attempt counts include out-of-range and unsuccessful brackets. Interpolation requires two adjacent successful solves or an exact successful point.

At Re 100k the observed ascending lift peak was 1.58 near 18.5°. The return branch showed 1.53 near 15.2°. At Re 80k the highest observed ascending value was 0.92 on a plateau. The LL peaks were approximately 1.10 at both Reynolds numbers and the model failed to reproduce the lift peak and branch separation at 100k. AVL still gained lift at its highest evaluated angle. The two Reynolds numbers differ by about 0.18 CL at 4° in the tunnel, versus about 0.05 in LL and no change in AVL. This low-Re experiment supports attached lift, drag and moment comparisons on this specific wing and establishes a transition-related limit for the models.

![Wind-tunnel and 6/7-scale solver comparisons at Re 80k and 100k](ananda-tunnel-comparison.png)

- [Measured vectors](ananda-observations.csv) · [6/7-scale predictions](ananda-predictions.csv) · [Matched-angle values](ananda-reference-angles.csv) · [Errors](ananda-errors.csv) · [Peak coverage](ananda-peaks.csv) · [Raw outputs](ananda-raw.tar.gz) · [Environment](ananda-provenance.json)

## P05 · NACA TN 2284, approximately AR 3.4

The +45° model C geometry, solver settings and predictions were committed as `f682b07e` before opening or reading any holdout results pages. The 0° model E and +35° model D are open comparisons. The frozen incidence interval for regression of lift, moment and load slope is −2°, 0°, 2°, 4°, 6°. The numerical sweep also includes −4° and 8–16°. The primary slopes use the frozen five-point interval with the pitch-datum correction described below. An additional −2°, 0°, +2° lift fit and a three-point moment fit nearest zero lift give similar rankings and are stored in the point comparison.

The 0°, 35° and 45° models have published AR 3.45, 3.40 and 3.39. Table II gives MAC-based Re 1.49, 1.82 and 1.99 million at 40 psf. The wall-mounted half-model test used the tunnel floor as a reflection plane. The report applied wind-tunnel wall corrections to alpha, CL and Cm using the constants in Table I. It reports no trip specification for this series. Lift slope in Figure 5 is through alpha 0°, moment slope in Figure 6 is inferred from aerodynamic center relative to the report's 25%-MAC datum through zero lift. Pressure-derived ordinate and span station in Figure 8 are `d(cl c)/d(CL c_avg)` and `y/(b/2)`. The station coordinates are taken from the plotted measurement positions. Figure 3's orifice stations refer to the original unswept models, including the section removed to make E. The point stations are not equally spaced. [Hopkins, NACA TN 2284, Table I–II and Figures 2–8](https://ntrs.nasa.gov/api/citations/19930082940/downloads/19930082940.pdf)

Both solvers mirror a reconstructed half-model. The deck uses the tabled reference chords, areas and semispans. The working outline starts with the unswept model dimensions, approximates the tips with the quadratic corner construction in Figure 2, rotates around 38% root chord and intersects the original model extension with the tunnel floor to retain the root filler. The 10 fitted streamwise cuts resolve the raked tip approximately. The represented outline area is 1.85%, 1.00% and 0.51% above the published area for 0°, 35° and 45°. The true raked tip can extend beyond the published area-equivalent semispan. The intended pitch datum is the area-weighted geometric quarter chord of the reconstructed planform, with the published MAC used to normalize moment. Nominal NACA 64(1)-212 coordinates come from UIUC. The streamwise-section approximation scales the ordinates by cosine of sweep and neglects the extra taper and tip-chord corrections in the oblique cross-section. Both force models are thin surfaces. LL uses the resulting profile in its native polar and 16 subdivisions on every fitted interval. AVL uses the mean camber and 12 chordwise panels with 96 target spanwise panels per half. Both omit the physical turntable and pressure holes. LL uses its native section compressibility and AVL uses Mach 0 at the Table II Reynolds numbers. No control surface is documented or modelled. [UIUC nominal NACA coordinates](https://m-selig.ae.illinois.edu/ads/coord/n64212.dat)

The blind calculation used trapezoidal quadrature for the product of two linearly interpolated quantities, quarter-chord position and chord. Exact integration moves the datum aft by 0.016 mm, 6.931 mm and 14.196 mm for 0°, 35° and 45°. The post-review scores translate the frozen moments using `Cm_corrected = Cm_frozen + (dx / MAC) (CL cos α + CD sin α)`. This uses the frozen wind-axis coefficients and the exact longitudinal shift of the reconstructed datum. The unchanged blind files preserve the original predictions. Published alignment of the physical quarter-MAC datum remains subject to the planform approximation. [Per-angle translation and original moments](naca-pitch-datum-correction.csv)

| Sweep | Tunnel dCL/dα per degree | LL | AVL | Tunnel dCm/dCL | LL | AVL | LL span MAE | AVL span MAE |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0° | 0.0595 | 0.0720 | 0.0637 | +0.024 | −0.015 | +0.044 | 0.048 | 0.033 |
| 35° | 0.0530 | 0.0459 | 0.0598 | −0.006 | −0.125 | +0.014 | 0.166 | 0.072 |
| 45° holdout | 0.0507 | 0.0353 | 0.0559 | −0.043 | −0.198 | −0.028 | 0.176 | 0.051 |

Span MAE is weighted by half the adjacent measured-station intervals over the observed extent, with 5, 6 and 7 stations. The strip load is integrated conservatively into 50 physical semispan intervals before fitting and interpolation. The held-out span slopes show the LL shortage inboard and excess outboard with positive sweep. AVL captures the trend with a smaller error and still underpredicts the outermost measured load. The corrected moment slopes decrease as sweep increases in both models. AVL misses the sign at 35° and is closest to the measured 45° slope. Before the translation, the blind 45° slopes were −0.225 and −0.055 for LL and AVL. For 45°, the Figure 4(d) corrected matched-CL shared-coverage Cm MAE is 0.0425 in LL and 0.0071 in AVL across three shared observations. AVL covers all seven points of the observed branch. The reference AC locations, moment slopes and root/outer comparisons support a directional concern about native LL on swept wings. The models and measurement reached different Reynolds regimes and there is no validation here of a B19 stall speed, first-limit location or trimmed-power prediction.

The scanned experimental symbols were read against nearby grid lines and calibrated for page skew. Typical extraction allowances are ±0.0005/° for lift slope, ±0.004 for the moment slope converted from AC location, ±0.006 for digitized Cm, ±0.006 in normalized station and ±0.015 in load slope. These allowances describe extraction only. The report gives no pointwise repeatability intervals. The second reader obtained 0.0505–0.051/° and about 29% MAC for the 45° holdout. Three held-out spans agreed at approximately 1.14 at η ≈ 0.20, 1.06 at η ≈ 0.61, and 0.72 at η ≈ 0.92. The model planform uncertainty is separate from digitization, especially near the raked tip.

![Measured and calculated spanwise load slope](naca-tunnel-loading-slope.png)

- [Measured symbols](naca-observations.csv) · [Frozen predictions](naca-predictions.csv) · [Point comparison](naca-point-comparison.csv) · [Errors](naca-errors.csv) · [Geometry](naca-geometry.csv) · [Raw outputs](naca-raw.tar.gz) · [Environment](naca-provenance.json)

## Replay and sources

| Source PDF | SHA-256, retrieved 13 December 2026 |
|---|---|
| AIAA 2012-3026 | `00acd2af88a427cdb45f0554963ef473c8a52635791a6b4f4c7b17c1a810b936` |
| NACA TN 2284 | `fb27f3c2b44a356ad9a7ec2d4fbd4b9e34f93da360ff144a62faa77cb0e8baec` |

Use Poppler 26.01.0 to generate Ananda SVGs at physical PDF pages 7, 8 and 10. Preserve names `ananda-7.svg`, `ananda-8.svg` and `ananda-10.svg`. The [axis and station calibration](digitization-calibration.json) records the exact figure inputs. The [TN 2284 scans](scans) use 260 dpi, a 270° rotation, and a 1350-pixel-wide preview for Figures 5, 6 and 8. The Figure 4(d) moment crop uses the original-resolution rotated page. Ananda and TN 2284 source links above carry the original figures. The raw archives retain AVL decks, force files and logs, and integrated LL/AVL strips.

Run from the checkout with the Python and AVL environments in the provenance files. Native predictions go to new scratch folders. The replay below reconstructs the frozen datum and applies the same explicit pitch translation during scoring. The predictor also supports a direct solve at the corrected datum by omitting `--frozen-naca-datum`.

```sh
export PYTHONPATH=src
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m tools.aero29.tunnel.predict naca --frozen-naca-datum --avl ~/.local/bin/avl --output /tmp/tn2284-check --full-strips
python -m tools.aero29.tunnel.predict ananda --avl ~/.local/bin/avl --output /tmp/fx63137-check --full-strips
python -m tools.aero29.tunnel.predict ananda-full-size --avl ~/.local/bin/avl --output /tmp/fx63137-full-size-check --full-strips
python -m tools.aero29.tunnel.extract /path/to/ananda-svg /tmp/tunnel-check
cp /tmp/tn2284-check/naca-{geometry,predictions,span-slopes,slopes}.csv /tmp/tunnel-check/
cp /tmp/fx63137-check/ananda-predictions.csv /tmp/tunnel-check/
python -m tools.aero29.tunnel.score /tmp/tunnel-check --ananda-numeric-refs \
  docs/studies/fw3-issue-28/tunnel/ananda-indexed-80k.csv \
  docs/studies/fw3-issue-28/cfd/fx63137-ananda-holdout.csv
```
