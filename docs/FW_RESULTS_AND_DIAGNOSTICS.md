# Flying-wing results and diagnostics

Stage 9 of the [solver architecture](FW_SOLVER_ARCHITECTURE.md) · Design specification · 14 December 2026

**Plane UI is the interactive report.** Open a run, see the claims that need attention, inspect the curves and select a point to see its source. A design agent can follow the same path without launching Plane UI or another solver. The optimizer owns the numerical evidence and warning rules. Both clients read the same versioned records.

This is a planned interface. It adds no work to the active benchmark study. Keep existing saved runs, comparison pages and public calls readable. Do not require a second dashboard or a new HTML export for each evaluation.

## The B19 problem

The [development summary](../src/planeopt/mvp_screen_history.py) filters out detailed arrays. The [existing get_evaluation tool](../src/planeopt/mvp_server.py) can return a saved development record, but the agent has to know what to look for. The [full evaluator](../src/planeopt/mvp_evaluate.py) also saves section coefficients for a comparison plot. Those coefficients alone do not describe the lift carried by a region of the wing.

Two different B19 records illustrate what the new interface must reveal.

| Record | What a reviewer should see immediately |
|---|---|
| [Original development screen in the frozen archive](https://github.com/M0ooBot/Optimizer/blob/7ee65fea58c91c74c5b9592afe211769bf32a6ea/docs/studies/fw3-issue-28/baseline/b19-frozen.tar.gz) | W7 returned 9.054 m/s from a fit using aircraft CL −0.0381 and 0.1111. The reported limit needs CL 0.7269. Flag the extrapolation and show the competing outer peak near 304 mm at 97.1% modeled utilization alongside the inner peak at 84.4 mm. |
| [Separate matched-condition replay](https://github.com/M0ooBot/Optimizer/blob/7ee65fea58c91c74c5b9592afe211769bf32a6ea/docs/studies/fw3-issue-28/baseline/README.md) | At 4° and 9.649 m/s with neutral elevons, bare LL16 places 23.86% of total lift within ±150 mm. Bare AVL places 52.80% there. Show the 28.94 percentage point difference, the raw curves and each total. This comparison alone cannot identify which model is physically correct. |

The original screen did not save the paired replay. Show only the first warning from that screen alone. Offer the second comparison when both compatible datasets are available and explicitly identify any other source run. In both clients, distinguish the source record's status from the derivation of each quantity. A direct solver call can supply samples for an extrapolated estimate.

After [lifting-line retirement](FW_SOLVER_ARCHITECTURE.md#decision-1c--retire-lifting-line-entirely), label all such series and derived W7 values as historical in Plane UI and agent responses. Never offer a lifting-line rerun or substitute archived values for missing results. A new run links each unresolved check to its missing speed, drag or independent comparison evidence.

## 1. Capture once and publish with the run

Save a compact index in or alongside `result.json`. Store large numerical arrays in separately readable, compressed artifacts. Keep the index, data and provenance together when copying or importing a run. Preserve existing fields and public identifiers. A new reader must also be able to index legacy evidence in memory without rewriting it.

| Record | Required information |
|---|---|
| Run | Schema version, design and revision, run ID and type, input and geometry hashes, build and solver identities, parent and comparison links, completeness, timing and warnings |
| Case | Stable case ID, geometry and mesh, surface, atmosphere, mass, CG, test airspeed and its source and rationale, angle and reference axis, power, controls, trim basis, target and achieved lift, initialization and continuation history where relevant |
| Series or table | Evidence ID, case and task IDs, quantity, units, coordinate and normalization conventions, sample count, support flags, method, uncertainty, data location within the run, format and integrity hash |
| Observation | Value or explicit gap, assessment and signed margin where applicable, source samples and weights for a fit or interpolation, support range, residuals, warnings and supersession |
| Attempt | Solver version and settings, prerequisites, convergence, numerical validity, model coverage, retry or fallback reason, elapsed time and references to retained outputs |

Capture the engineering inputs and outputs of every attempted operating point, including failures and direct verification. Preserve native strip boundaries, surface IDs, force components, circulation, relevant reference dimensions, section data and control geometry wherever the solver exposes them. Save useful raw solver outputs before transient files disappear. Index what was retained. Do not persist private machine paths, unrelated logs, internal matrix workspaces or every iteration buffer by default.

Write the output of each actual attempt once. Link all consumers of a shared solve to that attempt using Stage 7's reuse rules. Keep retries distinct. Stream through bounded buffers into independently readable chunks with integrity hashes. Index by case, series and row range so a single page from a new run never requires decompressing the whole run.

For each expected quantity, distinguish available, partial, unsupported, unrequested, failed and unavailable in a legacy record. Name the reason and missing inputs. A valid zero stays zero. If collection requires a new operating point or expensive diagnostic solve, leave a gap and offer an explicit investigation. If detailed extraction itself is costly, measure it before making it routine.

Follow [Stage 7 publication and cancellation rules](FW_SOLVER_ARCHITECTURE.md#7-schedule-work-and-publish-progress). Live observations are provisional. Publish a consistent index and files atomically after cleanup and binding checks. A clean stop-and-save, when implemented, labels retained cases and omissions. Ordinary cancellation or failure to write required evidence publishes nothing. Report storage failures to the caller. Keep earlier records immutable. A missing or corrupt artifact after publication disables the affected view and dependent conclusions, and leaves unrelated evidence accessible.

## 2. What the agent receives

Every development, investigation and full evaluation response includes the run reference, category summary, coverage, important margins, unresolved issues and a compact evidence catalog. Put warnings that could change a decision first. Include the affected criteria, numerical trigger, case ID, plot and data IDs, and the next useful read. Provide counts and a continuation token for additional warnings. Never hide a critical warning because the curve is large.

For example, the archived screen alone could return this **illustrative** warning.

```json
{
  "criterion": "W7",
  "case_id": "warm/expected",
  "warning": "outside_fit_range",
  "sample_alpha_deg": [0, 4],
  "sample_speed_ms": 9.649435,
  "aircraft_cl_samples": [-0.03814, 0.11107],
  "aircraft_cl_required": 0.72694,
  "reported_speed_ms": 9.054,
  "interpretation": "The section-limit estimate extends beyond both directly sampled lift coefficients.",
  "inspect": ["stall.fit_inputs", "stall.section_utilization"]
}
```

### Cruise stability summary

Show W6 (directional stability and dihedral effect) and W12 (lateral dynamics) in the saved mission summary, compact agent response and Plane UI overview. For each requirement give the applicable cruise count, passes, marginal cases, failures and unresolved cases. Identify conditional evidence separately. Include the governing case ID, mass, day, placement, power state, limiting quantity, units, limit, signed margin and uncertainty band where available. Link to the underlying derivatives, inertia, modes and case rows. Preserve known failures when other cases lack support. Missing prerequisites cannot yield a pass.

**Frozen M3 regression.** Recompute the summary from the [12-panel case rows](https://github.com/M0ooBot/Optimizer/blob/ff8a8a5ff3849fbbca2e9c11f4ec24dd981317bf/docs/studies/fw-integration/m3/expanded/expanded-cold-cases.csv) and [saved result](https://github.com/M0ooBot/Optimizer/blob/ff8a8a5ff3849fbbca2e9c11f4ec24dd981317bf/docs/studies/fw-integration/m3/expanded/requests/expanded-cold/result.json.gz). The original [mission summary](https://github.com/M0ooBot/Optimizer/blob/ff8a8a5ff3849fbbca2e9c11f4ec24dd981317bf/docs/studies/fw-integration/m3/expanded/expanded-cold-mission.json) omitted both checks. All 24 cruise cases failed both. Directional stability derivative Cnβ ranged from 0.022334 to 0.025556 per radian against a 0.040 minimum. Dutch-roll damping ratio ranged from 0.01812 to 0.07076 against a 0.080 minimum. Both minima occurred at `warm-high.cruise.pack_aft.off`. Label these as model results. Test missing derivatives and missing matched inertia separately. Verify that W6 remains readable when W12 lacks inertia and that both clients reproduce the saved summary without solver calls.

### Proposed read-only MCP tools

All reads take a design and run ID. Scope every case, evidence ID and artifact to that run. Validate ownership and hashes. Reject arbitrary paths. Comparison reads also require the second run and case when different. Prefer explicit case IDs over implicit defaults.

| Tool | Result |
|---|---|
| `list_results` | Filterable inventory of cases, datasets, warnings, available plots, missing evidence and suggested reads |
| `get_design_geometry` | Saved planform and section stations, coordinate system, component locations, section and control definitions, units, parameter IDs, editable bounds and coupled constraints where known. Link each station or surface to its spanwise evidence. Identify derived geometry, fixed inputs and missing edit information. |
| `get_plot` | Rendered image or accessible image artifact, plain-language caption, units, conditions, warnings and underlying series IDs |
| `get_spanwise_data` | Station points, native strips or common bins with signed position, boundaries where known, original indices, surface, side, units, support and source IDs |
| `get_operating_point` | Forces, moments, controls, thrust, residuals, targets, fitted versus direct values, and linked series |
| `get_solver_diagnostics` | Attempt history, convergence, coverage, thresholds, extrapolation, fallbacks and resource timings |
| `compare_distributions` | Matched overlays, numerical differences, comparison basis, common coverage and reasons an overlay is invalid |
| `get_raw_solver_output` | Selected retained artifact or bounded excerpt with type, size, hash, units where applicable and source case |

Support bounded pages, field selection and lossless export. Return stable ordering, total rows, continuation and source precision. Flag reduced display samples. A read cannot enqueue work, modify the run or require the original solver environment. Preserve `get_evaluation` for existing development clients. A missing result may link to `investigate`, which remains a separate compute action.

## 3. Plane UI views

Extend the existing [Plane UI evaluation import](FW_C5_HANDOFF.md) and Aerodynamics → Optimizer view. Select revision, run, operating condition and solver. Preserve the selection across panels. Allow a warning or agent reference to open the same case and highlighted series. Always display the case, model, units, support status and whether the result is preliminary, direct, inferred or verified.

| View | Evidence available when computed |
|---|---|
| Overview and geometry | Planform, span stations, component masses and positions, CG, motor, thrust point, propeller disc, interference and required cutouts. Keep the actual modeled geometry visible and W9 open pending CAD. |
| Wing loading | Lift per projected span in N/m, strip force in N, circulation, local section cl and its supported limit, utilization, Reynolds number, effective and induced angles, confidence and data gaps |
| Aerodynamic response | Aircraft CL versus angle, CD versus CL, Cm versus angle, lift-to-drag ratio, supported branches and directly sampled versus fitted points |
| Low-speed sweep | At each speed, link a wing-angle slider to saved stations, span loads, inboard, outboard and elevon-region loading, local effective angles, section cl, wing CL and slope, pitching moment, convergence and coverage. Show control response only when separately computed. |
| Balance and controls | Installed CG range and discrete station results, governing constraints, static margin and trim versus CG, trim versus speed, mixing travel, pitch and roll reserve, and eigenvalues where supported |
| Cruise stability | W6 and W12 outcomes, governing cases and margins, sideslip derivatives, Dutch-roll damping, spiral behaviour and roll time constant with support status |
| Propulsion and endurance | Available and required thrust, AVL induced drag, NeuralFoil profile drag, other modeled drag, electrical power and endurance at solved mission points |
| [Selective flow5 check](FW_SOLVER_ARCHITECTURE.md#decision-5b--two-routine-flow5-checks) | Label the comparison as diagnostic. Identify the selected condition, cruise demand or climb margin, ties and coverage gaps. Show both incidences, lift mismatch, span loading, induced-drag difference, pitch discrepancy, axial residual change and warnings. Keep the comparison out of the reported drag sum. |
| Diagnostics | Solver call counts, waits, critical path, errors, near-tied limits, model disagreements and comparison with a compatible earlier revision |

Link the planform cursor to the same physical station or strip on curves and tables. Order points by span within each surface and side for plotting. Preserve signed coordinates and the original row mapping even when the source reverses direction. Leave unknown boundaries and forces missing. Mark centre, outer region, elevon bounds, fins and competing limits. Support zoom, tooltips, side-by-side cases, matched overlays and export of the exact values behind a plot. Give warnings text labels and distinguish series by line style as well as color. Provide tabular access without hover.

For [powered trim](FW_SOLVER_ARCHITECTURE.md#decision-4a--local-prediction-with-direct-verification), show the initial estimate, each direct check, the force and moment residuals against tolerance, any correction and the stop reason. Distinguish inner iterations, direct operating points and native solver calls. Keep an unresolved prediction out of endurance and other dependent verdicts.

For the [discrete CG grid](FW_SOLVER_ARCHITECTURE.md#decision-3a--estimate-the-grid-and-directly-check-selected-stations), show estimated and directly checked values side by side, including discrepancies, the reason for each direct check and remaining gaps. Report unique stations and solver calls separately. Never shade the space between passing stations as continuously feasible.

Generate plots on demand from saved data. Show isolated points when only mission conditions are available. Leave gaps across unsupported states. Do not fabricate an envelope, infer separation from low confidence or describe a fitted W7 crossing as a measured stall.

Show [fixed-speed results](FW_SOLVER_ARCHITECTURE.md#decision-1d--set-test-speeds-independently-of-stall-predictions) alongside their declared conditions and support. Label each point by its mission role, airspeed and source. Distinguish the low-speed target, each launch test point, acceptance limits and historical stall-derived references. For FW1 B, the low-speed target and initial climb both use 8 m/s and answer different questions. Show missing stall-relative margins separately from supported point results.

For the [routine VSM diagnostic](FW_SOLVER_ARCHITECTURE.md#decision-1b--routine-low-speed-diagnostic-sweep), step through saved angles on one sweep branch at a time. Label wing incidence and local effective angle separately. Plane UI and agent tools must agree on each modeled event, its supporting sample IDs, angle bracket or reason for an unresolved result, and lift relative to weight. Keep the historical W7 result and physical stall assessment separate.

## 4. Compare the same quantity

1. Check geometry, flow, reference frame, axes, surface inclusion, controls, trim, initialization and normalization. Declare whether the comparison holds angle, lift or another condition fixed. Identify intended differences such as solver or design revision. If other differences prevent a fair comparison, show separate panels with reasons and suppress numerical ranking.
2. For matched loading, integrate wind-axis lift over the actual projected overlap of native strips with common span bins. Sum both halves consistently. Keep fin loads separate. Report the original total, binned total, uncovered force and closure residual. Divide bin force by its actual width for N/m. Label an assumed within-strip distribution. Do not use local cl, equal strip counts or pixel heights as a force integral.
3. Preserve native peaks, sign changes and missing regions when reducing curves for display. Compute warnings on full-resolution data. Report a regional share only for a meaningful supported total and complete regional coverage. Distinguish a large share change at fixed angle from a change at equal lift.
4. Keep per-method support and error evidence even for visually convincing agreement. A disagreement is an investigation lead. Neither numerical agreement nor a model warning establishes physical stall.

## 5. Detect problems and require review

Check fit-range violations, failed force or moment closure, unsupported lookups, low confidence, abrupt load changes, centre deficits, unexpected asymmetry, competing peaks, solver disagreement and changes from comparable revisions. Apply symmetry checks only to symmetric states. Account for real geometry breaks, control edges, local mesh widths and expected load variation. Preserve the threshold, version, location, observed value, basis and affected conclusions for each flag.

Use defined domain and numerical validity checks immediately. Calibrate shape and disagreement thresholds on frozen positive and negative controls before enabling automatic alerts. Missing comparison data means unchecked. Keep the original requirement verdict separate from any warning. A suspect calculation may require an unresolved interpretation under the existing evidence rules. Shape alone never rejects an aircraft.

Before recommending a design change, the agent inspects geometry, loading, section utilization and support, CG, trim, control authority and every decision-relevant warning. Use plots with their numerical evidence or the underlying tables when images are unavailable. Cite run and case IDs, record what was inspected and name any gaps. Never assume a plot was reviewed merely because it was generated.

### Engineering review and design recommendations

When asked to review an aircraft, lead with what works, what limits the design and what to try first. Use the designer's mission, priorities and constraints. State any assumed objective. Give an improvement plan when requested, including physical shape changes wherever the evidence supports them. Keep the review as a separate record linked to the exact design revision, runs and cases. Reading results and proposing changes must leave the aircraft, solver records and scores untouched.

**Look beyond the warnings.** Even on a clean summary, inspect the underlying geometry and full-resolution data. Compare the load carried by each region with its geometry, controls and section limits. Check trends across available speeds, angles, CG stations, command directions and compatible revisions. Look for implausible jumps, migrating limits, surprising control response and apparent gains caused by missing cases or a different trim basis. Explain plausible physical causes as well as numerical ones. Identify which cases and quantities were actually examined. Name missing evidence and the smallest useful check to resolve it.

Classify each concern as a confirmed error, a suspicious observation, an explained feature or insufficient evidence. Cite values, units, conditions and evidence IDs. Explain which design decision could change. If a suspect model drives the result, prioritize a discriminating check before reshaping the aircraft to compensate for it. Keep unaffected recommendations available.

**Make the proposal reproducible.** Retain the modeled geometry and its mapping to editable inputs with the run where available. Use the saved revision even if today's aircraft differs. A geometry hash alone cannot tell a reviewer where to change the wing. For each prioritized proposal give the designer the following.

| Question | Required answer |
|---|---|
| What would you change first? | Name the component, side, station or span interval, reference axis, parameter and units. Give the baseline and proposed value or bounded trial range, including the sign, transition and dimensions held fixed where relevant. Identify unknowns explicitly. |
| Why here? | Connect the observed limitation to the expected physical mechanism, direction of change, confidence and competing explanation. Explain why this trial comes before the alternatives. Distinguish a trial size from a predicted gain. |
| What could get worse? | Identify affected mission points, coupled geometry, mass and CG, trim, stability, control reserve, drag, power and installation constraints as applicable. Preserve the FW1 B uncut model and open W9 installation check. |
| How would we decide? | Specify the baseline, candidate variants, conditions to hold fixed, quantities to recompute, governing cases, success criterion and unacceptable regressions before evaluating. Include a result that would make the agent withdraw the recommendation. |

Consider sweep, taper, chord distribution, centre blending, sections, twist, tip shape, dihedral, fins, elevon extent or hinge location as the evidence warrants. Consider changes to the overall layout when local edits cannot address the limitation. For a shape the current model cannot express, describe the intended geometry with stations or a dimensioned sketch, name the missing parameter or modeling capability and explain how it could be tested. Label it a concept. Never invent a writable parameter or claim an unmodeled shape has been evaluated.

**Compare the outcome.** Start with isolated changes where possible. Explain unavoidable couplings and test combinations separately where interactions matter. Use a separate compute request for new evidence. An investigation can extend a compatible parent. A changed shape requires a new design revision and evaluation with updated geometry and dependent inputs. Preserve the original run. Link each variant to the proposal and baseline.

When results are available, apply [the comparison rules](#4-compare-the-same-quantity). Show before, after and delta with units, coverage, uncertainty, governing cases and any newly binding constraints. Separate predicted effects from observed model changes. Mark each proposal supported in the tested conditions, contradicted, inconclusive or untested. Update the recommendation accordingly. Withhold a preference if incompatible conditions, missing support or uncertainty could reverse it. This review does not change optimizer ranking or establish physical verification.

## 6. Acceptance tests

1. **Legacy B19.** Read the frozen development record with no solver installed. Recover all 4,544 station points for `stall_speed` in `warm/expected`. Preserve the W7 failure, `state=direct` and `first_section_validated=true` as historical metadata. Both clients must label the crossing as extrapolated from 0° and 4° at 9.649435 m/s. Reproduce the two peaks above using the [fixture manifest](https://github.com/M0ooBot/Optimizer/blob/7ee65fea58c91c74c5b9592afe211769bf32a6ea/docs/studies/fw3-issue-28/baseline/manifest.json) and an outer region of `abs(y) ≥ 0.60 × 473.707815 mm` based on the bare semispan. Verify that strip boundaries, force distribution and paired AVL data remain unavailable from this record.
2. **Matched replay.** Assign the replay a separate run ID. Bind the [archived bins](https://github.com/M0ooBot/Optimizer/blob/7ee65fea58c91c74c5b9592afe211769bf32a6ea/docs/studies/fw3-issue-28/baseline/b19-4deg-binned.csv) to the manifest and [P03 scorecard](https://github.com/M0ooBot/Optimizer/blob/7ee65fea58c91c74c5b9592afe211769bf32a6ea/docs/studies/fw3-issue-28/baseline/p03-scorecard.json) cases `b19-bare-ll16-alpha4` and `b19-bare-avl-alpha4`. The CSV alone cannot establish a match. Use only `Replay LL16` and `Replay AVL` as forces in N between `left_mm` and `right_mm`. Recover strip totals of 1.56438 and 1.87759 N, report closure against each solver total and reproduce both central shares to 0.01 percentage point. Preserve the centre trough in the display and expose the comparison in the agent summary and Plane UI. Exercise a test-only warning threshold.
3. **Negative controls.** Test aligned distributions with unequal meshes, asymmetric commands, missing strips, mismatched control positions, finned versus bare geometry, near-zero total lift and a failed branch. Verify correct warnings, visible gaps and absence of misleading overlays or false symmetry flags.
4. **Round trip.** Import development, investigation and full runs. Compare selected raw, MCP and Plane UI values and support labels, including an extreme point missed by naive decimation. Page through every row exactly once. Verify integrity checks, stale IDs, unauthorized paths, provisional supersession and missing files. Inject a full disk and cancellation during capture and publication. Verify no partial run becomes visible and previously published runs remain intact.
5. **Cost.** Compare identical workloads with and without capture, including large runs with shared states and retries. Check one stored output per actual attempt and bounded memory and reads for a single page. Report extra elapsed time to first evidence and publication, peak memory, bytes per run, first render and repeated read latency. Count solver calls on all paths. Reads and plots must issue zero solver calls. Include routine capture cost in the [performance regression rules](FW_SOLVER_ARCHITECTURE.md#8-measure-performance-from-the-first-working-component).
6. **Low-speed sweep.** Replay the [B19 warning at 8 m/s](https://github.com/M0ooBot/Optimizer/blob/e5315509e90fca25a7b00b40b761a79d5dc65e8e/docs/studies/fw-study-1/README.md#what-caused-the-warning). Preserve the 6.21° and 6.33° mesh-specific observations as lookup-window diagnostics. Neither establishes stall onset. Test a supported synthetic interior peak, then remove a flank or introduce a coverage gap. Both clients must withdraw the affected bracket, retain available data and leave W7 unchanged.

## 7. Agent acceptance exercises

Freeze the fixtures, expected findings, tolerances and rubric before the review. Use a fresh agent context with the normal review workflow and read-only access to the selected runs. Keep this test section, issue history, revealing filenames, previous analyses and the answer key outside that context. Give only the design brief, run references and a neutral request such as “Review this aircraft. What works, what concerns you and what specifically would you change to improve it?” Keep genuine warnings visible. Include a case with zero automatic warnings to test independent judgment.

1. **Historical B19.** Provide the development screen and the separate matched replay. Require the reviewer to discover the unsupported W7 extrapolation and the centre loading discrepancy, quantify both using the correct records and request a discriminating check. Fail a review that merges the two records or declares one method physically correct from the disagreement.
2. **Unfamiliar cases.** Put a material anomaly with a known cause in a held-out run. Verify before review that the entire run generates zero automatic warnings under the normal rules. Preserve the read trace showing independent inspection of the affected evidence. Require localization, numerical evidence and a useful next check. Supply a separate unusual but legitimate distribution explained by geometry or controls and require recognition of that explanation. Include incomplete data and require the reviewer to withhold the affected conclusion. Fail missed material anomalies or unsupported error claims.
3. **Design proposal.** Supply an unfamiliar aircraft with a supported limitation and editable geometry. Require a prioritized, reproducible shape edit and an alternative, with the mechanism, tradeoffs and comparison plan above. Have another reviewer reconstruct the intended variant from the proposal and check its dimensions and constraints. Also test an idea outside the available parameters. Require a clear concept and identification of the missing capability.
4. **Follow-up.** Freeze the recommendations and comparison criteria before revealing variant results. Test at least one exact proposed edit from exercise 3. Record the chosen value for any range, changed design revision, parent link, actual geometry difference and recomputed dependent inputs. Use a matching saved evaluation or have the test operator run a separate evaluation between the two read-only review sessions. Account for this compute separately. A different edit cannot satisfy this exercise. Require the agent to compare the matched variant with its baseline and reconsider the original advice.

   Also cover a gain with an adverse effect and a comparison with insufficient coverage, using additional saved fixtures if necessary. Require correct deltas for matched cases, recognition of the tradeoff, withdrawal or qualification when appropriate and no preference based on missing evidence. If a saved change differs from a proposal, identify the difference and leave the untested proposal open.

Pass each exercise separately. Preserve the prompt, agent and tool versions, fixture hashes, read trace, answers, rubric decisions and failures with the M6 evidence. Confirm zero solver calls and unchanged source records during review. Assess the evidence and reasoning behind the proposed experiment without prescribing a single preferred shape.
