# OpenFOAM span loading and numerical checks · P07

The three retained issue 28 fields reproduce every published 25 mm strip within
0.00000005 N. For bare B19 at 4°, the finer grid raises total lift by 9.38% while
the share within ±150 mm changes from 49.542% to 49.702%. The two grids support
the centre-load discrepancy at this condition. The difference in total lift,
the lower-resolution wall treatment and the untested transition response limit
what these fields establish about other quantities.

## B19 at the issue conditions

Frozen neutral sections, no motor, cutout or propeller flow, 9.6494354162 m/s,
293.15 K, 99535.9563 Pa, ρ = 1.1828451563 kg/m³ and
ν = 1.5330881413253555 × 10⁻⁵ m²/s. The exact B19 sections hash and full
reference definition are in the [frozen input manifest](../baseline/manifest.json).
The solver uses 0.2557684742 m² and 0.2911011777 m for coefficients in all B19
cases. Reported pitch is nose-up about the frozen forward cruise CG
(306.494 mm aft, 7.493 mm up), even at the fixed issue-test angles. This moment
reference makes comparisons possible without interpreting the neutral cases as
trimmed. The case JSONs retain the native body-axis forces and
moments about the aircraft datum and the full translation to the CG.

| Case | Cells | Lift, N | Drag, N | Pitch, N·m | ±50 mm lift, N | ±150 mm lift, N | ±150 mm share |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [Bare 0°, fine](b19-fine-0.json) | 719,232 | −0.9620 | 0.3208 | +0.0329 | −0.0240 | −0.0773 | 8.03% signed |
| [Bare 4°, coarse](b19-coarse-4.json) | 438,042 | 2.1351 | 0.3477 | +0.0913 | 0.3503 | 1.0578 | 49.54% |
| [Bare 4°, fine](b19-fine-4.json) | 719,232 | 2.3355 | 0.3391 | +0.0755 | 0.3941 | 1.1608 | 49.70% |
| [Finned 4°, original](b19-finned-4.json) | 729,729 | 2.3671 | 0.4407 | +0.0710 | 0.3987 | 1.1521 | 48.67% |
| [Bare 8°, fine](b19-fine-8.json) | 719,232 | 5.6341 | 0.5322 | +0.1129 | 0.8078 | 2.3828 | 42.29% |
| [Bare 12°, fine](b19-fine-12.json) | 719,232 | 8.8289 | 0.9048 | +0.1379 | 1.2080 | 3.5587 | 40.31% |

The fine-grid lift slopes are 0.8244 N/° from 0° to 4°, 0.8247 N/° from
4° to 8° and 0.7987 N/° from 8° to 12°. Over 8°–12° the centre gains less
lift per degree and the outermost bands gain more. The 12° sample reaches
CL 0.62684 and roughly 98% of the nominal 0.9192 kg weight at the issue
speed. Its 0.00606 N last-window range is small relative to the change in
lift. The highest 25 mm band loads are between 50 and 75 mm on either side. The
0° shares divide signed local loads by negative total lift.
The [published finned strips](../b19-4deg-strips.csv) cover ±475 mm and
integrate to 2.306669 N. The remaining 0.060438 N closes to the 2.367107 N
full-wing force. Comparing the two bare grids, drag changes by −2.49% and
pitch about the CG changes by −17.26%. Comparing bare to finned changes both
geometry and grid. Three correlated grids would be needed to characterize
numerical convergence independently of those changes.

![B19 span loads and incremental lift per degree](b19-sa-span.png)

## Settling and surface integration

OpenFOAM Foundation 14 build `14-a4867fc914c1` ran in Ubuntu under WSL with
the incompressible steady solver, fully turbulent Spalart–Allmaras,
`nutUSpaldingWallFunction`, inlet `nuTilda = 3ν`, bounded linear-upwind
momentum advection, upwind `nuTilda` and no prism layers. One solve at a time
used eight Scotch-decomposed MPI ranks. The original field limits were 400
iterations for the bare coarse issue case and 500 for the other issue cases.
The 0° and 8° replays started from uniform velocity on the exact saved fine
bare grid, with the same viscosity, relaxation and numerics.

