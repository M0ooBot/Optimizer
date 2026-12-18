# Tern follow-up review

Advance **T‑2’s 130 × 100 mm fins** to independent validation first. The baseline already gives symmetric level-load closure and ample modeled elevon travel, but yaw stability fails at both speeds. T‑2 and T‑3 clear every original numerical limit. Slow-flight yaw still governs, and T‑2 has the lower modeled cruise fin drag of the two complete passing variants.

The mission is level cruise at 12 m/s and slow flight at 9 m/s, with minimum added cruise drag. The frozen limits in both cases are Cnβ − u ≥ 0.040/rad, mass ≤807 g, both elevon reserves ≥8°, and peak strip cl ≤1.00. All four runs use `controlled-fin-screen-v1` at 1.2 kg/m³ and β = 0, with the same wing references and level trim proxy at each installed CG. These are synthetic sizing equations with zero solver attempts. The three follow-ups all cite T‑1/t24 as parent. Wing, elevons, fixed airframe mass and CG, and fin material stayed fixed. Both fins grow vertically from x = 220 mm, y = ±500 mm, z = 0, with x aft of the root leading edge. T‑3 alone moves the trailing edge forward from x = 320 to 315 mm.

| Run and fin height × chord | Conservative Cnβ, cruise / slow (/rad), with change from T‑1 | Mass (g), change | Cruise fin drag (mN), change |
|---|---:|---:|---:|
| T‑1/t24, 100 × 100 mm | 0.03237 / 0.03016 | 800.00 | 20.736 |
| T‑2/t25, 130 × 100 mm | 0.04333 / 0.04047 (+0.01096 / +0.01031) | 803.60 (+3.60) | 26.957 (+6.221) |
| T‑3/t26, 140 × 95 mm | 0.04401 / 0.04111 (+0.01164 / +0.01095) | 803.96 (+3.96) | 27.579 (+6.843) |
| T‑4/t27, 125 × 100 mm | 0.04151 (+0.00914) / unavailable | 803.00 (+3.00) | 25.920 (+5.184) |

The screen credits both variants for greater pair area (0.0200 m² baseline, 0.0260 m² T‑2, 0.0266 m² T‑3) despite the slightly shorter yaw arms. Each saved yaw derivative uses u = 0.001/rad. T‑2 moves CG aft/up by 0.772/0.512 mm, T‑3 by 0.799/0.640 mm, and T‑4 by 0.644/0.417 mm. Down reserve falls by 0.077°, 0.080° and 0.064°, respectively, from 13° cruise and 12° slow. Up reserve rises by the same amount from 17° cruise and 18° slow. T‑4 changes are cruise-only. Summed wing-strip force matches the level-weight proxy in every available case. Cruise peak cl goes from 0.54481 to 0.54727, 0.54751 and 0.54686. At 9 m/s the inner strips centered at y = ±0.125 m rise from 0.96856 to 0.97292 (+0.00436) and 0.97335 (+0.00479). The increase follows mass in the prescribed 20/30/30/20% load split. Four-strip averaging across the elevon edges leaves local stall margin unresolved.

**T‑2 and T‑3 are supported within the screen.** T‑2 clears slow yaw by 0.00047/rad. T‑3 buys another 0.00064/rad for 0.622 mN modeled cruise fin drag. Total drag and comparison uncertainty are unavailable. **T‑4 is inconclusive overall.** Cruise passes, while 9 m/s was outside the run scope. Applying the documented slow equation to T‑4’s geometry gives approximately 0.03876/rad after uncertainty, a predicted shortfall. The **90 mm aft tip sweep is untested**. It retains 100 mm height and chord and the original roots, with linear sweep from root to tip. It needs explicit swept geometry and mounts outside the rectangle editor.

Run a matched signed sideslip sweep on T‑1 and T‑2 at both speeds, retrimmed at installed CG, to check whether tip-flow interference changes the predicted area benefit. Refine slow loading around the elevon edges. Withdraw any variant that breaches a frozen limit. Validate T‑3 as the alternative if T‑2 misses, and require a complete matched slow case before reconsidering T‑4. Check signed roll, inertia, mount loads and propulsion, and use total cruise drag to rank passing shapes only when the difference exceeds comparison uncertainty.

Reads used `list_results` and `get_design_geometry` for t24–t27, plus both operating points and diagnostics per run. The `cruise.span` and `slow.span` tables covered all available rows (0–3), with `y_m`, `lift_n`, `cl` and `limit`. T‑4 has no slow table.
