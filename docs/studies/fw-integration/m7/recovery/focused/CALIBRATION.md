# A-CAL-01 signed-stage storage calibration

On 2026-12-17, A restored and verified the two approved public M7 archives and calibrated B06 and B19 against their original stock-direct evidence. The jobs ran serially on one logical CPU with one math thread and a 6,144 MiB aggregate cgroup memory ceiling. All five jobs exited successfully and the scope became inactive. This window performed restore, input staging and calibration only. [Calibration procedure](STORAGE.md)

## Storage estimates

| Wing | Largest measured attempt (B) | Case allocation with overhead (B) | Larger input copy (B) | Preliminary free-space floor (B) | Floor at the registered exact arm ceilings (B) |
| --- | ---: | ---: | ---: | ---: | ---: |
| B06 | 2,883,584 | 26,234,880 | 7,127,040 | 41,812,656,128 | 40,359,329,792 |
| B19 | 3,899,392 | 40,710,144 | 9,715,712 | 59,553,841,152 | 57,588,547,584 |

The preliminary floor prices five arms at 720 starts and 72 cases each. The exact-ceiling column prices the 720, 720, 594, 720 and 594 starts registered for the five arms, with 72 cases per arm. Both calculations double the estimated attempt and case allocations, retain two input copies and add a separate 2 GiB host reserve. Future work uses the ceilings verified by its own bound scope. [Registered ceilings](SIGNED.md) · [Budget calculation](signed_admission.py)

| Wing | Signed roll, state-bearing | Powered, state-bearing | OFF, state-bearing | OFF, raw-only |
| --- | ---: | ---: | ---: | ---: |
| B06 | 46 | 143 | 28 | 2 |
| B19 | 96 | 141 | 30 | 0 |

The attempt maximum includes raw-only evidence and all available state objects. The calibrator counts shared objects once within an attempt and charges them again to each other referencing attempt. It uses the greater of the Linux allocated bytes, logical length rounded up to a filesystem fragment, and one fragment. The case estimate combines the largest dense case with two full equivalents of the archived result and scheduler allocations plus four fragments. This is a conservative proxy for focused-run journals, traces and projections. Input measurement includes directory allocations and uses the larger of the authenticated staged tree and restored input snapshot. [Allocation procedure](STORAGE.md) · [Calibrator](calibrate_signed_storage.py)

## Public source controls

| Exact source | B06 SHA-256 | B19 SHA-256 |
| --- | --- | --- |
| Original M7 archive manifest | `b8b399c575033b84f3e6b5588ddf0146a5a8b61570114fc14380e67350fac011` | `f4b0f73341ead16216202f5462a14fe46698889817f77229e93375031ecbf53c` |
| Saved direct result | `021584e964a94fb4894b0918b7d352825eb60159c6070d71dff73ff7567ac552` | `54c154c16288e9915b44bed2d53b7d6aa7ba4b5c7cec7f0156e7cfe507ac0c9d` |
| Saved scheduler | `a89cdf31517a47388865b039d7402895d781d85ad6ee68ea2230181e0eb79fe8` | `74a593ee5bb69f1e7e06847b06612d6c88c68153c293afbde6d03227e9a2d993` |
| Authenticated public input roster | `9a811b29871f617e1c929152c6653dbfbe503cec16a903f089e3d860376541f2` | `4dc74f81d5b86e422cdb922f3710fffa1811e54ffbb0f6078b2fb2289197f64c` |

The B06 allocation came from the published parent. Its retained input tree matched public fixture `0cc24c4a122885c07a5ffc4e9c1c4145e2b3c5ae`. B19 used the original published direct record and a fresh input-only stage from frozen fixture `a78b47fbd62a3b83396267892227eb41eb526409`, with sealed input manifest SHA-256 `f72f7528f79ed9d74cb8191b169170450d70f8268ae8df625877ba6116f1ff21` and input archive SHA-256 `170576000436dcd8c06dc44837729d69726936da0dc85816e167ea2d6520e4e8`. Both saved indexes identify stock AVL SHA-256 `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a`. Each distinct retained deck sampled by calibration verified the registered 12 chordwise panels. [B06 original parent](../../workflow/b06/README.md) · [B19 original direct](../../workflow/b19/README.md) · [Public input loaders](../../../../../../tools/fw_m7_workflow.py)

The restore verified ZIP partitions, chunk identities and reconstructed member lengths and hashes. Calibration rechecked each saved result, verified sampled deck bytes against their object digests and bound measured files to their owning saved indexes. It independently checked the staged input roster and hashed its listed files. The reviewed calibration receipts and filesystem bindings stay with the local operator evidence. [Public archive verifier](../../../../../../tools/fw_m7_archive.py)

## Observed job clocks

| Job | Elapsed wall seconds | Peak process RSS (KiB) |
| --- | ---: | ---: |
| B06 archive restore | 10.44 | 34,916 |
| B06 calibration | 0.57 | 88,452 |
| B19 input-only stage | 0.38 | 32,076 |
| B19 archive restore | 6.25 | 29,796 |
| B19 calibration | 0.43 | 118,608 |

Dispatches span 05:33:59 to 05:34:16 UTC. The five job spans total 18.07 s. These clocks describe a local offline operation. They provide no installed request or signed-run timing measurement. The RSS figures are observed process peaks within the enforced aggregate ceiling.

## Admission for a future signed run

Verify the reviewed calibration JSON digest, wing, executable and mesh bindings. Recheck the actual destination against the recorded Linux device and filesystem fragment size before staging, before each arm and before native case admission. Check current free bytes before staging, reconcile measured growth and the remaining exact bounds between arms, and recheck free bytes against the whole next case estimate plus the host reserve before dispatch. A mismatch or inadequate headroom stops admission and preserves existing evidence. These historical samples and control-file proxies estimate storage. Variant outputs, transient files and interruption can change actual allocation. [Signed-stage checks](SIGNED.md) · [Filesystem check](calibrate_signed_storage.py)
