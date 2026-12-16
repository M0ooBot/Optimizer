# Public stock-direct evaluation

**Both public screens accounted for every planned row.** The B19 stability checks failed and CG remained inconclusive. The corrected B06 build preserved two signed roll failures that could be established from travel limits alone. Neither screen met the complete-CG or final-delivery time target. A completed request can contain unresolved physics.

| Client evidence | B19 original | B06 corrected |
| --- | ---: | ---: |
| Core cases plus geometry and diagnostics | 147 + 4 | 155 + 4 |
| Direct / excluded / unresolved | 130 / 16 / 5 | 136 / 18 / 5 |
| Wire events | 854 | 782 |
| Processes started and reaped | 279 | 236 |
| Native operating points returned | 287 | 236 |
| Complete CG, target 90 s | 1,706.668 s | 688.690 s |
| Final receipt, target 300 s | 1,843.869 s | 754.957 s |
| Successful rows with a null reason | 130 | 0 |

The [trace checks](trace.md) bind the two public requests to their own previews, case declarations and receipts. B19 used 275 AVL and four flow5 processes. Those four processes returned 12 points. The in-process VSM calls count separately. B06 had no qualified flow5 translation. These runs have different geometry, input grids and installed revisions. Their elapsed times cannot establish a speedup. The [earlier B06 cutoff](../cutoff/README.md) is separate.

## What changes the engineering decision

- **B19 stability.** The [independent margin replay](decisions.md) finds the warm high-mass aft power-off cruise case governing W6 and W12. Both fail. Inspect low-mass cases as well as the nominal summary for W2 and W3. The limiting IDs change when the scope broadens. The supported margins remain marginal, and the missing powered evidence keeps the nominal W3 assessment unresolved. No continuous feasible CG interval follows.
- **B06 travel.** The two high-pitch 8 m/s power-off probes require 20.2851° before differential roll. The installed limits allow 20°. Independent signed travel intervals have negative width. Preserve both failures, with zero AVL work for those commands. A feasible command still requires its evidence.
- **Evidence limits.** [Reproducing M7's historical comparison](reproduction.md) established agreement with the published file. Quantities without bounds remain unassessed. Both high B19 flow5 pitch warnings remain visible. Leave W9 open for relief of the motor and swept disc and the 15 mm post-cut check in CAD. This work does not validate physical flight performance.

## Scope of the evaluator

The [raw audit](raw.md) matched 13 returned AVL points to both the scheduler and the client. It checked the two flow5 comparisons, nine VSM angles, six pinned reader observations and a grid alias. This is sampled evidence. A fresh replay of the corrected reader and Plane UI, all plot-to-array bindings and the full B06 edit comparison remain outside this result. The later M7 reader revision `40d6558a` changes the presentation of warnings and flow5 links. Retain the original captures for this comparison.

### Stage 3 decision

**EVALUATOR READY for candidate compatibility checks.** The registered independent controls and subsequent public replay adapters rejected deliberately corrupted evidence. This satisfies the [public fault-test handoff](../../../../FW_SOLVER_PARALLEL_PLAN.md#order-and-handoffs). The [original 172 tests](../README.md), 19 client trace tests, 26 decision tests and 15 raw tests passed together on Windows Python 3.13.14. Run the following in a shell that expands the file list, with NumPy available and the pinned public history accessible.

~~~sh
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  python -B -m pytest --noconftest -p no:cacheprovider -q tests/test_fw_m8_*.py docs/studies/fw-integration/m8/direct
~~~

The [trace](trace.md), [decision](decisions.md) and [raw](raw.md) reports include the commands for the corresponding positive replays. The raw replay requires `--dynamics` to include W12. Do not use the original direct build's null success fields as a valid strict-schema fixture.

These read-only adapters check pinned, public development evidence. They are separate from the code bound by [SPLIT](../SPLIT.md). Negative controls include shared wrong governors, missing required evidence, altered signs, mismatched identities and contradictory process counts. See the [registration and public controls](../README.md) for the protocol and methods.

Before scoring, check the exact candidate fingerprint, experiment IDs, observation vocabulary, independent sources, omitted and estimated evidence, method-specific work counts and D/R/F applicability. Recheck any scope change against the commitment. Neither public direct trace contained a successful retry. No reduction, alternate native binary, scheduling change or blind recommendation receives credit from these public direct runs. M7 retains responsibility for the public edit workflow, method acceptance and FREEZE.
