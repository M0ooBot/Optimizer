# Profile drag on the measured Ananda wing

**Verdict · AVL with integrated section profile drag is an experimental attached-flow drag estimate.** It adds a Reynolds-dependent drag term and preserves AVL's lift, moment and induced drag. The measured wing's matched-angle lift and moment discrepancies therefore survive the augmentation. Its drag merits comparison on common measured and computed lift support. A method for the low-Re lift, moment and separation gaps needs viscous coupling to the circulation solve and separate validation. [Shared physical wind-tunnel comparison](../tunnel/README.md)

## Experiment and force budget

The model uses the full-size CHK-STD-1 rectangular wing, with chord 88.9 mm, span 355.6 mm, area 0.03161284 m² and quarter-chord reference at 22.225 mm. The lattice uses the test article's Appendix A FX 63-137 coordinates, ideal square tips and 12 chordwise panels by 96 strips per half. It represents a free-air calculation for comparison to corrected tunnel coefficients. The atmosphere is 20 °C and 101325 Pa, which gives 13.55248 and 16.94060 m/s for the nominal 80,000 and 100,000 chord Reynolds numbers. AVL solves at Mach zero. The corresponding NeuralFoil Mach numbers are 0.03948 and 0.04936. No coefficient was fitted to the tunnel data. [Geometry and atmosphere](ananda-avl-nf-provenance.json) · [Ananda test article and observations](../tunnel/README.md#p02--uiuc-rectangular-fx-63-137-wing)

The augmented drag sums the native AVL Trefftz coefficient and the area-weighted section profile coefficients. Medium NeuralFoil, Ncrit 9 and free transition use the same increasing-lift inversion as the B19 cruise probe, sampling section angle −14° to +16° by 0.25°. The unswept and untwisted wing has a single polar at each speed. AVL's streamwise and perpendicular strip conventions produce identical CD on all supported states here. Each refusal keeps the original AVL CL and Cm and leaves the augmented CD blank. The native AVL row reports its near-field CD as inviscid drag. The augmented row reports the separate Trefftz and profile terms once each. [Case scorecard](ananda-avl-nf.csv) · [Raw AVL and polar strip data](ananda-avl-nf-raw.tar.gz)

| Re | Condition at 4° | CL | CD | Cm about quarter chord |
|---:|---|---:|---:|---:|
| 80,000 | Tunnel branches | 0.52980–0.53505 | 0.08496–0.08551 | −0.13421 to −0.13394 |
| 80,000 | Native AVL | 1.01078 | 0.08282 inviscid | −0.21115 |
| 80,000 | AVL Trefftz + NeuralFoil | 1.01078 | 0.08302 + 0.03310 = 0.11612 | −0.21115 |
| 100,000 | Tunnel branches | 0.71074–0.71522 | 0.07780–0.07912 | −0.15058 to −0.14254 |
| 100,000 | Native AVL | 1.01078 | 0.08282 inviscid | −0.21115 |
| 100,000 | AVL Trefftz + NeuralFoil | 1.01078 | 0.08302 + 0.02518 = 0.10820 | −0.21115 |

The native 4° predictions reproduce the previous true-size AVL solves exactly. At this incidence the measured Reynolds change raises CL by about 0.18 and reduces CD by about 0.007. The hybrid predicts a similar direction in drag, with CD decreasing by 0.00791, while retaining the same AVL CL and Cm. The lift mismatch makes the fixed-angle drag comparison sensitive to induced drag. [Indexed tunnel values](../tunnel/ananda-4deg-numeric-crosscheck.csv) · [Previous true-size predictions](../tunnel/ananda-full-size-predictions.csv)

## Drag at matched lift

The attached tunnel score uses up and down values at measured angles 0°, 2°, 4°, 6° and 8°. The computed drag curve includes the numerically supported −4° through 8° states to permit matching CL at a different angle. The scorer interpolates only on common adjacent valid lift support. Dropouts in the matched comparison indicate lack of shared lift range, even though every requested solver state in this window has a profile total.

| Re | Matched tunnel points | AVL + NeuralFoil CD bias | AVL + NeuralFoil CD MAE | Production LL CD MAE on same points |
|---:|---:|---:|---:|---:|
| 80,000 | 6 / 10 | −0.04260 | 0.04260 | 0.04162 |
| 100,000 | 8 / 10 | −0.00967 | 0.00967 | 0.00846 |

The augmented model underpredicts CD throughout the available matched-lift comparisons. LL has a smaller drag MAE at both Reynolds numbers on the corresponding shared physical points. This supports using the augmentation as a cross-check with explicit coverage and uncertainty. The test leaves selection of a secondary method for transition-driven lift, pitching moment and stall to the comparison of the coupled solvers. [Scored comparisons](../companion/README.md) · [Per-branch scores](../companion/fx-scores.csv) · [Paired comparison roster](../companion/fx-paired-errors.csv)

## Coverage and runtime

Both Reynolds numbers have complete polar coverage at 0°, 2°, 4°, 6° and 8°. The minimum local confidence across those states is 0.877 at 80,000 and 0.783 at 100,000. The 10° case has a numerical total and belongs to the higher-incidence stress group. At 12°, profile refusals affect 36 of 192 strips at 80,000 and 40 at 100,000. The unavailable fraction grows to 136 of 192 strips at 20° for both Reynolds numbers. The local polar refusals identify a limit of the prescribed AVL strip loads and the attached section branch. The wing's physical stall and post-stall drag are separate quantities. [Profile confidence and refusal rows](ananda-avl-nf.csv)

The one-core batches took 21.85 s at Re 80,000 and 22.09 s at Re 100,000 for 13 angles each. The totals include building the deck, factoring the first AVL matrix, reusing the deck for remaining points, and writing the reduced strips. NeuralFoil generated one uniform polar per Reynolds number in 0.039 and 0.003 seconds. Applying both conventions and writing their strip files added about 0.083 s per batch. These lookup costs apply to the uniform rectangular model. [Per-angle runtimes and provenance](ananda-avl-nf-provenance.json) · [Process runtime and memory log](ananda-avl-nf-raw.tar.gz)

```bash
export PYTHONPATH=src:.
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m tools.aero29.cruise.ananda --avl /path/to/pinned/avl --out /path/to/new-ananda
```
