# Evaluating a fixed aircraft candidate

The SAE study lives in [designs/sae-adv-2027](../designs/sae-adv-2027/) and the hand-launched flying-wing study lives in [designs/flying-wing-1](../designs/flying-wing-1/). The Optimizer evaluates a named geometry revision and the current workbook. It saves the inputs' hashes, solver settings, per-case results and requirement evidence with each run. The study server uses MCP stdio.

## Start the server

From the Optimizer worktree, use the following command as the local MCP client's server command. Use absolute paths for the worktree, designs root and catalog when the client starts in another directory.

```sh
uv run --locked --extra mcp --extra cad python -m planeopt.mvp_server \
  --designs-root designs --catalog data/catalog
```

The CAD extra enables distances to supplied STEP skins and manufacturing fit checks. SAE R7 and R10 and the flying-wing trim, control and stability analyses use the external MIT AVL executable on the server's PATH. The [AVL setup](MVP_SPIKE_AVL.md) records the tested installation. A missing prerequisite appears on the affected check.

| Operation | Arguments | Result |
|---|---|---|
| `evaluate_candidate` | `design_folder`, `candidate_revision`, optional `light_revision`, `pitch_cross_check`, `cases`, `predicted_payload_lb`, `include_detail`, `compute` | Requirement verdicts, study measures, geometry evidence and the saved evaluation ID. The default cases come from the design workbook. Supply a payload prediction only for SAE, `light_revision` only for a full flying-wing export, and `pitch_cross_check` only for the flying-wing study. |
| `verify_finalist_export` | `design_folder`, `light_revision`, `full_revision` | Verified shared artifact digests and input bindings for this flying-wing finalist. A mismatch stops verification with the affected file or field named. `evaluate_candidate` makes the same check when given `light_revision`. |
| `compare_candidates` | `design_folder`, `evaluation_ids` for two or more distinct revisions | Matched requirements, study measures, pairwise comparisons, each candidate's export mode and open gaps, and an absolute path to the static HTML. |

A call with `{"design_folder":"sae-adv-2027","candidate_revision":"pending"}` exercises the checked-in workbook before geometry is available. The literal revision name `pending` is reserved for this operation. Every other name must identify an existing revision with a manifest. A misspelling produces an input error before a run is saved. For an issued revision, give its directory name and the prediction made before the run. The reply is a summary with the verdicts, the largest timings and the path of `runs/<run_id>/result.json`, which holds the full calculation. `include_detail: true` returns that whole record, which can exceed 1 MB. A comparison also replies with short requirement rows and the paths of its `result.json` and `comparison.html`. Its `candidates` list gives each candidate's `export_mode`, `finalist_match`, own `not_checked` gaps and a count of the operating points past the propeller data by check. Gaps shared by every candidate appear once under `not_checked`. Each MCP evaluation also saves the exact consumed workbook, intent, catalog and available candidate files in `runs/<run_id>/inputs/`. To replay it, copy that inputs directory to a new location and start the same server revision with its copied designs and catalog directories. A single selected mass case produces diagnostic results. A legal P1 requires both mass cases. Each comparison checks the intent, mass-case selection, atmosphere, runway friction, study speeds, catalog snapshot, model code and solver versions. A refused comparison names the settings that differ. Reevaluate older revisions under the same settings when these differ. Workbook installations can differ by candidate.

### Section lift slope in AVL

Every wing, tail and fin section in the AVL decks carries `CLAF` 1, for all aircraft. AeroSandbox would write `1 + 0.77 t/c`, which also moves the section's aerodynamic centre forward on our 12-panel lattice. To run AeroSandbox's rule as a sensitivity, start the server with `PLANEOPT_AVL_CLAF=thickness` in its environment. Any value other than `1` or `thickness` is refused.

Each run records the setting: evaluations and development screens under `provenance.model_settings.avl.claf`, the opt-in successor and routine engines under `bindings.solver.claf`. Runs with different settings cannot be compared with `compare_candidates`, and a routine run cannot continue from a parent with the other one. **A saved run without the field used AeroSandbox's rule.** [Verdicts under both settings](studies/claf-default/README.md)

