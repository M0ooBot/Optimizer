# Decision 1A · NeuralFoil profile drag

14 December 2026 · [Solver architecture](../../FW_SOLVER_ARCHITECTURE.md) · [Numerical results](results.json) · [Replay script](replay.py)

**Start the drag integration with B.** NeuralFoil alone covered every requested strip at the frozen B19 cruise point. Use archived production drag results for comparison under [Decision 1C](../../FW_SOLVER_ARCHITECTURE.md#decision-1c--retire-lifting-line-entirely). Neither the proposed flow5 coupling nor a complete development request was timed here.

## Comparison

The A and C columns come from the [pinned Study 2 drag study](https://github.com/M0ooBot/Optimizer/blob/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw-study-2/drag/README.md). B was run separately on the same desktop. These are original-frame results. Elapsed times cover profile preparation, evaluation and writing the numerical results using prepared inputs. The runs were not interleaved across studies.

| Measure | A · XFOIL | B · NeuralFoil | C · Hybrid |
|---|---:|---:|---:|
| MH45 observations supported | 28/40 | 40/40 | 39/40 |
| Cruise points within 15% of measured drag | 6/10 | 6/10 | 5/10 |
| B19 starboard strips supported | 158/190 | 190/190 | 184/190 |
| B19 warm median, seconds | 118.82 | 0.512 | 23.06 |

B used the fixed 12 m/s warm, expected-mass, forward-CG AVL cruise state with the uncut geometry. Its first profile evaluation took 0.508 s. Three warm repeats took 0.504–0.517 s and yielded identical predictions. Shared archive and input setup took 0.325 s separately. The 190 strips include all 10 deflected and 48 tip-blend or fin strips. Mirroring the starboard forces gives 0.33421 N of modeled profile drag. The common-frame sensitivity gave 0.33442 N and full coverage. All 112 strips using NeuralFoil in C matched B exactly in each frame.

## Accuracy limit

The clean MH45 comparison matched measured lift. B's mean absolute relative error over the ten cruise points was 11.65%. Nine predictions were low. Four exceeded the per-point tolerance in both frames.

| Reynolds number | Measured section Cl | Measured Cd | Predicted Cd | Signed error |
|---:|---:|---:|---:|---:|
| 60,900 | 0.389 | 0.0283 | 0.021632 | −23.56% |
| 60,900 | 0.534 | 0.0296 | 0.023100 | −21.96% |
| 101,100 | 0.220 | 0.0165 | 0.013943 | −15.50% |
| 101,100 | 0.338 | 0.0187 | 0.014621 | −21.81% |

Underestimated drag can inflate predicted endurance. At this B19 condition, nine strips at or below Re 101,100 contributed 4.0% of B's modeled profile drag. The tunnel results concern one clean airfoil. They establish neither a correction factor nor an accuracy boundary for other sections, deflected controls or the aircraft. Keep the uncertainty visible. This replay changes no aircraft verdict.

## Reproduce

Use the Study 2 checkout at `a78b47fbd62a3b83396267892227eb41eb526409` with its pinned Python dependencies and stock AVL on PATH for the input binding check. From that checkout's root, set `REPLAY` to the absolute path of this directory's `replay.py` and `OUT` to a new directory on the Linux filesystem.

```sh
export PYTHONPATH=src:. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m tools.fw_study_2.verify
taskset -c 10 python -B "$REPLAY" "$OUT"
```

The script reuses the Study 2 hybrid harness with the selector fixed to NeuralFoil and rejects any XFOIL call. It retains the original geometry, angular grid, confidence floor of 0.50 and matched-lift bracket rules. Each case runs once followed by three repeats and a separate common-frame check. The output includes station data, signed errors, package versions, timings and input inventory identity. No new trim, induced drag or propulsion calculation runs.
