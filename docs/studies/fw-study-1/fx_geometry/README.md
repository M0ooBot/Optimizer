# FX 63-137 geometry audit

G01–G04 compare the as-specified CHK-STD-1 article with the shapes supplied to VSM, AVL and lifting line. This audit evaluates zero aerodynamic states.

## G01 · Article reconstruction

The thesis identifies CHK-STD-1 as a rectangular AR 4 validation article. Table 5.1 gives the mean chord as 0.29167 ft and the span as 1.16667 ft, consistent with 3.5 and 14 in. The reconstruction uses 88.9 mm chord, 355.6 mm span, 0.03161284 m² reference area and the quarter-chord pitch datum at 22.225 mm aft of the nominal leading edge. The nominal straight quarter-chord line, zero twist, constant section and full-width tip edges follow the rectangular drawing and description. The wing spans the centerplane continuously. The planform convention uses zero incidence when the nominal chord is aligned with the tunnel stream. The mounted specimen's zero offset and twist distribution are unavailable. [Thesis Table 5.1, p. 59](https://fileserver-az.core.ac.uk/download/pdf/10208582.pdf#page=75) · [Thesis §3.9.2 and profile drawing Fig. 3.13, pp. 33–34](https://fileserver-az.core.ac.uk/download/pdf/10208582.pdf#page=49)