### Choose the compute budget

The server starts in `--compute-mode all`. A solve may use every CPU available to the process. The number of simultaneous cases also depends on available memory and independent work. Current solver backends use the CPU. To reserve capacity for other applications, start the server with, for example, `--compute-mode custom --cpu-limit 4 --no-accelerators`.

To override the server setting for one call, pass `"compute": {"mode": "custom", "cpu_limit": 1, "use_accelerators": false}` or `"compute": {"mode": "all"}` to `evaluate_candidate`. The saved `result.json` records the requested setting, effective CPU limit, peak workers, native thread pools, accelerator use, cache hits and stage timings under `runtime`. Parallel tasks' times can overlap. To measure the 30-second goal, time the complete MCP request including report persistence. The benchmark starts a service and submits three fresh evaluations by default.

Evaluations run one at a time, each with the full CPU budget. A second call waits for the first and can be cancelled while it waits. The server keeps answering during an evaluation, with pauses while a CAD file is read. Cancelling a call or closing the connection stops its evaluation at the next solver stage, kills its case workers and AVL processes, and saves nothing. A cancelled comparison also stops and saves nothing. If the server itself is killed, its case workers end by themselves and remove their temporary files, and a server that starts at least an hour later removes the input snapshot it left. It takes only a snapshot whose owner's file lock has ended, so servers that share a temporary folder from separate containers leave each other's alone.

A dead process is never evidence. When a case worker dies, or AVL is killed, crashes, can't start or doesn't finish a state within its 60 s time limit, the evaluation stops with that reason and saves nothing. The usual cause is that the machine ran out of memory, so evaluate again with a lower `cpu_limit`. A timeout counts too, because AVL limits its own iterations and solves a state in about half a second. A state that AVL finishes without a solution is evidence and leaves its check open with `AVL found no solution for the state`. A flying-wing state that fails in a persistent AVL session, or takes over 45 s there, is first run again in a fresh process.

Restart the server after editing or updating the Optimizer. It compares the package's code and data files with the ones it started with at the start and end of every evaluation and refuses to save a result when they differ. The server also refuses to start with `PLANEOPT_PROPS_DIR` set, because the model digest in each record covers only the shipped propeller tables. Add a table to `src/planeopt/data/props` instead.

```sh
uv run --locked --extra mcp --extra cad python tools/benchmark_mvp.py \
  designs data/catalog flying-wing-1 REVISION timings.jsonl
```

## Hand-launch flying-wing study

The study sends its inputs to the installed AVL executable and the stock AeroSandbox solvers. The Optimizer prepares geometry, selects the prescribed cases, drives trim, checks the returned forces and moments, and schedules independent work within the chosen compute budget. The run records the selected AVL executable's SHA-256.

Call `evaluate_candidate` with `design_folder: flying-wing-1` and a revision from the [tailless bundle contract](FW_SPIKE.md). The workbook uses the `pack_forward` and `pack_aft` cases. Use `pending` to review the workbook before geometry arrives. The main flight day uses 0 °C and the warm day uses 20 °C at the same site elevation. The warm-day bare-wing stall prediction supplies P1 in m/s, with the first-stall station and low, expected and high estimates.

A comparison declares a lower-stall-speed winner only when both candidates have confirmed eligibility and their reported ranges establish the order. W10 remains open for the designer's hand-launch decision, whatever its screens show. The evaluation and comparison replies and the comparison page list each day's launch-speed, thrust-to-weight and climb screen with its status, value, limit and reason. Its climb screen solves a steady climb up to the intent's `climb_angle_max` of 15°. When full throttle leaves thrust over after drag and weight at that angle, the screen reports the climb at 15° as a lower bound, launch speed × sin 15°, and judges the criterion against it. The bound counts only when both the full-throttle trim at 15° and the steady 15° climb at reduced thrust stay within the elevon travel. Otherwise the climb stays open and names the deflection. A screened candidate with incomplete evidence or a selected subset of mass cases has a diagnostic P1. Full run details include the trim comparison, section loads, both flight days, installed propulsion gaps and the proposed CG window or its unresolved reason.

