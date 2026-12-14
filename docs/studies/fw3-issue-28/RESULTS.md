# FW-3 solver comparison results

[Open the report with figures](REPORT.html) · [Evidence verifier and replay index](EVIDENCE.md) · [Issue 28](https://github.com/M0ooBot/Optimizer/issues/28) · [PR #29](https://github.com/M0ooBot/Optimizer/pull/29) · [Study plan](README.md)

## Decisions

| Task | Recommendation | Evidence and limit |
|---|---|---|
| Attached span loading | **Recommend full-aircraft AVL as the primary experimental cross-check.** Save it beside original W7. Flag native LL centre loading on B19. | Other tested solver families put more load inboard on B19. In the blind swept tunnel case, AVL is closer to the measured span slope. Full-aircraft use retains blends and fins. |
| Physical separation, stall and W7 | **Retain original production W7 provisionally.** Treat streamwise AVL + NeuralFoil as experimental. Hold candidate acceptance and elimination that turn on disputed W7 alone. | Numerical conclusions cross W7 and launch thresholds as the strip convention changes. Physical stall, launch and CG remain open. |
| Cruise drag and installed power | **Retain production provisionally.** Track a separate finned AVL Trefftz + streamwise NeuralFoil budget at matched lift and trim. | Nearly equal totals mask different components. The perpendicular budget is unsupported at 12 m/s and decision-ineligible at 16. Installed drag and endurance remain unverified. |
| Pitch, trim and CG | **Retain full AVL production authority.** | Both CFD meshes show an absolute neutral Cm offset at the exact cruise attitude equivalent to more than 2° of local AVL control command. |
| C4 to C5 | **Reopen the first-station rationale at or below 1.30 m.** Preserve the original geometry and optimizer evidence, cap and independent constraints. | Two LL workflows disagreed. A sweep shear changes the LL prediction and gives small redistribution in CFD. The historical physical stall benefit remains unresolved. |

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
