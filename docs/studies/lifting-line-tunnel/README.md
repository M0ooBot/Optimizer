# Does our lifting-line model predict pitch stability on aircraft with a tail?

25 December 2026 · Issue #32 · NACA Report 678 (wing and tail) and TN 1478 (wing and V-tail) · No production code changed

**It does no better than AVL with `CLAF` 1, and on the V-tail it does clearly worse.** This is the model that judges static margin and trim for our wing-and-tail aircraft. On the normal tail its average error is about 1.5 points of static margin, close to AVL and flow5, but it scatters more from case to case, and AVL is the closer one in 9 of 12. On the V-tail it is out by 5 points or more, and AVL is closer in all 8.

**In these tests it nearly always predicts too little stability, mainly because our body term is too large.** Our own aircraft have a much smaller body term, so do not count on that side of safety.

This was not a blind test. The tunnel results, and the errors of AVL and flow5, were known beforehand. The [method and settings](#method) were committed before any comparison, and nothing was tuned afterwards.

## Pitch stability, tail on

Mean error in dCm/dCL, prediction minus tunnel, with the evaluator's body term. Positive means too little stability is predicted. 0.01 is 1% of the reference chord in static margin. In brackets, the smallest and largest error.

| Method | Report 678, 12 cases | V-tail level, 3 cases | V-tail turned, 5 cases* |
|---|---:|---:|---:|
| **Lifting line, evaluator's mesh** | **+0.015** (−0.006 to +0.044) | **+0.051** (+0.029 to +0.072) | +0.094 (+0.065 to +0.139) |
| Lifting line, twice the strips | +0.014 (−0.009 to +0.041) | +0.056 (+0.036 to +0.077) | +0.093 (+0.063 to +0.138) |
| AVL, `CLAF` 1 | +0.011 (−0.002 to +0.028) | +0.021 (+0.009 to +0.040) | +0.042 (+0.010 to +0.062) |
| AVL as written | +0.056 (+0.044 to +0.073) | +0.040 (+0.030 to +0.058) | +0.060 (+0.028 to +0.080) |
| flow5 | +0.012 (−0.004 to +0.028) | +0.049 (+0.030 to +0.069) | +0.060 (+0.049 to +0.078) |

Without the body term:

| Method | Report 678, 12 cases | V-tail level, 3 cases | V-tail turned, 5 cases* |
|---|---:|---:|---:|
| Lifting line, evaluator's mesh | −0.046 | −0.129 | −0.088 |
| AVL, `CLAF` 1 | −0.054 | −0.158 | −0.138 |
| flow5 | −0.049 | −0.124 | −0.114 |

\* **The turned V-tails were not solved with the exact tested geometry**, see [Geometry](#geometry). Do not treat that column as a verdict.

[All cases](comparison.csv) · [Averages](summary.csv)

## Parts of the aircraft

| Quantity | Lifting line | AVL, `CLAF` 1 | flow5 |
|---|---:|---:|---:|
| 678 wing alone, dCm/dCL, measured +0.020 | 0.000 | +0.010 | 0.000 |
| 678 wing alone, lift slope error | +12% | +3% | +9% |
| 678 tail on, lift slope error | +6% | −1% | +5% |
| 678 tail off with body term, dCm/dCL error | +0.031 | +0.046 | +0.031 |
| 1478 tail off with body term, dCm/dCL error | +0.057 | +0.061 | +0.047 |
| 678 moment per degree of tail setting, error | +31% | +19% | +23% |
| 678 tail's share of dCm/dα, error | +17% | +20% | +17% |
| 1478 level V-tail's share of dCm/dα, error | +2% | +13% | +3% |

- **Tail setting is the lifting line's weakest number on Report 678.** Trim settings from it would come out too small on such a tail.
- For the turned V-tails the setting effect runs from 24% too small to 32% too large. AVL and flow5 are 8% to 42% too large in every pair.
- **The V-tail error is mostly the body.** The level V-tail's own share is right within 2% on average. With the tail off the model is already out by 0.057.

## Why it scatters

- **Its slope changes with incidence.** The evaluator takes static margin from three points over 4°. Moving that window between 0° and 6° changes the answer by 0.027 on average on one Report 678 model, and by up to 0.086. With AVL the change is 0.002. The tunnel does change by 0.023 on average, but not in step. [Windows](window.csv)
- **The likely source is the section data.** NeuralFoil's lift slope for the NACA 0009 tail section varies between 0.103 and 0.120 per degree within 6° of zero at Re 1.5 million, about that of the tunnel tail. **At Re 190,000, nearer to what we fly, it varies between 0.076 and 0.176.** [Section](section.csv) The effect on our aircraft was not run.
- **The mesh is not settled when the tail lies in the wing's wake.** On combination 322, dCm/dCL without the body goes −0.175, −0.166, −0.161, −0.154 with 1, 2, 4 and 8 strips. Changing the vortex core from 1e-6 to 1e-8 m moves it by 0.027. The repository's own tolerance for this, `aero.LL_SM_MESH_TOL`, is 0.002. The other cases move by up to 0.015 between 4 and 8 strips, the tail-off ones not at all. [Checks](checks.csv)

## What this means for static margin

- **Predicted margin less true margin is minus the error above.** On an aircraft like Report 678 the true margin was 1.5 points higher than predicted on average, and from 0.6 lower to 4.4 higher. On the level V-tail it was 3 to 7 points higher.
- **This does not carry straight over to our aircraft.** The body term is worth 0.065 in dCm/dCL on Report 678 and 0.20 on TN 1478. On our four sample aircraft, at their default dimensions, it is 0.013 to 0.019. [Sizes](designs.csv)
- The other errors go the unsafe way. On Report 678 the wing alone is predicted 2 points too stable, and the tail's share is 17% too large. With a slim body there is little left to cancel them, so **the predicted margin could be too high**. How much was not measured, and the sign for our aircraft is not settled.
- The allowed window is 8 to 15%, 7 points wide. The scatter found here is a large part of it.
- No design, limit or margin was changed.

## Geometry

**Everything in the headline columns matches the tested geometry.** Of 866 solves, 831 were read back from the panels that were solved, 69,247 checks in all, against the source JSON. The other 35 are the quarter-chord variant below, which is off by design. Exact cases had no miss. The read-back was given 16 wrong aircraft and [caught all of them](readback-proof.csv). [Largest differences](readback.csv)

What the evaluator's path cannot hold:

| Item | What was done |
|---|---|
| **V-tail turned about a level pivot** | `build_wing` drops the part of the chord line that leans along the span. The trailing edge slides sideways, by 17 to 40 mm at the root, 5 to 11% of the reference chord. Incidence is right within 0.07° on average. Reported apart. Putting the quarter-chord line in the right place instead lowers dCm/dCL by 0.006 to 0.023, which would cut these errors but not remove them |
| Fin | Left out. A candidate has a wing and one tail. It should not matter without sideslip |
| Thickness between stations | AeroSandbox joins thickness ratios, not thicknesses. With the source stations alone the Report 678 wing came out 0.2% of chord too thin and failed the read-back, so three stations were added per interval |
| Elliptical tail | Held by 12 source stations, cut off at 5.46 of 5.51 in as in the earlier study |
| Thick sections | The 18% root goes in through NeuralFoil's lift and moment. The lifting line itself has no thickness |
| Reynolds number | 3.1 and 2.8 million, matched in the solver. Our sample aircraft fly at roughly a twentieth of that |

## Method

- **What runs:** `planeopt.mvp_flight.LongitudinalModel.loads`, the function behind trim and static margin for wing-and-tail candidates. It runs AeroSandbox's lifting line with NeuralFoil sections and adds `aero.fuselage_cm_alpha` with factor 0.9. Wings go through `wingbuilder.build_wing`. Nothing of these was written again.
- **Mesh:** the evaluator's 4 strips between stations and a core of 1e-6 m. 8 strips were run on every case, other meshes and a core of 1e-8 m on seven.
- **Comparison:** cases, measurements, wall upwash, moment points, fit from −4° to 8° and the 1.05 Mach factor are imported from the [earlier study](../tailed-tunnel/README.md). The sums first have to reproduce 228 of its AVL numbers. TN 1478 is solved near Mach zero at the right Reynolds number, like AVL and flow5. Solving at Mach 0.35 changes dCm/dCL without the body by 0.002 at most.
- **Added after the comparison was seen:** the incidence windows, the size of our own body terms and the section slopes, all in [extras.py](extras.py).

## Limits

- Slopes only. Trim and absolute moment were not compared.
- The lifting line is trusted by the evaluator up to CL 0.85. Some V-tail points go to 0.93 before the Mach factor.
- 16 strips cannot be run on the elliptical tail. The strips at its tip get a micron wide, some point backwards and the solver returns nan. `aero.mesh_convergence_check` uses 16 strips, so a candidate with closely spaced tip stations might meet this.
- NeuralFoil assumes free transition in clean air. The state of the flow on the tunnel models is not known.
- The limits of the [earlier study](../tailed-tunnel/README.md#limits) apply too.
- The same body term is added to all three methods. It is 53% larger than the measured moment of the Report 678 body on its own.

## Replay

From the repository root. The predictions need `LL_RUNS`, a scratch folder outside the repository.

```sh
uv sync --frozen
export PYTHONPATH=src:. OPENBLAS_NUM_THREADS=1 LL_RUNS=SCRATCH
S=docs/studies/lifting-line-tunnel
.venv/bin/python $S/prove_readback.py SCRATCH/proof
.venv/bin/python $S/predict.py
.venv/bin/python $S/compare.py       # reads saved results only
.venv/bin/python $S/extras.py
```