For a wing with tip fins, W4 derives one full-roll differential command. It takes the smallest available travel across both installed elevons, both roll directions and the ±2° band around every required signed AVL pitch trim. These cases cover forward CG at launch, both CGs at cruise and aft CG at fast speed, on both days with power off and on. For symmetric ±20° stops and a worst nominal trim of −5°, the command is 13° and the adverse elevon reaches −20° at the band edge. W4 reports the limiting case, elevon, direction, combined deflection and margin. W5 uses the same command as a bound when it directly tests roll at launch and during the CG search.

AVL trims must stay inside the linear model's validity range (designer ruling 2026-12-12). AVL is linear and inviscid, so it can converge far past stall: the MH45 test wing at 12 m/s trims CL 2.4 at 57° angle of attack with −32° elevon. A trim or lift-matched AVL state whose solved angle of attack exceeds ±20°, or whose solved elevon exceeds ±90°, is unresolved evidence that names the limiting value. It is never used as a number. A required case that cannot trim inside this range leaves W2, W3, W4 and W5 open and the CG search treats the station as unresolved. A believable trim that needs more than the installed travel still fails W3 or W4.

Search with `fw_export_candidate` in `mode: light`. `candidate.json` identifies `export_mode: light` and binds the workbook, catalog, definition, sections, controls, Converter files and `analysis.json` by SHA-256. Evaluate using that workbook and catalog, and re-export if either changes. The saved run includes the sampled panel segmentation, the spar screen and the estimated spar mass used for CG and inertia. W8, W9, skin fidelity and capped-fin manufacturing fit are open pending full CAD export. The comparison labels a light candidate and states that its recommended CG uses the section-estimated spar.

`fw_export_candidate` returns a job at once. Poll `fw_export_status` with its `job_id` until the state is `done`, `failed` or `cancelled`, and treat `queued` and `running` as still in progress. Full exports run one at a time per WingBuilder server. A waiting one reports `queued` with `waiting_for` and `queued_s`. Light exports start straight away. Pass `timeout_s` on full exports, for example 1800, so that a hung one can't block the queue. The limit counts from the export's start.

Export only shortlisted finalists in `mode: full` and evaluate each with the light revision it finalises as `light_revision`. The evaluation compares both exports before any solver runs and refuses a mismatch. The saved inputs then hold both revisions. `finalist_match` in the record and reply gives one of three states:

| `finalist_match` | When | Eligibility |
|---|---|---|
| `verified` | The named light revision shares the definition, sections, controls, Converter files, centre station, fin joint, elevons, study settings, stock, workbook and catalog. | Decided by the requirements |
| `not verified` | No `light_revision` was given and the design folder has light revisions. The reason lists up to ten of them and `light_revision_count` gives their number. | Held open by the `finalist_match` blocker |
| `no light revision` | The design folder has no light revision, or `light_revision: none` declares that this export was never searched light. | Decided by the requirements |

`none` is refused when a light revision in the folder has the same source revision, definition or sections.

For full exports, W8 and W9 report the original WingBuilder spar and installation-clearance results. Both require evidence bound to the candidate CAD and evaluation workbook. W9 also binds the installation catalog and applies the intent's propeller-disc clearance floor. Missing, stale or inconsistent check evidence leaves the requirement open. A failed physical check in current evidence produces a fail verdict. Missing or changed bytes for an advertised artifact stop evaluation with an input error.

### Screen a light revision and choose follow-up work

The five tools below apply to complete finned hand-launch light exports with full-geometry AVL pitch authority. They use all workbook cases and save their scoped evidence under `runs/<run_id>/result.json`. Use the actual revision directory and substitute the returned development run ID for `DEVELOPMENT_RUN_ID` in subsequent calls.

