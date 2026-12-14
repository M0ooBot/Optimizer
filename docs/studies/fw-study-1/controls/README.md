# B19 finite elevon control checks

The signed VSM response is internally consistent on the checked 4° incidence states, and the deflection model matters for its magnitude. No minimum controllable speed or physically supported speed interval is established. The study holds the frozen 0.919196 kg warm forward mass case, 9.01423 N weight, CG at (0.30649362, 0, 0.00749301) m and uncut geometry. W9 remains open, including the final CAD check of 15 mm propeller disc clearance. The original W7 and launch evidence remain separate. [Frozen evidence](../../fw3-issue-28/baseline/W7.md) · [Run inputs, installation and timing](run/evidence.json)

## 12 m/s coverage

The repeated 3.39444° → 5.89444° → 8.39444° path starts from zero circulation and carries converged circulation. At the saved 5.89444° state it reproduces the archived finned +4.86756° case. Expanding only the lookup floor from 35,000 to 15,000 removes the two final Reynolds violations. Minimum confidence remains far below the original 0.50 screening floor.

| 12 m/s at 5.89444° | Lift (N) | Drag (N) | CG pitch moment (N m) | Lowest final Re | Lowest confidence | Final panels outside lookup |
|---|---:|---:|---:|---:|---:|---:|
| Bare neutral | 5.564 | 0.432 | +0.0906 | 67,247 | 0.5540 | 0 |
| Finned neutral | 7.254 | 0.470 | −0.0287 | 21,696 | 0.00313 | 2 |
| Bare archived symmetric command | 7.038 | 0.549 | +0.0598 | 68,744 | 0.00417 | 0 |
| Finned archived symmetric command | 8.825 | 0.603 | −0.1154 | 21,644 | 0.01218 | 2 |
| Finned archived command, extended table | 8.734 | 0.611 | −0.1001 | 21,742 | 0.01327 | 0 |

The original finned command has 868 clipped trial lookup rows. The extended table reduces that count to zero at the same requested condition. The fin-cap panel representation also changes at 32 versus 64 panels per half, so the wide lookup does not establish accurate forces near the fin. [All converged and screened states](run/states.csv) · [Original adapter evidence](../../fw3-issue-28/adapters/README.md) · [B19 geometry and panel audit](../geometry/b19-summary.json)

## Signs and closure

Coordinates use aft +x, aircraft-right +y and up +z. A positive elevon command moves that surface's trailing edge down. In the sign audit, left down/right up produces negative moment about +x, consistent with an increase in upward load on the left. Swapping commands reverses +x roll and +z yaw and preserves +y pitch in the mirrored numerical setup. A positive symmetric command at 4° produces a nose-down increment. The check starts from zero circulation at each setting, at 32 and 64 panels per half and 12 and 16 m/s. The 12 m/s effective-angle differential magnitude is 0.630/0.637 N m for 32/64 and 0.570/0.578 N m with a section contour deflected before the polar fit. The model change at 32 panels is about 9.5% for this roll response and about 86% for the positive symmetric pitch moment change. These are numerical sensitivities with no measured control-effectiveness reference. [Same-seed sign check](run/sign-audit.csv)

The physical reference rotates aft points using each side's exported three-dimensional positive hinge axis. The alternate VSM contour model rotates the two-dimensional section before fitting its polar, while using the neutral vortex lattice. The pinned effective-angle model changes the polar input rather than the vortex geometry or section coordinates. Both independently receive the signed left and right commands. The comparison covers all eleven frozen elevon stations on both sides, including the two boundary stations. [Geometry only](b19-elevon-geometry.json) · [Matched contours](b19-elevon-contours.csv.gz) · [Geometry overlays](b19-elevon-contours.png)

Panel force and moment sums and wind projection close to about 2.2 × 10⁻¹⁴ N and 2.7 × 10⁻¹⁵ N m across 635 attempts. A separate check reconstructs the dimensional CG moment from quarter-chord section forces and pitching moments plus each attached trailing vortex force at its own application point. Using section angle and speed recomputed from the final circulation leaves 118 cases above the 10⁻⁹ N m bookkeeping screen, to 1.89 × 10⁻⁸ N m. In the pinned base solver, alpha and section speed are computed before the final circulation update. Capturing those original force-law inputs reproduces the native moment to 2.1 × 10⁻¹⁷ N m over twelve replayed cases, including three flagged at half the bookkeeping threshold or greater. This leaves the original final-angle/Reynolds coverage convention and all twelve coverage outcomes unchanged. None of the 118 original reconstruction misses passed the polar screen. All controlled sign-audit cases passed their own final-gamma closure, polar and symmetry checks. [Focused closure regression](run/force-input-regression.csv) · [Force-law regression raw input and output](run/force-input-regression-raw.jsonl.gz) · [Full strip records](run/states.jsonl.gz)

## Force balance and finite commands

Each bounded search varies incidence and common elevon command to reduce vertical force and CG pitch residual at fixed speed, with every solver call initialized afresh. The previous speed supplies only the angle/command guess. The search allows incidence and each command within ±20°. The diagnostic residual checks are 0.01 N and 0.003 N m. An individual VSM solve can converge even when the bounded two-variable search misses its residual checks or produces a polar-unsupported candidate. The off condition has no thrust and generally retains a horizontal drag residual, so its lift/pitch solution is a fixed-speed diagnostic.

