# Plan: minimum working product for the respec

**Status — reviewed November 28, 2026. After receiving the MVP-0 findings, the designer authorized continuing the independent MVP work. WingBuilder is still in development. Catalog approval and candidate-specific WingBuilder evidence are pending for the trial.** This is the build plan for a first working slice of the Optimizer described in [AIRCRAFT_DESIGN_STUDIES.md](AIRCRAFT_DESIGN_STUDIES.md). It is written for an executing agent that has not seen the planning conversation. The full build (section 8) waits until the designer has used this slice and the spec has been adjusted from what it showed.

The [MVP usage and verification guide](MVP_USAGE.md) covers the implemented Optimizer tools and archived geometry demonstration. The [design record](../designs/sae-adv-2027/DESIGN_RECORD.md) now includes the independent hand estimates for the first trial layout.

## 1. Purpose

Test the respec's main ideas on one real design question before committing to the full build:

1. WingBuilder geometry reaches the Optimizer and is scored as drawn.
2. The agent-led loop works: an agent proposes candidates through WingBuilder, the Optimizer evaluates them, and the designer gets a comparison they would act on.
3. Verdicts over input ranges and model bands are readable and useful.
4. The aerodynamic split works: AeroSandbox's lifting line with NeuralFoil for drag, trim, margin and stall, and AVL for roll authority.

The slice succeeds when the designer runs the mission in section 2 end to end and judges whether the answer, and the way it arrived, is what they intended. Spec changes that follow from that judgment are the main output.

## 2. The design question

