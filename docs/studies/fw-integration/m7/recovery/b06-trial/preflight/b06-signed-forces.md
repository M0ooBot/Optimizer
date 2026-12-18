# B06 signed pitch residual and body Y

The four accepted saved indices bind these numbers to the original parent v1 and v2, the washout edit v2 and the targeted child. The extract rehashed 614 saved observation summaries and records all 636 logical roles, including gaps and invalidated observations. Each row identifies its state, units and field pointer relative to the bound index. Only those four indices were read. [Run and index bindings](b06-signed-forces.json) · [Exact per-case values and roll probes](b06-signed-forces.jsonl)

## Exact sign transitions

The counts use the signed stored values with zero treated as its own state. Negative-to-positive, positive-to-negative, zero-to-nonzero and nonzero-to-zero count separately. No epsilon is applied. The comparisons also found zero positive-zero to negative-zero representation changes. Roll probes are paired by logical case and saved attempt ordinal. Their forces are sampled at the fixed roll-probe state. The final rows use the indexed final trim state.

| Pair and signed quantity | Paired | Negative→negative | Positive→positive | Zero→zero | Negative→positive | Positive→negative | To or from zero | Parent-only probes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Parent v1→v2 final pitch residual | 83 | 19 | 19 | 45 | 0 | 0 | 0 | 0 |
| Parent v1→v2 final body Y | 83 | 0 | 0 | 83 | 0 | 0 | 0 | 0 |
| Parent v1→v2 roll-probe pitch residual | 46 | 12 | 34 | 0 | 0 | 0 | 0 | 0 |
| Parent v1→v2 roll-probe body Y | 46 | 23 | 23 | 0 | 0 | 0 | 0 | 0 |
| Parent v2→edit final pitch residual | 83 | 11 | 8 | 45 | 8 | 11 | 0 | 0 |
| Parent v2→edit final body Y | 83 | 0 | 0 | 83 | 0 | 0 | 0 | 0 |
| Parent v2→edit roll-probe pitch residual | 44 | 10 | 34 | 0 | 0 | 0 | 0 | 2 |
| Parent v2→edit roll-probe body Y | 44 | 22 | 22 | 0 | 0 | 0 | 0 | 2 |
| Parent v2→child final pitch residual | 83 | 19 | 19 | 45 | 0 | 0 | 0 | 0 |
| Parent v2→child final body Y | 83 | 0 | 0 | 83 | 0 | 0 | 0 | 0 |
| Parent v2→child roll-probe pitch residual | 40 | 10 | 30 | 0 | 0 | 0 | 0 | 6 |
| Parent v2→child roll-probe body Y | 40 | 20 | 20 | 0 | 0 | 0 | 0 | 6 |

Across the power and angle states with paired final pitch residuals, the parent v1→v2 maximum absolute change is `1.0182826803983858e-15 N·m`. Paired parent roll-probe pitch and body Y agree exactly. Body Y is the signed Y component of the saved body-axis force vector. The paired final values are exactly zero in these calculations. At the roll probes, the parent body Y spans `−0.06387292435333798 N` to `+0.06387292435333798 N` and the edit spans `−0.06456439200982242 N` to `+0.06456439200982242 N`. These are modeled forces, distinct from the final pitch moment residuals. The maximum same-role change in the 44 paired edited roll-probe body-Y values is `0.0008574959201176555 N`.

Eighteen of the 19 parent v2→edit final pitch sign crossings are supported on both sides. Their largest absolute residual on either side is `4.921433657340685e-5 N·m`. The other crossing is `design-high.launch.initial.level`, from `−7.354596149783399e-6 N·m` with incomplete matched strip profile drag to `+0.16937957408662394 N·m` outside the attached-flow angle or combined-command bounds. Both observations are unresolved. All 19 crossings count in the table. The two missing edit roll probes are the incompatible high-pitch level-power settings, which terminate on empty travel before AVL. [Saved washout comparison](b06-washout-comparison.md)

The projection records requested thrust only when explicitly saved. The parent v1 has no explicit requested value. Each v2 parent or edit has 34 requested values, and each parent and edit has 42 modeled delivered values from `power/thrust_n` and 89 applied values from `state/thrust_n`. A power-off applied value of zero is distinct from a missing requested or delivered value.

## Targeted child

At `warm-expected.launch.initial.level`, the original v2 parent and child both record angle of attack 6.31358°, elevator +17.51503°, pitch residual `−3.7751850934849424e-6 N·m`, body Y 0 N, requested thrust 0.6320637471383134 N, modeled delivered and applied thrust 0.6320637471383133 N, and electrical power 13.26864741779414 W. That supported selected case has a new child dense object. The child inherited 148 observations, including the W3 and W4 governing `warm-expected.launch.initial.off`. The OFF observation hash and dense-object digest agree in both indices and its saved pitch residual, body Y and applied thrust are zero. The original OFF governor is part of the parent evidence. The child invalidates both signs at low, nominal and high pitch for the initial level-power case. Those six records stay in the parent. [Child binding and exact invalidated IDs](b06-signed-forces.json) · [Targeted request and original wait evidence](b06-parent-v2-targeted-recheck.md)

The separate child capture verified and synced 2,225 files and eight directories with 514,459,295 B in 1.020138607 s, including 0.805365169 s for fsync. The installed reader reopened 159 roles and 13 warnings in 1.796124957 s. Each attached original wait was zero. Capture closure SHA-256 `356ec570c768bf113ceac1abf7ff3adca79c92f44d60851f5833e97d4f3768da` and read closure SHA-256 `ce330ebaa5dc7117763e6f1763688657d796cfea6af5eac1824e33f2897bfb77` record independent closure.
