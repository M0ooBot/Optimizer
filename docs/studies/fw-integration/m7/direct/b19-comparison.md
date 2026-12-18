# B19 installed routine and frozen M5 controls

The uninterrupted installed-wheel run `fw_routine-0f04552c56704bebb3a7d23a98ee0b60` completed under `fw-successor-routine-v1` and `stock-direct-v1`. Its saved result SHA-256 is `54c154c16288e9915b44bed2d53b7d6aa7ba4b5c7cec7f0156e7cfe507ac0c9d` and its plan fingerprint is `4207a0c04bf336a9b07c06548d7c0ef45412073abe62295353622e43137346ea`. The offline comparison uses the signed case settings, atmosphere, mass, speed, CG and battery station to reconcile all 147 mission rows in each arm. The historical `cold` cases match the M7 `design` atmosphere at 273.15 K and 99,535.9563 Pa. The published IDs remain distinct. [Public request](../workflow/requests/b19-screen.json), [frozen M5 controls](../../m5/README.md), [case-by-case comparison](b19-comparison.json)

## Numerical evidence and decisions

- M5 direct and M7 direct agree on all case support and assessment dispositions and all eight shared requirement assessments. W2 stays marginal and W3, W4, W5, W7, W9, W10 and P1 stay unresolved. The W2, W3 and W4 governing cases match after joining the atmosphere. There are 821 measurements within the specified tolerances, 1,095 finite comparisons with no specified tolerance and zero missing or incompatible metrics. The maximum absolute differences include 0.00233° angle of attack, 0.0001513 N lift and 0.0001734 W electrical power.
- Both direct arms retain 48 signed roll rows and 48 finite diagnostic margins, with 12 rows where parent support leaves authority unresolved. The governing supported setting for W5 is `warm-expected.launch.initial.off.roll.minus.low`, with 2.63962° travel margin in both direct arms. W5 as a whole remains unresolved. M5 reduced preserves the eight shared decisions but changes 36 roll row support descriptions, has 12 direct margins and lacks direct parent lift for 36 estimates. Both comparisons with the reduced arm record those missing values explicitly.
- The comparison reconstructs installed thrust force and moment about the actual CG and checks them against the saved native force and moment balance. M7 keeps the inviscid AVL inputs and installed propulsion in separate fields. The M5 native records carry historical power-off metadata for 38 positive-thrust states, and the equivalent installed thrust comes from their enclosing state.
- The public M7 result accounts for 151 entries including geometry, VSM and two flow5 comparisons. It records 130 direct, 16 excluded launch combinations and five unresolved cases, with no cutoff omissions. VSM reproduces the M5 direct 8 m/s bare neutral diagnostic with four supported angles of nine and 17 in-process native calls. Physical stall and minimum controllable speed remain open.

## Work and receipt

| Measure | M5 direct | M7 stock direct | M5 powered and roll reduced |
| --- | ---: | ---: | ---: |
| AVL process starts and operating points | 273 | 275 | 106 |
| Direct evaluations | 96 | 96 | 68 |
| Electrical solves | 91 | 109 | 61 |
| Trim iterations | 516 | 516 | 300 |
| flow5 worker starts / points | 4 / 12 | 4 / 12 | 4 / 12 |
| Client final receipt (s) | 1,736.166 | 1,843.869 | 715.360 |

The two extra starts occur in `warm-expected.launch.established.full` and `design-expected.launch.established.full`. Each used three points in M7 and two in M5 direct. M7 started at 10° angle of attack and 5° elevator in both cases. M5 started from its corresponding power-off trim. All other matched cases have the same AVL start count as M5 direct. M7 counted zero process retries, one exact work reuse, 279 total native process starts and reaps, and 287 attempted and completed native operating points. The in-process VSM calls are recorded separately.

The M7 client observed geometry at 0.768 s, low speed at 10.000 s, first aerodynamic evidence at 37.554 s, provisional CG at 43.822 s, launch at 74.008 s, complete CG at 1,706.668 s and the committed progress notification at 1,837.040 s. The final response arrived at 1,843.869 s. The run missed the 90 s complete-CG and 300 s final receipt targets. These independent historical runs used different launch initialization, work counts and service timing boundaries.

## Saved reader observations

The installed reader reopened all 151 planned IDs and left the saved result bytes unchanged. `warm-expected.cruise.pack_forward.off` records zero installed thrust and 380 native strips. `warm-expected.cruise.pack_aft.level` records 0.547456 N installed thrust, 17.867258 W electrical power and 380 strips. Native strip forces and lift have units of N and strip geometry has units of m. Both cases expose checksum-verified native command artifacts. The negative low-edge signed roll row also exposes the retained native probe commands. The `low-speed.vsm` curve keeps all nine angles with partial support.

The readback exposes two high stability warnings on `warm-high.cruise.pack_aft.off`. The W6 directional derivative is 0.022334 rad⁻¹ against 0.04 rad⁻¹, and the W12 Dutch-roll damping ratio is 0.0181194 against 0.08. Geometry retains the uncut installation, with the motor at x = 394.7 mm and the thrust point and nominal zero-thickness disc at x = 427.0 mm. The root-chord axial check records possible overlap for both the motor and disc. The `final_cad_clearance_pending` warning keeps W9 open for both cutouts and the final 15 mm disc clearance check.

Both flow5 checks use the same selected physical cases as M5 direct. Their high `flow5_pitch_discrepancy` warnings carry hypothetical residuals of −0.196697 N·m in cruise and −0.102034 N·m in climb. Both preserve the primary AVL assessments and remain within the axial tolerance. Each selected mission case has its own verified 96-row flow5 distribution and a matching native mesh hash. In this reader, the standalone `flow5.cruise` and `flow5.climb` entries have status `direct` but support `unavailable`. Read the linked distributions on `warm-expected.cruise.pack_aft.level` and `warm-expected.launch.initial.steady`.

## Replay

From the Optimizer root, point `CLIENT` at the B19 receipt directory to include client timing. This form requires the original absolute result path stamped in the response. Use a fresh `OUTPUT` path for either command.

```sh
PYTHONPATH=src:. "$PYTHON" -B tools/fw_m7_compare.py b19 "$CLIENT" "$OUTPUT"
```

For a relocated run, restore the [B19 run archive](../workflow/b19/archive/manifest.json) to a nonexistent `RESTORED` directory and pass its result index. Keep the restored objects with it so the comparison can verify the VSM evidence. The restored form has the saved service timings. The original client timings remain in the [client archive](b19-client.tar.gz).

```sh
ARCHIVE=docs/studies/fw-integration/m7/workflow/b19/archive
"$PYTHON" -B "$ARCHIVE/archive-tool.py" restore "$ARCHIVE" "$RESTORED"
RUN=fw_routine-0f04552c56704bebb3a7d23a98ee0b60
PYTHONPATH=src:. "$PYTHON" -B tools/fw_m7_compare.py b19 \
  "$RESTORED/designs/flying-wing-1/runs/$RUN/result.json" "$OUTPUT"
```

The [saved reader commands](../../../../FW_SAVED_READER.md) describe case-scoped inspection with the installed wheel. Use the case IDs above and select native artifact IDs and diagnostic series from `list_results`.
