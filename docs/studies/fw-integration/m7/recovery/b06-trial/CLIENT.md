# Installed B06 client

`planeopt-fw` is included in the trial wheel. Launch it from the installed Linux environment, including inside the default WSL distribution, with the admitted runtime and native paths. The client launches its own isolated normal MCP stdio server for each invocation. The example keeps `fw-successor-routine-v1` explicit and enables only `stock-direct-v2` when selected. Use `stock-direct-v1` explicitly for the reference. For legacy, return to the existing `screen_design` entry point and omit `engine` and `configuration` or set `engine` to `legacy`.

Use the bounded scope, approved storage and separately verified process containment from the [trial plan](SCOPE.md). The installed client checks and waits for its directly owned server. The separate operator verifies the rest of the cgroup and the original holder through cleanup.

```bash
mkdir -p ./receipts
client=("$trial_venv/bin/planeopt-fw"
  --designs-root "$b06_example/designs" --catalog "$b06_example/catalog"
  --design-folder flying-wing-1 --avl "$stock_avl"
  --flow5 "$flow5_worker" --flow5-lib "$flow5_io" --flow5-lib "$flow5_library"
  --flow5-lib "$xfoil_library" --cpu-limit 8)
parent=(--configuration stock-direct-v2 --revision b06 --mission "$b06_example/mission/b06.json")
"${client[@]}" preview "${parent[@]}" --output ./receipts/b06-v2-preview
"${client[@]}" run "${parent[@]}" --preview-receipt ./receipts/b06-v2-preview --output ./receipts/b06-v2-run
```

Each `--output` names a fresh directory under an existing parent. Review `response.json` after `preview` for the revision, configuration, installation, case roster, work bounds and resources. `run` authenticates the earlier preview and requests a fresh preview from the actual server before dispatch. A changed response leaves `preview_mismatch` and saves both preview observations for review. Keep the admitted public source and deployed files sealed through the ordinary call. The service independently rechecks its snapshot and binaries.

For the edited arm use revision `b06m7`, its own mission file and fresh preview and run directories. For the reference arm select `stock-direct-v1` and keep the same B06 mission, limits and dependencies. Run the installed comparison against the two independent v2 runs. The original B06 result remains available for a targeted recheck.

```bash
"${client[@]}" investigations --configuration stock-direct-v2 --run-id "$parent_run" \
  --output ./receipts/b06-investigations
"${client[@]}" recheck --configuration stock-direct-v2 --run-id "$parent_run" \
  --investigation "$investigation" --case "$case" --output ./receipts/b06-recheck
```

Pick the case and investigation IDs from the returned `investigations` before submitting a recheck. A recheck saves a child of the selected parent, with its own run ID. Its installed response reports the child binding.

Use Ctrl+C in the attached Linux terminal for cooperative cancellation. An operator can signal the verified Linux client with SIGINT if the launcher handles terminal input separately. The client opens a separate session for its server so Ctrl+C reaches the MCP client, which sends `notifications/cancelled` for the actual pending request. Preserve cancellation, timeout or late-reply receipts and original run directories. A late verified commit is reported separately in the cancellation or timeout receipt. Wait for verified process closure before releasing the reservation or starting another request.

`events.jsonl` records the received progress, including CG observations and retractions. `receipt.json` records the ordinary reply clock, original server wait, saved index digest and output hashes. The delivery clock in `delivery.json` runs from the first timed MCP submission through the durably published client receipt, including the fresh pre-submit preview, native work, client cleanup and receipt publication. Record the complete CG receipt from the original progress and time the saved reader and Plane UI separately. A `committed` receipt can identify a partial result. Review the saved response's status and coverage before using the result. The full saved-tree inventory and flush still run as separate measured postchecks.

The ceiling is 5,100 seconds for the service, 5,400 seconds from submission through client receipt and 180 seconds for cooperative server cleanup. The separate operator retains the registered transport and escalation limits. A missed receipt ceiling is recorded in `delivery.json` and exits nonzero. Keep the five-minute delivery and 90-second complete-CG goals separate from those safeguards.
