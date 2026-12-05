# Plan: a flying wing to test the whole stack

**Status: draft for review, 2026-12-04.** This plan is for an executing agent that has not seen the planning conversation. It covers work in three repositories (WingBuilder, this Optimizer and the CFD workbench), followed by the designer's CAD, slicing, printing and a flight. Every path below names its repository, because WingBuilder's Python package is also called `planeopt`.

## 1. Purpose

The designer wants one simple aircraft built over the 2026–27 winter break. Its job is to run the tools built so far, end to end, on a real aircraft that then flies:

1. WingBuilder creates a candidate from planform parameters, including its tip fins (built with the winglet law) and rounded tip caps, and runs the spar check on it.
2. The Optimizer evaluates that candidate as drawn and an agent-led loop compares a few candidates.
3. The CFD workbench checks the chosen candidate's pitching moment and stall pattern against the Optimizer.
4. The designer details the CAD in SolidWorks, Plane-Slicer slices the printed pieces, and the aircraft flies.

**Success, as the designer defines it: the aircraft flies controllably.** Accuracy is a second, informal output. The flight records how far the trimmed elevon position and the flying CG differ from what the Optimizer predicted.

**Why a flying wing (designer, 2026-12-04).** There is no fuselage tool, and a flying wing needs no fuselage. It uses WingBuilder's most mature work, since tip fins are winglets. It gives CFD a real question, because lifting-line tools are weakest on a tailless aircraft's pitching moment and tip stall. It is also the simplest airframe to print.

**Relation to the SAE MVP ([PLAN.md](PLAN.md)).** That plan's design trial is blocked because WingBuilder cannot create a candidate with controls and run a spar check on it ([MVP_SPIKE.md](https://github.com/M0ooBot/Optimizer/blob/mvp/docs/MVP_SPIKE.md) on the `mvp` branch). FW-1 below builds that capability, so the flying wing unblocks the SAE trial rather than competing with it. FW-2 changes the Optimizer's evaluation so the SAE intent and the flying-wing intent run through the same code.

**Process scope.** The Engineering-Harness process draft and CHARTER I12 limit the first version to a conventional tail and a V-tail. The designer added the tailless flying wing as the next configuration on 2026-12-04, as recorded in CHARTER Part 2e. Following the process, the configuration needs its geometry in WingBuilder, its trim and control model in the Optimizer, and its test cases. FW-1 and FW-2 supply them.

## 2. The design question

**Aircraft:** a tailless swept flying wing. It is hand launched and lands on its belly on grass or snow. A single pusher motor sits at the trailing edge on the centreline, and there are two elevons. There is no rudder. Directional stability comes from fixed tip fins built with WingBuilder's winglet law and closed with its rounded cap. The battery, ESC, receiver and servos sit in the thick centre section of the wing, so there is no pod.

**Brief (designer, 2026-12-04):** something simple that flies controllably, with a span of 1.0 to 1.2 m.

**Construction:** LW-PLA wing panels printed through Plane-Slicer, with one straight carbon-fibre tube in each half. Each half's tube engages a centre section that the designer details in CAD (the battery bay, the motor mount and the joint for the two tubes). The fins are part of the wing panel's tip piece.

**Design conditions.** Winter flying near Toronto: the design day is 0 °C at 150 m field elevation, air density about 1.27 kg/m³. Also report a 20 °C day at the same elevation, about 1.18 kg/m³, because the aircraft may fly in spring. Every must passes on both days. The warm day governs stall speed, and the cold day governs the highest Reynolds numbers and any cold-pack effect, which is not modelled and is listed as not checked.

### Requirements (intent file)

The coordinator set the numbers marked † from the designer's direction ("just something that flies controllably"). They are the designer's to change. Where the Optimizer's library already has a default criterion, the builder uses it and records any difference from the number given here (CHARTER I22).

