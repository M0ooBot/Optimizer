# Plan: minimum working product for the respec

**Status: draft for review, 2026-11-28.** This is the build plan for a first working slice of the Optimizer described in [AIRCRAFT_DESIGN_STUDIES.md](AIRCRAFT_DESIGN_STUDIES.md). It is written for an executing agent that has not seen the planning conversation. The full build (section 8) waits until the designer has used this slice and the spec has been adjusted from what it showed.

## 1. Purpose

Test the respec's main ideas on one real design question before committing to the full build:

1. WingBuilder geometry reaches the Optimizer and is scored as drawn.
2. The agent-led loop works: an agent proposes candidates through WingBuilder, the Optimizer evaluates them, and the designer gets a comparison they would act on.
3. Verdicts over input ranges and model bands are readable and useful.
4. The aerodynamic split works: AeroSandbox's lifting line with NeuralFoil for drag, trim, margin and stall, and AVL for roll authority.

The slice succeeds when the designer runs the mission in section 2 end to end and judges whether the answer, and the way it arrived, is what they intended. Spec changes that follow from that judgment are the main output.

## 2. The design question

**Aircraft:** a fresh design for the SAE Aero Design 2027 Advanced Class, simplified by the designer. Source: the 2027 rules, section 8 (designer's copy: `Downloads\2027_SAE_AeroDesign_Rules_Set.pdf` on Windows).

**Simplifications (designer, 2026-11-28):** no payload delivery or capture, no landing-zone operations, no VTOL. A simple conventional aircraft with one wing and two wing-mounted tractor motors.

**Brief:** carry the heaviest payload possible within 3.50 lb all-up, through a conventional takeoff from a runway, a mission of up to four minutes and a landing on the runway. The payload is a dense block whose largest dimension is 12 in or less.

**Design conditions:** Toronto in spring. Design day 20 °C at Toronto Pearson's elevation (569 ft), about 1,300 ft density altitude and air density about 1.18 kg/m³. Also report a cold spring day, 5 °C, about -500 ft density altitude. Takeoff results are reported as a curve over density altitude between these and beyond.

**Construction (designer, 2026-11-28):** LW-PLA printed wing and tail panels with a carbon-fibre spar tube. The fuselage is provisional (section 5.3).

### Requirements (intent file)

| ID | Type | Requirement |
|---|---|---|
| R1 | must | All-up mass at most 1.588 kg (3.50 lb), judged with every mass estimate at its high end |
| R2 | must | Planform span below 120 in; exactly 2 electric motors; one commercially available 4S LiPo of at most 3000 mAh; thrust line within 10° of horizontal during the takeoff roll |
| R3 | must | Airborne within 150 ft (45.7 m) of ground roll at the design day, no wind. The 150 ft is an assumption: the real runway length is unknown |
| R4 | must | Usable pack energy covers a four-minute mission (takeoff, climb, circuits, approach) with the usable share defined in the catalog entry |
| R5 | must | Static margin between 8% and 15% of the mean aerodynamic chord at trim, in both mass cases, at the most aft CG |
| R6 | must | Elevator trims within one third of its throw at the slowest speed with the most forward CG and at the fastest speed with the most aft CG, and can raise the nose at liftoff speed with the most forward CG at takeoff mass |
| R7 | must | Full aileron deflection reaches a wingtip helix angle (pb/2V) of at least 0.07 at the slowest speed, computed with AVL |
| R8 | must | WingBuilder's straight-spar check passes on the candidate |
| P1 | primary measure | Payload mass in lb at 3.50 lb all-up, larger is better. Worked example: an empty aircraft of 2.20 lb (airframe, pack, avionics, gear) carries 1.30 lb. The designer confirms this formula once |

The slowest speed is 1.2 times the stall speed at the case's mass. Cruise and fastest speeds are chosen by the agent and recorded with the reason.

**Mass cases:** with the payload, and without it (test flights and the proof-of-flight video may fly empty). The payload station may move within the provisional pod.

**Delegation:** free: wing area, planform, washout, dihedral and tip treatment; tail type (conventional or V-tail) and size and arm; motor spanwise stations; the power set from the catalog; payload and pack stations; pod dimensions. Locked: the rules above and the construction. Budget: about eight candidates, then the agent reports to the designer.

**Out of scope for this slice:** payload delivery and capture, landing distance, the time bonus, CFD, bounded numerical search, stale marking, fuselage guidance and return, the full sizing chart, deletion of retired code.

## 3. Working rules for executing agents

- Work in a git worktree: `git -C ~/repos/Optimizer worktree add ~/repos/Optimizer-mvp -b mvp origin/main`. Other sessions share `~/repos/Optimizer` on main; do not check out branches there. WingBuilder changes go in a worktree of `~/repos/Wing-Builder` on their own branch.
- Commit and push after each sub-step. No co-author or agent attribution lines in commits (repo CLAUDE.md).
- `/tmp` is a 12 GB RAM disk. Create virtual environments only under `~/` (the worktree's own `.venv` is fine), never under `/tmp`.
- No SolidWorks calls. Anything that needs SolidWorks is handed to the designer as a runner.
- Each milestone is built by a builder subagent and reviewed by a fresh subagent before the coordinator reports or merges. Reviews check against this plan, the spec and the integration review.
- Keep the existing test suite passing. Do not delete retired code in this slice; mark it untouched and route new work around it.
- When a step finds that this plan is wrong, stop and report rather than improvise a different design.

## 4. MVP-0: spike (gate before anything else)

A short investigation whose results go to the designer before MVP-1 starts. Record results in `docs/MVP_SPIKE.md` with the scripts used.

1. **WingBuilder capability check.** WingBuilder's `ShapeDefinition` holds one `wing` and one `tail` `SurfaceDefinition` with one hinge each (`src/planeopt/phase0_geometry.py`). Determine whether it can produce, from scratch: a wing from planform parameters, a conventional tail (horizontal and vertical surfaces), a V-tail, several control surfaces (aileron and flap on one wing, elevator and rudder), and the spar check with a carbon tube. List each gap with the smallest change that closes it. Do not build the changes in the spike.
2. **Geometry adapter.** Turn a WingBuilder candidate into an AeroSandbox `Airplane` by sampling its sections and placements at a stated spanwise resolution. Model a winglet as part of one continuous wing, never as a separate wing (the integration review saw CL = 123 from a separate winglet wing in the VLM). Attach each control surface to every cross-section in its span. Report the maximum distance between the analysis surface and the loft at that resolution. Test on Wing B with its winglet and on a plain tapered wing.
3. **AVL.** Install AVL in WSL (gfortran is not installed; either install it through `wsl.exe -u root` and build AVL 3.40 from source, or use a published binary, and record which). Run it through AeroSandbox's `asb.AVL` wrapper on the plain wing with tail. Check: asymmetric aileron deflection through per-surface gains, sideslip, roll damping and the aileron helix angle; rudder moment sign against the standard convention; the lifting line's spanwise load against AVL's at matched lift. Note that AeroSandbox's VLM ignores control deflections, so it cannot stand in.
4. **Static margin at trim.** Re-measure the existing `vtail_sample` spec aircraft's static margin at its trim deflection (integration review finding 1). Record whether the FINDINGS section 21 sign change near Re 46,000 survives. Correct FINDINGS accordingly.
5. **Timing.** Time one trimmed lifting-line evaluation and one AVL run on the plain aircraft.

**Gate:** the coordinator reports the spike to the designer, including the WingBuilder gaps and their proposed fixes, and waits for approval before MVP-1.

## 5. MVP-1 to MVP-4: build

### 5.1 MVP-1: fix the kept aerodynamics the slice depends on

From [the integration review](REVIEW_aerosandbox-integration_2026-11-28.md):

- Static margin is evaluated at the trim deflection, in `aero.static_margin` and in every caller (finding 1).
- One atmosphere: density, viscosity and temperature come from a density-altitude or pressure-and-temperature input and are used by every Reynolds number and every solver (finding 4). One NeuralFoil model size, recorded in results.
- The vortex core radius is chosen with evidence: show its effect on Cm and margin on the plain aircraft, and add the radius to the mesh-convergence check (finding 2). Never pass the lifting-line value to the VLM.
- An unknown control-surface name raises an error instead of being ignored (finding 5).
- One reference convention, declared in results: mean aerodynamic chord and projected span (finding 6).
- The moment reference includes the vertical CG (finding 9).
- Stall and tripped checks read the airfoil at each station, not the root airfoil of `wings[0]` (finding 7).
- The model fingerprint includes the AeroSandbox, NeuralFoil and AVL versions (finding 8).

Each fix comes with a test that fails before it.

### 5.2 MVP-2: inputs

- **Design folder** `designs/sae-adv-2027/`: `intent.yaml` with the requirement table of section 2 (ID, type, statement, numbers, units); the workbook; `geometry/<revision>/` for WingBuilder candidates; `runs/` written by the tools; `DESIGN_RECORD.md`, append-only, for revisions, delegations and decisions.
- **Workbook** `workbook.xlsx` with two sheets for the slice: Parts (component, mass low, expected, high, source, station x y z in the aircraft datum, envelope) and Mass cases (which parts and stations each case uses). The Optimizer reads it and checks units, that each component appears once, and that measured masses sit beside estimates. It does not write it.
- **Catalog** `data/catalog/`, one file per part, as the spec's section 2 defines: maker's part number, datasheet link and date read, status, limits, and low, expected and high values for the optimistic figures. For the slice: three or four motors suited to 8 to 10 in props on 4S, matching APC props from the shipped tables, one ESC per motor size, and 4S packs from about 1300 to 3000 mAh. The agent proposes entries; the designer approves them before MVP-5.
- **Mass model.** Printed LW-PLA surface mass per unit area with a range, from the designer's own slicer output where it exists (Plane-Slicer runs) and labelled as an estimate otherwise; carbon spar tube by length and stock; servos, wiring, landing gear with a steerable wheel, autopilot, GPS, receiver, telemetry and airspeed sensor from datasheets, each with a range.
- **Geometry** read from a WingBuilder candidate through the MVP-0 adapter, with WingBuilder gaps closed as approved at the gate.

### 5.3 Provisional fuselage

A pod given as length, width, height and nose and tail shape factors in the workbook, sized by the agent around the payload block, pack and avionics. Its drag comes from the existing body buildup (`aero.body_cd0`), and its mass from a printed-shell estimate with a range. Landing-gear drag is added as a declared drag area with a range.

### 5.4 MVP-3: evaluation of a fixed candidate

For each mass case and flight case:

- Mass and CG from the workbook, including the vertical CG.
- Trim at the slowest, cruise and fastest speeds; static margin at trim; stall speed from per-section maximum lift.
- **Ground roll** to liftoff: thrust from the propeller tables from standstill to liftoff speed, rolling friction coefficient with a range for a paved runway, lift and drag in the ground-roll attitude, liftoff at 1.1 times stall speed. Report distance, time and current. Report the curve of maximum payload against density altitude from -1,000 to 3,000 ft.
- **Rotation check** at liftoff speed with the most forward CG (R6).
- **Mission energy** as a sum of segments: full-power takeoff and climb to 100 ft, circuits at cruise for the rest of four minutes, approach. Each segment uses the propulsion model at its own speed.
- **Aileron authority** from AVL (R7).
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
5. Reports to the designer: the best candidates with their verdicts, what limited each, which estimates matter most, and what it would try next.

The designer reviews the trial and the comparison page. Their findings become spec revisions and shape section 8.

## 7. Acceptance for the slice

- The spike report exists and the designer approved the gate.
- Each MVP-1 fix has a test that failed before it.
- A WingBuilder candidate with a winglet and a plain candidate both evaluate, with the analysis-to-loft discrepancy reported (spec scenario 2).
- Moving the payload between two stations leaves total mass unchanged and moves the CG and trim (spec scenario 3).
- At least one requirement reports "passes at expected, fails at an extreme" with the input named, or the trial shows why none did (spec scenario 9).
- The ground roll of one candidate agrees with an independent hand calculation within a stated tolerance (spec scenario 12, first half).
- Left and right aileron commands on a symmetric aircraft give opposite roll moments of equal size and the helix-angle verdict names its governing case (spec scenario 13, aileron part).
- The trial ran within its budget and the designer has its report.

## 8. After the slice

Sketch only; revised after the trial.

- **M1, retire and clean up:** delete the CasADi optimizer and scripted studies, parametric fuselage and brief generators, spar, stress and stiffness constraints, T-tail, the Optimizer's own equipment list and the PySide GUI. Issues #1, #3, #5 and #10 to #13 close with the removed code; #2 and #6 are fixed where the code survives; #4, #7, #8 and #9 are re-checked against what remains.
- **M2, inputs complete:** full workbook, stale marking by requirement ID, the catalog's gap reporting.
- **M3, evaluation complete:** the remaining control criteria of the spec's section 6 (rudder, yaw and roll stability, V-tail mixing), tip stall, nose ballast.
- **M4, sizing from a partial brief:** the sizing chart, mass and energy closure, power-set checks.
- **M5, mission complete:** climb modelling, approach and landing distance, hand-launch screening.
- **M6, comparison and search:** bounded search rebuilt through WingBuilder, the second route.
- **M7, fuselage return:** STEP import of the designer's fuselage, fuselage guidance numbers, fuselage and surface fixes, CFD corrections.

## 9. Open items for the designer

- The 150 ft takeoff distance is an assumption until the runway is known.
- Catalog entries need approval before the trial.
- WingBuilder gaps found by the spike need approval before they are built.
