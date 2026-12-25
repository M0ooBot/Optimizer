# Flying-wing routine service

For the [FW1 B walkthrough](studies/fw-integration/m7/recovery/b06-trial/README.md), use the corrected trial wheel and the explicit stock-direct-v2 configuration. The walkthrough covers the editable example, saved Plane UI results, installed comparison and measured slowdown on B06. Legacy remains the default.

Use the opt-in `fw-successor-routine-v1` engine with the `stock-direct-v1` configuration to screen an authenticated WingBuilder light export. The stock method uses direct AVL points across the applicable CG, powered and signed roll cases. It produces development evidence. The full evaluator still governs verification, eligibility and ranking. [Versioned MCP contract](studies/fw-integration/m7/contract/CONTRACT-v1.md)

## Install and configure

Use a Python 3.12 or newer environment and the reviewed Optimizer wheel with its `mcp` extra. `WHEEL` is the absolute wheel path and `SERVICE_ENV` is the target virtual environment.

```bash
python3.12 -m venv "$SERVICE_ENV"
SERVER_PYTHON="$SERVICE_ENV/bin/python"
"$SERVER_PYTHON" -m pip install "${WHEEL}[mcp]"
```

Configure the MCP client to start the installed module over stdio. Use absolute paths. `DESIGNS` contains the design directories and their exported revisions, and `CATALOG` is the matching component catalog.

```bash
"$SERVER_PYTHON" -m planeopt.mvp_server \
  --designs-root "$DESIGNS" --catalog "$CATALOG" --routine-avl "$STOCK_AVL"
```

