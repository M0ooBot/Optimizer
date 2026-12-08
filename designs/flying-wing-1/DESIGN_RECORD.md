# Flying wing design record

## FW-2 baseline

The workbook records an initial installation for the one-motor design. Positions are metres in the aircraft geometry frame, with **x aft, y right, z up** and the origin at the root leading edge. The positions use the illustrative 360 mm root-chord envelope as a starting point. FW-3 can move the equipment and changes the pusher point when the centre-section chord or motor package changes. WingBuilder evidence must come from the same candidate, workbook and catalog.

The pack moves from 105 to 150 mm aft of the root leading edge. Both cases include all components. The Cobra 2808/30, Skywalker 20A V2 Mini and Tattu FunFly 1300 mAh 4S are existing proposals. The aero-naut CAMcarbon 8×4 folding-blade proposal uses the maker's nominal size for a 42 mm yoke and uses the APC 8×4E stand-in for aerodynamic coefficients. Its installed mass includes an estimated yoke, shaft adapter and fasteners. The hub assembly and fold clearances need confirmation. All four catalog entries require designer approval before FW-3.

The outer-panel LW-PLA rate uses Plane Slicer filament estimates from the UTAT UT27 project. The source files are `UT27 v2.7 weight breakdown.md` in `v2 Custom Slicer Wing` and `UT27 v3.0 weight breakdown.md` in `v3 Custom Slicer Wing`. Each names its matching STEP export. The matching panel's area is the union of tessellated STEP triangles projected onto the CAD chord/span plane (XZ). Refining the OCCT linear deflection from 0.25 mm to 0.08 mm changed each projected area by less than 0.01%.

| UT27 panel | STEP filename | Slicer mass (g) | Projected area (m²) | Estimated kg/m² |
| --- | --- | ---: | ---: | ---: |
| v2.7 Section 1 | `v2.7 Wing Section 1.STEP` | 24.24 | 0.03002 | 0.807 |
| v2.7 Section 2 | `v2.7 Wing Section 2.STEP` | 14.44 | 0.01609 | 0.898 |
| v3.0 Section 1 | `v3.0 Section 1.STEP` | 26.50 | 0.03002 | 0.883 |
| v3.0 Section 2 | `v3.0 Section 2.STEP` | 13.42 | 0.01582 | 0.848 |

The expected value of 0.85 kg/m² is the rounded ratio of the summed masses to summed areas. The workbook's 0.72–1.02 kg/m² interval broadens the source range for a different panel, print setup and segmentation. The v2.7 Section 2 total includes a 1.44 g regular-PLA tab. The sources estimate filament mass from G-code. As-weighed calibration remains open.

The centre section, fins and elevons use distinct regular-PLA engineering estimates. Every printed rate is stated per square metre of planform area measured in the panel's own plane, including canted fins. The fins' effective rate includes the caps, with mass distributed over the sampled open fin. Candidate spar stock and installed length supersede the provisional linear rate when the candidate supplies them. The mass model uses verified spar axes for distributed inertia. Catalog and equipment masses are located at their workbook stations.

The starting avionics allowance is 1–4 W, expected 2 W. The endurance calculation applies a provisional 80% study reserve multiplier to catalog usable energy. P1 uses first-section stall speed. The designer confirms the formula and worked example before candidate ranking. Use the FW-2 solver authority recorded in the plan and solver spike. Carry the model and cold-pack limitations beside run verdicts.

## FW-3 and later evidence

Record candidate predictions and results here, followed by the selected CG window, elevon trim, main-wing span-loading exponent and the sign of yaw due to elevon roll. Enter CFD results, as-built measured masses, the flown CG and observed trim and handling when available.
