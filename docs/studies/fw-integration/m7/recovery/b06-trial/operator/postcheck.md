# K7 saved-result postchecks

Run [postcheck.py](postcheck.py) with the admitted installed Optimizer Python after the timed client receipt, its original wait and process closure. Use a distinct guarded operation for saved-tree hashing, fsync and readers. Keep their clocks separate from the evaluations. Capture each completed run before browser readback or comparison, and record the same conditioning steps for matched timing arms. Keep any failed or partial client attempt and its original receipts. The complete-tree verifier admits complete routine results. [Trial scope](../SCOPE.md) · [Client clocks](../CLIENT.md)

Set `DESIGN` to the installed example's `designs/flying-wing-1`, `CLIENT_RECEIPT` to the completed call's receipt directory, and `GUARD_RECEIPT` to that call's original `operation` directory containing `terminal.json`, `closure.json` and `observations.jsonl`. Use a fresh disjoint ext4 `POSTCHECK_OUT` per run. Set `ARM` to `b06-v1`, `b06-v2` or `b06m7-v2`. The `b06m7-v1` arm is for a separately approved matching timing control. For the parent investigation set `ARM=b06-recheck` and add `--parent-capture "$PARENT_POSTCHECK/capture-private.json"` to all three operations.

Record the exact `receipt.json` and `delivery.json` SHA-256 values in the separate original attached-wait record as soon as the timed client exits and closure verifies. Set `RECEIPT_SHA256` and `DELIVERY_SHA256` from that record. Use the same independently retained values for all later reads. Recomputing those expectations from the files under review would leave clock changes undetected. The authenticated receipt also binds the original raw event stream, including the complete CG sources and the ordered replacement of provisional observations.

```bash
base=("$TRIAL_VENV/bin/python" -I -B "$OPERATOR/postcheck.py")
options=(--arm "$ARM" --design "$DESIGN" --receipt-dir "$CLIENT_RECEIPT" --out "$POSTCHECK_OUT"
         --receipt-sha256 "$RECEIPT_SHA256" --delivery-sha256 "$DELIVERY_SHA256")

ARGV=("${base[@]}" capture "${options[@]}" --guard-dir "$GUARD_RECEIPT")
# After that capture and its closure, use a separate read operation.
ARGV=("${base[@]}" read "${options[@]}")
# After all browser operations and the shape comparison, recheck the saved tree.
ARGV=("${base[@]}" recheck "${options[@]}" --ui-receipt "$UI_OUT/readback.json")
```

Omit `--ui-receipt` for arms without a browser observation. Preserve the browser operator's original independent closure and any reopening evidence. The full-screen capture uses the [stock tree verifier](../../stock/verify_tree.py) to check the frozen identity, expected roster, source links, digests and metadata. The post-receipt flush covers its regular files, owned directories, run, `runs` directory and design directory. The recheck hashes the tree again and verifies equality with the private capture. A targeted recheck authenticates its saved parent and inventories the child and its inherited objects using the child's own digests. The child inventory does not assign inherited native attempts to the child's scheduler.

The installed reader reopens the immutable index, checks ownership and authenticates operating points, installation and stability summaries. It reads the low-speed diagnostic without invoking the solver. For each logical case the compact record retains physical conditions, support, gaps, dependencies, a saved reference and selected numeric state. It records the lowest margins and exact ties, dividing signed roll rankings by speed, sign and failure basis. Browser selection, plots and downloads remain separately verified against the same saved result.

## Independently check the installed comparison

Use the installed `planeopt fw-compare` on the closed and reopened parent and edit, and retain its original JSON reply. Set `PARENT_POSTCHECK` and `EDIT_POSTCHECK` to their respective postcheck directories. Verify the comparison against both exact digests, saved-case conditions and support. The independent strip calculation weights each native wing strip by overlap with the shared physical interval. The output keeps both sides, usable deltas, and every unmatched row. Neither a no-bracket to empty-travel transition nor a conditional unsupported trim becomes an improvement.

```bash
ARGV=("${base[@]}" compare --design "$DESIGN" --comparison "$COMPARISON"
      --baseline-reader "$PARENT_POSTCHECK/reader-public.json" --edited-reader "$EDIT_POSTCHECK/reader-public.json"
      --output "$PUBLIC_COMPARE")
```

The comparison check uses authenticated retained strip rows and never invokes a native solver. Follow it with the final inventory check on both trees.

## Portable evidence for B and C

Within the public evidence record, link these curated files and include the reviewed wheel, UI and environment pins. Keep mount identities, original raw receipts and full `capture-private.json` and `recheck-private.json` inventories in local custody.

- `client-public.json` authenticates request, response, receipt and progress by digest. It carries caller-visible startup, ordinary response, commit notice and durable delivery clocks. Complete CG comes from the nonprovisional observation for the actual request. Keep the provisional observation and retractions separate. Receipt overrun and the two target misses remain visible.
- `run-public.json` binds the inputs, scope, configuration, plan, scheduler policy, resource policy and support. It joins the client's native launches and reaps to the saved totals and carries the separate inventory and flush clocks. Its optional guard section confirms the original guarded application output and closure and records aggregate limits and observations.
- `reader-public.json` reports requirement governors, near low margins, both signed roll bases, installed power, CG, stability, W9-open installation and low-speed coverage. Each point references `result.json` and exact `objects/<digest>` in the matching saved run. JSON pointers refer to the named file. Attempt ordinals locate individual native outputs. The public files do not contain the local absolute path to that run.
- `recheck-public.json` records that the final saved tree matches its original captured inventory. Where supplied, it links the exact browser receipt digest with the UI build, case evidence and separate opening/export clocks.
- The verified comparison JSON joins the original comparison digest and both saved index digests to matched and unmatched conditions. Report parent timing using the new v1/v2 pair. Keep edited timing unresolved until a matching installed v1 control exists. The historical response-only readings do not serve as evidence of parity.

Run the synthetic controls without the installed dependencies using `python3 -B -m unittest discover -s docs/studies/fw-integration/m7/recovery/b06-trial/operator -p postcheck_test.py`.
