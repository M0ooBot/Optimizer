# Installed stock Plane UI saved readback

Run once for each independently admitted B06 and B19 stock-direct-v1 and stock-direct-v2 screen. Use the original completed controller capture, the exact ext4 run and the completed post-receipt tree capture. Budget a separate readback window for importing and reading a complete run. This procedure starts no solver and earns no timing, durability or numerical qualification credit. [Stock protocol](../INSTALLED-STOCK.md) · [Controller capture](CONTROLLER.md) · [Tree receipt](VERIFY-TREE.md)

The checker requires Plane UI `ab64350cd9e9277579e2417f2d2068f5659f8c9e`. It verifies actual package bytes and the full tracked `plane_ui` roster against the pinned Git tree before import. The renderer uses the actual importer, saved bridge, evidence JavaScript, CFD-backed loopback server and Playwright Chromium. The pinned source shows the available reader actions, the operating-point and series exports, W9 station fields, W6/W12 governors, the grid view, the VSM sweep and the diagnostic-only Flow5 view. [Pinned importer](https://github.com/M0ooBot/Plane-UI/blob/ab64350cd9e9277579e2417f2d2068f5659f8c9e/plane_ui/optimizer_results.py) · [Pinned renderer](https://github.com/M0ooBot/Plane-UI/blob/ab64350cd9e9277579e2417f2d2068f5659f8c9e/plane_ui/static/optimizer/evidence.js) · [Existing B06 browser readback](../../workflow/b06/ui/README.md)

## Review and run

Use the original private preflight arm alongside the controller capture. The driver binds the retained registration to the arm registration, preparation, installed plan and preview receipt. It checks the request and preview against the controller artifacts and joins the saved result to the registered wing, configuration, plan, model and frozen input digests. The sealed deployment in that chain supplies the exact Plane UI revision, build, importer and driver pins. Supply the canonical Linux Git repository containing the pinned commit as `--ui-source`. The driver reads its Git tree object IDs and never imports from or reads the repository’s checkout files. Bind `plane_ui_importer` to the canonical `plane_ui/optimizer_results.py` file in the plain deployed export. Its parent package supplies every UI file loaded by the worker. Bind `plane_ui_build` to the exact ZIP or wheel containing that full package.

Populate the deployed tree and ZIP from raw Git blobs. Enumerate the pinned `plane_ui/` tree with `git ls-tree -rz` and write each file from `git cat-file blob <object-id>`, preserving bytes. Use the same raw bytes for the ZIP entries. Checkout conversion and archive attributes can change line endings. The driver verifies every deployed file and archived package member against its approved raw Git blob ID. It also checks the ZIP, registered importer and executing driver SHA-256 pins from the sealed deployment.

Seal a private `fw-m7-stock-ui-runtime-v1` canonical JSON record before dispatch. Include `python_sha256` for the real interpreter bytes, `playwright_version`, `playwright_package_sha256`, `cfd_package_sha256`, the canonical absolute `__init__.py` paths in `playwright_origin` and `cfd_origin`, and the canonical absolute executable path and SHA-256 in `chromium` and `chromium_sha256`. The driver checks the interpreter digest against the prepared deployment. Each package fingerprint is the SHA-256 of the sorted, compact JSON map from relative package files to SHA-256 digests, with one terminal LF. The `package_hash` helper supplies this digest from each package directory, excluding bytecode. The driver verifies the loaded CFD and Playwright origins and directly loads the verified Plane UI package without adding either the Git repository or the export root to the import search path. Use the reviewed Python environment with local CFD, Playwright, Chromium and the installed Optimizer reader already available. [Runtime and command implementation](ui_readback.py)

Dispatch only under the independent read-only process supervisor. Its monitored tree must cover the isolated worker and saved-read adapter, the loopback UI and Playwright with Chromium and its descendants. Retain its cleanup receipt bound to this dispatch and the driver receipt, showing that the monitored tree has exited. The driver checks its local resources and records its own results. An adapter, import or browser result alone does not establish independent process cleanup or complete client acceptance.

Use the run’s ext4 filesystem and a fresh output path whose existing parent is owned by the dispatch user with mode `0700`. Keep that parent disjoint from the registered arm and design, controller capture, tree receipt, runtime the Git repository, and the deployed UI package and ZIP. Retain original captures and receipts without editing them, and pass their independently retained digests. This is the worker invocation for the supervisor.

~~~bash
STOCK=docs/studies/fw-integration/m7/recovery/stock
umask 077
"$UI_PYTHON" -I -B "$STOCK/ui_readback.py" "$RUN_ROOT" "$CONTROLLER_CAPTURE" "$UI_OUTPUT" \
  --arm-root "$PRIVATE_ARM" --capture-sha256 "$CAPTURE_SHA256" \
  --tree-receipt "$PRIVATE_TREE_CAPTURE" --tree-sha256 "$TREE_CAPTURE_SHA256" \
  --ui-source "$APPROVED_PLANE_UI_REPOSITORY" \
  --runtime "$SEALED_UI_RUNTIME" --runtime-sha256 "$UI_RUNTIME_SHA256" --git "$GIT"
~~~

Retain `adapter.json` and `bridge.json` even if browser verification fails, alongside any browser artifacts already obtained. A worker that completes its checks produces `readback.json`, screenshot hashes and `public.json`. Keep these results provisional until the independent cleanup receipt and immutable tree recheck are available, and review the public projection before release. Keep the copied run, screenshots, logs, full exports and their run IDs private. Complete the separate `verify_tree.py recheck` on the original run after all authorized readers finish. The controller clocks retain their original meaning. [Immutable tree recheck](VERIFY-TREE.md)

## What each readback checks

| Layer | Evidence actually checked |
| --- | --- |
| Fresh saved-read adapter | A private JSON-Lines child has one fixed run and a saved-method allowlist. It uses installed saved readers for role identities, pagination, bounded owning native commands, VSM and Flow5 disposition, plan-linked W6/W12 governors, exact source rows and plot image metadata. It binds the original provisional CG retraction and complete 17 or nine grid and 24 cruise sources to the controller transcript. This is an offline adapter check, with no normal MCP transport claim. |
| Imported Plane UI bridge | The real importer registers one exact run in a new UI store. The actual bridge resolves selected roles, full paged source rows and units, saved geometry, warnings and missing evidence against separate adapter reads. |
| Playwright browser | The real loopback UI shows the exact saved role and exports its operating-point JSON, including both high-mass LEVEL roles, six high-edge signed settings and available governors on both wings. The driver checks the complete visible discrete CG station roster, W6/W12 case links, native cruise strips, supported VSM curve rows, any compared B19 Flow5 strip plot, explicit Flow5 phase dispositions, and the uncut W9 motor, thrust and disc locations, interference and clearance. Page errors, evidence HTTP failures, identity drift and foreign network access fail the verification. |

The pinned browser UI renders saved grid and stability evidence. The original CG provisional/retraction/complete progress transitions are checked from the controller capture. Treat incomplete low-speed progress separately from a qualified milestone. A displayed diagnostic can retain unresolved physical stall or other support gaps. Flow5 remains diagnostic-only. Final CAD W9, motor and swept-disc relief, and 15 mm post-cut disc clearance remain open. Separate production MCP and engineering audits still apply.

Synthetic tests exercise source identity, both wing rosters, event mismatch, the actual spanwise page envelope, raw adapter scope, plot source mismatch, registration and artifact seals, independent package origins and private output placement. These tests use small fixtures and invoke no deployment, actual importer, browser or solver. Browser evidence requires a completed readback in the reviewed runtime and the independent cleanup receipt.

~~~bash
python3 -B -m unittest discover -s docs/studies/fw-integration/m7/recovery/stock -p test_ui_readback.py
~~~
