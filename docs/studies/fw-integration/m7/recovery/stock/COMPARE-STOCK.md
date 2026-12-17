# Independent comparison of complete installed stock screens

Use this supplementary report for a complete stock direct v1 and stock direct v2 pair on B06 or B19. Run it after the controller, offline tree capture and recheck, and Plane UI readback have produced independently reviewed evidence for both arms. Compare each wing separately, then reconcile both reports with the independent engineering review. A structurally complete run can retain unavailable measurements or unresolved requirements. [Installed stock protocol](../INSTALLED-STOCK.md) · [Controller](CONTROLLER.md) · [Tree checks](VERIFY-TREE.md) · [UI readback](UI-READBACK.md)

## Sealed comparison inputs

Create a private manifest with schema **fw-m7-stock-compare-input-v1**, a **wing** of **b06** or **b19**, and exactly two arm objects named **d1** and **d2**. Pin the manifest's SHA-256 after independent review. Each arm object uses these exact fields.

| Field | Evidence |
| --- | --- |
| run | Absolute owning loose saved-run directory |
| arm | Absolute registered preflight arm directory |
| capture, capture_sha256 | Absolute controller capture directory and approved digest of its capture-index.json |
| supervision | Exactly five bindings named submit, tree-capture, mcp-reader, plane-ui and tree-recheck. Each file binding has the absolute path and approved SHA-256 of the phase's private supervisor-receipt.json. |

The reader requires a completed controller receipt with verified controller cleanup, ordinary commit and reply, exact registered request and preview, and the controller's expected tree identity. It reopens the saved index by its digest and requires the recheck to identify the exact original flushed receipt and inventory. The MCP and Plane UI readbacks must bind the same controller, registration, deployment, saved result and flushed tree. The five supervisor receipts bind successful child exit, clean scopes and recorded final resource samples. The sealed UTC pre-spawn timestamp for the tree recheck must follow both reader supervisors' successful UTC receipts. The same UTC rule orders the original submission and tree capture before the readers. Within one supervised phase on the same boot, both monotonic and UTC clocks must agree on the order. UTC alone binds phases across separate scopes and possible WSL restarts. The comparison reopens the sealed scheduler, controller progress and supervisor logs for these bindings. [Supervisor protocol and receipt fields](https://github.com/M0ooBot/Optimizer/blob/43c7c3a2696c88a631ebe6449040b535bbcc2496/docs/studies/fw-integration/m7/recovery/stock/SUPERVISOR.md) [Tree verification source](https://github.com/M0ooBot/Optimizer/blob/dff9b075663cfed8020e7e8de3652e3a7ba42962/docs/studies/fw-integration/m7/recovery/stock/verify_tree.py) · [UI readback source](https://github.com/M0ooBot/Optimizer/blob/598f7da5ba05b252c1c27f4c0596127ff8a2cd7d/docs/studies/fw-integration/m7/recovery/stock/ui_readback.py)

Run in a separately admitted read window on Linux under the evidence owner. Budget for the two bound saved indexes, controller and scheduler evidence, and the resulting report. Retain nonzero exits alongside the original evidence. Use a fresh output path. Keep the input manifest and receipts private and review the path-free report before publishing it.

~~~sh
set -C
umask 077
TOOL=docs/studies/fw-integration/m7/recovery/stock/compare_stock.py
python3 -I -B "$TOOL" "$PRIVATE_COMPARE_INPUT" \
  --manifest-sha256 "$APPROVED_COMPARE_INPUT_SHA256" --git git.exe > "$NEW_COMPARE_REPORT"
~~~

Use Linux Git in a Linux-native checkout and git.exe when the linked worktree's Git metadata requires Git for Windows. The reader uses the pinned historical role ledger and registered M8 comparison widths. [Historical sign continuity](../checkpoints/historical-sign-continuity.json) · [M8 decision policy](https://github.com/M0ooBot/Optimizer/blob/a9cf3ddfd53b094db65d0f715af649589aecbd1a/docs/studies/fw-integration/m8/decision-policy.md)

## Evidence and disposition

- The report requires the same frozen mission, declaration, files, model methods and deployment, with distinct run and method identities. All 159 B06 or 151 B19 accounted roles must join. It retains per-arm physical condition digests, planned basis, prerequisites, case support, execution and requirement disposition. A changed plan basis withholds numerical comparison for that role.
- Each defined metric retains its saved scalar and logical JSON path components. This includes both the climb role and steady launch's climb rate. Missing fields, explicit nulls, incompatible evidence, and exact values remain distinct. Metric counts include both unavailable and comparable evidence. Saved supported equilibrium is checked against the normal, pitch and eligible steady axial bounds. FULL axial surplus uses its own basis. W6 and W12 saved observations retain their check evidence paths. Derived thresholds, roots and margins require independent physical review.
- The pitch residual and total body-axis Y alias count once. Both pointers are retained and must agree exactly, including signed zero, at the bound actual CG and axes. The separate AVL-only Y moment retains its own physical basis. The report records comparable nonzero crossings, arrival at or departure from zero, and signed-zero encoding differences for the tracked scalars. The historical ledger supplies all four archived pairs for 17 B06 and 16 B19 roles. Each historical role receives a current disposition even if it lacks a compatible measurement. Unlisted magnitude limits remain unassessed.
- The report records owning source roles, dense case and observation digests and settled AVL ordinals, including aliases, command, deck, and indexed totals and stability digests. Evidence uses the tree verification's payload authentication and replays the scheduler linkage. Interpretation of the AVL deck and totals bytes requires separate physical review.
- Requested thrust appearance, applied load and catalog delivery have their own fields. An explicit FULL null differs from an absent legacy request field. The v1 LEVEL and STEADY applied setpoint remains distinct from verified v2 delivery. When a non-FULL powered v2 state lacks catalog or installed delivery evidence, its recorded scalar remains visible with an unverified basis. A conflict with catalog delivery is recorded separately. FULL's catalog-delivered load can pair when each arm binds the saved applied scalar to catalog delivery. Unreleased electrical observations retain that status. Applied forces, channel values and electrical closure require separate physical review.
- The report validates the provisional CG observation, its retraction and complete replacement. Each grid and cruise role retains its support and the receipt and production clocks. Saved grid guard and conditional and proposed stations remain visible. The 48 signed settings retain separate diagnostic and parent-qualified minima, exact ties and unavailable roles. Unresolved native probes remain distinct from unprobed roles, inconsistent evidence, and finite same-sign endpoint failures. The comparison checks the parent observation and the state’s authority basis and diagnostic common travel against the saved W4 scope and common-travel disposition before granting a local W5 assessment. The speed-and-sign qualified winners must agree with the saved governors. Indexed VSM and Flow5 roles retain their support and source counts.

Measured signs, disposition changes, registered-width violations or inconsistent evidence can hold the bridge. A machine report with zero findings still requires engineering review. Required follow-up includes raw AVL loads, strips and coordinate reconstruction, motor and electrical closure, W2/W3/W4/W6/W12 limits and governors, accepted coverage and historical missingness, VSM and Flow5 provenance, full W5 authority, installation and W9, and the second wing and B's review. Other configuration pairs, an all-five intersection, qualification, physical release and timing require their own evidence.

~~~sh
python3 -B -m unittest discover -s docs/studies/fw-integration/m7/recovery/stock -p test_compare_stock.py
~~~
