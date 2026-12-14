# Flying-wing development screen and follow-up investigations

Implementation contract · [Issue #24](https://github.com/M0ooBot/Optimizer/issues/24) · [Reference source](https://github.com/M0ooBot/Optimizer/tree/8df8db36d5e9518bb0b888ee623b2bcad8de4622)

## What the design agent receives

Give the agent enough evidence to notice trade-offs across the aircraft before it chooses the next investigation. A wing change that improves stall speed but reduces roll authority must expose both effects or explicitly identify the missing roll evidence. Keep the full evaluator authoritative for verification.

This contract defines the proposed development tools. The [CG contract](FW_CG_SCREEN_SPEC.md) governs station results and time limits. The [stall report](FW_STALL_PROBES.md) governs the scope of C1. Historical timings and suggestions for later experiments do not change these contracts.

Version 1 accepts the same finned, hand-launch light exports and valid bound inputs as the CG screen. Use all workbook cases for installation and mass setup. Select checks by their declared criteria and thresholds. W1–W12 and P1 below are the B06 mapping. Identify an absent criterion as undeclared. Surface unsupported criteria explicitly. Never silently omit a category or substitute B06 constants for another aircraft.

## Caller contract

| Proposed MCP call | Required behavior |
| --- | --- |
| `screen_design(design_folder, candidate_revision, compute=None, time_limit_s=None, compare_to=None)` | Freeze an authenticated snapshot and run the initial plan below. Return the category table, coverage, timing and available follow-ups. `compare_to` optionally names an earlier development record for display only. |
| `get_evaluation(design_folder, run_id)` | Read the named development record, its evidence and parent links without starting any calculations. |
| `list_investigations(design_folder, run_id)` | Return eligible follow-up IDs, supported case selections, required inputs, missing dependencies and expected work. Give a time estimate and its basis when measured on comparable hardware, otherwise mark it unknown. |
| `investigate(design_folder, run_id, requests, compute=None, time_limit_s=None)` | Accept a nonempty list of selections from that record. Validate the whole list before dispatch. Run the union of those checks and their prerequisites only. Return a child record with the selected outcomes and a cumulative view. |

Each selection has an `id` from the catalog below and a `cases` list of one or more advertised case IDs. The server supplies concrete IDs with day, mass level, workbook case, phase, speed basis, power mode and station where applicable. A whole-roster investigation advertises a single `all` case. Reject unknown, stale or out-of-scope requests together and identify the offending entries. Merge duplicates, preserve the caller's order in the reply and report every dependency and why it ran. Never expand a request into an unrelated investigation or another revision.

For example, the agent can request warm low-mass stall and cold expected-mass launch roll in one call. The plan shows the W4 roster required by roll and any additional W7 or powered solves it needs. It does not start the complete CG verification. If the roster is unavailable, report the specific roll gap and still deliver the independent warm stall result.

## Initial coverage

Use the warmer atmosphere by temperature and expected mass for the first flight samples. Choose the forward installation by workbook battery position using the production case ordering. Keep this installed CG distinct from the common grid, even when it falls outside the grid. Use the declared cruise speed and the matching W7 estimate for speed validity. Share identical work within this request. Output one row per category even when a prerequisite fails.

| Category | Initial evidence and prerequisites | Limits on interpretation |
| --- | --- | --- |
| Geometry, mass and W1 | Bound export, workbook and catalog. Compute available print dimensions, span, installation mass and XYZ by case and mass level, CG track order, tip and fin Reynolds checks at declared cruise on both days. | Identify missing CAD dimensions and fit checks. An empty common CG range leaves the other categories active. |
| W2 and W3 | Forward installed warm cruise, OFF then level powered ON at expected mass. Expose static margin, signed pitch trim, control limits and model-band margins. Report each condition separately. | OFF and ON differ from full throttle. List missing launch, aft, fast, cold and throttle-change cases. A resolved failure with a usable trim leaves that trim available to dependent diagnostics. |
| W4 | From each available initial pitch sample and both signed surface limits, report the smallest remaining differential travel across both pitch-band edges using `full_roll_travel`. Show the limiting sample. | Label this local travel only. Never issue the common command from a subset. Missing travel or pitch data leaves an explicit gap. |
| W5 | At the warm forward launch speed derived from W7, obtain the expected-mass OFF pitch trim. At its nominal pitch and matched lift, record the direct rolling moment and roll derivative at zero differential command for each prescribed signed helix. | This measures local response only. Show W5 as open pending the common W4 command and required direct settings. Never use local travel to claim roll authority. |
| W6 | Use AVL lateral derivatives from the level powered cruise trim, with the production model band. If unavailable, use a valid OFF trim and label its basis. | Show yaw stiffness and roll response to sideslip. Never compare different trim bases as a trend. |
| W7 and P1 | Run warm expected first-section stall on the bare wing with neutral elevons, both attached-flow samples and the stock full-wing search. Report speed, first station, semispan and elevon lift fraction against limits. | P1 is a diagnostic value. Leave the uncertainty band, cold-day coverage, eligibility and ranking open. Invalid W7 leaves launch unavailable and invokes the CG guard rules. |
| W8 and W9 | Show the available spar estimates, installation data and missing clearance or fit evidence from the light export. | Keep CAD-dependent conclusions open until a matched full export. |
| W10 | Use warm forward mass and installed power to screen static thrust-to-weight. Separately compare the launch speed from W7 with its limit. | Keep the climb result unassessed until requested and the overall decision open for designer approval. Missing W7 alone cannot suppress the static power point. |
| W11 | Use the current powered cruise solver with the existing OFF seed, lifting-line drag, force balance, installed power limits, auxiliary load and reserve policy. Compute duration and its signed margin from the resulting power point. | Missing powered equilibrium or usable energy leaves W11 open with a reason. An OFF trim cannot supply endurance. Deferring powered-trim optimization leaves this check in scope. |
| Cruise lift margin | For the same level powered cruise, divide aircraft lift coefficient by the matching day's expected first-section stall lift coefficient. Show that ratio and signed headroom against the production fraction limit (currently 0.70). | Expected-only evidence is diagnostic. Keep the band open and list missing low and high W7 cases. Without a valid powered equilibrium or matching stall evidence, leave the ratio unavailable. |
| W12 | Use the same labeled cruise basis as W6, matching speed, density, mass and inertia. Apply the existing lateral-mode calculation and derivative perturbations. | Report available mode metrics, limiting margins and missing inputs. Unavailable inertia does not invalidate W6. |
| CG | Run the [one-condition grid](FW_CG_SCREEN_SPEC.md) with the same-request warm expected W7 guard. Show the installed range, grid counts, individual blockers and headroom. | Only a guarded, completed grid can suggest a station or block the sampled grid. A screen never verifies an interval. |

An initial request ends after these checks resolve, explicitly lack a prerequisite or reach an explicit hard limit. A local rejection stops only work that requires that rejected state. Never use the first W2 failure to stop stall, power, roll or packaging work. A numerical requirement failure and an invalid solver state are different outcomes. Preserve existing physical validity, error and residual checks.

## Agent-selected work

| Investigation ID | Selection and completion rule |
| --- | --- |
| `stall` | One or more day and mass pairs. Return each complete stock section report with its own multiplier. Assemble a day-level W7 result only with the required roster. |
| `trim` | Advertised nominal day, phase, installation and power combinations. Include the correct W7 speed and OFF seed where required. Expose OFF, throttled ON and full-throttle change as separate evidence. |
| `roll` | Selected nominal launch cases. First resolve the complete nominal W4 roster below. Report each required pitch offset and helix sign, residual, command, available range and travel margin. |
| `cruise` | Selected cruise cases. Include W6, W11, W12 and expected cruise lift margin with their individual prerequisites. Reuse matching power points within the request. If the agent also selects low and high W7 cases for the same day, use all three valid W7 results and the same powered cruise lift coefficient to compute the production `cruise_lift_margin` band. Otherwise state which cases are missing. |
| `launch` | Selected days. Include the production W10 power and climb screens, travel checks and any bound. Preserve designer approval as open. |
| `cg_grid` | Recompute the guarded development grid for the same revision using the shared planner. Leave full boundary refinement and flight eligibility to the full evaluator. |

Use the existing `evaluate_candidate` explicitly for all-case verification and the [two-stage finalist procedure](FW_CG_SCREEN_SPEC.md#two-distinct-comparisons). A screen or investigation ID never substitutes for the light or full candidate revision.

### W4 and W5

Use `_Study.required_trim_cases()` as the authoritative W4 roster. It covers both days, forward launch, all cruise installations and aft fast flight, each OFF and ON. On the two-installation reference that is 16 nominal trims. Preserve the prescribed stall prerequisites, model bands, actual signed pitch and physical stops. W3's full-throttle change is a separate comparison. Any missing required pitch or unresolved prerequisite leaves W4 and the dependent W5 check open. Otherwise use the existing minimum across the roster, clamped at zero, and identify its source. Evaluate each requested W5 launch case at nominal pitch and both pitch-band edges with both signed helix settings using that common limit.

Start with direct solves. A future validated development shortcut may infer one sign only when the actual mesh, geometry, flow, reference, installation, thrust, controls, travel and sign transformation satisfy a tested symmetry predicate. Record the direct source, transformation, validation version and inferred direction. If any precondition is uncertain run both directly. A final evaluation always runs both signs directly, including at CG verification stations.

## Scheduling, deadlines and publication

Use the shared evaluation lock and snapshot lifecycle. Use CPU workers only in this phase. Honor affinity, caller limits, memory reservations and platform limits. Account for math threads within the shared CPU ceiling. Calibrate task concurrency and library threads jointly, with a conservative one-thread-per-worker fallback. Eight threads is a benchmark setting. Keep GPU, cross-CG reference changes and powered-trim solver changes deferred.

Favor first evidence across categories and the tasks that unlock it. Dispatch when dependencies are ready. Within an investigation prioritize explicit selections and their prerequisites over incidental work. Join identical pending tasks within that request. A separately queued request cannot alter a frozen running request. Report in deterministic category and case order independent of completion order. Do not start refinements because a CPU is idle.

**Protect the full evaluator's day-level rule.** In verification, wait for all required W7 mass cases for a day before releasing that day's dependent work. Resolve sibling failures in the original task order through the existing day setup. If any required W7 calculation raises, preserve the day error, unavailable launch speed and original handling of cruise and fast guards. Do not publish launch evidence derived from an early expected result. A finite stall estimate that misses a requirement is still a calculated speed. This differs from a failed calculation. Independent days can progress separately.

For development, a requested single W7 case supports only its named scope. If an investigation requests a full day, apply that same day barrier and invalidate dependent provisional summaries on failure. Preserve earlier measurements as historical observations with their scope. Never reuse a failed day's partial values to establish a full-day result.

Apply the [explicit time limit contract](FW_CG_SCREEN_SPEC.md#explicit-time-limit) to both new compute calls, including lock wait, retry gates and out-of-order completion. Sixty seconds is a soft goal. Incomplete work at a caller cutoff yields `inconclusive` and a list of remaining selections. A clean partial record can be read later. Never automatically resume it.

## Evidence and comparison

Save immutable `development_screen` and `development_investigation` records under distinct run prefixes. Bind each to a design folder, candidate revision, authenticated input hashes, policy, solver identities, settings, requested and actual work, elapsed times and parent ID when present. Give each category a coverage state (`unassessed`, `screened` or `partial`) separate from its scoped outcome (`pass`, `fail` or `open`). Use `screened` when the declared development sample is complete. Reserve `verified` for evidence from the authoritative evaluator. A local diagnostic without a valid criterion stays open. Keep unavailable, unrequested, interrupted and inferred evidence distinguishable.

Return values, units, limits, signed margins, applicable bands, case identities, source run IDs, coverage counts, missing prerequisites and reasons. Positive margins mean headroom. Display a scoped failure without issuing a full requirement or release verdict. For investigations show the latest outcome per requested case and cite the contributing records. Keep failed or less complete updates visible. Never silently substitute an earlier success for a current gap.

Revalidate the parent input and solver bindings before investigating. If they differ, require a new screen. Reuse identical calculations only within the current request. A child may display its parent's evidence with attribution, but recomputes any prerequisite it needs. Do not import solver state, cached calculations, decisions or verification eligibility from another request or revision. A later invalid guard supersedes dependent provisional conclusions in the cumulative view. Leave the immutable parent untouched.

For `compare_to`, read a development record from the same design folder. Show revision, changed inputs and comparable rows side by side. Match criterion, policy and solver identity, units, coverage, operating case, atmosphere, speed basis, control mode, thresholds and evidence method. Identify design-dependent changes in mass, speed, CG and inertia explicitly. Suppress numeric trends for missing or incompatible rows, including different actual comparison conditions or direct versus inferred results. Use signed margin changes at matched conditions, not raw magnitudes with opposite directions. Historical display never fills a current gap or triggers a new solve. Preserve existing evaluation-only comparison and ranking rules.

## Acceptance tests

1. Force a resolved W2 failure with usable trim. Confirm every category remains visible and independent work finishes. Change the wing to improve stall while degrading roll response. Show both changes where comparable, or the current gap with a labeled previous value. Test a missing powered equilibrium, absent inertia, missing W4 case and invalid stall speed separately. With only expected W7, assert the cruise lift ratio and an open band. Request both remaining mass cases with cruise and compare all three fractions and margins to the production calculation.
2. Request one follow-up, then several together with overlapping dependencies. Confirm stable order, one execution per identical state inside each call, explicit dependencies and zero unsolicited investigations. Reject stale parents, malformed selections and out-of-scope revisions before new solver work.
3. Exercise both completion orders for an expected W7 success and a high-mass numerical failure. Compare full-verification results and error priority against the original evaluator. Also test two sibling failures, an independent healthy day and a completed W7 estimate exceeding the speed limit.
4. Validate symmetric and asymmetric fixtures against direct responses. Confirm the initial W5 diagnostic never becomes an authority verdict. Verify that the final path always solves both directions and rejects development records as verification input.
5. Repeat with one worker, multiple CPU budgets including a host above eight logical CPUs, constrained memory and different completion orders. Apply every cutoff, cancellation, publication and comparison test in the CG contract. Record time to first evidence per category and total initial coverage separately from follow-up cost.
