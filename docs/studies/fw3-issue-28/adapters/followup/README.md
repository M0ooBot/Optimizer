# B19 centre and measured-wing follow-up

## Bare B19 at 4°

Preserving all 128 frozen centre sections reduced the maximum reconstructed centre quarter-chord error from 11.00 to 0.974 mm and the maximum centre chord error from 15.42 mm to below 0.001 mm. A coarse-geometry control used the same 135 total section rows and the same projected strip bounds as the restored-centre run. Their bounds agree within 2×10⁻¹³ m. Both native flow5 meshes report 2,304 triangular elements. Changing the centre geometry on that grid shifted total lift by −0.0131 N and the share inside ±150 mm by −0.023 percentage points. The earlier comparison with only the same total strip count shifted the share by −1.66 points. The full-centre grid puts more strips inboard than the original 11-row grid. [Geometry audit](flow5-centre-geometry-summary.csv) · [Native strip loads](flow5-centre-strips.csv)

| Thin inviscid flow5 geometry | Rows | Lift N | Within ±150 mm | CL | CD | Cm |
|---|---:|---:|---:|---:|---:|---:|
| Original 11 shape stations, 144 strips per half | 11 | 2.3765 | 48.9631% | 0.16873 | 0.0031285 | −0.13705 |
| Original geometry interpolated to the full-centre strip grid | 135 | 2.4801 | 47.3265% | 0.17608 | 0.0032618 | −0.15544 |
| Full frozen centre rows on the same grid | 135 | 2.4670 | 47.3032% | 0.17515 | 0.0032257 | −0.15491 |

All three runs use four chord panels and 144 span strips per side. The outer geometry anchors are the same. Flow5 uses its section convention for effective quarter-chord height, leaving a maximum reconstructed 5.44 mm quarter-chord deviation near the wing tip in both geometry variants. The 0.0031–0.0033 N strip closure residual stays visible in the case table. The matched-grid result supports a modest centre-geometry effect at this fixed setting. [Case settings and force closure](flow5-centre-cases.csv)

**VSM elevon sign.** Neutral and +1° symmetric commands each started at zero circulation and followed 0°→2°→4°, reusing their own previous circulation. The neutral solve at 4° gave 2.41338 N and My = −0.69312 N·m. The +1° solve gave 2.62875 N and My = −0.76488 N·m. The same-seed comparison gives +0.21537 N lift and −0.07176 N·m pitch about the datum, consistent with positive trailing-edge-down command. Both 4° cases passed the final table and confidence screens. [Both tracks and final coverage](vsm-same-seed.csv)

## Measured Ananda AR4 wing at 4°

