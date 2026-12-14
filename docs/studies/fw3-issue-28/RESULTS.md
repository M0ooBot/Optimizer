# What should run alongside AVL?

[Open the report with figures](REPORT.html) · [Evidence verifier and replay index](EVIDENCE.md) · [Issue 28](https://github.com/M0ooBot/Optimizer/issues/28) · [PR #29](https://github.com/M0ooBot/Optimizer/pull/29) · [Study plan](README.md)

## Recommended roles

| Task | Recommendation | Evidence and limit |
|---|---|---|
| Attached lift and nonlinear response | **Add rib-aligned VSM first, as an experimental companion.** | It has the lowest attached lift error at both tested Reynolds numbers and captures part of the measured Reynolds response. Geometry, polar validity, and convergence restrict its use. |
| Matched-lift drag | **Use thick flow5 + XFOIL as a separate experimental audit.** | It leads the tested methods at both Reynolds numbers. Its low-Re error remains large. AVL + NeuralFoil adds only profile drag and gives larger paired errors than LL here. |
| Span loading, stability and trim | **Retain full AVL authority.** Consider thin flow5 as a separate pitch check. | AVL leads the original blind swept span comparison. Thin flow5 has the best FX pitch errors and a promising, unverified 45° span-shape diagnostic. |
| Physical separation, stall and launch | **Retain current production checks provisionally.** Leave decision authority open. | No tested method establishes physical stall across the measured branches. Keep original W7, the first-section stall screen, and hold candidate decisions that turn on disputed W7 alone. |

## Measured companion performance

The true-size FX 63-137 rectangular AR4 sweep compares five fixed attached angles from 0° to 8° against ascending and descending tunnel observations. Each error estimate has up to ten paired comparisons per Reynolds number across five angles. The same prediction is reused for the two observations where the method gives one state per angle. Drag is scored at common lift, within consecutive supported attached points. The native and adapter runs match geometry and Reynolds number with a 1.8% difference in speed due to their air states.

| Method | Fixed-angle CL MAE, 80k / 100k | Matched-lift total CD MAE, 80k / 100k | Fixed-angle Cm MAE, 80k / 100k |
|---|---:|---:|---:|
| Native AVL | 0.469 / 0.280 | — | 0.0691 / 0.0603 |
| Lifting line (LL) | 0.224 / 0.087 | 0.02985 / 0.00723 | 0.0407 / 0.0447 |
| VSM rib | **0.112 / 0.016** | 0.03102 / 0.01012 (8/10 at 100k) | 0.0414 / 0.0472 |
| Patched MachUpX nonlinear | 0.199 / 0.084 | 0.03048 / 0.00856 | 0.0419 / 0.0475 |
| Patched MachUpX linear | 0.220 / 0.136 (8/10 at 100k) | 0.03522 (8/10) / 0.00758 (6/10) | 0.0402 / 0.0483 (8/10 at 100k) |
| flow5 thick + XFOIL | 0.240 / 0.051 | **0.02525 / 0.00311** | 0.0333 / 0.0245 |
| flow5 thin inviscid | 0.221 / 0.038 | — | **0.0314 / 0.0226** |
| AVL Trefftz + NeuralFoil | 0.469 / 0.280 | 0.04260 (6/10) / 0.00967 (8/10) | 0.0691 / 0.0603 |

At 4°, the measured CL increase across Re 80k–100k is about 0.18. VSM predicts about +0.070 and patched nonlinear MachUpX +0.081. The tested flow5 modes predict essentially the same CL at both Reynolds numbers because the profile interpolation is uncoupled from circulation. VSM combines a measurable Reynolds response with the lowest attached errors across the sweep. Thin flow5's stronger fixed-angle pitch result adds a useful secondary check when geometry and coverage are verified. [Full comparison with curves and coverage](companion/README.md) · [Attached scores](companion/fx-attached-overview.csv)

On the 10/10 paired matched-lift comparisons, thick flow5 improves on LL at both Reynolds numbers. The difference between the measured and predicted drag at 80k is still material. The AVL + NeuralFoil add-on preserves AVL lift and moments by design. Its paired LL CD errors are 0.04162 at 80k and 0.00846 at 100k, smaller than the add-on on the same points. Count the induced and profile contributions once each. [Paired errors](companion/fx-drag-paired-with-ll.csv) · [AVL + NeuralFoil](cruise/ananda-avl-nf.md)

At 100k VSM continues to increase lift through 20° on the ascending path. Its descending screen supports seven of thirteen states there and eight at 80k. Patched nonlinear MachUpX is close on five of six 100k ascending high-angle points, with CL MAE 0.044 on those points. It fails at 20° and lacks usable high-angle descending coverage. LL peaks at 10° at both Reynolds numbers. Physical stall and hysteresis remain unresolved. [High-angle peaks and failures](companion/fx-peaks.csv) · [Adapter provenance](adapters/sweeps/README.md)

The NACA sweep tests breadth from 0° to 45° at Re 1.49–1.99 million. The original LL and AVL predictions alone were blind on the 45° case. In the retrospective runs, all ten 45° VSM cases carry a rounded-tip lifting-line geometry warning. MachUpX has polar coverage gaps. Thin flow5 returns five valid global states at each sweep and a 45° span-shape MAE of 0.022. The uncorrected strip sum differs from integrated lift by about 2.2 N, so this span error is diagnostic. Thick flow5 refuses the smallest 45° tip elements. [Coverage and span closure](companion/naca-companion-summary.csv) · [Original blind evidence](tunnel/README.md#p05--naca-tn-2284-approximately-ar-34)

On a common eligible −2° to 4° interval at 35° sweep, VSM gives dCL/dα of 0.0591/° versus 0.0599/° AVL and a published 0.0530/° through zero. Its linear dCm/dCL is −0.0136 versus +0.0132 AVL and −0.0059 in the measured reference. VSM predicts the wrong sign of moment slope at zero sweep. [Locally supported fits](companion/naca-near-zero-diagnostic.csv)

For 13-angle FX batches, AVL took 21.6–21.9 s, LL 2.2 s, VSM 1.4–3.9 s per continuation, nonlinear MachUpX 0.50–2.13 s per continuation and thick flow5 + XFOIL 3.7–4.3 s. The Python adapter timings exclude table precomputation, imports and launch. The flow5 timer includes launch and XFOIL. Compare production cost with equal end-to-end workloads. [Reference timing](companion/native-fx-timing.csv) · [Adapter timing basis](adapters/sweeps/README.md#status-and-timing)

## Integration plan

1. Run pinned VSM rib beside full AVL from the same geometry export, with shared planform, camber, twist, control geometry, flow state, incidence schedule and dimensional references. Preserve versioned geometry, section polars, transition assumptions and control and force conventions.
2. Save raw and reduced forces and strips with closure, convergence, geometry checks, polar coverage, local confidence, branch and initialization. Compare CL and Cm at fixed angle and loads at equal lift. Match equal valid lift for the separate thick flow5 total-drag audit and keep the alternate thin flow5 pitch comparison explicit.
3. Abstain when geometry, closure, convergence, or polar conditions miss the screen. Route disagreement to review with the production result and both validity records. Use the original W7 and LL paths until the task-specific comparison supports a change.
4. Validate on independent low-Re wings with different sweep, taper and control states. Require better paired errors with adequate, repeatable coverage and acceptable full-workflow cost before promoting any output. Measure separation and control effectiveness directly before granting physical stall or pitch authority.

[Locked scoring protocol](companion/protocol.md) · [Offline evidence checks and replay](EVIDENCE.md)

## Independent physical comparisons

- **NACA TN 2284, blind 45° holdout.** Weighted span-slope MAE over seven stations is 0.051 AVL and 0.176 LL. Measured dCL/dα is 0.0507/°, versus 0.0559/° AVL and 0.0353/° LL. Measured dCm/dCL is −0.043 versus −0.028 AVL and −0.198 LL after the 14.196 mm moment-datum translation. The frozen predictions remain archived. At Re 1.99 million this supports a swept geometry and attached-loading comparison. [Holdout predictions and errors](tunnel/README.md#p05--naca-tn-2284-approximately-ar-34) · [Datum correction](tunnel/naca-pitch-datum-correction.csv) · [Original NACA report](https://ntrs.nasa.gov/api/citations/19930082940/downloads/19930082940.pdf)
- **FX 63-137, AR4, 4°.** The 80k tunnel branches bracket CL 0.52980–0.53505, CD 0.08496–0.08551 and Cm −0.13421 to −0.13394. At 100k the values are CL 0.71074–0.71522, CD 0.07780–0.07912 and Cm −0.15058 to −0.14254. All available 80k solver predictions overpredict lift. At 100k VSM gives the nearest CL (0.71818), alongside CD 0.06736 and Cm −0.19779. True-size 100k SA gives CL 0.77465, CD 0.07924 and Cm −0.17263. The 6/7-size SA comparison gives CL 0.79318, CD 0.08165 and Cm −0.17799. [Indexed branches](tunnel/ananda-4deg-numeric-crosscheck.csv) · [True-size LL and AVL](tunnel/ananda-full-size-predictions.csv) · [Adapter comparison](adapters/followup/ananda-comparison.csv) · [100k SA cases](cfd/fx63137-holdout-score.json)
- **MH45, clean C. Fox section.** At Re 102,100 and 203,700, the common Kulfan contour reduces XFOIL's attached-lift bias from +0.2142/+0.1955 to +0.0393/+0.0100. NeuralFoil with that contour gives +0.0340/+0.0106. The original ranking was chiefly a contour effect over these five attached points per Re. Peak and drag comparisons retain contour and transition uncertainty. B19 uses different thicknesses and elevon geometry and exceeds the clean Re range at the cruise centreline. [Contour replay](sections/mh45-contour-summary.json) · [MH45 and B19 scores](sections/README.md)

### Why the tested steady CFD overpredicts FX lift

The physical wing shows a critical regime around Re 90k in a low-turbulence tunnel with natural transition. At 4°, measured CL rises by 0.176 ascending and 0.185 descending from 80k to 100k. The fully turbulent SA setup uses wall functions and no prism layers. It has no model for the onset of natural transition. Laminar separation and transition can change the pressure distribution that produces wing lift and pitch. [UIUC description of the measured critical Reynolds number](https://experts.illinois.edu/en/publications/low-to-moderate-aspect-ratio-wings-tested-at-low-reynolds-numbers/)

The identical 1,004,018-cell true-size mesh gives CL 0.75271 at 80k and 0.77465 at 100k. The calculated rise of +0.02194 is about 12% of the measured +0.17569 ascending and +0.18543 descending. The 80k SA case exceeds measured CL by 0.218–0.223, underpredicts CD by 0.00642–0.00697 and is more nose down by about 0.032 Cm. SA CD rises by 0.00069 with Re, while measured CD drops by 0.00639–0.00716. [80k scores and matched-grid change](cfd/fx63137-re80-holdout-score.json)

At 100k the true-size finer grid still exceeds measured lift by 0.059–0.064 CL and predicts a more nose-down moment by 0.022–0.030 Cm, although its fixed-angle CD is close. Both true-size runs meet the settling criteria. Wall pressure and shear reintegration closes to the solver logs within 10⁻¹² N and about 2.4 × 10⁻¹⁰ N·m. That consistency checks extraction of the numerical force and moment. The muted Reynolds response makes transition treatment a plausible contributor. Wall resolution, as-built geometry and facility effects also remain possible. Retain configuration-specific errors and leave code-level attribution open. [100k scores](cfd/fx63137-holdout-score.json) · [True-size convergence and force closure](cfd/true-scale-fx63137-alpha-4.json)

### Clean 2D MH45 CFD check

At Re 201,900 and 4.68°, the fine 3,600-step SA run gives Cl 0.6262 and Cd 0.01585 against measured 0.6500 and 0.01300. The fine-only 4,500-step extension gives Cl 0.6282 and Cd 0.01627. Drag is 22–25% above the tunnel value across those checkpoints, and the fine pressure residual misses the gate in both. On the identical coarse SST and SST-LM grid, enabling transition gives Cl 0.64054 and lowers Cd from 0.01587 to 0.01365. The −0.00222 change combines −0.00463 viscous drag and +0.00241 pressure drag. SST-LM fails its residual and final-window force limits and continually reaches its transition-iteration limit. The apparent improvement is diagnostic. The fully turbulent section lift error and FX wing lift error point in opposite directions under different conditions. [MH45 CFD replay and SST-LM diagnostics](cfd_section/README.md)

## Same-angle B19 comparison

Neutral elevons, α = 4°, 9.6494 m/s, zero sideslip, no propeller flow and no cutout. The report plots wind-axis lift in 25 mm bands. LL is lifting line, VSM is the Vortex Step Method and SA is OpenFOAM 14 Spalart–Allmaras.

| Solver | Representative resolution | Lift (N) | ±50 mm | ±150 mm |
|---|---|---:|---:|---:|
| Original LL16 | 16 subdivisions per interval, core 10⁻⁶ m | 1.564 | 5.77% | 23.86% |
| Original AVL | 154 strips/half × 12 chordwise | 1.878 | 18.23% | 52.80% |
| VSM rib | 32/half, one bound vortex | 2.413 | 15.99% | 46.48% |
| Patched MachUpX nonlinear | 32/half, one bound vortex | 2.655 | 15.67% | 45.51% |
| Patched MachUpX linear | 32/half, one bound vortex | 2.644 | 16.06% | 46.08% |
| flow5 thin inviscid | 28/half × 8 chordwise | 2.388 | 16.74% | 48.58% |
| flow5 thick + XFOIL | 28/half × 8 chordwise | 2.578 | 16.63% | 48.32% |
| Original bare SA coarse | 438,042 cells | 2.135 | 16.41% | 49.54% |
| Original bare SA fine | 719,232 cells | 2.335 | 16.87% | 49.70% |
| Original finned SA, main-wing bands | 729,729 cells | 2.367 full aircraft | 16.84% | 48.67% |

The LL trough is already in the circulation solve and survives the LL core and resolution changes. It is present by b618c06e, the earliest tested compatible revision. Flow5's full-centre reconstruction changes share by only −0.023 points against its identical-grid control. Bare SA changes lift by 9.4% and central share by 0.16 points across two wall-function meshes. The finned SA bands omit 0.0603 N and use whole-aircraft lift as denominator. [Replay integrals](baseline/b19-overlay-summary.csv) · [Circulation trace](baseline/b19-ll-trace-bands.csv) · [Adapter cases and refusals](adapters/smoke-4deg.csv) · [Flow5 geometry](adapters/followup/flow5-centre-cases.csv)

At the same 2.75 N total lift with neutral elevons, restoring B19's centre planform from a constant-chord continuation reduces LL's ±150 mm share from **42.95% to 19.51%**. AVL gives **46.21% on both shapes** to the displayed precision. [Neutral matched-force comparison](baseline/b19-neutral-matched-force.json)

B19's VSM polar input covers Re 35k–550k and section angle −22° to +32°. At 12 m/s on the full finned shape, two VSM strips fall below that Reynolds floor, to Re 21,644, and minimum confidence is 0.012 against the 0.50 study gate. Keep those force results diagnostic. Retain full AVL as the primary experimental B19 attached-load cross-check beside the original W7. [B19 adapter coverage](adapters/README.md) · [W7 score and dispositions](baseline/W7.md)

## W7, cruise and trim

The W7 first-section stall screen requires a limit at or below 8.0 m/s at warm takeoff mass, inboard of 60% semispan, with the elevon midpoint at or below 90% of its section lift limit. MAC is mean aerodynamic chord. CG is centre of gravity. [Project rules](../../PLAN-FLYING-WING.md)

| Check | Production or prior record | Experimental result and disposition |
|---|---|---|
| Bare neutral W7 | 9.05 m/s, 84.4 mm, 95.3% elevon midpoint | AVL streamwise 7.73 m/s, 139.8 mm, 77.3%. Perpendicular 15.46 m/s, 78.9 mm, 16.8%. Streamwise requires CL 0.998 versus sample maximum 0.375 and crosses 8.0 m/s under ±10% section-limit sensitivity. The perpendicular root extrapolates loading in speed from 9.649 m/s. |
| 1.2× launch | 10.86 m/s | Streamwise 9.27 or perpendicular 18.55 m/s against a 10 m/s ceiling. The models change the comparison. VSM produces only 2.55–2.58 N at its local limit at 8 m/s, versus 9.014 N weight, and has no supported weight-matched bracket. |
| Powered trim at 12 m/s | 0.51874 N, 17.414 W, 49.188 min | Streamwise 0.51769 N, 17.395 W, 49.241 min. The finned hybrid budget at the shared state includes 0.18877 N induced, 0.24175 N main-wing profile and 0.08716 N tip/fin profile. Perpendicular has 42 uncovered strips at the shared state and no supported retrim. |
| Powered trim at 16 m/s | 0.67214 N, 28.379 W, 30.131 min | Streamwise 0.67175 N, 28.370 W, 30.140 min. Perpendicular diagnostic 0.53111 N and 25.228 W, with an unverified section convention and extensive Re extrapolation. |
| Finned neutral 12 m/s pitch | AVL endpoint neutral point 321.990 mm | SA neutral points are 329.263 mm on the original grid and 329.055 mm on the coarser grid, or 2.50% and 2.43% MAC farther aft than AVL. At the exact 5.89444° cruise attitude, neutral Cm is +0.02862 AVL, +0.00485 on the original SA grid and +0.01091 on the coarser SA grid. The offsets are equivalent to +4.06° and +3.03° local AVL command at fixed angle. Both cross the 2° review trigger. Deflected lift and moment balance is still needed to predict trim. |

A ±0.005 CD sensitivity maps to 15.52–19.34 W at 12 m/s and 24.07–32.79 W at 16 m/s at production attitude. Installed drag, propeller wash, junction flow and eventual cutout remain model gaps. [W7 evidence](baseline/W7.md) · [Launch and CG evidence](baseline/w7-launch-and-cg.json) · [Cruise budgets and drag versus lift](cruise/README.md) · [Neutral pitch secants](cfd/comparison.json) · [Original-grid command sensitivity](cfd/b19-finned-neutral-command-equivalent-direct.json) · [Coarse-grid command sensitivity](cfd/b19-finned-neutral-command-equivalent-coarse.json)

The bare SA loading progression at 0°, 4°, 8° and 12° uses one fine grid. Total lift rises from −0.962 N to 8.829 N and the ±150 mm share falls from 49.7% at 4° to 40.3% at 12°. The four fully turbulent wall-function snapshots leave physical first separation and peak lift unresolved. [SA loading progression](cfd/b19-sa-span.png) · [Wall traction and numerical checks](cfd/README.md)

## C4 to C5 and the current envelope

| Decision | Evidence | Disposition |
|---|---|---|
| Rely on the detailed evaluator's first station | The C4 estimator put the first limit at 14.3%. The evaluator put it at 92.2%. Both used LL with different geometry and polar workflows. Exact evaluator replays give C4 7.649 m/s and C5 8.023 m/s. | **Reopen.** Compare full AVL attached strips and preserve each original W7 result. |
| Attribute the apparent first-station change to reducing sweep | The isolated shear flips C4's LL first region, with peaks only 0.030 apart. AVL is inboard on both. At common 5° CFD the shear raises ±150 mm force by 0.0286–0.0292 N and inner-60% share by 0.39–0.73 points, while total lift change varies from −0.047 to +0.0025 N. Full C5 reduces inner-60% share by 2.83 points at fine-grid 5°. | **Unresolved.** C5 also changes twist, centre chord, panel placement and fins. Test sweep and twist independently inside 1.30 m and resolve changes beyond mesh/model uncertainty. |
| Apply one correction to all estimator speeds | The 0.34 m/s offset came from one estimator/evaluator comparison. C4 and C5 errors change sign. The audit found no implementation in production and no discarded design attributable to the offset alone. | **Keep unused.** |
| Reinstate a 1.5 m design or infer launch clearance | C4 and C5 both exceed 1.30 m. The span change records designer preference. C5 needed 1.76° more warm nose-up launch command despite its higher modelled launch speed. | **Keep independent constraints.** Keep W9 open for CAD confirmation of the motor and disc cutout and 15 mm disc clearance. Preserve the uncut optimizer inputs. |

The finned C4, shear and C5 results retain the LL–AVL loading disagreement. All three finned first-limit fits fail the shared incidence guard at a fin at 0°. [Historical evidence and replay](history/README.md) · [Finned matrix](history/finned-matrix.json) · [CFD checks](cfd/README.md#historical-and-measured-checks) · [Decision log](decision-log.csv)

At matched CL 0.570 the fine SA sweep-only change in inner-60% share is +0.388 points, or +0.391 with the continued 5° endpoints. Both 6° endpoints miss the residual criterion, so the interpolation is diagnostic. AVL gives +0.387 points while its absolute shares are about 1.6 points higher. At matched CFD CL 0.577, complete C5 gives 73.57% inside 60% semispan versus C4’s 76.00%. That interpolation also uses 6° endpoints that miss the residual criterion. [Matched-lift interpolation](cfd/comparison.json)

Warm power-off AVL gives C4 −4.014° elevon at its archived 9.179 m/s and C5 −6.791° at the same speed, an extra 2.78° nose-up command. At C5's higher archived speed of 9.628 m/s, its command is −5.777°, 1.76° more nose up than C4 at C4's speed. Both replays use the archived pack-forward mass and CG. [Launch trim and speed basis](history/launch-trim.json)

## Method readiness and cost

| Method | Study use | Limits |
|---|---|---|
| Original LL + NeuralFoil | Original W7 and drag surrogate, same-export replay | Persistent centre deficit on B19 and the blind swept tunnel model. |
| Full AVL | Production pitch, experimental attached loading and Trefftz + streamwise NF | Inviscid native solution, local coefficient convention dominates W7 sensitivity. |
| VSM rib | Attached comparison, local limit, true-scale FX | Perpendicular legs refused B19. High-angle continuation and polar confidence gaps. |
| Patched MachUpX | Bare linear/nonlinear, true-scale FX | Stock explicit-coordinate path fails. Patched nonlinear refinement and several angles fail. Finned adapter declines strip bounds. |
| flow5 | Thin/thick bare and FX, matched centre grid | Initial XFOIL failures recovered by repaneling. Viscous interpolation uncoupled. No covered deflected retrim. |
| OpenFOAM SA | Numerical loading and pitch comparator, selected measured benchmarks | Steady fully turbulent wall functions without prism layers. Mesh, transition and physical separation require more evidence. |
| XFOIL and NeuralFoil | Physical section benchmark and B19 polar sensitivity | Shared training lineage and shape, transition and range sensitivities. |

The same-host one-worker public screen took 782.69 s cold and 979.00, 1,059.12 and 1,100.39 s warm. Each used 14 AVL session attempts and five LL calls, plus 2–7 fresh AVL fallbacks. Peak sampled summed warm tree RSS was 5,104 MiB. The original 203.26 s screen used up to 11 case workers. The alternative adapters have only per-case timings. [Screen timing and memory](cruise/b19-benchmark.json) · [Adapter runtime fields](adapters/scorecard.csv)

## Replay

| Result | Inputs and commands |
|---|---|
| Offline HTML | Run the report builder from the checkout root with Python. Pass **--check** to verify the committed output instead of writing. [Builder](../../../tools/aero29/report/build.py) |
| Offline evidence checks | From the checkout root run **python -m tools.aero29.verify_evidence** for measurements, inputs, selected scores, refusals and local links. [Verification scope](EVIDENCE.md) |
| Original B19 and W7 | [Manifest](baseline/manifest.json) · [Frozen inputs](baseline/b19-frozen.tar.gz) · [Baseline commands](baseline/README.md#replay) · [W7 commands](baseline/W7.md) |
| Physical scores | [Tunnel data and scripts](tunnel/README.md#replay-and-sources) · [Section commands](sections/README.md#replay) · [Adapter environments](adapters/README.md#replay) · [True-size FX and flow5 follow-up](adapters/followup/README.md#replay) |
| CFD, cruise and historical pairs | [CFD commands and reductions](cfd/README.md#replay) · [Cruise and runtime commands](cruise/README.md#replay) · [History replay](history/README.md#repeat) |

Pin regressions for strip-force closure, symmetry, commands, polar coverage and cache identity. Compare full AVL and original W7 over adjacent angles and at matched lift. Validate wall-resolved transition and mesh behavior against the measured FX wing before using CFD to judge deflected B19 drag or absolute pitch.