| Case | Last-80 max initial residual | Last-80 lift range, N | Last-half minus first-half lift, N | Face median y+ | Max y+ |
| --- | ---: | ---: | ---: | ---: | ---: |
| Bare coarse 4° | 2.26e−5 | 0.00033 | +0.00015 | 49.59 | 183.17 |
| Bare fine 0° | 4.74e−6 | 0.000016 | +0.000008 | 27.10 | 102.65 |
| Bare fine 4° | 1.47e−5 | 0.00101 | +0.00049 | 27.69 | 99.82 |
| Bare fine 8° | 1.93e−5 | 0.00285 | +0.00140 | 28.67 | 108.27 |
| Bare fine 12° | 1.81e−5 | 0.00606 | +0.00299 | 29.76 | 116.63 |
| Finned 4° | 4.73e−6 | 0.000070 | +0.000033 | 48.26 | 179.03 |
| C4 fine 5° | 1.59e−4 | 0.01710 | +0.00862 | 26.16 | 99.39 |
| C4 sweep-only fine 5° | 1.44e−4 | 0.01634 | +0.00823 | 26.24 | 100.18 |
| C5 fine 5° | 1.11e−4 | 0.01371 | +0.00690 | 27.49 | 98.81 |
| C4 coarse 5° | 5.51e−5 | 0.00132 | +0.00064 | 45.39 | 179.89 |
| C4 sweep-only coarse 5° | 5.19e−5 | 0.00120 | +0.00058 | 45.40 | 180.66 |
| C4 fine 5°, step 800 | 4.88e−6 | 0.000631 | +0.000316 | 26.17 | 99.41 |
| C4 sweep-only fine 5°, step 800 | 4.84e−6 | 0.000607 | +0.000304 | 26.25 | 100.20 |

The force histories pair the same numerical iteration's forces, moments,
outer/outlet mass fluxes and worst initial residual per equation. The
issue recipe's reference limits for the last 80 iterations are
0.05 N force range, 0.025 N half-window drift, 10⁻⁴ initial residual and
10⁻⁴ relative mass imbalance. Report drag and pitch settling separately
using the same window in each JSON. Pressure uses the owner-cell value at
the zero-gradient wall. Shear is minus the OpenFOAM wall-shear-stress
vector times density and face area. A facet area fraction distributes each
integrated wall force into bins, with fractional end bins. The area-weighted
face centre supplies the moment arm. At fine B19 4°, force closes to
2 × 10⁻¹² N per component and nose-up moment to 4 × 10⁻⁸ N·m. Small residuals
and exact force closure check the numerics and reduction. Model accuracy requires comparison with
independent measurements.

The shear diagnostic measures surface area where traction on the wing points
against the freestream when projected onto its drag axis. Upper and lower
faces are classified by the direction of their area vectors. The reported
B19 0°, 4°, 8° and 12° fine-grid snapshots have zero reverse projected traction.
This is an observation of the steady model at its resolved wall scale.
A physical separation verdict requires near-wall flow measurements or
a validated wall-resolved model. Both the wall treatment and absent prism
layers limit resolution of laminar separation bubbles.

## Historical and measured checks

The C4, C4 sweep-only and complete C5 runs use bare, neutral wings at
8.45 m/s and the same warm atmosphere. The 5° angle is the highest requested
test below the 6° LL incidence-guard refusal in both C4 cases. Original
sections match the archived evaluation and shear hashes in the
[decision audit](../history/README.md). All three meshes use one bounding
box and wake envelope encompassing the three shapes, the issue fine recipe
(0.105 m background, surface / feature levels 5 / 6, wake level 2,
2.55-span margin, no layers), and a common C4 CG for pitch. The reference
areas and mean aerodynamic chords are those of each archived main wing.
| Fine 5° case | Cells | Lift, N | Lift inside ±150 mm | Lift inside 60% of semispan | Nose-up pitch, N·m |
| --- | ---: | ---: | ---: | ---: | ---: |
| [C4](c4-alpha-5.json) | 904,986 | 7.6810 | 42.058% | 76.682% | +0.02495 |
| [C4 sweep-only](c4-sweep-only-alpha-5.json) | 901,864 | 7.6840 | 42.419% | 77.067% | +0.13330 |
| [C5](c5-alpha-5.json) | 895,700 | 7.8146 | 40.347% | 73.854% | −0.17866 |

The isolated sweep change is +0.3856 percentage points inside 60%
semispan. Total lift changes by only 0.00294 N, smaller than the drift of
either calculation. Stock AVL at the same angle gives +0.3036 percentage
points and +0.08254 N. LL4 gives +1.0620 percentage points and +0.19619 N.
Absolute C4 CFD load at 5° is closer to stock AVL (8.4593 N and 77.328%
inside 60% semispan) than LL4 (4.2343 N and 61.985%). The C4 CFD and AVL shares
within ±150 mm differ by 0.097 percentage point. This is a fixed-angle
numerical loading comparison. All three CFD cases meet the force-settling limits
and miss the maximum initial residual criterion over the last 80 iterations.
The first C4 solution was reconstructed after retrying the postprocessor.
[Fixed-angle LL and AVL records](historical-ll-avl-5-6.json)

| 5° C4 sweep-only change | Coarse, step 500 | Fine, step 500 | Fine, step 800 |
| --- | ---: | ---: | ---: |
| Aircraft lift, N | −0.04704 | +0.00294 | +0.00248 |
| Lift gained within ±150 mm, N | +0.02856 | +0.02893 | +0.02918 |
| Lift share within ±150 mm, percentage points | +0.6071 | +0.3605 | +0.3657 |
| Lift share inside 60% semispan, percentage points | +0.7287 | +0.3856 | +0.3912 |
| Nose-up pitch at common CG, N·m | +0.11899 | +0.10835 | +0.10864 |

