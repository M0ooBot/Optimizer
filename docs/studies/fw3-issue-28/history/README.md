# FW-3 historical decision audit

## What was replayed

The [C4 frozen archive](c4-frozen.tar.gz) and [C5 frozen archive](c5-frozen.tar.gz)
contain their exact bound geometry, workbook, intent and catalog. Each includes
a replay record with the original warm W7 arrays, nominal launch states,
machine-independent provenance, and a file hash manifest. The predictor
provenance preserves selected coarse LL, coarse AVL and trim outputs with
the original predictor record and script hashes. The packages are 2.18 MB
and 2.38 MB and omit host runtime data and executables. The full original run
snapshots also survive under the historical WSL repository. See the
[C4 replay](c4-w7-replay.json) and [C5 replay](c5-w7-replay.json) for their
original result and section hashes.
The saved AVL binary matches SHA-256
fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a.
The warm nominal W7 replay used the archived sections and workbook-derived mass,
saved atmosphere, neutral controls, LL16 and the original Optimizer revision for
each candidate. All compared arrays and scalars matched the saved evidence exactly.
The other historical verdicts in this audit come from the frozen evaluations.

| Input | C4 | C5 |
| --- | --- | --- |
| Saved evaluation | evaluation-d1e95959b4c04e938044dffe99e0a22b | evaluation-a98640351aea43c1a0bcac408357a177 |
| Frozen geometry subdirectory | fw3l1-c4-lw15-light2 | fw3l1-c5-light |
| Optimizer that ran the evaluation | 1b5e6500 | 5c58dea2 |
| WingBuilder recorded by bundle | b24a89b5 | bebc34ec |
| Source definition in WingBuilder | c4-lw-span15.json | c5-inboard-stall.json |
| Projected full span | 1.490224 m | 1.496435 m |
| Bare semispan to fin joint | 0.5260 m | 0.5116 m |
| Reference area | 0.335558 m² | 0.331957 m² |
| Warm nominal mass | 0.901249 kg | 0.914751 kg |
| Warm nominal sample speed | 8.341801 m/s | 8.449520 m/s |

