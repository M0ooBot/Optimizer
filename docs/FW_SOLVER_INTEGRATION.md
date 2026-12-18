# Integrating the experimental flying-wing solver

Draft · 16 December 2026 · [Milestones](FW_SOLVER_IMPLEMENTATION.md) · [Independent evaluation](FW_SOLVER_GENERALIZATION.md) · [Performance](FW_SOLVER_SPEED_TRIALS.md)

**First user outcome.** A designer can select a real exported revision, request a complete development assessment, see supported numbers and gaps, ask what looks wrong, and compare a proposed shape change with its parent. The same workflow must work on another supported wing without editing a study script. Leave the existing default and full verification path intact.

## Handoff and ownership

Follow the [three-session master spec](FW_SOLVER_PARALLEL_PLAN.md) from the shared planning commit based on Optimizer `6608412a2b4af704bde5066227737d0f7b31fdac` and the [reviewed Plane UI](https://github.com/M0ooBot/Plane-UI/tree/ab64350cd9e9277579e2417f2d2068f5659f8c9e). Record the spec hashes in each study. Use separate branches and new evidence directories under `docs/studies/fw-integration/m7/` through `m10/`. Verify historical manifests at their pinned revisions. Some include source files that will legitimately change. Never rewrite the original seals.

| Owner | Start now | Dependency |
|---|---|---|
| M7 integration | Own the public API, mission binding, service, store and reader compatibility. Publish versioned example inputs, expected events and a small test double. | Integrate changes from the other tracks through one reviewed configuration. |
| M8 independent evaluator | Freeze the eligibility rules, test families, independent checks and answer key outside the developers' checkout. Supply distinct public development examples. | Run the private evaluation once on the frozen candidate after M7 and optional M9 tuning. Keep the evaluation code independent of the service's decision logic. |
| M9 performance | Reproduce the build and work on public cases. Own native build scripts and scheduler experiments behind explicit switches. | Agree on the configuration and event contract with M7 first. Reserve separate timing windows on the machine. |
| M10 release reviewer | Track changes, exclusions and decisions. | Use the exact tested combination. A different combination requires its own affected checks. |

Keep CFD work independent. Carry the ten IDs from the [M6 ledger](https://github.com/M0ooBot/Optimizer/blob/6608412a2b4af704bde5066227737d0f7b31fdac/docs/studies/fw-integration/m6/cfd/LEDGER.md) into a single new register under `m7/cfd/`. Designate one writer and link other studies to it. Follow the [recurring review and later evidence rules](studies/FW_CFD_DEVELOPMENT_CHECKS.md#optimizer-closure-and-later-cfd-results). Pending CFD does not delay software closure. Reopen affected claims when new evidence appears.

## M7 · Integrate the routine

### 7.1 · Build a mission from the revision

The [current service](https://github.com/M0ooBot/Optimizer/blob/6608412a2b4af704bde5066227737d0f7b31fdac/src/planeopt/fw_successor_service.py) supports a single experimental cruise case. The [M5 runner](https://github.com/M0ooBot/Optimizer/blob/6608412a2b4af704bde5066227737d0f7b31fdac/tools/fw_m5_runtime.py) calls the [M4 benchmark](https://github.com/M0ooBot/Optimizer/blob/6608412a2b4af704bde5066227737d0f7b31fdac/tools/fw_m4_benchmark.py) which deliberately checks frozen B19 inputs and counts. Extract reusable execution into the package. Keep fixture readers, expected answers, study paths and benchmark assertions out of runtime imports. Test an installed package without the repository, Git history or study directories.

1. Authenticate and lock the requested revision. Bind the export, requirements, mission, workbook, component catalog, profile data, installed controls, solver binaries and policy fingerprints once. Recheck bindings before publication. Retain enough geometry to reproduce edits. Reject ambiguity, stale inputs and unsupported request types before launching native work.
2. Use one validated declaration for planning, dispatch, report and readback. Derive atmospheric contexts, mass cases, battery stations, CG, inertia, applicability, reference conventions, thresholds, speeds, pitch limits and resource ceilings from that snapshot and versioned policy. Resolve the warm day by temperature, handle ties deterministically and validate IDs before constructing lookup maps. Never infer physical meaning from a B19 label, a row number or a directory name.
3. Publish a solver-free preview of the actual requested conditions, dependencies, work bounds, supported methods, counts by category and known gaps. Map every applicable requirement to its evidence or reason for omission. Respect distinct mission roles at equal speeds. An absent optional phase creates no tasks. A missing required condition leaves an explicit gap and independent phases continue. Reject contradictory declarations. No borrowed speeds, installed dimensions or thresholds.
4. Generate the roster once. Reconcile logical cases, actual native work, aliases and estimates separately. Verify the [opening policy](FW_ROUTINE_EXECUTION.md#opening-policy-a--broad-coverage-first) on alternate launch lists and a different CG grid. Keep B19's 147 rows as a regression fixture only. Make all work finite, including prerequisite expansion, retries, rechecks and diagnostics.

**Compatibility boundary.** Publish a support table for valid finned flying-wing exports, host supervision, mesh and control layouts, supported mission categories and diagnostic methods. Exercise the Linux or WSL native path first. Return a specific unsupported reason on other hosts before dispatch. Preserve legacy access. A change to scope must be visible to M8 before the evaluation is selected.

**Resolve the [public audit findings](FW_SOLVER_GENERALIZATION.md#public-defects-and-controls-to-address-before-freezing).** In particular, validate planner and roster boundaries together and separate native aerodynamic inputs from installed propulsion. Test the integrated condition, raw evidence and both readers with positive thrust and with power off. Preserve legacy records and document any ambiguity. Do this before qualifying new benchmark results.

### 7.2 · Give the routine a public entry point

Extend the [development calls](FW_DEVELOPMENT_SPEC.md#caller-contract) and server schemas consistently. The proposed selector is `fw-successor-routine-v1`. Retain `legacy` as default and `fw-successor-m1` for the single-case control. Do not switch engines on failure. Keep numerical method choices in versioned configurations with distinct fingerprints. Do not let clients submit arbitrary executable paths.

| Call | Contract to test through a real MCP client |
|---|---|
| `screen_design` | Accept the routine selector and the existing revision, compute, time limit and comparison arguments. Return the run ID, resolved configuration, evidence links, critical warnings, coverage, margins, next checks and timings. A comparison target is display-only. Explain incompatible comparisons. |
| `get_evaluation` and saved readers | Read both generations without a solver or open UI. Preserve direct, estimated, marginal, unresolved, excluded and missing evidence, including partial runs. Expose source IDs, units, arrays and uncertainty. |
| `list_investigations` | Derive eligible IDs and exact cases from the stored run. Start with direct checks of estimated roll settings and direct rechecks of eligible powered cases. State prerequisites, exclusions and incremental bounds. |
| `investigate` | Require the matching engine and parent bindings. Validate the whole selection first. Deduplicate work, run only selected cases and necessary dependencies, and save an immutable child with a cumulative view. Show any changed governor and invalidate dependent estimates. A geometry or installation change requires a new revision and screen. |

Start with direct stock AVL, a fresh process per operating point and retry, no lifting-line path, no process reuse and all approximation switches off. Preserve the [routine scope](FW_ROUTINE_EXECUTION.md) including variations, direct CG grid, required signed roll matrix, powered checks, VSM and eligible flow5 diagnostics. Recompute eligibility and selection for each design. The current [flow5 translation](https://github.com/M0ooBot/Optimizer/blob/6608412a2b4af704bde5066227737d0f7b31fdac/src/planeopt/fw_successor_flow_deck.py) is B19-specific. Until a new translation is qualified, expose the exact diagnostic gap and prevent dispatch for unmatched geometry. Never substitute an archived result. Enable powered prediction and selective roll individually only in named experimental configurations for paired testing. Leave variation and grid reductions off.

Preserve M1 lock, deadline and stop semantics across the whole process tree. Account for queue time, memory, math threads and cleanup. A deliberate stop-and-save labels unfinished work and omissions. Hard cancellation, stale bindings or publication failure cannot yield a completed receipt. Stream supported observations, mark provisional values and retract superseded claims. Record complete CG only when the grid and applicable cruise stability evidence are accounted for. Preserve the 90 s and 300 s targets without timing out valid work to satisfy them.

### 7.3 · Demonstrate the designer workflow

- Run stock direct B19 and a different public wing through the installed service. Reconcile B19 against the matching **direct** study configuration. Then reproduce the M5 reduced configuration separately. Explain differences in work, decisions and data availability. Never require a new aircraft to reproduce B19 failures or counts.
- On the second wing, exercise a real duplicate child request, a mixed invalid selection, changed input after submission, exhausted resources, cancellation, restart, simultaneous readers and rollback in both directions. Verify zero unauthorized launches, no orphan processes and readable parent bytes. Confirm a legitimate unresolved calculation remains distinguishable from a broken run.
- Open a new run and a child in Plane UI and via the agent with the UI closed. Compare selected extrema, supporting arrays, warning IDs, run lineage and gaps. Check uncut geometry, mass, motor, thrust and disc stations, interference and cutouts. Overlap alone cannot exclude FW1 B. Keep W9 open through actual CAD clearance including 15 mm after cutting.
- Have an agent apply the [engineering review](FW_RESULTS_AND_DIAGNOSTICS.md#engineering-review-and-design-recommendations) to a real public design. Reconstruct one exact proposed shape edit, rebind the export and dependent inputs, issue a separate screen, compare supported deltas and update the advice. Keep unsupported concepts explicit. Save the proposal before revealing the variant. Keep the blind M8 cases out of this rehearsal.

**Exit.** Supply working commands, schemas, versioned request and response examples, test results, time and work ledgers, a replayable parent, child and changed revision, screenshots or equivalent UI evidence, hashes and rollback steps. Verify no production dependency on test fixtures and no score, Pareto, full-verification or default-engine changes. M7 establishes a usable opt-in path. Record defects and experimental restrictions explicitly.

## M10 · Release decision

Review the candidate fingerprint across Optimizer, Plane UI, native binaries, mission and method policies, settings and schemas. Combine the M7 workflow results, [M8 independent evaluation](FW_SOLVER_GENERALIZATION.md), [M9 timing evidence](FW_SOLVER_SPEED_TRIALS.md) and dated CFD status. Repeat the existing service, unrelated-aircraft, history, fault and reader regressions on the merged result. Rehearse rollback by changing the selector for the next request and reading both prior generations.

Publish a matrix by method and supported domain with evidence, failures, open questions, allowed use and next check. Choose among experimental only, eligible for supervised development in a defined scope, or recommended for a later default switch. A material unexplained discrepancy blocks the affected claim. An unqualified acceleration stays off. An unmet timing target needs a quantified disposition. A missing required test stays open. Preserve every original run and link fixes to repeats. Default adoption needs explicit approval. Aircraft acceptance, full verification migration and FW-4 remain separate decisions.
