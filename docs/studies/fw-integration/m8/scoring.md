# M8 independent decision scoring

The evaluator computes case margins and limiting cases from bound measurements and input-derived expectations before reading either arm's declared verdicts or governors. The synthetic controls exercise this decision engine without loading the production package or starting a solver. The service adapter awaits the M7 CONTRACT. No qualification threshold, sample, result or physical accuracy claim is established by this public exercise.

## Input and ranking

Supply one expected case ID and criterion component for every applicable measurement, including declared gaps. Keep speed role and speed value together. Keep the trim parent, pitch offset and imposed roll sign separate. A signed helix target identifies the case. It does not prescribe the sign of the differential command on an asymmetric aircraft.

Specify units, threshold, inclusivity, required nominal pass, tie band and boundary band for each criterion component. Rank the smallest positive-better lower margin first, using nominal margin and stable case ID for deterministic ordering. Retain the full order for every supplied axis combination, including per-speed and per-sign, trim parent and pitch. Ties require the same threshold classification and lie within the declared lower-margin tolerance. Retain all tied margins and boundary cases. The report adapter must declare the required governor groups before testing. In those groups, require direct evidence for critical rows found in either arm and inspect reported governors as well. A missing or changed winner can fail even if both reports agree.

| Decision input | Independent calculation |
|---|---|
| W2 static margin | Use aft-positive neutral point and actual CG divided by the MAC after subtracting CG from the neutral point. Apply the declared band. Score the applicable lower and upper bounds in MAC fractions with inclusive equality. |
| W3 pitch trim | Intersect the signed stops, apply the declared trim fraction and expand the achieved pitch by the declared band. Score the upper and lower stop margins independently. |
| W4 and W5 travel | Derive directional travel from each surface's achieved pitch, physical stops and signed mixing. Find the common cap from all eligible W4 rows and compare each required command to the tighter of the common cap and the local cap for the actual command sign. Retain both signed settings independently. Parent and balance prerequisites come from the independent evidence binding. |
| W6 | Evaluate yaw and roll slopes separately against the declared minima or maxima. Roll-slope equality at zero fails. Apply the declared model band to each measured slope. |
| W12 | Use independently reconstructed nominal and perturbed modal quantities with matched inertia. Evaluate damping, spiral growth and roll stability separately. A positive required spiral time to double yields the growth ceiling as the natural log of two divided by that time. A nominal failure stays a failure. A nominal pass with mixed band outcomes remains unresolved for qualification. |
| Climb | Use achieved speed times the sine of the achieved path angle for supported steady states. Score against the declared target. Held-path force surplus uses a distinct measurement and classification. |
| Other quantities | Use the predeclared metric and evidence basis. Unavailable prerequisites stay unresolved. Retain discrete CG rows and their verdicts without interpolating feasibility. |

A permitted estimate retains its provisional margin and classification for like-for-like comparisons. It cannot certify a case or substitute for a required direct governor. Missing numeric data on a supported row, absent rows and undeclared support substitutions remain findings in both arms. Treat a threshold crossing independently of the numerical comparison and preserve missed failures, unsupported passes and false exclusions.

## Numerical and paired gates

Use the archived M4 ceilings for compatible rows. The absolute ceilings are 0.10 N lift, 0.02 N m per moment component, 0.25° per angle or command component, 0.10 m/s for steady climb rate and margin, 0.005 per radian for each W6 slope and 0.005 for Dutch-roll damping. Electrical power uses 5% of the magnitude of the direct reference, with zero absolute allowance at a zero reference. Compare units, basis, definition and vector shape before subtracting. Retain signed component errors and the worst absolute error per case. An absent limit produces an unassessed metric. Stricter existing limits need explicit configuration or an independent check. M9 native equivalence and physical checks require their own evidence. [M4 paired acceptance](../m4/reduction-protocol.md#paired-acceptance)

Freeze the material objective difference, uncertainty and allowed loss on each hard constraint for each prescribed comparison. The difference envelope subtracts the unfavourable extremes, preserving the reported nominal difference. Resolve hard constraints before using the objective. A confirmed loss beyond the permitted limit can retain a feasible parent. Overlapping uncertainty, incomplete prerequisites and pairs with both designs blocked require abstention. Only material, independently supported comparisons count toward selection. No abstention is a win. A decisive preference from either arm on insufficient evidence is a finding. Qualification still requires an independently decisive comparison in each claimed family and both improvement and regression across the campaign.

Run the isolated public controls with:

```powershell
python -m pytest --noconftest -q tests/test_fw_m8_scoring.py
```

The controls cover opposing signed governors, repeated physical speed with distinct roles, a shared wrong winner, exact threshold boundaries, near-tie margins, missing values in both arms, a permitted estimate away from decision boundaries, actual command travel with asymmetric stops, M4 basis and shape mismatches, hard constraint loss, preference reversals and evidence-based abstention.

## Registered policy

Use `tools/fw_m8/policy.py` for the versioned [v1 decisions](decision-policy.md). The registered rules retain the aircraft's original thresholds and model-band semantics. Report the actual lowest margin even when another case falls inside the tie width. The relative inspection width for power uses the smaller absolute demand in a paired ranking. The registered numerical comparison requires matching measurement definitions, frames and signs.

For the edit comparison, register all applicable hard-margin rows and matched power roles from the original input. A criterion without applicable rows needs a reason from that input. Use independently scored and compatible rules for both revisions. The edit objective uses the minimum lower, nominal and upper endpoints separately over the applicable rows. Each matched hard-margin role also retains its own loss limit. For matched electrical demand, the worst allowance headroom is 105% of the parent lower bound minus the variant upper bound. The paired power records must agree on measurement basis and definition. Point bounds need an evidence reference that justifies zero uncertainty. A missing or incompatible bound requires abstention if the preference depends on it.

A pair scored by this implementation carries `fw-m8-decision-v1`. The campaign scorecard expects that version for candidate-to-direct numerical and decision comparisons, prescribed edit choices and independently reviewed exact edits. The M9 native equivalence check retains its own acceptance rule.
