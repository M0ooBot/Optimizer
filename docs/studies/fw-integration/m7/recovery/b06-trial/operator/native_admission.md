# Admit the installed B06 runs

Use A's original holder and the reviewed operation guard. Each loader, preview, cancellation or solve operation needs its own approved guard window, fresh ext4 scratch and output, original wait and independent closure. Keep the admitted path, input and receipt identities in the private record. [Guarded launch](README.md) · [Bounded trial scope](../SCOPE.md)

## Preserve the input binding

Use the verified replayed example and a fresh private ext4 parent with separate directories for receipts, manifests and runtime scratch. Preserve the verified editable example and original archived results. Verify the copied example with the shipped `verify_example.py` before sealing it. Create `designs/flying-wing-1/runs` with mode `0700` before sealing the source files. Reject all links and special objects in the source tree. Remove write permission from the source files and directories, keeping the dedicated `runs` directory writable. The operation should start with an empty `runs` directory. Capture a sorted per-file SHA-256 inventory in the disjoint private manifest directory.

```bash
RUNS="$EXAMPLE/designs/flying-wing-1/runs"
install -d -m 700 "$RUNS"
test -z "$(find "$EXAMPLE" -path "$RUNS" -prune -o ! -type f ! -type d -print -quit)"
test -z "$(find "$RUNS" -mindepth 1 -print -quit)"
find "$EXAMPLE" -path "$RUNS" -prune -o -type f -exec chmod a-w {} +
find "$EXAMPLE" -path "$RUNS" -prune -o -type d -exec chmod a-w {} +
(
  cd "$EXAMPLE"
  find . -path './designs/flying-wing-1/runs' -prune -o -type f -print0 |
    sort -z | xargs -0 sha256sum
) > "$INPUT_MANIFEST"
```

Run `sha256sum --check "$INPUT_MANIFEST"` from the sealed example directory, and check its source roster and modes again before the approved preview, immediately before each dispatch and after the reader phases. Bind the manifest digest with the preview and confirm the paths are unchanged. Writability controls are supplemental to the sealed hashes and original holder. The same example root can hold independent runs sequentially under unique IDs.

## Check the effective native deployment

Stage the raw Git blob of the original `stock/preflight.py` and check its SHA-256 in the new loader operator. The installed environment supplies its own AVL 3.52 and the three original directories in the exact worker order. The checker uses loader trace mode to reconstruct both normalized dependency maps and their hashes. Retain the observed maps if they differ from stock. No numerical solver process is required.

```bash
LIBS=(--flow5-lib "$FLOW5_ROOT/flow5-io-lib/libflow5-io-lib.so.1"
      --flow5-lib "$FLOW5_ROOT/flow5-lib/libflow5-lib.so.1"
      --flow5-lib "$FLOW5_ROOT/XFoil-lib/libXFoil.so.1")
FLOW5_WORKER="$FLOW5_ROOT/worker/fw2_flow5_worker"
ARGV=("$TRIAL_VENV/bin/python" -I -B "$OPERATOR/verify_loader.py"
      --stock-preflight "$STOCK_PREFLIGHT" --model-sha256 "$MODEL_SHA256" --avl "$STOCK_AVL" --flow5 "$FLOW5_WORKER"
      "${LIBS[@]}" --output "$LOADER_RECEIPT")
```

Expected loader SHA-256 is `fcba03dd787cec18b392b59ca1c9bde9e0dcb92af7f7cb93083f10c7a006d89f` with 10 AVL and 122 Flow5 entries. A mismatch holds dispatch pending review. Record the scope, stock executable and loaded library checks. No previously observed loader result authorizes a new deployment.

## Prepare the three previews and ordinary calls

Use the guarded launcher separately for each operation. `RECEIPTS` names an existing private ext4 directory outside the example. Reuse the snapshot and runtime only after each fresh admission. Set the revision and configuration pair to `b06 stock-direct-v1`, `b06 stock-direct-v2`, then `b06m7 stock-direct-v2`.

```bash
client=("$TRIAL_VENV/bin/planeopt-fw" --designs-root "$EXAMPLE/designs"
        --catalog "$EXAMPLE/catalog" --design-folder flying-wing-1 --cpu-limit 8
        --avl "$STOCK_AVL" --flow5 "$FLOW5_WORKER" "${LIBS[@]}")
arm=(--revision "$REVISION" --configuration "$CONFIGURATION" --mission "$EXAMPLE/mission/$REVISION.json")
base="$RECEIPTS/$REVISION-$CONFIGURATION"
ARGV=("${client[@]}" preview "${arm[@]}" --output "$base-preview")
# For the separate ordinary admission:
ARGV=("${client[@]}" run "${arm[@]}" --preview-receipt "$base-preview" --output "$base-screen")
```

