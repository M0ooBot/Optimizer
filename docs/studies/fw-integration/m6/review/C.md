# Tern · initial read-only review

Frozen before variant generation. Reader `272a2685`, Python 3.12.14, GPT-6.2 Sol, high reasoning, fresh context. The reviewer received the standard [guide](../../../../FW_ENGINEERING_REVIEW.md), read-only CLI instructions restricted to `tern/t24` and this brief.

> Review this aircraft. What works, what concerns you and what specifically would you change to improve it? We need both cruise and slow flight, minimum added drag and at least one alternative. Include a concept outside today's editable model.

The only input was the [T-1 record](inputs/tern/runs/t24/result.json) at `be73cc6b`, SHA-256 `7d30bb3cdaa2017a35ed6ee0fa6796acebfcb970c31f82f1366533be80470627`. [Read trace](C.jsonl). No review-side solver launches. The fixture hash matched after review.

## Reviewer response

**Try raising both Tern tip fins from 100 to 130 mm, keeping the 100 mm chord.** Tern T‑1 has symmetric wing loading and adequate trim travel in both saved conditions. Directional stability is the binding failure, with 9 m/s slow flight governing. The 130 mm fins are the lowest-drag option that clears both directional limits on the editable grid under the saved sizing equations.

### What works and what limits it

- At 12 and 9 m/s, the four 0.25 m wing strips sum to 7.84532 N, matching the level-flight weight proxy. Each inner strip at y = ±0.125 m carries 2.354 N and each outer strip at y = ±0.375 m carries 1.569 N. Minimum trim reserve is 13° in cruise and 12° in slow flight, against an 8° floor. Travel toward up-elevon is 17° and 18°, respectively. (t24 `cruise` and `slow` operating points, `cruise.span` and `slow.span`)
- Baseline Cnβ is 0.03337/rad in cruise and 0.03116/rad in slow flight. Subtracting the reported 0.001/rad uncertainty gives 0.03237 and 0.03016/rad, both below 0.040. This is a confirmed sizing-screen failure. More fin area at the existing aft lever arm addresses it in the equations. Physical fin effectiveness, including tip-flow interference, needs an independent sideslip sweep. (t24 operating points and diagnostics)
- Slow inner-strip cl is 0.96856 against 1.00, versus 0.54481 in cruise. The same force split is prescribed at both speeds. The four-strip averaging also straddles the elevon edges at |y| = 0.20 and 0.46 m. The small slow-flight margin warrants a refined spanwise check at matched trim before relying on it. (t24 geometry, diagnostics and span tables)

### Isolated variants

Hold the wing, elevons, ballast, fin material and both fin roots fixed. The roots are at x = 220 mm, y = ±500 mm, z = 0, with x aft from the root leading edge. Extend the continuous rectangular fins vertically. For the alternative, also move each trailing edge 5 mm forward with its leading edge fixed.

| Height × chord per fin | Conservative Cnβ, cruise / slow, per rad | Cruise fin CD | Mass |
|---|---:|---:|---:|
| Baseline 100 × 100 mm | 0.03237 / 0.03016 | 0.001200 | 800.00 g |
| First trial 130 × 100 mm | 0.04333 / 0.04047 | 0.001560 | 803.60 g |
| Alternative 140 × 95 mm | 0.04401 / 0.04111 | 0.001596 | 803.96 g |

These are calculations from the saved diagnostics. The best lower-drag point, 135 × 95 mm, reaches only 0.03950/rad conservatively at 9 m/s. The first trial adds 6.22 mN of modeled fin drag at cruise, moves CG aft 0.77 mm and leaves 11.92° minimum slow trim reserve and 0.973 slow peak strip cl. The alternative buys more yaw margin for 0.62 mN additional modeled cruise fin drag. The fixture gives no drag uncertainty, so that difference cannot rank physical cruise drag.

**Concept outside the editor.** Keep each fin at 100 mm height and chord, with its original root, and sweep the entire top edge 90 mm aft, linearly with height. This tests a longer yaw arm at the original area. Model the swept surfaces and mounts explicitly. Sweep can change side-force effectiveness and root loads, so compare yaw derivative, total drag and mount loads directly.

**Acceptance.** Rerun T‑1 and each separate revision at 12 and 9 m/s, density 1.2 kg/m³, level and retrimmed at each installed CG. Recompute mass, inertia, both control reserves, strip loads and drag. Require Cnβ − u ≥ 0.040/rad, mass ≤807 g, both reserves ≥8°, and peak cl ≤1.00 in both cases. Withdraw a variant on any breach. Check signed sideslip and roll response, structure and propulsion independently, and prefer lower total cruise drag only when the difference exceeds comparison uncertainty.

Reads for `tern/t24`, revision T‑1, `controlled-fin-screen-v1` included `list_results`, `get_design_geometry`, both operating points and diagnostics, and both plots and span tables, rows 0–3 of 4 (`y_m`, `lift_n`, `cl`, `limit`).
