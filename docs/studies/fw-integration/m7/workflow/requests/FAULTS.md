# Public B06 fault check

Run the solver-free arm with the installed M7 wheel interpreter, its reviewed dependencies and a fresh output directory. The driver copies only the authenticated B06 inputs and any named saved runs. It writes each MCP request, response and client event stream beside the case summary.

```sh
export TMPDIR="$HOME/fw-m7-coord/tmp"
"$qa_python" -B tools/fw_m7_faults.py \
  --server-python "$wheel_python" --dependency-root "$qa_site" --dependency-root "$vsm_root" \
  --designs-root "$stage/designs" --catalog "$stage/catalog" \
  --request docs/studies/fw-integration/m7/workflow/requests/b06-screen.json \
  --output "$fresh_output"
```

The default arm checks preview, denied selectors, deterministic memory exhaustion and an input edit after the bound plan. It requires zero native starts and preserves the source export. Supply `--parent ROUTINE_ID`, `--legacy-run LEGACY_ID` and `--m1-run M1_ID` when the stage owns those same-folder records. Their probes cover mixed invalid selection, simultaneous reads and engine mismatch in both directions. Missing arms appear as skipped.

Use the exact wheel and binary options bound to the routine parent for its child. The native fault arm also requires `--execute-native --reservation "$lock" --reservation-owner "$owner"`. On WSL with Windows worktree metadata add `--git git.exe`. This arm repeats a real selected case once despite duplicate input, then exercises deliberate stop and hard cancellation on the copied input. The deliberate stop uses an operator signal wired to the existing stop event through the fault supervisor. The hard cancellation sends an MCP notification and requires its specific protocol acknowledgement, a subsequent successful queue probe and no surviving owned native process. A restarted MCP server reopens the saved runs and the original saved files are checked byte for byte. Keep the standard deadline receipt separate from the deliberate operator stop.

The archived same-folder legacy and M1 selectors are available as [legacy screen](b06-legacy.json) and [M1 screen](b06-m1.json). The [90-second cutoff request](b06-cutoff.json) uses the ordinary stock direct entry point and has no fault supervisor hooks.