**Aircraft:** a fresh design for the SAE Aero Design 2027 Advanced Class, simplified by the designer. Source: the 2027 rules, section 8 (designer's copy: `C:\Users\M0obo\Downloads\2027_SAE_AeroDesign_Rules_Set.pdf`, read in WSL at `/mnt/c/Users/M0obo/Downloads/2027_SAE_AeroDesign_Rules_Set.pdf`). Rule references below are to that copy: 3.8 take-off (Table 3.2), 3.9 landing (Table 3.3), 3.16 empty weight, 8.1 dimensions and weight, 8.2 propulsion and battery, 8.4 mission (four minutes, thrust line), 8.5 payload size. The rules also require ground steering (2.6 Controllability) and a separate receiver battery or BEC (2.23 Receiver System Battery Pack); both are in the mass model.

**Simplifications (designer, 2026-11-28):** no payload delivery or capture, no landing-zone operations, no VTOL. A simple conventional aircraft with one wing and two wing-mounted tractor motors.

**Brief:** carry the heaviest payload possible within 3.50 lb all-up, through a conventional takeoff from a runway, a mission of up to four minutes and a landing on the runway. The payload is a dense block whose largest dimension is 12 in or less.

**Design conditions:** Toronto in spring. Design day 20 °C at Toronto Pearson's elevation (569 ft), about 1,300 ft density altitude and air density about 1.18 kg/m³. Also report a cold spring day, 5 °C, about -500 ft density altitude. Takeoff results are reported as a curve over density altitude between these and beyond.

**Construction (designer, 2026-11-28):** LW-PLA printed wing and tail panels with a carbon-fibre spar tube. The fuselage is provisional (section 5.3).

### Requirements (intent file)

| ID | Type | Requirement |
|---|---|---|
| R1 | must | All-up mass at takeoff is at most 1.588 kg (3.50 lb) in every mass case (rule 8.1). Empty mass counts everything except the payload (rule 3.16). With the payload, R1 holds by construction because P1 is capped at the limit minus empty mass, and the result says so rather than reporting it as a check. Without the payload, R1 is a real check on empty mass across its range |
| R2 | must | Planform span below 120 in (rule 8.1); at most 3 electric motors and 3 propellers (rule 8.2; the designer locks 2); one commercially available 4S LiPo of at most 3000 mAh (rule 8.2); thrust line within 10° of horizontal from the takeoff roll through liftoff (rule 8.4) |
| R3 | must | Airborne within 150 ft (45.7 m) of ground roll at the design day, no wind. The rules set no takeoff distance for the Advanced Class (Table 3.2: full use of the runway, no turn before 400 ft, stable horizontal flight by the end of the runway), so the 150 ft is the designer's assumption, kept short so the design does not depend on an unknown runway length |
| R4 | must | Usable energy covers a four-minute mission (takeoff, climb, circuits, approach). Usable energy is the catalog entry's usable-energy range times 0.8, the 0.8 being the spec's landing reserve. Waiting on deck before the roll is not modelled |
| R5 | must | Static margin between 8% and 15% of the mean aerodynamic chord at trim with power on, in both mass cases, at the most aft CG. Power on means each motor's thrust force and its moment about the case's CG, from the motor's installed axis and thrust point in the workbook, at the thrust that trims the speed (section 5.4). Propeller slipstream over the wing and tail and normal force on the propeller disc are not modelled and are listed as not checked |
| R6 | must | Pitch control (symmetric ruddervator deflection; the spec's elevator row) trims within one third of its throw at the slowest speed with the most forward CG and at the fastest speed with the most aft CG, and can raise the nose at liftoff speed with the most forward CG at takeoff mass, taking moments about the main-wheel contact point (section 5.4) |
| R7 | must | Full aileron deflection reaches a wingtip helix angle (pb/2V) of at least 0.07 at the slowest speed, computed with AVL |
| R8 | must | WingBuilder's straight-spar check passes on the candidate |
| R9 | must | Yaw stability: effective vertical-tail volume at least 0.030 (spec section 6 default), with the V-tail's effective vertical area taken as S·sin²Γ as in MODEL_DETAILS section 8. Without it, maximising payload would shrink the tail to nothing |
| R10 | must | Ruddervator authority and mixing: at the approach speed the ruddervators hold 10° of sideslip with travel left, and each ruddervator stays within its travel under the pitch-trim command combined with that full yaw command, in both directions, at the most forward and most aft CG. A failure names the surface, the case and the amount (spec section 6 V-tail row, scenario 4) |
| R11 | must | Stall speed at most 7.0 m/s at takeoff mass (with the payload) on the design day, so the approach speed (1.3 × stall) is at most 9.1 m/s. Stall speed is the speed at which the first wing section reaches its own maximum lift, and the result names that station. The designer wants a gentle, easy-to-land aircraft, not a small fast wing, and accepts a lighter payload for it (designer, 2026-11-28). Without this limit, a payload measure that rewards low empty mass would shrink the wing until only the takeoff roll stopped it, and the slice computes no landing. At 1.588 kg and a maximum lift coefficient of 1.1 this needs about 0.49 m² of wing, about 3.2 kg/m² wing loading. The value was set by the coordinator from that direction and the designer may change it |
| P1 | primary measure | Payload mass in lb, larger is better: the largest payload with which every must passes at the design day, capped at 3.50 lb minus empty mass. Reported as a low, expected and high range, because empty mass and the takeoff inputs are ranges; at the field the payload is trimmed to the weighed empty mass. Worked example: an empty aircraft of 2.20 lb (airframe, pack, avionics, gear) whose takeoff allows 1.50 lb carries 1.30 lb, set by the weight cap. The designer confirms this formula once. Every P1 result names what set it: the weight cap or the must that failed first. With two motors for 8 to 10 in propellers on 4S, the weight cap is expected to set P1, in which case P1 is 3.50 lb minus empty mass and the trial is in effect a minimum empty mass search under R1 to R11. The takeoff margin is then reported separately (section 5.4) so that a capped P1 does not hide it |

The slowest speed is 1.3 times the stall speed at the case's mass (the spec's approach speed). Cruise and fastest speeds are chosen by the agent and recorded with the reason.

**Mass cases:** with the payload, and without it (test flights and the proof-of-flight video may fly empty). The payload station may move within the provisional pod.

**Delegation:** free: wing area, planform, washout, dihedral and tip treatment; V-tail size, dihedral angle (the V angle), arm and ruddervator chord; motor spanwise stations; the power set from the catalog; payload and pack stations; pod dimensions. Locked: the rules above, two motors, a V-tail (designer, 2026-11-28) and the construction. The delegation is written into the design folder's `AGENTS.md`. Budget: about eight candidates, then the agent reports to the designer.

**Out of scope for this slice:** payload delivery and capture, landing distance, the time bonus, CFD, bounded numerical search, stale marking, fuselage guidance and return, the full sizing chart, deletion of retired code.

## 3. Working rules for executing agents

- Work in a git worktree of the WSL clone: `git -C ~/repos/Optimizer worktree add ~/repos/Optimizer-mvp -b mvp origin/main`. Other sessions share `~/repos/Optimizer` on main; do not check out branches there. The Windows copy at `C:\Users\M0obo\Desktop\Planes\Plane Optimizer` belongs to other sessions, is on another branch with uncommitted work, and is slow from WSL: do not use it. WingBuilder changes go in a worktree of `~/repos/Wing-Builder` on their own branch. WingBuilder's Python package is also named `planeopt`, so every path in this plan says which repository it is in.
- Commit and push after each sub-step. No co-author or agent attribution lines in commits (repo CLAUDE.md).
- `/tmp` is a 12 GB RAM disk. Create virtual environments only under `~/` (the worktree's own `.venv` is fine), never under `/tmp`.
- No SolidWorks calls. Anything that needs SolidWorks is handed to the designer as a runner.
- Each milestone is built by a builder subagent and reviewed by a fresh subagent before the coordinator reports or merges. Reviews check against this plan, the spec and the integration review.
- Keep the existing test suite passing. Do not delete retired code in this slice; mark it untouched and route new work around it.
- When a step finds that this plan is wrong, stop and report rather than improvise a different design.

## 4. MVP-0: spike (gate before anything else)

A short investigation whose results go to the designer before MVP-1 starts. Record results in `docs/MVP_SPIKE.md` with the scripts used.

1. **WingBuilder capability check.** WingBuilder's `ShapeDefinition` holds one `wing` and one `tail` `SurfaceDefinition` with one hinge each (Wing-Builder repository, `src/planeopt/phase0_geometry.py`). `SurfaceDefinition` has no dihedral field (a dihedral or V angle can only come from `rise_mm` and `rise_start`), no airfoil or spar fields, and one hinge per surface; the two ruddervators must deflect independently for yaw, and the spar needs a carbon tube stock and position. Expect these gaps to be more than one small change each. Determine whether it can produce, from scratch: a wing from planform parameters with an aileron, a V-tail with ruddervators, and the spar check with a carbon tube. List each gap with the smallest change that closes it. Do not build the changes in the spike.
2. **Geometry adapter.** Turn a WingBuilder candidate into an AeroSandbox `Airplane` by sampling its sections and placements at a stated spanwise resolution. Model a winglet as part of one continuous wing, never as a separate wing (the integration review saw CL = 123 from a separate winglet wing in the VLM). Attach each control surface to every cross-section in its span. Report the maximum distance between the analysis surface and the loft at that resolution. Test on Wing B with its winglet and on a plain tapered wing.
3. **AVL.** Install AVL in WSL (gfortran is not installed; either install it through `wsl.exe -u root` and build AVL 3.40 from source, or use a published binary, and record which). Run it through AeroSandbox's `asb.AVL` wrapper. Run it on the plain wing with a V-tail. Check: asymmetric aileron deflection through per-surface gains, sideslip, roll damping and the aileron helix angle; symmetric and differential ruddervator deflection, with the yaw moment sign against the standard convention; the lifting line's spanwise load against AVL's at matched lift. Note that AeroSandbox's VLM ignores control deflections, so it cannot stand in. The wrapper drives every control surface through one AVL control variable fixed at 1 (`avl.py` lines 425 to 431 in aerosandbox 4.2.10), so aileron, symmetric ruddervator (pitch) and differential ruddervator (yaw) effects need separate runs, the yaw run using opposite gains on the two ruddervators. The wrapper also prescribes the roll rate (`r r pb/2V`, around line 418) rather than freeing it, and offers no trim constraints. So, unless the spike writes its own AVL run files: the helix angle comes from the ratio of aileron effectiveness to roll damping, taken from runs at two roll rates or two gains; and the differential deflection that holds 10° of sideslip comes from sweeping the differential gain at that sideslip and interpolating to zero yaw moment. Check the interpolation against one run at the interpolated gain. If either route proves unreliable, stop and report rather than patch the library.
4. **Static margin at trim.** Re-measure the existing `vtail_sample` spec aircraft's static margin at its trim deflection (integration review finding 1). Record whether the sign change near Re 46,000 (FINDINGS section 22.1; the review doc calls it section 21) survives. Correct FINDINGS and the review doc accordingly.
5. **Timing.** Time one trimmed lifting-line evaluation and one AVL run on the plain aircraft.

**Gate:** the coordinator reports the spike to the designer, including the WingBuilder gaps and their proposed fixes, and waits for approval before MVP-1.

## 5. MVP-1 to MVP-4: build

### 5.1 MVP-1: fix the kept aerodynamics the slice depends on

From [the integration review](REVIEW_aerosandbox-integration_2026-11-28.md):

- Static margin is evaluated at the trim deflection (finding 1). `aero.static_margin` takes the pitch-control deflection and the control-surface name as required arguments, with no default. Kept callers (the mesh check in `aero.py` around line 180, and new MVP-3 code) pass the trim deflection. Retired callers (`solve.py` around lines 1207 and 1720, the CasADi optimizer) keep their behaviour by passing 0.0 explicitly, with a comment citing finding 1, so the retired code stays untouched in substance and its tests keep passing. If spike item 4 overturns FINDINGS section 22.1, `tests/test_sm_cross_check.py` is updated with the spike's measurement and the reason.
- One atmosphere: density, viscosity and temperature come from a density-altitude or pressure-and-temperature input and are used by every Reynolds number and every solver (finding 4). One NeuralFoil model size, recorded in results.
- The vortex core radius is chosen with evidence: show its effect on Cm and margin on the plain aircraft, and add the radius to the mesh-convergence check (finding 2). Never pass the lifting-line value to the VLM.
- An unknown control-surface name raises an error instead of being ignored (finding 5).
- One reference convention, declared in results: mean aerodynamic chord and projected span (finding 6).
- The moment reference includes the vertical CG (finding 9).
- Stall and tripped checks read the airfoil at each station, not the root airfoil of `wings[0]` (finding 7).
- The model fingerprint includes the AeroSandbox, NeuralFoil and AVL versions (finding 8).

Each fix comes with a test that fails before it, except the vortex core radius, whose evidence is the sensitivity record and the extended mesh check.

### 5.2 MVP-2: inputs

- **Design folder** `designs/sae-adv-2027/`: `intent.yaml` with the requirement table of section 2 (ID, type, statement, numbers, units); the workbook; `geometry/<revision>/` for WingBuilder candidates; `runs/` written by the tools; `DESIGN_RECORD.md`, append-only, for revisions, delegations and decisions; `AGENTS.md` with the delegation of section 2 (what may change, what is locked, the budget, when to come back).
- **Workbook** `workbook.xlsx` with three sheets for the slice: Parts (component, mass low, expected, high, source, station x y z in the aircraft datum, orientation where it matters, envelope). Motors carry their thrust axis and thrust point. A Landing gear sheet gives the layout (tricycle or taildragger), wheel stations, the main-wheel contact point and the ground pitch angle. A Mass cases sheet gives which parts and stations each case uses. The Optimizer reads it and checks units, that each component appears once, and that measured masses sit beside estimates. It does not write it. The trial agent edits stations, pod sizes and part choices in the workbook directly (openpyxl) and logs each change in `DESIGN_RECORD.md`.
- **Catalog** `data/catalog/`, one file per part, as the spec's section 2 defines: maker's part number, datasheet link and date read, status, limits, and low, expected and high values for the optimistic figures. For the slice: three or four motors suited to 8 to 10 in props on 4S, matching APC props from the shipped tables, one ESC per motor size, and 4S packs from about 1300 to 3000 mAh. The agent proposes entries; the designer approves them before MVP-5.
- **Mass model.** Printed LW-PLA surface mass per unit area with a range, from the designer's own slicer output where it exists (Plane-Slicer runs) and labelled as an estimate otherwise; carbon spar tube by length and stock; from datasheets, each with a range: motors, props, ESCs, motor mounts or nacelles, wiring, landing gear with a steerable wheel, autopilot, GPS, receiver, receiver battery or BEC, arming plug and switch, telemetry, airspeed sensor and payload retention. Servos carry a placeholder mass with a range until chosen (Charter I13). Everything except the payload counts as empty mass, as the rules define it.
- **Geometry** read from a WingBuilder candidate through the MVP-0 adapter, with WingBuilder gaps closed as approved at the gate.

### 5.3 Provisional fuselage (part of MVP-2)

The spec has WingBuilder build early body estimates; for the slice the pod lives in the workbook instead, a deliberate deviation to keep WingBuilder work to the lifting surfaces. A pod given as length, width, height and nose and tail shape factors in the workbook, sized by the agent around the payload block, pack and avionics. Its drag comes from the existing body buildup (`aero.body_cd0`), and its mass from a printed-shell estimate with a range. Landing-gear drag is added as a declared drag area with a range.

### 5.4 MVP-3: evaluation of a fixed candidate

For each mass case and flight case:

- Mass and CG from the workbook, including the vertical CG.
- Trim at the slowest, cruise and fastest speeds, with power on: each motor's thrust and its moment about the case's CG (from its axis, thrust point and the vertical CG) enter the force and pitching-moment balance, at the thrust from the propulsion model that balances drag at that speed. The existing `aero.trim` has no thrust term, so this is new. Compute the static margin with thrust held at its trim value.
- **First-section stall (R11, designer decision of 2026-11-28).** On the trim mesh, run two attached-flow angles with the case controls held fixed. Fit each main-wing strip’s basic load and its additional load per unit aircraft CL. Scale that distribution to the first strip to reach its own NeuralFoil maximum at its local Reynolds number in the case atmosphere. Report its position, the stall speed, and the same section loads in the comparison plot. The nominal section multiplier is 1.0. Apply the ±10% maximum-lift band once. Compare the method on the design-record planform with an independent effective-angle nonlinear lifting line. Use the comparison to bound the high-CL reliability of the retained AeroSandbox trims and rotation checks. [Validation](MVP_1_AERO.md)
- **Available thrust.** A function giving thrust against airspeed at full throttle for the two motors on one pack: pack voltage sag from the catalog's internal-resistance range, ESC and motor current limits, and a check that the propeller tables cover advance ratios near zero. The existing `propulsion.solve` only finds the operating point for a required thrust, and `PowertrainConfig` and `BatteryConfig` have no motor count or internal resistance, so this is new.
- **Ground roll** to liftoff: available thrust from standstill to liftoff speed, rolling friction coefficient with a range for a paved runway, lift and drag at the ground pitch angle from the gear layout. The model rolls at the ground attitude to the liftoff speed, 1.1 times stall speed, then rotates instantly and lifts off; the rotation time and distance are not modelled and the result lists them as not checked. Ground effect is not modelled either (spec section 5). Report distance, time and current. Report against density altitude from -1,000 to 3,000 ft both the capped P1 and the takeoff-limited all-up mass (the largest mass whose ground roll meets R3, without the 3.50 lb cap), so the curve shows the takeoff margin even when the cap sets P1. The cold-day point uses the same pack data; a cold derate on capacity and internal resistance is not modelled and the result says so.
- **Payload solve.** P1 is found on payload mass at the payload station, re-evaluating every must, then capped at 3.50 lb minus empty mass. Passing need not be monotonic in payload mass: the payload moves the CG, and R5's margin window can fail on either side. So a coarse scan over payload mass comes first, then bisection inside the first passing-to-failing bracket; a non-monotonic scan is reported. The AVL results at the approach speed (R7, R10) are nondimensional at a lift coefficient that does not change with mass, so they depend on payload only through the CG: re-run AVL when the CG moves by more than 1% of the mean aerodynamic chord, and reuse the last run otherwise, recording which.
- **Thrust line** (R2) from the motor axes at the ground pitch angle, and the **spar check** (R8) read from the WingBuilder candidate.
- **Rotation check** at liftoff speed with the most forward CG at takeoff mass (R6): with full nose-up pitch control, the sum of moments about the main-wheel contact point from weight, thrust, wing and tail lift and drag, and the aerodynamic pitching moment must raise the nose. The result names the governing term and the margin.
- **Mission energy** as a sum of segments: full-power takeoff; a steady climb to 100 ft at a stated speed with climb rate from excess available thrust; circuits at cruise for the rest of four minutes, approach. Each segment uses the propulsion model at its own speed.
- **Aileron authority** from AVL (R7).
- **Yaw stability and ruddervator mixing** (R9, R10): effective vertical-tail volume from the V-tail geometry; AVL gives the differential deflection that holds 10° of sideslip at approach; the lifting line gives the symmetric trim deflection; each ruddervator's combined deflection is checked against its travel from the workbook. The combination adds a nonlinear lifting-line trim to a linear AVL yaw deflection; the result lists that superposition as not checked, and the verdict carries both model bands (pitch trim ±2°, AVL authority ±25%).
- **Verdicts** per requirement: passes across the range, passes at expected and fails at an extreme (naming the input and value), fails (naming the governing case and margin), did not converge, or cannot assess. Estimated inputs vary one at a time; mass and its CG move together. The assumed model bands of the spec's section 9 apply to must verdicts.
- Every result lists what it checked and what it did not, stores the agent's prediction beside the result and flags a mismatch over a factor of two, and records the input revisions, solver settings and library versions.

### 5.5 MVP-4: agent access

An MCP server in the Optimizer with two operations for the slice: `evaluate_candidate` (design folder, candidate revision, cases; returns the verdict table with detail on demand) and `compare_candidates` (two or more evaluated revisions at matched conditions; returns the requirements side by side and the primary measure, never a blended score). Each writes its run under the design folder's `runs/`. A static HTML page per comparison shows the candidates' planforms, the verdict table, the payload-versus-density-altitude curves and the spanwise lift against section maximum lift.

## 6. MVP-5: the trial

A fresh agent, not one of the builders, runs the design question through WingBuilder and the Optimizer MCP servers, following the spec's agent duties:

1. Writes the requirement IDs into `intent.yaml` and the primary-measure formula with its worked example, for the designer to confirm.
2. Chooses a provisional airfoil for wing and tail with its source and the condition that would reopen it, and keeps it for the trial.
3. Makes a hand estimate of wing area, mass and power from the brief, written before the first run.
4. Proposes the first candidate through WingBuilder, writes its expected result, evaluates, and iterates within the delegation and budget.
5. Reports to the designer: the best candidates with their verdicts, what limited each, which estimates matter most, and what it would try next. The report includes what R11 costs: the best candidate's P1 beside the P1 of the same candidate family re-sized to a 9 m/s stall limit, so the designer sees the payload given up for the low landing speed.

The designer reviews the trial and the comparison page. Their findings become spec revisions and shape section 8.

## 7. Acceptance for the slice

- The spike report exists and the designer approved the gate.
- Each MVP-1 fix has a test that failed before it.
- A WingBuilder candidate with a winglet and a plain candidate both evaluate, with the analysis-to-loft discrepancy reported (spec scenario 2).
- Moving the payload between two stations leaves total mass unchanged and moves the CG and trim (spec scenario 3, first half).
- Raising an otherwise identical motor above the CG changes the trim pitching moment by the thrust times the vertical arm, within 2% of an independent force-times-arm calculation (spec scenario 3, second half).
- Moving the CG forward until the pitch control can no longer rotate the aircraft at liftoff speed fails R6 and names that limit (spec scenario 12, second half).
- A candidate whose wing is too small for R11 fails it, naming the stall speed and the first section to reach maximum lift.
- Every P1 result names what set it, and the density-altitude plot shows the takeoff-limited mass beside the capped P1.
- At least one requirement reports "passes at expected, fails at an extreme" with the input named, or the trial shows why none did (spec scenario 9).
- The ground roll of one candidate agrees within 10% with a hand calculation using the average net force at 0.7 times liftoff speed (spec scenario 12, first half).
- Left and right aileron commands on a symmetric aircraft give opposite roll moments of equal size and the helix-angle verdict names its governing case (spec scenario 13, aileron part).
- A V-tail whose pitch-trim and yaw commands each fit, but whose combination exceeds travel on one ruddervator, fails R10 naming that surface, the case and the amount (spec scenario 4).
- The trial ran within its budget and the designer has its report.

## 8. After the slice

Sketch only; revised after the trial.

- **M1, retire and clean up:** delete the CasADi optimizer and scripted studies, parametric fuselage and brief generators, spar, stress and stiffness constraints, T-tail, the Optimizer's own equipment list and the PySide GUI. Issues #1, #3, #5 and #10 to #13 close with the removed code; #2 and #6 are fixed where the code survives; #4, #7, #8 and #9 are re-checked against what remains.
- **M2, inputs complete:** full workbook, stale marking by requirement ID, the catalog's gap reporting.
- **M3, evaluation complete:** the remaining control criteria of the spec's section 6 (yaw stability derivatives, dihedral effect, conventional-tail candidates with a separate rudder), tip stall, nose ballast.
- **M4, sizing from a partial brief:** the sizing chart, mass and energy closure, power-set checks.
- **M5, mission complete:** climb beyond the slice's steady-climb segment, approach and landing distance, hand-launch screening, cold derates on the pack.
- **M6, comparison and search:** bounded search rebuilt through WingBuilder, the second route.
- **M7, fuselage return:** STEP import of the designer's fuselage, fuselage guidance numbers, fuselage and surface fixes, CFD corrections.

## 9. Open items for the designer

- The 150 ft takeoff distance is the designer's assumption; the 2027 rules set no Advanced Class takeoff distance (Table 3.2).
- The 7.0 m/s stall limit (R11) was set by the coordinator from the designer's direction (low stall and approach speed, payload may suffer) and is the designer's to change. It is the requirement most likely to set the wing size.
- Catalog entries need approval before the trial.
- WingBuilder gaps found by the spike need approval before they are built.
