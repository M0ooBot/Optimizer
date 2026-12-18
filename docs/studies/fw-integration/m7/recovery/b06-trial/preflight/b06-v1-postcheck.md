# Completed B06 v1 reference and installed readback

The parent `b06` at 2.5° washout completed under `stock-direct-v1`, run `fw_routine-b6e976220c714c869c9f0fc9f7501288`. The original client delivered a verified commit and the attached unit waited zero. The saved index SHA-256 is `563e1833873287ba01b04310950b16a4d20c583465690ed547f551309a219725`. The two previous held attempts remain separate. The parent v2 and edit timing comparisons remain pending. [Trial scope](../SCOPE.md) · [Previous cancelled attempt](corrected-v1-held.md) · [Prior delivery failure](frame-rebind.md)

## Work, delivery and independent postchecks

The corrected installed wheel SHA-256 is `8ae9a1c604eec85d66c785d17608fdf5cdd695f94792f97bc71662d56c509652`, with model `bdb875c46cb0b6e30246952d03929a9303495b90430d7d837f586ef11120667a`, plan `31b685aafd41e9a68ad3752a9b8b6a26cae7defdfc1a6179cc7cfd0009f83da4` and configuration fingerprint `e62d6d94ef330a172f78012d244aecdca7413bc2ee2dbf6f29798711d1e3206c`. The mission used the static schedule, 8 CPU slots, 5 workers, one math thread, the 12,288 MiB cap and inherited `0077`. The original ledger sampled a 6,208,831,488 B peak scope charge with zero swap and full memory PSI avg10 at zero. The service accounted for all 159 planned cases, 141 dispatches, 136 direct, 18 excluded and 5 unresolved. All 236 native starts had unique matching reaps and completed points, with zero retry or reuse.

| Observation | Seconds |
| --- | ---: |
| Client startup, before submission | 1.287239237 |
| Provisional CG, raw client event line 60 | 31.802394284 |
| Provisional CG retraction, line 758 | 657.497793317 |
| Complete CG from 41 bound sources, line 759 | 657.498395632 |
| Commit notice received | 718.556766047 |
| Submission through ordinary reply | 718.744930545 |
| Submission through durably committed client receipt | **719.222710264** |
| Over the 90 s complete-CG and 300 s delivery targets | 567.498395632 / 419.222710264 |
| Separate complete tree capture, including fsync | 3.176655132 |
| Separate fsync of files and directories within capture | 0.824778153 |
| Separate installed saved reader | 1.791054254 |

The timing boundary includes the same-server pre-submit preview, solve, delivery and client receipt persistence. The separate post-receipt capture authenticated all 2,279 files, 527,057,791 B and 8 directories and synced the result files and directories and the `runs` and design parents. Its attached wait was zero, service runtime 4.298 s and peak 140.9 MiB with zero swap. The installed reader reopened all 159 cases from that exact index and reported 13 warnings. Its attached wait was zero, service runtime 2.300 s and peak 191.6 MiB with zero swap. Both scopes closed independently. Plane UI and its export clocks remain pending for the two v2 runs. [Clock and inventory procedure](../operator/postcheck.md)

## Saved operating points

All references below are relative to the immutable saved run. Case IDs key the operating records in `result.json#/mission_result/records`. Requirements and cross-case diagnoses are in `result.json#/mission_result/report`.

| Quantity | Saved condition and observation |
| --- | --- |
| W2 static margin | `design-expected.cruise.pack_aft.level`, −11.7952% MAC. Worst signed margin −18.7952 percentage points of MAC with the model band. |
| W3 symmetric pitch trim | `warm-expected.launch.initial.off`, +18.2851° and worst margin −13.6184°. |
| W4 common roll | Model-only diagnostic 0°. `warm-expected.launch.initial.off` limits at the high pitch edge with −0.2851° surface margin at zero roll. Overall W4 remains unresolved without a supported stall guard. |
| W5 signed travel | At 8 m/s, `warm-expected.launch.initial.off.roll.minus.low` and `.roll.plus.low` each show −6.9779° equivalent command shortfall. The corresponding `.roll.minus.high` and `.roll.plus.high` each have an empty signed interval with −0.5702° upper-minus-lower width. W5 remains unresolved across the aircraft envelope. The primary matrix tested 46 of 48 settings. |
| W6 lateral static stability | `warm-high.cruise.pack_aft.level`, `Cn_beta` 0.011268 1/rad versus the 0.04 minimum. Assessment fail. |
| W12 Dutch roll | `warm-high.cruise.pack_aft.off`, damping ratio −0.0243359 versus the 0.08 minimum. Assessment fail. |
| Electrical demand | `warm-expected.cruise.pack_forward.level` 18.0855 W and `warm-expected.cruise.pack_aft.level` 19.4815 W. Both are modeled electrical equilibrium at 12 m/s. |

The complete CG observation covers all 17 tested stations. All 17 modeled station checks fail. The stall guard is unavailable, the overall grid result is inconclusive, and no station is proposed. The bare neutral VSM supports seven of nine attempted angles. Both 14° and 16° have section-polar support gaps, the modeled local and wing events remain unresolved, and physical stall remains unresolved. The raw VSM object is `objects/fb96c6186fba90c0bd8c4c53a6c24ae050a477a7d79991cdb304674bf72bd5a8`. The Flow5 cruise and climb contours remain excluded. [Original mission and required evidence](../SCOPE.md)

The uncut model has motor `[0.3687, 0, 0.016]` m, thrust point and nominal propeller disc `[0.401, 0, 0.016]` m, and nominal disc diameter 254 mm in geometry axes. The axial screen shows possible motor overlap and disc separation at the root chord. W9 remains open. Check the actual motor and swept-disc cutouts and the 15 mm physical post-cut clearance. The original installation values are at `result.json#/mission/installation`.

## Evidence bindings

| Artifact | SHA-256 |
| --- | --- |
| Original attached mission summary | `90cdfc621ebe6d46ef726fc79232c09194051433306ca05a804c19b7e2d702ec` |
| Original client receipt | `d146bfcb00706c6a9852b9be8638ff46ebea81fd9d0c784be614ff4b61210f5b` |
| Original client delivery | `d3580f41fc78dacd33d8f199e4bcc5a3db12be74fee93bc5c552e87f3f7d60d4` |
| Original client progress | `46c78bcbf5c2b70180cec3d9a8deb63a2a51bfef562de4d77b6f30af6a8c3056` |
| Original mission guard closure | `cc20bbdc409599beedc83edc55299677c3c8e7ebe6727ee9f9ac1b66cc4e3422` |
| Public client projection | `a6b9545ec408f8b4f215110c7c17ea92e11f9b502e21724575cc559c5ef2cbb3` |
| Public run and inventory projection | `b72a8e8c582d05ad8a1a3ffbb91c34b0b7f6e69f18aae86b3fbc345065c0836c` |
| Private complete tree capture | `ead1d2c2d775788d8ebcbaa01dd20393017f4fc193340f4663e2a4f98731a74a` |
| Separate capture closure | `e63831b38037ece8b45b1557014e9ff2ee3c05c81f3c5217d078dc4ba62938b7` |
| Public installed reader projection | `3a2758f0b3acddaa9016e7282c27bacc6f948f86d34fe7d62782f418a0adc965` |
| Separate reader closure | `704904c646f30b114aa07bda1f37c4b3b34d58f2f24db643852be3b0ff388a0b` |