| MCP tool | Example arguments | What the call returns |
|---|---|---|
| `screen_candidate_cg` | `{"design_folder":"flying-wing-1","candidate_revision":"b06","check_stall":true}` | Warm expected power-off cruise W2 and W3 evidence across the installed grid, guard state, counts and a proposed sampled CG if one survives. |
| `screen_design` | `{"design_folder":"flying-wing-1","candidate_revision":"b06"}` | Initial development checks, coverage by category and available follow-ups. An optional `compare_to` shows comparable evidence from an earlier development run in the same design. |
| `get_evaluation` | `{"design_folder":"flying-wing-1","run_id":"DEVELOPMENT_RUN_ID"}` | Saved development evidence and parent links. |
| `list_investigations` | `{"design_folder":"flying-wing-1","run_id":"DEVELOPMENT_RUN_ID"}` | Concrete case IDs and prerequisites for follow-up selections, such as stall, trim, roll, cruise, launch or the CG grid. |
| `investigate` | `{"design_folder":"flying-wing-1","run_id":"DEVELOPMENT_RUN_ID","requests":[{"id":"stall","cases":["warm/low","warm/high"]}]}` | A child record with selected results, any required dependencies and links to earlier evidence. Use the exact IDs returned by `list_investigations`. |

By default, `screen_candidate_cg` leaves the stall guard unchecked. W2 and W3 results are conditional. With `check_stall: true`, it computes a fresh matching stall estimate and requires cruise speed strictly above it before admitting a station blocker or proposal. `screen_design` computes that same prerequisite within its request. An invalid or unavailable prerequisite leaves the speed-dependent conclusion inconclusive. A guarded `grid_blocked` result applies to the sampled stations. A `candidate` proposal identifies the station to investigate next.

The three compute calls accept `compute` and a positive finite `time_limit_s` that includes the shared queue, validation, worker cleanup and publication. Omitting the limit lets planned work continue through the 60-second performance goal. A cutoff after input validation can save completed rows with an inconclusive status and remaining work. A cutoff before validation returns without a run ID. In the [B06 cutoff replay](FW_SCREEN_RESULTS.md), an 8-second limit returned a saved incomplete development screen in about 7.08 seconds. Select remaining work explicitly. Saved read and list calls do no solver work.