| ID | Type | Requirement |
|---|---|---|
| W1 | must | Projected span from 1.00 to 1.20 m, including the fins and caps. Each printed piece fits the Bambu P1S build volume (256 × 256 × 256 mm) in a printable orientation that WingBuilder's spar check records. |
| W2 | must | Static margin between 5 % and 10 % of the mean aerodynamic chord† at trim, with power on and power off, at the most forward and most aft CG of every mass case. Power on adds the pusher's thrust and its moment about the CG at the thrust that trims the speed. Thrust comes from the motor's installed axis and thrust point in the workbook. Slipstream over the wing and the propeller's normal force are not modelled and are listed as not checked. |
| W3 | must | Pitch trim by symmetric elevon deflection uses at most one third of the elevon's throw. This must hold at the launch speed with the most forward CG, at cruise and at the fastest speed with the most aft CG, both power on and power off. The result also reports the change in trim deflection from power off to full power, because a pusher above or below the CG changes trim with throttle. |
| W4 | must | Elevon mixing stays within travel. Each elevon keeps within its physical travel under the pitch-trim command plus a full roll command in both directions, at every trim case in W3. A failure names the elevon, the case and the amount. This is the flying-wing counterpart of the SAE plan's R10. |
| W5 | must | Roll authority. At the launch speed, the roll travel left after pitch trim reaches a wingtip helix angle (pb/2V) of at least 0.07, computed with AVL. |
| W6 | must | Directional and lateral stability from AVL at cruise. The yaw stiffness Cn_β is positive with margin: at least 0.03 per radian† at the expected value. The roll due to sideslip Cl_β is negative. The verdict carries the AVL model band (±25 %). |
| W7 | must | Gentle stall. Stall speed is the speed at which the first wing section reaches its own maximum lift. It is at most 8.0 m/s† at takeoff mass on the warm day, and the result names the station. That first station lies inboard of 60 % of the semispan†. When it stalls, the section at the elevon's mid-span is at or below 90 %† of its own maximum lift. A wing that stalls first at the tips fails, naming the station. |
| W8 | must | WingBuilder's straight-spar check passes on the candidate for each half. One straight tube runs from the root face across every print joint into the tip piece, with full-diameter engagement, the channel wall margin and the build height recorded (CHARTER I14). |
| W9 | must | The battery fits. The chosen pack's envelope, plus a stated clearance, sits inside the centre-section skin at its workbook station. This is WingBuilder's envelope-in-skin check (CHARTER I3 gives WingBuilder the clearance checks). |
| W10 | must (screened) | Hand-launch screen (CHARTER I12: hand launch gets screening criteria only, so the verdict stays **open** and the designer approves it). Three criteria: static thrust-to-weight of at least 0.5†; a launch speed (1.2 × the W7 stall speed) of at most 10 m/s†; and a full-throttle climb rate of at least 1.5 m/s† at the launch speed. The propeller disc clears the airframe and fins by at least 15 mm†. |
| W11 | target | Endurance at least 8 min† at cruise. The energy reserve and the usable share of the pack are one budget, counted once (CHARTER I22). A miss is reported and does not rule a candidate out. |
| P1 | primary measure | Stall speed W7 in m/s, lower is better, among candidates that pass every must. A lower stall speed means an easier launch and a softer landing. Reported as low, expected and high, naming the governing station. Worked example: two candidates both pass every must, and one stalls at 7.2 m/s at its root and the other at 7.6 m/s at 45 % semispan; the first ranks higher. The designer confirms this formula once. |

**Mass cases:** one flight mass, with the pack at its forward and aft station limits to give the CG range. There is no payload.

**Speeds:** launch speed is 1.2 × stall speed. Cruise and fastest speed are chosen by the agent and recorded with the reason.

**Delegation:** free: span within W1, area, taper, sweep, washout, airfoil choice per station, centre-section thickness and chord, fin height, cant, toe and area, elevon span and chord, pack and equipment stations, and the power set from the approved catalog. Locked: tailless, one pusher on the centreline, two elevons, no rudder, the construction, and the requirements above. Budget: about eight candidates, then the agent reports to the designer. No CFD run without asking. The delegation goes into the design folder's `AGENTS.md`.