The 69 independently transcribed Appendix A points are in ordered upper-TE–LE–lower-TE sequence and agree at the published six-decimal precision with the frozen coordinates. The table gives a 0.4811 mm vertical trailing-edge gap and 0.5326 mm direct distance between endpoints. The text describes a 0.020 in, or 0.5080 mm, target. Its definition of thickness at the edge is unspecified. The two table endpoints differ in x by 0.2285 mm, so the numbers do not establish a fabrication departure. No smoothing or alignment to aerodynamic data entered the transcription. [Thesis Appendix A, p. 119](https://fileserver-az.core.ac.uk/download/pdf/10208582.pdf#page=135) · [Section points](appendix-a-independent.csv) · [Provenance](audit/geometry-audit.json)

The vertical wing hung from a ceiling-mounted sting at one tip, with the sting at the quarter chord. Fig. 4 shows the free lower tip and a gapped mirror sting used for an interference test. It supports the gross rectangular silhouette. It gives no dimensioned tip radius, sting penetration, nose fillet, cap detail or metrology for either tip. The nominal reconstruction treats the two tips alike and leaves out the sting. The historical interference tests at Re 30k and 60k and the oil image at Re 90k, 9° provide context. They leave mounting effects and quantitative separation positions at the two benchmark Reynolds numbers unresolved. [Conference paper §II.B, p. 2](https://m-selig.ae.illinois.edu/pubs/AnandaSukumarSelig-2012-AIAA-2012-3026.pdf#page=2) · [§II.F and Fig. 4, pp. 5–6](https://m-selig.ae.illinois.edu/pubs/AnandaSukumarSelig-2012-AIAA-2012-3026.pdf#page=6)

## G02 · Physical uncertainty

Appendix A gives specified coordinates. The rectilinear silhouette and centered quarter-chord line are reconstructed nominal geometry. The published photograph qualitatively shows the mounted article. No as-built sectional measurements, scan, peak tip radius, twist survey, incidence calibration residual, or measurements of the as-built trailing-edge gap were found. The quoted ±0.005 in (0.127 mm, 0.143% chord) is a process capability stated for stereolithography. Its interpretation as a signed local bound for this specific article, and any correlation over the chord or span, are unknown. It cannot constrain the final tip shape, mount offset or zero setting. Printed coordinate rounding is roughly ±0.000045 mm per ordinate and separate from curvature uncertainty. The first nonzero nose station is at x/c 0.00107, and the piecewise-linear tabular interpolation has no finite tangent radius at the LE. [Thesis §3.9.2, p. 33](https://fileserver-az.core.ac.uk/download/pdf/10208582.pdf#page=49)

## G03 · Geometry used by the solvers

| Model | Representation inspected |
|---|---|
| VSM rib | 64 native flat vortex panels on straight quarter-chord ribs. The force direction and circulation conventions use different panel stations. The setup samples the Appendix A coordinates for its section table, then AeroSandbox normalizes and fits each identical section to the NeuralFoil eight-weight-per-side input. Thickness and camber enter through the section polar. |
| Native LL | 64 native chord-plane panels. Geometry setup was executed up to its exact freestream boundary to capture panel vertices, center quarter chords and blended profile objects. Panel airfoils are spline-repaneled even for identical endpoints. AeroSandbox normalizes and fits the resulting sections before the NeuralFoil calls. Thin flat panel geometry is deliberate. |
| Native AVL | 192 strips with 12 chordwise stations, identical full-size geometry in the newly emitted and archived deck. The original and reproduced AFIL files agree to their six-decimal output precision. AVL uses the imported camber, spaced over its thin lattice, and the deck's CLAF 1.105424. Internal AVL camber slopes and exact vortex/collocation z positions were not extracted, so results for the emitted AFIL do not certify those internals. The native archived strip LE and chord are included. |

Historical flow5 and MachUpX results remain archived. Their internal shapes were outside this geometry extraction. No control or hinge is defined for CHK-STD-1. Sweep and twist are zero by construction, so the projected span and streamwise section axes coincide with the geometric ones. VSM and LL recover the nominal projected area to floating-point precision. Historical LL/AVL input chord 76.2 mm, span 304.8 mm, area 0.02322576 m² and datum 19.05 mm are the separate 6/7 reconstruction. Its AR is the same and its chord-based Reynolds-matched speed is 7/6 of the full-size value at fixed viscosity. [Planform comparison](audit/planform-comparison.csv) · [Native stations](audit/lattice-stations.csv) · [VSM and LL panel vertices](audit/lattice-vertices.csv) · [AVL deck](audit/avl-emitted/wing.avl) · [Original full-size archive](../../fw3-issue-28/tunnel/ananda-full-size-raw.tar.gz) · [Historical scale](../../fw3-issue-28/tunnel/ananda-raw.tar.gz)

## G04 · Quantified discrepancies

| Representation | TE vertical gap (mm) | Maximum thickness (mm) | Maximum camber (mm) | Near-nose fitted radius (mm) |
|---|---:|---:|---:|---:|
| Specified Appendix A | 0.4811 | 12.1737 | 5.2923 | 1.720 |
| VSM NeuralFoil input fit | 0.5937 | 12.1877 | 5.3086 | 1.695 |
| LL panel section before fit | 0.4811 | 12.1824 | 5.3078 | 1.871 |
| LL NeuralFoil input fit | 0.5959 | 12.1879 | 5.3051 | 1.693 |
| AVL emitted AFIL | 0.4811 | 12.1737 | 5.3064 | 1.869 |

The VSM and LL fits add about 0.113–0.115 mm to the table's vertical TE gap. The maximum fixed-x pointwise thickness differences versus the specified tabulation are +0.203 mm for VSM, +0.202 mm for the LL fit and +0.220 mm for the AVL AFIL. They lie within the first 0.07% chord, where the reference and fits interpolate differently between sparse nose points. The maximum fixed-x camber differences are +0.0362, +0.0339 and +0.0284 mm respectively. A circle fit using all points through x/c 0.012 increases the nominal radius estimate to 1.929 mm and changes the estimated solver-to-table deltas substantially. The report therefore records both fit windows. The geometric offsets have no demonstrated aerodynamic magnitude yet. [Per-station differences with signed maxima and locations](audit/section-differences.csv) · [Section coordinates](audit/section-coordinates.csv.gz)

![FX reference section and solver geometry with nose and trailing-edge detail](audit/fx-geometry.png)

## Reproduction

Run with the same pinned VSM 2.3.0, AeroSandbox 4.2.10 and NeuralFoil 0.3.3 environment as the original adapters. The archived score imports also require psutil 7.2.2 and openpyxl 3.1.5. From the Study 1 checkout with `src` on `PYTHONPATH`, use a fresh destination.

```powershell
& $py -m tools.fw_study_1.fx_geometry.audit --output $env:TEMP/fx-geometry-audit
```

The geometry script never starts an AVL process, invokes NeuralFoil inference, or advances a VSM or LL aerodynamic state. [Locked geometry sensitivity protocol](G05-G06-PROTOCOL.md)
## G05–G06 · Matched sensitivities

Every tolerance-sized section variant keeps full-size reference dimensions and the original speed and continuation. No position moves more than 0.127 mm. The 6/7 case uses its own reference dimensions and is excluded from physical scores. The rounded-tip-style hypothesis applied a linear chord contraction around the fixed quarter-chord line over the final 3% of each semispan. The modeled projected area falls from 0.03161284 to 0.03156542 m², while coefficient normalization stays nominal. The 0.020 in TE hypothesis moves each endpoint vertically by just 0.01344 mm while retaining the source difference in x between endpoints. [Locked protocol and perturbations](G05-G06-PROTOCOL.md) · [Run cost](sensitivity/timing.json)

| Attached quantity, tolerance-sized cases | VSM variation at Re 80k | VSM variation at Re 100k |
|---|---:|---:|
| CL at fixed incidence | −0.0198 to +0.0171 | −0.0092 to +0.0075 |
| Cm at fixed incidence | −0.00331 to +0.00364 | −0.00350 to +0.00379 |
| Total CD at matched lift | −0.00162 to +0.00188 | −0.00105 to +0.00121 |

At 80k, the geometry range reduces but does not span the attached VSM discrepancy at any of the ten common measured points. The branch MAE remains 0.0977–0.1235, above the proposed 0.05 comparison target. At 100k the VSM range spans three of ten measured attached points and reduces a portion of the discrepancy at the other seven. The MAE is 0.0131–0.0194. VSM retains lower attached CL error than LL and AVL across the common tolerance-sized variants at both Reynolds numbers. LL's largest attached geometry shifts are −0.0265/+0.0201 CL at 80k and −0.0095/+0.0078 CL at 100k. Replayed native AVL geometry changes shift attached CL by −0.00494 to +0.00512, covering a portion of the discrepancy at all ten measured points per Reynolds number. The ranking has no reversal on these full-coverage states. The exploratory tip variant has no matched LL run because its additional span section would change LL panel count. Neither near agreement nor a residual range including zero identifies a physical shape error. [Pointwise signed changes and residuals](sensitivity/geom-point-residuals.csv) · [Residual ranges and coverage](sensitivity/geom-residual-ranges.csv) · [Paired scores](sensitivity/geom-paired-errors.csv)

The two exploratory variants change VSM attached CL by +0.0016 to +0.0021 for the TE hypothesis and less than 0.00026 in magnitude for the reduced tip chord. No VSM variant produces a bounded sampled peak. The tested variants leave neither a physical maximum nor an explanation of the 80k attached discrepancy established. The separate 6/7 matched-Re replay differs in CL by at most 6.5 × 10⁻¹⁵ for VSM, 0.000445 for LL and 8.0 × 10⁻¹⁵ for AVL when normalized by the corresponding dimensions and datum. It adds no independent measurements. [Peak comparison](sensitivity/geom-peaks.csv) · [VSM scale replay](sensitivity/historical-size-vsm-comparison.csv) · [LL scale replay](sensitivity/historical-size-ll-comparison.csv) · [AVL scale replay](sensitivity/historical-size-avl-comparison.csv)

![FX CL residual bands for VSM, native LL and AVL across tolerance-sized shapes](sensitivity/geom-residuals.png)

Run the variant batches after the primary FX replay. The four local worker processes each have one math thread. The first G05 attempt preserved its failure details. The regression exercises the missing LL status key without invoking its solver. Final variant wall time with preparation was 42.79 s and full reduction finished in 55.81 s. The maximum individual VSM/LL worker high-water working set was 337.7 MiB. The separate AVL WSL run used the archived binary by exact SHA-256 and matched the original baseline to 9 × 10⁻¹⁶ CL. It used 94.65 s end-to-end with up to five worker processes, reaching a maximum of 253.8 MiB per Windows worker. That memory excludes the WSL solver process. Each of its 156 actual zero-Mach native cases has 192 span strips, matching the nominal count. The same normalized zero-Mach coefficients apply at the two Reynolds labels because this inviscid AVL setup is independent of Reynolds number. The first bridge attempt retained a Windows absolute AFIL path and AVL silently solved a zero-camber section. The archived parity gate identified the failure before any variants. The corrected bridge verifies the local airfoil references before startup and rejects native file refusal. [Initial VSM/LL batch note](initial-batch-note.txt) · [Failed AVL baseline raw](avl-initial-baseline/baseline-avl-raw.tar.gz) · [Corrected AVL parity](avl-sensitivity/baseline-avl-parity.csv) · [AVL input, cost and build provenance](avl-sensitivity/avl-sensitivity-timing.json)

```powershell
& $py -m tools.fw_study_1.fx_geometry.sensitivity --baseline $env:TEMP/fx-benchmark/vsm-cold.csv --output $env:TEMP/fx-variants --workers 4
& $py -m tools.fw_study_1.fx_geometry.avl_wsl --output $env:TEMP/fx-avl-variants --join-into $env:TEMP/fx-variants --workers 5
& $py -m unittest tools.fw_study_1.fx_geometry.test_sensitivity
```
