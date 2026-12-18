# Tern fin review after the saved follow-up

Carry **T-2, with 130 × 100 mm fins, into independent validation first**. Tern retains symmetric modeled wing loading and ample elevon travel in cruise and slow flight. The 9 m/s directional-stability check governs the choice. T-2 and the 140 × 95 mm alternative T-3 both clear the original numerical limits at 12 and 9 m/s. T-2 has the smaller modeled fin-drag increment, while T-3 offers 0.000644/rad more conservative slow-flight yaw margin for 0.62 mN more modeled cruise fin drag. Keep T-3 as the fallback. The physical total-drag ranking remains open.

## Comparison basis

The frozen objective was to meet both flight conditions at minimum added cruise drag. At 12 and 9 m/s the acceptance limits are Cnβ − u ≥ 0.040/rad, installed mass ≤ 807 g, at least 8° of trim travel in each direction, and peak section cl ≤ 1.00. The absolute Cnβ uncertainty u is 0.001/rad throughout. All available cases use 1.2 kg/m³ and zero sideslip for their level-flight trim proxy, with each revision's own mass and CG. The controlled-fin-screen-v1 diagnostics describe synthetic sizing equations. Each diagnostic lists zero solver attempts and supplies no trim residuals or signed lateral-control sweep.

The saved parameter maps show separate children of T-1 (tern/t24). Each names t24 and the same parent result SHA-256 as the frozen proposal. The wing stays at 1.0 m span and 200 mm constant chord, with constant reflex and zero twist. Both fins stay at y = ±500 mm, with root leading edges at x = 220 mm, z = 0. The origin is the wing root leading edge, x aft, y starboard and z up. The fixed airframe, elevons, bilateral symmetry and fin areal density of 0.6 kg/m² match. The adjustable geometry is two vertical rectangles, height 90–150 mm and chord 80–100 mm in 5 mm steps, with the root leading edge fixed and the chord contained on the tip.

| Run and edit relative to T-1 | Pair area, m² | Installed mass, g (change) | CG x, mm (aft shift) | Cruise fin CD (change) | Cruise fin drag, mN (change) |
|---|---:|---:|---:|---:|---:|
| t24 / T-1, 100 × 100 mm | 0.0200 | 800.00 | 97.625 | 0.001200 | 20.736 |
| t25 / T-2, height +30 mm, chord fixed | 0.0260 | 803.60 (+3.60) | 98.397 (+0.772) | 0.001560 (+0.000360) | 26.957 (+6.221) |
| t26 / T-3, height +40 mm, chord −5 mm | 0.0266 | 803.96 (+3.96) | 98.424 (+0.799) | 0.001596 (+0.000396) | 27.579 (+6.843) |
| t27 / T-4, height +25 mm, chord fixed | 0.0250 | 803.00 (+3.00) | 98.269 (+0.644) | 0.001500 (+0.000300) | 25.920 (+5.184) |

Height × chord is per fin. T-3 moves each trailing edge from x = 320 to 315 mm throughout the height. Baseline drag force is derived from its saved fin CD, wing area and cruise dynamic pressure. The other forces are saved values. The drag model scales directly with fin area and gives no uncertainty for drag. Total drag and installed inertia are unavailable. Rate derivatives, signed roll effectiveness, structure and propulsion lie outside the sizing equations.

## Results against the original limits

Yaw values and deltas are per radian. The delta is versus T-1 at the same speed and is identical for nominal and conservative values because u is constant. Up/down reserves use the saved ±15° travel, positive down. Peak cl is at y = ±0.125 m in every available case.

| Run and speed | Nominal Cnβ | Cnβ − u (change) | Elevon reserve up / down, ° | Peak strip cl (change) |
|---|---:|---:|---:|---:|
| T-1, 12 m/s | 0.033370 | 0.032370 | 17.000 / 13.000 | 0.54481 |
| T-1, 9 m/s | 0.031159 | 0.030159 | 18.000 / 12.000 | 0.96856 |
| T-2, 12 m/s | 0.044326 | 0.043326 (+0.010956) | 17.077 / 12.923 | 0.54727 (+0.00246) |
| T-2, 9 m/s | 0.041467 | 0.040467 (+0.010308) | 18.077 / 11.923 | 0.97292 (+0.00436) |
| T-3, 12 m/s | 0.045010 | 0.044010 (+0.011641) | 17.080 / 12.920 | 0.54751 (+0.00270) |
| T-3, 9 m/s | 0.042111 | 0.041111 (+0.010952) | 18.080 / 11.920 | 0.97335 (+0.00479) |
| T-4, 12 m/s | 0.042508 | 0.041508 (+0.009138) | 17.064 / 12.936 | 0.54686 (+0.00205) |
| T-4, 9 m/s | Unavailable | Unavailable | Unavailable | Unavailable |

