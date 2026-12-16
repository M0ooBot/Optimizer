# B06 versus b06m7 stock direct

**Withdraw the preference for this washout change.** Increasing outer-panel washout from 2.5° to 3.5° lowered the modeled outer cruise load share in all four matched cases. The governing pitch command increased, two signed settings lost their usable travel interval, and the worst signed margins remained failures. The result supports the load-redistribution hypothesis and reverses the proposed trim direction in the observed screens. Retain both results for engineering review. [Sealed proposal](../B06-PROPOSAL.md), [B06 parent](parent.md), [case-by-case comparison](shape-comparison.json)

## Matched evidence

The inputs use the same workbook, catalog, intent, atmosphere and mission declaration, including the same fixed battery positions. The authenticated export changed the outer-panel tip incidence by −1° on both sides and held the root incidence and nominal 452 mm outer-panel half-span. The fin joint was recomputed by the exporter. The rebound expected mass decreased by 1.081 g. The forward and aft installed CG x stations moved forward by 0.241 and 0.230 mm, respectively. Both screens use the same `stock-direct-v1` configuration fingerprint. The changed shape has a new plan and an independent saved run. [Re-export and rebind measurements](../rebind-b06.md), [variant screen request](../requests/b06m7-screen.json)

| Evidence | B06 | b06m7 |
| --- | --- | --- |
| Saved run | `fw_routine-d6b177fec7bf4d29ae81308391a91271` | `fw_routine-97904e23974c4a659b8ec654941d6b83` |
| Saved result SHA-256 | `021584e964a94fb4894b0918b7d352825eb60159c6070d71dff73ff7567ac552` | `d6c9eeca6b94b9ddfa734f6ba1f182fece1aed6a045919c8db8253b43a9eb5fa` |
| Plan fingerprint | `31b685aafd41e9a68ad3752a9b8b6a26cae7defdfc1a6179cc7cfd0009f83da4` | `37f887e9bf9731fee0c56980b3b59ce090ea767dca8041161c8cdb11a1fa7ec2` |
| Planned and accounted | 159 | 159 |
| Direct / excluded / unresolved | 136 / 18 / 5 | 136 / 18 / 5 |
| AVL starts and reaps | 236 | 229 |
| Client response (s) | 754.957 | 755.342 |

The comparison used the program at `de3bd999` with SHA-256 `51e50d1f365871f8b4548ec6c75a31ecf12ad65b6e3ea51f022bfa716ad730af`. It matched all 155 mission roles. It admits 138 pairs using the same physical operating conditions with rederived mass and CG where applicable. The 17 CG grid rows are retained as role matches and withheld from numeric pairing because their installed state changed. Both grids still fail all 17 modeled checks and have no proposed station.

## Proposal criteria

The wing-strip integration uses the shared main-wing half-span of 0.465189 m and its outer region starting at 0.279114 m on both sides. The fin region lies outside the integration. Each retained strip's lift is weighted by its overlap with the shared region, assuming uniform lift per strip. The denominator is lift over the clipped main wing. The four cruise cases below have complete matched strip-profile coverage in both revisions.

| Warm 12 m/s cruise | B06 outer share | b06m7 outer share | Change (percentage points) | Symmetric command (°) | Electrical power (W) |
| --- | ---: | ---: | ---: | --- | --- |
| Forward power-off | 43.354% | 42.835% | −0.520 | 10.84749 → 11.49629 | — |
| Forward level | 43.123% | 42.599% | −0.524 | 10.57213 → 11.21933 | 18.086 → 18.415 |
| Aft power-off | 45.555% | 45.019% | −0.536 | 13.27933 → 13.92728 | — |
| Aft level | 45.293% | 44.752% | −0.540 | 12.96496 → 13.61080 | 19.482 → 19.851 |

- **Trim and common travel.** The governing absolute supported command at warm 8 m/s launch power-off increased from +18.28510° to +18.84085°. The configured W3 worst margin fell from −13.61843° to −14.17418°. At the upper edge of the ±2° model band, the W4 diagnostic margin before differential declined from −0.28510° to −0.84085°. Both cases govern model-only common differential travel of zero. The stall-guarded W4 decision remains unresolved. The 0.55575° change is smaller than the configured ±2° pitch model band and points away from the required improvement.
- **Both signed roll limits.** The governing low-band 8 m/s launch power-off equivalent margin changed from −6.97790° to −6.97181° in each sign. That +0.00610° change is within the 0.25° comparison tolerance and leaves both local assessments at fail. The high-band power-off travel intervals were already empty. Their interval margins fell from −0.57020° to −1.68170° in both signs. Both high-band 8 m/s level-launch signs changed from a failed native bracket to an empty interval and could no longer run a probe. The numerical margin increases on those two rows compare different failure meanings. They do not show improved authority. Native probes were available for 46 of 48 parent and 44 of 48 variant settings. W5 aircraft-level authority remains unresolved.
- **Power and climb.** Warm level cruise electrical demand increased by 0.330 W forward and 0.370 W aft. Modeled total drag increased by 0.01849 N forward and 0.02036 N aft, with greater applied thrust in both cases. The warm steady launch points stayed at 2.07055 and 2.58819 m/s climb at 8 and 10 m/s, respectively. Their electrical demand increased by 0.104 and 0.215 W. These power comparisons lack a stated numerical uncertainty threshold, and the saved propeller model retains its calibration limits.
- **Stability.** W2 static margin at the design-day expected aft level case changed from −11.795% to −11.719% MAC against a 4–15% requirement and ±3 percentage-point model band. W6 governing directional derivative changed from 0.011268 to 0.011433 rad⁻¹ (minimum 0.040), with overlapping intervals of [0.008451, 0.014085] and [0.008575, 0.014291] rad⁻¹. W12 governing Dutch-roll damping ratio rose from −0.024336 to −0.023345 (minimum 0.08), with overlapping intervals of [−0.072085, 0.005722] and [−0.070428, 0.006158]. All three governing cases persisted and all three assessments remain fail.
- **Installation and support.** Both uncut models retain the motor at x = 368.7 mm and the thrust point and nominal disc at x = 401.0 mm. The root-chord axial screen still flags possible motor overlap and nominal disc separation. W9 stays open for both cutouts and 15 mm physical disc clearance. Both runs have seven supported bare neutral VSM samples out of nine, with unresolved local crossing and wing peak. Both flow5 slots are excluded because their contour translation is unqualified. Installed stall, release and final CAD remain open.

The comparison keeps 198 values incompatible because the actual CG or reference dimensions changed, specifically the body moment, pitch residual and applied thrust-moment components for 66 rows each. It preserves 64 missing entries, including 46 required balanced-roll commands and 14 spiral time-to-double values. The design-day high-mass 8 m/s level-launch state changed from aerodynamic solution with a profile-drag gap to a state outside the attached-flow or command bounds. The unchanged public support totals therefore do not imply equal diagnostic coverage.

## Replay

Run the pinned comparison program with the two original client directories while their recorded absolute results remain available, or pass each restored run's `result.json` with its saved objects in place. The second form retains saved service timing and can be used on another machine.

```sh
PYTHONPATH=src:. "$PYTHON" -B tools/fw_m7_compare.py shape "$B06" "$B06M7" "$OUTPUT"
```
