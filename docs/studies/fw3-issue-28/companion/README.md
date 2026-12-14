# Which solver should run alongside AVL?

**Use VSM as an experimental check on attached low-Reynolds-number lift. Use flow5 thick-panel/XFOIL as a separate check on total drag at matched lift.** The physical FX 63-137 data favour different methods for the two quantities. The measured lift and drag gains do not extend to a complete stall, hysteresis or trim prediction. Keep AVL as the attached swept-wing reference and keep cruise-screening results in their separate study. [Scoring protocol](protocol.md) · [Original wind-tunnel evidence](../tunnel/README.md) · [Cruise study](../cruise/README.md)

## FX 63-137 rectangular wing

The comparisons use the published 88.9 mm chord, 355.6 mm span and quarter-chord moment datum with the Appendix A section. Re 80k and 100k are matched. Nominal air properties differ between the native and adapter runs, with 1.8% differences in Reynolds-matched speed and corresponding small Mach differences. The tunnel changed markedly across the two Reynolds numbers as separation and transition behaviour changed. The experiment gives wing force and moment coefficients, with no measured sectional load or first-separation station. The [source data and uncertainty details](../tunnel/README.md#p02--uiuc-rectangular-fx-63-137-wing) include an indexed-thesis cross-check of the published curves. [Adapter geometry](../adapters/sweeps/ananda-geometry.csv) · [Native baseline provenance](native-fx-provenance.json)

The table gives mean absolute errors for both measured directions at 0°, 2°, 4°, 6°, 8°. Ten comparisons per Reynolds number represent five angles in two branches of the same tunnel run. An independent simulation contributes to both comparisons. Matched-lift drag samples are at the measured CL values from those same five angles, using a model angle bracket within −4° to 8°. Only adjacent valid model states contribute. The drag column compares each method and LL over their common sampled CL subset. [Attached scores and coverage](fx-attached-overview.csv) · [Paired drag scores](fx-drag-paired-with-ll.csv)

| Method | CL MAE Re 80k / 100k | Cm MAE Re 80k / 100k | Paired CD MAE at Re 80k, method / LL | Paired CD MAE at Re 100k, method / LL |
|---|---:|---:|---:|---:|
| AVL | 0.469 / 0.280 | 0.069 / 0.060 | Induced only | Induced only |
| LL | 0.224 / 0.087 | 0.041 / 0.045 | 0.0298, 10/10 | 0.0072, 10/10 |
| VSM rib | **0.112 / 0.016** | 0.041 / 0.047 | 0.0310 / 0.0298, 10/10 | 0.0101 / 0.0076, 8/10 |
| MachUpX linear | 0.220 / 0.136¹ | 0.040 / 0.048¹ | 0.0352 / 0.0355, 8/10 | 0.0076 / 0.0082, 6/10 |
| MachUpX nonlinear, continued | 0.199 / 0.084 | 0.042 / 0.047 | 0.0305 / 0.0298, 10/10 | 0.0086 / 0.0072, 10/10 |
| flow5 thick-panel/XFOIL | 0.240 / 0.051 | 0.033 / 0.025 | **0.0252 / 0.0298, 10/10** | **0.0031 / 0.0072, 10/10** |
| flow5 thin-panel/inviscid | 0.221 / 0.038 | **0.031 / 0.023** | Induced only | Induced only |
| AVL plus NeuralFoil profile | 0.469 / 0.280 | 0.069 / 0.060 | 0.0426 / 0.0416, 6/10 | 0.0097 / 0.0085, 8/10 |

¹ MachUpX linear has 8/10 eligible attached CL and Cm comparisons at Re 100k. All other attached CL and Cm entries cover 10/10. The two AVL profile conventions give identical results on the unswept model. The supplementary MachUpX cold-start results are in the CSVs.

- **Lift.** VSM improves over both LL and AVL across all ten paired attached comparisons at each Reynolds number. Its signed CL bias is +0.112 at Re 80k and −0.012 at Re 100k, with worst absolute errors 0.209 and 0.050. At 4° the ascending tunnel branch gains 0.175 CL from Re 80k to 100k. VSM gains 0.070, LL gains 0.048, nonlinear MachUpX gains 0.081, and AVL and both flow5 configurations are unchanged. VSM checks a useful part of the attached Reynolds sensitivity. It still misses most of the measured increase at 4°. [All fixed-angle points and differences](fx-points.csv)
- **Drag.** flow5 thick-panel/XFOIL gives the smallest paired matched-CL error with full coverage. Its signed CD biases are −0.0252 and −0.0021 at Re 80k and 100k. Worst errors are 0.0503 and 0.0059. The lower-Re bias is material even for the best method in this comparison. MachUpX linear has slightly lower paired MAE than LL on its reduced subset at each Re. Nonlinear MachUpX, VSM and AVL plus NeuralFoil have larger errors than LL on their paired subsets. The profile addition leaves CL and Cm unchanged, and our assessed overlap was six and eight points even though the code produced all attached fixed-angle drag values. [Paired bias, MAE and worst error](fx-drag-paired-with-ll.csv) · [Hybrid profile model and strip support](../cruise/ananda-avl-nf.md)
- **Pitch.** The flow5 variants improve absolute Cm compared with AVL in these attached comparisons. Their thin-panel biases are −0.0314 and −0.0226, and the thick-panel/XFOIL biases are −0.0333 and −0.0245. VSM has residual nose-down bias similar to LL. The pitch error on this one geometry and datum leaves installed-aircraft trim unverified. [Pitch coverage and errors by branch](fx-scores.csv)
- **Limits and branches.** The Re 80k tunnel ascending curve is near a plateau by 20°. The Re 100k tunnel reaches CL ≈ 1.58 near 18.5° then drops. LL produces an earlier bracketed local maximum near 10° at both Re. VSM and the inviscid force solutions continue to gain lift through 20° on their supported ascending runs. Nonlinear MachUpX tracks the Re 100k rise over 10°–18° with CL MAE 0.044 across five of six tested angles, then its 20° state is excluded. Its Re 80k high-angle CL MAE is 0.571 across five of six. The tunnel descending branch lies about 0.62 CL below the ascending branch at Re 100k and 18°. VSM and nonlinear MachUpX have no eligible paired high-angle states there. Convergence, section-table bounds and polar-confidence refusals remain in the score. No measured first-section stall validation is available here. [Peak and censoring coverage](fx-peaks.csv) · [High-angle and direction errors](fx-scores.csv)

![Attached lift and pitch, high-angle trends and total drag at matched lift](fx-companion.png)

The matched-lift point CSV reports drag components on the same supported CL brackets when the incoming table supplies them. The [hybrid table](../cruise/ananda-avl-nf.csv) exposes `CD_trefftz` and `CD_profile`. The [adapter table](../adapters/sweeps/ananda-predictions.csv) exposes flow5 `cd_induced` and `cd_profile` and MachUpX `drag_induced_n` and `drag_profile_n`, normalized by the row's qS. The archived LL baseline and VSM predictions supply total CD for the score.

The figure shows model ascending or independent sequences and both measured directions. Missing or ineligible states break the solver lines. Grey marks the high-angle range. AVL plus NeuralFoil is shown only in the drag panel because its lift and moment coincide with AVL.

## Higher-Reynolds-number geometry and pitch

Only the original LL and AVL predictions for 45° were sealed before the experiment was opened. All added adapter predictions are retrospective. They use the same reconstructed 0°, 35° and 45° geometries and corrected pitch datum. The reference Reynolds numbers are 1.49 to 1.99 million. [Original NACA validation and datum correction](../tunnel/README.md#p05--naca-tn-2284-approximately-ar-34)

| 45° sweep | dCL/dα per degree | dCm/dCL | Span-load MAE | Coverage |
|---|---:|---:|---:|---|
| Tunnel | 0.0507 | −0.0426 | | 7 stations |
| AVL, original blind case with datum correction | 0.0559 | −0.0278 | 0.051 | 5/5 angles, 7/7 stations |
| LL, original blind case with datum correction | 0.0353 | −0.1979 | 0.176 | 5/5 angles, 7/7 stations |
| flow5 thin, retrospective | 0.0552 | −0.0635 | 0.022 diagnostic | 5/5 angles, 7/7 diagnostic stations |
| flow5 thick, retrospective | | | | 0/5 angles, native mesh refusal |
| VSM, retrospective | | | | 0/5 eligible per branch, geometry warning |
| MachUpX, retrospective | | | | 3/5 eligible per configuration or branch |

At 0° and 35° both flow5 force modes cover the five-angle lift and moment fit. VSM and MachUpX coverage prevents a common five-point regression. Flow5 strip/total differences reach 2.13–2.26 N on the five-angle batches, equivalent to 0.0015–0.0022 CL or 0.38–0.45% of lift at the largest residual. The unscaled spans retain their diagnostic scores with force-closure flags and receive no primary score. The original AVL geometry result remains the demonstrated benchmark for highly swept attached loads. [Retrospective rollup and force closure](naca-companion-summary.csv) · [Station and coefficient comparisons](naca-companion-points.csv)

A same-angle diagnostic fits only the contiguous eligible sequence around 0° and applies the identical interval to original AVL. At 0° sweep, VSM and AVL have almost the same local lift slope (0.0643 and 0.0641 per degree over −2° to 2°, versus 0.0595 in the published curve). VSM predicts the wrong sign of the unswept moment slope. At 35° sweep the −2° to 4° fit gives 0.0591 and 0.0599 per degree for VSM and AVL, versus 0.0530 measured through zero incidence. The corresponding VSM moment slope is −0.0136 compared with +0.0132 for AVL and −0.0059 measured near zero lift. Neither branch provides an eligible 45° comparison. [Contiguous-interval comparison](naca-near-zero-diagnostic.csv)

## Run cost

These are wall times for the 13-angle FX grid. Native timings include solver construction and extraction, but exclude Python process startup. VSM and MachUpX time the initialized adapter batch, excluding polar precomputation. flow5 includes the process, potential solve and XFOIL where enabled. The AVL-plus-NeuralFoil batch includes polar setup and artifact generation, with 0.083 s measured for both profile lookups per Reynolds number across the batch. Timing scopes and execution environments differ. Counts include unsupported attempts. [Native timings](native-fx-timing.csv) · [Adapter timings](../adapters/sweeps/ananda-batches.csv) · [Hybrid timings](../cruise/ananda-avl-nf-provenance.json)

| Method | 13-angle batch |
|---|---:|
| LL native | 2.2 s |
| AVL native | 21.6–21.9 s |
| VSM rib, per continuation direction | 1.4–3.9 s |
| MachUpX linear | 0.15–0.17 s |
| MachUpX nonlinear, per continuation direction | 0.50–2.13 s |
| flow5 thick-panel/XFOIL | 3.7–4.3 s |
| flow5 thin-panel/inviscid | 1.38–1.39 s |
| AVL plus NeuralFoil, both profile conventions | 21.8–22.1 s |

## Inputs and replay

[Measured FX vectors](../tunnel/ananda-observations.csv) · [Native LL/AVL FX predictions](native-fx.csv) · [Adapter FX predictions](../adapters/sweeps/ananda-predictions.csv) · [Adapter FX strips](../adapters/sweeps/ananda-strips.csv.gz) · [AVL plus NeuralFoil predictions](../cruise/ananda-avl-nf.csv) · [All method pairs](fx-paired-errors.csv) · [NACA adapter predictions](../adapters/sweeps/naca-predictions.csv) · [NACA adapter strips](../adapters/sweeps/naca-strips.csv.gz)

From the repository root, use the recorded Python solver environment and its dependencies. The score commands read archived predictions and write summaries and the FX figure. The native command reproduces the baseline sweeps. The adapter and hybrid folders provide their own setup and replay.

```sh
export PYTHONPATH=src
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
study=docs/studies/fw3-issue-28
python -m tools.aero29.companion.native --avl ~/.local/bin/avl --output /tmp/companion-native
python -m tools.aero29.companion.score --measurements "$study/tunnel/ananda-observations.csv" \
  --predictions "$study/companion/native-fx.csv" \
  --predictions "$study/adapters/sweeps/ananda-predictions.csv" \
  --profile-predictions "$study/cruise/ananda-avl-nf.csv" --output /tmp/companion-scores
python -m tools.aero29.companion.naca --observations "$study/tunnel/naca-observations.csv" \
  --original-scores "$study/tunnel/naca-point-comparison.csv" \
  --original-datum-correction "$study/tunnel/naca-pitch-datum-correction.csv" \
  --predictions "$study/adapters/sweeps/naca-predictions.csv" \
  --strips "$study/adapters/sweeps/naca-strips.csv.gz" --output /tmp/companion-scores
```
