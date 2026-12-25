# Do our tunnel wings match the wings that were tested?

24 December 2026 · Issue #32 · Audit of the NACA TN 2284 and FX 63-137 comparisons in [fw-flow5-pitch](../fw-flow5-pitch/README.md)

**The FX 63-137 wing matches. The three NACA wings had small errors: tips 0.3 to 1.3% too far out and, on the swept wings, sections 4 to 6% too thin.** Correcting them moves the swept wings' dCm/dCL by 0.007 to 0.009. The published direction holds: `CLAF` 1 brings the moment slope closer to the tunnel on all three wings and makes the absolute moment slightly worse. The near-zero slope error quoted at 35° was partly luck.

Geometry was read back from the archived AVL decks and from the triangles flow5 makes from the archived input files, then compared with the page images of the reports.

## Verdicts

| Case | Geometry solved | Effect of correcting it |
|---|---|---|
| NACA 0° | Tip 1.3% too far out, area 1.9% too large | dCm/dCL −0.001, Cm +0.001 |
| NACA 35° | Tip 0.6% too far out, area 1.0% too large, sections 4% too thin | dCm/dCL +0.007, Cm +0.001 |
| NACA 45° | Tip 0.3% too far out, area 0.5% too large, sections 6% too thin | dCm/dCL +0.008 to +0.009, Cm +0.001 |
| FX 63-137, both Reynolds numbers | Matches in every dimension we could check | None needed |

Cm is at CL 0.3. The effects are for AVL.

## Printed against solved

| Quantity | NACA 0° | NACA 35° | NACA 45° |
|---|---:|---:|---:|
| Half area, printed (m²) | 0.2536 | 0.3149 | 0.3679 |
| Half area, rebuilt from figure 2 | 0.2549 | 0.3154 | 0.3678 |
| Half area, solved | 0.2583 | 0.3181 | 0.3698 |
| Tip position, printed (m) | 0.6614 | 0.7315 | 0.7894 |
| Tip position, solved | 0.6698 | 0.7356 | 0.7917 |
| Root chord, printed (m) | 0.4532 | 0.5617 | 0.6364 |
| Root chord, solved | 0.4532 | 0.5653 | 0.6439 |
| Root t/c, section normal to the quarter-chord line | 0.120 | 0.103 | 0.090 |
| Root t/c, solved in AVL | 0.120 | 0.098 | 0.085 |
| Moment point behind root leading edge, rebuilt (m) | 0.1131 | 0.3605 | 0.4932 |
| Same, used | 0.1140 | 0.3598 | 0.4914 |

flow5 solved the same planform as AVL to five digits. Reference area, chord and span are the printed values in both solvers. Rerunning the archived flow5 files reproduces the archived lift and moment. [All checks](checks.csv)

![Figure 2 of NACA TN 2284](tn2284-fig2.png)

- **Tip.** Figure 2 gives a second-degree curve that peaks at 40% of the tip chord, so it covers 40% ahead and 60% behind. The archive used 40% on both sides and added span to make up area. The printed semispan is already the furthest point of the tip. With the figure's curve, the rebuilt area is within 0.5%, 0.2% and 0.02% of print.
- **Section.** The report puts NACA 64₁-212 perpendicular to the quarter-chord line. The archive scaled its ordinates by the cosine of sweep. A true streamwise cut also crosses larger sections further inboard, and is thicker.
- **Root chord.** The printed swept root chords are 0.6 and 1.2% shorter than figure 2's own construction gives. We kept the construction, because it reproduces the printed areas.
- **Mounting.** A half model on a turntable flush with the tunnel floor. No body, strut, twist or control is described. The decks mirror the wing, which is equivalent apart from the floor boundary layer.

## Corrected NACA results

Slopes use −2° to 6°. The error is prediction minus tunnel. Mean absolute Cm error is at equal CL over the 6, 6 and 7 points used before, read again from the scan.

| Sweep | Tunnel dCm/dCL | Slope error, `CLAF` as written | Slope error, `CLAF` 1 | Slope error, flow5 thick 28 × 8 | Cm error, as written | Cm error, `CLAF` 1 |
|---|---:|---:|---:|---:|---:|---:|
| 0° | +0.024 | +0.0190 | −0.0034 | −0.0143 | 0.0073 | 0.0107 |
| 35° | −0.006 | +0.0270 | +0.0063 | −0.0092 | 0.0046 | 0.0094 |
| 45° | −0.043 | +0.0245 | +0.0052 | mesh refused | 0.0064 | 0.0090 |

[All reruns](reruns.csv), including the archived decks for comparison.

## How far these numbers can be trusted

