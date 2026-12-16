# Shared M7 discrepancy register

Session A is the sole writer. Link M8 and M9 observations here. All ten items remain open. The [sealed M6 register](https://github.com/M0ooBot/Optimizer/blob/6608412a2b4af704bde5066227737d0f7b31fdac/docs/studies/fw-integration/m6/cfd/LEDGER.md) supplies the original case links, mesh and study references, numerical observations and dispositions. Preserve that record and the [later evidence procedure](../../../FW_CFD_DEVELOPMENT_CHECKS.md#optimizer-closure-and-later-cfd-results). Reopen affected advice if a new matched result challenges it. The separate FW-4 review remains open. No OpenFOAM work enters routine dispatch, scoring or timing.

## 2026-12-16 07:53 UTC · Entry

The [workbench main revision](https://github.com/M0ooBot/CFD/tree/55ca239dff4021a1fed10fd60872da301c9c7e37) was unchanged. The [two new lift-validation commits](https://github.com/M0ooBot/CFD/compare/1484e091a707e1aa4fc0f83c82a37e73a4d0a20c...09ff50d373849985e394f498505563014e98fe69) cover S1 two-dimensional section work at 1°, including wall treatment, base, wake, domain and grid effects. The publication reported fine and extra-fine work and a three-dimensional twin in progress. No changed B19 ledger was identified in the 252 changed paths. This check covers published records only. No finned validation or new correction follows. Reuse the [M6 archived comparison](../../m6/cfd/REPLAY.md) only for its matching historical conditions. Assess new runs separately.

| Open ID | Scope and permitted use | Owner and next check |
| --- | --- | --- |
| FW-CFD-01 | One historical bare 4° load-shape comparison. Coarse and fine grids differ by 9.38%. | CFD workbench to resolve grid, wall treatment and transition effects before absolute lift claims. |
| FW-CFD-02 | Aft power-off W6 prediction lacks finned sideslip support. | CFD workbench to match controls, 0° and ±2° sideslip, then ±1° and another grid. |
| FW-CFD-03 | W12 reconstruction checks equations only. | Optimizer team to match independent dynamics and installed inertia at the actual trim. |
| FW-CFD-04 | Neutral cruise evidence cannot settle deflected pitch balance. | CFD workbench to match forward 12 m/s power-off trim and separate installed thrust. |
| FW-CFD-05 | Signed commands and common travel remain model checks. W5 stays open. | CFD workbench to match pitch and both signs. Optimizer team to check both governors and travel. |
| FW-CFD-06 | Finned launch evidence missing. Keep the 8 m/s lookup gap separate from the +9° sensitivity. | CFD workbench to match installation, atmosphere and actual controls. Stall and release remain open. |
| FW-CFD-07 | Section and FX studies limit transfer of pitch, drag and transition claims. | CFD workbench to compare matched lift, tunnel effects and transition. |
| FW-CFD-08 | B19 alone cannot establish a ranking. | Optimizer team to compare the parent and edited revision with matched methods. |
| FW-FLOW-01 | Historical warm aft cruise pitch residual −0.196716 N·m survives axial agreement. | Optimizer team to audit mesh, reference and pitch accounting. Keep diagnostic only. |
| FW-FLOW-02 | Historical warm 8 m/s climb pitch residual −0.102029 N·m survives axial agreement. | Optimizer team to repeat eligible climb selection and report the pitch warning independently. |

## 2026-12-16 09:14 UTC · DIRECT

CFD main and lift-validation still match the entry above. Reuse M6's historical bare matched point for the same conditions only. The [public B19 comparison](../direct/b19-comparison.md) and [raw witness](../workflow/b19/raw-reader.json) at `f93ae544515f2b4c9e1af65f5cf47b224598d6df` add installed control evidence. They supply no matching CFD for the finned geometry. All ten entries remain open.

For FW-FLOW-01 and FW-FLOW-02 the new eligible flow5 checks select the same cases and give −0.196697 and −0.102034 N·m respectively. Both high pitch warnings persist despite axial agreement. Keep the primary assessment and retain both meshes and 96-row distributions. FW-CFD-02 and FW-CFD-03 remain material given the high aft W6 and W12 warnings. First reuse the archived mesh and reference checks before requesting new work. The smallest new yaw comparison remains a matched finned baseline and two sideslip cases, three steady solves at one grid before refinement, subject to designer approval. No CFD solve requested or launched.

## 2026-12-16 09:51 UTC · Public edit and reduced workload

CFD main remained `55ca239d`. Inspected the [48 changed paths on lift-validation](https://github.com/M0ooBot/CFD/compare/09ff50d373849985e394f498505563014e98fe69...ec9c807af78caa6cbee0f8b9f98e923701b7df6d) and [D-050](https://github.com/M0ooBot/CFD/blob/ec9c807af78caa6cbee0f8b9f98e923701b7df6d/benchmarks/lift_bias/DECISIONS.md). The new S1 grid comparison and coarse-wing queue inform FW-CFD-07. They do not supply a matched finned B19, B06 or b06m7 comparison. The section wake-refinement lift change was corrected to 0.0076 in the published decision. Retain the earlier bare-case comparison only on its matching reference. The CFD project reported a batch starting 09:46 UTC. At 09:51 no corresponding local CFD process was identified. Host independence and continuous load were not measured. The M7 public runs remain functional samples.

For FW-CFD-08, [the paired B06 trial](../workflow/b06/shape-comparison.md) supports a lower outer load share in the model but fails the predeclared preference test. A new CFD request would not reverse the present decision by resolving outer loading alone. If revisited, first compare the same fixed forward 12 m/s power-off condition and commands on the two finned exports, two steady cases at one matched grid before refinement. No additional CFD work requested. All ten findings remain open.
