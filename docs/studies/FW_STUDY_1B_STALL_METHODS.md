# Study 1B | Can we predict which wing changes improve stall resistance?

Experimental brief · 14 December 2026 · Run after Study 1 and review before Study 2

**Decision for the optimizer.** Can any of three inexpensive methods reliably identify a better design at the same lift demand? Separately, can any method predict an absolute first local limit or the observed onset of separation? Report a decision for each quantity and design variable. A useful answer may be limited to one regime or may be that all three must abstain.

Keep production, W7, P1, launch, CG and ranking decisions unchanged. This study cannot authorize a launch or establish minimum controllable speed. Leave CFD, new solver development, flow5 integration and GPU testing to separate work.

## Handoff and evidence

Read this brief on the planning branch. Run the study in a separate experimental branch based on [Study 1 at e5315509](https://github.com/M0ooBot/Optimizer/tree/e5315509e90fca25a7b00b40b761a79d5dc65e8e), full commit `e5315509e90fca25a7b00b40b761a79d5dc65e8e` on `codex/fw-study-1`. The planning branch does not contain the frozen experiments. Copy the brief into the new evidence package with its source revision or hash.

From the experimental checkout root, run both offline checks before comparisons and again at handoff.

```sh
python -m tools.aero29.verify_evidence
python -m tools.fw_study_1.verify
```

Start with the [Study 1 report](https://github.com/M0ooBot/Optimizer/blob/e5315509e90fca25a7b00b40b761a79d5dc65e8e/docs/studies/fw-study-1/README.md), its protocol and holdout register. Follow its case-specific environment instructions. Reuse the original B19 archive, LL and AVL comparison in `docs/studies/fw3-issue-28/baseline/` and the replay, geometry and section records in `docs/studies/fw-study-1/`. Preserve both inventories. Put new tools in `tools/fw_study_1b/` and evidence in `docs/studies/fw-study-1b/`.

## 1. Freeze the comparison before inspecting new predictions

Commit a protocol, case manifest and validation register first. Declare geometry versions, test and tuning cases, operating states, axes, transition assumptions, mesh levels, thresholds, interpolation rules, uncertainty estimates, scoring coverage and finite work limits. Record amendments separately with reasons. Retain failed cases and original outcomes. Use the [Study 1 geometry checks](https://github.com/M0ooBot/Optimizer/blob/bddcbb05dd38c140ee221caa733a37c4f073a906/docs/studies/FW_STUDY_1_STALL_BRIEF.md#geometry-validation-and-sensitivity) for new specimens.

Search for **measured finite-wing pairs** that vary sweep, washout, taper or airfoil while controlling other variables. Prioritize comparable low Reynolds numbers, known as-built geometry, repeated force measurements and span-resolved separation observations across incidence. Check the Neal/RPI spatial data flagged in Study 1. Record sources, inclusion decisions and prior exposure by observation. Hash predictions, failures, statuses and exclusions before extracting held-out responses. Treat previously seen, tuned or otherwise unblinded results as retrospective.

For each quantity and design factor, freeze the prediction to be compared, the corresponding observable, minimum independent sample size, minimum coverage, acceptable error or directional accuracy and allowed false-reassurance rate. Justify thresholds before scoring. If independent evidence is too sparse to defend a threshold, report descriptively with no reliability claim. Group correlated variants by specimen and experimental family.

| Evidence | Permitted use |
|---|---|
| B19 and its synthetic variants | Diagnose implementation, repeatability and sensitivity. No physical truth data. |
| FX 63-137 at Re 80k and 100k | Replay measured lift and moment branches. Compare bounded global peaks only. |
| S8036 at five tapers and two Reynolds numbers | Compare measured lift trends at common supported conditions. Treat the previously seen data as a replay. The truncated curves alone cannot establish a peak. |
| TN 2284 and MH45 | Check swept attached loading, reference conventions and section sensitivity. Neither establishes B19 stall. |
| New independent observations | Score only the quantity actually observed. A single separated-flow image cannot locate first onset. Require an incidence sequence and a defined spatial criterion for progression. |

If no eligible measured pairs or onset maps exist, document the search, complete the numerical comparisons and leave the corresponding physical claim unresolved. Solver agreement cannot replace a measurement.

## 2. Run three methods and isolate the cause of any difference

| Method | Calculation | Essential check |
|---|---|---|
| **A · Existing lifting line** | Preserve the stock LL16 bare neutral W7 loading fit, NeuralFoil section limits and original speed search. | Reproduce the B19 reference near 9.05 m/s and the competing inboard and outer peaks. Distinguish a frozen-record check from a fresh calculation. |
| **B · AVL streamwise** | Use direct AVL strip forces and streamwise section coefficients with matched local section limits. | Verify strip-force closure and the chord, area, speed and Reynolds convention. Keep perpendicular normalization as a labeled sensitivity only. |
| **C · Rib-aligned VSM** | Use the pinned nonlinear circulation solve, local section flow and a supported section peak. | Preserve continuation history. Keep section angle for circulation distinct from quarter-chord angle for force direction. Save trial clipping and final domain violations separately. |

First reproduce each native baseline. Then run a separately labeled controlled comparison with matched exported contours, section source, transition settings, controls, common span bins and the same peak rule wherever physically compatible. Apply that rule to A's loads in a separate diagnostic result without rewriting W7. Use NeuralFoil for the common comparison, with measured section curves where matched and targeted XFOIL sensitivity where supported. Record irreducible differences in projection, local Reynolds number and control treatment. Never transplant a section limit between incompatible conventions.

**Regression cases**

- **A:** The archived LL16 fit used 0° and 4° (CL −0.0381 to +0.1111) and returned a root near CL 0.727. The separate LL4 higher-angle check reached only CL 0.255. Record the actual LL16 fit range for every geometry. Apply the same direct, same-resolution and independent attached-flow checks as B. Flag extrapolated roots without support as unvalidated. A fitted CL alone cannot supply an incidence observation.
- **B:** Trace the earlier 7.73 m/s streamwise estimate. It required aircraft CL near 0.998 from a fit sampled only to about 0.375. Obtain direct states around the required loading and check independent attached-flow support. If the model cannot support those states, report the extrapolation gap. Retain the 15.46 m/s perpendicular result as a convention check, including its unsupported speed extension.
- **C:** At 8 m/s replay the original 0° upward path on 32 and 64 panels per half before refining 6–7° separately. Recover the warning near 6.2–6.3° with roughly 2.56–2.58 N lift against 9.014 N weight. Show why neither the 24° nor 32° lookup endpoint establishes a peak. Verify that an endpoint, missing flank or confidence failure cannot generate a supported limit.

## 3. Define what each number means

For each strip, compute `U = local cl / supported section cl,max` only when both terms use compatible definitions. Require a positive peak on the relevant branch, supported lower neighbors on both sides, refinement that resolves the peak and adequate data through the queried state. Record ambiguous plateaus and endpoints as unresolved. Keep the Study 1 NeuralFoil confidence floor of 0.50 where applicable, separately from convergence, table coverage and physical validation. A trusted denominator requires evidence at the peak as well as at the operating point. Never fill failed points for scoring.

Use an event detector appropriate to the method.

- **A and B, attached demand.** Approach the first zero of `cl,max − cl,demand` from below the section limit. Refine on the same strip, checking other candidate strips for an earlier event. A beyond-limit attached-flow sample is only a mathematical bracket.
- **C, nonlinear response.** The same polar provides local lift and its peak. U can touch one and then decrease without ever exceeding one. Track the first positive-to-nonpositive passage of `α_peak(Re, branch) − α_effective` on each strip using its current section Reynolds number and three-quarter-chord angle. Refine and solve again. Verify the rising and falling sides of the polar and continuity of the solution. Never bridge a branch jump. A falling U after the peak cannot count as recovered reserve.

Test both rules on synthetic cases with a known peak between samples (both neighboring U values below one for C), an endpoint, a missing flank and a change of leading strip. Report the first supported encounter, incidence and location, near-tied regions, outer 40% and elevon-region maxima, and elevon midpoint reserve. Preserve the spanwise curves and their uncertainty. A missing critical region prevents a whole-wing claim. If the peak is unsupported, keep valid local loads and report the missing denominator. Do not extrapolate post-limit redistribution from an attached-flow solution.

Keep these tests distinct.

1. **At equal incidence**, compare forces, moments and loading to measurements with matching geometry and flow. Record whether the matched angle is geometric or corrected tunnel incidence.
2. **At equal lift demand**, compare designs at shared supported CL or, for fixed mass and speed, the required dimensional lift. For a neutral bare-wing reference, use `CL_required = 2W / (rho V² S)`. Invert only on adjacent supported states along the same connected branch. Report load residuals. A forced AVL target alone cannot prove attached flow.
3. **For a conditional first-limit speed**, track the first supported local-limit event along the incidence branch at each speed. Bracket the crossing of the corresponding total lift with weight using adjacent supported speeds and directly recheck the refined state. Alternatively bracket loss of signed section margin on a supported weight-matched branch, using the method-specific rule above. Record all candidate brackets and changes of limiting strip. Follow the connected branch from a supported higher speed as speed decreases. If it ends first, report a bound or gap. Label bare-wing results as untrimmed.

Separate local-limit prediction, observed separation, whole-wing maximum lift, trimmed equilibrium and controllability throughout. Compare a local indicator to measured onset as a prediction of a distinct event. Do not infer physical separation area, remaining pilot authority or a safe speed from U.

## 4. Test changes a designer can make

Use the frozen uncut B19 bare neutral wing, warm forward expected mass, 8 m/s demand (CL ≈ 0.931) and archived six-speed range from 7–11.5 m/s. Use a baseline plus two variants per factor. These are numerical sensitivity fixtures. Keep them outside candidate selection.

- For bare-wing regions use the 473.708 mm projected main-wing semispan. The outer 40% begins at 284.225 mm and includes the competing LL peak near 304 mm. Keep the 647 mm fin-cap reference separately labeled. Distinguish bare projected area (0.255420 m²) from coefficient reference area (0.255768 m²). Use full precision from the export.
- Before testing the 8 m/s demand, freeze shared lower attached CL controls at matched speed and atmosphere. Preserve native strip maxima before binning. Compare wind-axis lift per unit span and regional lift shares on common bins that conserve force. Retain these comparisons if 8 m/s or the local peak is unsupported. They cannot establish a stall ranking.

| Factor | Change to isolate |
|---|---|
| Sweep | Move the outer-panel quarter-chord line fore and aft with a spanwise shear. Preserve local chords and twist. |
| Twist | Increase and decrease outer-panel washout about the same axis. Preserve planform and profiles. |
| Taper | Redistribute outer-panel chord in both directions at fixed span, projected area, quarter-chord locus, junction chord and twist. Record unavoidable local Reynolds changes. |
| Airfoil | Test two documented alternative contours at unchanged planform and twist. Preserve control conventions. Report thickness and camber changes. |

Choose and publish exact dimensions, station ranges and contour identifiers before running. Hold reference mass, atmosphere, span, total area and neutral controls fixed. Verify actual exported deltas and flag coupled changes. If geometry constraints prevent isolation, label the comparison confounded. Repeat paired cases at a second resolution and challenge near-ties with matched initialization, sweep direction, section source and geometry uncertainty. Record all out-of-range and refused cases.

Start with baseline reproduction and shared supported states. Reserve work for all three methods. Set finite limits on unique states, refinement, subdivisions, solver iterations and recovery attempts per case and for the study. Distinguish exhausted work allowances from model-domain refusals. Stop extending unsupported branches, record gaps and continue independent work. The routine 3–5 minute target is a design goal. It never terminates this study.

## 5. Score absolute accuracy and direction separately

Use the Study 1 protocol for common coverage and branch handling. Report attempted, valid and paired counts, signed bias, mean absolute and worst error by geometry, Re and direction. Retain the proposed comparison targets of 0.05 attached CL MAE, 10% bounded peak CL error, 2° peak-angle error and 10% of semispan for observed onset location. Score peak tests only for methods that predict a bounded aircraft peak. Keep missing or inapplicable tests visible.

For measured separation define the observation criterion independently of the solver. Record the last clear and first separated states by incidence or lift, sweep direction, span interval and observation resolution. Score the predicted event against that interval. Do not infer onset from an attached-lift change, a bubble boundary or a global peak. A prediction of improved onset when measured onset worsens beyond uncertainty is a false reassurance. Report it even if aggregate accuracy passes.

For each matched pair compute `delta = variant − baseline` on the same observable. Label whether increasing or decreasing is desirable before scoring. Report lower limit speed, larger outer or elevon reserve and more inboard initial loading separately. Show conflicts. A lower peak utilization at one strip does not guarantee a better wing.

- Estimate uncertainty of each difference from paired mesh, path, input and measurement sensitivities. Account for shared errors. Declare a meaningful-change band per quantity in advance. Assign a direction only if the entire difference interval clears that band. Flag reversals, inconclusive differences, ties and unsupported results separately.
- For measured pairs, tabulate correct directions, wrong directions and abstentions against resolved observations. Report coverage over all eligible pairs and conditional accuracy among called directions. Count independent geometry pairs separately from repeated angles and shared baselines. Compare models over common pairs as well as their individual coverage. A successful direction for attached lift cannot qualify a prediction of onset or limit speed.
- For B19, report consistency across perturbations and methods. Use a sign-stability matrix for each factor. Without measured changes, this is numerical repeatability only.

## 6. Hand off to Study 2

Deliver a concise report and captioned plots, a machine-readable case and score table, raw strips and model inputs, solver builds and hashes, replay commands, automated regression checks and an offline evidence verifier. Include a stall-margin span plot with gaps, predicted versus observed changes, and a failure inventory. Verify the pinned base, input and output hashes, exclusions and recomputed score and decision tables. Keep replay outputs separate from the archived originals.

Time equal candidate workloads including failures. Record one cold and at least three warm trials, cache state, median and range, preparation, solver calls, refinements, retries, worker settings and peak memory. Keep research sweeps separate from the incremental cost of one routine candidate.

End with a decision table by method, observable, design factor and supported range. Recommend **eligible for Study 2 comparison**, **diagnostic only** or **unresolved**. Explain any false reassurance, reversed design preference or change to a historical decision. Reserve claims of directional reliability for independent measured changes meeting the predeclared coverage and uncertainty rules. If no method qualifies, retain W7 for continuity, name the most useful missing measurement and continue independent integration work only after review. Stop after the report. Do not start Study 2.