Use `evaluate_candidate` with the screened light revision and all cases to verify the complete numerical study. For a finalist, export a separate full revision, name it as `candidate_revision`, pass the screened light revision as `light_revision`, and require `finalist_match.status = verified`. Full requirements and release evidence govern the decision. Screen and investigation IDs serve only as development records. [Reproduce the benchmarks](FW_RUNTIME_FIXTURES.md#standalone-cg-and-development-screens).

### Lifting-line pitch cross-check

For a wing with tip fins, full-geometry AVL decides W2, W3, the pitch input to W4, W5 and the recommended CG. The lifting line can repeat each reported pitch trim as a comparison: the full wing at 8 and 16 strips per section interval, and the bare main wing at 8. No verdict, margin, command, CG or library check reads the result, and on a real wing it takes most of the solver time. `pitch_cross_check` sets whether it runs (designer ruling, 2026-12-12):

| Value | Light export | Full export |
|---|---|---|
| `auto` (default) | Skipped | Runs |
| `on` | Runs | Runs |
| `off` | Skipped | Skipped |

Any other value is refused. A wing without tip fins has no AVL pitch authority. Its W2 to W5 verdicts need the lifting line, so it always runs, whatever the setting.

The record and reply state the decision under `pitch_cross_check`, with the `requested` value, the `effective` one (`on` or `off`) and the `reason`. They also state the outcome, and so does the comparison page for each candidate, including one saved before the setting existed. `resolved_trims` counts the pitch trims AVL resolved, `attempted_trims` those the lifting line was run on and `valid_trims` those where both full-wing meshes resolved. `result` says the same in words, and `status` is one of:

| `status` | Meaning |
|---|---|
| `resolved` | Every attempted trim has a valid comparison |
| `partly resolved` | Some attempted trims have one |
| `unresolved` | It ran, but no trim has one, so it says nothing about AVL's trims |
| `not run` | The setting skipped it, or no pitch trim was resolved |

A valid comparison can still disagree with AVL. The `ll_full` entry of each trim holds the differences. After a skip, `tracked.pitch_authority.lifting_line` reads `not run` with the reason, and so do the `ll_full` and `ll_main` entries of every resolved trim. After a run it holds the `result` sentence. The setting is not a comparison condition, so a run with the cross-check compares normally with one without it. To replay a run that did not use `auto`, pass its `requested` value again.

### Power-set rules in the intent

These optional keys sit under `configuration` in `intent.yaml`. The evaluator checks them before any solve.

| Key | Value | Effect |
|---|---|---|
| `allowed_motors` | Nonempty list of catalog motor IDs | Refuses a workbook whose motor is another catalog motor. Without the key any catalog motor is accepted. |
| `folding_propellers_only` | `true` or `false` (default) | `true` refuses a propeller whose catalog entry lacks `folding: true`. |
| `propeller_table_above_range` | `refuse` (default) or `hold_top_re` | Sets how points above a propeller table's overall RPM or Reynolds range are treated. `refuse` leaves the check open unless a current, power or RPM limit binds inside the range. `hold_top_re` holds Ct and Cp at the table's top Reynolds number. The advance-ratio range is strict under both. |

A broken rule, an unknown policy or a malformed value stops the evaluation with an input error that names the key or part. A part missing from the catalog leaves the dependent checks open instead.

With `hold_top_re`, every operating point carries a `propeller_table` label. Its `status` compares the point with the runs measured at its condition, named in `data`: static runs at J = 0 and wind-tunnel runs in forward flight. A UIUC table's static runs often reach a higher RPM than its wind-tunnel runs, so a point can lie inside the table but past the measurements.

- `measured`: inside those runs' advance ratios and Reynolds numbers, the two quantities Ct and Cp depend on.
- `extrapolated`: inside the table's overall range but outside those runs. Ct and Cp follow the table's fit. Slow forward flight below the wind-tunnel runs' lowest advance ratio counts here, and its `basis` says the point lies between the static and wind-tunnel runs.
- `held`: above the overall range, with Ct and Cp held. `coefficient_rpm` and `coefficient_re_75` state where they were read.
- `computed`: inside an APC table, which is simulation output.

`rpm_beyond_data`, `re_beyond_data` and `j_beyond_data` give the distance past those runs, or past an APC table's simulated range, negative below the slowest one. `data_rpm_max` and `data_re_max` give the top of that range. They are null when the table does not record the runs separately. RPM is reported for reference and does not decide the status. A check that read an extrapolated or held point, directly or through a powered trim, lists it under `propeller_table_held` with its case, status and distance. `tracked.propeller_table_hold` collects those lists by check, including the recommended CG, and `not_checked` names the checks. The default `refuse` policy adds no labels. Its forward-flight points can still follow the fit past the wind-tunnel runs.

Some makers rate a motor for a limited time. When its catalog entry sets `continuous_rating_duration_s`, each operating point carries a `motor_rating` with that duration, and `not_checked` states that the current and power limits are not continuous ratings. A motor whose bench propeller isn't in the catalog can carry an effective resistance fitted from the ESC input instead of a `static_test`. Set its `effective_voltage_ratio` to 1 so the flight ESC's loss isn't counted twice. [Worked example](MVP_POWER_CALIBRATION.md#t-motor-mn2806-evo-kv650-effective-resistance) A required catalog rating that is missing or null leaves the power checks open and names the field. So does an explicit null in a fitted `effective_voltage_ratio`, `thrust_ratio` or `torque_ratio`. Only an absent key takes the default of 1, and a propeller then reads `uncalibrated`.

## Geometry and evidence

For printed LW-PLA outer panels with comparable construction, apply the [UTAT outer-panel mass preset](UTAT_LWPLA_OUTER_PANEL.md) to the intended surface component in the design workbook; for regular-PLA panels, the provisional [FW1 regular-PLA preset](evidence/fw1-regular-pla-slice/README.md) `fw1-regular-pla-outer-panel-v1`. The evaluation uses the literal rates and source saved in that workbook.

Put the immutable export in `geometry/<candidate_revision>/`. The version-1 reader is on the Optimizer side. The WingBuilder service can supply its native export through a future adapter. The archived geometry probe demonstrates the section format on actual WingBuilder sources. [Exporter and source pins](../tools/mvp_geometry_spike.py)

- `candidate.json` supplies `schema_version: 1`, `revision` equal to the directory name, `source_revision`, `sections_sha256`, `wing_key`, `tail_key`, `tail_type` and `datum_offset_xyz_m`. The offset translates both sampled surfaces into the workbook's centreline datum. The SAE study locks a V-tail. A conventional tail can still be evaluated as a diagnostic fixture.
- `sections.json` maps each selected surface key to ordered `[guide_station_mm, section]` pairs. A section supplies `le_mm`, `chord_mm`, normalized `chord_axis` and `up_axis`, the normalized closed airfoil contour `profile`, and optional `hinge_fraction`. An active hinge belongs to the interval starting at that station. These centreline-rooted half-surfaces mirror about the aircraft datum. WingBuilder native axes are −X outboard, +Y up, +Z forward.
- An optional `step_sha256` map in the manifest binds `wing.step` and `tail.step` independently. Supply each half-surface in its original WingBuilder coordinates and millimetres. The reader measures the nearest skin distance at 21 chord points per side and two intervals between adjacent sampled sections. It records the maximum, the guide station, the point count and a separate corresponding-rib error. Without the skin it records the sampling resolution and the missing measurement.
- `mass_geometry` supplies `stations_xyz_m` by workbook geometry key, `spar_lengths_m` for installed lengths including overlaps, `spar_stock_ids`, and `spar_linear_mass_kg_m` with low, expected and high rates. The workbook's fixed installations with blank poses need their measured or estimated xyz stations. A known total mass with unknown CG remains distinguishable in the result.
- `study` records the selected `cruise_speed_ms`, `fast_speed_ms`, optional `climb_speed_ms`, `approach_s` and `liftoff_pitch_deg`. Record the reasons for these choices in the design record. The liftoff attitude is a declared bound for checking the thrust line from ground pitch through liftoff. The ground roll model rotates instantly at the liftoff-to-stall speed ratio in the intent.
- For R8, `spar.json` is a reference with `source_revision`, `sections_sha256` and `artifact_sha256` of the original `spar-result.json`. The original checker output must identify `producer: WingBuilder`, the same source revision and section digest, and boolean `checks` for `straight`, `through_all_joints`, `tip_engagement`, `wall_clearance` and `print_height`. Its `spars` entries for `wing_spar` and `tail_spar` identify `stock` and `installed_length_m` as used in the mass model. This is the Optimizer's evidence reader. A future WingBuilder export needs verification against its actual checker before the trial.

## Reading a comparison

Read the musts and their governing conditions alongside the payload. The physical sweeps can run for several minutes or longer. Allow the MCP client enough time to receive the result. A complete P1 identifies the weight cap or limiting must. The low and high values vary estimated inputs one at a time, with mass and its CG moving together. Every component-mass edge uses its own legal payload. A mass case whose empty aircraft already exceeds the cap cannot establish P1.

The first passing-to-failing bracket sets the reported boundary. The scan records any failure below the selected payload and any return to passing after a failure. An unassessed sample before or within the first passing interval prevents an upper bound from being established. The P1 summary and comparison show the expected scan evidence and any affected edge, labeled by its varied input and level. The HTML uses pounds throughout the payload row.

The density-altitude plot marks the all-musts design-day P1 separately from the payload curve that checks the legal cap, fixed eligibility and runway performance, including takeoff power and current at each plotted altitude. The plot also shows the uncapped runway-limited all-up mass. A gap marks an unresolved result or an altitude without a runway-only payload evaluation. The cold-day loaded flight uses the design-day P1, or its diagnostic payload when P1 is unresolved. R11 applies on the design day.

When several cases can govern a requirement, the worst verdict takes precedence. From worst to best the order is fails, did not converge, cannot assess, then passes. Within that verdict, if every row has a measured margin in the same units and any fractional margin is missing, the smallest measured margin governs. Otherwise only rows with fractional margins compete and the smallest fractional margin governs. A tie or an absence of comparable margins retains the first row in evaluation order. Assumed model-error bands also apply to must verdicts.

The planform uses the evaluated geometry. The spanwise loading chart shows the loaded design-day lifting-line distribution at first section stall, with each strip's NeuralFoil maximum. The maximum-lift band is ±10% around the critical-section estimate. Trim and held-trim derivative samples above aircraft CL 0.85 are conditional. A reliable nose-down starting moment can fail rotation directly. A positive starting moment also needs a liftoff demand within the reliability limit. [Stall-model evidence](MVP_1_AERO.md)

The catalog supplies the bare mass range for each identified catalog component. The workbook's installation allowance is added to that range, and a measured installed mass takes precedence. The result lists differing workbook and catalog ranges in `catalog_mass_differences`.

Ground support checks the CG against both longitudinal contacts. It compares the tip-back angle for a tricycle or nose-over angle for a taildragger at the mains to the intent minimum (draft 8°), the magnitude of the liftoff attitude and the rotation from the ground attitude. It enforces the largest of these bounds. The current model assumes a centred installation for this longitudinal check. The four-minute energy sum includes avionics and BEC load at the pack bus (draft 3/5/7 W) and internal pack losses. A 15° commanded climb-angle ceiling keeps the level-drag approximation within its declared screening envelope. Rated thrust is evaluated at reduced throttle when part limits bind. The recorded range for pack open-circuit voltage is 14.8–16.8 V. The catalogued ESCs have no published peak duration and use their continuous rating. [Calibration and manufacturer sources](MVP_POWER_CALIBRATION.md)

An expected payload is comparable only with enough evidence. Overlapping intervals have no declared winner. The report gives the sampled input levels that reverse the expected order where both runs supplied evidence. The design record and catalog still require the designer's choices before an SAE trial can claim a payload.

## Run the archived two-candidate demonstration

The demo samples a plain taper and Wing B's continuous winglet from pinned WingBuilder and Airfoil Converter revisions. It copies the SAE workbook and intent into a new output directory, calls both MCP operations and prints the comparison HTML path.

```sh
uv run --locked --extra mcp --extra cad python tools/mvp_compare_archives.py \
  --wingbuilder ~/repos/Wing-Builder --converter ~/repos/Airfoil-Converter \
  --output ~/mvp-reports/archive-comparison
```

The November 28 MCP round trip measured a maximum skin distance of **0.000000223 mm** over 2,255 samples on the plain wing and **1.016 mm** over 4,715 samples on Wing B. The corresponding-rib error on Wing B was 3.239 mm. Both runs persisted their source inputs. The comparison showed both planforms and left the payload ranking unresolved because propulsion approval and installation evidence were missing.

Both archives have a conventional horizontal tail. They exercise STEP fidelity, planform reporting and missing-evidence handling. The SAE payload trial needs an issued V-tail revision, candidate-specific spar evidence, completed installations, and the designer's catalog and P1 decisions. The [pre-trial hand budget](../designs/sae-adv-2027/DESIGN_RECORD.md) records the first prediction and proposed airfoils.

| Acceptance check | Evidence |
|---|---|
| Winglet and plain geometry reach the comparison | The demo evaluates both source revisions through stdio and records maximum skin distance, sample count and corresponding-rib error. |
| Payload station and thrust height affect trim | [Powered flight regressions](../tests/test_mvp_flight.py) move a fixed mass and independently check thrust times vertical arm. They also exercise a forward-CG rotation failure, a section-stall diagnostic, mission energy and the 0.7-liftoff-speed hand estimate of ground roll. |
| Aileron signs and V-tail mixing follow installed travel | [AVL regressions](../tests/test_mvp_controls.py) exercise both roll directions, both sideslip directions and a combined-command travel exceedance. |
| Payload and runway margin remain distinguishable | [Study regressions](../tests/test_mvp_study.py) exercise disconnected passing payload intervals, a named extreme, the separate uncapped runway mass, CG endpoint selection and cold-day evidence. |
| Comparison evidence is reproducible | [Service regressions](../tests/test_mvp_service.py) exercise real stdio, incomplete inputs, replay snapshots, original spar verdicts, matched conditions and ranking reversals. |
