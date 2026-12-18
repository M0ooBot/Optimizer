# M4 recurring CFD comparison / separate / cold

2026-12-14 / B19 / source 608769b07e63153b27e574436b63942ca8b8d9f2

Frozen M3 publication ff8a8a5ff3849fbbca2e9c11f4ec24dd981317bf. [Numeric case tables](recurring.json) / [Campaign](../../release/release.json) / [Frozen M3 result](../../../m3/expanded/requests/expanded-cold/result.json.gz) / [M4 entry](../README.md) / [Physical protocol and comparison bands](../PROTOCOL.md)

Every arm uses the same B19 geometry and frozen mission. Parent and candidate ranking are inapplicable. W9 remains open. The M3 comparison uses paired numerical observations across package revisions.

| Arm | Optimizer reviewed / unverified | Held-out reviewed | Missing finned CFD | Bare CFD case reused | W6 / W12 failed |
| --- | ---: | ---: | ---: | ---: | ---: |
| [disabled](../../release/release.json) | 147 / 16 | 7 | 125 | 1 | 24 / 24 |
| [variations](../../release/release.json) | 147 / 16 | 7 | 125 | 1 | 24 / 24 |
| [roll](../../release/release.json) | 147 / 52 | 7 | 125 | 1 | 24 / 24 |
| [grid](../../release/release.json) | 147 / 16 | 7 | 125 | 1 | 24 / 24 |
| [powered](../../release/release.json) | 147 / 16 | 7 | 125 | 1 | 24 / 24 |

## CFD coverage

One unique bare 4-degree power-off point on two grids carries forward with unchanged physical inputs, method and evidence hashes. Reuse covers that fixed reference.

| Grid | AVL minus CFD lift (N) | AVL minus CFD +/-50 mm (pp) | AVL minus CFD +/-150 mm (pp) |
| --- | ---: | ---: | ---: |
| OpenFOAM, 438k | -0.257552 | +1.8248 | +3.2599 |
| OpenFOAM, 719k | -0.457861 | +1.3599 | +3.1001 |

CFD fine relative to coarse changes lift by +9.38% and the central share by +0.16 points. The bare AVL repeat differs from M2 by zero in the recorded native totals and shares. Absolute lift and numerical support remain open. The 10-point threshold applies to the historical warning replay.

The archived neutral finned 12 m/s pitch sweep is incompatible with the actual deflected states. Finned sideslip, cruise pitch, signed roll, symmetric pitch response and 8/10 m/s launch remain uncovered. W12 numerical reconstructions are reported by arm. Independent dynamic matches remain zero.

[Native span and coarse/fine metrics](../span-results.json) / [Independent entry dynamics](../dynamics-results.json)

## Optimizer changes

The table counts raw differences. Band issues include missing direct values, and decision and requirement differences include estimate-only coverage changes in selective roll. Use the paired comparison report for each arm to assess missed aircraft decisions, governing cases and the impact of direct coverage. The campaign records those reports as audit files by round and arm.

| Comparison | Changed / unverified states | Cases with band issues | Cases with changed decisions | Changed requirement summaries |
| --- | ---: | ---: | ---: | --- |
| Current direct vs frozen M3 | 0 / 16 | 0 | 0 | None |
| variations vs current direct | 1 / 16 | 0 | 0 | None |
| variations vs frozen M3 | 1 / 16 | 0 | 0 | None |
| roll vs current direct | 0 / 52 | 36 | 36 | W5 |
| roll vs frozen M3 | 0 / 52 | 36 | 36 | W5 |
| grid vs current direct | 0 / 16 | 0 | 0 | None |
| grid vs frozen M3 | 0 / 16 | 0 | 0 | None |
| powered vs current direct | 67 / 16 | 0 | 0 | None |
| powered vs frozen M3 | 67 / 16 | 0 | 0 | None |

### Priority CFD gaps

