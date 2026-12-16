# B19 exact saved-body physics replay

All eight authenticated saved result bodies reproduce their compact timed load records and the applicable W2, W6 and W12 calculations. Each arm has 77 aerodynamic observations, 33 W2 observations and 24 W6 and W12 cruise observations. The eight runs include 192 W12 sensitivity samples per run, one positive and one negative perturbation for each of four derivatives on each cruise case. The greatest complex-root mismatch across all nominal and perturbed samples is 3.38 × 10⁻¹⁴ s⁻¹. [Compact timed comparison](signs.md) [Sealed M9 timed evidence](https://github.com/M0ooBot/Optimizer/tree/8c98b81376702ca272269e0f08c739b7de87f012/docs/studies/fw-integration/m9/timing/b19)

| Check | Recomputed result across four exact-candidate pairs |
| --- | --- |
| W2 nominal cruise | Marginal. The eight expected-mass cruise cases retain the design-expected aft LEVEL governor. The replay computes static margin from signed lift and pitch slopes, checks it against neutral-point position and installed CG, and evaluates both edges of the declared band. |
| W2 all applicable numerical rows | The wider minimum stays at design-low aft LEVEL. Its worst margin is −0.03247283 MAC in D and −0.03247301 MAC in R. All nine grid rows are checked, and the grid remains inconclusive with no recommended station. The nearest band-limited row is warm-high forward OFF. |
| W6 directional stability | All 24 fail per run. Warm-high aft OFF remains the governor. Nominal yaw slope is 0.022334 rad⁻¹ with a worst-band margin of −0.0232495 rad⁻¹. The replay independently applies the yaw minimum and the strict negative roll-slope criterion under the declared band. |
| W12 lateral stability | All 24 fail per run. Warm-high aft OFF remains the governor, with nominal Dutch roll damping 0.01811939 and worst-band margin −0.10045886. The replay also evaluates the roll eigenvalue and spiral time-to-double before selecting the controlling metric. |
| Signed body loads | The replay reconstructs body force and moment from retained AVL coefficients and local dynamic pressure, then applies thrust at the original installation station about the installed CG. The saved pitch residual equals moment Y. Corresponding timed public original values agree exactly. Supported cases meet per-arm normal, pitch and applicable level/steady axial thresholds. |

The lateral calculation builds a four-state held-pitch model from the retained stability-axis derivatives and independently rebound atmosphere, inertia and reference dimensions. The stock records have zero apparent-mass and apparent-inertia corrections. A standard-library complex solver independently recovers the roots for the nominal model and the one-at-a-time ±25% changes in Cnβ, Clβ, Clp and Cnr. The complete contributing case set, exact governing terms and nearest normalized band boundaries are checked or emitted. This replays the declared small-disturbance model with the retained coefficients.

The authorized handoff contains eight result indexes. It supplies object addresses and hashes for the original native artifacts. These checks join the index's compact values, loads, axes, moments and observation hashes to the sealed timed detail records. They do not open native AVL files, scheduler files, full dense observations, strip arrays or plot data. The exact values confirm the 16 previously identified real pitch sign crossings in each D/R pair. The registered exact-sign gate remains unsatisfied even though the physical closures hold and the modeled verdicts stay the same. W7, aircraft release and final CAD clearance remain open.

The common saved-result audit loads the authorized bundle in place. Supply its location through the existing bundle argument and run under the assigned CPU, priority and thread limits. The unit controls use only checked-in public Git objects and disposable in-memory changes.

~~~sh
taskset -c 20 nice -n 19 env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  python3 -B docs/studies/fw-integration/m8/timed/saved.py "$BUNDLE_DIR"
taskset -c 20 nice -n 19 env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  python3 -B docs/studies/fw-integration/m8/timed/test_saved_physics.py
~~~

Fault tests reject changed neutral points, unguarded CG recommendations, inverted yaw derivatives, detached W12 derivatives, stale perturbation roots, missing sensitivity edges, incorrect governor evidence links, contradictory duplicate pitch values and changed signed fields attributed to the original observations. No native solver runs.
