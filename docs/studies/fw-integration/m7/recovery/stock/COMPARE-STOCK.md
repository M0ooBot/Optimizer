# Independent comparison of complete installed stock screens

Use this supplementary report for a complete stock direct v1 and stock direct v2 pair on B06 or B19. Run it after the controller, offline tree capture and recheck, and Plane UI readback have produced independently reviewed evidence for both arms. Compare each wing separately, then reconcile both reports with the independent engineering review. A structurally complete run can retain unavailable measurements or unresolved requirements. [Installed stock protocol](../INSTALLED-STOCK.md) · [Controller](CONTROLLER.md) · [Tree checks](VERIFY-TREE.md) · [UI readback](UI-READBACK.md)

## Sealed comparison inputs

Create a private manifest with schema **fw-m7-stock-compare-input-v2**, a **wing** of **b06** or **b19**, top-level **ui_environment_sha256** and **ui_runtime_sha256** pins shared by both arms, and exactly two arm objects named **d1** and **d2**. Pin the manifest's SHA-256 after independent review. The previous input format and generic restriction receipts remain available at their original revision. Current reports require these fields in each arm.

| Field | Evidence |
| --- | --- |
| run | Absolute owning loose saved-run directory |
| arm | Absolute registered preflight arm directory |
| capture, capture_sha256 | Absolute controller capture directory and approved digest of capture-index.json |
| supervision | Exactly five bindings named submit, tree-capture, mcp-reader, plane-ui and tree-recheck. Each binding has **path** and **sha256** for the supervisor receipt, **closure_sha256** for the independent observer closure, **approval** as a path and SHA-256 for A's canonical approval, and **operator_closure_sha256** for the outside operator-closure-check.json. |

For each phase, A independently rehashes the outer launcher, approved supervisor and observer, exact operator request, waiting plan and observer admission before releasing the waiting supervisor. A verifies the waiting unit, invocation ID and supervisor PID and start ticks, then seals the following private canonical approval. A retains its digest independently of the launcher.

| Approval fields | Required content |
| --- | --- |
| schema, phase, wing, configuration | **fw-m7-stock-launch-approval-v1**, the exact supervision phase key, registered wing and stock configuration ID |
| registration_sha256, operator_request_sha256, plan_sha256, observer_admission_sha256 | Exact digests of the registered input, retained request, waiting plan and observer admission |
| launcher | **path** and **sha256** of the outer reviewed launcher |
| supervisor_revision, supervisor_sha256, observer_sha256 | Exact approved Git revision and raw source SHA-256 digests. The canonical operator request carries the same supervisor_sha256 and observer_sha256 for submission and every postcheck. |
| unit, invocation_id, supervisor | Unit, invocation ID and a supervisor identity with exactly **pid** and **start_ticks** |
| affinity_launcher_sha256, affinity_guard_sha256 | Required only for **inherited-taskset-seccomp-v1**. These pin the waiting Python launcher and the guard in the reviewed supervisor separately from the outer launcher. |

The comparator rejoins A's approval to the request, waiting plan and admission. It checks both the original plan and the identical plan in the supervisor receipt's sealed file inventory. The plan binds the same arm, phase, controller capture and original predecessor receipts. The final recheck also binds both supervised reader receipts. The outside operator closure must match the request, registration, plan, unit, admission, terminal and closure digests. Supervisor stdout must contain exactly the terminal digest. Observer stdout must contain exactly its admission and closure digests. The outside check follows observer closure on the phase's monotonic clock. Distinct systemd invocations are required for the ten phases in the pair.

The pinned shared verifier authenticates the observer's final admission and full observation ledger. For inherited process affinity it checks the exact CPU policy, per-thread affinity evidence, launcher and guard. The comparator reopens the sealed observation ledger and validates the thread census in every sample. It reconciles thread and process identities with per-process thread counts, CPU masks and filter floors and binds the terminal sample to the same admission. The terminal thread closure must record a known scope disposition and empty known, in-scope and unresolved identity lists. Raw thread and process identifiers stay private. The comparison rejects mixed affinity policies and requires the terminal timing hold for inherited process affinity. This is independently reviewed launch and observation evidence. It supplies no kernel attestation.

The Plane UI plan names both approved inputs and the exact driver and lexical interpreter. The comparator requires a distinct UI virtual environment, checks runtime dependency origins against that environment and the admitted browser executable roles, and requires explicit isolated startup proof for the environment digest. The saved readback must return the exact runtime digest and both observed import origins. Both arms use the same environment, runtime and origin digests.

Each phase binds successful exit, clean scope and the final resource sample. The sealed UTC pre-spawn timestamp for a dependent phase follows its predecessor's final independent closure. Within each phase, both monotonic and UTC clocks must agree. UTC orders separate phases across scopes and possible WSL restarts. The report records approved digests for the launches, closure chain and UI dependencies. [Supervisor protocol](SUPERVISOR.md) [Tree checks](VERIFY-TREE.md) [UI readback](UI-READBACK.md)

Run in a separately admitted read window on Linux under the evidence owner. Budget for the two bound saved indexes, controller and scheduler evidence, and the resulting report. Retain nonzero exits alongside the original evidence. Use a fresh output path. Keep the input manifest and receipts private and review the path-free report before publishing it.

~~~sh
set -C
umask 077
TOOL=docs/studies/fw-integration/m7/recovery/stock/compare_stock.py
python3 -I -B "$TOOL" "$PRIVATE_COMPARE_INPUT" \
  --manifest-sha256 "$APPROVED_COMPARE_INPUT_SHA256" --git git.exe > "$NEW_COMPARE_REPORT"
~~~

Use Linux Git in a Linux-native checkout and git.exe when the linked worktree's Git metadata requires Git for Windows. Trusted comparisons verify the raw supervisor, observer and preflight bytes in the linked stock worktree against the approved revision 885eab1b2fc2a2563c3944ccfd328116ca7ae1c5. The verifier loads with a fresh private bytecode prefix and bytecode writes disabled. The report records the supervisor and observer digests and the shared closure verifier digest. The reader uses the pinned historical role ledger and registered M8 comparison widths. [Historical sign continuity](../checkpoints/historical-sign-continuity.json) · [M8 decision policy](https://github.com/M0ooBot/Optimizer/blob/a9cf3ddfd53b094db65d0f715af649589aecbd1a/docs/studies/fw-integration/m8/decision-policy.md)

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
