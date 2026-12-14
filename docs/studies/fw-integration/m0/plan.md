# M0 dry-run planner

The experimental planner consumes a frozen mission and emits the requested cases, conditional diagnostics, explicit gaps, dependency graph and simultaneous work ceilings. It imports no numerical solver. The [B19 mission](plan-b19.json) binds the archived uncut geometry, installed battery placements and six atmosphere/mass contexts. The [fixture inventory](fixtures.md) describes the reference and challenge controls and the evidence available for each label. The [protocol](plan-protocol.json) records the proposed numerical caps, resource estimates and comparison tolerances. These are experimental work allowances.

## Replay

From the repository root with Python 3.11 or later:

```sh
export PYTHONPATH=src:.
python -m tools.fw_successor_plan --output /tmp/fw-m0-plan.json
gzip -dc docs/studies/fw-integration/m0/plan-ledger.json.gz | cmp /tmp/fw-m0-plan.json -
python -m tools.fw_successor_plan --variant changed-speed
python -m tools.fw_successor_plan --variant no-launch
python -m tools.fw_successor_plan --variant missing-speed
python -m tools.fw_successor_plan --workers 1
python -m pytest -q tests/test_fw_successor_plan.py
taskset -c 0-7 python -m tools.fw_successor_plan_benchmark /tmp/fw-m0-plan-measurements.json
```

For a Windows-created linked worktree queried from WSL, pass `--source-revision` with the full hash returned by Windows `git rev-parse HEAD`. The planner CLI also accepts an explicit `--mission` JSON, `--protocol` JSON and `--memory-mib`. The checked-in study's `plan-b19.json` uses placement IDs with battery X, CG XYZ and mass. Null phases are inapplicable. An empty launch list omits airborne launch work. For a required point with no usable speed or source, retain gap rows and continue independent work.

Regenerate the frozen mission from the externally verified archive in the pinned Study 2 Python environment. Run from that checkout with `PYTHONPATH=src`.

```sh
python "$PLANNER_ROOT/tools/fw_successor_plan_fixture.py" \
  "$UNPACKED_B19" docs/studies/fw3-issue-28/baseline/manifest.json \
  /tmp/plan-b19.json
cmp /tmp/plan-b19.json "$PLANNER_ROOT/docs/studies/fw-integration/m0/plan-b19.json"
```

The frozen archive records the expected-mass CG XYZ vectors. The other mass vectors follow the original installed-interval interpolation between exact workbook placement tracks at the same grid CG X. Battery X follows the same interpolation using the frozen workbook stops. The forward workbook placement and the first grid station coincide. One power-off solve serves the named cases. The aft workbook placement (310.560 mm CG X) and the aft grid endpoint (309.945 mm CG X) require separate direct cases. B19 uses the archived 20 °C state and the declared 0 °C state at the same pressure. The workbook also records the motor at 394.7 mm, thrust point and disc center at 427 mm and the anticipated cutout. W9 remains open until the real installation is checked after cutting.

## Work ledger

The [B19 ledger](plan-ledger.json.gz) is the compressed canonical CLI output. Its gzip SHA-256 is `902ad1be601f7a3d95ce9eb139ce0015dbc5f4239ae3e06cbe96490904ac2194`. The archived output and replay should compare byte for byte. Aliases retain each named purpose and point to its producer. Secondary contexts compare placements again because the warm-expected forward alias can diverge when mass changes. Common travel includes direct CG refinements and treats an ineligible refinement as a settled outcome without dispatch.

Mandatory work counts minimum reservations for unconditionally scheduled rows. Nominal work adds eligible conditional work, such as initial roll checks and flow5 comparisons. A condition can produce an explicit numerical gap at execution. The maximum includes all bounded branch expansions simultaneously, independent of concurrency. A requested case, scheduled task, native invocation, native operating point and retry are distinct. A batch of five flow5 angles counts as one native invocation and five operating points. Its separate direct match adds one to each. Recoveries are fresh AVL invocations of a failed state and add to invocations, operating points and retries.

| Mission | Required rows and shared purposes | Nominal tasks | Nominal native invocations / points | Maximum tasks | Maximum native invocations / points |
|---|---:|---:|---:|---:|---:|
| B19 | 188 | 182 | 40 / 48 | 201 | 163 / 171 |
| Single changed launch at 9 m/s | 154 | 148 | 30 / 38 | 161 | 115 / 123 |
| No airborne launch | 119 | 113 | 18 / 22 | 120 | 65 / 69 |
| Missing required initial launch speed | 174 | 148 | 30 / 38 | 161 | 115 / 123 |

