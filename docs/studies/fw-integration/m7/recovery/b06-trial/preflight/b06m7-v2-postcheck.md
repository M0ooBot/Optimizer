# B06m7 edit and installed readback

The 3.5° washout edit `b06m7` completed under `stock-direct-v2` as run `fw_routine-59b8a7d333dd4d1a96ae6467e84097c9`. Its saved index SHA-256 is `77f5af01c67027ebe3a5b194f226c954328cb9717988cbe7e55adaf8eebcf643`. The comparison baseline is the 2.5° v2 parent `fw_routine-20da0add3f314b86850fdcdc79140686`. This edit used the same installed wheel, bounded execution policy and mission roles. The edited geometry and actual operator counts differ. [Trial scope](../SCOPE.md) · [Parent pair](b06-parent-postcheck.md)

| Observation | Edit |
| --- | ---: |
| Provisional CG from four sources, client event line 60 | 33.925471855 s |
| Retraction, line 751 | 666.148116568 s |
| Complete CG from 41 sources, line 752 | 666.148449292 s |
| Commit notice | 728.038632513 s |
| Ordinary reply | 728.233306277 s |
| Durable client receipt | 728.716316315 s |
| Complete-CG and delivery excess over 90 s and 300 s | 576.148449292 s / 428.716316315 s |
| Separate full capture including fsync | 3.215500737 s |
| Fsync within the separate capture | 0.837798960 s |
| Separate installed readback | 1.841392494 s |

The original mission, capture and installed reader all returned zero original waits and clear independently verified closures. Capture hashed 2,236 files and verified eight directories. The files contained 513,518,660 B. Fsync covered the files, result directories, runs directory and design directory. The installed reader verified all 159 cases and exposed 13 warnings. Peak mission scope charge was 6,009,147,392 B, with zero swap and zero peak full memory pressure avg10. Timing parity for the edit remains unresolved. [Raw numeric clocks, original receipt bindings and both postcheck closures](b06m7-v2-postcheck.json)

## Work counts and limiting evidence

Both v2 arms accounted for 159 roles and dispatched 141. The edit completed 229 AVL starts and reaps against 236 on the parent, with exact start/reap identity matches, zero retries, reuse or estimates, and 15 separate bare-VSM invocations in each. Five roles account for the entire seven-start gap.

| Case ID | Parent starts | Edit starts | Saved observation |
| --- | ---: | ---: | --- |
| `design-high.launch.initial.level` | 3 | 1 | The parent ended with incomplete matched strip profile drag. The first edit point was already outside the attached-flow angle or combined-command bounds. Both remain unresolved. |
| `warm-high.cruise.pack_aft.level` | 3 | 2 | Both have supported electrical equilibrium. Parent and edit delivered 0.784404 and 0.800000 N. |
| `warm-high.fast.level` | 4 | 2 | Both have supported electrical equilibrium. Parent and edit delivered 0.766989 and 0.800000 N. |
| `warm-expected.launch.initial.level.roll.minus.high` | 1 | 0 | The parent sampled the endpoint and could not bracket a balanced command. The edited signed interval was empty before launch, with upper-minus-lower width −0.13958°. |
| `warm-expected.launch.initial.level.roll.plus.high` | 1 | 0 | The same endpoint-to-empty-interval transition on the opposite sign. |

The two high-pitch roles were dispatched and accounted. Their failure basis changed and signed native coverage fell from 46 of 48 to 44 of 48. The work ledger names the original start and reap lines and saved record for each changed case. [Work ledger and numeric summaries](b06m7-v2-postcheck.json) · [159 saved case projections](b06m7-v2-points.jsonl)

The reported W2 governor remains `design-expected.cruise.pack_aft.level` with −0.117191798 MAC static margin and −0.187191798 MAC worst margin to the required range. W3 remains a failure at `warm-expected.launch.initial.off`, with +18.84085° symmetric trim and −14.174183333° worst margin. The same case governs W4 at the high-pitch left elevon edge and common roll remains unresolved. At 8 m/s the off-case high-pitch signed interval width reaches −1.6817° on both signs. Its low-pitch non-bracketing equivalent shortfall is −6.971805365° on both signs. At 10 m/s, `warm-expected.launch.established.off` at the low setting gives −6.870939279° on both signs. W6 and W12 still fail at `warm-high.cruise.pack_aft.level` and `warm-high.cruise.pack_aft.off` with 0.011433 1/rad and −0.023344903 damping ratio. Warm expected level-cruise modeled electrical demand is 18.415104559 W pack forward and 19.851051589 W pack aft at 12 m/s.

All 17 modeled CG station checks fail, stall guard is unavailable, overall CG remains inconclusive and no station is proposed. Bare VSM support is seven of nine angles with section-polar gaps at 14° and 16°. Physical stall remains unresolved and both Flow5 contour roles are excluded. The uncut motor is at `[0.3687, 0, 0.016]` m with possible overlap. The thrust point and 254 mm disc centre are both `[0.401, 0, 0.016]` m. W9 stays open pending actual CAD cutouts and 15 mm post-cut clearance. [Saved evidence and sources](b06m7-v2-postcheck.json)

## Prepared comparison

The comparison and independent check await trial admission. Use a fresh ext4 `OUT` directory with the two closed capture directories available as `PARENT_POSTCHECK` and `EDIT_POSTCHECK`.

```bash
(
  umask 077
  set -o noclobber
  "$TRIAL_VENV/bin/planeopt" fw-compare "$DESIGN" \
    fw_routine-20da0add3f314b86850fdcdc79140686 \
    fw_routine-59b8a7d333dd4d1a96ae6467e84097c9 > "$OUT/comparison.json"
)
"$TRIAL_VENV/bin/python" -I -B "$OPERATOR/postcheck.py" compare \
  --design "$DESIGN" --comparison "$OUT/comparison.json" \
  --baseline-reader "$PARENT_POSTCHECK/reader-public.json" \
  --edited-reader "$EDIT_POSTCHECK/reader-public.json" \
  --output "$OUT/comparison-verified-public.json"
```

Preserve the comparison's original reply and waits, then verify the report against the installed reads and raw wing-strip rows. Keep subsequent browser readback and final inventories separate. The proposed tip-loading benefit and the withdrawal decision depend on the matched evidence. [Independent comparison procedure](../operator/postcheck.md)
