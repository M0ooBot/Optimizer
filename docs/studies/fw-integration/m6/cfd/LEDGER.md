# Shared M5 follow-up and M6 discrepancy register

## 2026-12-15 · M5 follow-up entry

The ten findings below remain open. This is the shared successor to the [sealed M5 register](../../m5/cfd/LEDGER.md) at [6d179cbd](https://github.com/M0ooBot/Optimizer/blob/6d179cbd8fedd8c78f88b3c87563ea59f6995aa6/docs/studies/fw-integration/m5/cfd/LEDGER.md). The [recurring review](../../m5/cfd/CHECKPOINT.md) and [sample hashes](../../m5/cfd/checkpoint.json) bind the 28 original B19 requests. Keep that inventory immutable. Append dated checkpoints here, linking each to its evidence. Use these IDs and this path for both milestones.

The local CFD workbench checkout was at ac09695 with work in progress. Its versioned material inspected at entry did not identify a new compatible B19 result. Only one bare neutral physical condition has matched historical CFD on two grids. None of the 125 finned rows per arm acquired CFD validation through those measurements. A missing match cannot support adoption or exclusion. Keep the separate FW-4 review open. OpenFOAM stays outside routine dispatch and scoring.

| ID | Evidence and permitted interpretation | Owner and next check |
| --- | --- | --- |
| FW-CFD-01 | [Bare 4° at 9.649435 m/s](../../m4/cfd/span-results.json). AVL lift −0.257552/−0.457861 N relative to 438,042/719,232-cell grids. The grids differ by 9.38%. Historical load-shape check only. | CFD workbench to check final wall sections, grid sensitivity and transition before relying on absolute lift. |
| FW-CFD-02 | [Warm-high aft power-off cruise](../../m4/cfd/proposed-states.json) governs modeled W6. Finned sideslip support remains missing. | CFD workbench to match actual controls at 0° and ±2° sideslip, then ±1° and another grid. |
| FW-CFD-03 | [W12 reconstruction](../../m4/cfd/dynamics-results.json) checks the equations. Rate derivatives and inertia still lack physical validation. | Optimizer team to match independent dynamic evidence and inertia to actual trim before interpreting damping. |
| FW-CFD-04 | [Neutral cruise sweep](../../m4/cfd/README.md) cannot establish deflected pitch balance. | CFD workbench to match the warm expected forward 12 m/s power-off trim, then treat installed thrust separately. |
| FW-CFD-05 | [Direct signed commands](../../m5/diagnostics.md) recover the 10 m/s nominal pair despite the low-pitch estimate. W5 remains open. | CFD workbench to match symmetric pitch and both roll signs. Optimizer team to retain both governors and travel tests. |
| FW-CFD-06 | [8 and 10 m/s launch](../../m5/diagnostics.md) lacks matched finned CFD. Separate 8 m/s lookup gaps from the +9° sensitivity. | CFD workbench to match installed geometry, atmosphere and actual controls. Leave stall and release claims open. |
| FW-CFD-07 | [FX transfer](../../m4/cfd/combined/recurring.md) affects absolute pitch, drag and transition interpretation. | CFD workbench to compare matched lift, tunnel effects and transition. |
| FW-CFD-08 | [B19 baseline](../../m5/README.md) alone cannot establish a design ranking. | Optimizer team to compare candidate and parent using matched methods for the next design batch. |
| FW-FLOW-01 | [Warm aft powered cruise](../../m4/flow5/README.md) shows −0.196716 N·m hypothetical pitch residual in the M4 combined case. Preserve warning independently of axial agreement. | Optimizer team to audit mesh, reference and pitch accounting separately from OpenFOAM. |
| FW-FLOW-02 | [Warm 8 m/s steady climb](../../m4/flow5/README.md) shows −0.102029 N·m hypothetical pitch residual. Keep diagnostic only. | Optimizer team to repeat eligible climb selection and preserve the warning independently of axial agreement. |

For [later results](../../../FW_CFD_DEVELOPMENT_CHECKS.md#optimizer-closure-and-later-cfd-results), record the inspected workbench revision and any study and run IDs, conditions, mesh, solver and transition hashes. Retain previous uncertainty and reopen only affected advice when evidence changes. Flag unmatched geometry, pending or failed cases explicitly. A confirmed defect requires correction and regression evidence or exclusion of the method from adoption.

## 2026-12-15 · M6 read-side checkpoint

[Review of the lift-validation branch and independent replay](REPLAY.md) adds P1-B19SA-COARSE-001 and P1-B19SA-FINE-001 to FW-CFD-01 and the FX paired continuations to FW-CFD-07. Both B19 replays recovered archived values but lack iterative qualification. No measured accuracy or new finned coverage follows. Preserve all ten entries above, their owners, permitted uses and next checks. The archived M3 held-out powered forward cruise and governing power-off aft cruise retain both modeled failures. Continue to require the two signed flow5 pitch warnings separately from axial residuals.
