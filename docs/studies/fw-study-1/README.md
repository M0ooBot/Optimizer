# Study 1 | What can we trust as the wing slows?

[Browse all 16 figures with captions and sources](FIGURES.md) · [Geometry checks](GEOMETRY-PROTOCOL.md) · [Reproduction instructions](#reproduce-the-study)

**Keep the current W7 and launch calculations. The evidence does not establish a minimum controllable speed for B19.** At 8 m/s the old VSM warning was triggered by how the benchmark defined a local maximum. The warning occurred when the wing carried about 28% of its weight. It cannot decide whether the whole aircraft will support its weight, trim or respond to the pilot at that speed.

This is the experimental branch of the [revised study](https://github.com/M0ooBot/Optimizer/blob/bddcbb05dd38c140ee221caa733a37c4f073a906/docs/studies/FW_STUDY_1_STALL_BRIEF.md), based on [the pinned study](../fw3-issue-28/RESULTS.md). The [scoring rules](PROTOCOL.md), [geometry addendum](GEOMETRY-PROTOCOL.md) and [holdout register](HOLDOUTS.md) identify what was known before each comparison. No change to production, aircraft requirements, ranking or launch clearance follows from these results.

## Decisions by quantity

| Quantity | Recommended role for rib-aligned VSM | Why |
|---|---|---|
| Attached lift | Routine secondary estimate within the demonstrated FX 100k attached range. Diagnostic for B19 and other wings. | It beats both references on the FX paired samples but misses the proposed accuracy target at 80k and on some independent tapers. |
| First local section limit | Diagnostic of local loading and table coverage only. | An endpoint of a search window changes the answer. A bounded physical section peak and measured onset are missing. |
| Maximum aircraft lift and its angle | Unsupported. | There is no VSM peak with valid neighboring samples on both flanks in the four FX comparisons. |
| Separation location and progression | Unsupported. | Neither a local utilization maximum nor numerical branch dependence locates observed separation. There is no matched onset map on B19. |
| Trim | Diagnostic residuals only. Keep AVL as the attached reference. | Measured pitch response is poorly reproduced. No measured trimmed elevon series or validated installed force budget is available. |
| Pitch reserve | Diagnostic command response only. Reserve unresolved. | Finite control changes produce a numerical moment but depend on the deflection model and operating point. |
| Roll reserve | Diagnostic command response only. Reserve unresolved. | Mirroring verifies signs. Combined travel, unsupported sections and missing measured recovery moments prevent an authority verdict. |

## What caused the warning?

The [fresh B19 comparison](replay/exact-comparison.json) reproduced 221 archived states at six speeds and two resolutions, with zero numerical difference in the shared fields. The 8 m/s refinement started separately. The two angle columns below describe different things. Incidence is the commanded wing angle. The local angle is the angle seen by the section model after projecting the flow and including induced velocity.

| Panels per half | Wing incidence bracket | Interpolated incidence | Distance from center | Local angle at crossing | Lift against 9.014 N |
|---|---|---|---|---|---|
| 32 | 6.20–6.25° | 6.212° | 82.50 mm | ≈24° | 2.581 N |
| 64 | 6.30–6.35° | 6.329° | 78.75 mm | ≈24° | 2.556 N |

The highly swept inboard strip sees about 4.2 m/s of local crossflow, an effective chord around 0.16 m and Re near 44,000. Its circulation uses the effective angle at three-quarter chord. The quarter-chord angle near 14° serves a different purpose in force projection. Checking the same strip, local velocity, chord and coefficient normalization explains why the local number can be large at modest total lift.

The old denominator was the largest sampled section lift coefficient between −2° and 24°. Its largest value, about 0.914, was at 24°. The solver could still look up values as far as 32°, where the sampled value reached about 1.057. Both maxima lack the falling side of a peak. Neither mesh reaches the wider ratio of one through 7° wing incidence. Changing that window removes this early warning without establishing a later physical limit. Better confidence at the refined bracket cannot supply the missing measurements. The original eligibility flag stays false.

The [iteration trace](replay/native-angle-queries.json) separates this cutoff from solver clipping. Across the instrumented 8 m/s tracks no trial angle exceeded the wider lookup. On the 9 m/s control track the solver made 77,032 above-range queries, beginning at 9° incidence. At that first affected state only two final strips remained outside. Across the complete original 221-state matrix, 113 states had at least one final angle above 32°, none exceeded the Reynolds bounds and 143 failed the confidence screen. These counts overlap.

Keep the [LL16 first-section result of 9.05 m/s and the 10.86 m/s launch reference](../fw3-issue-28/baseline/W7.md) for continuity. The same source gives 7.73 and 15.46 m/s under two different AVL section conventions. The predicted boundary depends strongly on that convention. Preserve the uncut aircraft and W9 pending actual installation and disc-clearance checks.

![B19 local section utilization and confidence](replay/b19-span-utilization-confidence.png)

### Does the result survive a change of source or numerical path?

At 6.25° on a common flow field the 82.5 mm strip sees 24.19° effective angle, 14.28° quarter-chord angle and Re 44,643. With matched contours, both NeuralFoil and XFOIL put their narrow-window maximum at 24°. Widening the window takes their utilization from 1.004 and 1.005 to 0.868 and 0.828. Neither denominator has a supported peak. Re-solving with XFOIL changes the sampled crossing to between 7° and 8°, but there are gaps in the polar table. Only 0° and 1° have complete final strip coverage for this substitution. Both sources share model lineage.

For [measured MH45 drag at common lift](sections/mh45-physical-scores.json), 28 of 40 eligible points were comparable. MAE was 0.00182 for NeuralFoil and 0.00162 for XFOIL. Only five of nine blocks met the coverage rule. On the shared B19 flow the average absolute difference in section drag coefficient increased from 0.00030 at 4° to 0.00541 at 6.25°. These gaps rule out choosing the Study 2 drag source from attached lift alone.

All 208 neutral numerical probes converged. Across shared screened states, changing density, sweep direction or initialization moved CL by at most 0.0092 while local utilization changed by as much as 0.142. Halving the step changed CL by less than 0.000001. The limiting station moved as much as 15 mm with path. Interpretation requires the [supported subsets](replay/numerics-summary.json). No hysteresis finding follows. See [lift and incidence](replay/b19-lift-vs-incidence.png) and [pitch response at common initial conditions](replay/b19-symmetric-pitch-vs-speed.png).

## What the tunnel comparison establishes

The true-size FX 63-137 replay reproduced the original status of all 52 VSM states. At each Reynolds number the three solvers share five attached angles and two observed directions. LL and AVL reuse one prediction for both observations. Signed errors are prediction minus measurement.

| Re | VSM attached CL bias / MAE / worst | LL MAE | AVL MAE | VSM coverage | Result against proposed MAE ≤ 0.05 |
|---|---|---|---|---|---|
| 80,000 | +0.112 / 0.112 / 0.209 | 0.224 | 0.469 | 10/10 | Misses |
| 100,000 | −0.012 / 0.016 / 0.050 | 0.087 | 0.280 | 10/10 | Meets on this wing |

The [measured curves and replay](fx/replay/fx-replay.png) show why attached performance cannot settle the peak question. At 80k both measured directions end at their largest sampled lift. At 100k the measured peak is 1.576 at 18° going up and 1.464 at 14° coming down. VSM rises to the 20° endpoint going up and loses the adjacent support needed on the return. LL peaks at 10°, underestimating the two 100k peaks by 30% and 24%. AVL reaches its endpoint. No solver passes the proposed peak tests across these conditions.

Even with the correct attached moment slope sign, VSM predicts dCm/dCL of about 0.0055 at 80k and 0.0042 at 100k. The measured branch ranges are 0.031–0.035 and 0.040–0.054. This weak modeled pitch response limits the use of the lift result in trim. See [attached errors](fx/replay/fx-attached.csv), [branch scores](fx/replay/fx-scores.csv), [paired comparisons](fx/replay/fx-paired.csv), [peaks](fx/replay/fx-peaks.csv) and [moment slopes](fx/replay/fx-moment-slopes.csv).

The independent [S8036 tunnel comparison](taper/s8036-lift.png) adds five tapers at two Reynolds numbers. All 50 attached comparisons were available. Six of ten conditions met the proposed 0.05 target, with MAE spanning 0.022–0.083. Only 32 of 60 high-angle comparisons were supported, with no complete condition. The [98 observations](taper/figure7-observations.csv) come from the experimental symbols, excluding the authors' model curves. The [paired results](taper/s8036-paired-states.csv) are conditional on the nominal profile and transition assumptions.

## Trim and remaining control

The archived finned 12 m/s case again reaches local Re 21,644, below 35,000, with minimum confidence 0.012. Lowering the lookup floor to 15,000 removes the two final Reynolds violations at that attitude. Confidence remains about 0.013. That is insufficient even for the original 0.50 numerical screen.

The [signed control audit](controls/run/sign-audit.csv) checks left and right travel about the frozen CG, neutral symmetry, mirrored commands and force and moment reconstruction. At the same 12 m/s test state, the magnitude of the computed roll moment changes from approximately 0.63–0.64 N·m with the effective-angle model to 0.57–0.58 N·m with a deflected section. That model dependence matters even when the sign and summation checks pass.

All 635 probe states converged. In 118 states an independent moment reconstruction using the final circulation exceeded the 10⁻⁹ N·m closure tolerance. The pinned solver had passed angles and speeds from the preceding iteration to its force calculation. The [12-case regression](controls/run/force-input-regression.csv) used those actual inputs and closed within 2.1 × 10⁻¹⁷ N·m. The original discrepancies remain in the evidence. No conclusion about flight or reserve changes.

At 8 m/s the power-off diagnostic misses weight by about 0.38 N and retains a −0.171 N·m pitch residual. With conditional thrust, the vertical residual shrinks to about −0.05 N, but the pitch residual is still −0.148 N·m and local inputs exceed the model domain. Closing the axial equation by selecting thrust from estimated drag does not validate installed drag or thrust. The [speed sweep](controls/run/residuals.csv) and [finite mixed commands](controls/run/finite-commands.csv) establish no connected interval from a validated high-speed trim. No minimum controllable speed can be reported.

![Pitch and roll response and equilibrium residuals by speed](controls/run/speed-diagnostics.png)

The [frozen installation](controls/run/evidence.json) has the motor at x = 394.7 mm and both thrust point and disc at x = 427.0 mm, on the centerline at z = 16 mm in the optimizer frame. Both housing and disc intersect the uncut wing according to the archived B19 screen. The installation is unchanged. A housing and swept-disc cutout, 15 mm disc clearance and new mass properties await final CAD. Neither the aerodynamic model nor the mass model credits a cutout. W9 stays open.

## Which discrepancies can geometry explain?

The [geometry protocol](GEOMETRY-PROTOCOL.md) separates specimen measurements from the shapes the solvers actually received. The ranges below compare the same supported states. Where a range contains the measured value, more than one mechanism could still produce the apparent agreement.

- **B19.** The [audit](geometry/README.md) traces the central discrepancy to how the curved planform is sampled and projected. The maximum bare VSM chord loss drops from 1.66 mm to 0.42 mm when doubling panel count. Restoring the original anchors or resampling the section fit has negligible effect on shared CL. Redistributing center nodes at fixed count moves the original 8 m/s crossing by +0.275° and +0.149° and lift by +0.101 and +0.057 N. Both variants leave over 6.3 N to weight support at the warning. No measured B19 force exists against which to assign a physical error. [Paired variants](geometry/variant-paired-states.csv)
- **FX.** The [69 coordinates](fx_geometry/README.md) reproduce the specification. The fitted vertical trailing-edge gap increases from 0.481 to about 0.594 mm. Treating the quoted ±0.127 mm process figure as a conditional displacement budget gives VSM attached branch MAE ranges of 0.098–0.124 at 80k and 0.013–0.019 at 100k. The [residual ranges](fx_geometry/sensitivity/geom-residual-ranges.csv) cover part of each 80k lift error and span zero for three of ten 100k lift errors. The attached lift ranking holds for the [tested VSM, LL and native AVL variants](fx_geometry/sensitivity/geom-scores.csv). Matched-Re 6/7 scale changes VSM and AVL CL only at roundoff. There is no as-built profile survey.
- **MH45.** The [measured midspan section](mh45/README.md) has a closed trailing edge. Replacing only its aft region with the corresponding smooth fit accounts for nearly all of the reduction in XFOIL lift bias on common points. At Re 102,100 (4/5), the bias changes from +0.2185 to +0.0411, versus +0.1941 for a nose-only change. At 203,700 (5/5), it changes from +0.1955 to +0.0103, versus +0.1804 for the nose alone. Increasing raw panel count to 240 makes both errors larger. This isolates a [sensitivity to the representation](mh45/geometry-residuals.csv). It cannot establish that the fitted edge was built or that the same change would improve B19.
- **TN 2284.** At 45° sweep, moving the [pitch reference](naca/README.md) aft by 14.196 mm changes dCm/dCL by +0.0270 for AVL and +0.0271 for LL on unchanged geometry. Changing the tip and oblique sections together changes it by only +0.0005 and −0.0017. Removing the documented root filler changes the AVL slope by −0.0354 on a matched root mesh. This is a modeling error sensitivity. Treating it as fabrication variation would overstate the physical uncertainty. [Span-load MAE](naca/loading-score.json) at seven common stations stays near 0.051 AVL and 0.176 LL for the baseline and combined tip/section variant. Retain the higher-Re loading preference for AVL. [Signed residuals](naca/residual-ranges.csv)
- **S8036.** Replacing the nominal mean chord with the value inferred from rounded aspect ratio changes attached CL by at most 0.00194. None of the paired attached residuals crosses zero. The [digitized drawing](taper/figure2-planform-comparison.csv) checks the outline only. No specimen surface tolerance was reported.

## Decisions for Study 2

1. Keep full AVL for attached lift and pitching moment with the current production checks as references. Test rib-aligned VSM separately at supported states. Do not use a clipped section maximum as an automatic rejection or substitute a nonlinear lift value into an AVL moment balance.
2. Test the pinned C++ flow5 thick-wing calculation for matched-lift drag, with thin flow5 as a separate pitch check. Resolve center sampling and section orientation first. Compare all-XFOIL and selective-XFOIL profile data using the [matched section values and gaps](sections/polar-points.csv.gz) and independent drag observations. Count induced drag once. Defer the choice of profile source.
3. For coupled trim, recompute the full force and moment residuals at withheld states, including installed thrust, travel constraints and power limits. Refine where the load gradient, branch, or data coverage changes. Never interpolate across a failed or low-confidence state. Measure spatial separation, finite pitch and roll response and the necessary recovery moments before replacing the controllability criterion.
4. Time preparation, failures, refinement and all workers through the first useful result and full verification. Keep the 3–5 minute routine target for [Study 2](https://github.com/M0ooBot/Optimizer/blob/bddcbb05dd38c140ee221caa733a37c4f073a906/docs/studies/FW_STUDY_2_INTEGRATION.md). CPU/GPU comparison, persistent caching and ranking changes remain outside this study.

## Reproduce the study

The new probes live in [tools/fw_study_1](../../../tools/fw_study_1). The original checkout, measured data and solver references remain under [issue 28](../fw3-issue-28/EVIDENCE.md). First check the archived evidence, then the new files from the repository root.

```sh
python -m tools.aero29.verify_evidence
python -m tools.fw_study_1.verify
```

The two checks verify saved evidence. Re-running the calculations also requires the pinned solver environments in the case instructions. [Replay and numerical sensitivity](replay/README.md), [section sources](sections/README.md), [FX sweeps](fx/README.md), [taper holdout](taper/README.md) and [controls](controls/README.md) include inputs, raw outputs, versions, timings and commands.

| Measured workload | First run | Repeat | Execution and memory |
|---|---:|---:|---|
| [B19 nine-state sample](replay/timing.json) | 6.52 s | 1.86 s | One worker, geometry and polar preparation each pass, peak 302 / 355 MiB |
| [FX 52 states](fx/replay/timing.json) | 10.88 s | 5.9 s | One worker, fresh imports on first pass, peak 337 MiB |
| [Section matrix](sections/polar-run.json) | 110.5 s | [112.3 s](sections/warm-polar-run.json) | Eight XFOIL workers, includes setup and packaging, process tree 476 / 464 MiB |
| [Finned control archive subset](controls/run/evidence.json) | 8.31 s | 5.91 s | One worker, extraction separate, peak 383 MiB over the full control run |

The first two repeats use the same Python process. Existing JIT caches were retained. The complete control run with geometry and diagnostic commands took about 113 seconds. These workloads have different setup costs and do not predict end-to-end optimizer latency.

### Reuse the figures

The [gallery](FIGURES.md) pairs every PNG with a caption and its sources. Keep the measurement credits and model limitations with any reproduced chart. To rebuild the offline gallery from a checkout, choose a destination outside the checkout. The ZIP contains the originals, an HTML index, Markdown captions and an inventory with image dimensions and SHA-256 hashes.

```sh
python -m tools.fw_study_1.figures --output ../FW-Study-1-Figures.zip
```
