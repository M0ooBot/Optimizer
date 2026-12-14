# M3 archived balance audit

Run the standard-library audit from the repository root after the benchmark has published its results.

```sh
python -m tools.fw_m3_balance_audit /path/to/expanded-cold /path/to/mesh-six /path/to/sensitivity-plus9 --json /tmp/balance.json
```

Each input is the directory containing `result.json.gz` and its indexed `evidence-*.zip` files. The CLI prints case counts, maximum accepted residuals by quantity and per-case discrepancies. The optional JSON carries the signed reconstructed residuals and support for each case, a count of native attempts with no derived capture, and the largest absolute error and its case ID for each measured check. A discrepancy causes exit code 1. A documented coverage gap or an unresolved physical result can have consistent evidence and still exit 0. Inspect the case support and assessment before using a number.

## What the audit reconstructs

- Read printed AVL body and wind totals, the native STRP and FSB tables and the signed roll command and rate in the command deck. Compute dynamic pressure from recorded density and speed, weight from mission mass with 9.80665 m/s², moments at the AVL reference and CG, and a separate force and moment sum from FSB using STRP areas and chords. Use the high-precision STRP reference dimensions and position. The body convention is forward, right and down. Installation and AVL station coordinates are aft, right and up.
- Use the frozen thrust axis, thrust point and delivered channel thrust to form the installed force and its cross product about the actual CG. Project thrust along and normal to the flight path. Compute axial force with the signed weight component and the reconstructed drag. Compute supported steady climb from speed and path angle and compare the signed target margin with the archived mission check.
- Use the raw STRP area and streamwise strip lift coefficient to verify the profile ledger and its 380 strip IDs. Where profile lookup yielded a matched coefficient, check confidence, local angle window and lift match. Multiply each available section drag coefficient by its strip area and dynamic pressure. Add the AVL Trefftz induced drag once for complete supported coverage. Keep unknown strip drag and the unsupported total blank. The represented wet strip area and AVL reference planform area serve different calculations.
- Recompute terminal and chemical battery power from current and voltages, pack loss from their difference, and check that useful thrust power at supported moving states fits within recorded electrical demand. Check the recorded electrical margins and nonnegative thrust. Static cases have a separate thrust-to-weight and thrust-moment check.
- At signed roll settings compare each native probe's helix and pitch, lift against the parent, and the balanced probe's rolling moment coefficient about the CG. Confirm that neutral roll moment opposes the imposed rate and check signed command travel against the physical stops. Recompute the common cap from eligible trim commands and bind each roll setting to the run’s W4 report, pitch band, helix target, and signed roster entry. For empty intervals, recompute the signed travel shortfall directly. For a no-bracket result, compare native endpoint moments and recompute the reported extrapolated margin using the printed neutral-probe control derivatives. A roll setting can demonstrate aerodynamic balance with a parent that has unresolved propulsion. The per-case assessment retains that limitation.

## Frozen bounds and interpretation

| Quantity | Absolute limit |
| --- | ---: |
| Supported longitudinal normal force | 0.003 N |
| Supported longitudinal pitch moment | 0.0003 N m |
| Supported level or steady axial force | 0.01 N |
| Requested versus delivered thrust | 0.015 N |
| Supported matched-roll lift | 0.002 N |
| Balanced roll coefficient | 0.00002 |
| Independent native force sum and axes check | 0.001 N |
| Independent native moment sum | 0.0001 N m |
| Printed state and command check | 0.0001 in the printed units |
| Difference between reconstructed and archived arithmetic | 0.00000001 in the quantity's units |

The physical and printed limits follow the [direct protocol](direct-protocol.md) and [mission protocol](mission-protocol.md). The final row is a round-trip arithmetic tolerance for archived floating-point values. It does not replace a physical acceptance threshold.

A power-off fixed-speed trim only promises normal and pitch balance. A supported fixed-path full-thrust point can have a nonzero signed axial surplus and gives no achieved climb rate. A powered level or steady state requires supported profile drag, electrical power and closure in all three longitudinal quantities. See the [mesh protocol](mesh-protocol.md) for paired chordwise sensitivity and timing. This audit checks each input separately and applies no mesh eligibility decision.

This procedure independently checks arithmetic against archived observations and the frozen B19 inputs. The AVL aerodynamics, NeuralFoil section lookup and installed propulsion model remain shared sources. The audit does not regenerate section polars, recompute propeller-table operating points, establish battery capacity, or validate aerodynamic, stall, handling or flight performance. It does not supply the profile and installation drag moments, propeller torque or slipstream omitted by the model. The mass and aerodynamic geometry are uncut. W9 remains open pending final CAD and the 15 mm disc-clearance check. W10 remains open under the mission protocol.