| Arm / case | Incidence (deg) | Elevon (deg) | Lift/weight | Aero pitch (N m) | W6 yaw margin (/rad) | W12 damping margin |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| disabled / warm-high.cruise.pack_aft.off | +6.97432 | +4.96207 | +0.99999 | +0.00000 | -0.01767 | -0.06188 |
| disabled / cold-low.cruise.pack_forward.level | +4.48297 | +5.93525 | +0.99469 | +0.00402 | -0.01444 | -0.00924 |
| disabled / warm-expected.cruise.pack_forward.off | +5.89444 | +4.86756 | +1.00000 | +0.00000 | -0.01622 | -0.03592 |
| disabled / warm-expected.cruise.pack_forward.level | +5.89828 | +4.74482 | +0.99403 | +0.00450 | -0.01620 | -0.03579 |
| disabled / warm-expected.launch.initial.off | +13.14349 | -1.74654 | +1.00000 | +0.00000 | Missing | Missing |
| disabled / warm-expected.launch.established.off | +8.39814 | +2.68858 | +0.99999 | +0.00000 | Missing | Missing |
| variations / warm-high.cruise.pack_aft.off | +6.97432 | +4.96207 | +0.99999 | +0.00000 | -0.01767 | -0.06188 |
| variations / cold-low.cruise.pack_forward.level | +4.48297 | +5.93525 | +0.99469 | +0.00402 | -0.01444 | -0.00924 |
| variations / warm-expected.cruise.pack_forward.off | +5.89444 | +4.86756 | +1.00000 | +0.00000 | -0.01622 | -0.03592 |
| variations / warm-expected.cruise.pack_forward.level | +5.89828 | +4.74482 | +0.99403 | +0.00450 | -0.01620 | -0.03579 |
| variations / warm-expected.launch.initial.off | +13.14349 | -1.74654 | +1.00000 | +0.00000 | Missing | Missing |
| variations / warm-expected.launch.established.off | +8.39814 | +2.68858 | +0.99999 | +0.00000 | Missing | Missing |
| roll / warm-high.cruise.pack_aft.off | +6.97432 | +4.96207 | +0.99999 | +0.00000 | -0.01767 | -0.06188 |
| roll / cold-low.cruise.pack_forward.level | +4.48297 | +5.93525 | +0.99469 | +0.00402 | -0.01444 | -0.00924 |
| roll / warm-expected.cruise.pack_forward.off | +5.89444 | +4.86756 | +1.00000 | +0.00000 | -0.01622 | -0.03592 |
| roll / warm-expected.cruise.pack_forward.level | +5.89828 | +4.74482 | +0.99403 | +0.00450 | -0.01620 | -0.03579 |
| roll / warm-expected.launch.initial.off | +13.14349 | -1.74654 | +1.00000 | +0.00000 | Missing | Missing |
| roll / warm-expected.launch.established.off | +8.39814 | +2.68858 | +0.99999 | +0.00000 | Missing | Missing |
| grid / warm-high.cruise.pack_aft.off | +6.97432 | +4.96207 | +0.99999 | +0.00000 | -0.01767 | -0.06188 |
| grid / cold-low.cruise.pack_forward.level | +4.48297 | +5.93525 | +0.99469 | +0.00402 | -0.01444 | -0.00924 |
| grid / warm-expected.cruise.pack_forward.off | +5.89444 | +4.86756 | +1.00000 | +0.00000 | -0.01622 | -0.03592 |
| grid / warm-expected.cruise.pack_forward.level | +5.89828 | +4.74482 | +0.99403 | +0.00450 | -0.01620 | -0.03579 |
| grid / warm-expected.launch.initial.off | +13.14349 | -1.74654 | +1.00000 | +0.00000 | Missing | Missing |
| grid / warm-expected.launch.established.off | +8.39814 | +2.68858 | +0.99999 | +0.00000 | Missing | Missing |
| powered / warm-high.cruise.pack_aft.off | +6.97432 | +4.96207 | +0.99999 | +0.00000 | -0.01767 | -0.06188 |
| powered / cold-low.cruise.pack_forward.level | +4.48293 | +5.93496 | +0.99465 | +0.00402 | -0.01444 | -0.00923 |
| powered / warm-expected.cruise.pack_forward.off | +5.89444 | +4.86756 | +1.00000 | +0.00000 | -0.01622 | -0.03592 |
| powered / warm-expected.cruise.pack_forward.level | +5.89810 | +4.74423 | +0.99396 | +0.00450 | -0.01620 | -0.03579 |
| powered / warm-expected.launch.initial.off | +13.14349 | -1.74654 | +1.00000 | +0.00000 | Missing | Missing |
| powered / warm-expected.launch.established.off | +8.39814 | +2.68858 | +0.99999 | +0.00000 | Missing | Missing |

The numeric case tables retain signed control, load and margin changes, governor identity, direct coverage and the seven frozen holdouts. flow5 is recorded separately as an induced-drag and pitch check.

## Open findings

| Finding | Owner | Decision affected | Next check |
| --- | --- | --- | --- |
| Bare load and grid sensitivity | CFD workbench | Absolute lift and load-model interpretation | Inspect independent final wall sections and numerical sensitivity. |
| W6 steady finned sideslip | CFD workbench | Yaw margin to .040/rad and negative rolling slope | Start with warm-high aft OFF at its actual trim, beta 0 degrees and +/-2 degrees. Inspect bias before the second perturbation size and alternate grid. |
| W12 independent dynamic support | Optimizer development | Dutch-roll damping margin to .080 | Retain original assessments and seek rate derivatives and inertia from independent dynamic evidence. |
| Finned deflected cruise pitch | CFD workbench | Actual lift/weight and common-CG pitch balance | Start with a warm expected forward power-off deflected snapshot. Treat level power and thrust separately. |
| Symmetric and signed control response | CFD workbench | Control sign, available travel and roll governor | Seek actual deflected pitch and two signed differential commands if the decision changes. |
| Launch at 8 and 10 m/s | CFD workbench | Aerodynamic loading, powered balance, stall and release | Match uncut finned geometry and the actual control and atmosphere at each launch speed. |
| FX transfer | CFD workbench | Absolute pitch, total drag and transition interpretation | Retain the archived measured comparator and investigate matched lift and tunnel/transition effects. |
| Parent geometry | Optimizer development | Candidate order and potential model exploitation | Compare candidate and parent when an actual geometry pair is selected. This campaign keeps B19 fixed. |

[Input-only CFD proposals and cost estimates](../PREPARATION.md)
