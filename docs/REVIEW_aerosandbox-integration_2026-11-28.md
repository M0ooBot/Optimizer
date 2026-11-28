# Review: AeroSandbox integration (2026-11-28)

Reviewed on main at 48f0339f by a subagent, against aerosandbox 4.2.10 and neuralfoil 0.3.3 (the uv.lock pins). Scope: how the Optimizer calls AeroSandbox and reads its results. The library itself was taken as correct. Findings were confirmed with small repro scripts unless marked plausible. These are inputs to the build plan, not yet fixed.

## Findings, most severe first

1. **High, confirmed, kept code. Static margin is measured at zero pitch-control deflection, not at trim.** `aero.py:366` passes 0.0, and `solve.py:1720-1728` builds the optimizer's margin runs on the undeflected airplane. NeuralFoil models a control deflection as a change in section angle of attack, and the NACA 0009 tail's lift curve is strongly nonlinear near zero, so the trimmed airplane's margin differs:

   | Aircraft | V (m/s) | Trim deflection | SM at 0° | SM at trim |
   |---|---|---|---|---|
   | vtail spec | 10 | -3.9° | 0.131 | 0.246 |
   | speed_sample | 18 | -5.4° | 0.730 | 0.969 |
   | vtail parametric | 16 | -6.5° | 0.857 | 0.800 |

   The error exceeds the 0.07-wide margin window and changes sign between aircraft. The optimizer, the numeric re-check and the sign-flip diagnostics all used the same zero-deflection assumption. Evaluate the margin with the trim deflection held fixed throughout the alpha sweep.

   **MVP-0 remeasurement.** The [FINDINGS §22.1 replay](FINDINGS.md#221-the-pitch-stiffness-sign-change-disappears-at-the-historical-points-held-trim) reproduced the original low-alpha flip at zero ruddervator deflection. At 10.5 m/s and matched lift, the held-trim sweep gave positive local slopes on 4, 8 and 16 panels with and without the Munk correction. The Munk-corrected fitted margin moved from 0.2206 to 0.2120 under refinement. On the frozen 1.8 kg spec aircraft at the same speed and CG, local slopes likewise stayed positive and the fitted margin ranged from 0.2269 to 0.2188. The historical speed corresponds to roughly 79,100 freestream Re at the tail tip. Tail-tip Re 46,000 is below modeled stall speed at the spec weight. A reduced-lift, matched-CL sensitivity sweep through that Re retained positive surface-only local slopes, with a separate high-alpha sign change when the Munk gradient was applied to each interval. See §22.1 for the trim assumptions and reproducer.

2. **Medium, confirmed. `LL_VORTEX_CORE_RADIUS = 1e-4` is not a 0.1 mm core.** The library applies it to terms with units of length and length squared, so the effective smoothing radius is about 7 mm near a vortex and about 10 mm at a tail 0.5 m behind the wing, where the tail's downwash comes from. On speed_sample, Cm moves from -0.073 to -0.134 and the margin from 0.852 to 0.915 at the optimizer's 4 panels. On vtail spec the margin moves 0.0046 at 16 panels, over the 0.002 tolerance. The mesh-convergence check holds the radius fixed and cannot see this. FINDINGS §18 reasons in the wrong units; 1e-6 already removed the negative drag. Never pass 1e-4 to the VLM: lift scattered 0.44 to 0.60 across meshes, against 0.403 to 0.405 at the default.

3. **Low now, blocks planned work. The VLM ignores control deflections.** Elevator, aileron and rudder at +10° gave results identical to the undeflected airplane. Control and authority numbers go to AVL (spec section 1).

4. **Low. Inconsistent air properties and NeuralFoil model size.** The lifting line uses AeroSandbox's standard sea-level atmosphere; our Reynolds formulas use 1.81e-5 and 1.225, about 1.2% lower. The lifting line runs NeuralFoil "medium"; the stall and tripped checks use "large". There is no altitude input.

5. **Low. Misnamed control surfaces fail silently.** `_run_ll` defaults to "ruddervator", `static_margin()` has no control-name argument, and AeroSandbox ignores unknown names, so a typo means no control and no error.

6. **Low. Reference chord and span conventions differ by aircraft.** vtail uses mean geometric chord and projected span; speed_sample uses mean aerodynamic chord and arc span.

7. **Low, blocks WingBuilder geometry.** Stall, gust and tripped checks read only the root airfoil of `wings[0]`, and stall stations use spanwise position only.

8. **Low. The model fingerprint omits library versions.** An aerosandbox or neuralfoil upgrade would reuse old checkpoints.

9. **Low, plausible. Vertical CG is ignored.** The moment reference is always `[x_cg, 0, 0]`. For a CG 30 mm off the wing plane, Cl_beta could be off by about 10%.

10. **Low, GUI only.** The live viewer meshes with even spacing while the lifting line uses cosine spacing, so strip colours land at the wrong spanwise positions.

11. **Low, probably dropped code.** The winglet study's span efficiency uses wing-only span for the winglet-on case.

## Checked and correct

Degrees and radians; result keys (forces in wind axes, moments in body axes, normalised by the airplane's reference values); mirrored wings not double counted; one-sided ailerons mirrored with flipped sign; sub-panels inherit control surfaces; standard sign conventions (positive sideslip is wind from the right; "Cn_beta > 0 stable, Cl_beta < 0 stable" matches); trim residual checks; tripped-transition inputs; motor-model units; fuselage kept off the aero model; no deprecated API.

## What this means for the planned work

**Curved WingBuilder geometry.** The lifting line handles it: a 30-section wing with a 75° continuous curl ran in 0.3 s at 1 panel per section, within 0.1% and 0.7% of 4 panels; use 1 to 2 panels per section when sections are dense. Model a winglet as part of one continuous wing; a separate winglet wing gave CL = 123 in the VLM. The code assumes `wings[0]` is the main wing, uses its root airfoil and defaults to arc span, and the mass model places the CG at root leading edge plus 0.45 chord, ignoring sweep. A control surface covers only the span from its own cross-section to the next, so an aileron must be attached to every cross-section in its span.

**Asymmetric deflections and sideslip.** Only the lifting line handles them in AeroSandbox. Rudder +10° gave Cn +0.019 (nose right), opposite to the usual convention, so the sign must be calibrated. Aileron ±10° also drops lift from 0.48 to 0.38. The directional check rejects any mesh whose Cn is not mirror-symmetric about zero sideslip, so every asymmetric case would come out unreliable. `trim` and `_run_ll` take one control name, and the viewer's strip loads assume zero sideslip. NeuralFoil's flap model has no flap pitching moment and is linear at any deflection, so trims at 20 to 30° are extrapolation.