- **The report never says where its quarter-MAC point is.** We take the trapezoid whose area equals the wing's, because its tip chord and MAC match the printed ones. Using the centroid of the real outline instead lowers the swept slopes by 0.006 to 0.007. Stretching the trapezoid to the printed semispan would raise them by 0.053 to 0.074. The swept-forward wings of the same report argue against that: with it, the `CLAF` 1 error is +0.06 to +0.08 swept back and −0.03 to −0.04 swept forward, while our choice gives +0.005 to +0.016 on all four swept wings. This is an inference that leans on AVL.
- **The thickness shape of the rounded tip is not given.** We hold the last full section to the tip. Shrinking the section with the planform instead leaves AVL's slopes within 0.001 but shifts its Cm at CL 0.3 by −0.015 to −0.029 on the swept wings. That is larger than the `CLAF` effect on absolute Cm. In flow5 it shifts Cm by only +0.002 but the 35° slope by +0.016.
- **The tunnel moments are scattered.** Neighbouring marks differ by up to 0.03 in Cm at 0°. A line through the marks below CL 0.45 gives slopes of +0.033, −0.001 and −0.066, against +0.024, −0.006 and −0.043 from the report's faired curves.

Slope errors below about 0.01 therefore should not be read as agreement. The `CLAF` effect on slope, 0.019 to 0.022, is about twice that.

## FX 63-137

Aspect ratio 4, no taper, square ends, moment at the quarter chord: all as described in AIAA 2012-3026. The deck's contour is the archived copy of the thesis coordinates, blunt trailing edge included, with t/c 13.7% and camber 5.95%. It lies within 0.0032 chords of the nominal UIUC contour, mostly because of the thicker trailing edge.

The large errors on this wing do not come from the dimensions we could check. At 4° the tunnel lift is 0.54 at Re 80,000 and 0.71 at Re 100,000, while AVL without viscosity gives 1.01. The paper reports laminar separation in this range.

Sensitivities, none of them corrections:

- AVL takes the mean line from ordinates at equal x, which is not exact at the slanted blunt edge. Using the paired points instead changes Cm by −0.002. [Table](reruns-fx.csv)
- The height of the sting axis is not given. If it is at mid-thickness, 0.047 chords above the chord line, AVL's Cm changes by −0.002 at 0° and +0.002 at 8°.
- Feeding AVL the nominal contour changes its Cm by −0.025, although thin-airfoil theory puts the two contours 0.005 apart. We did not find the cause. AVL's absolute Cm on this section is uncertain by about that much. This was a side run and is not in the script.

## Digitised points and moment transfer

- **NACA.** All 19 Cm points agree with a second reading of the scan within 0.0031, inside the stated ±0.006. The archive leaves out the lowest mark in each panel, near CL −0.03. Including it changes the mean errors by at most 0.002 and does not change the ranking. [Readings](readings.csv)
- **FX, Re 100,000.** Twelve points of the paper's vector curve, against its own axis ticks, match the archive within 0.00002 in Cm.
- **FX, Re 80,000.** The archive matches four rows of the thesis table within 0.0001, but we only have the archived copy of those rows. Three points read by eye from figure 9(b) agree within 0.003.
- **Transfer in `claf.py`.** Sign, axes and lever arms are right. Moving the reference in the 45° deck by 50 mm aft and 20 mm up and solving again gives the transferred value within 0.000006. No vertical arm is applied, and the NACA report does not mention one.

## What to change in fw-flow5-pitch

1. Replace the NACA table in `README.md` with the corrected one above, and `tunnel/naca.csv` with the matching rows of `reruns.csv`.
2. After "`CLAF` 1 improves the moment slope on the NACA wings and makes their absolute moment slightly worse", add that slope errors below about 0.01 are inside the uncertainty of the tunnel data and the moment point.
3. Say that absolute Cm on the swept wings also depends on a tip shape the report does not give.
4. "Absolute error is at matched CL over all digitised points" should say that the lowest mark of each panel was not digitised.
5. State that the flow5 rows are 28 × 8 meshes, and give the corrected 35° slope error of −0.0092 instead of −0.0157.
6. The FX table needs no change. Add that its errors are not explained by a geometry mismatch.

The statement in the archived issue #28 tunnel page that the real tip may reach beyond the published semispan is wrong for these wings.

## Not checked

- **The Ananda thesis.** Its hosts refused the download. The 88.9 mm chord, 355.6 mm span, the tested contour and the data tables rest on the copies made in issue #28. The chord does not matter to a solver without viscosity.
- Whether either model was measured after it was built. The FX paper gives a tolerance of about ±0.13 mm, or 0.0014 chords.
- How zero incidence was set on the FX wing. The paper says only that the encoder zero can be set anywhere.
- The wall corrections. Both reports applied their own. We read the NACA constants but did not derive them again.
- flow5 on the corrected 45° wing, and flow5 on finer meshes for any of these wings.

## Replay

From the repository root. Commit `7ee65fe` must be fetched. `FLOW5` is the folder made by [build.sh](../fw-flow5-pitch/flow5/build.sh) and can be left out. About 6 minutes.

```sh
PYTHONPATH=src:. .venv/bin/python docs/studies/tunnel-geometry-audit/audit.py AVL NEW_DIR FLOW5
```

Sources: [NACA TN 2284](https://ntrs.nasa.gov/api/citations/19930082940/downloads/19930082940.pdf), figures 1 to 6 and tables I and II · [AIAA 2012-3026](https://m-selig.ae.illinois.edu/pubs/AnandaSukumarSelig-2012-AIAA-2012-3026.pdf)