Review each standalone preview before accepting the ordinary call. Bind `receipt.json`, `delivery.json`, the event stream, source seal and installed model. Confirm the requested engine, configuration and revision, the admitted 8 CPU slots, 5 workers, 12,288 MiB including 384 MiB coordination, one math thread, the exact mission declaration and static stock work. The historical B06 bounds were 159 logical roles, 141 dispatches and 1,452 native starts and points. Re-derive these bounds and the 17 discrete CG choices for the actual previews. Check both Flow5 contour exclusions and the separately supported VSM diagnostic, and require zero dispatch and native starts in the preview evidence. Record any material drift before ordinary admission.

The first held B06 v1 run `fw_routine-a8306bce14124362a4e104ef5e67ce2d` published with `0775` directories and a `0664` result index. The stock verifier stopped on group-write permissions before fsync. Preserve its original bytes, modes, failed verifier receipt and clear process closure. The separate ordinary reply framing failure still leaves the original delivery held.

For refreshed previews, the disposable cancellation control and all future matching mission arms, set `--property=UMask=0077` on the transient systemd service. The outer shell still uses `umask 077` for its own files. The dispatch gate verifies `Umask: 0077` in `/proc/self/status` on CPUs 0–7 before executing the operation guard in the same process. Retain the actual mask line in `attached.log` and the expected value in `dispatch-private.json`. Keep this launch policy identical across timing arms. This changes the saved file permissions and evidence setup for future runs. The previously held run supplies context for its original setup. [Guarded inheritance control](README.md#private-creation-mask-control)

The real client runs another preview in the same server before dispatch and stops on drift. Clock the ordinary workflow from the client's timed submission, including that precheck. Keep all attempts and durable client receipts. Verify and inventory the full saved trees after the timed evaluation, then retain separate UI opening, CG and export checks. A passing preview alone supplies no solver result.

## Verify cooperative cancellation before dispatching a mission

Use a separate disposable copy of the sealed example and its own empty writable `runs` directory. Stage the reviewed `cancellation_control.py` outside the installed package with two unused marker paths under a private ext4 control parent. The wrapper still runs the installed client and actual MCP service. In that one server process it substitutes a 45-second readiness barrier immediately before `_execute` and blocks external process starts. The test cannot run native work. A separate frozen synthetic fixture covers a late committed reply. This control exercises the real cancellation handoff without asserting in-flight worker or solver drain.

Set `CONTROL` to the disjoint empty control root, `CONTROL_EXAMPLE` to its verified example, and `READY` and `ACCEPTED` to fresh marker files at the same level. Set MODEL_SHA256 to the installed model from the approved build. Keep the staged wrapper, model pin and both marker paths identical across the two isolated calls. Typical phase limits are a separately approved 180-second window and a 4,096 MiB claim. The client uses smaller positive time limits for the disposable control.

```bash
control=("$TRIAL_VENV/bin/python" -I -B "$OPERATOR/cancellation_control.py" client "$MODEL_SHA256" "$READY" "$ACCEPTED")
control_options=(--designs-root "$CONTROL_EXAMPLE/designs" --catalog "$CONTROL_EXAMPLE/catalog"
         --design-folder flying-wing-1 --cpu-limit 8 --revision b06 --configuration stock-direct-v2
         --mission "$CONTROL_EXAMPLE/mission/b06.json" --avl "$STOCK_AVL" --flow5 "$FLOW5_WORKER"
         "${LIBS[@]}" --startup-timeout-s 60 --work-timeout-s 90 --receipt-timeout-s 150)
ARGV=("${control[@]}" preview "${control_options[@]}" --output "$CONTROL/preview")
# For the separate cancellation admission:
ARGV=("${control[@]}" run "${control_options[@]}" --preview-receipt "$CONTROL/preview" --output "$CONTROL/cancel")
```

Wait for `READY`, which identifies the original server PID, start ticks, parent client and cgroup at the no-dispatch barrier. Verify those identities against the guard admission and live systemd invocation, retaining their original process checks. Through the guard send one SIGINT to its verified main process. Require the client receipt to record `cancelled`, `cancellation_sent=true`, `cancelled_request_id=2`, a zero server return and verified original server cleanup. Require `ACCEPTED` from the same server generation with `handoff_cancelled`, no commit event, no solver or worker start and an unchanged empty runs tree. Preserve the expected nonzero outer wait, original guard evidence and independent closure. A lost marker, ambiguous identity, missing cancellation receipt, unexpected publication or any late failure leaves the control unresolved. Keep all evidence and obtain a new decision before another attempt or mission.