**Out of scope:** flight controllers and stabilisation (the designer picks; the workbook carries a placeholder mass with a range), landing loads, structural strength (waits for FEA, CHARTER I4), gusts and turbulence, launch dynamics beyond the W10 screen, and bounded numerical search.

### First estimate (for orientation only; the trial agent writes its own)

A 1.1 m span, 0.23 m² wing at 0.70 kg has a wing loading of about 3.0 kg/m². With an effective maximum lift coefficient of 0.75, typical of a reflexed swept wing, the stall speed is about 7.6 m/s on the warm day. The current catalog's lightest set (Cobra 2808/30, APC 8×4E, Skywalker 20A, Tattu 1300 mAh 4S) gives a static thrust-to-weight around 1 at that mass, after the review's H2 calibration. A pusher needs the pusher-rotation version of the propeller, a new catalog entry for designer approval. It takes the tractor's performance table as a labelled stand-in (CHARTER I21).

## 3. Working rules for executing agents

- Work in git worktrees. Other sessions share `~/repos/Optimizer`, `~/repos/Wing-Builder` and `~/repos/CFD` on main, so never check out branches there. Use worktrees `~/repos/Optimizer-fw` (branch `flying-wing`) and `~/repos/Wing-Builder-fw` (branch `flying-wing`). The CFD repo is about 1.1 GB, so clone it once into `~/repos/CFD` only when FW-0 item 3 needs it.
- **Base of the Optimizer work.** FW-2 needs the `mvp` branch (MVP-0 to MVP-4 plus the review fixes, re-checked at `e8a247b7`), which is not on main. Ask the designer whether to merge `mvp` into main first. If not, branch `flying-wing` from `origin/mvp`.
- Commit and push after each sub-step. No co-author or agent attribution lines in commits.
- `/tmp` is a small RAM disk. Create virtual environments and large scratch only under `~/`.
- **No SolidWorks calls by agents.** Anything that needs SolidWorks is handed to the designer as a runner or a written procedure.
- Shared laptop: one heavy job at a time (CFD solves, STEP batches), at most three parallel workers.
- Each milestone is built by a builder subagent and reviewed by a fresh subagent before the coordinator reports or merges.
- When a step finds that this plan is wrong, stop and report rather than improvise a different design. Ask the designer before changing approved WingBuilder geometry laws (the winglet law, the morph cap) or loosening a rule.

## 4. FW-0: spike (gate before anything else)

A short investigation whose results go to the designer before FW-1. Record the results in `docs/FW_SPIKE.md` in this repository, with the scripts used.

