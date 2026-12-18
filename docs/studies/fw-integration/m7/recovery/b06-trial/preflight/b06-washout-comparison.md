# B06 timing repeat and washout disposition

The two matched timing pairs used the public 2.5° B06 parent. Each arm accounted for 159 logical roles, dispatched 141, and completed 236 matched AVL starts and reaps. All four arms missed the 90 s complete-CG and 300 s delivery targets. The v2 arm took longer in both orders, with a smaller elapsed difference in the reverse pair. Timing results apply to this installed workload. The 3.5° edit has no matched v1 timing arm. [First pair](b06-parent-postcheck.md) · [Reverse v2](b06-v2-reverse-postcheck.md) · [Reverse v1 clocks, native role counts and closures](b06-v1-reverse-postcheck.json)

| Order | Complete CG v1 / v2 | v2 minus v1 | Durable delivery v1 / v2 | v2 minus v1 |
| --- | ---: | ---: | ---: | ---: |
| v1 then v2 | 657.498395632 s / 671.832388044 s | +14.333992412 s | 719.222710264 s / 733.582616585 s | +14.359906321 s |
| v2 then v1 | 674.758673526 s / 677.382803111 s | +2.624129585 s | 736.222618825 s / 740.286684806 s | +4.064065981 s |
| Between repetitions within each configuration | v1 +17.260277894 s, v2 +5.550415067 s | | v1 +16.999908561 s, v2 +6.704068221 s | |

The reverse v1 result is `fw_routine-73ca0d5861a5418ebe5d56318b1effd6`, index SHA-256 `d6e55a4568ed1ccf9f6059b4e167ad11dc4d0ac82dad9a23f742d5dadc55955d`. Its original mission wait, separate secure capture wait and installed reader wait were zero. Capture verified and synced 2,279 files with 527,062,187 B and eight directories in 3.177058647 s, including 0.834061270 s for fsync. The installed reader reopened 159 cases in 1.845150044 s and retained 13 warnings. Reverse v1 matches first v1 and reverse v2 in per-role native counts. [Reverse v1 postcheck receipt](b06-v1-reverse-postcheck.json)

## Original v2 parent and edit

The installed comparison and independent checker both returned zero original waits and closed separately. Both stages read saved results in their own guarded scope, with CPU affinity 0–7, quota 800%, 12,288 MiB aggregate memory cap, zero swap, a 4,096 MiB admission claim, one math thread per library and inherited `0077`. The comparison ran for 5.324 s and the independent verification for 3.289 s. Scope observations and independent closure bind process generation and sampled limits to the original Linux boot. Browser readback, targeted recheck and final tree inventories have separate trial stages. [Scope and input bindings](b06-washout-comparison.scopes.json) · [Byte-exact portable comparison](b06-washout-comparison.raw.json) · [Independent readback](b06-washout-comparison.verified.json)

The comparison matched 138 roles and retained 21 unmatched on each arm. The unmatched sets include 17 CG grid roles with different physical battery stations and four non-operating roles. The independent checker joined the conditions and saved observations, verified 128 pitch, 84 power and 96 signed-roll values across both sides, and independently integrated 48 sets of raw native wing strips for the 24 paired load rows. Every delta below is edit minus parent.

| Metric and basis | Observed change |
| --- | --- |
| Outer wing lift as a share of main-wing lift | All 24 compatible rows decrease by 0.427 to 0.705 percentage points across the outer 40% of the common projected span at each revision's own trim. Warm expected level cruise decreases 0.524 points pack forward and 0.540 points pack aft. |
| Symmetric pitch trim | All 64 compatible rows increase by 0.555 to 0.690°. The warm expected initial power-off governor rises from 18.28510° to 18.84085° and its W3 worst margin falls from −13.61843° to −14.17418°. |
| Modeled electrical input | Among 42 compatible rows, 32 increase and 10 tie. Warm expected level cruise rises 0.330 W pack forward and 0.370 W pack aft. The largest rise is 0.752 W at `warm-high.fast.level`. |
| Same-basis signed-roll command shortfall | All 44 compatible non-bracketing shortfalls improve by small amounts. The largest improvement is 0.012866° equivalent command. |
| Same-basis empty signed interval | At 8 m/s and initial power off, both high-pitch signs go from −0.5702° to −1.6817° upper-minus-lower width, a −1.1115° delta. |
| Incompatible signed-roll bases | At 8 m/s and initial level power, both high-pitch signs go from −6.967208° equivalent command shortfall to −0.13958° empty-interval width. The comparison marks both incompatible and leaves their deltas empty. Signed settings sampled by AVL fall from 46 to 44 of 48. |

A withdraws preference for 3.5° washout. Reduced modeled outer-span lift share came with increased pitch trim, increased electrical demand and worse high-pitch signed authority. The parent stays the reference. W2, W3, W6 and W12 continue to fail or limit the parent, and W4, W5 and physical stall remain unresolved. W9 stays open for the final motor and propeller cutouts and the physical 15 mm post-cut clearance. [Original-v2 engineering and saved work](b06-parent-postcheck.md) · [Edited readback and seven-start difference](b06m7-v2-postcheck.md) · [Withdrawal criterion](../SCOPE.md)
