# Does our lifting-line model predict pitch stability on aircraft with a tail?

25 December 2026 · Issue #32 · NACA Report 678 (wing and tail) and TN 1478 (wing and V-tail) · No production code changed

**Its slope errors are about as large as those of AVL with `CLAF` 1 and flow5, and this data does not show which of them would be most accurate on our aircraft.** This is the model that judges static margin and trim for our wing-and-tail aircraft. With the evaluator's body term its average error is 1.5 points of static margin on the normal tail and 5 on the level V-tail. AVL's is 1.1 and 2.1. **But that ranking depends on the body term, which is too large on these models.** Take the body error out and the lifting line comes out closer on both.

**With the body error removed, both predict too much stability on the normal tail.** On the level V-tail AVL still does, and the lifting line is about right. Our aircraft have slim bodies, so too much predicted margin is the side to watch.

**The lifting line's own weakness is that its margin swings with incidence.** On our `vtail_sample` it gives 8 to 21% depending on where it is asked. AVL gives 12 to 15%.

This was not a blind test. The tunnel results, and the errors of AVL and flow5, were known beforehand. The [method and settings](#method) were committed before any comparison, and nothing was tuned afterwards. Parts marked † were added after an independent review.

## Pitch stability, tail on

Mean error in dCm/dCL, prediction minus tunnel, with the evaluator's body term. Positive means too little stability is predicted. 0.01 is 1% of the reference chord in static margin. In brackets, the smallest and largest error.

| Method | Report 678, 12 cases | V-tail level, 3 cases | V-tail turned, 5 cases* |
|---|---:|---:|---:|
| **Lifting line, evaluator's mesh** | **+0.015** (−0.006 to +0.044) | **+0.051** (+0.029 to +0.072) | +0.094 (+0.065 to +0.139) |
| Lifting line, twice the strips | +0.014 (−0.009 to +0.041) | +0.056 (+0.036 to +0.077) | +0.093 (+0.063 to +0.138) |
| AVL, `CLAF` 1, aligned strips | +0.011 (−0.002 to +0.028) | +0.021 (+0.009 to +0.040) | +0.042 (+0.010 to +0.062) |
| AVL, `CLAF` 1, AeroSandbox strips † | +0.027 (+0.014 to +0.045) | +0.025 (+0.012 to +0.044) | +0.047 (+0.012 to +0.068) |
| AVL as written, aligned strips | +0.056 (+0.044 to +0.073) | +0.040 (+0.030 to +0.058) | +0.060 (+0.028 to +0.080) |
| flow5 | +0.012 (−0.004 to +0.028) | +0.049 (+0.030 to +0.069) | +0.060 (+0.049 to +0.078) |

- \* The lifting line and AVL did not solve the turned V-tails with the exact tested geometry. flow5 did. See [Geometry](#geometry).
- **The 12 Report 678 cases share one model,** one tail and one body, so they are not 12 independent tests. Four of them (322, 323, 325 and 329) rest on two points only.
- **The aligned AVL is not the AVL in our evaluator †.** It has 60 strips a side that line up behind each other, with all surfaces in one `COMPONENT`. `mvp_controls.py` uses 24 strips on the wing and 16 on the tail, not aligned, with the tail in its own component. The AeroSandbox row, 30 strips not aligned, is nearer to that. With the evaluator's body term it beats the lifting line in 2 of the 12 cases, the aligned one in 9. Moving pitch to AVL would need the aligned mesh.

### The body decides the ranking †

The same errors with the body added in four ways:

| Body | Method | Report 678 | V-tail level | V-tail turned* |
|---|---|---:|---:|---:|
| Evaluator's term | Lifting line | +0.015 | +0.051 | +0.094 |
| | AVL, `CLAF` 1, aligned | +0.011 | +0.021 | +0.042 |
| | flow5 | +0.012 | +0.049 | +0.060 |
| Measured moment of the body alone | Lifting line | −0.006 | not measured | not measured |
| | AVL, `CLAF` 1, aligned | −0.012 | | |
| | flow5 | −0.009 | | |
| Set so that the method's own tail-off slope is exact | Lifting line | −0.017 | +0.005 | +0.047 |
| | AVL, `CLAF` 1, aligned | −0.032 | −0.027 | −0.007 |
| | flow5 | −0.019 | +0.007 | +0.018 |
| No body | Lifting line | −0.046 | −0.129 | −0.088 |
| | AVL, `CLAF` 1, aligned | −0.054 | −0.158 | −0.138 |
| | flow5 | −0.049 | −0.124 | −0.114 |

- **With the tail-off slope made exact, aligned AVL is further out than the lifting line in all 12 Report 678 cases and on average on the level V-tail.** What is left is mostly the tail, and AVL makes it too strong. With AeroSandbox strips AVL is at −0.016 and −0.023, but that gain on Report 678 is a mesh error.
- So AVL's lead on the V-tail in the first table comes from a tail error that cancels part of the body error. It is not evidence that AVL is better there.
- A slim body has little to cancel. **These tests do not say which method is more accurate for such an aircraft.**

[All cases](comparison.csv) · [Averages](summary.csv) · [Body treatments](body-treatment.csv)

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
- For the turned V-tails the setting effect runs from 24% too small to 32% too large. AVL and flow5 are 8% to 42% too large in every pair. Only flow5 had the exact geometry.
- **The V-tail error is mostly the body.** The level V-tail's own share is right within 2% on average. With the tail off the model is already out by 0.057.

## Why it scatters

- **Its slope changes with incidence.** The evaluator takes static margin from three points over 4°. Moving that window between 0° and 6° changes the answer. [Windows](window.csv)

| Change of dCm/dCL per aircraft, mean (largest) | Report 678 | V-tail |
|---|---:|---:|
| Lifting line | 0.027 (0.086) | 0.047 (0.104) |
| AVL, `CLAF` 1 | 0.002 (0.006) | 0.026 (0.036) |
| Tunnel | 0.023 (0.057) | 0.034 (0.052) |

- **The section data causes most of it on the normal tail †.** With a straight 2π section lift in place of NeuralFoil's curve, and section drag and moment held, the swing over the four windows drops from 0.038 to 0.008 on Report 678. On the V-tails it drops only from 0.051 to 0.034. The rest there is about what AVL shows, so it comes from the layout. [Test](section-test.csv)
- NeuralFoil's lift slope for the NACA 0009 varies between 0.103 and 0.120 per degree within 6° of zero at Re 1.5 million, about that of the tunnel tail. At Re 190,000 it varies between 0.076 and 0.176. [Section](section.csv)
- **Both codes depend on the mesh when the tail lies in the wing's wake.** On combination 322 without the body, the lifting line goes −0.175, −0.166, −0.161, −0.154 with 1, 2, 4 and 8 strips, and changing the vortex core from 1e-6 to 1e-8 m moves it by 0.027. AVL moves by 0.022 between AeroSandbox's strips and aligned ones †. The repository's own tolerance, `aero.LL_SM_MESH_TOL`, is 0.002. The other lifting-line cases move by up to 0.015 between 4 and 8 strips, the tail-off ones not at all. [Checks](checks.csv)

### On our own aircraft †

`vtail_sample` at its default dimensions, 11 m/s, control neutral, CG 0.47 m, body term included. Static margin by the centre of the window:

| Method | 0° | 2° | 4° | 6° |
|---|---:|---:|---:|---:|
| **Lifting line, as the evaluator runs it** | **11.3%** | **21.3%** | **17.0%** | **8.4%** |
| Lifting line, straight section lift | 19.3% | 16.4% | 14.0% | 14.6% |
| Lifting line, straight lift, drag and moment held | 13.6% | 14.5% | 15.4% | 16.4% |
| AVL, `CLAF` 1, AeroSandbox strips | 12.2% | 13.2% | 14.2% | 15.2% |
| AVL as written, AeroSandbox strips | 9.7% | 10.8% | 11.8% | 12.9% |

- The swing of 13 points is wider than the whole allowed window of 8 to 15%. The verdict can depend on the incidence at trim.
- **The swing is not proven false.** The tail chord flies at Re 83,000 to 113,000, and real sections can behave unevenly there. We have no tunnel data for a wing and tail at that Reynolds number.
- [All methods](own-aircraft.csv)

## What this means for static margin

- **Predicted margin less true margin is minus the error.** With the evaluator's body term, the true margin of Report 678 was 1.5 points higher than predicted on average, from 0.6 lower to 4.4 higher. On the level V-tail it was 3 to 7 points higher.
- **That safe side comes from the body term.** With the tail off it is worth 0.065 in dCm/dCL on Report 678 and 0.20 on TN 1478. On our two distinct sample aircraft, at default dimensions, it is 0.013 and 0.019. [Sizes](designs.csv) lists four names, but three of them have the same default geometry.
- With the body error removed, Report 678 is predicted 1.7 points too stable by the lifting line and 3.2 by aligned AVL. On the level V-tail it is 0.5 points too little and 2.7 too much. **On a slim aircraft the margin could well be predicted too high.** How much was not measured.
- No design, limit or margin was changed.

## Geometry

**Everything in the Report 678 and level V-tail columns matches the tested geometry.** Of 866 solves, 831 were read back from the panels that were solved, 69,247 checks in all, against the source JSON. The other 35 are the quarter-chord variant below, which is off by design. Exact cases had no miss. The read-back was given 16 wrong aircraft and [caught all of them](readback-proof.csv). [Largest differences](readback.csv)

What the evaluator's path cannot hold:

| Item | What was done |
|---|---|
| **V-tail turned about a level pivot** | `build_wing` drops the part of the chord line that leans along the span. The trailing edge slides sideways, by 17 to 40 mm at the root, 5 to 11% of the reference chord. Incidence is right within 0.07° on average. Reported apart. Putting the quarter-chord line in the right place instead lowers dCm/dCL by 0.006 to 0.023, which would cut these errors but not remove them |
| Fin | Left out. A candidate has a wing and one tail. It should not matter without sideslip |
| Thickness between stations | AeroSandbox joins thickness ratios, not thicknesses. With the source stations alone the Report 678 wing came out 0.2% of chord too thin and failed the read-back, so three stations were added per interval |
| Elliptical tail | Held by 12 source stations, cut off at 5.46 of 5.51 in as in the earlier study |
| Thick sections | The 18% root goes in through NeuralFoil's lift and moment. The lifting line itself has no thickness |
| Reynolds number | 3.1 and 2.8 million, matched in the solver. Our sample aircraft fly at roughly a twentieth of that |

**The other codes on the turned V-tails †.** AVL has the same sideways slide. It also keeps every chord line level and puts incidence only in the panel angles, as it does on any surface, so its trailing edge is a further 16 to 36 mm off the surface at the root. flow5 turns the finished tail, and its solved mesh has the trailing edge within 0.01 mm at root and tip in all five cases, on both meshes. The earlier study's read-back did not look at the slide. [Measured positions](turned-tails.csv)

## Method

- **What runs:** `planeopt.mvp_flight.LongitudinalModel.loads`, the function behind trim and static margin for wing-and-tail candidates. It runs AeroSandbox's lifting line with NeuralFoil sections and adds `aero.fuselage_cm_alpha` with factor 0.9. Wings go through `wingbuilder.build_wing`. Nothing of these was written again.
- **Mesh:** the evaluator's 4 strips between stations and a core of 1e-6 m. 8 strips were run on every case, other meshes and a core of 1e-8 m on seven.
- **Comparison:** cases, measurements, wall upwash, moment points, fit from −4° to 8° and the 1.05 Mach factor are imported from the [earlier study](../tailed-tunnel/README.md). The sums first have to reproduce 228 of its AVL numbers. TN 1478 is solved near Mach zero at the right Reynolds number, like AVL and flow5. Solving at Mach 0.35 changes dCm/dCL without the body by 0.002 at most.
- **Added after the comparison was seen:** the incidence windows, the size of our own body terms and the section slopes, all in [extras.py](extras.py).
- **Added after the independent review (†):** the body treatments, the straight section lift, `vtail_sample` and the turned tails, all in [review.py](review.py), and the AeroSandbox-strips rows in [compare.py](compare.py). The frozen predictions and the method did not change, nor did any earlier row of the comparison.

## Limits

- Slopes only. Trim and absolute moment were not compared.
- The lifting line is trusted by the evaluator up to CL 0.85. Some V-tail points go to 0.93 before the Mach factor.
- 16 strips cannot be run on the elliptical tail. The strips at its tip get a micron wide, some point backwards and the solver returns nan. `aero.mesh_convergence_check` uses 16 strips, so a candidate with closely spaced tip stations might meet this.
- NeuralFoil assumes free transition in clean air. The state of the flow on the tunnel models is not known.
- The limits of the [earlier study](../tailed-tunnel/README.md#limits) apply too.
- The same body term is added to all methods in the first table. It is 53% larger than the measured moment of the Report 678 body on its own.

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
# AVL352 is the pinned executable in docs/studies/fw-integration/m2/avl-evidence.tar.gz. The last argument, the raw runs of
# docs/studies/tailed-tunnel/solve/predict.py, can be left out. Then turned-tails.csv is not made again.
AVL352=PINNED_AVL .venv/bin/python $S/review.py SCRATCH/avl TAILED_RUNS
```
