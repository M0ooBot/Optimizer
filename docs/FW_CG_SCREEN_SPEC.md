# Find a promising CG before running the full flying-wing evaluation

Proposed implementation handoff · 13 December 2026 · [Optimizer issue #24](https://github.com/M0ooBot/Optimizer/issues/24) · [reference code](https://github.com/M0ooBot/Optimizer/tree/8df8db36d5e9518bb0b888ee623b2bcad8de4622)

## Decision

Add an opt-in screen for design iteration. Ask **which installed CG should we evaluate next, if any?** A single required flight condition can disqualify a sampled position. Use that fact across the grid before spending time on powered trims and launch roll. Keep a record of the specific check that blocked each point.

Aim for **60 seconds from screen request to saved reply on B06**, with no earlier candidate results. This is a performance goal. By default, continue until the planned checks finish even if the run exceeds 60 seconds. Measure the CG work and the whole request separately. The original full-scan goal remains open. A screen cannot issue a balance recommendation, prove continuous infeasibility or release a design for flight.

In a broader development screen, retain evidence for every performance category. A failed CG check can stop deeper investigation of that station without suppressing independent checks elsewhere on the aircraft. Show the agent the initial results and let it select follow-up investigations individually or together. Never start deeper investigations solely because time is available.

For final selection, run the unchanged full evaluator on the same revision and bound inputs. It computes its own connected interval, boundaries, reported endpoints, balance station and eligibility. It accepts no proposed-station argument. Compare the same point through the diagnostic checks below. If a shared check disagrees, retain both records, use the full result and investigate the discrepancy.

## Why start here

The [B06 replay](https://github.com/M0ooBot/Optimizer/blob/4ca52f0828f96556e402e0db3fb40ca20e7377d9/docs/FW_B06_CG.md) spent 6,559.26 s in CG and 6,841.22 s in the complete call. The 17 stations generated 612 trims and 4,746 AVL calls. An instrumented replay attributed 3,672 of those calls to W5 launch roll. All 17 stations were blocked. The original record preserves the aggregate outcome but lacks the per-station margins needed to choose a shortcut.

### Direct probe on B06

One warm-day, expected-mass cruise trim with power off at **each of the 17 grid positions** was enough to expose a decisive failure at every point. Both W2 and W3 failed even at their most favourable model-band edges. The closest position to passing was still 9.67 percentage points of MAC below the W2 floor and 2.36° beyond the W3 limit at those favourable edges.

| Grid position aft of root leading edge | Static margin (% MAC) | Symmetric pitch trim | W2 / W3 |
| --- | ---: | ---: | --- |
| Forward, 238.850584 mm | −8.6683 | +11.02564° | fail / fail |
| Middle, 242.514042 mm | −10.1489 | +12.10458° | fail / fail |
| Aft, 246.177499 mm | −11.6286 | +13.18321° | fail / fail |

Each retained trial submitted one parallel batch using stock AVL 3.52, the original CPU and memory ceilings, 11 peak workers and 17 fresh solver calls. The probe recomputed the mass tracks, checked all 74 input hashes and matched the exact baseline grid coordinates. It used the production station planner, process workers, native trim and W2/W3 functions at 12 m/s, 0.814642 kg and 1.182845 kg/m³. The original warm expected stall estimate of 8.788985 m/s supplied the cruise speed guard.

| Retained trial | Setup | Solver batch | Setup + batch |
| --- | ---: | ---: | ---: |
| 1 | 0.282 s | 34.056 s | 34.338 s |
| 2 | 0.261 s | 40.227 s | 40.489 s |
| 3 | 0.258 s | 39.596 s | 39.854 s |

The probe used [revision 4ca52f0](https://github.com/M0ooBot/Optimizer/tree/4ca52f0828f96556e402e0db3fb40ca20e7377d9). A reused output filename overwrote one of four invocations. The table includes the three retained records, including the replacement run. All 17 station rows matched exactly across them. The original full-run observer independently matched the printed pitch deflection and lift coefficient at each position. It did not record the derivatives needed to compare W2 values.

The batch timer includes worker startup and shutdown. Separate setup covers reading and hashing inputs, model construction and planning. Python imports, fresh W7, MCP transport, reporting and persistence are outside these measurements. The original full scan also shares resources with other stages. Treat these results as evidence for the choice of first condition on B06. The speed and usefulness of a public screen on passing designs remain to be tested.

The roughly 282 s difference between the original call and its CG stage also matters. Some background work overlaps the scan. A new option deep inside the existing full evaluation would still make the user wait for expensive prerequisites. Start the screen from the input snapshot.

## Caller contract

Expose a separate MCP tool `screen_candidate_cg(design_folder, candidate_revision, compute=None)` with a shared Python entry point for benchmarks. Version 1 covers complete, finned, hand-launch light exports using full-geometry AVL pitch authority. Use all workbook cases. Reject unsupported configurations explicitly and direct callers to `evaluate_candidate`. Keep that tool's defaults, the existing W7 trial screen and saved evaluation schema intact.

Persist a distinct `kind="cg_screen"` record under a separate run prefix. A short reply returns the status, reason, grid counts, proposed position if available, limiting evidence, uncovered checks, timing and record path. Detailed evidence stays in the record. A screen ID must be rejected by evaluation comparison, ranking and finalist workflows.

| Screen status | Required evidence | Action for the optimizer |
| --- | --- | --- |
| `no_common_domain` | Valid installed mass tracks have no positive-width overlap inside the root chord. | Revisit battery travel or mass placement. Do no station solves. |
| `grid_blocked` | Every original grid point has a directly computed, resolved failure of at least one required check under the stated screen conditions. | Deprioritize this design. Preserve the grid spacing and the possibility of a narrower interval between samples. |
| `candidate` | At least one point passed every check in the declared screen subset. | Return the highest-ranked such point and send promising designs to full evaluation. |
| `inconclusive` | The required screen coverage is incomplete or a band straddles a limit without another decisive failure. | Retain for further work. Identify exactly what remains unknown. |

Never emit `recommended_cg`, a bounded interval, a W1–W12 verdict, P1 eligibility or a release decision from this tool. A screen failure applies to the tested model and grid. In particular, the standalone cruise probe does not establish W7 stall validity. Mark W7 as unchecked unless matching governing evidence exists. A known sub-stall speed invalidates that trim as a witness. Keep the full evaluator's unresolved-case reporting independent.

## Search procedure

### 1. Reproduce the installed grid

Share the validated input and mass setup with the evaluator. Read the bound geometry, workbook, catalog, intent, actual speeds, atmosphere, control travel and solver identity. Reject stale bindings or invalid inputs. For low, expected and high mass, require finite CG vectors and a positive constant mass along each track. Order workbook cases by battery position as in `_pitch_cases`. Require CG x to increase strictly in that order. Intersect the three longitudinal ranges with the root chord. Interpolate transverse and vertical CG piecewise on **each** mass track. Work in metres internally and report millimetres aft of the root leading edge.

Reuse the production grid generator. For width `L` in mm, use `2 × ceil(L / 1.0 mm)` equal subintervals including both endpoints, giving at most 0.5 mm spacing. Preserve full precision and stable grid indices. Invalid tracks and missing mass data are inconclusive. Never infer a point's status from its neighbours.

### 2. Run one required condition across the grid

For the first version, use warm-day, expected-mass, power-off cruise at the design's declared cruise speed. Select the warmer atmosphere by temperature as in `_Study.run`. This condition is common to the station checks, avoids powered drag iteration and can evaluate both W2 and W3 from one native trim. Do not hardcode a B06 mass, angle, speed or CG. Use the existing stock AVL trim, residual checks, validity limits and installed control geometry. Submit independent stations together through the production worker pool within its CPU and memory reservations. Assemble in grid order.

Use the production check functions. For a nominal quantity with allowable range `[a,b]` and model band `d`, its worst margin is `min(value − a, b − value) − d`. W2 uses the declared static-margin window. W3 uses the intersection of signed installed travel limits scaled by the allowed trim fraction. B06's robust pass windows are 7–12% MAC for W2 and approximately ±4.667° for W3. For resolved evidence, a negative **best** margin fails. A negative worst margin with a nonnegative best margin is open. A nonnegative worst margin passes. Keep production tolerances.

* **Blocked point.** Require a valid direct row with `evidence_resolved=true`, finite margins and `status=fail`. Save the check, case and signed margins. One such row suffices. Skip later work for this point and label it skipped.
* **Surviving point.** Require both rows to pass. Rank survivors after the batch. A resolved band overlap remains open. Missing, invalid or non-finite evidence cannot be counted as a failure.
* **Completion.** Require an outcome for every planned station, including explicit unresolved outcomes, before declaring a ranked candidate or a blocked grid. An unrun or interrupted task does not count. If there are survivors and some open points, disclose the open points and restrict the ranking to survivors. With no survivor and any point lacking a decisive failure, return `inconclusive`.

### 3. Choose what to check next

For each passing row divide its worst margin by the positive half-width of its robust pass window. Use the minimum normalized margin across tested rows as the station score. Prefer the highest score, then the smallest distance to the installed midpoint, then the lower grid index. A degenerate window provides no usable scale. Preserve the direct verdict, omit that row from scoring and use the distance tie-break when no scale is available. Expose the selected point as `proposed_station_mm` with its score, inputs and scope. This measures headroom in the tested subset only.

Ship that one-condition path first. For a later, explicitly versioned deeper screen, order additional required cases by their predicted smallest normalized margin, with cheap power-off cases first on ties. Use matching prior trims within this request to estimate where W2 or W3 approaches a limit. Interpolate each signed bound separately between solved positions on the same track and condition. Directly solve the next predicted limiting case at the leading surviving point. If it fails, advance to the next candidate. Record coverage per point and compare scores only at equal coverage.

For launch, obtain the correct day and mass W7 speed first. For powered cases, preserve the matching OFF seed, installed thrust and lifting-line drag iteration. Defer direct W5 until W2 and W3 pass at that point across the required roster. W5 requires the actual W4 command from the complete nominal roster, travel limits, both roll signs and all pitch-band settings. If those inputs are unavailable, identify the missing work and offer the full evaluator. An unfinished deeper screen cannot silently downgrade to a completed one.

Use aerodynamic derivatives for ordering only. At a fixed neutral point the familiar estimate `SM ≈ (x_np − x_cg) / MAC` suggests a promising range. Production recomputes pitch, angle of attack and derivatives at trim, includes a thrust term in powered lift slope and follows the installed vertical CG. A fitted crossing or an assumed constant neutral point cannot remove grid points. Require a separately validated conservative error bound before introducing analytical exclusions.

## Integration and timing

| Area | Implementation instruction |
| --- | --- |
| `src/planeopt/mvp_server.py` | Reuse the evaluation lock, package fingerprint, input snapshot, runtime scope and atomic publication. Return a dedicated summary. Preserve cancellation and crash behavior. |
| `mvp_evaluate.py` and `mvp_fw_study.py` | Extract shared input, mass, atmosphere, travel and model preparation. Share the geometry and case planning in `recommend_cg` and `_station_plan`. Keep full-study prerequisite checks in the verification path. |
| `mvp_fw_cg.py` | Extract a single pure grid helper for both paths. Keep `cg_interval` responsible for connectedness, 0.05 mm boundary tolerance, inward rounding to 0.1 mm and verification of the three reported points. |
| `mvp_fw_flight.py`, `mvp_fw_checks.py` | Reuse `AVLTrimModel.trim`, `static_margin_check` and `pitch_trim_check`. Separate the cruise trim calculation from the full study's stall precondition. Never fabricate a stall speed or change the guard in `_station_case`. |
| New screen module and benchmark driver | Keep ranking, coverage and stop decisions isolated. The driver should exercise the public tool and preserve each run's input, settings, stage timings and direct evidence. |

Start a monotonic timer at request entry. Include queue time, validation, snapshot, worker startup, solver calls, retries, shutdown, saving and reply. Test uncontended. Save pre-publication stages including queue time, include elapsed time through publication in the reply and measure the complete round trip at the benchmark client.

Crossing 60 seconds may trigger a progress update. It must leave the queue, validity checks, result status and planned coverage unchanged. Report elapsed time and the largest measured costs on a miss. Keep ordinary solver hang detection, user cancellation and worker cleanup active.

If the caller explicitly requests a separate hard time limit, reserve time for cleanup and publication. Propagate the remaining budget through the batch wait in `mvp_runtime.py` and the session and fresh-process retry paths in `mvp_fw_avl.py`. Stop dispatching new checks in time to reap workers. Return completed evidence, identify interrupted and unstarted checks and leave continuation to the agent. Mark an incomplete screen `inconclusive`. User cancellation, a crashed worker or a hung solver must not publish a run. An incomplete result never counts as meeting the timing goal.

Save the versioned policy, source and solver digests, input hashes, atmosphere, speeds, all mass tracks, unrounded grid, tested subset, expected and completed point counts, individual CG vectors, nominal values, model bands, signed margins, reason codes and omissions. Record stage wall times, peak workers and memory reservations, AVL and lifting-line calls and cache hits. Reuse only identical states within the request, including full geometry, reference XYZ, atmosphere, speed, mass, forces, controls, solver identity and settings. Never reuse a decision across changed limits or promote a screen cache entry to verification.

## Acceptance checklist

1. **B06 rejection.** Use the [pinned export](https://github.com/M0ooBot/Optimizer/tree/c7c3b0230b6b21e902b2f5cf82d6e5cb559fa9f1/designs/fw1-b), matching catalog and stock AVL 3.52. For comparison with the historical baseline use automatic pitch cross-check policy, an 18-CPU ceiling, 16 effective CPUs and one solver thread per child. These settings describe the reference host only. Run three independent cold requests. Require all 17 grid locations, direct W2 and W3 failures at each, no powered trim or roll and no unresolved points. Expect 17 native AVL calls. Investigate and disclose any retries. Publish every time, including misses. A complete correct result over 60 seconds remains valid. Count it as a timing miss and explain the measured cost.
2. **Positive controls.** Use the [compact and aerodynamic-end fixtures](https://github.com/M0ooBot/Optimizer/blob/8df8db36d5e9518bb0b888ee623b2bcad8de4622/docs/FW_RUNTIME_FIXTURES.md#compact-flight-and-cg-workload) with their historical catalog. These manifests default to full export, so test them through the shared numerical core. Also deliver a supported light export with a known passing station for the public screen. Preserve all grid points that pass the full scan. A proposed point may still fail deeper checks. Record how often the top choice survives full verification and report timings separately. If a reference bundle is missing, report that gap before making broader claims.
3. **Parity.** Build a diagnostic reference by calling production `station_checks` at every original grid point with full setup. An ordinary scan can stop before all rows are recorded. Match by full CG vector, mass, day, phase, speed and power, preserving workbook aliases for identical physics as in `_station_plan`. Require identical statuses and validity, then compare numeric fields at absolute tolerance `1e-12` and relative tolerance `1e-8` on the same binary. Treat a missing reference row as unverified. Separately run the existing full-record audit against baseline, including W1–W12, P1, W4 command, W5, W10, coverage, CG limits or open reason and release status. No full-verification regression is acceptable.
4. **Edge cases.** Cover partial or unordered mass tracks, variable Y/Z and interpolation knots, empty overlap, narrow or disconnected passing sets, asymmetric travel, exact band edges, a resolved overlap, invalid trim, missing pitch authority, one unresolved point, a known sub-stall condition and a different failing case per point. Test deterministic ordering on one and several workers, skipped-case reporting, cancellation, worker cleanup, changed inputs and comparison refusal. With a simulated clock, cross 60 seconds mid-batch and require the same evidence as an uninterrupted run. Separately exercise an explicit hard limit and verify that no new work starts after the cutoff.
5. **Handoff.** Return the new tool, reproducible benchmark commands and records, a per-station comparison, default-suite results and a table of outcomes by design. Count falsely discarded full-pass stations, unresolved points and extra candidates sent to verification separately. Require zero falsely discarded full-pass stations on the validation suite. Keep issue #24 open until the original verification performance requirement is met or its owner changes the requirement.

Start with the grid and evidence tests in `tests/test_mvp_fw_cg.py`, then the screen orchestration, MCP lifecycle and benchmark tests. Defer the deeper screen and any analytical exclusion work until the one-condition version has positive controls and honest end-to-end timings.