The [568,274-cell original](coarse-c4-alpha-5.json) and
[567,538-cell sweep-only](coarse-c4-sweep-only-alpha-5.json) share the fine
grid cases' background domain and wake envelope. The resolved inboard
force gain persists across both grids. The outer force loss and the net
lift difference are mesh-sensitive. For original C4, lift changes by
−0.3263 N on the finer grid while the ±150 mm share changes by only
+0.050 percentage point. Both coarse cases satisfy the residual and
settling checks at 500 steps. Restarting the
[original](continued-c4-alpha-5.json) and [sweep-only](continued-c4-sweep-only-alpha-5.json)
at step 500 on their existing fine grids reduced their final-window
residuals below 4.9 × 10⁻⁶ by step 800. The paired centre gain, moment
change and negligible net lift change persisted. The coarse-to-fine
difference in the net-lift response remains larger than the change
caused by continuing the fine pair.

The complete C5 redesign increases lift by 0.1336 N and shifts 2.828
percentage points of lift out of the inner 60% relative to C4. LL4 and
stock AVL also show an outward shift for the redesign, of 4.712 and 2.147
percentage points, respectively. This is opposite the sweep-only change.
The isolated effect and the full redesign therefore answer different
questions about the historical decision. The shapes also differ in pitch
at the common CG. Inferring first-section limit or trim requires the
local section limits and the actual CG and elevon. The plot shades the
C4 inner 60% band; C5's shorter bare semispan uses its own 60% band in the table.

![The historical angle comparison and isolated CFD sweep effect](history-sa-span.png)

### Diagnostic 6° comparison and matched lift

| Fine 6° case | Lift, N | CL | Lift inside 60% semispan | Nose-up pitch, N·m |
| --- | ---: | ---: | ---: | ---: |
| [C4](c4-alpha-6.json) | 8.46057 | .597063 | 75.6485% | +.03761 |
| [C4 sweep-only](c4-sweep-only-alpha-6.json) | 8.47711 | .598231 | 76.0151% | +.16160 |
| [C5](c5-alpha-6.json) | 8.58500 | .612418 | 73.1069% | −.17960 |

At this angle LL refuses these cases for the historical linear-load fit
because a section exceeds its incidence guard. The CFD inner-60 share change remains
+0.3666 percentage points at 6°, with +0.03460 N inside ±150 mm and
+0.12399 N·m nose-up at the common CG. The last-80 maximum initial residuals
are 1.73e−4 and 1.68e−4, with lift drift +0.00998 and +0.00970 N. Both 6° cases miss the last-window
residual criterion, so the fixed-angle results and the interpolation
that uses these endpoints are diagnostic.
The wall-function snapshots have reversed projected traction on
0.143% and 0.201% of the upper area. A physical separation assessment
requires flow evidence that resolves the boundary layer.

At common CL 0.569661, bracketed by the 5° and 6° CFD results and by
4° and 5° AVL, the CFD inner share changes from 76.1382% to 76.5264%.
AVL changes from 77.7413% to 78.1286%. These are nearly identical
sweep responses of +0.3882 and +0.3873 percentage points despite an
absolute share offset of about 1.6 points. The recorded LL attached
range ends below this CL. Replacing the 5° bracket with its
800-step continuation at the same CL changes the CFD paired difference
from +0.38816 to +0.39064 percentage points.

C5 shifts 2.542 percentage points of the lift out of the inner 60%
at fixed 6°. The shift persists at common CFD CL 0.577262, where the
inner shares are 75.998% for C4, 76.385% for sweep-only and 73.568%
for C5. The last-80 C5 maximum initial residual is 1.25e−4 and lift
drift +0.00808 N. [Matched load and span fractions](comparison.json)

The held-out measured control uses the rectangular AR 4 wing from Ananda,
Sukumar and Selig at Re = 100,000 and α = 4°. Thesis Table 5.1 identifies
the clean check standard as 3.5 in chord and 14 in span, more specific than
the abstract's general dimensions. The geometry uses the
[Appendix A coordinates](fx63137-ananda-coordinates.csv) with the finite
trailing edge and puts the moment datum at nominal quarter chord.
The first CFD check uses a 6/7 geometric scale (76.2 mm chord, 0.3048 m span,
0.02322576 m² area, 20.119268 m/s), retaining the same normalized airfoil,
AR and chord Reynolds number. Its 0.033779 m background cell matches the
B19 recipe's nominal cell size per span. For the incompressible model,
geometrically scaled dimensions and matched Re allow comparing dimensionless
coefficients. Compare a second grid at true scale (88.9 mm chord,
0.3556 m span, 0.03161284 m² area and 17.245086 m/s), with 0.033 m
background cells versus 0.039409 m for unchanged relative resolution.
The cases omit the tunnel walls and sting. The paper reports tunnel
corrections and turbulence below 0.1%, while both CFD runs use fully
turbulent SA with a wall function. The snapped trailing edge and absent
prism layers limit resolution.

