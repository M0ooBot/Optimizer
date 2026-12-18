# OpenFOAM cross-checks during optimizer development

**Continue from the [sealed M5 register](#optimizer-closure-and-later-cfd-results).** Keep optimizer development and the ongoing CFD workbench investigation independent. Use the [frozen M3 direct reference](https://github.com/M0ooBot/Optimizer/blob/ff8a8a5ff3849fbbca2e9c11f4ec24dd981317bf/docs/studies/fw-integration/m3/README.md) at `ff8a8a5f`. Bind each comparison to the mission, geometry, solver settings and direct evidence. Use the archived centre trough to test the warning mechanism. Use current optimizer outputs to detect new errors.

Use discrepancies to investigate assumptions and code. Agreement between simulations cannot validate the aircraft. Keep the existing [FW-4 acceptance review](../PLAN-FLYING-WING.md#8-fw-4-cfd-spot-check-cfd-repository) separate. The designer launches or approves new CFD solves in the CFD workbench. Routine optimizer requests, benchmark clocks, scores and requirement decisions stay independent of OpenFOAM.

## Review schedule

Run the following checks even when no anomaly has been reported. Reuse saved results when their inputs, method versions and evidence hashes match. One review can cover overlapping checkpoints if it records every applicable comparison.

| When | What to check |
| --- | --- |
| At M4 entry | Reproduce the archived warning in §1. Then exercise the current AVL adapter at the [matched bare B19 point](https://github.com/M0ooBot/Optimizer/blob/f70728d37383ebdd43f738e96f16a53393c40ead/docs/studies/fw-integration/m2/avl.md#direct-references) and compare its strip loads with both archived CFD meshes. Record the initial coverage of the stability, cruise trim, control and launch cases in §2. |
| Each change to geometry export, solver, controls, force extraction, matching or warning logic | Run the offline regression tests and compare results from the changed path with the last reviewed revision and compatible CFD. Include a case that actually exercises the change. The bare B19 case alone cannot test fins or deflected controls. |
| M4, each approximation and the combined set | Compare the current direct and reduced paths against frozen M3 cases. Where CFD matches, compare both paths with it. Track changes in governing stations, control demand, margins and candidate ordering. |
| M5, each change to scheduling, caching or reuse | Repeat matched cases with fresh and retained workers, eligible session reuse, serial and concurrent execution, and reversed completion order. Start a fresh stock AVL process per point and retry. Check case identity, forces, moments, coverage and warnings. Include a same-size mesh with different geometry to expose stale results. |
| M6 and each later release | Replay the reference cases, confirmed defects and a held-out case. Verify that saved results, Plane UI and agent summaries agree on warnings and missing coverage. Review open findings before recommending adoption. |
| Every design batch, including after release | Before ranking, select an ordinary candidate by a recorded rule and rotate through geometry families. Review it alongside the leading candidate, its parent and any flagged cases. Recheck the selected finalist before handoff. For a single candidate, compare it with its parent when available. |

**Separate recurring comparisons from new solves.** At each checkpoint, compare the current revision on a covered reference case and seek matching CFD for the selected cases. An unchanged reference can reuse a verified result. Record which comparisons were reused. If a new geometry or condition is uncovered, retain the optimizer comparison and mark CFD coverage missing for that case. Never transfer a B19 result to another geometry.

At each batch and milestone review, check the CFD workbench’s current studies and queued cases first. Link a matching investigation to the existing finding. For an uncovered question that could change a decision, propose the smallest additional comparison with an expected cost. Keep new solves subject to designer approval. A pending solve leaves the affected question open while unrelated work continues.

### M5 coordination with the CFD workbench

M5 carried the [M4 entries](https://github.com/M0ooBot/Optimizer/blob/e717be8c511b586253650d4dc3cea6f73b42ba0b/docs/studies/fw-integration/m4/cfd/LEDGER.md) into a shared discrepancy register. Preserve both archives. Give each finding a stable ID and link the matching CFD study and optimizer cases in both directions when available. The workbench owns mesh, transition and validation changes. The optimizer owns matching, decision impact and regression tests. No fresh CFD solve is required for M5 completion.

- **Pin both sides.** Record the optimizer revision and case hash, CFD study and run IDs, solver build, turbulence and transition configuration, geometry and mesh hashes, controls, operating conditions and numerical support. Retain previous comparisons when a method changes.
- **On either project's update**, repeat affected reference comparisons with the other side held fixed. If both methods change, separate the two effects where evidence permits. Otherwise report the change as unattributed. Carry the finding forward if evidence is missing or physically incompatible.
- **Start with the open M4 questions.** The [matched bare-wing replay](https://github.com/M0ooBot/Optimizer/blob/e717be8c511b586253650d4dc3cea6f73b42ba0b/docs/studies/fw-integration/m4/cfd/README.md) covers one condition on two grids. The [prepared finned cases](https://github.com/M0ooBot/Optimizer/blob/e717be8c511b586253650d4dc3cea6f73b42ba0b/docs/studies/fw-integration/m4/cfd/PREPARATION.md) still need compatible evidence for sideslip and actual deflected trim. Check the two flow5 pitch discrepancies separately from OpenFOAM. Reuse the independent W12 equation reconstruction when inputs match. It leaves physical rate derivatives and inertia unvalidated.

### Optimizer closure and later CFD results

At the first follow-up checkpoint, carry all ten open IDs (FW-CFD-01 through FW-CFD-08 and FW-FLOW-01 through FW-FLOW-02) from `docs/studies/fw-integration/m5/cfd/LEDGER.md` at `6d179cbd8fedd8c78f88b3c87563ea59f6995aa6` into `docs/studies/fw-integration/m6/cfd/LEDGER.md`. Preserve the source revision, evidence references, owners and next checks. Use that single successor register for both the M5 follow-up and M6. Never add or change files inside the sealed M5 inventory. Once a later inventory is sealed, continue in a new version linked to it.

**Close M6 against a dated evidence snapshot.** Perform the scheduled release review with available records. Record the last inspected workbench revision, matched runs, missing or incompatible cases and investigations still computing. For each open question retain its ID, affected predictions and recommendations, permitted use, owner and next check. M6 completion and adoption of eligible development methods do not require completion of the CFD campaign. Keep explicit adoption approval, optimizer acceptance tests and the separate FW-4 review in force.

If a discrepancy could reverse a decision, leave that conclusion open and restrict the affected use. A confirmed defect requires correction and regression evidence or exclusion of the affected method from adoption. Unrelated work can proceed. Pending, failed and unmatched cases confer no validation.

**Review later evidence.** At the next checkpoint inspect newly published, versioned results and repeat the affected comparisons. Record the review even if nothing matched. No automatic transfer is assumed. If the conclusion changes, append the finding, link the affected releases, runs and design recommendations, and reopen the relevant decision. Preserve earlier evidence. For an optimizer defect, add a regression case, verify the fix and revisit the affected variants before restoring the claim.

Test this handoff offline with a pending case followed by a compatible result that challenges an earlier recommendation. Verify the release record preserves the original uncertainty, the affected advice is revisited and unrelated conclusions stay intact. Exercise a mismatched geometry as a negative control.

## 1. Prove the check can catch the old centre trough

Start with an offline replay of [Issue 28](https://github.com/M0ooBot/Optimizer/blob/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw3-issue-28/baseline/README.md). Bind the [strip forces](https://github.com/M0ooBot/Optimizer/blob/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw3-issue-28/baseline/b19-4deg-binned.csv) to the [geometry manifest](https://github.com/M0ooBot/Optimizer/blob/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw3-issue-28/baseline/manifest.json), [case scorecard](https://github.com/M0ooBot/Optimizer/blob/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw3-issue-28/baseline/p03-scorecard.json) and [CFD records](https://github.com/M0ooBot/Optimizer/blob/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw3-issue-28/cfd/README.md). Use the bare B19 wing at 4° and 9.649435 m/s with neutral elevons. Read the archived lifting-line output only. This replay starts zero solvers.

| Archived series | Sum of strip lift (N) | Lift share within ±150 mm |
| --- | ---: | ---: |
| Replay LL16 | 1.56438 | 23.86% |
| Replay AVL | 1.87759 | 52.80% |
| OpenFOAM, 438k | 2.13515 | 49.54% |
| OpenFOAM, 719k | 2.33546 | 49.70% |

Sum the archived bin forces to reproduce the table and shares to 0.01 percentage point. Report closure separately against each solver total. The AVL strip sum is about 0.0000434 N below its printed total. Mesh refinement changed total CFD lift by 9.38% and the central share by only 0.16 percentage point. Preserve both observations.

For lift per unit span and cumulative plots, follow the [overlap and coverage rules](../FW_RESULTS_AND_DIAGNOSTICS.md#4-compare-the-same-quantity). The overlay ends at ±473.708 mm while the native CFD bins extend to ±475 mm. Recover each source's actual boundaries before calculating N/m. Report uncovered force and any within-bin assumptions. Show the ±50 mm and ±150 mm regions.

For this regression only, flag a central share more than 10 percentage points from **both** CFD values. Check that the archived AVL curve avoids this particular warning, that comparing a curve with itself produces no discrepancy and that a finned or mismatched case is refused. The 10-point threshold tests the warning mechanism. It has no authority over new designs.

Also test a symmetric redistribution from inside ±50 mm to the 50–150 mm bands that preserves total lift and the ±150 mm share. Verify that the inner share and spanwise difference expose the change even though the 10-point test stays quiet. Remove a strip and verify that the affected comparison becomes unchecked. Calibrate new warning thresholds on positive and negative controls before use on candidates.

## 2. Compare current results with the direct references

**Investigate the cruise stability failures first.** The [M3 cruise records](https://github.com/M0ooBot/Optimizer/blob/ff8a8a5ff3849fbbca2e9c11f4ec24dd981317bf/docs/studies/fw-integration/m3/expanded/expanded-cold-cases.csv) show 24 failures each for W6 and W12. Begin with `warm-high.cruise.pack_aft.off`, the lowest modeled directional stability and Dutch-roll damping, and include `cold-low.cruise.pack_forward.level` as the closest case to both limits. Preserve each case’s own mass, CG, inertia, trim and thrust assumptions. Compare aerodynamic contributions separately wherever the CFD setup omits powered effects.

### Directional stability and Dutch roll

1. **W6, steady sideslip.** Use the finned full-span wing with controls fixed at the selected trim. Match speed, angle of attack, geometry and moment reference. At zero and equal positive and negative sideslip, compare yawing and rolling moments with AVL. Estimate Cnβ and Clβ by central differences per radian in the same axes with the same reference span and area. Check signs, the zero-sideslip bias, a second perturbation size and mesh sensitivity. Record whether the disagreement could change the 0.040 per radian Cnβ minimum or the negative Clβ requirement.
2. **W12, independent dynamics calculation.** Rebuild the lateral equations from the saved derivatives and matched mass and inertia tensor, including products of inertia. Check rate normalization, axis transformations, units and signs independently of the optimizer’s mode routine. Compare eigenvalues, Dutch-roll damping ratio against 0.080, spiral behaviour and roll time constant. Vary individual derivatives and inertia within justified bounds to identify which inputs drive the shortfall.
3. **Keep the evidence separate.** Replacing only the steady sideslip derivatives in a sensitivity calculation leaves rate derivatives and inertia unverified. Steady OpenFOAM cannot establish Dutch-roll damping. If the outcome depends on those inputs, record the need for independent dynamic evidence, such as forced-oscillation data or measured motion. Keep the original W6 and W12 results visible.

### Cruise trim, controls and loading

Reuse compatible saved cases before proposing new solves. Record the expected decision impact and comparison tolerances before examining new results.

| Question | Comparison |
| --- | --- |
| Does the cruise trim balance transfer? | For warm expected forward B19 at 12 m/s, check the archived neutral sweep separately. Then reproduce the finned power-off trim at 5.89444° angle of attack and +4.86756° symmetric elevon with the actual deflected geometry. Report lift relative to weight and pitch moment about the same CG before retrimming. Check powered level cruise separately at 5.89828° and +4.74482°, including installed thrust and its moment exactly once. Identify omitted slipstream, torque and drag moments. |
| Does the control response have the expected sign and size? | Perturb both elevons symmetrically for pitch and differentially in both directions for roll. Compare moment changes, span loads and remaining travel at matched conditions. |
| Does loading shift unexpectedly at launch? | Select representative 8 and 10 m/s conditions from M3. Match attitude, controls and propulsion assumptions. A power-off comparison can check aerodynamic loading only. Leave powered balance, stall and release behaviour open where the required physics is absent. |
| Is the optimizer exploiting a model weakness? | Compare a candidate with its parent after a large predicted gain, unusual centre or tip loading, a changed control sign or a ranking reversal. Isolate one geometry change where practical. Compare the direction and size of the change across methods and grids. |

The [archived neutral pitch discrepancy](https://github.com/M0ooBot/Optimizer/blob/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw3-issue-28/RESULTS.md#w7-cruise-and-trim) motivates the first deflected case. Its equivalent command shift is a sensitivity estimate. A neutral-control result cannot establish the deflection required for trim.

## 3. Decide what the comparison supports

1. **Check geometry independently.** Overlay sections cut from the final CFD wall mesh on the intended wing at the centre, planform breaks, hinges and tips. Check span, chord, twist, thickness, fin junctions, control signs and trailing edges. Record units, axes, atmosphere, reference area, CG and moment signs. Compare uncut geometry with uncut geometry. Keep any future motor or disc cutout in a separate case and W9 open.
2. **Check numerical sensitivity.** Retain force and moment histories, residuals, mass imbalance, wall resolution, turbulence and transition assumptions. Use three systematically refined grids for selected convergence studies. Report sensitivity by quantity. Check the setup against the [measured FX wing](https://github.com/M0ooBot/Optimizer/blob/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw3-issue-28/cfd/README.md#measured-4-result) before relying on absolute pitch or drag. Keep unresolved transition, separation and stall visible.
3. **Compare like quantities.** Start at matched angle and controls. Compare load shape at matched total lift only when both methods bracket that lift. Preserve native strips and conservatively integrate onto common span bands. Report forces in newtons alongside shares. Omit shares near zero total lift. Keep mesh sensitivity, model disagreement and measurement error distinct.
4. **Investigate material disagreements.** Flag a persistent sign or load-shape reversal, an unexplained departure beyond the predeclared comparison band, or a difference that could change a margin or ranking. Check geometry, units, strip integration and reference points first. Then vary mesh or model assumptions independently. If the evidence remains ambiguous, identify the affected conclusion and leave it open. Continue unrelated work.
5. **Preserve the finding.** Save the paired inputs, hashes, plots, numerical checks, affected decisions and disposition with replay instructions. Turn confirmed optimizer defects into regression tests that fail before the fix and pass afterward. Repeat affected checks when the solver, geometry adapter or approximation changes. Never average conflicting results, automatically tune to CFD or reject a candidate on CFD disagreement alone.

## 4. Carry findings forward

Append a dated comparison record to the development study at every checkpoint. Identify the revision, candidate and parent, selection reason, physical state, method and mesh identities, evidence links and tolerances. For each quantity record the current value, change from the previous review, difference from each compatible CFD result, mesh sensitivity and decision impact.

Distinguish agreement within the declared band, disagreement, missing or incompatible data, and unresolved numerical or physical support. Count reviewed and uncovered cases separately. A missing match or failed convergence cannot count as agreement. Carry each open finding into the next review with an owner and next check. Close it only with linked evidence explaining the discrepancy or demonstrating the fix. Preserve the earlier result and the scope of any remaining uncertainty.
