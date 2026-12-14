# Study 1 | What can we trust as the wing slows?

**Keep the current W7 and launch calculations. The evidence does not establish a minimum controllable speed for B19.** At 8 m/s the old VSM warning was triggered by how the benchmark defined a local maximum. The warning occurred when the wing carried about 28% of its weight. It cannot decide whether the whole aircraft will support its weight, trim or respond to the pilot at that speed.

This is the experimental branch of the [revised study](https://github.com/M0ooBot/Optimizer/blob/bddcbb05dd38c140ee221caa733a37c4f073a906/docs/studies/FW_STUDY_1_STALL_BRIEF.md), based on [the pinned study](../fw3-issue-28/RESULTS.md). The [scoring rules](PROTOCOL.md), [geometry addendum](GEOMETRY-PROTOCOL.md) and [holdout register](HOLDOUTS.md) identify what was known before each comparison. No change to production, aircraft requirements, ranking or launch clearance follows from these results.

## What caused the warning?

The [fresh B19 comparison](replay/exact-comparison.json) reproduced 221 archived states at six speeds and two resolutions, with zero numerical difference in the shared fields. The 8 m/s refinement started separately. The two angle columns below describe different things. Incidence is the commanded wing angle. The local angle is the angle seen by the section model after projecting the flow and including induced velocity.

| Panels per half | Wing incidence bracket | Interpolated incidence | Distance from center | Local angle at crossing | Lift against 9.014 N |
|---|---|---|---|---|---|
| 32 | 6.20–6.25° | 6.212° | 82.50 mm | ≈24° | 2.581 N |
| 64 | 6.30–6.35° | 6.329° | 78.75 mm | ≈24° | 2.556 N |

The highly swept inboard strip sees about 4.2 m/s of local crossflow, an effective chord around 0.16 m and Re near 44,000. Its circulation uses the effective angle at three-quarter chord. The quarter-chord angle near 14° serves a different purpose in force projection. Checking the same strip, local velocity, chord and coefficient normalization explains why the local number can be large at modest total lift.

The old denominator was the largest sampled section lift coefficient between −2° and 24°. Its largest value, about 0.914, was at 24°. The solver could still look up values as far as 32°, where the sampled value reached about 1.057. Both maxima lack the falling side of a peak. Neither mesh reaches the wider ratio of one through 7° wing incidence. Changing that window removes this early warning without establishing a later physical limit. Better confidence at the refined bracket cannot supply the missing measurements. The original eligibility flag stays false.

Keep the [LL16 first-section result of 9.05 m/s and the 10.86 m/s launch reference](../fw3-issue-28/baseline/W7.md) for continuity. The same source gives 7.73 and 15.46 m/s under two different AVL section conventions. The predicted boundary depends strongly on that convention. Preserve the uncut aircraft and W9 pending actual installation and disc-clearance checks.

## What the tunnel comparison establishes

The true-size FX 63-137 replay reproduced the original status of all 52 VSM states. At each Reynolds number the three solvers share five attached angles and two observed directions. LL and AVL reuse one prediction for both observations. Signed errors are prediction minus measurement.

| Re | VSM attached CL bias / MAE / worst | LL MAE | AVL MAE | VSM coverage | Result against proposed MAE ≤ 0.05 |
|---|---|---|---|---|---|
| 80,000 | +0.112 / 0.112 / 0.209 | 0.224 | 0.469 | 10/10 | Misses |
| 100,000 | −0.012 / 0.016 / 0.050 | 0.087 | 0.280 | 10/10 | Meets on this wing |

The [measured curves and replay](fx/replay/fx-replay.png) show why attached performance cannot settle the peak question. At 80k both measured directions end at their largest sampled lift. At 100k the measured peak is 1.576 at 18° going up and 1.464 at 14° coming down. VSM rises to the 20° endpoint going up and loses the adjacent support needed on the return. LL peaks at 10°, underestimating the two 100k peaks by 30% and 24%. AVL reaches its endpoint. No solver passes the proposed peak tests across these conditions.

Even with the correct attached moment slope sign, VSM predicts dCm/dCL of about 0.0055 at 80k and 0.0042 at 100k. The measured branch ranges are 0.031–0.035 and 0.040–0.054. This weak modeled pitch response limits the use of the lift result in trim. See [attached errors](fx/replay/fx-attached.csv), [branch scores](fx/replay/fx-scores.csv), [paired comparisons](fx/replay/fx-paired.csv), [peaks](fx/replay/fx-peaks.csv) and [moment slopes](fx/replay/fx-moment-slopes.csv).
