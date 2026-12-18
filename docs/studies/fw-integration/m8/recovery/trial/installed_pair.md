# Installed B06 washout comparison review

FW1B-TRY-1218-K7, independent offline review of A's public evidence at `91be7259`. The 2.5° `b06` parent is run `fw_routine-20da0add3f314b86850fdcdc79140686`. The 3.5° `b06m7` edit is run `fw_routine-59b8a7d333dd4d1a96ae6467e84097c9`. Both used `fw-successor-routine-v1` and `stock-direct-v2`. Their result, plan, mission, candidate and geometry-definition digests differ. The mission, candidate and section digests agree with the approved preview and export pins. Both use the same installed model package, configuration and AVL digest. The replay checks the compact comparison and checker bytes against the scope receipt, matches both saved index identities, and reads the separately hashed 159 case projections per arm. The compare and verify receipts record zero original and unit waits and separate terminal and closure digests.

I reconstructed 138 pairs by physical condition, including battery station, atmosphere, speed, power mode and signed pitch setting. The four non-operating roles and 17 CG grid roles remain unmatched per arm. Both grids use the same logical IDs at different battery stations. At matched conditions the revised mass, installed CG, inertia and reference geometry remain visible. For warm expected level cruise, mass falls from 0.814642 to 0.813561 kg and pack-forward CG x moves from 0.238246 to 0.238005 m.

| Quantity | Edit minus parent |
| --- | --- |
| Outer 40% main-wing lift share across 24 cruise pairs | −0.704779 to −0.426564 percentage points at each design's own trim. The extrema are design-low level pack aft and warm-high off pack forward. |
| Integrated lift in the same common-span region | Main-wing lift increases by 0.060133–0.068787 N and outer-region lift decreases by 0.009433–0.013072 N in all 24 pairs. |
| Warm expected level cruise, pack forward / aft | Main-wing lift rises 0.061606 / 0.061514 N and outer lift falls 0.011266 / 0.011394 N. The outer shares fall 0.523975 / 0.540427 points and modeled electrical input rises 0.329584 / 0.369530 W. |
| Supported symmetric trim | All 64 pairs increase by 0.554760–0.689980°. The formal W3 governor remains warm expected initial launch off. Its trim rises from 18.28510° to 18.84085° and its worst margin falls from −13.61843° to −14.17418°. |
| Supported modeled electrical input | 32 of 42 pairs increase and 10 tie. The largest increase is 0.751692 W at `warm-high.fast.level`. |
| Signed roll at compatible bases | The 44 non-bracketing shortfalls improve by 0.004865–0.012866° equivalent command and all still fail. Both high-pitch OFF signs at 8 m/s lose 1.1115° of empty-interval width, reaching −1.6817°. |
| Signed roll at changed bases | Both high-pitch LEVEL signs at 8 m/s change from −6.967208° equivalent command shortfall to −0.13958° empty-interval width. Both deltas stay unavailable. The number of settings sampled by AVL falls from 46 to 44 of the 48 declared settings. |

Each arm carries 13 run warnings. Twenty paired launch rows lack supported pitch and power observations. At `design-high.launch.initial.level` the retained 19.77053° parent and 5° edit commands are unsupported trial endpoints. The parent lacks matched strip profile drag and the edit reaches an attached-flow or combined-command bound. Both pitch and power deltas remain empty. The W4 governor's reported left high edge has the same mixed-travel margin as the right high edge, with both signs tied in the saved per-surface rows.

The evidence supports retaining the 2.5° reference. The 3.5° edit reduces outer lift while increasing modeled trim and power costs and tightening high-pitch differential travel. The uncut installation retains the motor at `[0.3687, 0, 0.016]` m and thrust point and 254 mm disc at `[0.401, 0, 0.016]` m. The root axial screen records possible motor overlap and disc separation at the root. W9 remains open for the final CAD motor and disc cutouts and 15 mm post-cut disc clearance.

[Replay](installed_pair.py) checks the compact endpoints and the independent checker's integrated force readback. The full atmosphere and reference axes come from A's comparison conditions. The compact records support recomputing force ratios, signed empty width, coverage and deltas. Native reintegration, non-bracketing slope reconstruction, original scope process records and browser readback require their separate evidence. Timing and formal qualification remain separate.

Run the offline replay and [nine regression checks](test_installed_pair.py) from the B worktree root.

```powershell
python -B docs/studies/fw-integration/m8/recovery/trial/installed_pair.py
python -B -m unittest discover -s docs/studies/fw-integration/m8/recovery/trial -p test_installed_pair.py
```
