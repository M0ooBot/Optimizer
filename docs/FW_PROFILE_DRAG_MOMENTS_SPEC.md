# FW direct AVL profile forces, trim and lateral stability

Implementation handoff for [Optimizer issue 30](https://github.com/M0ooBot/Optimizer/issues/30). Target the direct evaluator on [main at 37fd7dce](https://github.com/M0ooBot/Optimizer/tree/37fd7dceab75f22e316408363d03e052ad3a37ad) or its successor. This is a proposed model and validation plan. No implementation or completed validation is included.

## Decision

Use the existing matched-lift NeuralFoil calculation to produce a force vector at each AVL strip quarter chord. Sum those forces and their moments about the installed CG. Solve trim with these loads, then differentiate the profile contribution at fixed corrected trim for W6 and W12. Keep AVL inviscid throughout production calculations.

The issue's estimate of about −0.006 in yaw damping is a useful check on one wing. It cannot determine the correction for another wing. In the historical case at `2b80c10`, changing only yaw damping left the worst W12 perturbation and W6 yaw stiffness failing. Winglet sizing is a subsequent design decision.

**Keep comparison criteria fixed.** [FW-1's provisional nominal W6 threshold changed](https://github.com/M0ooBot/Optimizer/commit/37fd7dceab75f22e316408363d03e052ad3a37ad) from 0.040 to 0.025 per radian after the issue was filed. Read and record the limits and bands bound to each fixture. Use the same inputs, limits, bands, mass properties and geometry for every model variant in a comparison. Preserve historical verdicts under their original criteria.

## 1. Compute one set of physical loads

Work in `src/planeopt/fw_successor_profile.py` and reuse the geometry already checked in `fw_successor_native.py` and `fw_successor_avl.enrich_avl`. Join the FSB quarter chords to the STRP section demands by strip ID. Reject mismatched, duplicate or missing entries. Compute moments about the installed CG.

**Use one reference for stability.** Require the native AVL reference to equal the installed CG for the baseline stability derivatives (ST) at corrected trim and for every signed perturbation. `enrich_avl` transfers total moments between references but leaves ST derivatives at their native reference. An off-CG static observation can supply transferred loads. Obtain a CG-referenced baseline at the same fixed commands before combining derivatives, or mark the affected checks unresolved. Record and verify the reference coordinates for each state.

Use right-handed body axes forward, right, down. Geometry axes are aft, right, up. Convert both ends of a moment arm consistently. Let **u** be the velocity of the aircraft relative to the air, so drag opposes **u**. Angles in these equations are radians. Use the solved angle and actual command and rate state, including both wings and canted tip strips.

```text
R = [[ cos α, 0, sin α],     body to stability axes
     [     0, 1,     0],
     [-sin α, 0, cos α]]
aᵢ = diag(-1, 1, -1) (quarter_chordᵢ − CG)
u∞ = V Rᵀ [cos β, sin β, 0]ᵀ
uᵢ = u∞ + ω_body × aᵢ
Vᵢ = |uᵢ|
qᵢ = ρ Vᵢ² / 2
Fᵢ = −qᵢ Aᵢ Cdᵢ uᵢ / Vᵢ
Mᵢ = aᵢ × Fᵢ
```

Use the full local onset speed for Reynolds number, Mach, dynamic pressure and direction. Retain the existing strip area, streamwise chord, hinge deformation, confidence rules, polar window and Reynolds rounding policy. Round once after evaluating the local Reynolds number. Exclude induced velocity from this drag direction. This is an attached-flow approximation. Quarter chord is an explicit force application convention, consistent with AVL 3.52's viscous strip force in `src/aero.f`. Do not add NeuralFoil section pitching coefficients as a second moment model.

**Preserve the lift being matched.** In the inspected AVL 3.52 source, `aoutmrf.f` writes `CL_LSTRP` as STRP `cl`. In `aero.f` it projects strip force onto the strip lift direction. The word “local” describes the direction. Check the linked executable's normalization against dimensional FSB forces. For the freestream-pressure convention, use

```text
L_targetᵢ = q∞ Aᵢ cl_STRPᵢ
cl_lookupᵢ = L_targetᵢ / (qᵢ Aᵢ)
```

Keep the AVL lift projection for this first model. Store both coefficients. A rate changes AVL loading as well as local pressure. Applying the pressure ratio twice, or using the unperturbed strip lift for both signs, changes the derivative. A zero-rate, zero-sideslip replay at identical angles must recover the current lookup and scalar drag to numerical precision.

Preserve the raw AVL totals, moments, derivatives and strip records. Save profile force and moment separately, with reference, axes, policy version and coverage. Require finite positive local speeds and valid inputs. Keep known partial sums diagnostic only. Missing profile support must identify the affected strips and reason, including on power-off rows. Reject duplicate viscous drag under the existing `CDvis` check.

## 2. Close trim on the combined loads

Change `DirectEvaluator._forces`, `_trim_state` and `trim` in `fw_successor_direct.py`. Use the same model in any enabled direct powered correction in `fw_successor_reduction_powered.py`.

* Keep the existing Trefftz convention. Replace AVL's near-field axial drag with its Trefftz drag once, then add the profile vector once. In body axes the aerodynamic force is `F_AVL + (D_AVL − D_Trefftz) Rᵀ eₓ + ΣFᵢ`, where `eₓ` is the forward stability-axis unit vector. Keep the AVL moment about the CG. This axial drag substitution adds no separate strip moment.
* Add installed thrust and its moment once. Set the pitch residual from the body Y component of `M_AVL,CG + ΣMᵢ + M_motor,CG`. Derive normal and axial residuals from the same modeled force and existing gravity projections. Distinguish the sum of strip drag magnitudes from the axial projection used for power. At straight trim, axial drag must equal Trefftz drag plus the existing profile sum at those angles.
* The current power-off solver repeatedly constrains native `Cmtot=0`. Use that solve as a seed only. Subsequent calls must allow nonzero AVL pitch moment to balance the profile moment. A fixed-command correction using the existing AVL Jacobian is a suitable first approach. Recompute the combined residual after every correction. A cheap inviscid seed may skip profiles, but cannot establish convergence.
* Remove the current dependency on first passing the inviscid pitch tolerance before computing profiles. Check full support and combined residuals before the power-off early return or setting `aero_status=supported`. Preserve existing applicable tolerances, travel limits, thrust delivery rules and iteration bounds. If the solve runs out of support or budget, retain the attempt and mark the dependent result unresolved. Preserve explicit inviscid-only diagnostic calls and zero-speed static thrust behavior.

## 3. Linearize once per distinct supported cruise trim

Generate the perturbations in the direct evaluation path before mission assessment. Reuse only identical bound states. Keep `fw_successor_mission._cruise_stability` a consumer of saved evidence so replay and reporting never launch solvers. Leave the generic `mvp_fw_lateral` mechanics and other solver paths unchanged.

Hold speed, atmosphere, CG, geometry, alpha, control commands and propulsion fixed. Use independent positive and negative perturbations of β in radians, normalized stability roll rate and normalized stability yaw rate. Convert β to degrees at the evaluator boundary. For rates use

```text
p̂ = p′ b/(2V)       r̂ = r′ b/(2V)
ω_body = Rᵀ [2V p̂/b, 0, 2V r̂/b]ᵀ
g = [(R ΣFᵢ)y/(q∞ S), (R ΣMᵢ)x/(q∞ S b), (R ΣMᵢ)z/(q∞ S b)]
Δ[:,j] = (g(+hⱼ) − g(−hⱼ)) / (2 hⱼ)
```

Run AVL at each sign to obtain the changed strip demands. Re-evaluate the section lookups and local velocities. Do not retrim or constrain lift during a perturbation. Difference only profile loads. Add each increment once to AVL's ST derivatives evaluated at the corrected trim. See the [AVL User Primer, output and axes](https://web.mit.edu/drela/Public/web/avl/AVL_User_Primer.pdf#page=28).

| Consumer | Combined terms |
| --- | --- |
| W6 directional stability | Clb, Cnb |
| W12 lateral modes | CYb, CYp, CYr, Clb, Clp, Clr, Cnb, Cnp, Cnr |

Pass the combined values into the existing checks with their original limits and bands. Preserve all eight W12 one-at-a-time perturbations and report nominal and worst outcomes separately. A failed rate pair blocks corrected W12 but need not block W6 when the sideslip pair and trim are supported. A failed sideslip pair blocks both. Keep raw diagnostics visible without silently substituting them for corrected evidence. W2 longitudinal derivatives and launch roll derivatives are outside this change and must retain their existing source labels.

Save raw, increment and combined tables, actual step sizes and units, signed state references, coverage, failure reasons and solver counts. Update `fw_successor_stability.py` evidence links and displayed method labels so the reader can trace the values actually used. Version the model and cache identity. Older records must remain readable as their original results.

### Reuse across grid and cruise cases

`fw_successor_mission._state_key` and `fw_successor_roster.ready_off_signature` can match a grid row to a cruise row. A grid result may supply the corrected trim while lacking the signed observations for W6 and W12. Keep the trim and its observation hashes immutable.

Store the derivative evidence separately and link it to the corrected trim's observation hash, bound inputs, installed CG, solver identity, model policy and perturbation steps. When a cruise request reuses a grid trim, schedule any missing derivative work under a designated cruise case before assessment. Reuse existing signed evidence only when the key and required pairs match. Record failed pairs explicitly and apply the support rules above. A case that only references another case's completed work makes zero native calls. Preserve both evidence links through batch merge and replay.

### Native call allowances and reporting

Before dispatch, reserve **six native calls per distinct eligible cruise trim per step set** for the three signed pairs. Apply the same rule to explicit rechecks. Reserve a separate baseline call if a CG-referenced observation must be obtained. Keep the existing trim iteration and powered correction limits intact. Grid-only runs, trim iterations and cases that only reuse completed evidence receive no perturbation allowance.

* Publish separate limits for trim or powered checks, any additional baseline and signed perturbations in `fw_successor_routine_plan.py` and `fw_successor_routine_report.py`. Include their sum in the per-case allowance in `fw_successor_runtime.py`.
* In `fw_successor_optional.py`, compare powered check counts only with the calls made for those checks. Validate derivative work against its own bounds. Reconcile the total with native attempts, process starts and saved evidence in the runtime, including partial failures.
* Charge each started call once to the case that performed it. Honor the existing deadline. Save completed signs and reasons for any missing signs when interrupted. Preserve valid trim evidence and mark dependent checks unresolved when their required evidence is missing.

## 4. Validation on the implementation device

1. **Analytic tests.** With equal fixed-Cd strips at ±b/4, zero alpha, zero sideslip and arms confined to the lateral axis, confirm zero yaw at rest, opposite yaw for opposite rates and `ΔCnr = −CDprofile/4`. Here CDprofile uses both strips and the aircraft reference area. For general lateral stations the axial-speed-only limit is `−4 Σ(yᵢ² Dᵢ)/(q∞ S b²)`. Test a vertical offset for pitch sign, a longitudinal offset for the force-direction term, and a nonzero alpha for rate rotation. Verify moment transfer between references.
2. **Integration tests.** Check zero-rate drag parity, dimensional lift matching under rotation, no double counting, convergence with nonzero native pitch moment, and an unsupported strip at baseline and at just one perturbation sign. Cover both powered and power-off trim, stale evidence and budget exhaustion. Extend the existing profile, direct, mission and stability tests. An optional independent check is a separate constant-Cd AVL CDCL run minus an inviscid run at the same commands. Disable the external profile addition for this comparison.
3. **Convergence.** Start with ±0.005 and ±0.010 for each normalized rate and ±0.25° and ±0.5° for sideslip. Compare all nine increments, signs, raw AVL finite differences against ST, and final mode metrics. Use absolute differences near zero. Investigate changes in branch support, print precision or a verdict flip with a third step before selecting production steps. Treat an unresolved numerical ambiguity affecting a verdict as unresolved evidence.
4. **Cruise comparison.** Use a reproducible repository FW fixture such as B06 from `tools/fw_successor_fixtures.py`. Run its full applicable cruise roster including both power modes, days, mass cases and pack placements. Compare the unchanged baseline, corrected trim with raw AVL derivatives, and corrected trim with combined derivatives. Record alpha, elevon, pitch residual, drag, thrust or power, Clb, Cnb, Cnr, Dutch roll damping, roll root, spiral root and doubling time where applicable, W6 and W12 nominal and worst outcomes, missing coverage, runtime and native calls. Explain every change of verdict. A passing aircraft is not an acceptance condition.

### Runtime acceptance checks

| Scenario | Required outcome |
| --- | --- |
| Optional powered cruise succeeds, then runs an explicit recheck | Each complete step set uses six signed calls. Powered check limits hold and final reporting reconciles actual counts. |
| One yaw-rate sign fails or the deadline expires | Count every started call, retain partial evidence and finish reporting. A complete sideslip pair can still support W6. W12 remains unresolved without both rate pairs. |
| Grid first, cruise first, then merge the batches in either order | Identical bound cruise cases recover the same derivatives and verdicts. The original trim hashes stay intact. Cases reusing completed evidence start no solvers. Replay starts none. |
| A cached static observation has an off-CG native reference | Transferred loads remain usable. Combined derivatives require a fresh or previously verified CG-referenced baseline. |

### Optional reproduction of the issue case

Use the **original open-tip S2.3** geometry only if its exact inputs are available. The working study label was `te_80_66_0_65_12_40`, case `warm-expected.cruise.pack_forward.off`. The study was local and is not assumed to ship with the repository. Match the [issue's inputs and evidence](https://github.com/M0ooBot/Optimizer/issues/30) before comparing. The reference point has 294 supported strips, 12 m/s, 660.3 g, α 6.88156°, elevator −1.43355°, profile drag 0.25443 N and raw Cnr −0.018705.

An exploratory quarter-chord calculation at that point gave about −0.00149 N·m of profile pitch moment against a 0.0003 N·m trim tolerance. An initial correction moved the elevon to about −1.52°. The coupled derivative investigation stopped before completion. These are debugging clues only. Do not use them as acceptance thresholds or claim an S2.3 replay from a substitute fixture.

## Completion evidence

Deliver the implementation, deterministic tests, a reproducible native comparison and a per-case report with the solver version and executable hash, revision, fixture identity, model policy, step study and performance cost. Preserve the original optimizer evidence. Any proposal to change thresholds, model uncertainty or wing geometry requires a separate design decision.
