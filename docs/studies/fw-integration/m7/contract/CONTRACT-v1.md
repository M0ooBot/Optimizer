# Flying-wing routine service contract v1

The `fw-successor-routine-v1` engine runs an opt-in development screen from an authenticated light export. `legacy` remains the default and `fw-successor-m1` remains the single-case control. Selecting a configuration does not change the default for any later request. Engine selection is exact and there is no fallback on an unsupported host or calculation failure.

This contract covers the planned M7 direct interface. The attached example is a deliberately small solver-free protocol exercise. Its aircraft, run IDs, times, outcomes and counts are synthetic. Use the real public runs published at DIRECT and later handoffs for aircraft or performance claims.

## Calls

| MCP tool | Request fields | Response contract |
| --- | --- | --- |
| `screen_design (preview=True)` | Required `design_folder`, `candidate_revision`, `engine` and `configuration`. Optional `compute`, `time_limit_s` and `mission_declaration`. | `fw-routine-preview-v1`. The authenticated revision, resolved configuration, plan fingerprint, effective resource ceilings, stable ordered cases and dependencies, work bounds, coverage and gaps. Preview never launches a solver and does not create a saved run. |
| `screen_design` | Existing `design_folder`, `candidate_revision`, `compute`, `time_limit_s` and `compare_to` plus `engine`, `configuration`, optional `mission_declaration` and optional `preview` (default false). | `fw-routine-result-v1` for the routine engine. The revision, resolved configuration, run ID, plan fingerprint, status, ordered cases, coverage, margins, warnings, investigations, evidence links, work ledger and timing. A comparison target is display-only. An incompatible target has an explicit reason and cannot affect the plan, outcomes or solver work. |
| `get_evaluation` | `design_folder` and `run_id`. | The saved evaluation, selected by its stored schema, including status, method, lineage, limitations, work, timing and reader links. This call requires neither solver availability nor Plane UI. |
| Saved readers | Existing identifiers and pagination for `list_results`, `get_design_geometry`, `get_operating_point`, `get_spanwise_data`, `get_plot`, `get_solver_diagnostics`, `get_mission_stability`, `get_raw_solver_output` and `compare_distributions`. | Read exact saved source IDs, units, condition references, arrays, support, uncertainty and omissions. Bounded array/raw reads resolve only through the owning run's evidence index. |
| `list_investigations` | `design_folder` and `run_id`. | Concrete investigation IDs and case IDs, required inputs, prerequisites, exclusions and incremental work bounds, derived from the saved parent. Any time estimate includes its basis. |
| `investigate` | `design_folder`, parent `run_id`, nonempty `requests` and explicitly matching `engine` and `configuration`. Optional `compute` and `time_limit_s`. A request is an object with `id` and a nonempty `cases` list from `list_investigations`. | An immutable child using the parent's method and bindings, with selected outcomes, dependencies, cumulative view, and changes to governing evidence. A changed geometry or installation needs a new revision and screen. |

Design folders, revisions and runs are case-sensitive identifiers scoped to their configured roots. The caller cannot supply a mission file, executable, solver path, arbitrary numerical switches or a work estimate. Pass `stock-direct-v1` explicitly with the routine engine. Legacy and M1 reject routine-only options. Validate the entire investigation selection before launch, name all invalid selections, preserve caller order in the request echo and deduplicate valid work by exact physical and numerical identity. Deduplication applies within one request. Concurrent requests cannot alter a frozen plan.

`compute` uses the existing `mode`, `cpu_limit` and `use_accelerators` fields. The routine admits CPU work under a supervisor. It reports effective worker, memory and math-thread ceilings and declines unsupported or exhausted resources before any launch that would exceed a ceiling. `time_limit_s` is a finite positive number, includes queue time and reserves cleanup/publication time. The 90 s complete-CG and 300 s final receipt targets are reported separately from a requested time limit.

A routine-only `mission_declaration` uses `fw-routine-declaration-v1` and names the exact `revision`. Its optional keys are `launch` (ordered list of unique launch points), `low_speed`, `cruise`, `fast` and `static` (boolean applicability). A resolved point has finite positive `speed_m_s`, nonempty `source` and `rationale`. A point with missing speed or its supporting declaration records a named gap. Launch points additionally carry stable distinct `id` values. An absent optional phase creates no work. An explicit null point declines an optional condition when the bound export does not declare its speed. A null point that contradicts a declared export speed is invalid. Missing required evidence records a gap. Omitted cruise and fast inputs use the bound study declaration when available. A supplied positive speed conflicting with the bound study declaration is invalid. Investigations inherit the exact stored declaration. See the [versioned example](request.json).

## Scope and configurations

