# Installed stock post-receipt tree verification

Use this offline check after an independently admitted full stock developmental screen returns its ordinary commit event and structured MCP response. It runs against the exact live, loose `fw-routine-result-v1` directory on the approved private Linux ext4 destination. It applies to the registered stock configurations and a completed parentless screen. Preserve partial runs and investigations under the original evidence procedures. Hold the affected developmental comparison when verification fails. [Installed stock protocol](../INSTALLED-STOCK.md) · [Publication interface](../INTERFACE.md)

The capture opens the existing tree read-only. It validates plan, both preflight hash maps, deployed model, stock executable and owning run identity against the sealed expected record. It rebinds the mission identity, including the stored routine selector, and checks each sparse case's condition, phase and mode against the planned row. It compares the complete dense-case summary with the owning saved row, including its context and checks. A reuse has its own logical context and resolves to the producer's independently verified dense evidence. VSM and Flow5 retain their diagnostic-specific bindings. It composes the complete file set from the result index and checks the frozen inputs, scheduler, native artifacts and intermediate states, dense case ownership, alias sources, VSM and Flow5 bindings. Returned AVL artifacts bind to the exact owner, operating-point ordinal, PID, process start ticks, command and lattice in the retained scheduler. The verifier requires totals, body, stability, strips, CPOML, stdout, command, lattice and the exact airfoil companion files named by the reviewed `AFIL` or `AFILE` directives for every returned attempt, including raw-only attempts. It replays the public source-ID rules for direct and diagnostic native returns, no-attempt cases, signed estimates and exact work reuse. Reuse binds to a single dispatched power-off source with the same physical inputs and cites its last returned attempt when available. Filesystem aliases, unrelated files or directories, unsafe paths, incomplete references, inconsistent references and observed tree changes fail verification. Physical calculations and installed reader correctness retain independent checks.

The capture calls `fsync` on every indexed file, nested directory, the run, its `runs` parent and the owning design directory, then reopens and hashes the exact final tree. The receipt lists the original byte sizes, digests and stable metadata and records independent bind/inventory, flush, reopen/hash and logical-check clocks. Keep the original client clocks and receipts. These operations document checks completed after the service response. They supply no production durability, publication qualification, crash-recovery or speed claim.

## Operator inputs and commands

Prepare a private `fw-m7-stock-tree-expected-v1` JSON object with exactly the fields below. Take run identity from the original client's terminal event and response, prepared revision and configuration from the admitted request, plan and configuration digests from the matching sealed preview, and executable and model digests from the reviewed deployment. Copy `input_hashes` and `snapshot_hashes` directly from the independently verified installed preflight. Capture the canonical saved `result.json` SHA-256 separately as its byte binding. Preserve the structured client response SHA-256 independently. Hash the expected JSON as exact bytes and retain it with the operator evidence.

| Field | Required value |
| --- | --- |
| `schema` | `fw-m7-stock-tree-expected-v1` |
| `run_id`, `design_folder`, `revision` | Exact installed response, owning design leaf and bound revision |
| `configuration`, `configuration_fingerprint` | One reviewed stock configuration and the sealed configuration SHA-256 |
| `plan_fingerprint` | Matching sealed preview plan SHA-256 |
| `model_sha256`, `avl_sha256` | Exact reviewed runtime model and stock AVL SHA-256 |
| `input_hashes`, `snapshot_hashes` | Exact logical input and frozen file hash maps from the approved preflight |
| `result_sha256` | SHA-256 of the original saved index from the owning result path |

Run in a separately admitted storage window under the owning Linux account. Use the exact absolute canonical `<design>/runs/<run_id>`, approved ownership and the ext4 output. The tool takes no solver or Plane UI dependency. Both output paths must be fresh and outside the saved run. Keep the private receipt and expected record local.

~~~bash
TOOL=docs/studies/fw-integration/m7/recovery/stock/verify_tree.py
umask 077
python3 -I -B "$TOOL" capture "$RUN_ROOT" \
  --expected "$EXPECTED_JSON" --expected-sha256 "$EXPECTED_SHA256" \
  --receipt "$PRIVATE_CAPTURE_JSON" --public "$PUBLIC_CAPTURE_JSON"
sha256sum "$PRIVATE_CAPTURE_JSON"
~~~

After separately completing both MCP and Plane UI readbacks, run `recheck` using the original capture receipt and its independently retained digest. The same run path, mount, complete reopened inventory and stable metadata must match. Recheck performs no additional flush and writes new reports outside the tree. Retain readback logs with the original capture and new recheck. A failed audit retains the original files and prior receipt. The command exits nonzero and reports a failure instead of a verified projection.

~~~bash
python3 -I -B "$TOOL" recheck "$RUN_ROOT" \
  --prior "$PRIVATE_CAPTURE_JSON" --prior-sha256 "$CAPTURE_SHA256" \
  --receipt "$PRIVATE_RECHECK_JSON" --public "$PUBLIC_RECHECK_JSON"
~~~

The public projection contains only the operation, success, aggregate counts, separate offline spans and flush summary. The private receipt includes run identity, mount, relative names, SHA-256 inventory and filesystem metadata. Share only a reviewed public projection. Verification covers stored bytes, paths and structural ownership at the two readings. The normal service saver, terminal receipt semantics and independent engineering gates still govern their respective workflows. [Standalone checker](verify_tree.py) · [Synthetic controls](test_verify_tree.py)

~~~bash
python3 -B -m unittest discover -s docs/studies/fw-integration/m7/recovery/stock -p test_verify_tree.py
~~~
