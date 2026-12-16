# Tern independent reconstruction

The sizing operator reconstructed the edit from [T‑1](inputs/tern/runs/t24/result.json) and the frozen [review](C.md) before running the calculation. T‑1 was the immutable parent for all runs. Its SHA-256 was `7d30bb3cdaa2017a35ed6ee0fa6796acebfcb970c31f82f1366533be80470627`.

The axes are x aft, y starboard and z up, from the wing root leading edge. The two fins are rectangular and vertical at y = ±500 mm. Both roots stay at x = 220 mm and z = 0. The wing tip covers x = 120–320 mm. For height the grid is 90–150 mm in 5 mm steps. For chord it is 80–100 mm in 5 mm steps, referenced to the fixed fin leading edge.

| Run | Revision | Fin height × chord, mm | Trailing edge x, mm | Quarter chord x, mm | Fin centroid x / z, mm | Requested cases |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| t24-replay | T‑1 | 100 × 100 | 320 | 245 | 270 / 50 | Cruise, slow |
| t25 | T‑2 | 130 × 100 | 320 | 245 | 270 / 65 | Cruise, slow |
| t26 | T‑3 | 140 × 95 | 315 | 243.75 | 267.5 / 70 | Cruise, slow |
| t27 | T‑4 | 125 × 100 | 320 | 245 | 270 / 62.5 | Cruise only |

T‑2 is the exact review trial. T‑3 retains the same root and moves the trailing edge forward by 5 mm as the reviewer specified. Both edits meet the grid, root footprint and bilateral requirements. Wing, controls, ballast, fixed airframe and fin areal density remain those of T‑1. T‑4 is a separate shorter-fin comparison with deliberately incomplete coverage. The separate swept concept translates each top edge 90 mm aft and preserves symmetrical installation and root footprint. Its swept fin is outside the rectangular vertical geometry down to individual chord stations described by the analytical fixture.

For each revision, pair area is twice height times chord. Adding the fixed mass to the pair area times the areal density gives the mass for comparison with the 807 g limit. Compute the three-axis installed CG using the fixed centroid and the two fin centroids at half height and half chord. Symmetry gives zero lateral CG for this fixed airframe. The fin yaw arm is its quarter-chord x minus installed CG x. Use the baseline conditions and coefficients at each matched speed. Use the baseline's cruise and slow trim offsets plus the aft CG change times 100°/m. With positive-down trim, distance to the −15° stop is up reserve and distance to the +15° stop is down reserve. Use the smaller distance for the 8° minimum. Recalculate level lift from installed mass times gravity. The four strips span 250 mm each with 200 mm chord and carry 20%, 30%, 30% and 20% of level lift. Divide each force by its planform area times freestream dynamic pressure to compare with the 1.00 section limit. The pair-area ratio sets fin drag. The yaw arm and the pair-area ratio set the directional derivative for comparison with the 0.040/rad threshold after the 0.001/rad uncertainty deduction. The fixture supplies no inertia or signed roll effectiveness.
