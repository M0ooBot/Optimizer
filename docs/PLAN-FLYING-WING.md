# Plan: a flying wing to test the whole stack

**Status: draft, 2026-12-04; Opus review folded in the same day (evaluator scope, margin window against the model band, Plane-Slicer's input contract and print orientation, elevon travel, CFD angles, centre-section ownership, bundle contract, pusher safety). 2026-12-07: CHARTER I24 (span loading left to the search, and tracked) and a tailless solver probe folded in (pitch-trim authority in FW-0, fin size in W6). Later on 2026-12-07: fin cant made free, and segment splitting moved from WingBuilder to the designer's CAD, with W1 checked from the planform; W12 (lateral-directional modes) added, and the fin direction and section recorded; the WingBuilder work (FW-0 item 1, FW-1) split into its own plan in the WingBuilder repository.** This plan is for an executing agent that has not seen the planning conversation. It covers work in three repositories (WingBuilder, this Optimizer and the CFD workbench), followed by the designer's CAD, slicing, printing and a flight. Every path below names its repository, because WingBuilder's Python package is also called `planeopt`.

## 1. Purpose

The designer wants one simple aircraft built over the 2026–27 winter break. Its job is to run the tools built so far, end to end, on a real aircraft that then flies:

1. WingBuilder creates a candidate from planform parameters, including its tip fins (built with the winglet law) and rounded tip caps, and runs the spar check on it.
2. The Optimizer evaluates that candidate as drawn and an agent-led loop compares a few candidates.
3. The CFD workbench checks the chosen candidate's pitching moment and stall pattern against the Optimizer.
4. The designer details the CAD in SolidWorks, Plane-Slicer slices the printed pieces, and the aircraft flies.

**Success, as the designer defines it: the aircraft flies controllably.** Accuracy is a second, informal output. The flight records how far the trimmed elevon position and the flying CG differ from what the Optimizer predicted.

**Why a flying wing (designer, 2026-12-04).** There is no fuselage tool, and a flying wing needs no fuselage. It uses WingBuilder's most mature work, since tip fins are winglets. It gives CFD a real question, because lifting-line tools are weakest on a tailless aircraft's pitching moment and tip stall. It is also the simplest airframe to print.

**Relation to the SAE MVP ([PLAN.md](PLAN.md)).** That plan's design trial is blocked because WingBuilder cannot create a candidate with controls and run a spar check on it ([MVP_SPIKE.md](MVP_SPIKE.md)). FW-1 below builds that capability, so the flying wing unblocks the SAE trial rather than competing with it. FW-2 changes the Optimizer's evaluation so the SAE intent and the flying-wing intent run through the same code.

**Process scope.** The Engineering-Harness process draft and CHARTER I12 limit the first version to a conventional tail and a V-tail. The designer added the tailless flying wing as the next configuration on 2026-12-04 (CHARTER I23, Part 2e). Following the process, the configuration needs its geometry in WingBuilder, its trim and control model in the Optimizer, and its test cases. FW-1 and FW-2 supply them.

**Span loading (CHARTER I24, 2026-12-07).** The span loading is left to the search. A Prandtl bell loading was considered and is not required: its main payoff on a flying wing, proverse yaw when the elevons roll it, matters less with tip fins giving the directional stability, and with span capped and stall speed as P1 a full bell probably costs stall speed and endurance (a prediction, not a measurement). No twist law, spanload check or loading target is added, and washout stays free in the delegation. Two numbers are tracked for information only: where the chosen wing's loading falls between elliptical and bell, and the sign of its yaw due to elevon roll (FW-2 item 7, FW-3 step 5).

## 2. The design question

**Aircraft:** a tailless swept flying wing. It is hand launched and lands on its belly on grass or snow. A single pusher motor sits at the trailing edge on the centreline, and there are two elevons. There is no rudder. Directional stability comes from fixed tip fins built with WingBuilder's winglet law and closed with its rounded cap. The battery, ESC, receiver and servos sit in the thick centre section of the wing, so there is no pod. The pusher propeller folds, so belly landings do not strike it.

**Brief (designer, 2026-12-04):** something simple that flies controllably, with a span of 1.0 to 1.2 m.

**Spec 1 (designer, 2026-12-11).** The first aircraft is a small flyer to prove the design before a larger one. Every printed part is regular PLA, the outer panels included. The designer buys a small motor (since 2026-12-12 the T-Motor MN2806 EVO KV650, which replaced the KDE2315XF-965) and new spars; the spar stays the 6 mm carbon tube with the five-diameter socket rule. The span cap rises from 1.2 to 1.3 m because regular PLA roughly doubles the outer-panel mass: a Plane-Slicer slice of candidate A's outer panel gave 1.75–1.78 kg/m² against 0.82 in LW-PLA, which puts an all-regular-PLA aircraft near 0.8–0.9 kg and its stall speed near the 8 m/s limit at 1.2 m. The stall limit and the other requirements are unchanged. A second, larger aircraft built around parts the designer already owns (a D3548 900KV motor, a 4S 4000 mAh pack and 10 mm tubes) is deferred.

**Spec 2 (designer, 2026-12-12).** The span cap rose from 1.3 to 1.5 m ("it's really not much bigger than 1.3"). On 2026-12-13 the designer set it back to 1.3 m: at 1.5 m the candidates grew much larger than wanted. The LW-PLA ruling below stands. For now, the printed parts outside the centre section are LW-PLA, except the band where the wing turns into the fin, which stays regular PLA because it needs support. The centre section stays regular PLA. The stall limit and the other requirements are unchanged.

**Construction:** three kinds of printed part.
- **Outer wing panels** in LW-PLA through Plane-Slicer (spec 2, 2026-12-12; regular PLA under spec 1, LW-PLA before that), with the band where the wing turns into the fin in regular PLA, with one straight carbon-fibre tube in each half. Plane-Slicer prints a segment standing on its root face with the span along Z ([SPEC-v0](https://github.com/M0ooBot/Plane-Slicer/blob/main/docs/SPEC-v0.md)), so each panel is cut into segments that fit the plate in that orientation. The designer cuts the segments in CAD (FW-5); no tool splits them.
- **The centre section,** printed separately in regular PLA through Bambu Studio.
- **The fins with their caps, and the elevons,** printed as separate pieces. A canted fin cannot stand on a span-vertical tip segment, and Plane-Slicer v0 has no living hinges.

WingBuilder owns the outer shape of every piece, the centre section included. The designer details the inside in CAD: the battery bay and hatch, the motor mount, the servo pockets, the tube sockets, the fin and elevon attachments, and a launch grip.

**Design conditions.** Winter flying near Toronto: the design day is 0 °C at 150 m field elevation, air density about 1.27 kg/m³. Also report a 20 °C day at the same elevation, about 1.18 kg/m³, because the aircraft may fly in spring. Every must passes on both days. The warm day governs stall speed, and the cold day governs the highest Reynolds numbers and any cold-pack effect, which is not modelled and is listed as not checked.

### Requirements (intent file)

The coordinator set the numbers marked † from the designer's direction ("just something that flies controllably"). They are the designer's to change. Where the Optimizer's library already has a default criterion, the builder uses it and records any difference from the number given here (CHARTER I22).

| ID | Type | Requirement |
|---|---|---|
| W1 | must | Projected span from 1.00 to 1.30 m (spec 1, 2026-12-11; raised to 1.50 m by spec 2 on 2026-12-12 and set back to 1.30 m on 2026-12-13; 1.20 m before spec 1), including the fins and caps. Each outer-panel segment fits the Bambu P1S build volume (256 × 256 × 256 mm) in Plane-Slicer's orientation. Standing on its root face, its height is at most 256 mm and its footprint fits the plate. The footprint is the chord and thickness swept across the segment's height, so sweep and a long root chord shorten the segments. Check each capped fin for fit in an available orientation. Report the centre section's three extents in a named frame and mark it “designer splits for printing.” W1 uses span, outer-panel fit and fin fit. The Optimizer's `print_fit` check (FW-2 item 7) works out from the planform each segment's largest height, walking out from the root, and so the number of segments per half. The designer cuts the segments in CAD. |
| W2 | must | Static margin at trim of at least 4 % of the mean aerodynamic chord† at the most aft CG and at most 15 % at the most forward CG, with power on and power off. The margin is judged with the model band (±3 % MAC, CHARTER I11), so a plain pass needs an expected margin of at least 7 % at aft CG and at most 12 % at forward CG. The pack's station range in the workbook must keep the CG inside that window. This window overrides the library's 8–15 % default for a tailless aircraft, which the design studies spec allows when the intent file sets other limits. Power on adds the pusher's thrust and its moment about the CG at the thrust that trims the speed. Thrust comes from the motor's installed axis and thrust point in the workbook. Slipstream over the wing and the propeller's normal force are not modelled and are listed as not checked. |
| W3 | must | Pitch trim by symmetric elevon deflection uses at most one third of the elevon's throw, where throw is the physical travel in that direction from neutral. Travel is locked at ±20°† per elevon (servo and hinge limit), so the limit is 6.7° up or down, judged with the ±2° pitch-trim band. This must hold at the launch speed with the most forward CG, at cruise and at the fastest speed with the most aft CG, both power on and power off. The result also reports the change in trim deflection from power off to full power, because a pusher above or below the CG changes trim with throttle. |
| W4 | must | Elevon mixing stays within travel. For a wing with tip fins, derive the largest single differential command that fits each elevon at both edges of the ±2° pitch band, in both roll directions and at every W3 trim case. Report the limiting elevon, case, direction, combined deflection and margin. This is the flying-wing counterpart of the SAE plan's R10. |
| W5 | must | Roll authority. At launch, use AVL to check both signs of the wingtip helix angle (pb/2V) target of 0.07 with the physical travel left at each pitch-band value. For a wing with tip fins, bound the differential command by the one W4 setting, including during the CG search. |
| W6 | must | In every required cruise case, nominal AVL yaw stiffness Cn_β must be at least **0.025 per radian** and Cl_β must be negative. This provisional FW-1 exploration threshold replaces the general 0.040 default. Report the ±25 % AVL sensitivity band. The 2026-12-07 probe (FW-0 item 2) found Cn_β 22 to 26 % lower with lifting line and VLM than with AVL on the same wing. Only AVL judges W6. |
| W7 | must | Gentle stall. Stall speed is the speed at which the first wing section reaches its own maximum lift. It is at most 8.0 m/s† at takeoff mass on the warm day, and the result names the station. That first station lies inboard of 60 % of the semispan†. When it stalls, the section at the elevon's mid-span is at or below 90 %† of its own maximum lift. A wing that stalls first at the tips fails, naming the station. |
| W8 | must | WingBuilder's straight-spar check passes on the candidate for each half. One straight tube runs from the root face to the fin joint, with full-diameter engagement and the channel wall margin recorded (CHARTER I14). The tube sticks into the centre section's socket by at least five times its size: 5 × the diameter of a round tube, 5 × the side of a square one (designer, 2026-12-10; WingBuilder checks round tubes only and refuses square stock for now). Each socket's outboard end sits at the candidate's root joint; moving the sockets follows the existing delegation of equipment stations (not a separate ruling), and the floor always applies. Being straight and inside the skin, it crosses every segment cut the designer makes. |
| W9 | must | Everything fits. The envelopes of the pack (over its whole station range), the ESC, the receiver, both servos and the two tube sockets, each with a stated clearance, sit inside the skin at their workbook stations. The propeller disc clears the airframe and fins by at least 15 mm†. This is WingBuilder's envelope and clearance check (CHARTER I3). |
| W10 | must (screened) | Hand-launch screen. Hand launch gets screening criteria only (CHARTER I12), so the verdict stays **open** and the designer approves it case by case (I16, I17). Three criteria: static thrust-to-weight of at least 0.5†; a launch speed (1.2 × the W7 stall speed) of at most 10 m/s†; and a full-throttle climb rate of at least 1.5 m/s† at the launch speed. The climb model holds to 15°; when thrust exceeds what a steady 15° climb needs, the climb at 15° is reported as a lower bound and judged against the 1.5 m/s. The launch grip's distance from the propeller disc is a CAD item in FW-5. |
| W11 | target | Endurance at least 8 min† at cruise. The energy reserve and the usable share of the pack are one budget, counted once (CHARTER I22). A miss is reported and does not rule a candidate out. |
| W12 | must | Lateral-directional modes from AVL at cruise, with the workbook's mass and inertias, on both design days. The Dutch roll damping ratio is at least 0.08†. The spiral mode is stable, or its time to double is at least 20 s†. The roll mode is stable. These two limits are from MIL-F-8785C Level 1 for a small aircraft in cruise (Class I, Category B), taken as a starting point and not scaled to model size. That standard's frequency floors (ζω ≥ 0.15, ω ≥ 0.4 rad/s) and roll time constant (≤ 1.4 s) are reported but not required, because a model's modes are faster than a full-size aircraft's. For sensitivity reporting, vary each of Cn_β, Cl_β, Cn_r and Cl_p by ±25 % one at a time and recompute the modes. The result reports the ratio Cl_β / Cn_β, because a strong roll response to sideslip against a weak weathercock gives a lightly damped Dutch roll in gusts. |
| P1 | primary measure | Stall speed W7 in m/s, lower is better, among candidates that pass every must. A lower stall speed means an easier launch and a softer landing. Reported as low, expected and high, naming the governing station. Worked example: two candidates both pass every must, and one stalls at 7.2 m/s at its root and the other at 7.6 m/s at 45 % semispan; the first ranks higher. The designer confirms this formula once. |

**W6 and W12 during design exploration.** Screen each required cruise case using the nominal result. A candidate that meets the nominal limits but misses a band edge may continue in exploration. Keep the marginal verdict and flag it for review before flight. Missing evidence stays open. [FW-1 design record](../designs/flying-wing-1/DESIGN_RECORD.md#current-stability-requirements-for-design-exploration)

**Fin cant (designer, 2026-12-07).** Cant is free. Near-vertical fins are hard for WingBuilder to build, and they are not needed. On the probe fixture (AVL at 3° angle of attack, CL 0.14, a fixed 90 mm fin, `tools/fw_tailless_probe.py --cant-sweep`), a 75° fin keeps 90 % of the Cn_β of an 89° fin and a 60° fin keeps about 72 %. A lower cant adds projected span, which counts against W1, and makes Cl_β more negative down to about 60°, then less. The trial trades cant against fin size and span.

**Fin direction and section (designer, 2026-12-07).** The fins point up, with a symmetric section by default. Figures are from the probe fixture (`--fin-variants`, AVL, the same 90 mm fin at 75° cant, CG fixed, each case at the elevon-neutral angle that gives the cruise CL of 0.33). The fixture has no mass model, so only the classic spiral criterion Cl_β·Cn_r − Cn_β·Cl_r is given (positive is a stable spiral), not times to double.

| Fin | Cn_β | Cl_β | Cn_r | Spiral criterion | Cm at cruise |
|---|---|---|---|---|---|
| Up, symmetric | 0.029 | −0.170 | −0.016 | −0.0012 | −0.0053 |
| Down, symmetric | 0.034 | −0.008 | −0.012 | −0.0019 | −0.0040 |
| Up, NACA 4408, camber inboard | 0.029 | −0.169 | −0.024 | −0.0001 | −0.0133 |
| Up, NACA 4408, camber outboard | 0.029 | −0.171 | −0.010 | −0.0020 | +0.0031 |

- **Downward fins** roll the aircraft into a crosswind gust, because the fin's side force acts below the CG, and that pairs with the nose yawing into the wind. They take about 0.16 off the roll response to sideslip: Cl_β drops from −0.170 to −0.008, nearly neutral, so the aircraft barely rolls itself level from a bank. Their spiral is more divergent than with upward fins, and they would take every belly landing. WingBuilder's winglet law builds upward fins only.
- **Cambered fins** leave the static derivatives within about 2 %: Cn_β, Cl_β and the pitch stiffness dCm/dCL. They change two other things.
  - **Pitch trim.** Inboard camber shifts the pitching moment by about −0.008, nose-down. That is about 0.85° of elevon at AVL's elevon slope, or about 2° at the lifting line's (FW-0 item 2).
  - **Yaw damping.** Inboard camber raises Cn_r by about 50 %, which brings the spiral nearly to neutral. Outboard camber does the opposite.
  
  The winglet law accepts a cambered target profile, but every winglet built so far used a symmetric one. A cambered fin section is a WingBuilder capability to verify (§12); the trial may then use it for W12.
- **Fins that extend above and below the wing** would keep Cn_β and cancel most of the fins' contribution to Cl_β. That is the usual way to temper a strong roll response to sideslip. WingBuilder cannot build them.

On the fixture, the upward fins give Cl_β / Cn_β of about 5.8 at cruise. That strong roll response to sideslip suggests a lively Dutch roll in gusts, which W12 judges once the mass model gives inertias. The symmetric upward fin's nominal Cn_β of 0.029 clears the revised W6 floor but falls below it at the lower band edge. Within what WingBuilder builds today, the trial's levers are sweep, cant, fin size and toe.

**Library defaults kept:** the design studies spec's other default criteria apply unchanged, including cruise CL at most 0.7 of maximum lift and the tip Reynolds number floor. The results also report pitch damping (AVL Cm_q) for information. Dutch roll and spiral modes are judged by W12.

**FW-3 authority for wings with tip fins.** Full-geometry AVL governs W2, W3, W4's pitch input, W5 and the recommended CG. Apply the ±3 percentage-point MAC and ±2° pitch bands to the AVL outputs. Report both same-geometry lifting-line meshes and the separately labelled bare main wing as diagnostic evidence. W6 and W7 use their existing rules. Missing required AVL, power or case evidence leaves the affected check open. Older FW-2 runs used lifting-line agreement as an additional gate. [Solver record](FW_SOLVER_SPIKE.md) · [Designer ruling](https://github.com/M0ooBot/Optimizer/issues/14)

**Rulings of 2026-12-12 (designer).**
- **Motor:** only the motors listed in the intent's `allowed_motors`, at present the T-Motor MN2806 EVO KV650, held to 160 W.
- **Propeller:** folding catalog entries only (`folding_propellers_only`).
- **Baseline parts:** the CAMcarbon 10×6 folding propeller as the starting point (FW-3 chooses among the six approved folding propellers), the Skywalker 20A V2 Mini ESC (the 30A V2 Mini was the baseline while the KDE2315XF-965 was the motor) and the ModalAI M0184 receiver.
- **Hold rule:** `propeller_table_above_range: hold_top_re`. Above a measured propeller table's overall RPM or Reynolds range, Ct and Cp are held at the table's top Reynolds number instead of refusing the point. The J range stays strict. Each point is labelled against the runs made at its condition, static or wind tunnel: measured, extrapolated or held, with its distance past them. The wind-tunnel runs stop near 6,040 rpm and the static runs near 7,500 rpm. A verdict that read an extrapolated or held point lists it under `propeller_table_held`, and FW-3 reports it beside the verdict. [Usage](MVP_USAGE.md#power-set-rules-in-the-intent)
- **AVL validity:** a trim or lift-matched state past ±20° angle of attack or ±90° elevon is unresolved evidence, never a number. A believable trim past the installed travel still fails W3 or W4.

**Mass cases:** one flight mass, with the pack at its forward and aft station limits to give the CG range. There is no payload and no payload search.

**Speeds:** launch speed is 1.2 × stall speed. Cruise and fastest speed are chosen by the agent and recorded with the reason.

**Delegation:** free: span within W1, area, taper, sweep, washout, airfoil choice per station, centre-section thickness and chord, fin height, cant (any cant the winglet law builds and approves (75° is approved), below 90°; a near-vertical fin is not required (designer, 2026-12-07)), toe and area, elevon span and chord, pack and equipment stations, the elevon servos' stations and orientation (move and turn them; flat by default, designer, 2026-12-10), and the propeller, chosen freely among the six approved folding propellers (designer, 2026-12-12; the intent's `folding_propellers_only` makes the evaluator refuse any other kind, and the APC fixed-blade entries stay for other designs). The Skywalker 20A V2 Mini and Tattu 1300 are the approved ESC and pack, and another one needs the designer's approval first. Locked: the motor is the T-Motor Antigravity MN2806 EVO KV650 with 160 W as its hard limit (designer, 2026-12-12, replacing the KDE2315XF-965; the intent's `allowed_motors` makes the evaluator refuse any other, and the KDE and Cobra entries stay in the catalog but are not offered for FW-1), tailless, one folding pusher on the centreline, two elevons with ±20° travel, no rudder, the construction, and the requirements above. Budget: about eight candidates, then the agent reports to the designer. No CFD run without asking. The delegation goes into the design folder's `AGENTS.md`.

**Out of scope:** flight controllers and stabilisation (the designer picks; the workbook carries a placeholder mass with a range), landing loads, structural strength (waits for FEA, CHARTER I4), gust and turbulence response (W12 judges the free modes only), launch dynamics beyond the W10 screen, and bounded numerical search.

### First estimate (for orientation only; the trial agent writes its own)

These figures use the MN2806 EVO power set. Candidate A has an expected mass of 0.821 kg in spec 1's regular PLA (0.657 to 1.025 kg), which includes 8 g for the motor's propeller mount and sleeve. With an effective maximum lift coefficient of 0.75 (typical of a reflexed swept wing) and the warm day's 1.18 kg/m³, W7's 8.0 m/s needs about 0.28 m². At that mass a 1.3 m span, 0.32 m² wing (about 2.6 kg/m², aspect ratio 5.3) stalls at about 7.5 m/s, and a 0.27 m² wing at about 8.2 m/s and fails. A itself has about 0.26 m² of projected area, fins included, and its computed first-section stall is 7.94 m/s at 20 °C, an effective coefficient of about 0.83. That leaves 0.06 m/s, or about 12 g: above about 0.83 kg A misses the limit, and at 1.025 kg it would stall near 8.9 m/s. A larger wing is also heavier, because the outer panels weigh about 1.8 kg/m². Growing A to 0.32 m² adds about 0.11 kg and lowers its stall only to about 7.6 m/s. Expect W7 to set the wing area. [Mass and stall record](../designs/flying-wing-1/DESIGN_RECORD.md#motor-t-motor-mn2806-evo-kv650-2026-12-12)

**Candidate A does not pass today.** It is a starting shape for FW-3, not a candidate that only needs a little more area. At the workbook stations and 12 m/s cruise:
- **Balance.** The CG sits at x 193 to 201 mm, but A trims near 108 mm. The static margin falls to about −28 % MAC and the launch trims need up to about +30° of elevon against the 20° stop, so W2 to W5 fail. W6 fails there too, with Cn_β near 0.001 against 0.04. Move the pack and equipment forward or change the planform first, since these verdicts depend on the CG.
- **W7, stall location.** The first section stalls at 84 % semispan against the 60 % limit, and the section at the elevon's mid-span is then at 92 % of its maximum lift against 90 %. Area alone does not fix this. The levers are washout, taper and the tip sections.
- **W12, Dutch roll.** The damping ratio is about −0.03 to −0.04 on both days, so the mode grows. W12 needs at least 0.08.

**History, KDE2315XF-965 power set (replaced 2026-12-12).** A came to 0.846 kg (0.679 to 1.048), stalled at 8.06 m/s and needed about 0.29 m² by the same formula. The MN2806 EVO set without the mount and sleeve allowance gave 0.813 kg (0.652 to 1.013), 7.91 m/s and 0.28 m².

The power set comes from the catalog's folding propellers with the motor the intent allows. The 8×4 entry uses an APC table as a labelled stand-in (CHARTER I21). The other five (9×5 Z, 9×6, 10×6 Z, 10×8 and 11×6) use measured UIUC folding tables, whose full-throttle points are assessed under the hold rule above. Static thrust, climb and the distance past the measurements are tabulated for each propeller in the [catalog evidence](FW_CATALOG_GEOMETRY.md#folding-propellers-2026-12-12). The designer approved all six, with the motor, ESC, pack, receiver and servos, on 2026-12-12. FW-3 chooses among them on the evidence, and the designer makes the final pick before buying. [Approvals](../designs/flying-wing-1/DESIGN_RECORD.md#part-approvals-2026-12-12)

## 3. Working rules for executing agents

- Work in git worktrees. Other sessions share `~/repos/Optimizer`, `~/repos/Wing-Builder` and `~/repos/CFD` on main, so never check out branches there. Use worktrees `~/repos/Optimizer-fw` (branch `flying-wing`) and `~/repos/Wing-Builder-fw` (branch `flying-wing`). The CFD repo is about 1.1 GB, so clone it once into `~/repos/CFD` only when FW-0 item 3 needs it.
- **Base of the Optimizer work.** FW-2 builds on the MVP evaluator (MVP-0 to MVP-4 plus the review fixes, re-checked at `e8a247b7`), merged into main on 2026-12-07. Branch `flying-wing` from `origin/main`.
- Commit and push after each sub-step. No co-author or agent attribution lines in commits.
- `/tmp` is a small RAM disk. Create virtual environments and large scratch only under `~/`.
- **No SolidWorks calls by agents.** Anything that needs SolidWorks is handed to the designer as a runner or a written procedure.
- Shared laptop: at most three parallel workers. Heavy jobs (CFD solves, STEP batches) may run alongside other work; if SolidWorks or a solve crashes, recover and continue.
- Each milestone is built by a builder subagent and reviewed by a fresh subagent before the coordinator reports or merges.
- When a step finds that this plan is wrong, stop and report rather than improvise a different design. Ask the designer before changing approved WingBuilder geometry laws (the winglet law, the morph cap) or loosening a rule.

## 4. FW-0: spike (gate before anything else)

A short investigation whose results go to the designer before FW-1. Record the results in `docs/FW_SPIKE.md` in this repository, with the scripts used.

1. **WingBuilder from scratch.** Moved to the [WingBuilder plan](https://github.com/M0ooBot/Wing-Builder/blob/main/docs/PLAN-FLYING-WING.md) §4 (WingBuilder repository, private). It starts from that plan's §2, the state of WingBuilder on 2026-12-07.
2. **Optimizer on a tailless aircraft.** Build a hand-made tailless fixture in AeroSandbox: a 1.1 m span, 25° leading-edge sweep, taper about 0.5, 3° washout, a reflexed tip section (for example MH 45 or EH 2.0/10, from the UIUC database), and tip fins modelled as part of the same continuous wing, never a separate wing (the integration review saw CL = 123 from a separate winglet wing in the VLM). Check four things:
   - lifting-line trim with the elevon as the pitch control at three speeds;
   - static margin at trim, and its variation across three meshes;
   - AVL Cn_β and Cl_β, and the helix angle from antisymmetric elevons, through `asb.AVL`, with the control cards exported correctly (the MVP spike found the writer can repeat cards at shared stations);
   - the first-section stall from the lifting-line spanwise load (the H1 fix from the MVP);
   - **pitch-trim authority:** which source sets the wing's zero-lift pitching moment and the elevon's pitch effectiveness for W3, W4 and the recommended CG.

   Report anything that misbehaves on a fin section at the cants the trial would use, in the lifting line or in AVL.

   **Known before the spike (2026-12-07 probe, [`tools/fw_tailless_probe.py`](../tools/fw_tailless_probe.py), run with `--tip`).** A 1.0 m, 25° swept, taper 0.5, 3° washout MH 45 wing with a 22 % chord elevon and continuous 90 mm fins, CG at 8 % MAC margin, cruise CL 0.33 (0.70 kg at 12 m/s). Lateral derivatives are about the CG. The lifting line is AeroSandbox 4.2.10's, as `aero._run_ll` uses it, except for the vortex core radius (1e-8 against 1e-6). Its elevon slope and trim are at 2 panels per section; 4 panels gives the same slope.

   | Quantity | AVL | Lifting line | VLM |
   |---|---|---|---|
   | Neutral point, m from root LE (MAC 0.249 m) | 0.168 | 0.176, 0.177, 0.179 at 1, 2, 4 panels per section; broken at 8 (CL −2.9 at 5°) and NaN at 16 | 0.173 |
   | Cn_β per rad, fins on / off | 0.030 / 0.002 | 0.023 / −0.001 | 0.022 / 0.000 |
   | Cl_β per rad, fins on / off | −0.119 / −0.032 | −0.067 / −0.026 | −0.086 / −0.014 |
   | Elevon Cm per degree | −0.0094 | −0.0041 | — |
   | Cm at zero angle and deflection | +0.030 | −0.008 | — |
   | Symmetric elevon to trim at cruise | **−0.5°** | **about −20°**, a linear extrapolation outside the fitted 2° to 5° and ±6° (in effect, full travel) | — |

   Three findings for the spike:
   - **The lifting line fails at the fin junction when the mesh is refined.** With fins it gives usable numbers only at 4 panels per section or fewer; at 8 the lift and pitching moment go wrong, and at 16 (`LL_CHECK_RESOLUTION`) it returns NaN, so the Optimizer's own mesh check would crash on this wing. Without fins it runs at every resolution, though its neutral point still drifts from 0.172 to 0.179 m between 1 and 16 panels, 5.6 to 8.6 % MAC aft of AVL's fins-off 0.158 m. This is the near-vertical-fin misbehaviour the item asks about. Try the legacy core radius (`LEGACY_LL_VORTEX_CORE_RADIUS`, 1e-4), and if that does not fix it, decide how the fins enter the lifting line.
   - **Static margin is usable with care.** At 1 to 4 panels the lifting line puts the neutral point 3.2 to 4.5 % MAC aft of AVL (4.5 % at the Optimizer's default mesh), which is outside the ±3 % band W2 assumes. The spike says which source W2 uses, or widens the band.
   - **Pitch trim is not usable yet.** The lifting line, which `mvp_flight.LongitudinalModel` uses for trim, gives the elevon less than half of AVL's effectiveness and the reflex almost no nose-up moment. Without fins it gives nearly the same elevon slope (−0.0033 per degree at 4 panels, −0.0031 at 16), so this is the lifting line's own behaviour. As built it would fail this fixture on W3, and likely most reflexed designs. Neither solver is the truth: AVL is inviscid and tends to overstate reflex moment and elevon effectiveness at low Reynolds numbers. A tail hides errors like these because its arm makes section-moment errors small. On a tailless wing they decide the answer. The spike compares the candidate routes (AVL for pitching moment and elevon effectiveness, the lifting line with a per-section viscous elevon correction, or a calibrated lifting line). It names the route W3, W4 and the recommended CG use, with its band, and records which route FW-4's CFD is expected to confirm. The CFD decides which is right.
3. **CFD import.** Make a STEP of the fixture by lofting the same sections with WingBuilder's OCCT fallback (`phase0_evidence.py`). Import it into the CFD workbench. Map the aircraft frame (the workbench uses +Z toward the nose, +Y up and X spanwise; the WingBuilder adapter maps legacy coordinates to AeroSandbox as `(-Z, -X, +Y) / 1000`). Check that the body roles need no nosecone or propeller and that pitching moment about a named point reads back. Prepare a mesh; do not solve.
4. **Bundle contract.** Freeze the additions to the candidate bundle that FW-1 writes and FW-2 reads, so the two can be built in parallel: `tail_type: none`, elevon IDs, hinges and travel, fin and cap identification, the centre section, envelope and clearance results, and the spar keys for a tailless aircraft (no `tail_spar`). Write it as a schema with one example in `docs/FW_SPIKE.md`.

**Gate:** the designer reads `FW_SPIKE.md` and approves the FW-1 and FW-2 changes, including the pitch-trim authority from item 2, or changes the plan.

## 5. FW-1: WingBuilder (in the WingBuilder repository)

The WingBuilder work is in its own plan: [PLAN-FLYING-WING.md](https://github.com/M0ooBot/Wing-Builder/blob/main/docs/PLAN-FLYING-WING.md) in the WingBuilder repository (private), split out on 2026-12-07. That plan holds the FW-0 item 1 spike, FW-1's items and acceptance, WingBuilder's working rules, and the state of WingBuilder on 2026-12-07. This file stays the master: the aircraft, its requirements, the bundle schema (FW-0 item 4), the Optimizer work, and everything from FW-3 on.

FW-1 delivers, in brief:
- candidate creation from parameters, with a profile per station and a centre section;
- elevons with identity, hinge and travel;
- tip fins from the winglet law, with cant free;
- the spar check on candidate geometry (W8);
- the envelope and clearance check (W9);
- the print pieces;
- the revision bundle in the FW-0 schema.

It does not split the outer panels into print segments.

## 6. FW-2: the Optimizer (in this repository)

The MVP evaluator assumes the SAE aircraft throughout, so FW-2 is mostly generalisation. Each item keeps the SAE path working.

1. **Requirements by check, not by ID.** `mvp_evaluate.evaluate` accepts only the SAE intent with R1 to R11 and P1 exactly once (`mvp_evaluate.py`, around line 286). Give each requirement in `intent.yaml` a `check` naming a library criterion (for example `static_margin_window`, `pitch_trim_throw`, `control_mixing_travel`, `helix_angle`, `spar` or `stall_speed`), with the numbers it reads. Evaluation dispatches by check. The SAE intent is rewritten to the new form and must give identical verdicts, as a regression test. This is the larger route, chosen over a separate tailless evaluator because both aircraft then share one evaluation and later configurations add checks rather than evaluators (repository rule: prefer long-term maintainability over development cost).
2. **Configuration-dependent inputs.** Today the inputs require:
   - exactly the Parts, Landing gear and Mass cases sheets (`mvp_inputs.py`, around lines 442–444);
   - payload, pod, landing gear, left and right motors, props and ESCs among the parts (around line 390);
   - the mass cases `empty` and `loaded` (`CASE_IDS`, line 15).

   Make the required sheets, parts and mass cases follow the intent's configuration. A tailless, hand-launched aircraft has no Landing gear sheet, no payload or pod, one motor, and mass cases defined by pack station. P1 needs no payload search.
3. **One or more motors.** `mvp_power.TwinPower` models two identical tractor motors, and `installation_check` and the matched-motor check in `mvp_evaluate.py` (around lines 242 and 368–374) assume a left and right motor. Generalise to N installed motors, each with its own axis and thrust point, so a single centreline pusher is one case.
4. **Departure by configuration.** `flight_policy` (around lines 134–169) requires ground-roll, liftoff, gear-stability and density-altitude fields. Hand launch skips ground roll and gear and runs the W10 screen instead.
5. **Optional tail.** `read_candidate` always builds a tail from `tail_key` (`mvp_candidate.py`, around lines 110–111) and `spar_verdict` requires a `tail_spar` (around line 183). Make the tail optional, following the FW-0 bundle schema.
6. **Tailless configuration.** `mvp_candidate.read_candidate` accepts `tail_type: none` with elevons. Trim uses symmetric elevon as the pitch control and roll uses antisymmetric elevon, both in the lifting line and in AVL. Elevon mixing (W4) reuses the combined-travel logic built for R10.
7. **New checks:** `lateral_directional` (W6, AVL Cn_β and Cl_β), `stall_location` (W7's station and elevon-section limits, from the same lifting-line load used for stall speed), `envelope_fit` (W9 and the disc clearance, read from the WingBuilder bundle), `hand_launch_screen` (W10, always reported as open), `throttle_trim_change` (part of W3), `print_fit` (W1) and `lateral_modes` (W12). `lateral_modes` builds the linear lateral-directional model from AVL's stability derivatives and the workbook's mass and inertias, or runs AVL's own mode analysis with a mass file. It reports the Dutch roll frequency and damping ratio, the spiral and roll time constants, and Cl_β / Cn_β. `print_fit` reads the outer panel's sections and walks out from the root. For each segment, standing on its root face with the span vertical, it finds the largest height (at most 256 mm) whose footprint fits the 256 × 256 mm plate at the best rotation about the vertical axis, since the segment may be turned on the plate. The footprint is the union of the section outlines across the segment's height, so it grows with sweep, and outer segments can be taller where the chord is shorter. It reports each segment's height and footprint, and the count per half. Two report-only outputs for CHARTER I24, with no pass or fail. The first is the span-loading exponent p, fitted to Γ ∝ (1 − η²)^p over the main wing at the cruise trim (0.5 elliptical, 1.5 bell). The second is AVL's Cn_δa for antisymmetric elevon. The yaw is proverse when Cn_δa has the same sign as Cl_δa. I24 says the Optimizer is not changed for it. Reporting these two numbers is the coordinator's reading of its "to track" clause, since the design record needs them, and adds no check, target or twist law.
8. **Pusher installation.** The motor's thrust axis and point come from the workbook as before. Check that a thrust point behind the trailing edge and above or below the CG gives the expected pitching moment.
9. **Recommended CG.** Report a connected installed CG range along the root chord in which W2, W3 and W5 all pass across the prescribed cases. Give it in millimetres from the root leading edge, which is the number the designer marks on the wing for balancing. Recheck both reported limits and the balance station. Report the window's width, and report the expected cruise trim deflection at the balance station. Report when the installed range yields no passing stations.
10. **Design folder** `designs/flying-wing-1/`: `intent.yaml` from section 2, `workbook.xlsx` with Parts and Mass cases sheets (no landing-gear sheet; record belly landing in the intent), `AGENTS.md` with the delegation, `DESIGN_RECORD.md` and `runs/`. The mass model uses LW-PLA surface mass with a range from the designer's Plane-Slicer prints where they exist (Plane-Slicer UTAT exports), labelled as an estimate otherwise. Since spec 1 (2026-12-11) every printed part is regular PLA: the outer panels use the provisional `fw1-regular-pla-outer-panel-v1` slice estimate and the other surfaces provisional regular-PLA rates (DESIGN_RECORD spec 1). The mass model also gives the inertias W12 needs: the pack, equipment and motor as point masses at their stations, and the printed skins and spar by area and length.
11. **Catalog:** propose the folding pusher propeller entries (and a 3S pack if the agent finds 4S too heavy). FW-3 may choose folding propellers only. The designer approves catalog entries before FW-3.

**Acceptance (each with a test):**
- The SAE intent in check form reproduces its previous verdicts.
- Moving the CG aft lowers the static margin, and a CG behind the neutral point fails W2. The lifting line's margin crosses zero within 0.5 % of the mean chord of the neutral point from its own Cm against angle of attack. For a finned configuration, comparison agreement, disagreement and numerical failure give the same W2–W5 verdicts and CG interval with the same AVL evidence.
- A tailless wing with a cambered, non-reflexed section and no washout fails W3, because trim needs more than one third of the elevon's throw. The result names the case and the deflection.
- The same wing with its fins removed fails W6, naming Cn_β.
- An untwisted wing with taper 0.3 fails W7 with a tip station named, and adding washout moves the first station inboard.
- With a worst nominal trim of −5° and symmetric ±20° stops, W4 derives 13° and passes at the adverse elevon's −20° band edge. Verify opposite-sign trim, signed unequal stops and a pitch-only overrun. A missing required trim case leaves W4 open.
- An oversized centre section with fitting panels and fins and span in range passes W1 while reporting the centre extents.
- An untapered 25° swept panel with a 300 mm chord fits no segment lined up with the plate edges, but a turned segment of roughly 70 to 90 mm, depending on its thickness. With a 200 mm chord a full 256 mm segment fits turned, against about 120 mm lined up. A tapered panel gives taller segments outboard.
  - At 300 mm chord, a rectangular envelope 24 mm thick across the full chord fits about 81.6 mm turned. A NACA 0012 outline (12% maximum thickness) fits about 127.5 mm turned. At 200 mm chord, NACA 0012 fits 256 mm turned and about 120 mm lined up.
- `lateral_modes` agrees with AVL's own mode analysis on the probe fixture within 5 % in Dutch roll frequency and damping ratio. Given a stated mass and inertias, the fixture with its fins pointing down reports a shorter spiral time to double than with its fins up, and inboard-cambered fins a longer one.
- The recommended CG range lies inside the connected installed range where all three governing checks pass. Its ends are set by a named check or physical limit.
- A tailless bundle in the FW-0 schema evaluates end to end with a one-motor workbook that has no Landing gear sheet.
- Raising the pusher's thrust point by a known distance changes the trim pitching moment by thrust times distance, within 2 %.
- An untwisted elliptical planform reports a span-loading exponent p of 0.5 ± 0.05.

## 7. FW-3: the trial

A fresh agent, not one of the builders, runs the design question through the WingBuilder and Optimizer MCP servers:

1. Writes `intent.yaml` and the P1 formula with its worked example for the designer to confirm.
2. Chooses the airfoils (root and tip, reflexed or with enough washout) with sources and the condition that would reopen them.
3. Writes a hand estimate of area, mass, stall speed and power before the first run.
4. Proposes candidates, writing each one's expected result before evaluating, within the delegation and budget. The motor is fixed to the T-Motor MN2806 EVO KV650 (designer, 2026-12-12). The workbook starts with the 10×6, 20A Mini and Tattu 1300. The agent compares the six approved folding propellers for each serious candidate and recommends one, as the design folder's `AGENTS.md` sets out. Another ESC or pack needs the designer's approval first. Use `fw_export_candidate` with `mode: light` in the search. Evaluate the workbook and catalog bound to the light bundle. Use the sampled print fit, spar screen, calculated flight evidence and mass estimates to shortlist candidates. W8 CAD spar fit, W9 clearances, skin fidelity and capped-fin manufacturing fit remain open pending full CAD export.
5. Use `fw_export_candidate` with `mode: full` only for shortlisted finalists. Save each full bundle in a separate revision folder so the light result can be replayed. Keep the definition, sampling, workbook and catalog fixed. Evaluate the full revision with the searched light revision as `light_revision`. The evaluation first verifies identical definition, sections, controls and Converter file bytes, centre station, open-fin joint and elevon geometry and travel, and the source, workbook and catalog bindings. Use these same comparisons against the frozen pre-optimization full export when verifying the exporter on its reference inputs. Re-evaluate each full bundle and use its current CAD evidence for the finalist report.
6. Reports the best candidates with their verdicts, what limited each, the recommended CG and trim deflection, which inputs matter most, and what it would try next. Record the chosen candidate's span-loading exponent p and the sign of Cn_δa (CHARTER I24). Revisit I24 if it lands near a bell or if the fins limit the design.

The designer picks the candidate to build.

## 8. FW-4: CFD spot check (CFD repository)

CHARTER I22 requires a CFD spot check before the lifting surfaces are accepted. The question: **does the chosen candidate's pitching moment, and the place where it first stalls, agree with the Optimizer?**

- **Geometry:** the full-span closed STEP from the revision bundle, with elevons neutral and no propeller (a blades-removed, power-off airframe). Full span, not a half model.
- **Cases:** three solves on the design day, all with elevons neutral.
  - Two angles 2.5° either side of the cruise angle, in the linear range. Their Cm slope gives the neutral point.
  - The angle at which the Optimizer predicts the first section reaches 90 % of its maximum lift. Report the wall-shear map and where reversed flow first appears.

  Report lift, drag and pitching moment about the recommended CG at each angle. The Optimizer's lifting line is run at the same angles with the same zero deflection, so the comparison is like for like. If the designer allows, add one refined mesh on a cruise-range case to show numerical sensitivity, and one case at the cruise angle with the predicted trim deflection on both elevons. The Cm comparison is the referee for the pitch-trim authority chosen in FW-0 item 2, so it matters more on this aircraft than on a tailed one.
- **Mesh:** workbench defaults.
- **Comparison,** recorded in the CFD study and in `DESIGN_RECORD.md` (Optimizer):
  - CL and Cm at matched angles against the Optimizer's lifting line;
  - the neutral point against the Optimizer's, against the ±3 % MAC margin band;
  - the first separated region against W7's first station, within ±10 % of the semispan. Note the workbench's stated limits on transition and separation (CFD `DESIGN.md`) beside this comparison, since stall onset is where they matter most.

  When a difference exceeds its band, the agent reports what it changes: the recommended CG, the trim deflection, or the W7 verdict. The designer decides whether to adopt the CFD value. CFD corrections do not edit the Optimizer automatically.
- Solves are launched by the designer or with their approval. A run at about 3 million cells took hours on this laptop (RC v1).

## 9. FW-5: CAD, slicing and printing (designer, with agent support)

1. **CAD.** Import the bundle's piece solids into SolidWorks as solid bodies. The Converter tip path is not used for this aircraft. The designer details:
   - the outer panels cut into segments no taller than the height `print_fit` reports;
   - inside the centre section: the battery bay and hatch, the motor mount and the tube sockets;
   - the servo pockets, the elevon hinges and the fin attachments;
   - the tube bores at the bundle's spar axis;
   - a launch grip whose distance from the propeller disc keeps the thrower's hand clear. Agents supply the dimensions and positions from the revision bundle and the workbook. They make no SolidWorks calls.
2. **Pieces.** Each outer-panel segment, with its modelled bores and pockets, exports as `segment.step` and goes to Plane-Slicer with the bundle's station files covering that segment ([SPEC-v0](https://github.com/M0ooBot/Plane-Slicer/blob/main/docs/SPEC-v0.md)). The centre section, fins and elevons print in regular PLA through Bambu Studio.
3. **Weigh and re-check.** Enter measured masses in the workbook beside the estimates, re-evaluate the built revision, and get the recommended CG and trim deflection for the as-built aircraft.

## 10. FW-6: flight

1. Balance at the recommended CG, within ±2 mm, and set the elevon throws and the expected reflex trim from FW-5 step 3.
2. Do glide tests over soft ground, then a hand launch at full throttle into the wind. Arm the motor only at the launch point, and hold the aircraft by the launch grip with the hand clear of the propeller disc.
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
| FW-0 spike and bundle schema | builder + reviewer | designer approves FW-1 and FW-2 scope |
| FW-1 WingBuilder and FW-2 Optimizer | builders, may run in parallel | each reviewed; acceptance in the [WingBuilder plan](https://github.com/M0ooBot/Wing-Builder/blob/main/docs/PLAN-FLYING-WING.md) §5 and §6 above |
| Catalog approval (T-Motor MN2806 EVO KV650 and the power set chosen around it) | designer | done 2026-12-12 |
| FW-3 trial | fresh agent | designer picks a candidate |
| FW-4 CFD | agent + designer launches | designer accepts the surfaces (or adopts a CFD correction) |
| FW-5 CAD, print, weigh | designer, agent support | as-built re-check passes |
| FW-6 flight | designer | — |

## 12. Open items for the designer

- W12's limits (Dutch roll damping ratio 0.08, spiral time to double 20 s) are full-size floors, set by the coordinator.
- Later WingBuilder fin capabilities, none needed for the first aircraft: a verified cambered fin section (inboard camber adds yaw damping), fins that extend above and below the wing, and downward fins.
- The values marked † in section 2 (margin window, elevon travel, stall limit and its location, the hand-launch screen, the clearances, endurance) were set by the coordinator.
- The design day: winter 0 °C, with spring 20 °C also checked. Change it if the first flight will be elsewhere.
- The FW-4 CFD comparison measures pitch trim authority directly on the selected design. The current tip-fin evaluation authority and lifting-line diagnostic are recorded in the solver spike.
- Settled 2026-12-12: catalog approval of the T-Motor MN2806 EVO KV650, the six folding propellers, the Skywalker 20A V2 Mini, the Tattu 1300 mAh pack, the M0184 receiver and the SG90 servos. Open: the propeller, ESC and pack have no STEP, so W9 stays open. The catalog holds 4S packs only.
- Settled 2026-12-11 (spec 1): every printed part is regular PLA. Open: Plane-Slicer's regular-PLA retune (solid flow 1, no hole or contour compensation, PLA temperatures, a wider lattice pitch) and weighed prints to replace the provisional regular-PLA rates.
- Spec 2, the larger aircraft around the designer's D3548 900KV, 4S 4000 mAh pack and 10 mm tubes, is deferred. Its open questions: the pack and motor makes or weighed masses, and the span cap.
- The flight controller or stabiliser, if any.
