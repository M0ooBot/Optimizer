# Review: mvp branch (2026-11-28)

Reviewed `origin/mvp` at `b68a28b` (MVP-0 to MVP-4) against [PLAN.md](PLAN.md), [AIRCRAFT_DESIGN_STUDIES.md](AIRCRAFT_DESIGN_STUDIES.md) and the [AeroSandbox integration review](REVIEW_aerosandbox-integration_2026-11-28.md). Five independent reviewers each took one area: aerodynamics, flight physics, controls, study and service, and data. The full suite passes with `uv sync --locked --all-extras`: 755 passed, 12 skipped, 15 deselected. Findings are marked **confirmed** (repro, or the code reading leaves no doubt) or **plausible**.

**Out of scope for now (designer, 2026-11-28):** whether the aircraft can carry a payload under the weight limit. That covers the empty mass estimate of 4.06 lb against the 3.50 lb cap, and the wing print rate. Don't change mass inputs to fix it.

Each fix follows the plan's working rules. Write a test that fails before the fix, except where noted. Never improvise around the plan; when a fix needs a plan decision, stop and report it.

## Follow-up on the mvp branch

**At cb35aee, H1 remained open for a stall-model decision.** On the recorded wing, the eight-panel lifting line reaches its sampled lift peak at 7.08 m/s while every section remains below its NeuralFoil maximum. The Schrenk estimate of 6.51 m/s is labeled in the results and plots. The evaluator reports R11 and any payload or runway limit that needs a validated stall speed as unresolved. The area convention and the historical gust check have been corrected. [Mesh sweep and reproduction command](MVP_1_AERO.md#first-section-stall-investigation)

| Review items | Changes and evidence |
|---|---|
| H2–H3, L2, L6 | The propulsion model reproduces all three maker bench rows within the declared calibration bands, limits available thrust to the applicable ratings, and charges avionics and pack losses to stored energy. [Calibration and sources](MVP_POWER_CALIBRATION.md) |
| H4–H6, M2, L4 | The payload search follows the first connected passing interval, exposes failures and unknown samples, and re-solves the legal payload at each mass edge. Off-design runway checks and mixed-unit margin comparisons have dedicated regressions. [Study tests](../tests/test_mvp_study.py) |
| M1, M3, M5–M6 | Evaluation reads the declared intent, reports conflicting part masses and lists the control-model assumptions. Only the explicit pending revision can omit geometry. The service and comparison report expose the payload scan evidence. [Usage](MVP_USAGE.md) · [Service tests](../tests/test_mvp_service.py) |
| M4, M7, L1, L3, L5, L7 | The retired gust filter uses its historical fit. The controls model exports both ailerons and identifies unsupported tail mixing. The flight model includes pod drag in rotation, a commanded climb-angle ceiling, and longitudinal gear support with tip-back margin. [Flight tests](../tests/test_mvp_flight.py) · [Control tests](../tests/test_mvp_controls.py) |
| Test gaps and D1–D3 | Regression coverage includes the neutral-control sign change, the kept vortex-core radius, afterbody defaults, actual asymmetric AVL response, multi-panel V-tail volume, a study using real AVL with stubbed flight physics and independent moment and station checks. The spike approval and the sources of the hand and solver estimates are recorded. [Spike decision](MVP_SPIKE.md) · [Design record](../designs/sae-adv-2027/DESIGN_RECORD.md) |

Verification on the reviewed fixes used the locked all-extras environment with AVL installed. The default suite passed 791 tests, skipped 12 and deselected 16. All 13 slow tests passed separately. The three legacy optimization tests were outside these runs.

## High: wrong answers

### H1. Stall speed and trim use different lift models (plausible deviation; numbers confirmed)
`aero.py:1069-1133` (`_section_stall_speed`) spreads lift across the span with Schrenk's approximation and compares it with 2D NeuralFoil maximum lift. PLAN section 1, item 4 assigns stall to the lifting line, which is also what trim uses.
- Design-record planform (SD7037, 300/200 mm chords, 2 m span, 1.588 kg, sea level):
  - Schrenk gives wing CLmax 1.20 and stall at **6.51 m/s**.
  - The lifting line peaks at CL ≈ 1.01 near 12°, giving about **7.08 m/s**.
- Consequences:
  - R11 (7.0 m/s) passes under one model and fails under the other.
  - Liftoff at 1.1 × stall needs CL ≈ 0.99, at the trim model's own limit.
  - The comparison page's "spanwise lift vs section maximum lift" plot shows the Schrenk curve, not what the evaluation flies.
- **Fix:** compute stall from the lifting-line spanwise load: the speed at which the first section's local lift coefficient reaches its NeuralFoil maximum at that section's Re. Use that same load in the plot. If the lifting line can't do this robustly near stall, stop and report instead of keeping Schrenk silently.
- **Minor, same function:** wing CL uses the projected area `wing.area("xy")` (`aero.py:1087`) but `cl_max_3d` is reported on `s_ref`. Use one area.

### H2. The motor model is 14 to 27% more optimistic on thrust than the catalog's own maker tests (confirmed)
`mvp_power.py` with `propulsion.chain`, at J = 0 with expected ranges:

| Motor + prop | Model | Maker static test in catalog |
|---|---|---|
| Cobra 2808/30 + APC 8x4E | 12,028 to 12,397 rpm, 9.6 to 10.2 N, 12.8 to 13.5 A | 11,485 rpm, 8.40 N (857 gf), 11.11 A |
| Cobra 2814/16 + APC 9x6E | 1,913 gf, 31.8 A | 1,506 gf, 26.6 A |
| Cobra 2814/20 + APC 10x5E | 1,584 gf, 20.4 A | 1,353 gf, 17.75 A |

- The prop tables match the maker data within about 3% when scaled by rpm², so the gap is in the motor or the voltage.
- Back-calculating rpm/Kv + I·R from the maker tests gives 12.5 to 12.6 V. The maker's "14.8 V" is nominal, not the loaded voltage at the motor.
- Kv carries no range, and the resistance and no-load current ranges don't reach the measured point.
- Pack open-circuit voltage defaults to the nominal 14.8 V rather than a stated charge state. That bias points the other way, so state the assumption.
- **Fix:**
  - Add a check that reproduces each catalog `static_test` through the model and reports the error.
  - Calibrate or widen the motor ranges, Kv and test voltage included, so that the measured point falls inside them, or apply a declared calibration factor with a range.
  - Make the pack voltage assumption explicit, with a range from nominal to full charge.
- **Test:** each catalog motor's static test must reproduce within the stated band.

### H3. Exceeding a current limit fails everything instead of limiting thrust (plausible deviation from PLAN 5.4; catalog repro confirmed)
`mvp_power.py:144-158`, `mvp_flight.py:339-345, 572-576, 594-606`.
- PLAN 5.4 describes available thrust with ESC and motor current limits. The code has no limiter: any exceedance of a continuous rating at any runway speed fails the case, so R3, R4 and R6 fail together.
- The ESC's `peak_current_a` is never read.
- Catalog combinations that fail every takeoff-related must, though each roll lasts only 2 to 4 s:
  - 2808/30 with 9x6E (21.8 A static against a 20 A continuous rating)
  - 2808/30 with 10x5E
  - 2814/16 with 10x5E
- **Fix:**
  - Cap available thrust at the current limit, i.e. throttle back to the limit. Judge a short-duration limit against the peak rating with its stated duration, and the continuous rating over the segment.
  - Report which limit capped thrust, at which speed.
  - Fail only when the capped thrust no longer meets the requirement.

### H4. The payload search takes the last passing island, not the first bracket (confirmed by two reviewers)
`mvp_mission.py:92` uses `index = feasible[-1]`. PLAN 5.4 says "bisection inside the first passing-to-failing bracket; a non-monotonic scan is reported".
- **Repro:** `tests/test_mvp_study.py` fixture. R5 fails for payloads of about 0.24 to 0.38 kg, yet `run_study` reports P1 = 0.6 kg (1.32 lb) "R1 weight cap". R5 shows "passes across the range" because verdicts are computed only at the reported payload.
- `tests/test_mvp_study.py:74` and `tests/test_mvp_mission.py:24` (0.82 kg from the second island) assert the wrong behaviour.
- `non_monotonic_scan` lives only at `payload.levels.expected` (`mvp_study.py:177-196`). It isn't in the P1 summary, the MCP summary (`mvp_server.py:191`) or the HTML page.
- **Fix:**
  - Bisect in the first passing-to-failing bracket.
  - Put the non-monotonic flag, the failing interval and the failing must at the top level of P1, in the MCP summary and on the comparison page.
  - Update both tests to assert the plan's behaviour.

### H5. An unassessable scan sample can hide a failure gap (confirmed)
`mvp_mission.py:85` detects re-entry only when a `False` sample is directly followed by a `True` one.
- A scan of pass, fail, cannot-assess, pass returns `bounded` at the cap with "R1 weight cap" and `non_monotonic_scan` False.
- Pass, cannot-assess, pass also reports the cap as fully assessed.
- **Fix:** treat cannot-assess as breaking the bracket. P1 above an unassessed sample is "cannot assess" (or bounded below it), and the result says which sample and why.

### H6. Mass extremes are evaluated above the 3.50 lb limit (confirmed)
`mvp_study.py:689-698` evaluates each one-at-a-time mass variation at the expected P1 payload with the heavier component added.
- **Repro:** in the study fixture (cap 1.6 kg, P1 at the cap), the high frame-mass edge ran R3, R4, R5, R6 and R11 at **1.7 kg**.
- This contradicts R1 holding by construction, and PLAN section 2: "at the field the payload is trimmed to the weighed empty mass".
- **Fix:** at each mass extreme, re-cap the payload at 3.50 lb minus that extreme's empty mass, i.e. re-solve P1 at that level. If the empty mass alone exceeds the limit, report that rather than flying an illegal mass. Record the rule in the result.

## Medium

### M1. Values in intent.yaml are never read (confirmed by grep)
The run's intent hash changes when these are edited, but the verdicts don't:

| intent.yaml | Hard-coded at |
|---|---|
| `usable_energy_multiplier: 0.8` (line 84) | `mvp_power.py:82` (`.8 *`) |
| `liftoff_to_stall` (line 33) | `mvp_flight.py:419` |
| `approach_to_stall` (line 34) | `mvp_flight.py:553` |
| `takeoff_density_altitude_curve` (line 31) | `mvp_study.py:63` |
| `approach_speed_max` (line 138) | unused |

**Fix:** read every requirement number from the intent file. Fail loudly when a requirement the code uses is missing. **Test:** editing each value changes the corresponding verdict.

### M2. R11 is applied at off-design points on the density-altitude curve (confirmed)
`mvp_study.py:617` calls `_payload_level` at every curve altitude. Its `assess` (`:522`) always checks R3 and R11 for the loaded case.
- R11 is a design-day requirement, and the cold-day verdicts already leave it out (`:715`). So the cold-day P1 search applies R11 while its verdicts don't report it.
- A candidate stalling at 6.9 m/s on the design day stalls at about 7.08 m/s at 3,000 ft. There its curve point is then set by R11 instead of by takeoff or the cap.
- **Fix:** apply R11 only at the design day. The curve's payload at each altitude is limited by the weight cap and the musts that are evaluated at that altitude (R3 and the power and current checks). State that in the result.

### M3. A mistyped `candidate_revision` silently evaluates as "pending" (confirmed)
`mvp_candidate.py:79` returns `None` when `candidate.json` is missing. The revision directory needn't exist, and `snapshot_inputs` creates an empty frozen folder.
- A typo writes a successful run in which every requirement is "cannot assess", with the reason "Awaiting WingBuilder candidate geometry".
- The service tests rely on this with the nonexistent revisions `pending-a` and `pending-b`.
- **Fix:** raise an error for a revision directory that doesn't exist. Keep the explicit `"pending"` sentinel if wanted, documented and reserved. Update the service tests.

### M4. Retired code changed in substance: the solve.run gust filter (confirmed)
`solve.py:1139`, `:1142` and `:1156` against `:1772`; `aero.py:1131`.
- `run()` used to set `stall["cl_max_3d"] = 0.9·(A + B·ln Re)`. It now reads the per-station stall result, where `cl_max_3d` means the wing CL at which the first section stalls.
- The NLP gust constraint at `:1772` still uses the log fit, so the comment "same feasibility rules as the NLP" (`:1142`) is false.
- At 1.8 kg the old value is 1.190 and the new one is 1.116 to 1.140, a filter 4 to 6% tighter. An NLP champion with the gust constraint active can be marked infeasible by the re-check.
- This breaks PLAN section 3, which requires retired code to stay untouched in substance.
- **Fix:** restore the log-fit value for the retired filter, and rename the new per-station key so it can't be mistaken for the old quantity.

### M5. Catalog mass ranges silently override the workbook's (confirmed)
`mvp_inputs.py:468-472`.
- The ESC rows say "Range allows connectors" with an 18 g high value, but the evaluator uses the catalog's 15.75 g.
- Motor and prop ranges also differ between workbook and catalog.
- **Fix:** pick one source of record for a catalog part's mass. If the workbook may add an installation allowance, make it a separate explicit row or column. Report any disagreement instead of overriding it silently.

### M6. Some AVL simplifications aren't listed as not checked (confirmed)
`mvp_controls.py:244`, `mvp_study.py:721-725`. PLAN 5.4 requires every result to list what it did not check. These are missing:
- AVL runs match CL with pitch control at 0°, so the aircraft isn't trimmed in pitch.
- The R10 sideslip runs zero only the yaw moment; roll moment and side force are unbalanced (no aileron or bank).
- R7 uses the body-axis pb/2V rather than the stability-axis value (about 1% here).

**Fix:** add all three to the result's not-checked list.

### M7. The 2:1 aileron result relies on undocumented AVL behaviour (behaviour plausible; current output confirmed correct)
`mvp_controls.py:178` (`duplicate_sign = left / right`) and `:184` put a magnitude such as −2 into AVL's SgnDup field, which is documented as a sign.
- AVL 3.40b multiplies by the full value (`amake.f:864`). The older code that keeps only the sign is commented out just above it.
- A build that keeps only the sign would deflect the left aileron 10° instead of 20°. Right-down helix would drop from about 0.149 to about 0.10, a false R7 fail.
- No test covers asymmetric travel against real AVL.
- **Fix:** model the left aileron as its own surface, as the tail halves already are. Add a real-AVL test with −20/+10 travel asserting equal and opposite helix angles of about 0.149.

## Low

- **L1. Rotation check ignores the drag band and pod drag** (`mvp_flight.py:253`). `drag_factor` isn't applied to `F_g`, and pod drag, which acts above the main-wheel contact, is omitted. `mvp_study.py:30` says R6 depends on the drag band, but it can't. The effect is small (about 0.03 N·m) and conservative. Apply both, or remove R6 from the drag-band list.
- **L2. Mission energy leaves out avionics and pack losses** (`mvp_flight.py:625-633`).
  - Avionics and BEC load are absent; the design record budgets 5 W, about 7%.
  - Pack internal-resistance loss (about 6% at takeoff current) isn't charged against usable energy.
  - Add both: avionics as a workbook or intent input with a range, and the I²R loss.
- **L3. The climb model accepts very steep climbs** (`mvp_mission.py:58`). It rejects only climb rate ≥ airspeed and accepted a 54° climb at level-flight drag. Limit the climb angle (or use climb-path drag) and report it.
- **L4. `_worst` picks the governing row alphabetically by unit** before margin (`mvp_study.py`). With mixed units and no `fractional_margin`, the governing row isn't the most severe. Plausible.
- **L5. An inverted V-tail reports "did not converge"** (`mvp_controls.py:233-234`). Upright is locked, so this can't happen now. Name the condition instead.
- **L6. Catalog sourcing:**
  - The Cobra 4S power limits (300, 450, 370 W, `cobra-*.json:35`) aren't on the cited page, which lists only "P Max (3S)" (220, 330, 280 W). If they were derived, label them derived.
  - `cobra-2808-30` gives `no_load_test_v: 8`, but the source gives 0.53 A at 10 V.
  - The Skywalker ESC and CNHL part numbers couldn't be checked (the sites refused automated fetches). Verify by hand.
- **L7. The draft landing gear looks to be ahead of the CG** (workbook Landing gear sheet). With mains at x = 0.320 m and the expected wing and V-tail layout, the CG lands at about 0.33 to 0.37 m, behind the mains, so the aircraft would sit on its tail. This can't be checked until wing stations exist. Have the evaluation check it: CG between nose and main contacts, with a stated tip-back margin.

## Test gaps

Each of these tests claims more than it asserts:
- `tests/test_sm_cross_check.py:30` (`test_held_trim_removes_the_low_alpha_sign_flip...`) asserts only positive slopes at held trim. It never shows that the flip exists at δ = 0, and the old neutral-control reproduction was deleted from this file and from `test_mesh_artifacts.py`. The flip does reproduce at the old trim point with δ = 0 (local slopes −0.0112, +0.0448, +0.133, +0.178). Assert both halves.
- `tests/test_mesh_artifacts.py:76` checks only `LEGACY_LL_VORTEX_CORE_RADIUS` (1e-4). No test checks that the kept 1e-6 still prevents the FINDINGS §18 negative drag. On `ARTEFACT_DV` the drag is −0.034 N at 1e-8 and +0.863 N at 1e-6.
- `tests/test_afterbody.py:206` passes `rho` and `mu` explicitly, so the "frozen baseline" no longer covers the default path. Rename it, or add a default-path case.
- `tests/test_mvp_controls.py:106-107` checks each aileron helix to ±0.2 separately, with symmetric travel. PLAN section 7 asks for equal and opposite moments: assert equality (see M7).
- `tests/test_mvp_controls.py:80` (R9) uses a single-interval tail. Add a multi-panel or kinked V-tail so the per-interval cant weighting is exercised.
- `tests/test_mvp_study.py:17` and `:152` stub the control evaluator. Only `test_mvp_controls.py` calls real AVL, and it skips silently without AVL. Add one study-level test through real AVL, marked to skip loudly when AVL is absent.
- `tests/test_mvp_flight.py:69` checks the thrust moment with the same cross product the code uses. Assert against an independent force-times-arm number (PLAN section 7). `:76` and `tests/test_mvp_aero.py:50` check only that values differ: assert the direction and the station named.

## Docs

- **D1.** `docs/FINDINGS.md:2087` gives "modeled stall speed of 8.275 m/s". On this branch `tools/spike_vtail_margin.py:101` labels its output "legacy stall estimate" but runs the new per-station method, which gives about 8.50 m/s. Name the method behind each number. The conclusion holds either way.
- **D2.** `docs/MVP_SPIKE.md:36` says MVP-1 "requires designer approval of these findings first", while `PLAN.md:3` says the designer authorized continuing. Make them agree once the designer confirms what was approved.
- **D3.** After H1 to H6, regenerate any numbers quoted in `MVP_USAGE.md` and `DESIGN_RECORD.md` that depend on stall, propulsion or the payload search.

## Checked and correct

- **MVP-1 fixes (PLAN 5.1):**
  - Margin at trim, with required deflection and control-name arguments; retired callers pass 0.0 explicitly.
  - One atmosphere, threaded through every solver, with no 1.225 or 1.81e-5 literals left.
  - One NeuralFoil size, recorded.
  - Vortex core evidence, never passed to the VLM.
  - An unknown control name raises.
  - MAC and projected span declared as the reference.
  - Vertical CG in the moment reference.
  - Per-station airfoils for stall and tripped drag.
  - AeroSandbox, NeuralFoil and AVL versions in the fingerprint.
- **Physics:**
  - Powered trim and static margin with thrust moments about the full CG.
  - Twin motors on one sagging pack.
  - Ground roll integration, which passes the 0.7 V_LO hand check within 10%.
  - Rotation about the main-wheel contact.
  - Sign conventions end to end.
- **Controls:**
  - The AVL control-card duplication and extension fix holds on densified multi-section geometry.
  - Sign conventions agree with real AVL.
  - The R7 roll-moment balance, the R9 sin²Γ volume, and R10 mixing with signed per-surface travel and model bands.
  - AVL reuse gated on a CG move of 1% MAC or less.
- **Study and service:**
  - The P1 cap and its limiter name, and R1 as a real check in the empty case.
  - One-at-a-time variation with mass and CG together; model bands on musts.
  - All verdict categories, and the prediction mismatch flag.
  - The uncapped takeoff-limited mass curve.
  - No blended comparison score.
  - Hashes, versions and an input snapshot for every run.
  - Workbook validation.
  - The WingBuilder-to-AeroSandbox transform (determinant +1).
  - MCP path-traversal protection.
- **Data:** intent.yaml matches PLAN section 2 and the 2027 rules. The catalog's Cobra, APC, Tattu and Gens ace values match the makers' pages.

## Re-check of the fixes (2026-11-28, at cb35aee)

Three reviewers re-ran the original repros against `cb35aee`. The default suite passes 791 tests, with 12 skipped and 16 deselected.
- **Fixed:** H2 to H6, M1 to M4, M6, M7, L1 to L6, and D1 to D3.
- **Partly fixed:** M5, L7, and one test gap.
- **Open:** H1, now decided below.

The items below remain. Same rules as above: a test that fails before each fix, and stop and report if a fix needs a plan decision.

### H1 decision: use the critical-section method (designer, 2026-11-28)

**Why.** The 7.08 m/s "lifting-line peak" is a solver artefact, not wing physics. AeroSandbox 4.2.10's `LiftingLine` (`lifting_line.py:789-858`) evaluates NeuralFoil lift at the *geometric* angle and corrects it with a fixed 2π slope, never re-evaluating at the effective angle. Sections therefore saturate 3 to 4° early: CL is 0.905 at 8° and 1.011 at 12°, against 0.957 and 1.193 from a self-consistent solver. That is why no strip reached its maximum in `MVP_1_AERO.md`.

Results on the design-record wing (SD7037, 2 m span, 300/200 mm chords, 3° dihedral, 1.588 kg, sea-level ISA):

| Method | Wing CL max | Stall speed |
|---|---:|---:|
| Critical section at NeuralFoil cl_max | 1.25 | 6.38 m/s |
| Self-consistent nonlinear lifting line (60 panels, NeuralFoil at the effective angle), as a cross-check | 1.28 | 6.30 m/s |
| Schrenk with 0.95 knockdown (current code) | 1.20 | 6.51 m/s |

The reviewer's scripts are at `/tmp/claude-1000/-home-m0obot/0d9cfa63-7fb3-4c27-a2a8-1a5402784e6a/scratchpad/h1.py` and `h1b.py` (temporary; may be cleared). Reproduce the table in the repo as part of the fix.

**Method.**
1. **Unit load.** Run linear solves on the same lifting-line mesh the evaluation uses for trim, at the case's control deflections. Take the spanwise section lift coefficient per unit aircraft CL, i.e. basic plus additional loading. Two low angles of attack, well inside the attached range, give both components, so washout, twist and deflected controls are handled.
2. **Critical section.** Scale that distribution with CL until the first station's cl reaches its own NeuralFoil cl_max at that station's Reynolds number on the case's atmosphere. That CL is the wing's maximum lift. Stall speed follows from the case's mass, and the result names the station.
3. **Uncertainty.** Apply the spec's ±10% maximum-lift model band (section 9). Drop the separate 0.95 knockdown: the band already carries that uncertainty, and using both counts it twice. Record this choice.
4. **One load everywhere.** Use this same load for the comparison page's "spanwise lift vs section maximum lift" plot. Keep Schrenk only as a labelled cross-check, or remove it.
5. **Test.** On the design-record wing, critical-section stall agrees with an independent self-consistent nonlinear solve within 2%. Put the check in `tools/` and record its result in `MVP_1_AERO.md`.
6. **Unblock.** Remove the `first_section_validated: False` gate (`aero.py:1133`) once this lands, so R3 to R7, R10 and R11 assess again.
7. **Record.** Write the decision into PLAN section 5.4 (stall bullet) and the design record.

**High-CL trims.** The same solver error makes `LiftingLine` trims untrustworthy at high lift coefficients. It cannot deliver CL above about 1.01 on this wing, and liftoff at 1.1 × stall needs about 1.03. Do one of the following:
- **Simplest:** mark any trim or rotation case whose aircraft CL exceeds a stated reliable limit as conditional, naming the limit. Set the limit by comparing `LiftingLine` CL(α) with the self-consistent solve; about 0.85 on this wing.
- **Better:** solve those cases with the effective-angle method.

Approach at 1.3 × stall is around CL 0.74 and is unaffected.

### New defects from the fixes

- **N1. ESC loss is counted twice in flight (confirmed).** In `mvp_power.py`, `voltage_ratio = esc_efficiency * effective_voltage_ratio`, while the bench path sets `esc_efficiency=1`. A brushless bench test always runs through an ESC, so the fitted ratio (about 0.855) already contains the bench ESC's loss, and flight applies 0.96 again.
  - Effect: at 14.8 V the expected model flies 763, 1,279 and 1,180 gf per motor against the bench's 857, 1,506 and 1,353 gf, i.e. 11 to 15% low.
  - If the maker's "14.8 V" was a loaded battery rather than a power supply, pack sag is also counted twice (plausible).
  - **Fix:** don't apply ESC efficiency on top of a bench-fitted ratio; apply only the difference between the flight and bench ESCs, if one is declared. State in `MVP_POWER_CALIBRATION.md` the structural ambiguity the ±3% band doesn't cover: the bench may simply have run at about 12.7 V, making the ratio about 1. Add a test that the expected model at the bench voltage, through the flight path, reproduces the bench thrust within the band.
- **N2. Propeller corrections apply only to the exact bench motor–prop pair (confirmed).** `mvp_power.py:86` uses `paired = ... prop_id == bench["prop_id"]`. A thrust or torque error at a measured rpm belongs to the propeller, but 2808/30 + 9x6E and 2814/20 + 9x6E use the raw 9x6E table, which is 18% high per the 2814/16 bench point. Unpaired combinations are favoured in comparisons.
  - (Correction to the original review: the 9x6E table is not within 3% of the maker data.)
  - **Fix:** attach the prop thrust and torque corrections to the propeller, applied with any motor, and the effective-voltage ratio to the motor. A prop with no bench point carries a declared, wider uncertainty and is labelled uncalibrated.
- **N3. A scan that starts with failures isn't flagged as non-monotonic (confirmed).** `mvp_mission.py:98-100` looks for re-entry only after the first fail that follows a pass.
  - Fail, pass, pass returns bounded at the cap with "R1 weight cap", `non_monotonic_scan` False and `failing_interval` None.
  - Fail, pass, fail returns 0.75 with no flag.
  - This is realistic: R5 can fail at zero payload with an aft CG and pass with heavier payloads.
  - **Fix:** any failing or unknown sample below the reported P1 sets the flag, with that interval and its must. Add tests for both patterns.
- **N4. The density-altitude "Payload" line mixes two different searches (confirmed).** In `mvp_study.py:729-730` and `mvp_server.py:69-71`, the design-day point checks every must and the off-design points check only R3. The fixture curve reads 1.323, 1.323, **0.529** (design day), 1.323 lb on one line, so the dip looks like an altitude effect.
  - **Fix:** plot them as separate series, or mark the design-day point as the all-musts P1, driven by the existing `flight_checks` and `scope` fields. Label the axis and legend.
- **N5. The cold-day loaded case flies at the runway-only payload (plausible).** `mvp_study.py:834-838`: the cold case ran at 0.60 kg against a design-day P1 of 0.24 kg, and R4 to R10 are reported there with no `selection` label. **Fix:** fly the cold case at the design-day P1, or label which payload it used and why.
- **N6. Only the expected level's scan flags reach the P1 summary** (`mvp_study.py:206-209`). A non-monotonic scan or unknown sample at a mass edge appears only under `extremes`. Surface it in the summary too.
- **N7. The comparison page shows the failing interval in kg** inside a row labelled "Payload (lb)". Use one unit.

### Still partly fixed

- **M5.** The ESC's 18 g connector allowance still drops out of the mass total. Add the allowance as its own workbook row or column and include it.
  - Same area (`mvp_inputs.py:498`): a catalog-type part with `catalog_id is None` still silently uses the workbook range. Make that an error or a reported gap.
- **L7.** The tip-back angle is reported but never checked, so a tricycle with its CG 1 mm ahead of the mains passes. For a taildragger it's measured to the tailwheel, when the angle that matters is nose-over at the mains (`mvp_inputs.py:155-156`).
  - **Fix:** compare the tip-back angle with a declared minimum that is at least the liftoff rotation attitude, and use the correct wheel for each layout.
- **Test that skips silently.** `tests/test_mvp_study_avl.py:18` still uses a plain `pytest.skip`. Make the skip visible, for example `-rs` in `addopts`, or a conftest summary line when AVL is missing.

### Low

- `tests/test_mvp_study_avl.py:39` stubs `evaluate_flight_case`, so it is not "an end-to-end study through AVL" as the follow-up section claims. Either run the real flight case (marked slow if needed) or correct the claim.
- The `pack_loss_included` assertion in `tests/test_mvp_flight.py` checks a field hard-coded `True` (`mvp_flight.py:700`). Assert the energy difference instead.
- `tests/test_afterbody.py:196`'s docstring says the pod drag "is exactly what it was". The default path now uses μ = 1.789e-5, so it's about 0.2% higher; fix the docstring.
- `no_load_test_v` is never read in `src/`, so the 0.53 A no-load current applies at any voltage. Use the test voltage to scale no-load current, or document the simplification.
- Defaults are still hard-coded in function signatures and in `mvp_study.py:459` (`.get("approach_to_stall", 1.3)`). Remove them so the intent file is the only source.
- The `_worst` policy that rows without a fractional margin can never govern when any row has one is undocumented. Document it in `MVP_USAGE.md`.
- The CNHL part number 300704 is still unverified (the site refuses automated fetches). Check it by hand.

## Implementation of the re-check

| Finding | Result on the MVP branch |
|---|---|
| H1 | R11 uses the first main-wing strip to reach its local NeuralFoil limit. All three trim meshes agree within 1.13% of the independent 60-strip stall speed of 6.303 m/s. The section plot uses the same load as R11. Trims, held-trim derivatives and liftoff demand are screened at aircraft CL 0.85. Rotation still reports a failure when reliable loads at both stops cannot raise the nose. [Model, evidence and reproduction](MVP_1_AERO.md#first-section-stall-investigation) |
| N1–N2 | The flight path reproduces the three bench observations at their loaded terminal voltage. The motor owns the voltage fit and the propeller owns its thrust and torque corrections across motors. The catalog and usage notes identify the unmeasured bench voltage and ESC assumptions, and the no-load current simplification. The CNHL manufacturer lists stock number 300704 for the specified XT90 pack. [Calibration and sources](MVP_POWER_CALIBRATION.md) |
| N3–N7 | Scans retain failures below a passing interval and reasons for missing evidence at mass edges. The altitude chart identifies all-musts design-day P1 separately from runway payload. Cold-day flight uses the design-day payload and records its selection. The comparison payload row presents scan intervals in pounds. [Reading a comparison](MVP_USAGE.md#reading-a-comparison) |
| M5 and L7 | The ESC installation allowance is explicit in the workbook and reaches 18 g at the high edge. Missing catalog identity is reported. Longitudinal support uses the physical main-wheel contacts and checks the angle to tip back or nose over against the required clearance. [Workbook decisions](../designs/sae-adv-2027/DESIGN_RECORD.md#2026-11-28--re-check-decisions) |
| Remaining test and documentation findings | The default pytest summary includes skip reasons. The study integration test uses real AVL with a flight fixture. The energy test measures the stored-versus-delivered energy difference. The revised afterbody test description names both viscosity conventions. The active mission, study and control helpers take the intent-dependent limits from their caller. [Flight tests](../tests/test_mvp_flight.py) · [Governing margin policy](MVP_USAGE.md#reading-a-comparison) |

Verification used the locked all-extras environment with AVL installed. The default suite passed 826 tests and skipped 12. All 13 slow tests passed separately. The three legacy optimization tests were excluded.