| Input or feature | Initial routine support |
| --- | --- |
| Authenticated WingBuilder light export | Paired finned flying wing with two signed elevons, fixed fins and the supported stock AVL mesh/section mapping. Fin cant must be below 90°. Reject unsafe or ambiguous geometry, layouts, installed inputs or unsupported export revisions before dispatch. |
| Installation | Bound workbook and component catalog, one supported centreline pusher with resolved thrust axis and propeller disc. Save uncut geometry, mass, motor, thrust point, disc station, interference and required cutout. Overlap alone does not exclude FW1 B. W9 remains open pending final CAD and 15 mm disc clearance after the cutout. |
| Mission coverage | Derive geometry and mass checks, all declared atmosphere/mass variations, direct CG and applicable cruise W6/W12, supported longitudinal assessments, powered and power-off branches, complete applicable signed roll matrix and VSM coverage from one validated declaration. Treat equal speeds with different mission roles as distinct logical cases. Omit absent optional phases. Mark missing required inputs with exact gaps and continue independent work. |
| Native host | Linux or WSL with a qualified supervisor and the configured stock native binaries. Other hosts receive a specific unsupported reason before dispatch. A solver-free preview or saved read may run without a native host. |
| Routine diagnostics | VSM on validated bare neutral geometry and sections. Select flow5 only for matching qualified deck translation, and identify the exact geometry or method gap otherwise. A gap never receives an archived stand-in. |
| `stock-direct-v1` | Initial allowed configuration. Stock AVL, one fresh process per operating point and retry, exhaustive direct grid and applicable signed roll matrix, direct powered work. No lifting-line dispatch or process reuse. All approximation switches are off. |
| `stock-powered-v1`, `stock-roll-v1`, `stock-reduced-v1` | Reserved names for powered prediction alone, selective roll alone and their combination. These IDs fail before launch until explicitly wired and reviewed. Variation and CG shortcuts remain off. |
| Verification and ranking | Development evidence only. The full evaluator and its eligibility, ranking and publication rules remain authoritative. |

## Preview, dispatch and evidence

- Freeze export, requirements, workbook, catalog, controls, section and profile data, mission and policy under the shared evaluation lifecycle. A native run additionally pins the actual qualified binary hashes before the first launch. Recheck the bound inputs and binaries before publication. A preview reports the configuration policy and any known native availability gap without launching version probes.
- `configuration` identifies a versioned method and carries its fingerprint. `plan_fingerprint` is the SHA-256 of a canonicalized validated plan and method identity. It covers logical order, conditions, dependency structure, work bounds and explicit gaps. An admitted flow5 translation requires both geometry qualification and a bound reviewed worker. Its selection and method binding change the plan identity. Unbound host availability hints, timestamps and display-only comparison data are outside this identity. Preview and dispatch agree on the same plan for the same bindings and effective planning limits.
- Each public case carries `case_id`, `category`, `operation`, `condition`, `depends_on` and any omission reason or support. Case IDs and condition fields describe the mission role, atmosphere, mass, installation, speed, power and signed control settings where applicable. Distinct roles can cite the same evidence after exact work-key matching. Reserve finite work for dependencies, delays, retries and diagnostics.
- Requirement coverage connects each applicable requirement to source IDs and identifies missing or excluded evidence. A numerical value includes units, condition and reference conventions, support, source IDs and uncertainty when established. Preserve `direct`, `estimated`, `marginal`, `unresolved`, `excluded` and `missing` as separate evidence states. A resolved requirement failure remains evidence. An unresolved calculation remains distinct from a failed or aborted request.
- The committed result uses `completed` when every planned case is accounted for, including explicit support gaps. A committed `partial` result labels the cutoff, every unfinished case and any consequential omissions. A failure or hard cancellation before commit yields no committed receipt. The response must identify a before-start deadline separately from a committed partial result.
- Store immutable records and the sampled inputs required for replay at `<design>/runs/<run_id>/`. A child links to its parent and keeps prior evidence readable. Stale bindings or failed publication leave the parent and all earlier runs intact. A committed receipt refers only to a published record that readers can open.
- Keep native aerodynamic input metadata, such as lattice, references and applied commands, separate from the installed propulsion state, its thrust point, axis, force and moment, electrical power and power mode. Power-off values explicitly state the basis. When a child's result changes a governor, retract dependent estimates and show the affected source IDs and resulting gaps in the cumulative view.

## Scheduler event envelope `fw-routine-event-v1`

Events are per-request JSON objects with `schema`, increasing contiguous `sequence` (beginning at 1), `event`, nondecreasing `elapsed_s` from submission, `counters` and event-specific fields. Client-observed elapsed seconds attach at reception and govern timing claims. This envelope applies to the instrumented client and scheduler trace. The MCP tool returns its final structured result and may use its progress channel as available.