The retrospective runs use the CHK-STD-1 geometry in thesis Table 5.1, with 88.9 mm chord, 355.6 mm span, 0.03161284 m² area, nominal quarter-chord pitching datum and Appendix A profile with its finite trailing edge. The angles and reference coefficients are those of the corrected tunnel data. The comparison holds the solver settings fixed and sets nominal chord Reynolds numbers to 80,000 and 100,000. The corresponding simulation speeds are 13.7961 and 17.2451 m/s using ν = 1.53308814 × 10⁻⁵ m²/s. These runs omit the tunnel walls and sting and compare nondimensional coefficients. The 80k and 100k values are the 4° interpolations of thesis runs 0433aj and 0434aj from Appendices B and C. The tunnel chapter cross-checks both runs against the conference curves. Tunnel branches remain separate in the scorecard. Each solver contributes a single prediction at each Reynolds number. [Thesis record and appendices](https://hdl.handle.net/2142/42319) · [Conference paper, Figures 5–7](https://m-selig.ae.illinois.edu/pubs/AnandaSukumarSelig-2012-AIAA-2012-3026.pdf#page=7) · [Numeric 4° cross-check](../../tunnel/ananda-4deg-numeric-crosscheck.csv) · [Reference data and uncertainty](../../tunnel/README.md)

| 4° result | Re 80k CL | CD | Cm | Re 100k CL | CD | Cm |
|---|---:|---:|---:|---:|---:|---:|
| Tunnel ascending | 0.5351 | 0.08551 | −0.13421 | 0.7107 | 0.07912 | −0.14254 |
| Tunnel descending | 0.5298 | 0.08496 | −0.13394 | 0.7152 | 0.07780 | −0.15058 |
| VSM nonlinear rib | 0.6477 | 0.06814 | −0.18131 | 0.7182 | 0.06736 | −0.19779 |
| Patched MachUpX nonlinear | 0.7315 | 0.07805 | −0.18061 | 0.8126 | 0.07950 | −0.19714 |
| Patched MachUpX linear | 0.7223 | 0.07679 | −0.18051 | 0.8064 | 0.07873 | −0.19688 |
| flow5 thin inviscid | 0.7626 |  | −0.17363 | 0.7626 |  | −0.17363 |
| flow5 thick with XFOIL | 0.7813 | 0.09315 | −0.17520 | 0.7813 | 0.08285 | −0.17522 |

At Re 100k, VSM lift differs from the ascending and descending references by +0.0074 and +0.0030 CL. Nonlinear MachUpX drag differs by +0.00038 and +0.00170 CD. The thesis gives the uncertainty calculation in §3.9.2 for Re 90k at 5°. At 80k, all tested configurations overpredict lift. The smallest ascending error is +0.113 CL from VSM. All configurations predict a more nose-down moment than measured at both Reynolds numbers. Ascending tunnel CL rises by 0.175 from Re 80k to 100k. VSM and nonlinear MachUpX give rises of 0.070 and 0.081. The flow5 viscous interpolation is uncoupled from the potential-flow lift solution. The thin inviscid run supplies an induced-drag coefficient of 0.04743 at both Reynolds numbers. The total-drag comparison leaves its CD and error cells blank. The reference therefore tests the transition-sensitive lift change and the different force and moment errors with independent physical evidence. [Signed errors for both branches](ananda-comparison.csv)

VSM uses 32 strips per half and its 0°→2°→4° continuation. MachUpX uses the preceding study's patched explicit quarter-chord and 32 strips per half. The nonlinear solve starts from a fresh linear guess. Both use the same NeuralFoil table settings. Their final 4° minimum section confidence exceeds 0.83 and their strip sums close to roundoff. Flow5 uses 28 strips per half and eight chord panels. The thick XFOIL run adds a 65,000 Reynolds sample to put 80,000 inside the tabulated range and retains the earlier Reynolds knots and transition settings. Native XFOIL returned 271 of 282 section points. All 56 strips at 4° received positive viscous profile drag, with zero logged interpolation failures. Flow5 strip closure is 0.012–0.019 N. [Solver cases and coverage](ananda-solves.csv) · [Native XFOIL logs and gaps](ananda-coverage.json) · [Raw inputs and outputs](solver-raw.zip)

## Replay

Use the isolated [adapter environment](../README.md#replay). The PowerShell examples assume `$py` is that Python executable, `$bundle` is the verified B19 bundle and `$flow5` is the pinned release executable. Run one process at a time.

    & $py tools/aero29/adapters/followup.py --bundle $bundle --study-inputs docs/studies/fw3-issue-28 --flow5 $flow5 --output .aero29-followup
    & $py tools/aero29/adapters/flow5_probe.py --case b19-bare --bundle $bundle --exe $flow5 --output .aero29-flow-coarse-c4 --variants thin-inviscid --span-panels-half 144 --chord-panels 4 --alpha-range 4 4 1
    & $py tools/aero29/adapters/flow5_probe.py --case b19-bare --bundle $bundle --exe $flow5 --output .aero29-flow-coarse-dense-grid-c4 --variants thin-inviscid --span-panels-half 144 --chord-panels 4 --alpha-range 4 4 1 --coarse-centre-on-dense-grid
    & $py tools/aero29/adapters/flow5_probe.py --case b19-bare --bundle $bundle --exe $flow5 --output .aero29-flow-dense-c4 --variants thin-inviscid --span-panels-half 144 --chord-panels 4 --alpha-range 4 4 1 --full-centre-rows
    & $py tools/aero29/adapters/reduce_flow5.py .aero29-flow-coarse-c4 .aero29-flow-coarse-dense-grid-c4 .aero29-flow-dense-c4 --output .aero29-flow-centre

Re-score the saved Ananda solves against the indexed tunnel references without launching a solver.

    & $py tools/aero29/adapters/followup.py --study-inputs docs/studies/fw3-issue-28 --ananda-solves docs/studies/fw3-issue-28/adapters/followup/ananda-solves.csv --output .aero29-followup
