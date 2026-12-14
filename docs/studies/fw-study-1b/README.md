# Study 1B | Can a model pick the wing that resists stall better?

**Keep W7 for continuity. No method has earned a stall-ranking role.** A useful design test would identify an improvement at the same lift demand and get its direction right against independent measurements. The available tunnel tests show that even the direction of an attached-lift change can be difficult to predict. B19 has no measured stall map.

The largest discrepancy is inside the existing method. At W7's fitted **9.054 m/s**, the fit requires CL 0.727. In [ten direct LL16 probes through 24°](attached/historical/A/retrospective.json) the largest sample was CL 0.386 at 14°. That leaves **4.79 N of modeled lift against 9.01 N required**. This gap is between calculations on the same B19 export. A difference between a tunnel article and its reconstruction cannot explain it. The physical maximum remains unknown.

[Brief](BRIEF.md) · [Protocol](PROTOCOL.md) · [Cases](CASES.csv) · [Evidence register](VALIDATION.md) · [Changes after the freeze](AMENDMENTS.md) · [Figure gallery](FIGURES.md)

![The fitted lift trend extrapolates beyond every direct LL16 result at the W7 speed](compare/historical-w7/ll16-w7-direct.png)

*The two blue samples are from 9.649 m/s. The circles are direct solutions at 9.054 m/s. Extending the fit illustrates the gap to the required lift coefficient. It does not give a measured incidence or a qualified first limit.* [Plotted values](compare/historical-w7/ll16-w7-direct.csv)

## What the tunnel tests can tell us

