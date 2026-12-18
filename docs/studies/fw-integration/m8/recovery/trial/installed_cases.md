# Installed B06 case audit

All 477 public case projections passed the independent checks. Each arm's 159 rows match its saved run identity, approved configuration and plan fingerprints, installed wheel and stock AVL/model pins, original JSONL digest and logical case and dense-reference owners. These are the first accepted 2.5° v1 and v2 parents and the separate 3.5° v2 edit. The audit reads compact artifacts from Git at 91be7259. [Installation approval](https://github.com/M0ooBot/Optimizer/blob/91be725906d5790415f21efb89c91e8018ba5fc2/docs/studies/fw-integration/m7/recovery/b06-trial/preflight/approval-observed-exit.json) · [Parent receipts and projections](https://github.com/M0ooBot/Optimizer/blob/91be725906d5790415f21efb89c91e8018ba5fc2/docs/studies/fw-integration/m7/recovery/b06-trial/preflight/b06-parent-postcheck.md) · [Edit receipts and projections](https://github.com/M0ooBot/Optimizer/blob/91be725906d5790415f21efb89c91e8018ba5fc2/docs/studies/fw-integration/m7/recovery/b06-trial/preflight/b06m7-v2-postcheck.md)

## Coverage and work

Each arm has 136 planned direct, 18 excluded and five unresolved roles. The 155 mission records comprise 141 dispatched roles and 16 declared launch gaps. Four additional case projections cover geometry, bare VSM and two Flow5 contour roles excluded because their geometry translation is unqualified. Four dispatched launch observations remain unresolved. Bare VSM supports seven of nine sampled angles, with section-polar gaps at 14° and 16°. Local, wing and physical stall remain unresolved.

The parents each record 236 matched AVL starts and reaps. The edit records 229. All three arms record zero retries, reuse or estimates and 15 separate VSM invocations. Five roles reconcile the edit's difference.

| Role | Parent → edit AVL starts | Evidence |
| --- | ---: | --- |
| Design high, initial LEVEL | 3 → 1 | Incomplete matched strip profile drag changes to an attached-flow or combined-command bound gap. |
| Warm high, cruise pack aft LEVEL | 3 → 2 | Both retain electrical equilibrium. |
| Warm high, fast LEVEL | 4 → 2 | Both retain electrical equilibrium. |
| Warm expected, initial LEVEL, high pitch, each sign | 1 → 0 | An endpoint fails to bracket a balanced command in the parent. The edit has an empty signed interval before native launch. Both logical roles remain dispatched and accounted. |

## Governing evidence

| Check | Parent v1 and v2 | 3.5° edit v2 |
| --- | --- | --- |
| W2 formal worst window margin | −0.187951598 MAC at design expected, cruise pack aft LEVEL | −0.187191798 MAC at the same case |
| W2 wider roster | −0.193998287 MAC at design low, cruise pack aft LEVEL | −0.193266428 MAC at the same case |
| W3 formal | +18.28510° command and −13.618433° margin at warm expected, initial OFF | +18.84085° and −14.174183° at the same case |
| W4 diagnostic travel | Minimum −0.28510° at the left high-pitch edge of warm expected, initial OFF | −0.84085° at the same edge. The diagnostic common roll stays 0° and W4 remains unresolved on both. |
| W5 signed minimum, 8 m/s | Initial OFF, low pitch −6.977901° equivalent shortfall, high pitch −0.57020° interval width | −6.971805° and −1.68170° respectively, on both signs |
| W5 signed minimum, 10 m/s | Established OFF, low pitch −6.878820° equivalent shortfall | −6.870939° on both signs |
| W6 and W12, reported stability governors | Warm high, cruise pack aft LEVEL gives Cn_beta 0.011268 1/rad against 0.04. The OFF case gives Dutch-roll damping −0.024335891 against 0.08. | Same roles govern at 0.011433 1/rad and −0.023344903. Both checks still fail. |

The design-high initial LEVEL role carries a conditional parent W3 failure at +19.77053° and −15.103863° margin. Drag and electrical-equilibrium support are incomplete. Direct W3 evidence for the edited state is unresolved. The formal W3 rank excludes that conditional observation. Among supported powered launch, cruise and fast rows, the largest parent v2 absolute command is +17.51503° at warm expected initial LEVEL, the selected recheck role. The next is +16.71684° at design expected initial LEVEL.

The audit ranks all 48 signed settings on each arm by speed, sign and failure measure. At 8 m/s with initial LEVEL power, both high-pitch signs change from −6.967208° equivalent command shortfall to −0.13958° interval width. Those values have different failure measures. Native signed coverage drops from 46 to 44 settings. W5's primary matrix fails and its wider envelope remains unresolved. Of 42 supported electrical observations, 32 increase and 10 tie within 1e−10 W. The maximum increase is +0.75169 W at warm high fast LEVEL. Warm expected pack-forward and pack-aft cruise increases are +0.32958 W and +0.36953 W.

All 17 modeled CG station checks fail in each arm. The provisional CG observation has four sources and was retracted before its complete 41-source replacement. Overall CG remains inconclusive, the stall guard is unavailable and no station is proposed. All 13 warnings retain their relevant case or criterion reference. The uncut geometry puts the motor at [0.3687, 0, 0.016] m, with thrust point and 254 mm disc at [0.401, 0, 0.016] m. The motor envelope overlaps the root-chord axial projection and the nominal disc lies aft of it. The motor envelope and swept assembly both require physical CAD checks. W9 stays open through the cutouts and 15 mm post-cut disc clearance.

## Parent bridge and evidence limits

The parent condition, support, check and roll endpoint projections agree exactly. The 33 changed state rows differ only in the projected applied thrust scalar and electrical power. Maximum absolute differences are 4.108e−14 N across 33 thrust values and 1.428e−12 W across 19 power values, both at design-low cruise pack aft LEVEL. The projected applied thrust and electrical power preserve exact signs. The later force bridge checks the modeled delivered thrust separately. The signed roll endpoints preserve their signs and non-bracketing outcome. The public case projections omit normal and pitch equilibrium residuals, body-Y vectors, native roll effectiveness and full cruise stability rosters. The force/moment exact-sign bridge, independent classification of the historical residual crossings, recomputation of native shortfalls and full cruise stability rerank remain open at this evidence level. The audit checks projected records, saved-rank arithmetic, stated support and changed-role ledger references. Original native payloads, live process closure, timing, raw wing-strip comparison, browser readback and qualification have separate evidence requirements.

The subsequent pitch and force bridge and separate child evidence at 7e28de1d are under review in [the follow-up audit](installed_signs.md).

Run these commands from the Optimizer worktree.

~~~powershell
python -B docs/studies/fw-integration/m8/recovery/trial/installed_cases.py
python -B docs/studies/fw-integration/m8/recovery/trial/test_installed_cases.py
~~~

The 11 tests cover the genuine record and disposable corruptions of role multiplicity, run ownership, the common formal W2 governor, the conditional W3 failure, a signed endpoint reversal, one side of the real signed-basis change, a duplicated W6 warning displacing W12, premature W9 closure, stale parent CG and duplicate native event references.
