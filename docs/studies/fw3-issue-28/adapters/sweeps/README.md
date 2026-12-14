# Additional solver sweeps on measured wings

## FX 63-137 at Re 80,000 and 100,000

The true-size CHK-STD-1 wing uses the [Appendix A coordinates](../../cfd/fx63137-ananda-coordinates.csv), 88.9 mm chord, 355.6 mm span and a pitch datum at x=22.225 mm, y=z=0. Each sweep covers −4° to 20° by 2°. The primary attached comparison uses 0°, 2°, 4°, 6° and 8°. Angles above 8° exercise the solver and polar models. These are retrospective predictions. They use the same solver setup as the [4° comparison](../followup/README.md), with zero sideslip, no control deflection and no model changes fitted to the observed curves. [Physical reference and branch data](../../tunnel/README.md)

Of 208 attempts, 79 of 80 primary attached points passed the applicable numerical and coverage checks. Re 100,000 MachUpX linear at 0° returned minimum NeuralFoil confidence 0.403 and is diagnostic only. Of 96 stress points, 49 passed, 34 were diagnostic only and 13 MachUpX nonlinear attempts refused to converge. The remaining 32 low-angle points include three diagnostic-only MachUpX cases. All 26 thick flow5-XFOIL operating points received positive interpolated profile drag on all 56 strips. The 2-D table uses the same six Reynolds knots and −8° to 15° XFOIL range as at 4°, and preserves the original missing 2-D points. The native viscous loop remains off. [FX predictions](ananda-predictions.csv) · [Projected wind-lift strips](ananda-strips.csv.gz) · [XFOIL coverage](ananda-flow5-xfoil.json)

VSM rib uses its original relaxed nonlinear circulation solve. Ascending and descending tracks begin at zero circulation at their respective endpoints and carry the previous converged circulation. MachUpX uses the study's explicit-coordinate patch and native swept-section corrections. Linear and nonlinear independent cases solve each angle from the native linear stage. The nonlinear ascending and descending tracks seed from the preceding successful circulation and use a fresh linear guess after a refusal. These paths measure sensitivity to numerical initialization, with no physical time-history model. Flow5 loads at each angle come from independent fixed-speed potential solves. The independent tracks can be compared to both observed directions. [MachUpX convergence logs and native flow5 outputs](native-logs-and-inputs.zip)

## TN 2284 at 0°, 35° and 45° sweep

The adapter reads the published-planform approximations frozen in the tunnel chapter, with nominal Reynolds numbers 1.49, 1.82 and 1.99 million. It uses the study's projected streamwise NACA 64(1)-212 profile, the published area/span/MAC and the corrected area-weighted quarter-chord moment datum. The same five angles (−2°, 0°, 2°, 4°, 6°) ran at each sweep. VSM and MachUpX share a 21-node log-spaced polar table from Re 35,000 to 4.5 million to cover the larger pressures on this wing. The NeuralFoil model, transition inputs and angle grid are the same as the earlier runs. All adapters use the frozen B19 study air properties and set speed by published chord Reynolds number. The comparison uses nondimensional coefficients at matched Re. Flow5 interpolates all 10 frozen planform rows and runs its thin and thick inviscid methods. [Frozen geometry and pitch datum](../../tunnel/README.md) · [TN 2284 primary source](https://ntrs.nasa.gov/api/citations/19930082940/downloads/19930082940.pdf)

Of 120 attempts, 79 passed, 36 are diagnostic only and five have no operating point. All ten VSM +45° results are diagnostic because the native geometry check flags a reversal of the lifting line near the rounded tip. The native solver nevertheless returned forces and finite residuals, which are retained. Flow5 thick +45° refused the four smallest tip elements at its native 1 μm vortex core. The minimum width was 39.3 μm and the native precheck requires 50 core radii. Thin flow5 produced all five points in each of the three planforms. MachUpX produced 40 clean and 20 diagnostic-only results with the VSM confidence floor shared at 0.50. The flow5 drag coefficients are inviscid. The 45° results are retrospective and carry no independent blind-holdout claim for these adapters. [NACA predictions](naca-predictions.csv) · [Projected wind-lift strips](naca-strips.csv.gz) · [Rounded-tip diagnostics and native meshes](native-logs-and-inputs.zip)

## Status and timing

`status=ok` denotes a usable solve under the adapter's numerical and coverage rules. A `diagnostic_only` row retains a numerical solution whose final polar coverage, confidence or geometry triggered a screen. Failure and missing operating-point rows remain in the requested coverage count. Predicted drag kind is explicit in each row. Total flow5 drag requires finite positive XFOIL profile drag on every expected strip and a log free of applicable interpolation or range warnings. Partial rows retain the native lift and moment when available and leave the comparison CD blank. The `left_m` and `right_m` edges are projected spanwise strip bounds. The `lift_N` field is wind-axis force. `bref_m` is the published nominal span and `projected_span_m` is the modeled bound. Keep the separate magnitudes when interpolating at physical tunnel stations.

| Data set | VSM batch sum | MachUpX batch sum | flow5 batch sum |
|---|---:|---:|---:|
| FX both Reynolds numbers | 8.42 s / 52 attempts | 8.82 s / 104 | 10.81 s / 52 |
| NACA three planforms | 4.39 s / 30 attempts | 16.79 s / 60 | 10.34 s / 30 |

All runs used a single worker. The Python per-point `elapsed_s` includes solving and section diagnostics. Its batch timer includes probe initialization and excludes table precomputation, module import and process launch. The first VSM batch includes one-time compiled-kernel costs. The flow5 batch timer includes input generation, process launch, 2-D XFOIL where used, and export. `batch_elapsed_s` repeats a batch time, with blank per-angle elapsed for flow5. The totals mix different branch counts and coverage. [FX timings](ananda-batches.csv) · [NACA timings](naca-batches.csv)

## Replay

Use the [pinned adapter environment](../README.md#replay) and a fresh output directory. The Windows release and patched MachUpX are the same as the 4° tests.

    $env:PYTHONPATH = '.;src;tools/aero29/adapters'
    & $py tools/aero29/adapters/run_tunnel.py ananda --study docs/studies/fw3-issue-28 --flow5 $flow5 --output .aero29-fx-sweep
    & $py tools/aero29/adapters/run_tunnel.py naca --study docs/studies/fw3-issue-28 --flow5 $flow5 --output .aero29-naca-sweep

To reduce the archived native FX runs in place of launching flow5, extract `fx-broad-run` from the raw archive and pass it to `--ananda-flow5-raw` instead of `--flow5`.