| Event | Additional fields and meaning |
| --- | --- |
| `submitted` | Requested engine and configuration. First event, including for time spent queued. |
| `plan_ready` | `plan_fingerprint`. The frozen logical count becomes known here. |
| `case_dispatched` | `case_id`. Logical case selected for evaluation. |
| `native_started` | `case_id`, unique `attempt_id`, `work_id`, `method` and `retry_of` when applicable. Emitted after process creation. |
| `native_finished` | Matching `attempt_id`, `work_id`, `method` and `status`. Records that process cleanup completed. Outcome indicates whether an operating point returned. |
| `native_reused` | Consumer `case_id`, `work_id` and source identity. Reuse can attach to a pending calculation. |
| `case_accounted` | `case_id` and outcome/support. Emitted once per case as its result or omission becomes final. |
| `observation` | Stable `observation_id`, `milestone`, `source_ids` and `provisional`. Estimates identify their sources and support. |
| `retraction` | Existing `observation_id` and `reason`, with an optional replacement ID. The original remains in history but no longer represents current evidence. |
| `committed` | `run_id`, committed `status` and result link. Arrives after cleanup and publication and is terminal. |
| `not_started`, `cancelled`, `failed` | Terminal reason code. None carries a committed run ID. |

The milestone values are `geometry`, `aerodynamic`, `launch`, `low_speed`, `provisional_cg` and `complete_cg`. Provisional CG uses the warm expected direct endpoints and available cruise W6/W12 evidence; unsettled cases remain visible. Complete CG requires every direct grid outcome and all applicable cruise W6/W12 evidence to be accounted for, including specific unsupported outcomes. The final receipt is the client's receipt of `committed`. A milestone without applicable evidence is absent and its omission appears in coverage/timing.

The counters are cumulative nonnegative integers. They measure different quantities and must never be added into one solver total.

| Counter | Increment |
| --- | --- |
| `logical_cases_planned` | Frozen roster size. It includes explicit gaps. |
| `logical_cases_dispatched` | A logical case first dispatched, including internal work. |
| `logical_cases_accounted` | A logical case reaches a final result or labeled omission. This can occur without dispatch. |
| `native_processes_started`, `native_processes_reaped` | Actual starts and reaped processes. A retry counts as a fresh start and reap. |
| `native_operating_points_attempted`, `native_operating_points_completed` | An actual native point attempt and a point producing a result. A completed point may still fail a requirement or fail downstream assessment. |
| `native_retries_started` | An actual retry process, a subset of starts. |
| `native_reuses` | A distinct logical consumer attaches to identical native work, with no additional start or attempt for the reused work. |
| `estimates_published` | An estimate enters the observation stream. Retractions preserve this historical count. |

The final work ledger preserves planned bounds and actual counters separately, with an explicit unknown where a method lacks instrumentation. Include method-specific counters when applicable, such as powered local iterations, profile and propulsion evaluations, roll commands and corrections, VSM samples and flow5 selected points and bracket calls. Keep measured client milestones, queue, preparation, dispatch, native, cleanup, serialization/publication and final receipt in the timing ledger. Parallel worker durations can overlap and cannot be added to obtain wall clock.

## Performance extension boundary

M7 owns admission, workload identity, supervision and the public engine registry. Worker experiments change only admitted concurrency and preserve the same ready tasks and dependencies. A scheduler experiment receives ready jobs, phase labels, dependencies, admission headroom and wait times, and returns priority within that admitted work. Keep the default policy and separate fingerprints for alternate priority, binaries, worker ceilings and numerical methods. Any future private executable is selected by reviewed server configuration, with SHA-256 of the actual executable bytes and model version in the run bindings.

Record enqueue, admission, dispatch, native start, exit and cleanup separately so offline replay can isolate queue delay from native time. Retain per-attempt process identity and work key, dependency and alias links, admitted memory and worker ceilings, peak measured host/process memory when available, and all missed or unavailable milestones. Keep command and mesh digests where available for comparisons of identical decks. A measurement sink, isolated scheduler or binary experiment is separate evidence from ordinary committed service delivery.

## Run the protocol example

From the repository root, send the JSON request to the stdlib-only [test double](test_double.py). Its stdout is the response with `--mode preview` (use [the preview request](preview-request.json)), `--mode result` or the default `--mode events` (JSON Lines). It contains no numerical solver, and accepts only the canonical example.

```powershell
Get-Content -Raw docs/studies/fw-integration/m7/contract/request.json | python docs/studies/fw-integration/m7/contract/test_double.py
```

See the [machine-readable schema](schema-v1.json), [request](request.json), [preview](preview.json), [trace](events.jsonl) and [committed result](response.json). Verify the snapshots and invariants with `python -m pytest tests/test_fw_routine_contract.py`.
