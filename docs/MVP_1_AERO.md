# Lifting-line regularization and mesh sensitivity

The frozen vtail_sample airframe has a plain wing and a V-tail. At 10.5 m/s,
1.8 kg and CG (0.476644, 0, 0) m, four lifting-line panels per interval
trimmed at 5.392117° alpha and −3.057811° ruddervator. The table holds both
angles fixed across meshes and radii for the center Cm and drag. The static
margin fits -dCm/dCL over trim alpha ±2° with the ruddervator held fixed and
includes the Munk fuselage gradient. The reference chord is the 0.201333 m
MAC. The run used sea-level ISA, AeroSandbox 4.2.10, and NeuralFoil 0.3.3
with its medium model.

| Panels per interval | Lifting-line parameter | Surface drag (N) | Cm | Static margin |
|---:|---:|---:|---:|---:|
| 4 | 1e-8 | 0.8272478 | +0.0000000 | 0.2238259 |
| 4 | 1e-6 | 0.8272478 | −0.0000000 | 0.2238259 |
| 4 | 1e-5 | 0.8272479 | −0.0000000 | 0.2238261 |
| 4 | 1e-4 | 0.8272506 | −0.0000040 | 0.2238406 |
| 8 | 1e-8 | 0.8312794 | +0.0007199 | 0.2161757 |
| 8 | 1e-6 | 0.8312794 | +0.0007198 | 0.2161759 |
| 8 | 1e-5 | 0.8312832 | +0.0007162 | 0.2161987 |
| 8 | 1e-4 | 0.8315276 | +0.0004851 | 0.2177379 |
| 16 | 1e-8 | 0.8335509 | +0.0014277 | 0.2101139 |
| 16 | 1e-6 | 0.8335533 | +0.0014211 | 0.2101612 |
| 16 | 1e-5 | 0.8337054 | +0.0011134 | 0.2123661 |
| 16 | 1e-4 | 0.8343962 | +0.0006134 | 0.2157968 |

Use 1e-6 for the kept lifting-line path. At 16 panels it moves the margin
by 0.000047 against the 1e-8 low-smoothing baseline, while 1e-5 and 1e-4
move it by 0.00225 and 0.00568 against a 0.002 tolerance. At 1e-6 the
4-to-16 panel change is 0.01366, so the fitted margin on this fixture
remains mesh-dependent even though radius sensitivity is small. Both
meshes retain positive local surface slopes, consistent with the
[FINDINGS §22.1 held-trim replay](FINDINGS.md#221-the-pitch-stiffness-sign-change-disappears-at-the-historical-points-held-trim).

AeroSandbox applies the parameter in terms involving different powers
of length, so it cannot be read as a physical vortex radius. The legacy
optimizer retains 1e-4 for the canted winglet case in FINDINGS §18. The VLM
continues to use its own library default. The mesh diagnostic now reports
Cm at both radii for each mesh, and also reports the static-margin change
against the same 0.002 tolerance when a reference chord is provided.

Reproduce the table with
`OPENBLAS_NUM_THREADS=1 uv run --locked python tools/mvp_core_sensitivity.py`.
