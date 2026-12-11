# Flying wing design record

## FW-2 baseline

The workbook records an initial installation for the one-motor design. Positions are metres in the aircraft geometry frame, with **x aft, y right, z up** and the origin at the root leading edge. The positions use the illustrative 360 mm root-chord envelope as a starting point. FW-3 can move the equipment and changes the pusher point when the centre-section chord or motor package changes. WingBuilder evidence must come from the same candidate, workbook and catalog.

The pack moves from 105 to 150 mm aft of the root leading edge. Both cases include all components. The Cobra 2808/30, Skywalker 20A V2 Mini and Tattu FunFly 1300 mAh 4S are existing proposals. The aero-naut CAMcarbon 8×4 folding-blade proposal uses the maker's nominal size for a 42 mm yoke and uses the APC 8×4E stand-in for aerodynamic coefficients. Its installed mass includes an estimated yoke, shaft adapter and fasteners. The hub assembly and fold clearances need confirmation. All four catalog entries require designer approval before FW-3.

Until spec 1 (2026-12-11) the workbook's `outer_panel` row used `utat-lwpla-outer-panel-v1`, with low, expected and high rates of 0.72, 0.85 and 1.02 kg/m². The rate uses four UTAT UT27 Plane Slicer filament estimates and their matching projected STEP areas. As-weighed calibration remains open. [Preset evidence and usage](../../docs/UTAT_LWPLA_OUTER_PANEL.md) Since spec 1 the row uses `fw1-regular-pla-outer-panel-v1` (see [Spec 1](#spec-1-regular-pla-throughout-span-cap-13-m-2026-12-11)).

The centre section, fins and elevons use distinct regular-PLA engineering estimates. Every printed rate is stated per square metre of planform area measured in the panel's own plane, including canted fins. The fins' effective rate includes the caps, with mass distributed over the sampled open fin. Candidate spar stock and installed length supersede the provisional linear rate when the candidate supplies them. The mass model uses verified spar axes for distributed inertia. Catalog and equipment masses are located at their workbook stations.

The starting avionics allowance is 1–4 W, expected 2 W. The endurance calculation applies a provisional 80% study reserve multiplier to catalog usable energy. P1 uses first-section stall speed. The designer confirms the formula and worked example before candidate ranking. Use the FW-2 solver authority recorded in the plan and solver spike. Carry the model and cold-pack limitations beside run verdicts.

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

Designer ruling: the first aircraft is a small flyer to prove the design before a larger one is committed to. Every printed part is regular PLA, the outer panels included. The designer buys a small motor and new spars; the spar stays `carbon-tube-6mm` with the five-diameter socket floor, the pack stays the 4S 1300 mAh class, and the SG90 servos stay at 9 g. W1's projected span cap rises from 1.20 to 1.30 m. The stall limit (8 m/s on the warm day) and every other requirement are unchanged.

Evidence. Candidate A's left outer panel (fw1-005 `outer_panel_left.step`, sha256 `1f0e436a…`) was sliced through Plane-Slicer twice in two 162.75 mm segments, once with the UT27 LW-PLA job and once with the same geometry and lattice on Plane-Slicer's PLA Basic template. The G-code weights over the projected area (notch excluded, the preset's basis) are 0.82 kg/m² in LW-PLA, in line with the 0.85 preset, and 1.75–1.78 kg/m² in regular PLA (×2.15, almost all of it flow: 0.98 against LW-PLA's 0.45). The panel STEP has no spar bore; its walls add about 3 g a panel. [Slice evidence](../../docs/evidence/fw1-regular-pla-slice/README.md)

Rates (provisional, kg/m², low / expected / high):
- Outer panels 1.5 / 1.8 / 2.15. Expected is the slice at 1.24 g/cm³ (1.747) plus the bore walls (about 0.056), rounded to 1.8 (about 1.83 at the template's 1.26 g/cm³); low allows for the retune opening the lattice; high is about +20 %, as the LW-PLA preset's band.
- Centre section 1.8 / 2.5 / 3.2. A single closed 0.4 mm regular-PLA skin alone is about 0.94 kg/m² of projected area; the slice's lattice and caps added about 0.97 kg/m² on the 33–48 mm deep root segment, and the 73 mm deep centre built the same way comes to about 2.5. This is a projection from the slice's breakdown, not a slice of the centre. The old 1.2 sat barely above the skin floor.
- Fins 0.95 / 1.15 / 1.4 and elevons 0.95 / 1.1 / 1.35. The old expected values (0.85, 0.8) sat below the skin floor. These are coordinator estimates from the skin floor, not slices.

A rough sum on A's areas gives an airframe of about 450–520 g and an aircraft of about 0.80–0.87 kg, which puts the stall speed near 8 m/s at 1.2 m; the higher cap gives the search room. The rates need Plane-Slicer's regular-PLA retune (solid flow 1, no hole or contour compensation, PLA temperatures, a wider lattice pitch) and weighed prints; until then they carry the provisional band.

The fw1-005 evidence predates these rates and the workbook hash, so it reads stale until the next export.
