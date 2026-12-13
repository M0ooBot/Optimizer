# Flying wing design record

## FW-2 baseline

The workbook records an initial installation for the one-motor design. Positions are metres in the aircraft geometry frame, with **x aft, y right, z up** and the origin at the root leading edge. The positions use the illustrative 360 mm root-chord envelope as a starting point. FW-3 can move the equipment and changes the pusher point when the centre-section chord or motor package changes. WingBuilder evidence must come from the same candidate, workbook and catalog.

The pack moves from 105 to 150 mm aft of the root leading edge. Both cases include all components. The FW-2 power set was the Cobra 2808/30, Skywalker 20A V2 Mini and Tattu FunFly 1300 mAh 4S. Since 2026-12-12 the baseline motor is the [T-Motor MN2806 EVO KV650](#motor-t-motor-mn2806-evo-kv650-2026-12-12) with the CAMcarbon 10×6 folding propeller, the Skywalker 20A V2 Mini again and the same pack. Earlier that day the baseline was the [KDE2315XF-965](#motor-kde2315xf-965-2026-12-12) with the [Skywalker 30A V2 Mini](#esc-skywalker-30a-v2-mini-2026-12-12). The FW-2 aero-naut CAMcarbon 8×4 folding-blade proposal uses the maker's nominal size for a 42 mm yoke and uses the APC 8×4E stand-in for aerodynamic coefficients. Its installed mass includes an estimated yoke, shaft adapter and fasteners. The hub assembly and fold clearances need confirmation. The designer approved the current parts on 2026-12-12 ([approvals](#part-approvals-2026-12-12)).

Until spec 1 (2026-12-11) the workbook's `outer_panel` row used `utat-lwpla-outer-panel-v1`, with low, expected and high rates of 0.72, 0.85 and 1.02 kg/m². The rate uses four UTAT UT27 Plane Slicer filament estimates and their matching projected STEP areas. As-weighed calibration remains open. [Preset evidence and usage](../../docs/UTAT_LWPLA_OUTER_PANEL.md) Since spec 1 the row uses `fw1-regular-pla-outer-panel-v1` (see [Spec 1](#spec-1-regular-pla-throughout-span-cap-13-m-2026-12-11)).

The centre section, fins and elevons use distinct regular-PLA engineering estimates. Every printed rate is stated per square metre of planform area measured in the panel's own plane, including canted fins. The fins' effective rate includes the caps, with mass distributed over the sampled open fin. Candidate spar stock and installed length supersede the provisional linear rate when the candidate supplies them. The mass model uses verified spar axes for distributed inertia. A catalog part with STEP geometry carries its mass at the centre of its envelope, turned and placed with its workbook row. Other parts carry theirs at their workbook stations.

The starting avionics allowance is 1–4 W, expected 2 W. The endurance calculation applies a provisional 80% study reserve multiplier to catalog usable energy. P1 uses first-section stall speed. The designer confirms the formula and worked example before candidate ranking. Carry the model and cold-pack limitations beside run verdicts.

## FW-3 pitch, roll and balance evidence

For the fixed-tip-fin design, full-geometry AVL governs W2, W3, the pitch input to W4, W5 and the recommended CG. Apply the ±3 percentage-point MAC band to W2 and the ±2° pitch band to trim and travel. Earlier FW-2 runs could leave pitch and CG open because the independent lifting-line result was unavailable or disagreed. FW-3 runs kept the 8- and 16-strip comparison as diagnostic evidence in every run until 2026-12-12, when the designer made it [optional](#lifting-line-pitch-cross-check-optional-2026-12-12). W4 derives one command across the prescribed cases and W5 tests both launch roll directions under that command, including throughout the CG search. W10 stays open for the designer's case-by-case launch decision. [Solver record](../../docs/FW_SOLVER_SPIKE.md)

## Lifting-line pitch cross-check: optional (2026-12-12)

Designer ruling: the lifting-line cross-check of the AVL pitch trims becomes optional. The solver grid, strip counts, tolerances and everything else that changes a verdict stay as they are.

`evaluate_candidate` takes `pitch_cross_check`: `auto` (the default), `on` or `off`. Having `auto` skip light exports and run for full ones is part of the ruling's implementation, so search runs go without it and finalists get it. On candidate A (`fw3l1-a-light`), the cross-check took about 70% of the solver time. W2, W3, W4, W5 and the recommended CG read full-geometry AVL on this design, and no check reads the comparison. A wing without tip fins has no AVL pitch authority, so its lifting line is required evidence and always runs. Every result records the requested and effective setting, and a skipped comparison reads `not run` with its reason. [Usage](../../docs/MVP_USAGE.md#lifting-line-pitch-cross-check) · [Timing](../../docs/FW_RUNTIME_PROFILE.md#real-candidate-a-and-the-optional-cross-check)

## FW-3 bought-part geometry

The small regular-PLA first flyer needs a purchased motor with detailed CAD for the exact model and variant that the designer can obtain. The designer chose the T-Motor MN2806 EVO KV650 (2026-12-12), whose maker provides the imported and measured motor STEP. It replaced the KDE Direct KDE2315XF-965 chosen earlier that day, which also has one. The propeller adapter and folding hub still need a fit check on the selected installation, and the motor's electrical and thermal match remains open. The designer chose the ModalAI M0184 Rev A receiver (2026-12-12). It has a verified maker STEP and four PWM outputs and requires a compatible 900 MHz ExpressLRS transmitter. RadioMaster ER4 `HP0157.RX-ER4` remains a 2.4 GHz alternative with exact STEP evidence still open. The larger 10 mm tube build keeps its separate D3548 900 KV and 4S 4000 mAh plan. The workbook's receiver and motor rows now name the catalog parts `modalai-m0184` and `tmotor-mn2806-evo-650`. Its printed-part rates follow [Spec 1](#spec-1-regular-pla-throughout-span-cap-13-m-2026-12-11). The workbook otherwise still represents the FW-2 installation while the new parts and WingBuilder exports are pending. [CAD sources and approvals](../../docs/FW_CATALOG_GEOMETRY.md)

## Part approvals (2026-12-12)

The designer approved eleven catalog parts for FW-1, for study and purchase:

| Part | Catalog entries | STEP |
|---|---|---|
| Motor | `tmotor-mn2806-evo-650` | Maker file, not committed |
| Folding propellers | `aero-naut-camcarbon-8x4-folding`, `-z-9x5-folding`, `-9x6-folding`, `-z-10x6-folding`, `-10x8-folding`, `-11x6-folding` | None located |
| ESC | `skywalker-20-mini` | None located |
| Pack | `tattu-funfly-1300` | None located |
| Receiver | `modalai-m0184` | Maker file, not committed |
| Servos | `sg90` | Committed |

Every other catalog entry stays proposed. The designer also ruled that CAD is required for motors and matters less for the other parts, so an approved part other than a motor may lack a STEP if its entry says so. W9 did not change. It needs STEP-derived geometry for every installed part, so it stays open for the propeller, ESC and pack. The open items are in each entry's `approval_gaps`. They include the yoke and M6 stud fit, the 900 MHz transmitter, the 3.3 V servo signal and the estimated masses. [Catalog rules](../../docs/FW_CATALOG_GEOMETRY.md#validate-before-approval-and-export)

Approving the parts changed the catalog digest, and the workbook's source text changed with it. The evaluator now refuses older light exports outright, for every check, until they are exported again. Older full exports still load, but their W8 and W9 evidence is stale and leaves both open.

## Motor: T-Motor MN2806 EVO KV650 (2026-12-12)

Designer ruling, replacing the KDE2315XF-965 below: the T-Motor Antigravity MN2806 EVO KV650 (`tmotor-mn2806-evo-650`) is the only FW-1 motor, and 160 W is its hard limit. The power set is the aero-naut CAMcarbon 10×6 folding propeller, the Hobbywing Skywalker 20A V2 Mini and the unchanged Tattu 1300 mAh 4S pack. The motor is locked through the intent's `allowed_motors`. The 10×6 is the starting propeller. FW-3 chooses among the six approved folding propellers on the evidence, and the designer makes the final pick before buying. The KDE and Cobra entries stay in the catalog for other designs. [Approvals](#part-approvals-2026-12-12)

**Electrical model.** The maker lists 201 mΩ, but the maker's own bench needs about 0.35 Ω between the ESC input and the shaft, ESC loss included. The catalog uses 0.30 / 0.35 / 0.40 Ω and does not apply the flight ESC's efficiency on top. The 16 A and 160 W limits are the maker's 180 s ratings. The maker publishes no 10 in test. [Bench fit](../../docs/MVP_POWER_CALIBRATION.md#t-motor-mn2806-evo-kv650-effective-resistance)

**Station.** The mounting face stays at the provisional x 0.355 m, z 0.016 m. The maker's STEP has its origin inside the motor, 13.7 mm from the mounting face, so the row's station is x 0.3687 m. `rotation_z` 180° turns the output shaft aft. The body spans x 0.3529 to 0.3789 m, including the 2.1 mm stub ahead of the mounting face, and its mass acts at x 0.3659 m. The propeller station keeps the provisional thrust point, x 0.401 m. The supplied mount and the 42 mm yoke put the disc an estimated 30 mm aft of the mounting face, near x 0.385 m, so the motor or the propeller must move by about 16 mm once the stack is confirmed.

**Mounting gaps.** The supplied 20 mm mount has an M6 stud, and the yoke's 8 mm bore needs a 6-to-8 mm sleeve. Whether the stud is long enough for the yoke is unconfirmed. The 50 mm enamelled leads need extensions, and the open motor's vents behind the mount must stay clear.

**Mount and sleeve mass.** The motor entry carries an estimated 8 g (5 to 12 g) for the supplied mount with its nut and screws and the sleeve, on top of the motor's 45 g. The maker lists no mass for them. As aluminium, the 20 mm base and the M6 stud and nut come to about 3 g each, the steel M3 screws to 1 to 2 g and the sleeve to about 0.5 g. The propeller entries do not include these parts. They still allow for a 5 mm shaft adapter this motor does not use, so the total errs slightly heavy. Weigh the assembled stack.

**ESC fit.** The 20A Mini's 34 × 15 × 10 mm box at the unchanged x 0.205 m spans x 0.188 to 0.222 m. It clears the pack at its aft limit (x 0.1865 m) and the receiver board (x 0.2235 m) by 1.5 mm each, so the 30A Mini's 3.5 mm overlaps are gone. No wires, plugs or mounts are included in those gaps.

**Candidate A with the merged workbook** (archived `fw1-003` geometry, 2 W avionics, 14.8 V open circuit unless stated):

| Quantity | Value |
|---|---|
| Mass, low / expected / high | 0.657 / 0.821 / 1.025 kg (26 g lighter than the KDE set at the expected estimate) |
| CG at the workbook stations | x 193 mm with the pack forward, 201 mm aft. A trims near 108 mm. |
| First-section stall, 20 °C | 7.94 m/s (6.89 to 9.32 over the W7 range), 0.06 m/s inside the 8.0 m/s limit |
| First-section stall, 0 °C | 7.65 m/s |
| Launch speed, 20 / 0 °C | 9.53 / 9.18 m/s |

| Power, 10×6 | 20 °C | 0 °C |
|---|---|---|
| Static thrust and T/W | 8.71 N, 1.08, measured | 9.15 N, 1.14, held |
| Static thrust and T/W, fresh pack (16.8 V) held to 160 W | 10.1 N, 1.26, held | 10.4 N, 1.29, held |
| Thrust at 9 m/s | 6.83 N, extrapolated | 7.18 N, held |
| Thrust at 9 m/s, fresh pack held to 160 W | 7.87 N, held | 8.01 N, held |
| Full-throttle motor current, static / 9 m/s | 8.8 / 9.2 A | 9.1 / 9.6 A |
| Same, fresh pack held to 160 W | 10.1 / 10.3 A | 10.3 / 10.5 A |
| Climb at launch speed, CG at 108 mm | at least 2.47 m/s at 15°, 4.0 N to spare | at least 2.38 m/s at 15°, 4.5 N to spare |
| Cruise power at 12 m/s, avionics included, CG at 108 mm | 17.7 W, measured | 17.4 W, measured |
| Cruise power at 12 m/s, workbook CG | 25 to 27 W, measured | 24 to 25 W, measured |

The labels describe the propeller table only. Measured points lie inside the UIUC runs, extrapolated points follow the table's fit past the wind-tunnel runs, and held points keep the coefficients at the table's top. The measured blade is the predecessor of the CAMcarbon Z blade. The 0.30 to 0.40 Ω range moves static thrust by about ±5 %.

- **160 W needs a throttle limit.** On a nominal pack full throttle takes 127 to 139 W. On a fresh pack it would take 176 W static at 20 °C and 192 W at 9 m/s at 0 °C. Holding 160 W means about 96 % throttle static at 20 °C and 93 % at 9 m/s at 0 °C. Nothing on the aircraft enforces it.
- **Climb stays open at the workbook stations.** There the 15° trim needs +25° of elevon at full throttle and about +27° for the steady climb, past the 20° stop. With the CG at 108 mm they need −7° to −8° and −5°.
- **W7 still fails on stall location.** The first section stalls at 84 % semispan against the 60 % limit, so the speed margin alone does not pass it. W2 to W6 and W12 fail too at these stations.
- **Cruise power is optimistic.** The drag model leaves out the fins, the centre installation and the hinge gaps.
- **Other propellers at 20 °C, static T/W.** 8×4 0.57, 9×5 0.81, 9×6 0.78, 10×8 0.99 and 11×6 1.25. The 10×8 and 11×6 reach 160 W before full throttle even on a nominal pack. The 10×6 does so on a fresh pack, so reaching 160 W does not by itself rule a propeller out. The 8×4 figure rests on an APC stand-in table. These figures are for candidate A only, so FW-3 compares all six again for each serious candidate.

## Motor: KDE2315XF-965 (2026-12-12)

Superseded the same day by the [T-Motor MN2806 EVO KV650](#motor-t-motor-mn2806-evo-kv650-2026-12-12). Kept as history.

Designer ruling: the KDE Direct KDE2315XF-965 is the only FW-1 motor. It is the lightest candidate (64 g bare, 75 g with wires and connectors) and the only one with a verified maker STEP. The Cobra motors have none. FW-3 chooses the folding propeller, ESC and pack around it. The intent's `allowed_motors` makes the evaluator refuse any other motor, and the Cobra entries stay in the catalog for other designs.

The motor row now uses `catalog_id` kde2315xf-965 with no workbook envelope, like the receiver and servo rows. The Cobra's 28.1 × 35 × 35 mm placeholder box is gone. The approval stays proposed. The station keeps its provisional values, x 0.355 m, y 0, z 0.016 m, and now locates the STEP frame origin: on the shaft axis at the mounting face. `rotation_y` 90° turns the frame's +z output shaft aft onto +x, so the shaft line runs through the unchanged thrust point (0.401, 0, 0.016) m as WingBuilder requires. The body's envelope then spans x 0.3515 to 0.3868 m and the shaft tip sits at x 0.3866 m, 14.4 mm ahead of the thrust point. The adapter and folding hub set the real gap. Move the motor aft or the propeller forward once they are chosen. The mass model puts the motor's mass at the centre of its STEP envelope, x 0.3691 m, 14.1 mm aft of the station.

## ESC: Skywalker 30A V2 Mini (2026-12-12)

Superseded the same day by the Skywalker 20A V2 Mini, which covers the [MN2806 EVO](#motor-t-motor-mn2806-evo-kv650-2026-12-12)'s 16 A. Kept as history.

Designer-approved baseline: the ESC row now names `skywalker-30-mini` in place of `skywalker-20-mini`. Its 30 A continuous rating covers the KDE's 26 A, which the 20 A part would limit at full throttle. It weighs 23 g instead of 15 g. The catalog entry's approval stays proposed like the rest of the power set.

The workbook envelope grows from 34 × 15 × 10 to the maker's 44 × 18 × 10 mm at the unchanged provisional station, x 0.205 m. The ESC then spans x 0.183 to 0.227 m. It overlaps the pack at its aft limit (pack end x 0.1865 m) and the receiver board (front edge x 0.2235 m) by 3.5 mm each. W9 measures each part against the skin, not against the other parts, so it does not report the overlap. FW-3 must move or turn the parts before the next export.

## Propeller tables above their measured range (2026-12-12)

The UIUC folding tables stop near 7,500 rpm, and the evaluator refused W10's static, launch and climb points above them for most folding propellers. Designer option (a): above a table's overall RPM or Reynolds range, the intent's `propeller_table_above_range: hold_top_re` holds Ct and Cp at the table's top Reynolds number. The J range stays strict, points inside the table keep their values, and other designs keep the refusal.

The 7,500 rpm comes from the static runs. The wind-tunnel runs stop at 6,015 to 6,044 rpm, so forward-flight points above that are past the measurements even inside the table. Each point is labelled against the runs for its condition: `measured`, `extrapolated` (inside the table, past those runs) or `held`, with its distance past them. The run names every check that read an extrapolated or held point. The first version measured every distance from the static runs, which understated it in forward flight. The held values did not change. Holding at the wind-tunnel runs' top instead would lower Ct by 1.9 to 5.4 % at the KDE's 9 m/s full-throttle points. Ct and Cp depend only on advance ratio and Reynolds number, so since the review those two decide the label, not rpm.

Near the top of these tables Ct still rises with Reynolds number at most advance ratios, so holding it tends to understate thrust. Cp shows no consistent trend. The held values remain uncalibrated beyond the measurement. [Catalog evidence](../../docs/FW_CATALOG_GEOMETRY.md)

## Receiver: ModalAI M0184 (2026-12-12)

The receiver row uses `mass_model` catalog, `catalog_id` modalai-m0184 and no workbook envelope, like the servo rows. The fixed 4, 8 and 12 g package estimate is gone. The catalog mass is 4.6, 6.1 and 7.6 g: the maker's 2.63 g board without antennas, plus allowances for the two IPEX MHF antennas and the PWM harness pending weighing. The designer approved it on 2026-12-12.

The station locates the STEP frame origin at a corner of the board, with no rotation. WingBuilder places the 33 × 23 × 3.69 mm envelope from there, so the board's centre sits 16.5 mm aft of, 11.5 mm to the right of and 0.4 mm above the station. The provisional station moved from (0.24, 0, 0) m by (−16.5, −11.5, −0.4) mm to (0.2235, −0.0115, −0.0004) m, which centres the board where the old placeholder box sat (2026-12-12). The mass model puts the receiver's mass at the board's centre, not at the station on the board corner. The maker's 5 V, 350 mA maximum (1.75 W) sits inside the 1–4 W avionics allowance, which also covers both servos, so the allowance is unchanged. [Maker specification](https://docs.modalai.com/M0184/)

## Elevon servos: SG90, mounted flat (2026-12-10)

The placeholder servo boxes are replaced by the designer's SG90. The catalog entry `sg90` stores its simplified geometry as plain numbers in the servo's own frame: case, mounting tabs, gear tower, output shaft and the overall envelope (11.8 × 29.92 × 32 mm). `tools/derive_servo_geometry.py` measured them once from the designer's STEP, which is kept as the source reference at `data/catalog/sources/sg90/SG90.STEP` with its sha256; no check reads the STEP. The frame's origin is the case centre, +y runs out along the output shaft, x across the 11.8 mm width and z along the tabs, with the shaft toward +z. Mass is the listed 9 g nominal, ±5 % pending weighing. Designer ruling (2026-12-10): the servo mass stays at the catalog's 9 g (±5 %), with no allowance for the linkage, horn or lead.

Both servo rows now use `mass_model` catalog, `catalog_id` sg90 and no workbook envelope. The station locates the servo frame's origin, and `rotation_x/y/z` turn the frame into workbook axes (extrinsic about x, then y, then z, in degrees). Designer ruling: the servos mount flat by default, and the agent may move and turn them. Flat, the 11.8 mm width is vertical, the output shaft points outboard along the span with the shaft at the case's aft end, and the horn exits through the lower skin. Right (0°, 90°, 0°); left (180°, −90°, 0°), the right servo turned half a turn about the chord, not mirrored, so both shafts sit aft. The stations are the old provisional ones, x 0.213 m, y ±0.052 m, z 0; the designer did not rule on them.

WingBuilder checks the servo envelope box at the workbook station and rotation with the 1 mm clearance. The horn and pushrod path (the horn exits the skin by design) and the cable beyond the case exit are reported as not checked. Full solid collision is not modelled.

## Centre-socket engagement: five times the spar's size (2026-12-10)

Designer ruling: the spar sticks into the centre section by at least five times its size, 5 × the diameter for a round tube and 5 × the side for a square one. WingBuilder applies it in its straight-spar check (W8) as `CENTRE_SOCKET_ENGAGEMENT_DIAMETERS` × the stock diameter and reports the required and measured engagement for each half; a design may raise the floor but not lower it. The stock id fixes the section and size (`carbon-tube-6mm`, `carbon-tube-10mm`); an unknown id, a mismatched diameter or square stock is refused, since the check measures round tubes only. The Optimizer's W8 reader leaves W8 open on evidence with no floor (stale or older WingBuilder) and fails it when the floor is under five stock diameters. The check's stock is `carbon-tube-6mm`, so the floor is 30 mm.

Each socket's outboard end sits at the candidate's root joint and the socket runs inboard from it, so a candidate with a different centre width must move the sockets. Moving them follows the existing delegation of equipment stations (a coordinator default, not a separate designer ruling); the floor always applies.

The stations below are provisional and specific to A. The tube sockets moved from the old 75 mm joint to A's 150 mm joint. Each now runs 50 mm inboard from the joint (span 100 to 150 mm; `envelope_y` 0.05 m, station y ±0.125 m) and is centred on A's free spar axis (station x 0.238 m, z 0.0045 m); width and height are unchanged (12 × 10 mm). Left at the old x 0.244 m, z 0, the box sits aft of where the tube can run: the axis is pushed 5 mm aft toward the elevon hinge cut (wall 0.26 mm) and leaves the box after 5.6 mm.
Measured on the fw1-005 export without a re-export (WingBuilder `fw-sg90-servo`, docs/studies/2026-12-10-centre-socket): W8 passes on both halves, centre-socket engagement 49.9 mm against 30 mm required, minimum wall 4.05 mm against 1 mm, tip engagement 20.0 mm. W9 socket clearance 1.50 mm against 1 mm; the sockets are 29.6 mm from the servo boxes and over 90 mm from the pack, ESC and receiver.

The WingBuilder branch must merge with or before this workbook. Older WingBuilder code reads the servo rows' empty envelope and stops with "envelope_x requires a finite numeric value", and does not apply the five-diameter floor.

## FW-3 and later evidence

Record candidate predictions and results here, followed by the selected CG window, elevon trim, main-wing span-loading exponent and the sign of yaw due to elevon roll. Enter CFD results, as-built measured masses, the flown CG and observed trim and handling when available.

## Spec 1: regular PLA throughout, span cap 1.3 m (2026-12-11)

Designer ruling: the first aircraft is a small flyer to prove the design before a larger one is committed to. Every printed part is regular PLA, the outer panels included. The designer buys a small motor, since 2026-12-12 the [T-Motor MN2806 EVO KV650](#motor-t-motor-mn2806-evo-kv650-2026-12-12), and new spars; the spar stays `carbon-tube-6mm` with the five-diameter socket floor, the pack stays the 4S 1300 mAh class, and the SG90 servos stay at 9 g. W1's projected span cap rises from 1.20 to 1.30 m. The stall limit (8 m/s on the warm day) and every other requirement are unchanged.

Evidence. Candidate A's left outer panel (fw1-005 `outer_panel_left.step`, sha256 `1f0e436a…`) was sliced through Plane-Slicer twice in two 162.75 mm segments, once with the UT27 LW-PLA job and once with the same geometry and lattice on Plane-Slicer's PLA Basic template. The G-code weights over the projected area (notch excluded, the preset's basis) are 0.82 kg/m² in LW-PLA, in line with the 0.85 preset, and 1.75–1.78 kg/m² in regular PLA (×2.15, almost all of it flow: 0.98 against LW-PLA's 0.45). The panel STEP has no spar bore; its walls add about 3 g a panel. [Slice evidence](../../docs/evidence/fw1-regular-pla-slice/README.md)

Rates (provisional, kg/m², low / expected / high):
- Outer panels 1.5 / 1.8 / 2.15. Expected is the slice at 1.24 g/cm³ (1.747) plus the bore walls (about 0.056), rounded to 1.8 (about 1.83 at the template's 1.26 g/cm³); low allows for the retune opening the lattice; high is about +20 %, as the LW-PLA preset's band.
- Centre section 1.8 / 2.5 / 3.2. A single closed 0.4 mm regular-PLA skin alone is about 0.94 kg/m² of projected area; the slice's lattice and caps added about 0.97 kg/m² on the 33–48 mm deep root segment, and the 73 mm deep centre built the same way comes to about 2.5. This is a projection from the slice's breakdown, not a slice of the centre. The old 1.2 sat barely above the skin floor.
- Fins 0.95 / 1.15 / 1.4 and elevons 0.95 / 1.1 / 1.35. The old expected values (0.85, 0.8) sat below the skin floor. These are coordinator estimates from the skin floor, not slices.

A rough sum on A's areas gives an airframe of about 450–520 g and an aircraft of about 0.80–0.87 kg, which puts the stall speed near 8 m/s at 1.2 m; the higher cap gives the search room.

Computed on 2026-12-12 from the workbook with the KDE motor, the M0184 receiver, the 30 A ESC and candidate A's geometry (the archived `fw1-003` export): 0.846 kg expected, 0.679 kg with every part at its low estimate and 1.048 kg with every part at its high one. The LW-PLA workbook with the same motor and receiver gave 0.593 kg (0.472 to 0.754). The printed parts add 246 g and the ESC 8 g.

| Candidate A, expected mass | LW-PLA, 0.593 kg | Spec 1, 0.846 kg |
|---|---|---|
| First-section stall, 20 °C | 6.75 m/s (scaled with the square root of mass) | 8.06 m/s (6.99 to 9.43 m/s over the W7 range) |
| First-section stall, 0 °C | 6.50 m/s (scaled) | 7.77 m/s |
| Launch speed, 20 °C | 8.1 m/s | 9.7 m/s |
| Static thrust-to-weight, KDE and 8×4, 20 °C / 0 °C | 1.59 / 1.69 | 1.11 / 1.18 |

With the [MN2806 EVO power set](#motor-t-motor-mn2806-evo-kv650-2026-12-12) the expected mass falls to 0.821 kg and the 20 °C stall speed to 7.94 m/s. Before the 8 g mount and sleeve allowance they were 0.813 kg and 7.91 m/s.

At the KDE set's mass A misses W7's 8.0 m/s by 0.06 m/s at the expected estimate, before its other W7 misses. The build needs more area, less mass or both. The present stations also leave A's CG near x 197 mm, against about 108 mm where A trims.

The rates need Plane-Slicer's regular-PLA retune (solid flow 1, no hole or contour compensation, PLA temperatures, a wider lattice pitch) and weighed prints; until then they carry the provisional band.

The fw1-005 evidence predates these rates and the workbook hash, so it reads stale until the next export.

## Spec 2: span cap 1.5 m, LW-PLA outside the centre (2026-12-12)

Designer ruling: W1's projected span cap rises from 1.30 to 1.50 m from now on ("it's really not much bigger than 1.3"). For now, every printed part outside the centre section is LW-PLA, except the band where the wing turns into the fin, which stays regular PLA because it needs support. The centre section stays regular PLA. The stall limit (8 m/s on the warm day) and every other requirement are unchanged. Spec 1's material rule applies only to the centre section and the transition band. The LW-PLA rate evidence is the slice above (0.82 kg/m² for candidate A's outer panel) and the `utat-lwpla-outer-panel-v1` preset; as-weighed calibration remains open. Where the transition band starts and ends is recorded with the first candidate that uses it.


## FW-3 loop 1 (2026-12-12)

First search run through both MCP servers. Candidate definitions are on the WingBuilder branch `fw3-loop-1` in `aircraft/fw1/fw3-loop-1/`. Predictions marked *estimate* come from a coarse AVL lattice, a strip stall model and a lumped mass model written for this loop. They are not evidence. Every result below comes from a saved evaluation and names the Optimizer commit it used.

**One candidate at a time (designer, 2026-12-12).** Every prepared candidate except C2 is dropped. C2 is evaluated first. The next candidate is then designed from its result, and no later candidate is prepared before the current one's result is in.

| Label | Revision | Status |
|---|---|---|
| C1 | `fw3l1-c1-light` | Withdrawn draft |
| C2 | `fw3l1-c2-light` | Evaluated. Fails W3 and W12. |
| C3 | `fw3l1-c3-printable-fins-light` | Withdrawn draft |
| C4 | `fw3l1-c4-gentle-stall-light` | Withdrawn draft |
| C5 | `fw3l1-c5-stall-light` | Withdrawn draft |
| C6 | `fw3l1-c6-compromise-light` | Withdrawn draft |
| New C3 | `fw3l1-next3-stable-light` | Evaluated. Passes W6 and W12, fails W7. Designed from C2's result, unrelated to the withdrawn C3. |
| C4 plan | `fw3l1-c4-motor-fwd-b-light2` | Superseded plan, never evaluated (regular PLA). |
| C4 at 1.30 m | `fw3l1-c4-lw-light` | Superseded by the 1.5 m redesign. Evaluation stopped, no result. |
| New C4 | `fw3l1-c4-lw15-light2` | Spec 2: 1.49 m span, LW-PLA outer wing, free tip, motor 70 mm forward in an uncut wing. Evaluated: passes W2–W6, W11, W12 and the W10 screens; fails W7 on first-stall location only. |
| C5 | `fw3l1-c5-light` | Less sweep, wing moved aft, first stall at the centre joint. Depends on the unmerged WingBuilder tolerance change (06946dc). Evaluated: W7 location passes; W7 speed 8.02 m/s and W3 launch trim are open. |

None of the withdrawn drafts has a result. Their shapes came from the estimator alone, or from A unchanged for C1. Their numbers below are estimates and must not be used as evidence or to rank C2. C2's result also showed that the estimator treated toed-out fins wrongly, so the trim, yaw and Dutch roll estimates for C3 to C6 are wrong, not just unproven. The definitions and history stay for reference.

### C1 (withdrawn draft): candidate A with study speeds

**Withdrawn draft.** Never evaluated to a result. Dropped by the designer on 2026-12-12.

**Change.** None to the geometry or the workbook. A's shipped definition has no `study` block, so its first evaluation left W4, W5, W6, W11 and W12 open with "Cruise speed is unavailable". C1 adds 12 m/s cruise and 18 m/s fast, the speeds of the earlier A runs.

| Quantity | Estimate before the run |
|---|---|
| First-section stall, 20 °C | 7.9 m/s at 80 % semispan |
| Static margin | −22 % (pack forward) to −25 % (aft) |
| Elevon to trim, power off | +28° launch, +18° to +20° cruise, +10° fast |
| Cn_β at cruise | 0.001 |
| Dutch roll damping | −0.03 |

The first C1 evaluation saved nothing. The search client's own one-hour call limit expired and closed the connection, so the server stopped the run as designed.

### C2: balance and stability first

**Change.**
- Leading-edge sweep 20° to 37°, with the centre narrowed from 150 to 120 mm per half.
- The centre nose moves 85 mm forward to x −120 mm, and the pack from x 105–150 mm to −61 to −53 mm. ESC, receiver and servos follow.
- SD7062 inboard, blending to SD7037 at the tip, in place of MH 45. One twist law from +6.3° at the centreline to −9.6° at the tip.
- Fins 120 mm high at 56° cant with 10° toe-out, in place of 60 mm at 75°.
- The propeller disc sits 30 mm aft of the mounting face, the estimated mount and yoke stack. That closes the 16 mm correction in the [motor record](#motor-t-motor-mn2806-evo-kv650-2026-12-12).
- Cruise 16 m/s, fast 20 m/s. Lower cruise lift weakens the swept wing's roll response to sideslip, which W12 needs.

**Why.** A's neutral point is 66 mm ahead of its CG. Sweep moves the neutral point aft of the heavy centre section. The forward nose lets the pack balance the motor. SD7062 gives more lift than MH 45, and the washout trims its nose-down moment while it unloads the tips. The lower fin cant is inside what the winglet law builds. The law's progressive-bend rule sets the fin's least sweep from the wing sweep divided by the cosine of the cant, so a 75° fin on this wing would need 71° of sweep.

| Quantity | Estimate before the run |
|---|---|
| Mass | 0.856 kg |
| Projected span | 1.299 m |
| First-section stall, 20 °C | 9.2 m/s at 89 % semispan, elevon midspan at 90 %. W7 fails. |
| Static margin, power off | 7.2 to 9.4 % |
| Elevon to trim, power off | −4.6° launch, +1° cruise, +2.6° fast |
| Cn_β at cruise | 0.037, below the 0.04 floor |
| Dutch roll damping | 0.08, 0.07 at the worst band edge |
| Fin print fit | Fails. The fin is about 480 mm long in its best sampled orientation. |

The C2 evaluation on `87123c26` also saved nothing. It passed two hours, and the launching shell's limit ended the client. The run below used the version that makes the lifting-line cross-check optional.

**Result** (`evaluation-5e5bb03258b44fb79c0b484ca1096e1c`, Optimizer `3582eadf` with main `42f38ba1`, light export, cross-check not run). The call took 3 min 17 s.

| Check | Verdict | Value | Limit |
|---|---|---|---|
| W1 print fit | open | Span 1.299 m, 2 segments per half. The light screen finds each fin longer than the build-volume diagonal. | 1.00 to 1.30 m, 256 mm cube |
| W2 static margin | open | 6.6 to 7.7 % | 4 to 15 %, ±3 % band |
| W3 elevon to trim | **fails** | +16.4° to +18.6° | ±6.7°, ±2° band |
| W4 mixing, W5 roll | open | Not assessed, no launch speed | ±20° travel, pb/2V 0.07 |
| W6 yaw stiffness | open | Cn_β 0.049 to 0.051, Cl_β −0.055 to −0.058 | 0.04, with the −25 % band |
| W7 stall | open | Not assessed, see below | 8.0 m/s, 60 % semispan, 90 % at the elevon |
| W8 spar, W9 envelopes | open | Need a full export. The sampled spar screen found no issue. | |
| W10 hand launch | open | Static thrust-to-weight 1.03 warm, 1.08 cold. Launch speed and climb not assessed. | 0.5, 10 m/s, 1.5 m/s |
| W11 endurance | passes | 1,351 s, lowest case | 480 s (target) |
| W12 Dutch roll | **fails** | Damping 0.072 to 0.077, 0.059 at the worst band edge | 0.08 |

The stall solver refused C2. It loads the wing at 0° and 4° angle of attack, and at 0° the tip sections sit near −6.4° and below, where their lift no longer rises with angle. Without a stall speed there is no launch speed, so W4, W5, the W10 launch screens and the CG search could not run either.

**Estimate against result**

| Quantity | Estimate | Result | Error | Corrected estimator |
|---|---|---|---|---|
| Mass | 0.856 kg | 0.861 kg | −0.005 | 0.856 |
| CG, pack forward | 180.2 mm | 179.0 mm | +1.2 | 180.2 |
| Static margin, warm cruise, pack forward | 8.1 % | 7.7 % | +0.4 | 7.3 |
| Elevon, warm cruise, pack forward | +0.8° | +16.4° | **−15.6** | +17.2° |
| Elevon, warm fast, pack aft | +2.5° | +18.1° | **−15.5** | +18.7° |
| Angle of attack, warm cruise | −1.4° | −4.4° | +3.0 | −4.6° |
| Cn_β, warm cruise | 0.037 | 0.049 | −0.011 | 0.050 |
| Dutch roll damping, warm cruise | 0.081 | 0.072 | +0.009 | 0.073 |
| Stall speed and launch trim | 9.2 m/s, −4.6° | Not assessed | | 9.2 m/s, +12.2° |

**What the estimator got wrong.** It scaled the fins' incidence to 30 %, a shortcut left from fins with no toe-out, and it measured incidence vertically instead of square to the canted section. C2's fins have 10° of toe-out on top of the wing's washout. At full incidence they push down and inward far behind the CG, and that nose-up moment is worth about 15° of elevon. A has no toe-out, so checking against A did not expose it. Both errors are fixed. The estimator now also tests the stall solver's acceptance rule, which it had not modelled.

**What C2 teaches.** The toe-out and the strong washout were added to satisfy the fin law's trailing-edge rule and to trim SD7062. Together they overshoot. The sweep and the forward pack did fix the balance.

### New C3: `fw3l1-next3-stable`

Designed from C2's result, with the same 16 m/s cruise and 20 m/s fast speeds. The checked-in workbook is this candidate's. C2's workbook is in its run's saved inputs.

**Estimator check first.** Evaluator result minus corrected estimate, for the two saved evaluations:

| Quantity | A, launch | C2, cruise and fast |
|---|---|---|
| Mass | 0 g | +5 g |
| CG | −0.5 mm | −1.2 mm |
| Static margin | +0.1 % | +0.4 % |
| Elevon to trim | −0.9° | −0.7° to −0.8° |
| Cn_β | not evaluated | −0.0012 (−2.5 %) |
| Dutch roll damping, nominal and worst edge | not evaluated | −0.001 |
| Stall speed | +0.06 m/s | not assessed |
| First-stall station | +0.3 % of semispan | not assessed |
| Lift fraction at the elevon | −2.8 points | not assessed |

Stall is checked on A alone, which has 20° of sweep and MH 45. Treat the stall prediction for a swept SD7062 wing as the least certain one.

**Change from C2.**
- **Less nose-up moment:** toe-out 10° to 5°, twist +4° to −5.7° in place of +6.3° to −9.6°. A hand estimate with no toe-out needed about 3° more up-elevon at launch, so some is kept to centre the trim.
- **Sweep 37° to 36°,** and the nose 38 mm further forward at x −158 mm. The pack moves to −98 to −90 mm with ESC and receiver behind it. The centre is 130 mm per half.
- **Larger fins, better used:** 152 mm high at the same 56° cant, with the bend finished in the first 80 % of the fin and an 88 mm tip chord. Yaw stiffness now comes from fin area, not from loading the fins with incidence.
- **Motor 10 mm further forward,** mounting face x 308 mm. The disc at x 338 mm stays about 21 mm aft of the trailing edge inside its radius, by hand measurement on the sampled sections.

**Stall solver's range.** The tips keep 1.1° of room above the solver's lower limit at its 0° sample, and the root keeps 5.0° at its 4° sample. C2 missed the lower limit by 2.6° on the same measure.

| Quantity | Estimate | Expected result, with the errors above |
|---|---|---|
| Mass | 0.891 kg | 0.89 to 0.90 kg |
| Projected span | 1.299 m | 1.299 m |
| Static margin, power off | 6.7 to 9.2 % | 7.1 to 9.4 %. W2 clears its band narrowly. |
| Elevon to trim, power off | −3.3° launch, +1.8° to +2.1° cruise, +3.4° fast | −4° to +2.7°. W3 clears its band. |
| Cn_β at cruise | 0.055 | 0.054. W6 needs 0.0533 to clear the band. |
| Dutch roll damping, nominal and worst edge | 0.103, 0.088 | 0.10, 0.087. W12 passes. |
| First-section stall, 20 °C | 9.3 m/s at 88 % semispan, elevon midspan at 94 % | 9.3 m/s, 88 %, 91 %. W7 fails on all three. |
| Launch speed, 20 °C | 11.1 m/s | 11.1 m/s, over the W10 limit of 10 m/s |
| Fin print fit | 537 mm long | Does not fit in one piece |

**Why not 8.0 m/s.** The stall speed is limited by sweep. Section lift is judged square to the swept leading edge, so each strip reaches its limit at a lower aircraft lift, and the long nose leaves the centre lightly loaded. The sweep and nose are what hold the CG ahead of the neutral point. In the hand estimates, the shapes near 8 m/s had negative static margin.

**Why the fins don't print in one piece.** On this wing the fin law sweeps the fin to about 60°. The printable fins estimated by hand, about 110 mm high, reached a Cn_β near 0.025 and a damping near 0.066, below both floors. Stability was favoured, as instructed.

**Installation, checked by hand** on the sampled sections. No two boxes overlap. The tightest gaps are 3.5 mm between pack, ESC and receiver, and the pack keeps 3.0 mm to the skin. Wires and plugs are not included. The motor sits on the upper surface at the trailing edge and needs the designer's pod. Servos stay inboard of the elevons (WingBuilder issue 14).

### C3 (withdrawn draft): fins that print in one piece

**Withdrawn draft.** Never evaluated. Designed from the estimator without any result. Dropped by the designer on 2026-12-12.

**Change.** From C2: leading-edge sweep 37° to 33°, fins cut from 120 to 100 mm at 50° cant, 4.6° less twist, MH 45 at the tip and a 12 mm longer panel per half.

**Why.** C2's fin is too long for the printer. The fin law bends a swept edge further aft as it rises, so a shorter fin on a less swept wing is the direct way to fit the 256 mm cube. The cost should show in W6 and W12.

| Quantity | Estimate before the run |
|---|---|
| Mass | 0.862 kg |
| Projected span | 1.292 m |
| First-section stall, 20 °C | 8.7 m/s at 89 % semispan, elevon midspan at 95 %. W7 fails. |
| Static margin, power off | 4.3 to 5.9 % |
| Elevon to trim, power off | 0° launch, +3.8° cruise, +4.7° fast |
| Cn_β at cruise | 0.026, below the floor |
| Dutch roll damping | 0.046, fails |
| Fin print fit | Fits, 253 mm cube |

### C4 (withdrawn draft): gentle stall

**Withdrawn draft.** Never evaluated. Designed from the estimator without any result. Dropped by the designer on 2026-12-12.

**Change.** From C2: the nose moves another 43 mm forward, the centre widens to 135 mm per half, sweep drops to 30° and the twist runs from +7° to −10.5°.

**Why.** W7 asks for the first stall inboard of 60 % semispan and at most 90 % of maximum lift at the elevon. A longer nose sweeps the centre guides harder, and the panel root then reaches its limit first. It also carries the pack further forward, so the panel can sweep less for the same margin.

| Quantity | Estimate before the run |
|---|---|
| Mass | 0.882 kg |
| Projected span | 1.280 m |
| First-section stall, 20 °C | 9.2 m/s at 20 % semispan, elevon midspan at 86 %. Location passes, speed does not. |
| Static margin, power off | 3.6 to 5.2 % |
| Elevon to trim, power off | −3.3° launch, −0.5° cruise, +0.4° fast |
| Cn_β at cruise | 0.031, below the floor |
| Dutch roll damping | 0.064, fails |
| Fin print fit | Fails, about 380 mm long |

### C5 (withdrawn draft): stall speed first

**Withdrawn draft.** Never evaluated. Designed from the estimator without any result. Dropped by the designer on 2026-12-12.

**Change.** From C3: sweep 23°, root and tip chords up 20 mm.

**Why.** It shows what the 8.0 m/s limit costs. This wing should reach the limit and lose its balance, so it bounds the trade.

| Quantity | Estimate before the run |
|---|---|
| Mass | 0.896 kg |
| Projected span | 1.288 m |
| First-section stall, 20 °C | 7.95 m/s at 16 % semispan, elevon midspan at 97 % |
| Static margin, power off | −3.4 to −4.3 %. W2 fails. |
| Elevon to trim, power off | +2.9° launch, 0° cruise and fast |
| Cn_β at cruise | 0.014 |
| Dutch roll damping | 0.02 |
| Fin print fit | Fits, 213 mm cube |

### C6 (withdrawn draft): compromise

**Withdrawn draft.** Never evaluated. Designed from the estimator without any result. Dropped by the designer on 2026-12-12.

**Change.** From C4: sweep 30° to 33°, the fins grow from 120 to 132 mm at 60° cant, and cruise rises from 16 to 17 m/s (fast 21 m/s).

**Why.** C4 meets the stall-location limits and misses on yaw stiffness and Dutch roll. Larger fins at a longer arm should bring both to their nominal limits. The slightly higher cruise speed lowers the lift coefficient, and with it the swept wing's roll response to sideslip. If the estimates hold, the misses left are stall speed and a fin too long for one print.

| Quantity | Estimate before the run |
|---|---|
| Mass | 0.882 kg |
| Projected span | 1.296 m |
| First-section stall, 20 °C | 9.2 m/s at 20 % semispan, elevon midspan at 91 %. The elevon limit of 90 % is too close to call. |
| Static margin, power off | 5.4 to 7.6 % |
| Elevon to trim, power off | −3.6° launch, +1° cruise, +2.1° fast |
| Cn_β at cruise | 0.040, on the floor |
| Dutch roll damping | 0.086, 0.075 at the worst band edge |
| Fin print fit | Fails, about 464 mm long |

**Result** (`evaluation-055327a7c512431cb598e4476ef09c6b`, Optimizer `ce088905`, the same model version as C2, light export, cross-check not run). The call took 19 min 45 s with a limit of 4 CPUs.

| Check | Verdict | Value | Limit |
|---|---|---|---|
| W1 print fit | open | Span 1.299 m, 2 segments per half. The light screen finds each fin longer than the build-volume diagonal, so one-piece fins fail. | 1.00 to 1.30 m, 256 mm cube |
| W2 static margin | open | 7.1 to 9.6 %. 15 of 16 cases pass with the band, one is unresolved. | 4 to 15 %, ±3 % band |
| W3 elevon to trim | open | −3.5° to +3.1°. 15 of 16 cases pass with the band, the same one is unresolved. | ±6.7°, ±2° band |
| W4 mixing, W5 roll | open | Not assessed, they need all 16 trims | ±20° travel, pb/2V 0.07 |
| W6 yaw stiffness | **passes** | Cn_β 0.055 to 0.056, Cl_β −0.122 to −0.125 | 0.04 with the −25 % band |
| W7 stall | **fails** | 9.60 m/s (8.31 to 11.23), first stall at 94 % semispan. The elevon midspan is at 88 %, which meets its own limit. | 8.0 m/s, 60 % semispan, 90 % at the elevon |
| W8 spar, W9 envelopes | open | Need a full export | |
| W10 hand launch | open | Launch speed 11.5 m/s warm and 11.1 m/s cold fails its screen. Thrust-to-weight 1.00 and climb of at least 2.87 m/s pass. | 10 m/s, 0.5, 1.5 m/s |
| W11 endurance | passes | 1,943 s, lowest case | 480 s (target) |
| W12 Dutch roll | **passes** | Damping 0.103 to 0.107, 0.088 at the worst band edge | 0.08 |

**The unresolved case** is the cold day, pack aft, fast speed, power on. C3 needs less than 0.8 N there, and the 10×6 propeller table does not reach that little thrust at 20 m/s. It alone holds W2 and W3 open and stops W4, W5 and the CG search. The same trim resolves with power off and at full power, at 7.1 % margin and +3.1° to +3.5°. The 11×6 table has the same gap. The 8×4, 9×5, 9×6 and 10×8 tables cover the point.

| Quantity | Estimate | Result | Error |
|---|---|---|---|
| Mass | 0.891 kg | 0.891 kg | −0.001 |
| CG, pack forward | 167.7 mm | 166.2 mm | +1.5 |
| Static margin, launch / cruise / fast | 9.2 / 7.6 / 6.7 % | 9.6 / 8.2 / 7.2 % | −0.4 / −0.6 / −0.5 |
| Elevon, launch / cruise / fast | −3.3 / +1.8 / +3.4° | −3.4 / +1.2 / +2.9° | +0.2 / +0.6 / +0.5 |
| Cn_β, warm cruise | 0.0554 | 0.0546 | +0.0008 |
| Dutch roll damping, warm cruise, nominal / worst edge | 0.103 / 0.088 | 0.103 / 0.088 | 0 |
| First-section stall, 20 °C | 9.26 m/s | 9.60 m/s | **−0.34** |
| First-stall station | 88 % | 94 % | **−6 points** |
| Lift fraction at the elevon | 94 % | 88 % | +6 points |

The trim, balance and lateral estimates hold. Stall is the weak one. The estimate was 3.5 % low and placed the first stall too far inboard. A finer mesh moves it to 9.38 m/s, about a third of the gap. The rest is unexplained, so add about 0.3 m/s to the estimator's stall speed for wings like this one.

**Propeller screen** at C3's own mass, drag and speeds. Every climb figure except the 8×4's is the 15° cap.

| Propeller | Static T/W, 20 °C | Climb at launch speed | Cruise power, endurance | Covers the open case | Throttle that holds 160 W |
|---|---|---|---|---|---|
| 8×4 (APC stand-in table) | 0.53 | 2.5 m/s | 30.4 W, 28 min | yes | 1.00 |
| 9×5 Z | 0.75 | 2.98 m/s | 28.1 W, 31 min | yes | 1.00 |
| 9×6 | 0.72 | 2.98 m/s | 26.1 W, 33 min | yes | 1.00, with 4 W to spare |
| 10×6 Z (installed) | 1.00 | 2.98 m/s | 25.9 W, 33 min | no | 0.93 |
| 10×8 | 0.91 | 2.98 m/s | 24.4 W, 35 min | yes | 0.85 |
| 11×6 | 1.15 | 2.98 m/s | 30.0 W, 29 min | no | 0.84 |

The throttle column is the lower of static at 20 °C and launch speed at 0 °C on a fresh pack. The 10×8 draws the least at cruise and covers every trim case. It has not been evaluated on C3.

### C4: motor in a trailing-edge notch (blocked, 2026-12-12; superseded by the uncut-wing plan below)

Designer ruling: keep the centreline folding pusher, but sit the motor in a notch cut into the centre section's trailing edge, with the propeller turning in the gap. C4 waits for tool support. No C4 geometry was exported or evaluated.

**What the tools can do today.**
- WingBuilder has no notch or cut-out.
- The centre-section law can draw the centreline trailing edge forward, as a smooth V into the panel's trailing edge. That is not a notch. On this swept wing the trailing edge at the tip of a 10-inch disc stays near x 300 to 316 mm, so the disc can move forward only 8 to 20 mm, against C3's 338 mm.
- The Optimizer would follow a notch without changes, because the AVL lattice and the mass model are built from WingBuilder's sampled sections. Full-export W9 measures the disc against the real airframe solid.
- No check covers the motor body. It is not one of W9's boxes, in the notch or anywhere else.

**What a real notch would buy** (estimate, C3 with motor and propeller moved forward, notch area not removed): 40 mm forward moves the CG 3.5 mm and adds 1.3 % static margin. 70 mm forward moves it 6.2 mm and adds 2.1 %. By the earlier hand trades, 2 % of margin allows about 5° less sweep and about 0.3 m/s lower stall speed, so roughly 9.3 m/s against the 8.0 m/s limit. Trim, Cn_β and Dutch roll barely change.

### C4 plan: motor forward, wing left uncut (2026-12-12, not evaluated)

Designer ruling: C4 moves the motor and propeller forward through the workbook stations only, and the wing stays uncut. The designer cuts the notch in CAD later. No WingBuilder or Optimizer code was changed, and no notch tool was used. C4 has not been evaluated. It waits for the designer's approval.

**Nothing refuses a motor inside the planform.**
- WingBuilder's installation check needs only a forward-pointing thrust axis, and a propeller station equal to the thrust point.
- A light export with the disc at x 268 mm, 51 mm ahead of the centreline trailing edge, finished normally.
- The Optimizer needs only the thrust axis and the thrust point given together. Its workbook and candidate readers accept the C4 workbook and bundle. This was a read-only dry run; no evaluation was started.

**Consequences accepted by the designer.**
- The AVL lattice, the stall lifting line and the mass model all see the uncut wing.
- In a full export, W9 would find the disc and motor overlapping the centre section. That failure is by design, like the fins' W1 result, and stays until the notch is cut in CAD.

**Definition** (`aircraft/fw1/fw3-loop-1/c4-motor-fwd.json` on the WingBuilder branch, revision `fw3l1-c4-motor-fwd-b`). It is the new C3 with these changes:
- Motor mounting face moved from 308 to 238 mm, so the disc moves from 338 to 268 mm. The motor-mount hardware moves with it.
- Propeller changed to the 10×8 folding (`aero-naut-camcarbon-10x8-folding`), which covers C3's open cold 20 m/s case.
- Leading-edge sweep reduced from tan 0.72 to tan 0.62 (192.82 mm over a 311 mm panel). The panel is 9 mm shorter, which keeps the span inside 1.30 m.
- Fins: rise 163 mm, cant 58°, toe-out 6.5°, leading sweep 56°. Taller fins replace the yaw stiffness lost with the shorter arm. The extra toe-out recentres the cruise elevon.
- Elevons start at 7 % of the panel. Their inner end sits 151.8 mm off the centreline.
- An earlier revision with a 0.6 % longer panel (`fw3l1-c4-motor-fwd`) was refused by the fin's zebra check and was never exported.
- Workbook SHA-256: 9ad88042…; all other part positions are as in C3.

**Notch the designer would cut** (assumed for the estimate): it spans ±142 mm and runs from x 233 mm back to the trailing edge, about 86 mm deep. That leaves:
- 15 mm between the disc tip and each notch wall
- 10 mm of wall before each elevon's inner end
- about 3 mm ahead of the motor's front face.

**Estimator predictions** (all estimates; saved estimator runs; known estimator bias: margin −0.4 %, elevon +0.5 to +0.8°, Cn_β +2.5 %, stall 0.34 m/s low):

| | C3 (estimate) | C4 uncut (what the solvers will see) | C4 with the notch removed |
|---|---|---|---|
| Mass | 0.891 kg | 0.889 kg | 0.839 kg (area-based mass, see below) |
| Wing area | 0.239 m² | 0.235 m² | 0.215 m² |
| CG, forward / aft | 167.7 / 169.0 mm | 152.2 / 153.5 mm | 144.9 / 146.3 mm |
| Static margin, cases | 6.8–9.3 % | 6.4–8.7 % | 9.6–11.3 % |
| Cruise elevon | +1.9° | +1.1° | +3.3° |
| Cn_β, cruise | 0.0559 | 0.0589 | 0.0678 |
| Dutch roll damping, nominal / aft | 0.104 / 0.090 | 0.103 / 0.088 | 0.110 / 0.092 |
| Stall speed (W7 model) | 9.26 m/s at 88 % semispan | 8.96 m/s at 83 % | 10.6 m/s at 26 % |

**How much the uncut wing skews the numbers.**
- *Margin:* barely, aerodynamically. The neutral point moves about 1 mm forward with the notch. The notched margin looks 3 points higher for two other reasons:
  - The estimator removes 49 g of wing with the cut area, which moves the CG 7 mm forward. The notch walls and motor mount give some of that back.
  - The margin is a fraction of a smaller mean chord.
  - At the uncut CG the notched margin would be about 7 % of the uncut mean chord.
- *Lift and stall:* yes, and this is the real concern. The lost area alone costs about 0.15 m/s. The rest of the rise comes from the lifting line loading up the strips beside the notch's outer corner, which moves first stall from the outer panel to 26 % semispan. This number is less certain than the uncut one:
  - A strip model is crude at a chord step.
  - The cut sections are truncated airfoils with blunt trailing edges, while the estimate uses the uncut profile's polar.
  - Read it as a warning that the corner may stall first, not as a prediction.
  - Rounding the corners (40 or 80 mm) changes it by only 0.1 m/s.

**What the freed margin buys.**
- Moving the motor 70 mm forward adds about 2.4 points of margin and changes the stall speed by nothing.
- Spending that margin on less sweep (tan 0.72 to 0.62) lowers the estimated stall speed by 0.30 m/s, from 9.26 to 8.96 m/s.
- With the estimator's bias, the evaluator should report about 9.3 m/s, against C3's 9.60. W7 (8.0 m/s) will still fail. The launch-speed screen (W10) will very likely still fail too.
- By this estimate the motor move cannot fix the stall on its own. C4 is mainly a trim and margin improvement, with a small stall gain.

**Other open items for C4.**
- The light spar screen reports 3.6 mm socket engagement. This is the screen whose answer depends on box placement, so it is noted, not acted on.
- All six folding propellers are screened once C4 has a saved evaluation.

### C4: LW-PLA outer wing, free tip, motor forward, 1.30 m (2026-12-12, superseded, not evaluated)

Designer rulings since the C4 plan:
- The tip and fins are the agent's choice within WingBuilder's fin rules, which are unchanged. The 1.30 m span limit is hard.
- The rest of the wing is normal design freedom. "No deeper chord" is lifted.
- The motor and propeller stay 70 mm forward, the wing stays uncut, and the 10×8 folding is kept.
- Material: LW-PLA everywhere outside the centre section, except the band where the wing turns into each fin, which stays regular PLA.
- These rulings replace the earlier cant-45° request. This C4 replaces the regular-PLA C4 plan above, which was never evaluated.

**Material rates** (provisional, kg/m² projected, low / expected / high; none is from a weighed print):

| Row | Regular PLA (spec 1) | C4 | Source |
|---|---|---|---|
| Outer panels | 1.5 / 1.8 / 2.15 | 0.72 / 0.85 / 1.02 | `utat-lwpla-outer-panel-v1`: four UT27 v2.7/v3.0 Plane Slicer estimates ([preset](../../docs/UTAT_LWPLA_OUTER_PANEL.md)). The FW1 candidate A outer panel sliced in LW-PLA gave 0.824. |
| Elevons | 0.95 / 1.1 / 1.35 | 0.62 / 0.75 / 0.90 | UT27 v2.7 and v3.0 aileron Plane Slicer estimates over the aileron STEPs' projected areas: 3.42 g / 4573 mm² = 0.748 and 3.55 g / 4951 mm² = 0.717 (brim included). The band is −17 / +20 %, as in the outer-panel preset. |
| Fins | 0.95 / 1.15 / 1.4 | 0.866 / 1.04 / 1.261 | Area-weighted: the transition band at the regular-PLA fin rate, the rest at the LW-PLA outer-panel rate (below). |
| Centre section | 1.8 / 2.5 / 3.2 | unchanged | Regular PLA. |

**Transition band, as treated.** The band is the lower half of each fin by leading-edge arc length, measured from the attach section (wing η 0.9) along the sampled leading edge.
- On this fin the arc is 612.4 mm, so the band is the first 306.2 mm. It ends near 601.1 mm off the centreline and 74.4 mm above the wing datum.
- The band holds 63.5 % of the fin area, because the fin's chord is largest there.
- The designer can move this boundary. A shorter band lowers the fin rate.

**Simplification.** The mass model gives each fin a single rate, spread evenly over the fin. The heavier band really sits lower and further forward, so the model puts the fin's mass too far aft and too high:
- about 1.8 mm of aircraft CG aft, using the estimator's fin mass
- up to 3.9 mm aft and 1.5 mm up if the fin area is counted along the 3D leading edge.

The predicted CG is therefore slightly aft. That is conservative for the margin floor (W2) and not conservative for the forward-CG checks.

**Definition** (`aircraft/fw1/fw3-loop-1/c4-lw-tip.json` on the WingBuilder branch, revision `fw3l1-c4-lw`, bundle `fw3l1-c4-lw-light`, workbook SHA-256 9b5787d5…):
- **Wing:** panel 346 mm long, root chord 330 mm, tip chord 230 mm, leading-edge sweep tan 0.60 (31°). Centre chord 520 mm, with the nose unchanged.
- **Twist:** 7° at the centreline, −2° at η 0.6 and −5.7° at the tip.
- **Profiles:** as C3.
- **Fins:** cant 64°, leading sweep 65.8° (13° above the rule's minimum for this cant and wing sweep), rise 163 mm, tip chord 90 mm, toe-out 9.5°, attach at 0.9, bend 0.8.
- **Installation:** the uncut-wing C4 plan's (motor face 238 mm, disc 268 mm, 10×8 folding, pack −98 to −90 mm), with the new rates.
- **Span:** 1.2958 m (fin-cap semispan 647.9 mm).

**Why this tip and wing.**
- **Area and mass:** the lighter outer wing pays for more area. The panel is 35 mm longer and the chords are deeper, so the area grows from 0.235 to 0.287 m² at about 0.84 kg.
- **Twist:** C3's twist made the outer panel stall first. Here the root is set high and the mid-span washed out, so the first section to stall is at 17 % semispan.
- **Fins:** upright (cant 64°) to keep the longer panel inside 1.30 m.
- **Fin sizes the rules refused:**
  - Fins lower than 163 mm failed `droop_within_wing_curvature` by 0.01 to 0.04 µm over its 0.1 µm tolerance.
  - More tip washout broke the front-view trailing-edge rule.
  - A longer nose to carry the pack forward raised the estimated stall speed.
- **Toe-out:** the 9.5° toe-out recentres the elevon trim.

**Estimator prediction** (saved run; known bias: margin −0.4 %, elevon +0.5 to +0.8°, Cn_β +2.5 %, stall 0.34 m/s low):

| | C3 (evaluated) | C4 estimate | C4 expected from evaluator (estimate plus bias) |
|---|---|---|---|
| Mass | 0.891 kg | 0.8403 kg | about 0.84 kg |
| Wing area | 0.239 m² | 0.287 m² | |
| Static margin, cases | 7.1–9.6 % | 4.7–8.5 % | about 5.1–8.9 %, so W2 is likely open below the 7 % band edge |
| Elevon trim, launch to fast | −3.5° to +3.1° | −4.4° to +1.6° | inside one third of throw |
| Cn_β, cruise | 0.0546–0.0561 | 0.0594 | about 0.058, a W6 pass |
| Dutch roll damping, nominal / worst edge | 0.103–0.107 / 0.088 | 0.111 / 0.096 | a W12 pass |
| First-section stall (W7) | 9.60 m/s at 94 %, elevon 88 % | 7.89 m/s at 17 %, elevon 93 % | about 8.2 m/s. Speed and elevon fraction still fail; location passes. |
| Launch speed (W10) | 11.5 / 11.1 m/s | | roughly 9.8 m/s if it scales with stall speed; rough |

All six folding propellers will be screened on the saved result.

### C4 at the 1.5 m span cap (2026-12-13, evaluated)

Designer ruling (spec 2): W1's span cap rises to 1.50 m. C4 is redesigned now, using the extra span. The 1.30 m C4 above (`fw3l1-c4-lw-light`) is superseded. Its evaluation was stopped about two minutes in and saved no result. Its bundle and definition are kept for the record.

Everything else follows the C4 brief:
- spec 2 materials, with the rates and band definition given in the 1.30 m section
- motor and propeller 70 mm forward, wing uncut, so the full-export W9 disc and motor overlap still fails by design
- 10×8 folding propeller
- no code changes.

**Definition** (`aircraft/fw1/fw3-loop-1/c4-lw-span15.json` on the WingBuilder branch, revision `fw3l1-c4-lw15`, bundle `fw3l1-c4-lw15-light2`, workbook SHA-256 8ef31b88…):
- **Wing:** panel 440 mm long, root chord 330 mm, tip chord 230 mm, leading-edge sweep tan 0.59 (30.5°). Centre chord 520 mm.
- **Twist:** 7° at the centreline, −3° at η 0.5 and −6° at the tip.
- **Profiles:** as C3.
- **Fins:** cant 65°, leading sweep 63.4° (9° above the rule's minimum), rise 177 mm, tip chord 90 mm, toe-out 9.5°, attach at 0.9, bend 0.8.
- **Span:** 1.490 m (fin-cap semispan 745.1 mm).
- **Rates:** fin rate 0.863 / 1.036 / 1.256 kg/m². The band is the first 301.4 mm of the 602.8 mm fin arc and holds 62.1 % of the fin area. A single fin rate puts the CG about 1.8 mm aft (up to 3.87 mm).
- **Sockets:** moved to x 50 mm, z 3 mm, 34 mm wide, so the swept tube sits deeper in them. The light screen still reports 26.8 mm of engagement against the 30 mm floor, with 0.07 mm to the skin. It cannot credit a socket turned to the tube's 35° (it reports 0 for any rotation). A turned socket in CAD is the real fix. W8 stays open until a full export.

**Why.**
- **Span used for area:** the extra span goes into the panel (346 to 440 mm), so the area grows to 0.335 m² at about 0.89 kg. The estimated stall speed falls from 7.9 to 7.4 m/s.
- **Margin:** the longer panel puts more area aft at the same sweep angle, which raises the margin. Sweep is set at tan 0.59 for an aft-CG margin near 7 %. Lower sweep (tan 0.42 to 0.5) left the margin at 2 to 5 %.
- **Twist:** the deeper mid-span washout keeps the elevon's stall-lift fraction under 0.90 and the first stall inboard.
- **Fins:** upright (65°) to keep the fin caps inside the span cap, and 177 mm tall for yaw stiffness on the longer wing.
- **Fin cant:** fins at 45° to 55° fitted only with a shorter panel, which costs area. 45° fins also gave Cn_β 0.037 to 0.046 and Dutch roll damping 0.069 to 0.077, below their bands. So the swept-back, near-upright fin stays. The designer gave no rule on its looks.

**Estimator prediction** (saved run; bias: margin −0.4 %, elevon +0.5 to +0.8°, Cn_β +2.5 %, stall 0.34 m/s low):

| | C3 (evaluated) | C4 at 1.5 m, estimate | Expected from the evaluator |
|---|---|---|---|
| Mass | 0.891 kg | 0.8902 kg | |
| Wing area | 0.239 m² | 0.335 m² | |
| Static margin, cases | 7.1–9.6 % | 7.0–10.4 % | about 7.4–10.8 %. W2 should pass, but only just at aft CG and fast. |
| Elevon trim | −3.5° to +3.1° | −3.9° to +3.6° | W3 pass |
| Cn_β, cruise | 0.0546–0.0561 | 0.0606 | about 0.059, a W6 pass |
| Dutch roll damping, nominal / worst edge | 0.103–0.107 / 0.088 | 0.116 / 0.100 | W12 pass |
| W7 stall | 9.60 m/s at 94 %, elevon 88 % | 7.39 m/s at 14 %, elevon 88.7 % | about 7.7 m/s, which would pass. Elevon fraction and the stall solver's attached range (0.45° of room) are both close to their limits. |

#### C4 result (`evaluation-d1e95959b4c04e938044dffe99e0a22b`, Optimizer 1b5e6500, light, cruise 16 / fast 20 m/s, cpu 4, wall 26 min 52 s)

| Check | C3 | C4 (1.5 m) |
|---|---|---|
| W1 | open; 1.2989 m | open; 1.4902 m, 3 upright outer segments per half, capped fin print fit pending full CAD |
| W2 static margin | open; 7.1–9.6 % (15/16) | **passes**; 7.12–10.68 %, tightest cold, aft CG, fast, power on |
| W3 elevon trim | open; −3.5° to +3.1° (15/16) | **passes**; −4.10° to +3.37° |
| W4 | open | **passes** (elevon reaches −20° at the band edge at cold forward-CG launch) |
| W5 roll | open | **passes**; roll travel margin +7.12° |
| W6 | passes; Cn_β 0.0546–0.0561 | passes; Cn_β 0.0592–0.0604, Cl_β −0.084 to −0.087 |
| W7 stall | fails; 9.60 m/s, first stall 94 %, elevon 88 % | **fails on location only**: 7.65 m/s warm (7.35 cold), first stall at 92.2 % semispan (y 485 mm, the section at the fin attach), elevon midspan fraction 83.9–85.3 % |
| W8, W9 | open | open (pending full CAD; W9 disc and motor overlap expected by design) |
| W10 screen | launch 11.5 / 11.1 m/s, fail | **all screens pass**; launch 9.18 / 8.82 m/s, T/W 0.90 / 0.91, climb 2.38 / 2.28 m/s; still open for the designer |
| W11 | passes; 1,943 s | passes; 1,660 s |
| W12 | passes; ζ 0.103–0.107, worst edge 0.088 | passes; ζ 0.117–0.121, worst edge 0.101 |
| Mass, CG | 0.8914 kg, 166.2 / 167.5 mm | 0.9012 kg, 180.4 / 181.7 mm |
| CG window search | | open: no installed CG interval covers every mass level inside the root chord |
| P1 stall (low / expected / high) | | 6.64 / 7.65 / 8.90 m/s; ineligible on W7 |

**Estimate against result.**
- Mass 0.890 against 0.901 kg.
- CG 1.4 mm aft of the evaluator's.
- Margin 7.0–10.4 against 7.1–10.7 %.
- Elevon −3.9° to +3.6° against −4.1° to +3.4°.
- Cn_β 0.0606 against 0.059–0.060.
- Dutch roll damping 0.116 / 0.100 against 0.117–0.121 / 0.101.
- Stall 7.39 against 7.65 m/s.

The estimator was wrong on the first-stall station: 14 % against 92 %. The evaluator's lifting line loads the outboard end of the bare wing much harder, with cl/clmax about 0.96 there against about 0.83 at the centre joint. The estimator's stall-location model is not trustworthy for this planform.

**Propeller screen on C4's result** (the screen's method, at C4's mass, drag and speeds; 160 W limit):

| Folding propeller | Static T/W | Cruise power | Cruise time | Throttle limit for 160 W, static / launch at 0 °C |
|---|---|---|---|---|
| 8×4 | 0.52 | 35.7 W | 24.0 min | 1.00 / 1.00 |
| 9×6 | 0.71 | 31.6 W | 27.0 min | 1.00 / 1.00 |
| 9×5 | 0.74 | 33.1 W | 25.8 min | 1.00 / 1.00 |
| **10×8 (installed)** | 0.90 | **29.8 W** | **28.7 min** | 0.87 / 0.85 |
| 10×6 | 0.99 | 31.1 W | 27.5 min | 0.96 / 0.93 |
| 11×6 | 1.14 | 35.2 W | 24.3 min | 0.86 / 0.84 |

The 10×8 stays: it draws the least power at cruise, and its launch thrust comes from measured data.

**No C5 (2026-12-13).** C4 passes every check a light run can pass except W7, and W7 fails only on where the first stall happens. C4's saved W7 load was reproduced by calling the Optimizer's own `wing_stall` on the bundle (read-only, about 2 minutes a run): 92.2 % semispan, elevon 0.84, 7.62 m/s. In that load the outer tenth of the bare wing reaches cl/clmax 1.0 while the best inboard tenth reaches 0.86. Moving first stall inside 60 % needs about 2 to 4° more washout outboard, or the same increase inboard. Every route tried was refused:
- **Tip washout:** a tip of −7° or more fails the fin's `droop_within_wing_curvature` (0.13 to 0.43 µm against 0.1 µm). A larger tip chord fails `guides_bend_aft_progressively`.
- **Root incidence:** 9.5 to 10.5° at the centreline makes the stall solver refuse, because a panel's incidence at the 4° load sample lies outside its attached-flow range (13.1 to 14.5°). It also pushes the fast-speed elevon trim past W3 (estimate).
- **High-lift tip section:** an E423 tip breaks the centre law. With extra profile stations it fails the fin droop and guide checks by hundreds of micrometres.
- **Less sweep:** this unloads the tip but costs about 3 points of the margin W2 needs. C4's aft-CG margin is 7.12 % against the 7 % band edge.

Without a candidate that moves the stall inboard, a C5 would not be a clear improvement, so none was made. The estimator's stall-location model is wrong for this planform (14 % predicted, 92 % evaluated). Future location work should use the `wing_stall` probe.

### C5: first stall moved inboard (2026-12-13, evaluated)

**Depends on an unmerged, unreviewed WingBuilder change.** The WingBuilder branch `fw3-loop-1` merged `origin/tol-floor-0p01mm` at 06946dc ("TOL-FLOOR READY: raise sub-0.01 mm length acceptance tolerances to 0.01 mm"). The merge commit is bebc34e, and the bundle's `wingbuilder_commit` is bebc34e. The change raises every length acceptance tolerance below 0.01 mm to 0.01 mm, including the fin's `DROOP_TOLERANCE_MM` (1e-4 to 0.01). It is not merged to main and has not been reviewed. Its fin droop is 0.27 µm, which the old tolerance would have refused. Every other rule is as for C4.

**Aim.** Move W7's first stall inboard of 60 % semispan from C4's saved result, while keeping C4's passes and its stall speed. Stall location and speed come from the Optimizer's own `wing_stall` run on each bundle (warm day, mass 0.9195 kg), not from the estimator.

**What did not work, even with the looser droop tolerance.**
- **More tip washout:** a −9° tip makes the stall solver refuse, because a panel sits at −6.9° at the 0° load sample, outside its attached range. A −10 to −12° tip fails the fin's front-view trailing-edge rule.
- **Root incidence:** it is capped near 8.5° by the 4° load sample. Shifting the whole twist distribution by 1.5° left the stall loading almost unchanged (92.6 % semispan).
- **Thicker tip section:** SD7037 at 16 to 18 % moved first stall only to 90.6 %, and the estimator put W2's aft margin at 4–6 %.

**What did work: less sweep, with the wing moved aft for margin.**
- **Wing:** leading-edge sweep cut from tan 0.59 to 0.45 (24°). The sweep was what loaded the tip.
- **Margin recovered:** the panel root leading edge moves 40 mm aft (WingBuilder z −70 mm), and the centre chord grows by 40 mm to 560 mm so the trailing edges still meet. The equipment stays put.
- **Stall moved inboard:** first stall moves to the centre–panel joint, at 13.8 % semispan.
- **Trim and stall-speed balance:** twist 5.5° at the centreline, −1.5° at η 0.5, −4° at the tip. This balances the stall speed against elevon trim. Steeper washout raised the stall speed (7.98 m/s at −4.5°); flatter twist left too much nose-down trim at launch (−5.8°).
- **Fins:** toe-out raised from 9.5° to 17° to recentre the trim, and rise from 177 to 192 mm to hold yaw stiffness and Dutch roll damping on the shorter arm. Fin leading sweep is 55.8° at cant 65°, 7.6° less than C4's.
- **Span:** the panel is 424 mm long (C4: 440) to stay inside 1.50 m with the taller fins. Span is 1.4964 m (fin-cap semispan 748.2 mm).
- **Sockets:** moved to x 90 mm to follow the root. The light screen gives 45.7 mm engagement, the wall 10.85 mm and the hand check 0.15 mm to the skin.
- **Fin rate:** 0.864 / 1.038 / 1.259 kg/m². The band is the first 267.5 mm of the 535 mm fin arc and holds 62.8 % of the fin area. The single-rate CG error is about 1.5 mm aft.
- **Unchanged from C4:** installation, propeller (10×8) and materials.

Definition: `aircraft/fw1/fw3-loop-1/c5-inboard-stall.json`, revision `fw3l1-c5`, bundle `fw3l1-c5-light`, workbook SHA-256 7a8c8734….

**Prediction.** The stall probe is the evaluator's own function. The other rows are estimator values; on C4 the estimator ran margin +0.1 to +0.3 points low, elevon about 0.2° less negative, and damping about right.

| | C4 (evaluated) | C5, predicted |
|---|---|---|
| W7 stall | 7.65 m/s, first stall at 92.2 %, elevon 84 % (fails on location) | probe: 7.95 m/s, first stall at 13.8 %, elevon 77.5 %. Passes, with about 0.05 m/s to the 8.0 m/s limit. |
| W2 margin | 7.12–10.68 % | 8.0–9.8 % |
| W3 elevon | −4.10° to +3.37° | −4.4° to +1.8°. Launch is tight against the 4.67° limit inside the model band. |
| W6 Cn_β | 0.059–0.060 | 0.0614 |
| W12 damping, nominal / worst edge | 0.117–0.121 / 0.101 | 0.097 / 0.083, close to the 0.08 floor |
| Mass | 0.901 kg | about 0.92 kg |

C5 trades C4's stall-speed margin and its trim and damping room for a stall location that passes.

#### C5 result (`evaluation-a98640351aea43c1a0bcac408357a177`, Optimizer 5c58dea2, WingBuilder bebc34e, light, cpu 4, wall 40 min 34 s)

| Check | C4 | C5 |
|---|---|---|
| W2 margin | pass, 7.12–10.68 % | pass, 8.04–10.34 % |
| W3 elevon trim | pass, −4.10° to +3.37° | **open**: cold forward-CG launch needs −6.19° (warm −5.78°). Worst band margin −1.52°; expected margin +0.48° |
| W4 | pass | pass |
| W5 roll | pass, +7.12° | pass, +4.45° |
| W6 | pass, Cn_β 0.059–0.060 | pass, Cn_β 0.060–0.061, Cl_β −0.118 to −0.120 |
| W7 stall | fails on location: 92.2 %, 7.65 m/s | **location now passes** (13.8 % semispan, elevon 77 %). **Open on speed:** 8.02 m/s warm against the 8.0 limit (P1 7.15 / 8.02 / 9.19) |
| W10 screens | pass, launch 9.18 / 8.82 m/s | pass, launch 9.63 / 9.11 m/s, T/W 0.88, climb 2.4 m/s |
| W11 | pass, 1,660 s | pass, 1,720 s |
| W12 damping | pass, ζ 0.117–0.121, worst 0.101 | pass, ζ 0.098–0.101, worst 0.085 |
| Mass, CG | 0.901 kg, 180.4 / 181.7 mm | 0.915 kg, 189.0 / 190.3 mm |

**Probe against result.** The stall probe gave 7.95 m/s at 13.8 %; the run gave 8.02 m/s at 13.8 %, so speed ran 0.07 m/s low and location matched. The estimator's trims were right at cruise (about 0.45° too positive) but wrong at launch: −4.41° predicted against −6.19°. It trims launch at its own 9.9 m/s, CL 0.46, while the evaluator flies 1.2 times its stall speed: 9.11 m/s, CL 0.51 on the cold day. Extrapolating the estimator's elevon-per-CL slope to the evaluator's launch CL reproduces −6.15°. From C6 on, launch trim is predicted that way.

C5 imported into the Plane UI store (5 FW-1 evaluations).
