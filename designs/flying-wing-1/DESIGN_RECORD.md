# Flying wing design record

## FW-2 baseline

The workbook records an initial installation for the one-motor design. Positions are metres in the aircraft geometry frame, with **x aft, y right, z up** and the origin at the root leading edge. The positions use the illustrative 360 mm root-chord envelope as a starting point. FW-3 can move the equipment and changes the pusher point when the centre-section chord or motor package changes. WingBuilder evidence must come from the same candidate, workbook and catalog.

The pack moves from 105 to 150 mm aft of the root leading edge. Both cases include all components. The Cobra 2808/30, Skywalker 20A V2 Mini and Tattu FunFly 1300 mAh 4S are existing proposals. The aero-naut CAMcarbon 8×4 folding-blade proposal uses the maker's nominal size for a 42 mm yoke and uses the APC 8×4E stand-in for aerodynamic coefficients. Its installed mass includes an estimated yoke, shaft adapter and fasteners. The hub assembly and fold clearances need confirmation. All four catalog entries require designer approval before FW-3.

The workbook's `outer_panel` row uses `utat-lwpla-outer-panel-v1`, with low, expected and high rates of 0.72, 0.85 and 1.02 kg/m². The rate uses four UTAT UT27 Plane Slicer filament estimates and their matching projected STEP areas. As-weighed calibration remains open. [Preset evidence and usage](../../docs/UTAT_LWPLA_OUTER_PANEL.md)

The centre section, fins and elevons use distinct regular-PLA engineering estimates. Every printed rate is stated per square metre of planform area measured in the panel's own plane, including canted fins. The fins' effective rate includes the caps, with mass distributed over the sampled open fin. Candidate spar stock and installed length supersede the provisional linear rate when the candidate supplies them. The mass model uses verified spar axes for distributed inertia. Catalog and equipment masses are located at their workbook stations.

The starting avionics allowance is 1–4 W, expected 2 W. The endurance calculation applies a provisional 80% study reserve multiplier to catalog usable energy. P1 uses first-section stall speed. The designer confirms the formula and worked example before candidate ranking. Use the FW-2 solver authority recorded in the plan and solver spike. Carry the model and cold-pack limitations beside run verdicts.

## FW-3 and later evidence

Record candidate predictions and results here, followed by the selected CG window, elevon trim, main-wing span-loading exponent and the sign of yaw due to elevon roll. Enter CFD results, as-built measured masses, the flown CG and observed trim and handling when available.