Source definitions were recorded in commits following the export. The actual builder
commits come from the frozen candidate manifests. C5's export required the branch's
0.01 mm tolerance floor for fin droop. [C4 source definition](https://github.com/M0ooBot/Wing-Builder/blob/1b8732e50447612c99e97e6f7613c0caa6f47088/aircraft/fw1/fw3-loop-1/c4-lw-span15.json), [C5 source definition](https://github.com/M0ooBot/Wing-Builder/blob/514bdee9dbb5dc0bf963cf2c86aed8169ffa733a/aircraft/fw1/fw3-loop-1/c5-inboard-stall.json), [C5 handoff](../../../FW_C5_HANDOFF.md)

| Warm bare-wing W7 diagnostic | C4 | C5 |
| --- | ---: | ---: |
| Modelled first-section speed, m/s | 7.6493 | 8.0234 |
| First region, % bare semispan | 92.15 | 13.76 |
| Peak utilization at or inside 60% | 0.8618 | 1.0000 |
| Peak utilization outside 60% | 1.0000 | 0.8190 |
| Inboard minus outboard peak | −0.1382 | +0.1810 |
| Elevon midpoint utilization | 0.8388 | 0.7696 |
| Elevon midpoint reserve to the inferred section limit | 0.1612 | 0.2304 |
| Aircraft CL at 4° in the fit | 0.2647 | 0.2715 |
| Extrapolated aircraft CL at first section limit | 0.7611 | 0.7098 |
| Warm pack-forward power-off launch speed, m/s | 9.179 | 9.628 |
| Warm pack-forward power-off launch command, deg | −4.01 | −5.78 |
| Cold pack-forward power-off launch command, deg | −4.10 | −6.19 |

The C4 and C5 location reversal is a 0.3193 change in the modelled difference
between the two regional maxima. The peak was visibly separated from the competing
region in both archived predictions. C5's change in modelled speed was +0.3741 m/s,
crossing 8.0 m/s at nominal mass. For C4 the location criterion fails and the
speed criterion is open across its mass and section-limit range. For C5 the speed
criterion remains open with its own range. The fit samples two attached angles,
0° and 4°. First section limit is obtained by extrapolating LL loading in aircraft
CL to a NeuralFoil maximum. Physical first separation, global CL maximum, and
controllable launch require their own evidence. [Archived checks and original design decision](https://github.com/M0ooBot/Optimizer/blob/f08c72a1342ac28b6b4448071838767e129aeb7d/designs/flying-wing-1/DESIGN_RECORD.md#L641-L718)

## Decision trace

| Decision | Evidence and counterfactual |
| --- | --- |
| Switch from the hand estimator to direct wing_stall for first location | The C4 design prediction of 7.39 m/s at 14.3% semispan was the estimator's **LL** field. The same archive also has a coarse AVL result of 5.05 m/s at 24.0% that the record did not use. The predictor compressed geometry to selected centre and panel sections, used a coarser LL mesh at 10 m/s, simplified Reynolds iteration and interpolated limits from 14 foil stations. The deep evaluator run used all exported sections and a different polar workflow. The disagreement is mostly a comparison of two LL implementations, with several differences. The published C4 estimator's sparsely recorded profile has 0.95 at 13% and 0.94 at 81%, so it cannot resolve the true margin between its own localized competing peaks. The exact evaluator replay establishes a 0.138 gap favouring the outer peak. |
| Open, then reopen C5 | The initial stop cited separate fin droop and guide refusals, W7's precondition on increasing section-polar lift, and W2 margin. C5 required a WingBuilder tolerance change, less sweep and a coupled move aft to recover static margin. Shorter panel, longer centre chord, altered twist and fins were also used. The sufficiency of sweep alone was not established in the decision record. |
| Tip washout, root incidence and profile alternatives | The notes explicitly attribute some exclusions to the section attached-flow guard (−9° tip or 9.5–10.5° root trials). The archived C5 screen confirms two W7 refusals among 25 distinct geometries. The original records identify genuine geometric restrictions for several more negative twist and high-lift/thick tip trials, including fin front-view or guide rules. The fail reasons are distinct. The −9° tip's W7 refusal is compatible with either physical separation or a false guard refusal. The archives include C5 trial geometries for replay. |
| Apply a general stall-speed offset | A single C3 estimate-to-evaluator difference of −0.34 m/s motivated the informal offset. The regular-PLA C4 plan still exceeded 8.0 m/s both ways (8.96/9.30). The superseded 1.30 m LW-PLA C4 crossed the nominal speed criterion (7.89/8.23) but already exceeded the 90% elevon threshold (92.8%), and the designer changed the span cap. At 1.50 m the speed prediction was inside the nominal limit both ways (7.39/7.73). Observed C4 estimator error was −0.259 m/s. C5's hand estimator was +0.257 m/s at a different assumed mass, and its separate direct W7 probe was −0.073 m/s at 101325 Pa and 0.9195 kg. None of these differences is an independent physical error. Searches in the evaluated and current production Python and the archived trial scripts found no hard-coded 0.34 m/s offset. A discarded geometry attributable to this offset alone was not found. |
| Extrapolate estimator trim to the evaluator launch CL | The design record states that the cold C5 estimate of −4.41° at its assumed 9.9 m/s would become −6.15° at the evaluated CL, near the saved −6.19° at 9.110 m/s. The validation at the original assumed speed and an instrumented independent trim measurement are absent. C5's warmer, pack-forward power-off trim still needed 1.76° more nose-up command than C4, even at C5's higher evaluated launch speed. The historical launch trim extrapolation was announced for C6. Adoption in a subsequently evaluated C6 was not found. |
| Retain independent requirements | The designer restored 1.30 m because the 1.50 m aircraft felt too large. This rules out original C4 and C5 today. The original design retained the 10×8 propeller on measured propulsion and cruise power, with motor position and uncut geometry explicitly recorded. There is no evidence those choices changed because of the LL first-station result. W9 remains a CAD check on the actual installation. |

[Estimator calibration on C3](https://github.com/M0ooBot/Optimizer/blob/f08c72a1342ac28b6b4448071838767e129aeb7d/designs/flying-wing-1/DESIGN_RECORD.md#L416-L427), [Superseded 1.30 m C4 and span change](https://github.com/M0ooBot/Optimizer/blob/f08c72a1342ac28b6b4448071838767e129aeb7d/designs/flying-wing-1/DESIGN_RECORD.md#L562-L590), [Trial fixtures](../../../../tools/data/fw_trial_screen_issue21_clean.json), [Current span ruling](https://github.com/M0ooBot/Optimizer/blob/d641fc2f190df79a18016d8b3f9ee35e6eea97d5/designs/flying-wing-1/DESIGN_RECORD.md#L173-L177)

The archived predictor evidence is in ~/fw3-loop-1/est/c4lw15-final.json
(SHA-256 7f1a27b0c6b8fefe4c06b44454286e075669e9604f19a64c3e7de2d5c50f2049),
~/fw3-loop-1/est/c5-final.json
(d27e5755e6acfba42e77c8d227ce1687cf6d8780b0054c1b94595df2615ec831),
and ~/fw3-loop-1/scripts/est.py
(4cac17afde3471f8d069399d3fd77d09daad9407ff6f831ba02406488fecf3d7).

## Isolated sweep and CFD inputs

Sweep-only lowers C4's nominal outer leading-edge tangent by 0.14 from
0.59 to 0.45, anchored at the 130 mm centre joint. It translates each exported
outer section forward by 0.14 times its projected spanwise distance from that
joint. The C4 fin translates rigidly forward 55.44 mm at its root. For transfer,
apply the same tangent decrement to B19, with its own 150 mm centre joint and
473.708 mm bare semispan. The B19 experiment therefore reduces its nominal sweep
from approximately tan 0.318 to tan 0.178. Local chord, profile, section axes, height,
twist, projected span, hinge fractions and panel lengths are held. The hinge
endpoints move with their sections, so the hinge line x component changes. Cruise and
launch installation positions are not re-optimized. The fin joint is continuous,
although the fin and swept main wing need not share the original derivative there.
The shears are aerodynamic geometry controls without build or spar acceptance.

The exact frozen C4 and C5 CFD section paths are the respective snapshot geometry
subdirectories in the table above. When produced with the command below,
the C4 shear is at runs/aero29-history/c4-sweep-only/sections.json
(SHA-256 2f3c0bd259ccbe809319169a0422d672c1f627b3bbc7f0f53572501425d724be)
and B19 at runs/aero29-history/b19-sweep-only/sections.json
(48255995e5da80aab733ded2e43cd23b21eaed6b5dc781e382a7d53eabb76b2d).
Sidecars record geometry reference data and both hinge endpoints.
Use the main-wing rows through the fin joint for the bare comparison, with both
halves mirrored. No propeller flow, motor, control-gap or cutout is included.

The paired CFD runs use neutral elevons, 8.45 m/s, 293.15 K, 99535.9563 Pa,
ρ = 1.182845 kg/m³ and ν = 1.533088 × 10⁻⁵ m²/s. The primary two-grid
comparison uses 5°. A reused-grid 6° pair tests the LL incidence-guard
refusal. At 6°, LL still computes a lift result, but the guard refuses
its use in the linear load fit. The 6° CFD calculations do not calibrate
the guard against an observed physical stall.

## Controlled bare-wing comparison

The [bare matrix](bare-matrix.json) uses production d641fc2, four LL
subdivisions per export interval and stock AVL with eight chordwise panels and
at least one strip per export interval. Historical shapes use 8.45 m/s and
C4's 0.901249 kg for the first-limit fit. B19 and its shear use 9.6494354162 m/s
and 0.9192 kg. All use warm air and neutral elevons. AVL body strip forces were
projected to wind axes, closing within 0.000015 N. Full decks, commands,
sidecars, strip forces and 25 mm overlap integrals are in
runs/aero29-history/bare-matrix.

| Bare geometry | LL lift at 4°, N | AVL lift at 4°, N | LL inner 60% share | AVL inner 60% share |
| --- | ---: | ---: | ---: | ---: |
| C4 | 3.857 | 7.642 | 63.70% | 78.25% |
| C4 sweep-only | 4.018 | 7.713 | 64.80% | 78.55% |
| C5 | 3.957 | 7.839 | 58.74% | 75.78% |
| B19 | 1.584 | 1.851 | 68.38% | 87.00% |
| B19 sweep-only | 1.546 | 1.848 | 72.35% | 87.25% |

A [negative-angle AVL extension](negative-angle-avl.json) supplies the
common historical lift bracket. This compares load fractions at matched CL
using local brackets on each sampled solver curve. The C5 reference area is
1.07% smaller, so at CL 0.25 it carries 3.505 N versus 3.543 N for both C4
cases. The sweep-only comparison exactly matches force because it retains
C4's reference area.

| Bare geometry | LL angle at CL 0.25 | AVL angle at CL 0.25 | LL inner 60% share | AVL inner 60% share |
| --- | ---: | ---: | ---: | ---: |
| C4 | +3.302° | −0.918° | 65.30% | 88.74% |
| C4 sweep-only | +3.023° | −0.935° | 67.22% | 89.17% |
| C5 | +2.988° | −1.328° | 60.14% | 83.30% |
| B19 | +7.849° | +5.957° | 57.20% | 78.67% |
| B19 sweep-only | +7.735° | +5.946° | 59.79% | 78.96% |

At matched CL 0.25, C4's shear increases inner share by 1.92 percentage
points in LL and 0.43 in AVL. The 5.16- and 5.43-point C4→C5 outward
redistributions are larger. The methods agree on the directions of these
small-to-moderate changes and differ by more than 20 percentage points in
the absolute distribution. The B19 sweep response is +2.59 points in LL
and +0.29 in AVL and also leaves a large difference in loading.

| Bare geometry | LL limit, m/s | LL region | LL inboard − outboard peak | LL elevon use | AVL limit range, m/s | AVL region |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| C4 | 7.477 | 90.2% | −0.081 | 87.4% | 11.714–12.213 | 12.8–12.9% |
| C4 sweep-only | 7.085 | 14.1% | +0.030 | 89.2% | 11.777–12.252 | 12.8–12.9% |
| C5 | 8.029 | 14.0% | +0.229 | 75.1% | 13.658–14.251 | 12.9–13.2% |
| B19 | 9.152 | 17.8% | +0.055 | 90.9% | 15.270–15.471 | 16.4–16.5% |
| B19 sweep-only | 9.110 | 18.1% | +0.088 | 84.3% | 15.326–15.527 | 16.4–16.5% |

AVL strip loads are interpolated to the LL y locations for the first-limit
fit. The two entries use AVL's native cl_norm and AVL cl projected by the
common LL chord-normal dynamic pressure. Both use the LL airfoils, incidence
guard and effective-chord Reynolds and Mach iteration. This tests the
sensitivity to a convention. Some AVL limits fall below the lower 0° sample
and all the historical LL limits fall far above their higher 4° sample.
The inferred speeds and sections remain model outputs. All peak utilizations
and reserves are in the matrix.

Sweep alone changes the C4 LL governing region on this lattice, but only
gives the inboard peak a 0.030 lead. The AVL fits already put the C4 peak
inboard and slightly increase the inferred speed after the shear. B19 shows
no LL first-region switch, although the shear moves midpoint utilization
below 90%. It keeps modelled W7 speed above 8.0 m/s and the 1.2× launch speed
above 10 m/s. Both AVL interpretations would reverse C4's archived warm
nominal speed screen and put its 1.2× launch above 14 m/s.

A [deck audit](geometry-check.json) compares the original chord axes with
LL geometry and AVL surface cards. For C4 the source axes agree with the
LL geometry to 0.000009°. The AVL cards match LL coordinates and chord
within 5 nm and section twist within 0.00000005°. LL sees root incidence
+6.997° at α=0° and +10.997° at α=4°. The deck specifies the root Ainc
once with no whole-wing rotation and both controls neutral. AFIL matches
the corresponding repaneled LL profiles to file precision. Native AVL
uses its thickness lift-curve multiplier, about 1.10–1.13 for C4. A dropped
or doubled input twist does not explain the lift discrepancy.

The [5° check](five-degree-guard.json) stays inside the LL4 section
incidence guard on both C4 shapes, with 4.234 N on original C4 and
4.431 N after the shear. Both fail the guard at 6°.

The [finned matrix](finned-matrix.json) repeats the 0° and 4° calculations
on the continuous finned surface at the same speed. At 4°, the LL/AVL
whole-aircraft lift is 4.57/9.01 N on C4, 4.72/9.10 N with the C4 shear,
and 5.08/9.55 N on C5. Inner 60% share increases 1.58 points in LL and
0.46 in AVL with the C4 shear. Adding the fins does not remove the loading
disagreement. All three finned first-limit fits and both shared-polar AVL
conventions are unresolved because a strip on the fin fails the shared
0° incidence guard. C5 also fails the guard at 4°. The first-limit report
uses only main-wing panels to find the critical location, but validating
the whole-aircraft load fit still requires a valid fin incidence.
These are solver coverage failures. The bare first limits remain finite.
The retained archived finned trims use the actual historical masses.

## Paired CFD and decision

At 5° and 8.45 m/s, the fine bare CFD pair is closer to AVL on original
C4's absolute inner-60% share (76.68% CFD, 77.33% AVL, 61.99% LL).
The isolated sweep increases the centre ±150 mm force by 0.0286–0.0292 N
across both grids and both fine-grid convergence windows. The share rise
inside 60% is +0.39 to +0.73 percentage points. Global lift change
varies from −0.047 N on the coarse grid to +0.0025 N on the continued fine
grid, so the sign of a total-lift benefit is unresolved. The follow-up
5° fine continuation meets the residual and force-settling targets.
Full C5 moves 2.83 percentage points of lift out of the inner 60% at 5°
relative to C4. Its changed twist, centre and panel placement and fins
cannot be attributed to sweep alone. [CFD meshes, convergence and plans](../cfd/README.md#historical-and-measured-checks)

At 6°, C4 and its shear carry 8.461 and 8.477 N. The centre ±150 mm
gain is +0.0346 N and the inner 60% share increases by +0.367 percentage
points. At CL 0.569661 the interpolated 5°–6° CFD pair gains 0.388 points
inside that region. The matched-lift stock AVL interpolation gains
0.387 points. LL has no guard-valid bracket at this lift. The 6° pair
meets the lift settling criterion but misses the last-80 residual
criterion and has no second grid. Its 0.0165 N net difference is on
the scale of combined force drift. The small area with reversed
projected wall traction cannot locate physical first separation.
[C4 6°](../cfd/c4-alpha-6.json), [C4 shear 6°](../cfd/c4-sweep-only-alpha-6.json), [Historical 6° comparison](../cfd/README.md#historical-and-measured-checks)

The dimensional lift redistribution is small, and the SA runs use a
fully turbulent model without boundary-layer mesh layers. The C4 pair
does not bracket physical first separation or quantify elevon reserve.
The evidence warrants reopening the use of LL as sole first-station
authority. It leaves the stall rationale for C5 unresolved and gives no
basis to reverse the design. Keep the independent designer span limit.
The [decision log](../decision-log.csv) retains the separate trim and
estimator-bias decisions.

## Launch trim and speed basis

The [native stock AVL replay](launch-trim.json) uses each historical
finned export, archived pack-forward CG and mass, no power, and a
level-lift target at zero pitch moment. It reproduces the archived angles
and elevon commands to their printed precision before changing speeds.

| Warm power-off comparison | Speed, m/s | Symmetric elevon, deg |
| --- | ---: | ---: |
| C4 at its archived launch speed | 9.179 | −4.014 |
| C5 at C4's speed | 9.179 | −6.791 |
| C5 at its archived launch speed | 9.628 | −5.777 |

With speed held fixed, C5 requires 2.78° more nose-up command than C4.
C5's higher archived launch speed recovers 1.01° of that difference.
The shared-speed C5 command exceeds the nominal 6.7° W3 reference by
0.09°. This isolated power-off result does not establish the complete
±2° W3 band, powered launch or flight clearance. For cold C5, changing
speed from the historical estimator's assumed 9.90 to the saved
9.110 m/s increases the required nose-up command by 1.57°, from −4.617°
to −6.186°. The original estimator at 9.90 m/s gave −4.41° at CL 0.46,
while the exact model's load target there is 0.434. Holding speed
accounts for much of the apparent estimator discrepancy. Independent
pitch and elevon authority remain unverified, and using alternative W7
fits to propagate speed into powered climb and the full CG interval
stays open. [W3 and W10 criteria](../../../PLAN-FLYING-WING.md)

## Repeat

Use a private shell in the study checkout. The tested Python environment on Ubuntu
was ~/.venvs/pr27-fixes, with AeroSandbox 4.2.10,
NeuralFoil 0.3.3, NumPy 2.4.6, SciPy 1.18.0, and system AVL 3.52 under
~/.local/bin/avl. Run the jobs sequentially with one BLAS thread.

~~~sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 BLIS_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
py=~/.venvs/pr27-fixes/bin/python
results=docs/studies/fw3-issue-28/history
scratch="$(mktemp -d)"
mkdir "$scratch/c4" "$scratch/c5" "$scratch/b19"
tar -xf "$results/c4-frozen.tar.gz" -C "$scratch"
tar -xf "$results/c5-frozen.tar.gz" -C "$scratch"
tar -xf docs/studies/fw3-issue-28/baseline/b19-frozen.tar.gz -C "$scratch/b19"
c4="$scratch/evaluation-d1e95959b4c04e938044dffe99e0a22b"
c5="$scratch/evaluation-a98640351aea43c1a0bcac408357a177"
b19="$scratch/b19"
git archive 1b5e6500 src | tar -xf - -C "$scratch/c4"
git archive 5c58dea2 src | tar -xf - -C "$scratch/c5"

PYTHONPATH="$scratch/c4/src" "$py" tools/aero29/history/replay_w7.py \
    "$c4" --output "$results/c4-w7-replay.json"
PYTHONPATH="$scratch/c5/src" "$py" tools/aero29/history/replay_w7.py \
    "$c5" --output "$results/c5-w7-replay.json"

export PYTHONPATH="$PWD/src:$PWD"
"$py" -m tools.aero29.history.sweep_sections \
    "$c4/inputs/designs/flying-wing-1/geometry/fw3l1-c4-lw15-light2" runs/aero29-history/c4-sweep-only
"$py" -m tools.aero29.history.sweep_sections \
    "$b19/inputs/designs/flying-wing-1/geometry/b19" runs/aero29-history/b19-sweep-only
"$py" -m tools.aero29.history.loading --c4 "$c4" --c5 "$c5" --b19 "$b19" \
    --avl ~/.local/bin/avl --output "$scratch/bare" --summary "$results/bare-matrix.json" --models bare
"$py" -m tools.aero29.history.loading --c4 "$c4" --c5 "$c5" --b19 "$b19" \
    --avl ~/.local/bin/avl --only-avl --alphas -3 0 --match-cl .20 .25 \
    --models bare --cases c4 c4-sweep-only c5 \
    --output "$scratch/negative" --summary "$results/negative-angle-avl.json"
"$py" -m tools.aero29.history.loading --c4 "$c4" --c5 "$c5" --b19 "$b19" \
    --avl ~/.local/bin/avl --alphas 0 4 --match-cl .20 .25 \
    --models finned --cases c4 c4-sweep-only c5 \
    --output "$scratch/finned" --summary "$results/finned-matrix.json"
"$py" -m tools.aero29.history.launch_trim --c4 "$c4" --c5 "$c5" \
    --avl ~/.local/bin/avl --output "$results/launch-trim.json"
"$py" -m unittest tools.aero29.history.test_history
~~~

Rebuilding a production light bundle, even for the same source definition, depends
on WingBuilder revision, Converter files and the workbook. Always verify the
section hash before treating a rebuilt bundle as exact.