Native execution uses Linux or WSL and an operator-reviewed stock AVL executable. The server checks its SHA-256 against the built-in pin or an operator-supplied `--routine-avl-sha256`. Both `--cpu-limit` and `--no-accelerators` require `--compute-mode custom`. Solver-free preview and saved reads can run without native bindings. Optional flow5 needs a qualified worker via `--routine-flow5` and all three pinned libraries via repeated `--routine-flow5-lib`. Its deck translation must also qualify for the bound geometry. Low-speed VSM evidence requires the qualified Python dependency. Known geometry and method gaps are reported in the preview. [Pinned VSM install commands](studies/fw-integration/m2/vsm.md#cost-and-replay)

The AVL decks carry `CLAF` 1 on every section. Set `PLANEOPT_AVL_CLAF=thickness` in the server's environment to restore AeroSandbox's thickness rule, which every routine run before 25 December 2026 used. The setting is part of the configuration fingerprint. [Details](MVP_USAGE.md#section-lift-slope-in-avl)

## Preview and screen

Call `screen_design` with `design_folder`, the exact `candidate_revision`, `engine: "fw-successor-routine-v1"`, `configuration: "stock-direct-v1"` and `preview: true`. Use `mission_declaration` with schema `fw-routine-declaration-v1` and the same `revision` to declare condition speeds with their source and rationale. Launch points also need stable, unique IDs. Bound export speeds apply when cruise or fast is omitted. Conflicting overrides are invalid. Missing required conditions appear as gaps and absent optional phases create no work.

Check the preview's authenticated revision, configuration, plan fingerprint, effective resource limits, opening cases, work bounds, requirement coverage and gaps. Send the same request with `preview` omitted or set to `false` to run it. Compare the returned fingerprint with the preview when inputs, method bindings and effective limits match. If using `time_limit_s`, allow for queue time, cleanup and publication.

For an installed-wheel example, stage the public bundles from their pinned Git revisions with `"$SERVER_PYTHON" tools/fw_m7_workflow.py stage "$STAGED"` and use `"$STAGED/b06/designs"` and `"$STAGED/b06/catalog"` for the roots. In WSL with a Windows-linked worktree, add `--git git.exe` before `stage`. Keep the client's `--source` unset so the server loads from the wheel. Use a fresh output path for each call and a writable disk-backed `TMPDIR` if needed. [B06 preview request](studies/fw-integration/m7/workflow/requests/b06-preview.json), [B06 screen request](studies/fw-integration/m7/workflow/requests/b06-screen.json), [authenticated geometry rebind](studies/fw-integration/m7/workflow/rebind-b06.md)

```bash
REQUESTS=docs/studies/fw-integration/m7/workflow/requests
run_request() {
  "$SERVER_PYTHON" tools/fw_m7_client.py \
    --server-python "$SERVER_PYTHON" --designs-root "$DESIGNS" --catalog "$CATALOG" \
    --avl "$STOCK_AVL" --request "$REQUESTS/$1.json" --output "$OUT/$1"
}
run_request b06-preview
```

Inspect `"$OUT/b06-preview/response.json"` before calling `run_request b06-screen`. The client timeout `--client-timeout-s` controls how long the client waits for MCP and is independent of the service deadline. If configured, pass flow5 paths as `--flow5` and repeated `--flow5-lib`. A reviewed dependency source outside the server environment can be supplied with repeated `--dependency-root`. The client records `request.json`, `response.json`, `events.jsonl`, `receipt.json` and `server.log`.

For a shape change, authenticate a new export and preview and screen it separately under the same method and comparable conditions. The B06 and b06m7 request pairs illustrate this. `compare_to` adds display context. The study tool `tools/fw_m7_compare.py shape BEFORE AFTER OUTPUT.json` compares the two saved results or client receipt directories. Historical benchmark comparisons live separately in the study. [b06m7 preview request](studies/fw-integration/m7/workflow/requests/b06m7-preview.json), [b06m7 screen request](studies/fw-integration/m7/workflow/requests/b06m7-screen.json), [M7 study status](studies/fw-integration/m7/STATUS.md)

## Public recovery experiments

Operators can enable `stock-direct-v2`, `stock-powered-v2`, `stock-roll-v2` or `stock-reduced-v2` with repeated `--routine-experiment ID` flags. Submit the exact enabled ID as `configuration` under the same `fw-successor-routine-v1` engine. These experimental methods are unqualified. Preview each configuration separately and retain its method and plan fingerprints. Legacy remains the default. [Recovery methods, launch example and offline schema validation](studies/fw-integration/m7/recovery/EXPERIMENTS-v2.md)

## Read progress and saved evidence

Supply an MCP progress token to receive `fw-routine-event-v1` messages. Read observations with their source IDs and provisional status and apply any later retractions. The counters distinguish logical cases, native processes and native operating points. `committed` follows cleanup and publication. A `completed` result can contain explicit support gaps. A `partial` result identifies its cutoff and omitted work. Preview, an unstarted request, hard cancellation before commit and failed publication yield no new saved run.

Start with `get_evaluation` and `list_results` using the design folder and saved `run_id`. Use a `case_id` for a logical condition, the returned evidence ID for its arrays and the indexed artifact ID for raw output. Attempt and work IDs link the trace to native work. Check units, reference axes, support and source links before comparing values. Keep native aerodynamic values and installed thrust, force, moment and electrical power on their recorded bases. [Saved reader commands](FW_SAVED_READER.md), [Plane UI compatibility](studies/fw-integration/m6/README.md)

To reopen after a restart, keep the whole `<design>/runs/<run_id>/` directory, including its input snapshot and evidence objects. Start a fresh server with the same design root and open the same run ID, or read the record directly from the installed wheel in a fresh Python process. Reads use the saved evidence. To return to the previous path for future screens, omit the routine fields and use the default `legacy` engine. `fw-successor-m1` remains available explicitly for its single-case control. Saved records remain readable by run ID across engine selections. [Offline replay example](studies/fw-integration/m7/workflow/cutoff/reader-cutoff.md#replay-with-the-installed-wheel)

## Investigate a saved run

Call `list_investigations` with `design_folder` and the parent `run_id`. Choose exact investigation and case IDs from that response. Submit `investigate` with the same folder, parent ID, explicit matching engine and configuration, and a `requests` list of objects, each with `id` and a nonempty `cases` list. The child inherits the bound revision and mission, runs the selected work and necessary prerequisites, and cites the unchanged parent. If the source revision or required bindings changed, screen the updated export instead.

## Installation limits

This routine supports a finned flying wing with signed elevons, fixed tip fins below 90° cant and a supported centreline pusher. Read the recorded motor, thrust point and propeller disc stations, possible interference and cutout uncertainty on the uncut geometry. For FW1 B, overlap alone does not exclude a candidate. Keep W9 open until final CAD checks both the motor and disc cutouts and verifies 15 mm disc clearance after cutting. Direct AVL uses attached-flow assumptions. Bare neutral VSM and qualified flow5 are limited diagnostics. Use their support and gap records when judging coverage.