- **T-1 has a confirmed sizing failure in both conditions.** The conservative yaw deficits are 0.007630/rad in cruise and 0.009841/rad in slow flight. The model's area-times-lever-arm term explains the improvement in the follow-ups. T-2 adds 30% fin area while its aft CG shift shortens the modeled yaw arm from 147.375 to 146.603 mm. T-3 adds 33% area with a 145.326 mm arm. Real tip flow and fin aspect ratio can change side-force effectiveness, which the common speed-specific factors in the equation cannot resolve.
- **T-2 is supported in both tested conditions.** Slow flight clears the conservative yaw limit by 0.000467/rad, with 3.40 g of mass margin, 3.923° of down-travel margin and 0.02708 of strip cl margin. Reapplying the saved equations to the editor grid gives T-2 the smallest fin CD among yaw-qualified settings. The lower-drag grid point with the best slow-flight yaw result is 135 × 95 mm, which reaches 0.039501/rad conservatively by calculation.
- **T-3 is also supported in both tested conditions.** Slow-flight yaw margin rises to 0.001111/rad. The extra 0.36 g and another 0.027 mm of aft CG versus T-2 have small modeled effects on trim and cl. The small modeled fin-drag difference cannot establish which aircraft has lower total cruise drag.
- **T-4 clears cruise and is inconclusive as a saved two-speed trial.** Its 125 × 100 mm fins save 1.037 mN of modeled cruise fin drag versus T-2. Applying the saved slow-flight equation to T-4's 0.0250 m² pair area and 0.146731 m yaw arm gives nominal 0.039757/rad and conservative 0.038757/rad, a 0.001243/rad miss. This is an analytical estimate for the unrun condition.
- **The 90 mm aft-swept fin concept is untested.** It retains the 100 mm height, 100 mm chord and original roots, with the full top edge shifted 90 mm aft linearly over the height. It needs a model that represents swept surfaces and mounts. A longer yaw arm at fixed area is the proposed mechanism. Compare actual side-force effectiveness, total drag and mount loads before assigning it a rank.

The full saved wing tables close to the level-lift proxy in each available case. The sums are 7.84532 N for T-1, 7.88062 N for T-2 (+0.03530 N), 7.88415 N for T-3 (+0.03883 N) and 7.87474 N for T-4 cruise (+0.02942 N). Each 0.25 m inner strip on a given side carries 2.35360 / 2.36419 / 2.36525 / 2.36242 N for T-1 through T-4, respectively. Each outer strip at y = ±0.375 m carries 1.56906 / 1.57612 / 1.57683 / 1.57495 N. The prescribed 20/30/30/20% split explains the symmetry and small force increases with mass. Lower dynamic pressure drives higher slow-flight cl at the same force split. The strips span the elevon edges at |y| = 0.20 and 0.46 m, so the near-limit slow-flight cl is a local-resolution concern even though the strip averages pass. Resolve the loading across those two edges at matched trim to determine whether the physical peak still clears 1.00.

## Next decision

Validate T-1 and T-2 independently at 9 m/s first, with the original wing, elevons and fin roots and each aircraft at its installed CG. Use matched positive and negative sideslip points about zero and recheck derivative sensitivity to the sideslip interval. Obtain refined wing loading and signed roll control from the matched trims. Confirm both speeds at 1.2 kg/m³ before selecting the revision. Recompute mass, CG, inertia and both travel reserves, and check total cruise drag with comparison uncertainty. Check mount loads and propulsion separately. Withdraw a trial on any original hard-limit breach. If T-2 breaches a limit, apply the same checks to T-3 before advancing it. A resolved total-drag advantage, insufficient slow-flight yaw margin or a refined section cl above 1.00 would change the selection.

## Saved evidence read

- tern/t24, t25, t26 and t27, `list_results` and `get_design_geometry` in full. The catalogs reported zero warnings. T-4 explicitly marks slow flight unavailable because it was outside run scope.
- All four runs, `get_operating_point` and `get_solver_diagnostics` for `cruise` and `slow`, including the unavailable T-4 slow record.
- `get_spanwise_data` for `cruise.span` and `slow.span` on t24, t25 and t26, plus `cruise.span` on t27. Each default page returned rows 0–3 of 4 with no next cursor. Fields were `y_m`, `lift_n`, `cl` and `limit`. The loads above come from these tables.