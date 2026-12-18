# Duplicate pitch-moment observation check

The three original accepted indices bind the saved Y component of the body-axis moment about installed CG to the signed pitch residual. Both are in N·m. The body-axis moment includes the modeled aerodynamic and thrust moments. This is an exact check of duplicate saved fields following the M8 control's `moment_body_nm[1] == pitch_residual_nm` rule. The lateral-force data are reported separately in newtons. [Signed force and residual audit](b06-signed-forces.md)

| Original saved result | Final rows with both fields | Final rows with neither field | Roll probes with both fields | Exact mismatches |
| --- | ---: | ---: | ---: | ---: |
| Parent v1 | 83 | 76 | 46 | 0 |
| Parent v2 | 83 | 76 | 46 | 0 |
| Edit v2 | 83 | 76 | 44 | 0 |

All 385 available pairs agreed exactly, including their signs and signed-zero encodings. The other final rows lacked both values. There were zero one-sided or malformed observations. The maximum within-row difference was exactly 0 N·m in each result. The row file retains each pointer, both original numbers, availability, and support or gap. [Index bindings and coverage](b06-pitch-moment-duplicate.json) · [Exact values by role and roll probe](b06-pitch-moment-duplicate.jsonl)

The parent v1→v2 comparison had 19 negative, 45 zero and 19 positive final moment pairs with matching signs. Its largest absolute change was `1.0182826803983858e-15 N·m`. All 46 paired roll-probe values were exact across those two runs, with 12 negative and 34 positive. No epsilon was used to categorize a sign or to enforce equality.
