# Shared optimizer and CFD discrepancy register

All entries are open. Carry these IDs into M6 and design reviews. Keep optimizer changes separate from discrepancies shared by both arms. OpenFOAM stays outside routine scheduling, timing and decisions. No CFD calculations were started for this review.

## 2026-12-15 · Entry

The [M5 replay](../entry.md) continues the [M4 ledger](../../m4/cfd/LEDGER.md). The [combined comparison](../../m4/cfd/combined/recurring.json) binds the original B19 optimizer revision, physical cases, per-case hashes, seven holdouts, methods, gaps and both arms. [Input hashes](../../m4/cfd/replay-inputs.json), [span results](../../m4/cfd/span-results.json) and the [Issue 28 archive](https://github.com/M0ooBot/Optimizer/tree/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw3-issue-28/cfd) pin the one compatible bare condition. The M4 archives still lack compatible CFD for 125 finned cases per arm. No new compatible workbench study ID was identified at entry.

| ID | Evidence and decision at risk | Owner and next comparison |
| --- | --- | --- |
| FW-CFD-01 | Bare neutral 4°, 9.649435 m/s, fully turbulent SA without prism layers. AVL lift minus CFD is −0.257552 N on 438,042 cells and −0.457861 N on 719,232 cells. Central shares differ by +3.2599 and +3.1001 percentage points. CFD lift changes 9.38% between grids. | CFD workbench to check final wall sections, mesh and transition sensitivity before relying on absolute lift. |
| FW-CFD-02 | W6 warm-high.cruise.pack_aft.off governs. No matched finned sideslip evidence at actual controls. | CFD workbench to compare 0° and ±2° sideslip, then ±1° and another grid using the [prepared states](../../m4/cfd/PREPARATION.md). |
| FW-CFD-03 | [W12 equations](../../m4/cfd/dynamics-results.json) reproduce two archived cases. Physical rate derivatives and mass properties remain unverified. | Optimizer team to match independent dynamics and inertia to the original trim before interpreting damping. |
| FW-CFD-04 | Finned 12 m/s neutral pitch sweep cannot resolve actual deflected balance. | CFD workbench to start with the warm expected forward power-off trim and match powered thrust separately. |
| FW-CFD-05 | No symmetric pitch and signed roll reference. The 10 m/s roll estimate and direct check rank different pitch settings first. W5 stays open. | CFD workbench to match actual pitch and both signed commands. Optimizer team to check both signed direct governors and travel on each revision. |
| FW-CFD-06 | Launch at 8 and 10 m/s lacks matched CFD. The 8 m/s primary lookup gaps remain distinct from the +9° sensitivity. | CFD workbench to match finned geometry, controls and atmosphere. Keep stall and release open. |
| FW-CFD-07 | FX tunnel transfer affects absolute drag and pitch. | CFD workbench to investigate transition and tunnel effects at matched lift. |
| FW-CFD-08 | A single fixed B19 fixture cannot establish candidate ranking. | Optimizer team to compare actual parent and candidate with matched methods at the next design batch. |
| FW-FLOW-01 | Warm expected aft powered cruise [pitch residual](../../m4/flow5/README.md) −0.196716 N·m in M4 combined, despite acceptable axial residual. | Optimizer team to retain the warning and compare mesh, reference and moment accounting separately from OpenFOAM. |
| FW-FLOW-02 | Warm expected 8 m/s steady climb pitch residual −0.102029 N·m in M4 combined. | Optimizer team to keep the pitch warning separate from the axial balance and repeat selection from eligible climb rows. |

Add each compatible study and run ID, reverse link, build and geometry hashes, controls, support and numerical method when evidence is published. Repeat affected comparisons on either method change, holding the other side fixed where possible. Record unattributed changes explicitly. These checks grant no verification credit. W7, P1, W9 and W10 remain open.

## 2026-12-15 · Campaign close

The [recurring checkpoint](CHECKPOINT.md) and [per-sample evidence](checkpoint.json) cover both completed campaigns. All 28 requests preserve the frozen decision gates. The separate Campaign 01 scheduling work-count gate passed one of four rounds. Campaign 02 passed all 16 scheduling, delivery and priority pair audits with a request-scoped electrical cache.

- FW-CFD-01 carries forward the archived bare result. Neither timed roster supplies a currently bound bare comparison.
- FW-CFD-02 through FW-CFD-08 carry forward the finned matching gaps and the parent comparison. FW-CFD-03 includes an independent W12 equation reconstruction. Physical rate derivatives and inertia remain open.
- FW-FLOW-01 and FW-FLOW-02 reproduce their selected physical cases and warnings. Same-method pairs preserve physical outputs. Worker-local identifiers explain the unnormalized equality flag.

The original entry and its reverse references remain available. No compatible new CFD run was identified in the inspected inventories. Keep all ten IDs open.