1. **WingBuilder from scratch.** Starting from the capability table in [MVP_SPIKE_GEOMETRY.md](https://github.com/M0ooBot/Optimizer/blob/mvp/docs/MVP_SPIKE_GEOMETRY.md) (Optimizer, `mvp` branch), determine what is missing to produce a closed STEP of one wing half from parameters. The half needs a swept, tapered planform with washout, a reflexed airfoil at the tip and a thicker one at the root, an elevon hinge, a tip fin from the winglet law at a cant near 90° with toe, and the morph cap on the fin tip. The building blocks are `SurfaceDefinition` (sweep, twist, one hinge, one seed profile), `phase0_winglet.py`, `phase0_rounded_cap.py` and `spar.py` (WingBuilder repository). Check three things in particular. Does the winglet law accept a fin-like cant and height? It was approved at 75° cant and 60 mm rise. Does the combined winglet-and-cap path, merged in PR #2, run on a parent that is not Wing B? Can the profile vary between stations? List each gap with the smallest change that closes it. Do not build the changes in the spike.
2. **Optimizer on a tailless aircraft.** Build a hand-made tailless fixture in AeroSandbox: a 1.1 m span, 25° leading-edge sweep, taper about 0.5, 3° washout, a reflexed tip section (for example MH 45 or EH 2.0/10, from the UIUC database), and tip fins modelled as part of the same continuous wing, never a separate wing (the integration review saw CL = 123 from a separate winglet wing in the VLM). Check four things:
   - lifting-line trim with the elevon as the pitch control at three speeds;
   - static margin at trim, and its variation across three meshes;
   - AVL Cn_β and Cl_β, and the helix angle from antisymmetric elevons, through `asb.AVL`, with the control cards exported correctly (the MVP spike found the writer can repeat cards at shared stations);
   - the first-section stall from the lifting-line spanwise load (the H1 fix on `mvp`).

   Report anything that misbehaves on a near-vertical fin section, in the lifting line or in AVL.
3. **CFD import.** Import a STEP of the fixture's loft into the CFD workbench. Map the aircraft frame (the workbench uses +Z toward the nose, +Y up and X spanwise; the WingBuilder adapter maps legacy coordinates to AeroSandbox as `(-Z, -X, +Y) / 1000`). Check that the body roles need no nosecone or propeller and that pitching moment about a named point reads back. Prepare a mesh; do not solve.

**Gate:** the designer reads `FW_SPIKE.md` and approves the FW-1 and FW-2 changes, or changes the plan.

## 5. FW-1: WingBuilder (in the WingBuilder repository)

Build the smallest changes the spike lists. The expected scope is below; the spike may shrink or grow it.

1. **Candidate creation.** An entry point and MCP tool that create a candidate revision from explicit parameters rather than editing a named parent. The parameters are root placement, half-span, root and tip chord, sweep, washout, a profile reference per station (from the Airfoil Converter's profile set, with source), and an optional centre section of its own chord and thickness. The existing edit operation stays. This is also the change the SAE plan's MVP-5 waits for, so build it for both configurations.
2. **Controls with identity.** Elevons as a mirrored pair, each with a stable ID (`elevon_left`, `elevon_right`), hinge line, positive direction, travel and sign convention, exported with the revision. The same structure serves ailerons and ruddervators.
3. **Tip fin.** The winglet law used as a fin. Height, cant, toe and sweep are given as winglet parameters. The fin is part of the same versioned candidate, with the open analysis span and the manufactured cap identified separately (the MVP spike's fourth row). The morph cap closes the fin tip. Approved laws are used as they are.
4. **Spar check on candidate geometry.** Generalise the check (MVP spike, third row) so it reads closed candidate geometry with named root and joints, not the Wing B face assumptions. It verifies one straight tube per half, records the stock, axis, length, tip engagement, each piece's build height and the channel wall margin, and returns pass or fail with the input checksum. Use the 6.0 mm tube and 6.4 mm bore of the verified Wing B parent as the default stock, unless the designer names another.
5. **Envelope-in-skin check (W9).** Given a box envelope (the battery from the catalog's dimensions), its station and a clearance, report whether it fits inside the skin and the smallest clearance and where it occurs.
6. **Revision bundle.** Write the candidate to `designs/flying-wing-1/geometry/<revision>/` (Optimizer repository): the definition, sampled sections with profiles, hinges with travel, the fin and cap identification, the closed STEP of each half, check results and checksums, and the WingBuilder commit.

**Acceptance:**
- A swept tapered candidate with a reflexed tip, elevons and capped fins builds from parameters to closed, valid STEP solids.
- Its spar check passes, and a candidate whose tip is too thin for the tube fails, naming the station.
- A pack box that is too tall for the centre section fails W9, naming the clearance.
- The existing WingBuilder test suite still passes.

## 6. FW-2: the Optimizer (in this repository)

1. **Requirements by check, not by ID.** `mvp_evaluate.evaluate` accepts only the SAE intent with R1 to R11 and P1 exactly once (`mvp_evaluate.py`, around line 286). Give each requirement in `intent.yaml` a `check` naming a library criterion (for example `static_margin_window`, `pitch_trim_throw`, `control_mixing_travel`, `helix_angle`, `spar` or `stall_speed`), with the numbers it reads. Evaluation dispatches by check. The SAE intent is rewritten to the new form and must give identical verdicts, as a regression test.
2. **Tailless configuration.** `mvp_candidate.read_candidate` accepts `tail_type: none` with elevons. Trim uses symmetric elevon as the pitch control and roll uses antisymmetric elevon, both in the lifting line and in AVL. Elevon mixing (W4) reuses the combined-travel logic built for R10.
3. **New checks:** `lateral_directional` (W6, AVL Cn_β and Cl_β), `stall_location` (W7's station and elevon-section limits, from the same lifting-line load used for stall speed), `envelope_fit` (W9, read from the WingBuilder bundle), `hand_launch_screen` (W10, always reported as open) and `throttle_trim_change` (part of W3).
4. **Pusher installation.** The motor's thrust axis and point come from the workbook as before. Check that a thrust point behind the trailing edge and above or below the CG gives the expected pitching moment.
5. **Recommended CG.** For a passing candidate, report the CG range along the root chord in which W2, W3 and W5 all pass. Give it in millimetres from the root leading edge, which is the number the designer marks on the wing for balancing. Also report the expected trim deflection of the elevons at cruise, the number the flight compares against.
6. **Design folder** `designs/flying-wing-1/`: `intent.yaml` from section 2, `workbook.xlsx` with Parts and Mass cases sheets (no landing-gear sheet; record belly landing in the intent), `AGENTS.md` with the delegation, `DESIGN_RECORD.md` and `runs/`. The mass model uses LW-PLA surface mass with a range from the designer's Plane-Slicer prints where they exist (Plane-Slicer UTAT exports), labelled as an estimate otherwise.
7. **Catalog:** propose the pusher propeller entry (and a 3S pack if the agent finds 4S too heavy). The designer approves catalog entries before FW-3.

**Acceptance (each with a test):**
- The SAE intent in check form reproduces its previous verdicts.
- Moving the CG aft lowers the static margin. A CG behind the neutral point fails W2, and the margin crosses zero within 1 % of the mean chord of the neutral point that AVL reports.
- A tailless wing with a cambered, non-reflexed section and no washout fails W3, because trim needs more than one third of the elevon's throw. The result names the case and the deflection.
- The same wing with its fins removed fails W6, naming Cn_β.
- An untwisted wing with taper 0.3 fails W7 with a tip station named, and adding washout moves the first station inboard.
- A pitch trim and a roll command that each fit, but together exceed one elevon's travel, fail W4, naming that elevon and the case.
- The recommended CG range lies inside the range in which W2 passes, and its ends are each set by a named must.
- Raising the pusher's thrust point by a known distance changes the trim pitching moment by thrust times distance, within 2 %.

## 7. FW-3: the trial

A fresh agent, not one of the builders, runs the design question through the WingBuilder and Optimizer MCP servers:

1. Writes `intent.yaml` and the P1 formula with its worked example for the designer to confirm.
2. Chooses the airfoils (root and tip, reflexed or with enough washout) with sources and the condition that would reopen them.
3. Writes a hand estimate of area, mass, stall speed and power before the first run.
4. Proposes candidates, writing each one's expected result before evaluating, within the delegation and budget.
5. Reports the best candidates with their verdicts, what limited each, the recommended CG and trim deflection, which inputs matter most, and what it would try next.

The designer picks the candidate to build.

## 8. FW-4: CFD spot check (CFD repository)

CHARTER I22 requires a CFD spot check before the lifting surfaces are accepted. The question: **does the chosen candidate's pitching moment, and the place where it first stalls, agree with the Optimizer?**

- **Geometry:** the full-span closed STEP from the revision bundle, with elevons neutral and no propeller (a blades-removed, power-off airframe). Full span, not a half model.
- **Cases:** the designer's setup on the design day. Run two angles of attack: the Optimizer's cruise trim angle, and the angle at which the Optimizer predicts the first section reaches 90 % of its maximum lift. Report lift, drag and pitching moment about the recommended CG. Take the slope between the two angles and the neutral point it implies. At the higher angle, report the wall-shear map and where reversed flow first appears.
- **Mesh:** workbench defaults, plus one refined mesh on the cruise case to show numerical sensitivity.
- **Comparison,** recorded in the CFD study and in `DESIGN_RECORD.md` (Optimizer):
  - CL and Cm at matched angles against the Optimizer's lifting line;
  - the neutral point against the Optimizer's, against the ±3 % MAC margin band;
  - the first separated region against W7's first station.

  When a difference exceeds its band, the agent reports what it changes: the recommended CG, the trim deflection, or the W7 verdict. The designer decides whether to adopt the CFD value. CFD corrections do not edit the Optimizer automatically.
- Solves are launched by the designer or with their approval, one at a time. A run at about 3 million cells took hours on this laptop (RC v1).

## 9. FW-5: CAD, slicing and printing (designer, with agent support)

1. **CAD route.** Choose one:
   - **Route A (default):** import each half's closed STEP into SolidWorks as a solid body.
   - **Route B:** build the wing through the Airfoil Converter's tip path ([CONVERTER-TIP-PLAN.md](https://github.com/M0ooBot/Wing-Builder/blob/converter-tip-plan/docs/CONVERTER-TIP-PLAN.md)), if its S3 work is accepted in time.

   The designer then adds the centre section (battery bay, hatch, motor mount, tube joint), the servo pockets, the elevon cut and hinge, the tube bores and the print splits. Agents supply the dimensions and positions from the revision bundle and the workbook. They make no SolidWorks calls.
2. **Pieces.** Each wing piece exports as `segment.step` for Plane-Slicer (its input contract, [SPEC-v0](https://github.com/M0ooBot/Plane-Slicer/blob/main/docs/SPEC-v0.md)). The centre section and fins may print in regular PLA through Bambu Studio if the designer prefers.
3. **Weigh and re-check.** Enter measured masses in the workbook beside the estimates, re-evaluate the built revision, and get the recommended CG and trim deflection for the as-built aircraft.

## 10. FW-6: flight

1. Balance at the recommended CG and set the elevon throws and the expected reflex trim from FW-5 step 3.
2. Do glide tests over soft ground, then a hand launch at full throttle into the wind.
3. Record in `DESIGN_RECORD.md`:
   - whether it flew controllably (the success criterion);
   - the CG flown;
   - the elevon trim needed for hands-off level flight, measured on the ground afterwards, against the predicted value;
   - any change in trim with throttle;
   - launch behaviour;
   - the designer's notes on handling.

These numbers are the stack's first flight evidence. Differences go to the designer as proposed spec changes, not silent model edits.

## 11. Order and gates

| Step | Who | Gate to continue |
|---|---|---|
| FW-0 spike | builder + reviewer | designer approves FW-1 and FW-2 scope |
| `mvp` merge decision | designer | before FW-2 starts |
| FW-1 WingBuilder and FW-2 Optimizer | builders, may run in parallel | each reviewed; acceptance above |
| Catalog approval | designer | before FW-3 |
| FW-3 trial | fresh agent | designer picks a candidate |
| FW-4 CFD | agent + designer launches | designer accepts the surfaces (or adopts a CFD correction) |
| FW-5 CAD, print, weigh | designer, agent support | as-built re-check passes |
| FW-6 flight | designer | — |

## 12. Open items for the designer

- The values marked † in section 2 (margin window, stall limit and its location, the hand-launch screen, the Cn_β minimum, endurance) were set by the coordinator.
- The design day: winter 0 °C, with spring 20 °C also checked. Change it if the first flight will be elsewhere.
- Whether to merge `mvp` into main before FW-2.
- Catalog approval, including the pusher propeller entry. The catalog holds 4S packs only.
- The CAD route (A or B) and whether the centre section and fins print in LW-PLA or regular PLA.
- The flight controller or stabiliser, if any.
