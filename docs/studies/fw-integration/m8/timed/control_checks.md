# B19 constrained control numerical review

The single cold two-worker D/R pair reproduces the nominal B19 numerical comparison without new aircraft-level authority. Both exact saved indexes independently close 77 aerodynamic load observations, and all 147 paired mission roles agree with the four nominal B19 comparisons. The registered exact-sign gate remains unsatisfied. This CPU-only control supplies no warm pair and no timing eligibility. [Sealed constrained evidence](https://github.com/M0ooBot/Optimizer/tree/573eafe59e53dbf5791d25041a4daf32829bdb72/docs/studies/fw-integration/m9/timing/constrained) [Nominal numerical review](signs.md)

| Item | Verified control evidence |
| --- | --- |
| Support | Each arm retains 130 direct, 16 excluded and five unresolved entries across all 151 planned cases. |
| Numerical comparisons | The 821 M7-bounded magnitudes are within their ceilings. Another 1,095 finite quantities have no paired M7 ceiling. All are matched by case and field to the original saved values on each side. |
| Exact signs | Sixteen pitch residuals cross zero and each appears again as total body moment Y about the installed CG. The original 32 field records match their saved result digest, dense case address, units and distinct JSON pointers. No signed-zero encoding changes. |
| Other residuals | Eighteen normal residuals and 29 axial residuals cross zero in quantities without a paired ceiling. The axial cases are level and steady trim. No held-path surplus changes sign. Per-arm modeled closure limits still apply. |
| W2 and cruise stability | All 33 W2 rows retain the nominal and wider minima. Nominal W2 remains marginal, and the grid remains inconclusive. All 24 W6 and 24 W12 cruise rows fail, with the common warm-high aft OFF governor. Each arm replays 192 W12 perturbations. Maximum root mismatch is 3.38 × 10⁻¹⁴ s⁻¹. |
| Pitch and signed roll | W3 remains unresolved, with design-expected fast OFF governing. W4 stays unresolved with a diagnostic cap of 10.2747°. All 48 signed settings retain direct probes, twelve lack parent authority, and W5 stays unresolved. Both speed/sign and speed/sign/edge governors match the nominal observations. |
| Diagnostics | Neutral bare VSM remains four-of-nine supported with unresolved local and wing responses. Flow5 retains the same selected warm expected aft LEVEL cruise and initial STEADY climb cases, pitch discrepancy flags and absence of axial crossing. Saved warning identities, sources and reasons agree between control arms. |

Across all four nominal comparisons the complete paired metric records, requirement rows and signed-governor records match exactly. The Flow5 readbacks differ in eight eligible local state IDs and four selected references to those states. Each ID binds the correct parent observation within its own saved run. The two control attempts reuse the same public labels as nominal cold attempts, so the replay requires the control run identity and its own observation hashes and case-object addresses. Per arm, 146 dense case digests, 125 observation hash pairs and 127 public case digests differ from the nominal attempts. Those changes are visible provenance differences. The verified numerical fields, axes, references and support agree.

The replay uses the two authenticated result indexes and the public timed numeric projection. It reconstructs loads, installation moments, static margin, the declared lateral model and signed travel from retained evidence. Original native artifacts remain referenced by their addresses. There is no new reading of native files or a fresh solver, profile or plot execution. The control does not waive the sign gate or expand the nominal or blind evidence.

Run under the assigned CPU and priority controls and supply the authorized bundle location out of band.

~~~sh
taskset -c 20 nice -n 19 env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  python3 -B docs/studies/fw-integration/m8/timed/control.py "$BUNDLE_DIR"
taskset -c 20 nice -n 19 env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  python3 -B docs/studies/fw-integration/m8/timed/test_control_checks.py
~~~

Fault controls cover changed physical observations under identical attempt labels, detached diagnostic state IDs, changed diagnostic forces, substituted nominal sign sources, misleading near-tie governors, omitted moment evidence and improper timing eligibility. The unit controls use pinned public Git inputs and in-memory changes.
