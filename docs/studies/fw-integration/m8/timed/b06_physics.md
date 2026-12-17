# B06 exact saved-body physics replay

All four exact-candidate pairs reproduce 17 nonzero pitch residual sign crossings, each represented again as total body Y moment about the installed CG. The registered exact-sign gate remains unsatisfied. The audit joins both representations to the original result and dense case hashes, checks the field pointers and units, and emits all 17 distinct pairs of values and absolute differences. The crossing magnitudes span 3.51010 × 10⁻⁶ to 1.86220 × 10⁻⁴ N·m. [Sealed M9 B06 evidence](https://github.com/M0ooBot/Optimizer/tree/dd628e3fe6d484cd355da383cf98261c363f0d97/docs/studies/fw-integration/m9/timing/b06) [Registered policy](../decision-policy.md)

| Per cold or warm D/R pair | Verified result |
| --- | ---: |
| Matched mission roles | 155 |
| Reconstructed aerodynamic observations | 83 D, 81 R |
| M7 magnitude comparisons within a ceiling | 803 |
| Finite rows without an M7 ceiling | 1,165 |
| Missing comparisons | 94 across 62 roles |

Of the 94 missing comparisons, 54 have no value in either arm, 34 have no R value and six have no D value. Missing quantities include 46 required roll commands, 14 spiral time-to-double values and six parent lift values. Six terminal R estimates lack equivalent direct support. The design-high and warm-high LEVEL gaps explain 16 and 12 missing fields respectively. These quantities stay in the denominator.

## High-mass initial LEVEL launch at 8 m/s

Both days have an unresolved OFF ancestor with a reported attached-flow angle or combined command bound failure. For both LEVEL cases R records one installed power lookup, no local prediction iteration and no native verification. Its initialization gap identifies the unavailable supported aerodynamic seed. R has no comparable pitch, load or W3 margin in either case.

On the design day D obtains a supported aerodynamic state on its third native check. Incidence is 7.42256°, symmetric pitch is +19.77053°, and applied thrust is 0.8 N. Normal and pitch residuals are +2.00133 × 10⁻⁵ N and −7.35460 × 10⁻⁶ N·m, within 0.003 N and 0.0003 N·m. Four of 284 strips lack profile support, leaving 98.0515% of modeled area covered. The drag gap prevents a qualified axial equilibrium or level power result.

At +19.77053° pitch the ±20° mechanical stops have 0.22947° nominal reserve and −1.77053° at the unfavorable edge of the ±2° pitch band. The separately declared W3 allowance is ±6.66667°. Nominal, worst and best W3 margins are −13.10386°, −15.10386° and −11.10386°, respectively. D therefore preserves a conditional modeled W3 failure despite its unresolved powered case.

On the warm day D instead retains a single unresolved trial at 10° incidence, 5° pitch and 0.8 N thrust. The normal and pitch residuals are −1.66402 N and +0.153860 N·m, outside both closure limits. The saved result attributes the failure to attached-flow angle or combined command bounds. It preserves no profile-drag qualification, no usable pitch margin and an unresolved W3. The warm-day trial cannot supply the conditional pitch evidence retained on the design day.

## Additional numerical findings

All bounded magnitudes stay within their ceilings. Maximum paired changes are 0.00117035 N lift, 0.01303° symmetric command, 0.000186220 N·m body moment and 0.230866 W demand. The largest relative power difference is 1.63711% at a different case. There are no signed-zero encoding changes. Nineteen normal and 18 axial residuals cross zero in quantities without paired ceilings. The axial cases are 14 level trims and four steady climbs with maximum per-arm magnitude 0.00944153 N. No held-path surplus crosses zero.

All runs reproduce 41 W2 rows, including 17 CG stations, and 24 W6 and W12 cruise rows with 192 perturbations. W2 still fails with design-expected aft LEVEL governing the nominal cruise summary and design-low aft LEVEL governing the wider numerical scope. W6 fails with warm-high aft LEVEL and W12 fails with warm-high aft OFF governing. The largest reconstructed stability-root mismatch is 4.98 × 10⁻¹⁴ s⁻¹.

The authenticated result indexes retain numerical fields, compact profile and stability records, and native object locators. The replay independently assembles loads, trim and stability from those inputs and checks the paired published arithmetic. Native AVL, scheduler and dense-object bytes are outside the index-only handoff. This evidence leaves physical stall, release and blind qualification open.

~~~sh
taskset -c 20 nice -n 19 env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  python3 -B docs/studies/fw-integration/m8/timed/b06_saved.py "$BUNDLE_DIR"
taskset -c 20 nice -n 19 env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  python3 -B docs/studies/fw-integration/m8/timed/test_b06_physics.py
~~~