**Geometry can move a close call.** In the [S8036 experiment](https://www.emiliobotero.com/publications/low_re_taper.pdf#page=8), inferring chord from printed aspect ratio changed no taper decisions. Using outlines read from the drawing changed 15 of 40 lifting-line comparisons, 14 of 40 AVL comparisons and 5 of 39 VSM comparisons. Each involved a tie. Only two AVL residual ranges spanned the measured centre, and none did so for lifting line or VSM. These are alternate readings of a publication. The actual manufactured surfaces remain unknown. The [geometry report](GEOMETRY.md) separates reconstruction error, the solver's representation and physical uncertainty.

![Paired taper effects using stated dimensions, printed aspect ratio and traced outlines](measurements/drawing-summary/drawing-directions.png)

*A diamond marks a change between a tie and a directional call. The grey band spans ±0.02 in lift coefficient. The cross marks a missing pair.*

The five tapers at two Reynolds numbers and five corrected incidences gave 40 comparisons against the rectangle. Measured changes cleared the band and extraction allowance 29 times. The models rarely made a matching directional call. The table uses the preregistered nominal and rounded interpretations. It keeps the larger drawing test separate.

| Method | Mean absolute CL error at Re 100k / 150k | Same / opposite / abstained | Calls out of 40 | Agreement among calls |
|---|---:|---:|---:|---:|
| A · Lifting line | 0.0845 / 0.0684 | 1 / 1 / 38 | 5% | 1/2 |
| B · AVL | 0.0543 / 0.0408 | 1 / 1 / 38 | 5% | 1/2 |
| C · VSM | 0.0587 / 0.0368 | 2 / 3 / 35 | 12.5% | 2/5 |

All three supplied the 50 attached lift values. **No pair had a signed comparison from all three.** Four taper differences share a baseline and one tunnel campaign. The data leave total measurement uncertainty unresolved. These counts describe the replay. They cannot estimate the probability of picking a better design or of falsely predicting delayed separation. [Per-condition bias, mean and worst error](measurements/summary/s8036-condition-scores.csv) · [Direction counts](measurements/summary/s8036-direction-scores.csv) · [Equal-lift check](measurements/README.md)

For the [FX 63-137 replay](measurements/summary/fx-recomputed-scores.csv), C's attached CL mean absolute error fell from 0.112 at Re 80k to 0.016 at Re 100k. At 100k only A produced a bounded sampled peak against both observed branches. It underestimated peak CL by 30% ascending and 24% descending, reaching the maximum 8° and 4° early. The 80k measured curves ended at their largest sample. B and C supplied no qualifying aircraft peak. [Peak checks](measurements/summary/fx-peak-gates.csv)

## What the old B19 numbers mean

The bare wing is neutral, uncut and untrimmed. The warm forward case weighs 9.014 N. At 8 m/s it needs CL about 0.931 on the 0.255768 m² coefficient reference. Regional loading uses the projected 473.708 mm semispan and 0.255420 m² planform. The outer 40% starts at 284.225 mm. The fin cap does not enter these fractions.

| Fresh native replay | Meaning |
|---|---|
| [A · 9.054 m/s](attached/native-a-baseline.json) | Stock LL16 and W7 fit 0° and 4° at CL −0.0381 and +0.1111. The estimated root requires CL about 0.727. The leading station is 84.37 mm, with a competing outer peak near 304 mm. |
| [B · 7.727 m/s](attached/native-b-baseline.json) | Streamwise AVL requires CL 0.998, far above the sampled maximum near 0.375. The 15.461 m/s perpendicular estimate changes both normalization and Reynolds basis and extends beyond the studied speed range. |
| C · 6.21° and 6.33° at 8 m/s | The original warning on 32 and 64 panels per half occurs at 2.581 and 2.556 N. All 221 original states reproduced. The warning came at about 28% of the required lift. A lookup maximum at the end of a table cannot establish a section peak. |

The controlled track requires a supported interior section maximum. A and B compare attached lift demand with that maximum on the same strip. C follows the section angle through the peak because its local lift can fall again afterward. The circulation calculation uses the three-quarter-chord angle. The quarter-chord angle sets the force direction. A missing critical strip prevents a whole-wing conclusion.

### What happens at the actual 8 m/s demand?

**A never reached it on the sampled grid.** LL16 rose to CL 0.3854 at 14°, or 3.731 N, and fell at the higher samples. The [direct states](attached/A-attempts.csv) show that only two of 4,544 strips lacked peak support at 2°. This small gap breaks the whole-wing check before the first lower control. Support at a later angle cannot exclude an earlier event.

**B reached it algebraically.** Direct AVL gave 9.0176 N at 17.759°, just 0.00334 N above weight. The wake-angle proxy cannot independently establish local attachment and by 18° no strip passed its operating screen. A small force residual answers only the force-balance question.

At the [original fitted AVL speeds and mesh](attached/historical/B/retrospective.json), the corresponding direct weight matches took 18.973° at 7.727 m/s and 5.913° at 15.461 m/s. Neither establishes attachment. The second case tests only the historical conversion.

**C could not provide a supported first passage.** The controlled runs covered nine shapes at six speeds on two meshes. None of the 108 tracks established a whole-wing event. At the much lower CL 0.10 control, the first base proposal conflicted with the upper endpoint. The [smaller connected interval](vsm/base-cl010-lower-subinterval.json) gave 2.595° and 2.589° with residuals below 0.00013 N. Those are separately labeled diagnostics.

The nine [geometry fixtures](geometry/cases.json) move the quarter chord by up to ±25 mm, change tip washout by ±2°, redistribute about 15 mm of tip chord at fixed projected area, or blend to MH45 and S8036 outside the centre. The [station deltas](geometry/geometry-differences.csv) preserve the small true-chord change from rotating a section at fixed projected chord, the Reynolds changes with taper and the thickness and camber changes with profile. The solver meshes introduce additional differences. AVL's planned fine grid exceeded the executable's capacity, leaving a narrow 192 versus 206 strips per half comparison. [Failed grid and replacement](attached/AMENDMENTS.md)

### A useful load change can still be ambiguous for design

**Washout gave the clearest repeatable load change.** At CL 0.05 all three methods matched the requested force on both meshes for all nine shapes. The table compares the outer 40% share of total lift with the base. A tie falls within two percentage points. These are numerical load comparisons. Only one match passed the attachment screen, A's primary mesh with added washout. Its baseline failed, leaving no qualified pair.

| Change at CL 0.05 | A | B | C |
|---|---|---|---|
| Quarter chord forward / aft | Decrease / increase | Tie / tie | Tie / tie |
| Washout reduced / increased | Increase / decrease | Increase / decrease | Increase / decrease |
| Taper reduced / increased | Tie / tie | Tie / tie | Tie / tie |
| MH45 / S8036 | Tie / tie | Increase / increase | Increase / tie |

Across methods and meshes, adding washout removed about 12–15 percentage points of lift from the outer region. Reducing it added about 11–15 points. All three methods also put more load on the elevon region with MH45. The increase ranged from about four points in A to 23 in B, with C near seven. Agreement on direction leaves a large uncertainty in magnitude. [Cross-method signs](compare/results/b19-cross-method-stability.csv) · [Mesh ranges](compare/results/b19-sign-stability.csv)

At 8 m/s and CL 0.10, **reducing washout** gave C a lower required incidence by 0.51–0.53° but transferred 7.2–7.5 percentage points more lift to the outer wing. The elevon region gained about seven points. The MH45 change added 3.4–3.5 points of outer lift share. The tested sweep and taper changes each moved it by less than 0.4 points. With added washout the 32-panel outer share fell by 7.3 points, but the 64-panel target remained unresolved. These [supplementary numerical comparisons](vsm/alternative-cl010-paired.csv) include 17 of 18 target matches after the smaller-interval check, versus five on the original path. No measured relationship links those changes to improved outer reserve.

## Where did separation start in the tunnel?

The [Neal et al. oil-flow series](https://arxiv.org/pdf/2308.12442#page=4) covers five planforms at mean-chord Re 247,500. The published sequence suggests reversal near midspan between 16° and 18° on the unswept rectangle and between 14° and 16° on the unswept tapered model. The swept rectangle has an approximate 16–18° interval and no precise first station. The swept tapered models already show near-tip reversal in the first 14° image. The span zones are too coarse for a 10%-semispan test. Physical traversal direction and measurement repeatability are unknown.

All three methods ran on both [reconstructions](rpi/README.md) of each specimen. Across 470 scheduled incidence states, none of the [30 model and outline combinations](measurements/rpi-intervals.csv) supplied a supported passage to pair with the [observations](RPI.csv). An oil-flow reversal and a local section limit are different events. Neither an angle error nor a false-reassurance rate can be estimated from this comparison.

## Section and resolution checks

Of the 24 [matched XFOIL probes](attached/targeted-xfoil.csv), 11 of 12 A cases and all 12 B cases had a bounded sampled section maximum. Two A cases had incomplete paths between the operating point and the proposed peak. The B sample angles depend on a wake proxy. The [matched C check](vsm/README.md) shows why changing polar source alone does not resolve a maximum at the lookup endpoint. These tests cover selected stations. They cannot supply an unobserved denominator elsewhere on the wing.

Use the [joint comparison](compare/README.md) to inspect the raw attempts, control matches, sign ranges, failures and exclusions. The [A/B records](attached/README.md), [VSM records](vsm/README.md), [shape definitions](geometry/README.md) and [tunnel replays](measurements/README.md) contain the individual commands and assumptions.

## Cost of one candidate

Each trial used the same base at 8 m/s, seven incidences from 0° through 6° and two load refinements. All nine solves returned in all trials. Section support failures remain part of the result.

| Primary configuration | Cold seconds | Median of three warm trials | Warm range, seconds | Peak resident memory, GB |
|---|---:|---:|---:|---:|
| [A · LL16](attached/A-timing.json) | 348.63 | 216.53 | 214.55–264.66 | 5.34 |
| [B · AVL](attached/B-timing.json) | 119.25 | 124.47 | 120.24–131.45 | 1.48 |
| [C · 32 panels per half](vsm/timing.json) | 17.04 | 9.52 | 9.48–10.11 | 0.57 |

The shared host was running other research jobs. A and B timed the WSL candidate loop with imports separate, reused geometry and tables on warm passes and sampled process-tree memory. C ran on Windows, included cold imports, reused compiled code and rebuilt the geometry and polar table on each pass. Its peak covers the Windows process. Each worker used one math thread. Timing includes the method's actual resolution and refusals. A short runtime confers no accuracy credit.

The [attached runs](attached/attempt-accounting.csv) account for 335 A states and 392 B states. Add 310 [S8036 nominal, rounding](measurements/s8036-native/native-s8036.csv) and [drawing](measurements/drawing-native/drawing-native.csv) states per method and [1,652 C attempts](vsm/README.md) for 2,999 state entries. Even counting 26 additional AVL retry requests without deducting speed reuse leaves 3,025 against the 27,000 allowance. Section polar queries are separate. No supported event called for speed refinement. The [failure inventory](compare/results/b19-failures.csv) retains exclusions, including the superseded setup failures. Its rows include multiple reasons and statuses per attempt.

The [demand roster](compare/results/b19-matched-demands.csv) covers 216 distinct method, shape and target combinations. A and B each completed 23 groups, with all variants on two meshes at 8 m/s and five additional primary baseline speeds. The absence of a supported faster anchor stopped A/B variant speed extensions. C tested all six speeds for each shape and mesh. Seven B weight matches were algebraic only. **No weight match, first encounter or conditional speed qualified.** See the [event record](compare/results/b19-events.csv) and [factor decisions](compare/results/b19-decision-table.csv).

For offline checks run these commands from the experimental checkout root. The first two also ran before the study. The third checks the new archive and rebuilds the comparison tables without running the aerodynamic solvers.

```sh
python -m tools.aero29.verify_evidence
python -m tools.fw_study_1.verify
python -m tools.fw_study_1b.verify
```

In the [solver environment](../fw-study-1/replay/README.md), run `python -m pytest -q tools/fw_study_1b` with the study source and adapter directories on the Python path. Keep regenerated solver output separate from this archive.

## Decision for review

| Observable | Design factor and range | A · LL | B · AVL | C · VSM |
|---|---|---|---|---|
| Change in attached CL at fixed corrected angle | S8036 taper 0.2–1, 0–8°, Re 100k and 150k | Diagnostic only | Diagnostic only | Diagnostic only |
| Change in span loading at equal numerical lift | B19 sweep, washout, taper and profile, 8 m/s at CL 0.05 and 0.10 where paired | Diagnostic only | Diagnostic only | Diagnostic only |
| Verified attached load transfer at equal lift | Same B19 controls and factors | Unresolved | Unresolved | Unresolved |
| Absolute lift and moment on tunnel models | FX 80k and 100k branches and TN 2284 swept loading within the sampled ranges | Diagnostic only | Diagnostic only | Diagnostic only |
| Bounded aircraft maximum and its angle | FX 100k tested branches, other geometries unresolved | Diagnostic only, missed both targets | Unresolved | Unresolved |
| Location and incidence of first section limit, outer and elevon reserve, conditional speed | All four B19 factors, 7–11.5 m/s | Unresolved | Unresolved | Unresolved |
| Physical onset and progression | Sweep and taper in the RPI series, washout and profile lack matched maps | Unresolved | Unresolved | Unresolved |
| Reliable direction of a stall improvement | All four factors, no eligible independent set | Unresolved | Unresolved | Unresolved |

**None is eligible for Study 2 comparison as a stall-ranking method.** The most useful next measurement is a matched low-Reynolds-number pair differing only in washout, with as-mounted section coordinates, twist and incidence surveys, repeated lift and moment sweeps in both directions and synchronized span-resolved reversal observations. Resolve both the inboard and outer competitors before and after first onset. That would directly test whether the observed loading tradeoff predicts an earlier loss of attached flow.

Retain production, W7, P1, launch, CG and ranking decisions. W9 remains open pending CAD. This study supports no trimmed equilibrium, controllability or safe-speed conclusion. Study 2 has not started.
