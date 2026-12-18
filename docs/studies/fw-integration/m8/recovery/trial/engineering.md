# B06 installed trial · Independent engineering decision

**Keep the 2.5° parent as the reference. Withdraw preference for the 3.5° washout edit.** The model moved lift inboard, as predicted. The edit also required more symmetric command, increased modeled electrical demand at both warm level-cruise stations and left less high-pitch roll travel. These findings fail the [advance criteria](https://github.com/M0ooBot/Optimizer/blob/eb60101e60a0ce74956dbdd58384872d18658292/docs/studies/fw-integration/m7/workflow/B06-PROPOSAL.md). Neither aircraft has established flight suitability.

The [installed public records](https://github.com/M0ooBot/Optimizer/tree/91be725906d5790415f21efb89c91e8018ba5fc2/docs/studies/fw-integration/m7/recovery/b06-trial/preflight) distinguish three original missions, two repeat controls and a child investigation. Engineering comparisons use the first complete parent v2 and the edit v2. Keep the two earlier failed v1 attempts separate. The [guard controls](https://github.com/M0ooBot/Optimizer/blob/cc07c22ffc169556f988ffe68a57a420e56e25cd/docs/studies/fw-integration/m7/recovery/b06-trial/operator/guard-exit-review.md) demonstrate retirement of a known exited generation and rejection of a zombie leader with a live sibling. They cannot supply the five missing progress receipts on the cancelled attempt.

## What changes the decision

| Observation | 2.5° parent v2 | 3.5° edit v2 | Interpretation |
| --- | ---: | ---: | --- |
| Formal W3 symmetric trim at 8 m/s, warm, expected mass, initial OFF | +18.28510° | +18.84085° | The worst margin falls from −13.61843° to −14.17418°. |
| High-edge elevon travel before differential | −0.28510° | −0.84085° | Add the 2° pitch band to the command and compare with the 20° stop. Both surfaces tie. The W4 summary chooses left and the local mix chooses right. |
| High-edge signed OFF interval width, either sign | −0.57020° | −1.68170° | Both intervals are empty. The negative width is twice the travel deficit in this symmetric case. |
| High-edge signed LEVEL evidence, either sign | −6.96721° equivalent shortfall | −0.13958° interval width | The native probe could not bracket a command on the parent. The edit had no interval to probe. Neither sign has a meaningful numerical delta. |
| Low-edge signed OFF shortfall at 8 m/s, either sign | −6.97790° | −6.97181° | The small improvement leaves both signs failing. At 10 m/s the corresponding limits are −6.87882° and −6.87094°. |
| Electrical demand at 12 m/s, warm, expected mass, forward / aft | 18.086 / 19.482 W | 18.415 / 19.851 W | Both increases accompany lower outer load share. These are modeled costs with no demonstrated physical uncertainty bound. |

The installed comparison separates 138 matched conditions from 17 moved battery-grid points and four non-operating entries on each side. The outer 40% of the common projected main-wing span carries a smaller share of lift in all 24 compatible comparisons, by 0.427–0.705 percentage points. Each aircraft is at its own trim. Lower share alone establishes neither a stall-speed gain nor improved handling.

## Limits that the summary alone can hide

* **Conditional W3.** At `design-high.launch.initial.level`, the parent has a conditional +19.77053° observation and −15.10386° worst margin despite incomplete strip drag. The edit loses this evidence because the attempt is outside the attached-flow or command bounds. Both operating states remain unresolved. The attempted 5° on the edit is no trim benefit. This row falls outside the 20 formal W3 cases.
* **W2 and lateral stability.** The eight formal W2 cases pick the design-day expected-mass aft LEVEL cruise point. Its worst margin is −0.187952 → −0.187192 MAC. Including the mass variations exposes a worse design-day low-mass aft LEVEL point, −0.193998 → −0.193266 MAC. Both W6 directional stability and W12 Dutch-roll damping still fail. The numerical changes do not clear a requirement.
* **Authority and low speed.** Native roll coverage falls from 46 to 44 of 48 settings. The W4 model-only differential cap is zero. W4 and aircraft-level W5 remain unresolved. All 17 modeled CG stations fail and no station is proposed. Bare VSM supports seven of nine angles. The 14° and 16° gaps and both excluded Flow5 roles prevent a claim of installed stall clearance.
* **Installation.** Both are uncut. In geometry axes (x aft, y right, z up) the motor is at (368.7, 0, 16) mm and the thrust point and nominal 254 mm disc centre are at (401, 0, 16) mm. The motor envelope projects onto the root chord from 352.9 to 364.0 mm. Check the actual motor envelope against skin and structure and provide relief as needed. The root projection alone cannot clear the swept disc. Keep W9 open for the full assembly and 15 mm clearance after cutting. Retain eligibility despite overlap.

## What the targeted recheck covers

The [installed listing and child record](https://github.com/M0ooBot/Optimizer/blob/91be725906d5790415f21efb89c91e8018ba5fc2/docs/studies/fw-integration/m7/recovery/b06-trial/preflight/b06-parent-v2-targeted-recheck.md) describe an available powered investigation. The absolute W3 governor is OFF and was absent from the listing. The selected `warm-expected.launch.initial.level` has the largest supported absolute trim command among powered launch, cruise and fast cases in the original v2 parent. Its low-edge roll shortfall is within 0.00004° of the corresponding OFF limiter. This makes it a useful powered check while leaving the OFF evidence inherited.

The published parent row agrees with the reported child on angle of attack 6.31358°, command +17.51503°, thrust 0.632063747 N and electrical power 13.268647418 W. The investigation reran one powered case and invalidated its six dependent signed settings. It gives no new evidence for those six settings, the OFF governor or the independent washout design. Retain the listing admission refusal and the post-closure wrapper error separately from the successful work. Child-specific claims require the child evidence. Browser observations and final tree checks are separate.