The B19 maximum includes three direct AVL points per power-off task, nine distinct grid direct checks, one verification and two corrections per powered condition, 486 local powered iterations, 24 roll commands including one possible reselection per launch speed, 48 roll corrections, 13 VSM samples, two flow5 selections and eight fresh AVL recoveries. Primary reservations include 12 initial direct roll commands, nine VSM angles and one flow5 bracket/match per eligible phase. Five secondary day/mass contexts reserve local compatibility and margin work at applicable conditions. A secondary context without compatible support records an explicit gap. Its much larger direct verification roster is outside this experiment. Native adapters still need to implement and enforce these caps and report hidden internal solver work.

The planner uses the memory estimates for admission. Each job must fit alone. A reported request concurrency bound uses the sum of the largest per-task allowances up to the worker count, capped by the declared memory budget. This is an upper bound on reservation, before accounting for readiness. It is not a measured resident-memory estimate.

### Difference from archived work

| Work | Archived evidence | M0 reservation |
|---|---|---|
| Study 2 runtime | 25 tasks, 14 ordinary AVL sessions and five lifting-line calls; historical 24-call ceiling includes up to five AVL recoveries | Fixed mission declarations and no successor lifting-line work. The old 24-call ceiling has no role in the new request. |
| Launch | Thirty direct AVL states across the eight primary launch cases. The original 8 m/s held-path drag misses one strip. | Eight purpose-labeled cases at 8 and 10 m/s. Preserve held-path full-thrust axial excess and the independent steady response, with the original profile window. The widened +9° sensitivity stays external. |
| Cruise CG | Nine unresolved B19 stations under the earlier scope. | Reserve all nine estimates, direct endpoints and bounded direct checks for every distinct decision-critical grid station if necessary. Preserve the separate aft workbook placement. |
| Controls | Forty-eight launch roll settings used 136 native calls. | Keep the full signed estimate matrix, common travel and 12 initial direct probes. Later tighter travel can trigger a bounded reselection. Keep W5 open. |
| Profile drag and flow5 | NeuralFoil covered 190 cruise strips. The flow5 trial timed approximate brackets/matches without the later native mesh replay. | Require supported profile coverage and two eligible flow5 tasks. Reserve same-worker evidence and wake closure without a replay. |
| Low speed | W7 estimation constrained the old workload. | Independent rising-angle bare-wing diagnostic at the declared speed. Frozen or changed legacy stall estimates never change the case graph. |

Study 2 reported 39.25–41.60 s to first aerodynamic evidence and a 209.01 s warm median for its progressive workload. Those results provide historical context. The dry run produced no aerodynamic values or verdicts.

## Planner measurement

The [raw record](plan-measurements.json) binds the local implementation by source hashes and captures one fresh process per arm, three alternating warm pairs, affinity, CPU, RSS and stage times. Both arms emitted the same ledger hash. Baseline warm client requests took 5.89–6.03 ms (median 5.96 ms). Stage and Python allocation capture took 31.61–35.30 ms (median 32.95 ms). Cold requests took 7.43 ms and 38.27 ms. Separate process startup took 109.44 ms and 109.59 ms. Cold worker high-water RSS was 22,384 KiB baseline and 23,208 KiB instrumented. RSS high-water measurements accumulate on a warm worker. Source hashes reflect the measured checkout's line endings.

The [first timing record](plan-measurements-first.json) measured the original planner before review. Its warm medians were 5.06 ms and 30.60 ms. Both arms were repeated against the v2 protocol after restoring all logical purposes in secondary contexts and including optional direct CG refinements in the common-travel dependency ledger. Both trials are planner-only measurements.

The [review timing record](plan-measurements-review.json) repeats the same protocol after allowing an existing mandatory cruise trim to cover a coincident interior CG refinement. Both arms reproduced the frozen B19 ledger SHA-256 `6bdb34f8b22de492295fba0221d089ebd8dbac2ff6e8408317f466ff83c52ba0`. The variant where the aft workbook placement coincides with grid station 4 now schedules three mandatory and six conditional grid checks. Baseline warm requests took 5.91�6.87 ms (median 6.11 ms) and instrumented requests took 45.66�52.49 ms (median 47.75 ms).

| M0 item | Completed | Follow-up |
|---|---|---|
| Fixture and protocol freeze | Exact B19 primary and secondary tracks, external archive verification and named controls | Numerical comparators require the archived support rules and withheld cases. |
| Mission and finite work | Executable CLI with four mission replays, resource validation and 15 planner tests | Native adapters need bounded operation reporting and entry-point enforcement. |
| Isolated timing | Matched planner-only cold and warm replays and overhead | M1 measures actual AVL latency, evidence capture and publication in the full request path. |