| Speed (m/s) | Power-off incidence / common command (°) | Vertical residual (N) | Pitch residual (N m) | Screened-in finite samples |
|---:|---:|---:|---:|---:|
| 16 | 2.40 / +9.17 | −0.00000 | +0.00000 | 23/24 |
| 14 | 4.25 / +4.47 | −0.00038 | −0.00001 | 17/24 |
| 12 | 7.52 / −0.88 | −0.017 | −0.063 | 1/24 |
| 11 | 14.80 / −19.98 | +0.00013 | −0.019 | 0/14 |
| 10 | 17.05 / −19.96 | −0.023 | −0.072 | 0/14 |
| 9 | 18.30 / −15.01 | −0.029 | −0.101 | 0/19 |
| 8 | 19.00 / −2.37 | −0.381 | −0.171 | 0/24 |
| 7 | 19.07 / −1.91 | −2.583 | −0.146 | 0/24 |

The last column is the numerical/coverage screen on the commanded state alone. The 12 m/s case fails the trim candidate gate. The checks find eligible weight/pitch candidates at sampled 16 and 14 m/s and a gap at the next speed, 12 m/s. Unobserved speeds between samples and validated recoverability remain open. At 11 and 10 m/s the negative pitch command approaches its travel stop while pitch balance still misses the check. At 8 and 7 m/s the lift and pitch misses coincide with unsupported aerodynamics, so the program does not assign a physical limiting speed. [Solve attempts](run/states.csv) · [Candidate residuals](run/residuals.csv) · [Commands and scores](run/finite-commands.csv)

The powered calculation adds the installed thrust vector and pitching moment at (0.427, 0, 0.016) m, with motor station (0.3947, 0, 0.016) m. It sets axial thrust from the diagnostic VSM drag, then checks the remaining vertical and pitch residuals and an available/demanded thrust lookup for the frozen 10×6 folding propeller. The 16 m/s row has a small conditional residual and evaluates to 0.573 N demand, 4.445 N catalog full thrust and a −0.00487 N m thrust moment. At 14 m/s its pitch residual is −0.0043 N m. At 8 m/s a positive formal thrust and small vertical residual still leave −0.148 N m pitch residual and a screened-out aerodynamic state. Drag uncertainty from the original ±0.005 CD calculation corresponds to ±0.194 N thrust at 16 m/s and ±0.051 N at 8 m/s for these fixed attitudes. The catalog demand remains in the tabulated test ranges at the sampled candidates. The 16 m/s available-thrust estimate is held at the top table coefficients and exceeds the wind-tunnel measurements by 1,455 rpm and blade Re 10,872. The available-thrust flags for every speed are in the residual table. Propeller flow, installation interference, actual cutout and measured installed drag remain unresolved. The [original 12 m/s AVL production point](../../fw3-issue-28/cruise/README.md) is a different solver’s force balance with its own drag, and remains a reference. [Catalog assumptions and residuals](run/residuals.csv)

![Speed diagnostics showing numeric trim gaps and finite combined responses](run/speed-diagnostics.png)

Pitch and roll changes in the figure are relative to the symmetric power-off candidate at the same speed, incidence and CG. Mixer commands are mean deflection and half the left-minus-right difference. The sweep visits finite steps of 2° and 5° and the intersection with a ±20° surface stop along eight single and combined directions. At 16 m/s the largest screened combined roll moment reaches +3.052 N m at left −20°, right +9.17°. The single-axis sweep at the +9.17° symmetric pitch setting can reach only ±10.83° differential before one surface saturates. The combined direction changes mean pitch and reaches 14.59° differential. At 14 m/s the largest tested single-axis differential rays are filtered at their ends and the largest screened single-axis sample is 5°, adding to the difference. Larger combined moments therefore describe the sampled travel geometry and modeled polar coverage. They do not establish usable reserve with weight, pitch and yaw recovered, and no required disturbance-response moment was supplied.

## Replay

Use the original pinned VSM and the same section data dependencies as the FX run, plus PyYAML 6.0.3 to read the frozen design declaration. Use a unique frozen extraction path and output directory. Retain one math thread. Cold and warm are repetitions of the archived coverage workload at 8.31 and 5.91 s including table construction. Frozen verification and section preparation took 0.46 s, signed tables 4.54 and 4.44 s, sign checks 15.20 s and the bounded searches and command sweep 70.83 s. The complete run took 112.64 s from the Python module entry and peaked at 383.1 MiB. The focus regression is a separate run and requires the original full run CSV. [Package and build identifiers](run/evidence.json) · [Installed VSM source hashes](../fx/build-provenance.json)

```powershell
$env:PYTHONPATH = 'src'
& $py -m tools.fw_study_1.controls.run --frozen $env:TEMP/b19-controls-frozen --output $env:TEMP/b19-control-run
& $py -m tools.fw_study_1.controls.geometry --frozen $env:TEMP/b19-controls-frozen --output $env:TEMP/b19-control-geometry
& $py -m tools.fw_study_1.controls.force_input_audit --frozen $env:TEMP/b19-controls-frozen --original $env:TEMP/b19-control-run/states.csv --output $env:TEMP/b19-control-run
& $py -m unittest tools.fw_study_1.controls.test_controls
```
