# S8036 tapered-wing holdout

At attached incidence, VSM paired with all 50 requested measurements across five taper ratios and two Reynolds numbers. Six of ten conditions had CL MAE at or below the proposed 0.05 target. The error varied strongly with Reynolds number and taper, and the relatively small rounding sensitivity did not close any paired attached residual. This is a diagnostic holdout. The report gives nominal geometry and tunnel process, while as-built sections, coating variation, transition and total measurement uncertainty remain unknown. The measurement series also leaves the global peak unbounded. [Locked holdout protocol](PROTOCOL.md) · [Traub et al., Figure 7, p. 741](https://www.emiliobotero.com/publications/low_re_taper.pdf#page=8)

## Geometry gate

The straight quarter-chord and linear taper are independently reconstructed from Figure 2, equation 6 and the printed 209 mm reflection-plane semispan and 75 mm mean chord. The mirror model is 418 mm in span with 0.03135 m² reference area. The printed aspect ratio is 5.56 and the dimensions give about 5.573. Root/tip chord pairs run from 125/25 mm at taper 0.2 to 75/75 mm for the rectangle. The paper's roughly 0.016 m² is the half-model planform. The 75 mm mean chord sets the test speed for Re 100,000 and 150,000. Model moment normalization uses geometric MAC and origin at the root quarter chord. Figure 7 gives lift only. A 305 mm square tunnel, reflection plane, blunt tips, sanded and gloss-painted ABS finish, and corrected plotted incidence are documented. The finish tolerance, as-built surfaces, test incidence alignment and mount details are unavailable. The rectangular model's additional endpiece was for the separate sectional tests. [Equipment and geometry, pp. 735–736](https://www.emiliobotero.com/publications/low_re_taper.pdf#page=2)

The Figure 2 raster confirms the approximate outline and absence of quarter-chord sweep. Its selected corners have about 0.91–0.92 mm/pixel scaling at the stated semispan. The largest illustrated chord departures are +2.77 mm at a root and +2.39 mm at a tip. These are drawing differences. The raster section stroke is wide enough to show 17.2% maximum thickness between its outside edges, while its label and the UIUC coordinates give 16.0%. No measured radius or trailing-edge gap can be recovered from that image. The UIUC contour and effective Kulfan shape differ by +0.000248c in maximum thickness and +0.0000236c in maximum camber. Both give a closed trailing edge. In a 1.5%-chord nose window the fitted radii are 0.02316c and 0.02311c, with seven and 37 points. The nominal contour has only three nodes in the 0.5%-chord window and receives no estimate there. The 32/half rib-aligned VSM planform matches the nominal area, span, local chords, twist and unswept quarter chord to numerical precision. Its thin lattice idealizes the blunt tips without a volumetric cap. [Geometry measurements and coordinates](geometry.json) · [Paper drawing corners](figure2-planform-comparison.csv) · [Native station comparisons](vsm-geometry-stations.csv) · [UIUC nominal contour](https://m-selig.web.engr.illinois.edu/ads/coord/s8036.dat)

![Nominal S8036 planforms and section against Figure 2](s8036-geometry.png)

## Lift comparison

The extraction recovered 98 filled experimental markers, confirmed by an independent read of the figure. Experimental series are 8/9/10/10/9 and 9/10/11/11/11 markers from tapers 0.2 through 1.0 at 100k and 150k respectively. Vector centres and axis endpoints retain the corrected plotted incidence. Allow ±0.03° and ±0.003 CL for extraction. The authors' 0.01 N balance calibration does not quantify total point uncertainty. They report 1,000-sample averages and wall corrections including downwash changes up to about 14%. The paper's numerical prediction lines were excluded. [Measured markers with PDF coordinates](figure7-observations.csv) · [Equipment and corrections, p. 736](https://www.emiliobotero.com/publications/low_re_taper.pdf#page=3)

| Taper | Re 100k bias / MAE / worst | Re 150k bias / MAE / worst | High-angle paired points 100k / 150k |
|---:|---|---|---|
| 0.2 | +0.0302 / 0.0302 / 0.0847 | +0.0310 / 0.0310 / 0.0557 | 2 / 3 |
| 0.4 | +0.0568 / 0.0568 / 0.0824 | +0.0484 / 0.0484 / 0.0827 | 3 / 4 |
| 0.6 | +0.0694 / 0.0694 / 0.1036 | +0.0462 / 0.0462 / 0.0885 | 3 / 4 |
| 0.8 | +0.0541 / 0.0541 / 0.0858 | +0.0011 / 0.0217 / 0.0427 | 3 / 4 |
| 1.0 | +0.0830 / 0.0830 / 0.1283 | −0.0349 / 0.0366 / 0.0687 | 2 / 4 |

Each attached row evaluates 0°, 2°, 4°, 6° and 8° within the measured series and with the model polar screen passed. Each condition attempts six high angles. Only 32 of 60 high-angle points are paired due to final polar coverage, confidence or the measured angle extent. The corresponding biases and errors are in the machine-readable scores. All 130 nominal upward points converged numerically. The saved descending solutions are a numerical sensitivity. The single measured series cannot supply a separate descending-force or hysteresis comparison. The figure leaves physical peak and peak-angle errors unresolved. The flow visualization and two local bubble boundaries reported elsewhere in the paper lack the first sustained onset incidence and stations needed for a separation-location score. The case supplies no measured control or trim. [Per-state coverage and residuals](s8036-paired-states.csv) · [Condition scores and measured largest samples](s8036-comparison.json)

![S8036 measured lift versus nominal VSM by taper and Reynolds number](s8036-lift.png)

The G05 rounding variant used the 75.180 mm geometric mean chord inferred from 418 mm divided by the printed aspect ratio, held all declared references and speed unchanged, and preserved all 50 paired attached states. It changed CL by at most 0.00194 on those states. No paired attached residual range includes zero. This tests the effect of rounding printed dimensions. The difference leaves the spread across conditions, potential transition effects and unknown as-built variation unresolved. Each common residual range and its signed geometry effect are saved. [Raw nominal and rounded geometry runs](s8036-predictions-raw.json.gz) · [G06 paired ranges](s8036-comparison.json)

## Reproduce

Use the [pinned adapter environment](../replay/#reproduce) with PyMuPDF available for the geometry and digitization command. Set `$paper` and `$foil` to the linked PDF and S8036 coordinate file. The extraction verifies both full hashes and the marker counts. The separate run needs the saved geometry and observations. Both unique prediction paths, nominal and rounded geometry, made 520 single-worker attempts. The initial measured computation took 50.6 s after imports, including 1.68 s to prepare lookup tables and with a process high-water RSS of 373 MiB. The saved run metadata records environment versions and the elapsed time for the archived rerun.

```powershell
$env:PYTHONPATH = 'src;tools/aero29/adapters'
& $py -m tools.fw_study_1.taper.geometry --paper $paper --foil $foil --output $out
& $py -m tools.fw_study_1.taper.compare --geometry "$out/geometry.json" --observations "$out/figure7-observations.csv" --output $out
```