The [hold-out source rows](fx63137-ananda-holdout.csv) are from the thesis,
run 0434aj at Re 100001.3. Appendix B (printed p. 123) supplies drag and
Appendix C (printed p. 153) supplies moment, with the same recorded lift
and angle in both tables. Linear interpolation to 4° gives (CL, CD, CM)
= (0.710744, 0.0791192, −0.142540) on the ascending branch and
(0.715222, 0.0778000, −0.150578) descending. They independently check
the [conference-figure extractions](../tunnel/ananda-reference-angles.csv).
The thesis gives illustrative relative uncertainties of 3.33% in CL,
2.72% in CD and 4.62% in CM for a worked example at Re 90,000 and 5°.
The Re 100,001.3 table gives integrated wing coefficients,
with no measured span loading at this condition.
[Conference paper](https://m-selig.ae.illinois.edu/pubs/AnandaSukumarSelig-2012-AIAA-2012-3026.pdf),
[thesis record](https://hdl.handle.net/2142/42319),
[Illustrative uncertainty calculation](https://fileserver-az.core.ac.uk/download/pdf/10208582.pdf#page=64),
[Table 5.1](https://fileserver-az.core.ac.uk/download/pdf/10208582.pdf#page=75),
[Appendix A](https://fileserver-az.core.ac.uk/download/pdf/10208582.pdf#page=135),
[Appendix B, run 0434aj](https://fileserver-az.core.ac.uk/download/pdf/10208582.pdf#page=139),
[Appendix C, run 0434aj](https://fileserver-az.core.ac.uk/download/pdf/10208582.pdf#page=169)

### Measured 4° result

| Coefficient | Tunnel ascending | Tunnel descending | Scaled SA, 666,724 cells | True-scale finer SA, 1,004,018 cells |
| --- | ---: | ---: | ---: | ---: |
| CL | 0.710744 | 0.715222 | 0.793178 | 0.774650 |
| CD | 0.079119 | 0.077800 | 0.081651 | 0.079235 |
| CM at quarter chord | −0.142540 | −0.150578 | −0.177989 | −0.172632 |

The true-scale finer grid reduces the lift overprediction from
10.90–11.60% to 8.31–8.99%. Its drag is 0.00012 / 0.00144 above the
ascending / descending measurements at the fixed angle. Its nose-down
CM exceeds the corresponding measured magnitudes by 0.03009 / 0.02205.
These changes with grid resolution are smaller than the remaining lift
and moment errors. The propagated uncertainty scales in the score
provide context from the thesis worked example. The test reports no
pointwise error bounds at Re 100k and 4°. Drag at matched CL and the
physical separation pattern require additional comparisons.

| SA run | Last-80 max initial residual | Last-80 lift range, N | Last-80 lift drift, N | Last-80 drag range, N | Last-80 pitch range, N·m | Median / max y+ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Scaled | 1.85e−5 | .00157 | +.000770 | .000105 | .0000224 | 21.12 / 67.74 |
| True-scale finer | 3.53e−5 | .00366 | +.001813 | .000253 | .0000648 | 18.52 / 57.34 |

Both are numerically settled by the issue criteria, with zero
reversed projected traction on the resolved upper walls. This distinction
matters when considering the steady SA recipe for transition-sensitive
forces. [Scaled case](fx63137-alpha-4.json),
[true-scale finer case](true-scale-fx63137-alpha-4.json),
[held-out errors](fx63137-holdout-score.json)

### Same-grid Reynolds comparison

The Re 80,000 replay copies the 1,004,018-cell true-scale Re 100,000
mesh with matching topology hashes and restarts from uniform fields.
The Re 80,000 and 100,000 setup files differ only in speed. Both use the
same density and viscosity, incident angle 4°, nominal quarter-chord
moment reference, 0.03161284 m² area, 0.0889 m chord, patch types and
turbulence dictionaries. In CAD coordinates `(span-left, up, forward)`,
the freestream vectors are `(0, +0.962365, −13.762462)` and
`(0, +1.202956, −17.203078)` m/s. Their up/downstream ratios give 4°.
The inlet `nuTilda/nu` stays at 3. This is the model's viscosity variable
ratio; it does not specify the tunnel's turbulence intensity.
[Re 80k raw observation rows](../tunnel/ananda-indexed-80k.csv),
[Re 100k raw observation rows](fx63137-ananda-holdout.csv)

| Same-grid case at 4° | CL | CD | Quarter-chord CM |
| --- | ---: | ---: | ---: |
| Re 80,000 SA | 0.752709 | 0.078542 | −0.166269 |
| Re 80,001.7 measured, ascending | 0.535052 | 0.085512 | −0.134213 |
| Re 80,001.7 measured, descending | 0.529796 | 0.084961 | −0.133937 |
| Re 100,000 SA | 0.774650 | 0.079235 | −0.172632 |
| Re 100,001.3 measured, ascending | 0.710744 | 0.079119 | −0.142540 |
| Re 100,001.3 measured, descending | 0.715222 | 0.077800 | −0.150578 |

The measured lift increase across the two Reynolds numbers is +0.17569
ascending and +0.18543 descending. The otherwise matched SA setup gives
+0.02194, or 11.8–12.5% of the observed increase. Measured CD falls by
0.00639–0.00716 while SA gives an increase of 0.00069. The Re 80k SA lift
overprediction is 40.7–42.1%, against 8.3–9.0% at Re 100k on the same mesh.
This compares two endpoints across the measured critical region and
leaves its onset Reynolds number unresolved.

| SA replay | Lift, N | Drag, N | Pitch, N·m | Last-80 max initial residual | Last-80 lift drift, N | Max relative mass-flux error | Median / max y+ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Re 80k | 2.67855 | 0.27950 | −0.05260 | 3.16e−5 | +.001039 | 8.22e−10 | 15.28 / 47.23 |
| Re 100k | 4.30723 | 0.44057 | −0.08533 | 3.53e−5 | +.001813 | 9.41e−10 | 18.52 / 57.34 |

The retained pressure and shear agree with the native force log within
4.39 × 10⁻¹³ N per component at Re 80k and 9.93 × 10⁻¹³ N at Re 100k.
The quarter-chord pitching moments close within 1.52 × 10⁻¹⁰ and
2.44 × 10⁻¹⁰ N·m respectively. [Re 80k case](true-scale-re80-fx63137-alpha-4.json),
[same-grid comparison and signed errors](fx63137-re80-holdout-score.json)

The tabulated airfoil's leading-point to trailing-edge midpoint line
tilts 0.138° relative to its tabulated x axis. The CFD uses the tabulated
axes and the nominal quarter chord. The reported tunnel angle can carry
a datum or correction uncertainty. An incidence shift of 0.138° alone
is small compared with the incidence scales inferred by dividing the lift
error by each branch's local measured lift slope. Those scales are
5.60–7.04° at Re 80k and 0.92–0.96° at Re 100k. They indicate the size
of a hypothetical angle explanation, with the larger Re 80k shifts well
outside the source brackets. They are not angle corrections. Freestream Mach is approximately 0.040 and 0.050. The conventional
linear compressibility factor changes the lift-curve slope by 0.081% and
0.126% at those Mach numbers. Such corrections are much smaller than
the measured discrepancies. [NASA compressibility relation](https://ntrs.nasa.gov/api/citations/20230003601/downloads/NASA%20TP-20220000355%20appxA.pdf#page=99)

Ananda and colleagues identify a change in the measured separation and
transition behavior around Re 90,000. The steady SA wall-function cases
lack a model for natural transition and provide limited near-wall
resolution. Eddy-viscosity closures can change their behavior as Re
changes without reproducing the physical transition. Convergence and
force closure verify the computed equations and reduction. The much weaker same-grid lift response points to the chosen low-Re
flow model and setup as the leading explanation. The present tests
cannot identify a unique cause among closure, wall treatment,
boundary conditions, geometry details and numerical resolution. An
implementation comparison would require the same turbulence model,
mesh and boundary conditions in another verified solver.
[Ananda et al., Figure 9 and discussion](https://m-selig.ae.illinois.edu/pubs/AnandaSukumarSelig-2012-AIAA-2012-3026.pdf#page=10),
[Rumsey and Spalart, AIAA 2008-4403](https://turbmodels.larc.nasa.gov/Papers/aiaa2008-4403lowRe.pdf#page=2)

## Full neutral pitch and next model

The finned neutral B19 grid ran at 12 m/s with 729,729 cells at 3.39444°
and 8.39444°. These angles bracket the saved power-off cruise angle at the
forward CG by 2.5°. Stability and moments use the same CG and MAC as the
[neutral AVL comparison](b19-finned-12ms-avl.json). The saved cruise command
is +4.86756° symmetric elevon. The neutral secant addresses the neutral
geometry. The cruise operating point and control authority require the
deflected geometry. [Frozen cruise state](../baseline/manifest.json)

| Condition at 12 m/s | CL | CD | CM at forward CG | Pitch, N·m |
| --- | ---: | ---: | ---: | ---: |
| [Finned neutral SA, 3.39444°](b19-finned-12ms-a3.39444.json) | .114665 | .029424 | +.021564 | +.13673 |
| [Finned neutral SA, 5.89444°](b19-finned-12ms-a5.89444.json) | .333968 | .034643 | +.004850 | +.03075 |
| [Finned neutral SA, 8.39444°](b19-finned-12ms-a8.39444.json) | .550994 | .046490 | −.012514 | −.07935 |
| [Coarser SA, 3.39444°](coarse-b19-finned-12ms-a3.39444.json) | .085671 | .033138 | +.027436 | +.17397 |
| [Coarser SA, 5.89444°](coarse-b19-finned-12ms-a5.89444.json) | .302850 | .037874 | +.010906 | +.06915 |
| [Coarser SA, 8.39444°](coarse-b19-finned-12ms-a8.39444.json) | .516326 | .050420 | −.005942 | −.03768 |
| Finned neutral AVL, 3.39444° | .070435 | .002117 induced | +.040400 | +.25617 |
| Finned neutral AVL, 5.89444° | .301891 | .006258 induced | +.028615 | +.18145 |
| Finned neutral AVL, 8.39444° | .533695 | .015466 induced | +.015923 | +.10096 |

| SA case | Last-80 max residual | Last-80 lift drift, N | Last-80 drag drift, N | Last-80 pitch drift, N·m | Median / max y+ |
| --- | ---: | ---: | ---: | ---: | ---: |
| 3.39444° | 7.19e−6 | +3.52e−5 | +1.79e−8 | −1.78e−6 | 58.39 / 214.76 |
| 5.89444° | 8.23e−6 | +1.13e−4 | +2.61e−7 | −6.05e−6 | 58.67 / 225.52 |
| 8.39444° | 8.47e−6 | +2.27e−4 | +1.35e−6 | −1.23e−5 | 58.53 / 239.47 |
| Coarser 3.39444° | 3.00e−7 | +1.11e−6 | −3.68e−9 | −4.39e−8 | 117.04 / 381.03 |
| Coarser 5.89444° | 1.03e−6 | +4.88e−6 | −9.26e−9 | −2.11e−7 | 116.96 / 387.04 |
| Coarser 8.39444° | 1.40e−6 | +8.67e−6 | +2.66e−8 | −3.80e−7 | 115.93 / 387.59 |

At the forward CG of 306.494 mm, SA gives a body-normal secant neutral
point 329.263 mm aft and 7.822% MAC static margin, versus 321.990 mm and
5.323% from same-angle AVL. The SA pitch and lift slopes through the
interval are −0.006816 CM/° and +0.087266 CL/°. The native AVL derivative
at the centre angle gives 321.882 mm aft. The separate saved deflected
AVL neutral point is 322.226 mm aft. The 7.273 mm SA–AVL secant difference
is 2.50% MAC, inside the study's ±3% MAC review band. It can still cross
zero margin for a CG between the predicted neutral points. The neutral
CM offsets at the shared low and high attitudes are −0.01884 and
−0.02844. Absolute pitch therefore matters independently of the neutral
point. [Neutral secants](comparison.json), [review band](../README.md),
[AVL centre-angle reference](../cruise/b19-neutral-pitch.json)

At 5.89444° direct neutral CFD gives CM +0.004850 versus direct AVL
+0.028615. The approximate CFD endpoint interpolant was +0.004525.
Using AVL's local symmetric-control derivative −0.005852 CM/° at the
same state, the direct neutral moment difference is equivalent to
+4.06° of AVL command at fixed α, beyond the ±2° review band. A linear
zero-CM calculation at that attitude gives +4.89° using the AVL
intercept and +0.83° substituting the direct CFD neutral intercept.
Both calculations use AVL's control derivative and allow lift to
change. They test sensitivity to the neutral moment intercept.
The CFD loads here use neutral elevons; comparing trimmed operation
requires the deflected geometry and a coupled lift and moment solution.
The 588,775-cell grid uses the same STL, background domain and wake
with surface and feature levels one lower. Its pitch slope is
−0.006676 CM/° and its neutral point is 329.055 mm aft (7.750% MAC
static margin). This differs from the saved-grid neutral point by
0.209 mm, or 0.072% MAC, while the difference from AVL persists.
At the shared attitude the coarser grid
gives neutral CM +0.010906, corresponding to +3.03° of AVL command by the
same local calculation. The grid dependence is about one degree of
equivalent command, and both grids still exceed the 2° review threshold.
[Direct equivalent command calculation](b19-finned-neutral-command-equivalent-direct.json),
[coarser grid equivalent command](b19-finned-neutral-command-equivalent-coarse.json),
[endpoint interpolation check](b19-finned-neutral-command-equivalent.json)

The bare SA grids at the issue speed give secant neutral points of
293.65 mm aft across 0°–4°, 295.18 mm aft across 4°–8° and 298.59 mm
aft across 8°–12°, all ahead of the 306.494 mm pitch reference. Those
are different geometry and speed conditions from the finned cruise secant.

A qualified deflected or transitional run requires additional geometry
and validation. The frozen B19 archive is a light export with hinge
references and no closed STEP. For a deflected run, generate closed surfaces from B19
using the saved left and right hinge endpoints and the tested command sign.
Retain the physical design's control gap and bracket when dimensions are
available, and state any sealed-gap assumption. Check the neutral and
deflected surface overlays, deflection angle, fin symmetry, mesh closure,
tessellation and gaps before carrying over the CG or comparing moments.
The present issue STL is a loft of the neutral light export through the
blend and fins and can be compared with a neutral CAD export on the same
grid settings before interpreting a geometry or trim difference.

For transition and drag, use a separate wall-resolved case with verified
layer coverage and y+ around or below one on the main wing, especially
at the leading edge, centre break, elevon and fin joints. The wall centre
distance estimate is ν/uτ, which is about 15–31 μm for uτ of 0.5–1.0 m/s
in warm air. Verify actual y+ on each candidate mesh. OpenFOAM 14 includes
a T3A flat-plate validation tutorial with `kOmegaSSTLM`, `gammaInt` and
`ReThetat`. Use it to verify local model and field setup, then run the
measured wing with a documented inlet turbulence intensity, length scale
and surface condition. Test sensitivity to those inputs near the measured
transition regime. Compare fully turbulent SST and SST-LM on the same
layered grid first. A third related grid and independent domain check are
needed to assess spatial convergence. Inspect near-wall reversal and
spanwise loading at adjacent angles. For non-settling forces, use a
time-resolved run with a defined averaging interval before interpreting
separation. [OpenFOAM 14 SST-LM](https://cpp.openfoam.org/v14/classFoam_1_1RASModels_1_1kOmegaSSTLM.html),
[OpenFOAM 14 layer controls](https://doc.cfd.direct/openfoam/user-guide/snappyhexmesh)

## Replay

Run from the study worktree under Ubuntu with OpenFOAM 14 installed under
`/opt/openfoam14` and a Python 3 environment with NumPy, SciPy and matplotlib.
Case generation was tested with the CFD project generator
`cfd/foam_case.py` from commit `ac096957368c1ebcfb6f4d2325e74c6019cc1897`.
Its checked-out file SHA-256 was
`9e0b440e59ea8d397dbbd72b68fe7d8bd0935671e10b4ad5576d25585c4ff754`
with CRLF and
`8d9259a7bad4e3ac17e940e6ac9db3f601b921864bd77a75506befb55f041e0e`
with LF. Pass that project's parent of the `cfd` package to the launchers.

~~~sh
export PYTHON=~/.venvs/pr27-fixes/bin/python
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH="$PWD/src:$PWD"
a=~/fw1-b/iteration19/audit
s=~/aero29-cfd
d=docs/studies/fw3-issue-28/cfd
h=~/repos/Optimizer-fw3-loop/designs/flying-wing-1/runs
shear=runs/aero29-history/c4-sweep-only/sections.json
cfd="/mnt/c/Users/M0obo/OneDrive/Documents/ChatGPT/CFD"
mkdir -p "$s"

bash tools/aero29/cfd/run-b19-sa.sh "$a/mesh5" "$s/b19-issue28-sa-0-8"
bash tools/aero29/cfd/reduce-b19-sa.sh "$a" "$s/b19-issue28-sa-0-8" "$s/yplus-retained" "$d"
bash tools/aero29/cfd/run-history-sa.sh "$h" "$shear" "$cfd" "$s/history-sa-5" 5
bash tools/aero29/cfd/run-followup-sa.sh "$h" "$shear" "$cfd" "$a" "$s" "$d/fx63137-ananda-coordinates.csv"
"$PYTHON" tools/aero29/cfd/reduce-new-sa.py "$s"/history-sa-5/*-alpha-5 --output "$d"
"$PYTHON" tools/aero29/cfd/reduce-new-sa.py "$s"/history-sa-coarse-5/*-alpha-5 --name-prefix coarse- --output "$d"
"$PYTHON" tools/aero29/cfd/reduce-new-sa.py "$s"/history-sa-5-continued/*-alpha-5 --name-prefix continued- --output "$d"
"$PYTHON" tools/aero29/cfd/reduce-new-sa.py "$s"/history-sa-6/*-alpha-6 "$s"/reference-sa/fx63137-alpha-4 --output "$d"
bash tools/aero29/cfd/reduce-b19-sa.sh "$a" "$s/b19-issue28-sa-0-8" "$s/yplus-retained" "$d" "$s/b19-issue28-sa-12/alpha-12"
bash tools/aero29/cfd/reduce-finned-pitch.sh "$s/b19-issue28-full-sa-12" "$d"
bash tools/aero29/cfd/run-reference-true-scale-sa.sh "$d/fx63137-ananda-coordinates.csv" "$cfd" "$s/reference-sa-true-scale"
bash tools/aero29/cfd/replay-reference-reynolds-sa.sh \
    "$s/reference-sa-true-scale/fx63137-alpha-4" "$s/reference-sa-true-scale-re80" 80000
"$PYTHON" tools/aero29/cfd/reduce-new-sa.py "$s"/reference-sa-true-scale-re80/fx63137-alpha-4 \
    --name-prefix true-scale-re80- --output "$d"
"$PYTHON" tools/aero29/cfd/reduce-new-sa.py "$s"/reference-sa-true-scale/fx63137-alpha-4 --name-prefix true-scale- --output "$d"
"$PYTHON" tools/aero29/cfd/ananda_holdout_score.py "$d/fx63137-ananda-holdout.csv" \
    "$d/fx63137-alpha-4.json" "$d/true-scale-fx63137-alpha-4.json" --output "$d/fx63137-holdout-score.json"
"$PYTHON" tools/aero29/cfd/ananda_holdout_score.py "$d/../tunnel/ananda-indexed-80k.csv" \
    "$d/true-scale-re80-fx63137-alpha-4.json" --compare-higher-re "$d/fx63137-holdout-score.json" \
    --output "$d/fx63137-re80-holdout-score.json"

b19=~/fw1-b/iteration19/flying-wing-1/runs/development_screen-a2f7ff2f38ca418da9bb273e6b6df495
"$PYTHON" -m tools.aero29.history.loading --c4 "$h/evaluation-d1e95959b4c04e938044dffe99e0a22b" \
    --c5 "$h/evaluation-a98640351aea43c1a0bcac408357a177" --b19 "$b19" --models bare --cases c4 c4-sweep-only c5 \
    --alphas 5 6 --no-limit-fit --avl ~/.local/bin/avl --match-cl .54 .56 .58 \
    --output "$s/historical-ll-avl-5-6" --summary "$d/historical-ll-avl-5-6.json"
"$PYTHON" -m tools.aero29.cfd.avl_finned_pitch --run "$b19" --manifest "$d/../baseline/manifest.json" \
    --avl ~/.local/bin/avl --raw "$s/finned-avl-12ms" --summary "$d/b19-finned-12ms-avl.json"
"$PYTHON" -m tools.aero29.cfd.avl_equivalent_command --run "$b19" --manifest "$d/../baseline/manifest.json" \
    --avl ~/.local/bin/avl --avl-neutral "$d/../cruise/b19-neutral-pitch.json" \
    --cfd-endpoints "$d/b19-finned-12ms-a3.39444.json" "$d/b19-finned-12ms-a8.39444.json" \
    --output "$d/b19-finned-neutral-command-equivalent.json"
B19_SPEED_M_S=12 bash tools/aero29/cfd/run-b19-sa.sh \
    "$a/meshFull" "$s/b19-issue28-full-center-sa-12" 5.89444
bash tools/aero29/cfd/reduce-finned-pitch.sh "$s/b19-issue28-full-center-sa-12" "$d" 5.89444
"$PYTHON" -m tools.aero29.cfd.avl_equivalent_command --run "$b19" --manifest "$d/../baseline/manifest.json" \
    --avl ~/.local/bin/avl --avl-neutral "$d/../cruise/b19-neutral-pitch.json" \
    --cfd-centre "$d/b19-finned-12ms-a5.89444.json" --output "$d/b19-finned-neutral-command-equivalent-direct.json"
bash tools/aero29/cfd/run-finned-coarse-sa.sh "$a/meshFull" "$s/b19-issue28-full-coarse-sa-12"
CASE_PREFIX=coarse- bash tools/aero29/cfd/reduce-finned-pitch.sh \
    "$s/b19-issue28-full-coarse-sa-12/cases" "$d" 3.39444 5.89444 8.39444
"$PYTHON" tools/aero29/cfd/compare_sa.py "$d"
"$PYTHON" -m tools.aero29.cfd.plot_history_sa "$d"
"$PYTHON" tools/aero29/cfd/plot_b19_sa.py "$d"
"$PYTHON" -m unittest tools.aero29.cfd.test_sa_reduce
~~~

The launchers create new case directories. The study keeps mesh, solver
dictionary, reconstructed terminal pressure, wall shear, velocity, y+ and
turbulence fields and force-history logs in the WSL scratch directory.
The earlier batch cleared redundant decomposed copies after checking the
reconstructed terminal evidence. The true-scale reference and subsequent
finned runs retain their rank checkpoints. The original issue archive
still contains its original fields. Individual CSVs retain raw lift,
pressure and shear contribution, normalized shares, wall area and sign
diagnostics.
The comparison script uses conservative strip splits and forbids
matched-CL extrapolation.
