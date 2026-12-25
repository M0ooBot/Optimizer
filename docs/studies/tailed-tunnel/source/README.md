# Tunnel models with a wing and a tail

Geometry and measurements only. Nothing here is a prediction, and the slopes are left out on purpose so the solver setup can be built blind.

| | Primary | Second |
|---|---|---|
| Report | [NACA Report 678](https://ntrs.nasa.gov/citations/19930091753), model from [Report 540](https://ntrs.nasa.gov/citations/19930091613) | [NACA TN 1478](https://ntrs.nasa.gov/citations/19930082131) |
| Wing | Aspect ratio 6, taper 2, unswept quarter chord, 18% root to 9% tip | Aspect ratio 6, taper 2, 10% thick, 1° washout |
| Tail | Elliptical, 9% thick, on the body axis | Vee tail at 35°, 47° and 55°, 8% thick |
| Settings | 0°, −4°, +4° and off; wing high, middle and low | 4.5°, 0°, −5°, −9.5° and off |
| Also tested | Wing alone, body alone | |
| Reynolds and Mach number | 3.1 million, about 0.06 | 2.8 million, 0.35 |
| Data | Tables, plus plotted points | Plotted points |
| Files | `geometry.json` | `geometry-vtail.json` |

Report 678 comes first because its thickness is large enough to show `CLAF`, it has three tail settings and a wing-alone run, and its lift and moment are tabulated.

## Geometry checks

`check_geometry.py` measures the JSON and the contours and compares them with every redundant number the reports print. All rows are in [geometry-checks.csv](geometry-checks.csv). The rebuilt outline is drawn over the originals for the [678 tail](overlay-geometry-678-tail.jpg) and [TN 1478](overlay-geometry-1478.jpg).

An [independent review](../geometry-review/README.md) read the reports separately and found no wrong printed dimension. Its corrections are included here.

**No mismatch is left open.** TN 1478 draws its wing 2.3 in too far forward in the plan view of figure 4. The printed 45.42 in is right: [MR L6D12](https://ntrs.nasa.gov/citations/19770022115) prints it for the same model, a quarter-scale Bell XS-1, with its first tail. [RM L8G29a](https://ntrs.nasa.gov/citations/19930085511) agrees for another model of the same aircraft.

Differences above 0.5%:

| Item | Report | Rebuilt | Why |
|---|---:|---:|---|
| 678 tail semispan | 5.51 in | 5.46 in | The ellipse ends in a point; the model stops where the chord is 0.42 in |
| 678 tail area inside the body | 4.08 sq in | 4.03 sq in | Straight segments, and a table of body diameters |
| 678 low wing tangent to the body | 1.08 in | 1.10 in | k/c is printed to 0.01 |
| 678 tail pivot, scaled | 2.31 in | 2.323 in | Drawing accuracy; 2.323 is printed |
| 678 extra wall upwash | 0.152 to 0.166 | 0.154 to 0.169 | Two methods, the review's and a closed form; 0.16 is used |
| 1478 wing 40% line, plan view scaled | 43.1 in | 45.42 in | The plan view is misdrawn |
| 1478 wing 40% line, side view scaled | 45.7 in | 45.42 in | Drawing accuracy; 45.42 is printed |
| 1478 aspect ratio | 6 | 6.03 | Printed as a whole number |
| 1478 mean chord leading edge | 1.70 in | 1.65 in | The report's own chords give 1.65 |
| 1478 tail heights, scaled | 6.12, 23.7 in | 6.25, 24.1 in | Drawing accuracy; 6.25 is printed |

## Traps

- **Fit an intercept to Report 678.** The symmetrical combinations 314 and 325 still lift at zero angle, by about 0.25°. Compare slopes and increments, not absolute values.
- **Do not compare TN 1478's absolute zero-lift angle.** MR L6D12 differs from it by about 0.8° on the same wing and body.
- **The Report 678 wing is 15.0% thick at mid semispan, not 13.5%.** It was built with straight lines between the root and tip sections. The JSON has sections at each quarter of the semispan so that interpolating t/c, or `CLAF`, stays close.
- **Report 678 uses a 5.000 in chord.** That is area over span, not the 5.185 in aerodynamic mean chord.
- **The moment point moves with the wing.** It is the wing quarter-chord line, so each configuration carries its own `moment_point_m`. This key and any other not in the agreed format are additions to the agreed format.
- The quarter point is measured from body station 0, not from the nose 0.156 in ahead of it.
- TN 1478 is at Mach 0.35. Compressibility raises the lift slope by an amount comparable with `CLAF`, so both solvers need the same treatment.
- **Report 678 gives the tail setting relative to the wing,** and angle of attack from the wing chord. The JSON gives settings relative to the body axis, with `report_alpha_minus_body_alpha_deg` for the difference.
- Vee-tail settings turn about the panels' line of intersection, not about each panel's own axis.

## Weakest facts

Ranges for sensitivity runs are in each JSON file under `sensitivities`.

- **Report 678:** plaster fillets at the wing root on most combinations. Combinations 321 to 323 have none and cover tail off, 0° and −4°, so they are the cleanest set. Their wing is set at 4° to the body. Dihedral is never stated; zero is used, with ±0.5° as a sensitivity. Twist is printed as zero in [Report 627](https://ntrs.nasa.gov/citations/19930091703), which tested this wing alone.
- **TN 1478:** the stabilizer pivot is not given. The body is scaled from the drawing, with width from the plan view and height from the side view, good to about 0.45 in in half width. The dorsal trunk under the tail is not modelled.

## Measurements

[measurements.csv](measurements.csv) holds 209 rows. Coefficients use the reference values in the JSON files, with lift normal to the stream.

- **Report 678 tables** are at 0°, 4° and 12°. Combinations are sums of up to three table entries, as the report instructs, so rounding is up to 0.0015. They reproduce the zero-lift moments in the report's own Table V to 0.003. Drag is the report's "effective profile drag", in its own column.
- **Plotted points** were read by eye and again by template matching. Where a Report 678 point is also tabulated, the two agree to 0.003 in lift and 0.0013 in moment, rms over 31 points. Angles for those points are inferred from their 2° spacing. TN 1478 has no table to check against. Overlays: [678](overlay-report-678.jpg), [TN 1478](overlay-tn-1478.jpg).
- Two TN 1478 points have a lift that differs by about 0.025 between its own moment and angle plots. They are marked. Its drag was not read.

| Correction | Report 678 | TN 1478 |
|---|---|---|
| Walls, angle of attack | **Not applied.** `alpha_free_air_deg` adds 0.380° per unit lift | Applied |
| Walls, tail moment | **Not applied.** The tail sees about 0.16° more upwash per unit lift, range 0.13° to 0.17° | Cm + 0.0222 CL applied. **Unproven for tail-off data** |
| Walls, curvature over the wing chord | **Not applied.** 0.03° per unit lift | Included in the angle correction |
| Support tares | Applied; strut interference on the model ignored | Applied |
| Blockage | Not mentioned | Applied |

The two readings of TN 1478's tail-off moment are as plotted, or less 0.0222 CL. The report prints one formula with no exception. The method it cites, [ARR L5G31](https://ntrs.nasa.gov/citations/19930092671), corrects only the tail's moment, so tail-off data should have none.

## Candidates not used

| Report | Reason |
|---|---|
| [TN 2175](https://ntrs.nasa.gov/citations/19930082786) | Best reserve: wing alone, tail with no wing, two tail heights, wall corrections applied. One tail setting, 8% sections, small moment plot |
| [MR L6D12](https://ntrs.nasa.gov/citations/19770022115) | The TN 1478 model with a conventional tail, four settings and tail off, found during the review. A good third case, but the scan is poor |
| [TN 3481](https://ntrs.nasa.gov/citations/19930084279) | Aspect ratios 2, 4 and 6 with clean plots, but one tail setting and no wing-alone run |
| [Report 1096](https://ntrs.nasa.gov/citations/19930092137), TN 2381, TN 2382 | 45° sweep |
| [RM L7K13](https://ntrs.nasa.gov/citations/19930085787) | Vee tail, but 40° sweep and a circular-arc section |
| [TN 1766](https://ntrs.nasa.gov/citations/19930082439) | Propeller model. Set aside from its title and abstract |
| TN D-5700, TN D-5857, TP-1591 | Full-size aircraft with nacelles or propellers. Not opened |
| [TN 1369](https://ntrs.nasa.gov/citations/19930082007) | Isolated vee tails, no wing. Not studied in detail |

## Replay

```sh
S=docs/studies/tailed-tunnel/source
.venv/bin/python $S/build_geometry.py
.venv/bin/python $S/check_geometry.py [SCANS]
.venv/bin/python $S/build_measurements.py SCANS
```

`SCANS` is a folder of page images rendered from the NTRS PDFs. Each script lists the names and resolutions it needs.
