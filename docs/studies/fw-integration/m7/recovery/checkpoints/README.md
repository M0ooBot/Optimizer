# Focused checkpoint progress

## B06 historical sign controls

The five-arm registration uses group SHA-256 2e8f91a13339308ab8240496336d3780393e1509b4ca8aacd4761410313f121a. It covers 17 historical sign-crossing roles and a 33-role dependency closure. The native checkpoint profile specifies three workers, a 7,168 MiB total ceiling, CPU affinity 0-7 and one math thread per worker. [Group registration](../STATUS.md) [Checkpoint reader](../focused/CHECKPOINT-READBACK.md)

| Arm | Independent readback | Requested roles checked | Native starts and reaps verified |
| --- | --- | ---: | ---: |
| Stock direct v1 | Authenticated interim | 17 of 17 | 84 / 84 |
| Stock direct v2 | Authenticated interim | 17 of 17 | 84 / 84 |
| Stock powered v2 | Authenticated interim | 17 of 17 | 48 / 48 |
| Stock roll v2 | Authenticated interim | 17 of 17 | 84 / 84 |
| Stock reduced v2 | Authenticated in full group | 17 of 17 | 48 / 48 |

On 17 December 2026 at 05:58:07 UTC, the initial D1 operator helper failed its startup guard with an ImportError. Its filename, operator.py, shadowed the Python standard-library operator module. The guard exited before cgroup creation, harness staging or worker launch. The failed guard was retained. A fresh explicit GO authorized the uniquely named helper under isolated Python. D1 completed with 84 AVL starts and reaps and no surviving worker groups.

After native cleanup and separate readback GOs, the independent reader at 3629f6b02afb5846f3f753af6d540ef725d36c4c reopened D1 at 06:06 UTC, D2 at 06:16 UTC, P2 at 07:24 UTC and R2 at 07:33 UTC under their live reservations. D2's durable native completion and cleanup were confirmed at 06:15:38 UTC. The launcher verified the durable P2 and R2 native compact digests before their readbacks. Each reader used CPU 6, one math thread and a 7,168 MiB cgroup with swap disabled. Each reader/writer and all 15 Git children exited with zero survivors. The readbacks launched zero solver processes. Each audit verified 17 selected pitch observations with zero unavailable or rejected roles. Each recorded native pool finished 33 jobs with three observed slots and a peak queue-job overlap of three. [D1 interim projection](b06-sign-direct-v1-interim.json) [D2 interim projection](b06-sign-direct-v2-interim.json) [P2 interim projection](b06-sign-powered-v2-interim.json) [R2 interim projection](b06-sign-roll-v2-interim.json)

| Binding | SHA-256 |
| --- | --- |
| Stock direct v1 configuration | e62d6d94ef330a172f78012d244aecdca7413bc2ee2dbf6f29798711d1e3206c |
| Stock direct v2 configuration | bdfbb1fcc48a9110496c9a691e1ec54d722d5383b70cfeb9a8be73e0cab82a78 |
| Stock powered v2 configuration | 970bed4743b3db4eadb5e356b86143834527d325e1b2b2f3df0a6d0f2ba00a21 |
| Stock roll v2 configuration | de832b8c35959b296d0b4df1d38aea8af51273933c3e1a2d9a653c06430cd8f4 |
| Stock reduced v2 configuration | b673b37ceafc19b17f8709b920c84198a0104847f2904052a123abcfa1557f46 |
| Applied B06 storage calibration | 3b2fc6a14eae877c9cacaf420033fc82e75f99eeb538a88bfac0fd6d2e9d03e9 |
| D1 path-free interim projection | bb95ba1f88c8c8ee279ceb768f233f2a717159ee5384850440e7d52025d4df1a |
| D2 path-free interim projection | f6635f600080ee7cf1523799c4f4467091477c1a4351d4ec204c22c0b1a84172 |
| P2 durable native compact | 4086f52cb09ab3dcbeaee60e09991185456fefb8df55906c277e930e520bd441 |
| P2 path-free interim projection | 44d99eb4c49b2bc33ea806cee5a976544c0aabca12a4cca6219cf969beb7417b |
| R2 durable native compact | dc497b1eb07f00b0814bcc5a43b6d0e3ba071bf46f0a27781e37a4119b2d4582 |
| R2 path-free interim projection | 9a9a0cb5352a54666c1a71eebd26b89e56245a100c265f41af690e3fd5a615ce |
| X2 durable native compact | 409d1e6d79c7110857c0df51c712186cb3dfd0cebe554553bde787d5c642eb1c |
| Full B06 sign projection | 7c8d4ef34ba400794f3ca276c68236db28dd9c3dc2a2741f77ed2edcb65f5c6a |
| B06 sign continuity projection | fad74cfdca3e2842d0fdef5fc4214ca5b067da1fa2b223c89be348a4809ea903 |

All four published projections match their private reader outputs byte for byte and passed the field and path checks. Each operator alias identifies a retained local checkpoint. Readback starts only after operator cleanup and a readback GO. Each interim projection records a single arm and contains zero cross-arm comparisons. [D1 interim projection](b06-sign-direct-v1-interim.json) [D2 interim projection](b06-sign-direct-v2-interim.json) [P2 interim projection](b06-sign-powered-v2-interim.json) [R2 interim projection](b06-sign-roll-v2-interim.json)

### Completed B06 historical sign group

After X2 native cleanup and the separate readback GO, the same independent reader authenticated all five arms at 07:44 UTC on 17 December 2026. The launcher verified the X2 compact digest before starting. The reader used CPU 6, one math thread, and a 7,168 MiB cgroup with swap disabled. It verified 348 native starts and reaps across the five arms and launched zero solver processes. The reader and all 15 Git children exited, the readback scope was inactive, and zero processes survived. The full projection matches the approved reader output byte for byte. Each of the four earlier arm records matches its interim projection. [Full B06 sign projection](b06-sign-group.json)

| Focused contrast | Comparable roles | Nonzero reversals | Exact-zero transitions | Maximum absolute pitch delta (N m) |
| --- | ---: | ---: | ---: | ---: |
| Stock direct v1 to stock direct v2 | 17 of 17 | 0 | 0 | 3.3306690738754696e-16 |
| Stock direct v2 to stock powered v2 | 17 of 17 | 17 | 0 | 0.00018621994066441924 |
| Stock direct v2 to stock roll v2 | 17 of 17 | 0 | 0 | 0 |
| Stock direct v2 to stock reduced v2 | 17 of 17 | 17 | 0 | 0.00018621994066441924 |

All 17 measured roles are in the common five-arm roster, with zero unavailable or rejected observations. Stock direct v1 reproduced the archived cold stock direct v1 pitch values exactly. Its largest change to stock direct v2 occurred at warm-expected.launch.established.level, from -5.226375112608178e-06 to -5.226375112941245e-06 N m. Stock powered v2 and stock reduced v2 had identical pitch values on these roles. Both reproduced the directions of the 17 archived cold reversals against stock direct v2, with seven positive-to-negative and ten negative-to-positive reversals in each contrast. Their largest change occurred at warm-high.cruise.pack_aft.level, from 0.00018609821438400447 to -1.217262804147773e-07 N m. The signed pitch residual and its modeled body-axis Y alias count once. The historical replay retains the separate AVL Y moment. [Continuity projection](b06-sign-continuity.json)

The continuity projection was calculated with the ledger generator at 8bc5f8c639cc2f1717bedcfa3bbfbb83dae56411 from the exact full B06 report and the pinned historical replay. It keeps all 33 historical roles, including the 16 B19 roles whose focused group is pending. Full installed stock and corrected installed D/AD stay pending on every role. These observations cover the registered historical pitch residuals. The signed-roll matrix, support and governor decisions, qualification and delivery timing require their own evidence. [Continuity procedure](../continuity/README.md)

## B06 signed-roll matrix

The separate five-arm signed group uses SHA-256 bbb0afb87b83ac949b7c83c63012d44adb6ce3fa7ea9ab07d3b870d6c4650b03. Each arm includes 48 signed settings and 24 prerequisite roles. The native checkpoint uses three workers, 7,168 MiB, CPU affinity 0-7 and one math thread per worker. [Signed scope](../focused/SIGNED.md) [Independent reader](../focused/CHECKPOINT-READBACK.md)

| Arm | Independent readback | Signed settings checked | Native starts and reaps verified |
| --- | --- | ---: | ---: |
| Stock direct v1 | Authenticated interim | 48 of 48 | 110 / 110 |
| Stock direct v2 | Authenticated interim | 48 of 48 | 110 / 110 |
| Stock powered v2 | Authenticated interim | 48 of 48 | 79 / 79 |
| Stock roll v2 | Authenticated interim | 48 of 48 | 110 / 110 |
| Stock reduced v2 | Authenticated in full group | 48 of 48 | 79 / 79 |

After native cleanup and separate readback GOs, the independent reader at 3629f6b02afb5846f3f753af6d540ef725d36c4c authenticated the D1 report at 08:14 UTC, the D2 report at 08:26 UTC, the P2 report at 08:35 UTC and the R2 report at 08:47 UTC on 17 December 2026. Each readback checked 72 pool jobs, three observed slots, a peak queue-job overlap of three and the start and reap totals above. Each reader used CPU 6, one math thread and a 7,168 MiB cgroup with swap disabled. Each reader and its 12 Git children exited with zero survivors. All interim scopes were inactive. The readbacks launched zero solver processes and made zero cross-arm comparisons.

Each interim arm recorded two analytical stops at warm-expected.launch.initial.off, one in each direction at high pitch, with an inverted travel interval of [0.2850999999999999, -0.2850999999999999] degrees. The analytical stops used zero native starts and each had a -0.5701999999999998-degree margin. In each arm the other 46 settings returned native balance failures with one native start per setting. An endpoint balance failure is a measured trim outcome. The attempt ledgers recorded zero raw-only starts and zero failed native invocations. Prerequisites accounted for 64 starts each in D1, D2 and R2 and 33 in P2. All 48 settings per arm had numeric margins, parent authority and a W5 failure assessment within the focused matrix. Each projection retains the outcome basis, numerical value, state and gap digests, and diagnostic and authority-qualified governors. [Signed D1 interim projection](b06-signed-direct-v1-interim.json) [Signed D2 interim projection](b06-signed-direct-v2-interim.json) [Signed P2 interim projection](b06-signed-powered-v2-interim.json) [Signed R2 interim projection](b06-signed-roll-v2-interim.json)

| Binding | SHA-256 |
| --- | --- |
| Stock direct v1 configuration | e62d6d94ef330a172f78012d244aecdca7413bc2ee2dbf6f29798711d1e3206c |
| Stock direct v2 configuration | bdfbb1fcc48a9110496c9a691e1ec54d722d5383b70cfeb9a8be73e0cab82a78 |
| Stock powered v2 configuration | 970bed4743b3db4eadb5e356b86143834527d325e1b2b2f3df0a6d0f2ba00a21 |
| Stock roll v2 configuration | de832b8c35959b296d0b4df1d38aea8af51273933c3e1a2d9a653c06430cd8f4 |
| Stock reduced v2 configuration | b673b37ceafc19b17f8709b920c84198a0104847f2904052a123abcfa1557f46 |
| Applied B06 storage calibration | 3b2fc6a14eae877c9cacaf420033fc82e75f99eeb538a88bfac0fd6d2e9d03e9 |
| Signed D1 durable native compact | e036a741415347dacb53c1695dfbe0de450ef7467bfdb47aa2c0ab6816422063 |
| Signed D1 path-free interim projection | 0b681f84eec851239a5020469a030d8f3b7b3dd75d403e06546dbebcf0d5fa4a |
| Signed D2 durable native compact | 9357fcf87fb5b31807c5594e7ebb78065734c400cb13002442fd11f909bc116c |
| Signed D2 path-free interim projection | 87e86011df75fcbc9d213dd01dba34cbede789ec5f45cbc1f5afb56e894afe1b |
| Signed P2 durable native compact | 7035ea6edbac140b93d623ebe3dd262bcb0e9c95c4b55ffa3ac646aa5f523324 |
| Signed P2 path-free interim projection | aec66258f96a6aada3fff667d0006915aa0de89f2f080ad7ea6dc85c3693e2cc |
| Signed R2 durable native compact | 9ac9a8ab54a7241130f50c536cad5cdd9a6b00a22ef5e69d28d766082f0ac82d |
| Signed R2 path-free interim projection | 5217393bdb4ea5ce0ea67b6c389b21700da2692765ad1d75850ad21342ab3978 |
| Signed X2 durable native compact | ebc98e32ed6517d845878f9fefe8b30e82cac5cea30a460a2ebcd84769ccb352 |
| Full B06 signed projection | 2be061c89d224c2ee6fb24b9085694bacf5300eb072464a317bd9c0199f276ab |

The published interim projections match their verified reader outputs byte for byte.

### Completed B06 signed group

After X2 native cleanup and a separate readback GO, the independent reader authenticated all five arms at 08:56 UTC on 17 December 2026. It verified 488 native starts and reaps across 360 pool jobs and launched zero solver processes. Each arm used three slots with peak queue-job overlap of three. The readback used CPU 6, one math thread and a 7,168 MiB cgroup with swap disabled. Its reader and 12 Git children exited with zero survivors and the scope was inactive. The full projection matches the verified reader output byte for byte, and the first four arm records equal their published interim records. Git automatic repacking began at 08:48:31 UTC and overlapped X2. The operator excluded X2 timing and recorded no retry or limit error. [Full B06 signed projection](b06-signed-group.json)

All 48 signed settings are comparable across the five arms on the same outcome basis. Each arm has two analytical stops and 46 measured native balance failures. All settings have parent authority and W5 failure assessments within this focused matrix. Unavailable margins, authority limitations, raw-only attempts and failed native invocations were all zero. Classification, authority, travel intervals, starts per signed setting and gap dispositions stayed the same in every contrast. X2 used 46 signed native starts and 33 prerequisite starts.

| Focused contrast | Signed margins changed out of 48 | Maximum absolute margin delta (degrees) | Governor identities changed | Governor margin values changed |
| --- | ---: | ---: | ---: | ---: |
| Stock direct v1 to stock direct v2 | 0 | 0 | 0 | 0 |
| Stock direct v2 to stock powered v2 | 36 | 0.0013269321637903175 | 4 | 8 |
| Stock direct v2 to stock roll v2 | 0 | 0 | 0 | 0 |
| Stock direct v2 to stock reduced v2 | 36 | 0.0013269321637903175 | 4 | 8 |

The powered and combined arms have the same 36 margin changes, covering every LEVEL, FULL and STEADY setting. The 12 OFF margins stay exact. The largest absolute delta is tied at both signs of the 8 m/s initial STEADY nominal setting, from -6.958437276631989 to -6.95976420879578 degrees. The full projection lists each changed margin and exact governor entry. [Full B06 signed projection](b06-signed-group.json)

The historical combined arm left six 8 m/s, warm-expected, initial-launch high-pitch settings estimate-only. The new five-arm group measured all six. Each fresh row used one native start and retained a native balance failure with parent authority. Both signs have the same margin for each parent shown. The historical direct margins equal the fresh stock direct v1 values in the table. The initial OFF high-pitch settings remain separate analytical stops with zero starts. [Historical replay](../replay-b06.json)

| Historical omitted settings, both signs | Historical reduced | Fresh direct v1, direct v2 and roll v2 (degrees) | Fresh powered v2 and reduced v2 (degrees) |
| --- | --- | ---: | ---: |
| Initial LEVEL high, minus and plus | Estimate-only | -6.967208410937321 | -6.967201205885004 |
| Initial FULL high, minus and plus | Estimate-only | -6.943467685021624 | -6.943467437388856 |
| Initial STEADY high, minus and plus | Estimate-only | -6.9542942135620995 | -6.954279512719281 |

The historical comparison changed eight governor identities at 8 m/s, covering both signs and both the diagnostic and parent-qualified rankings at low and high pitch. The nearest low-pitch LEVEL margin in direct v2 was -6.977864039100952 degrees, with OFF at -6.977900666551078 degrees. In each powered contrast LEVEL governs at -6.9780204432415776 degrees, and the OFF margin stays exact. The speed-and-sign W5 winners move in the same two 8 m/s directions. At high pitch the six fresh measured failures keep LEVEL in both rankings. Its same-role margin changes from -6.967208410937321 to -6.967201205885004 degrees. The historical OFF analytical stop retains its separate margin. [Historical B06 governor review](https://github.com/M0ooBot/Optimizer/blob/a9cf3ddfd53b094db65d0f715af649589aecbd1a/docs/studies/fw-integration/m8/timed/B06.md)

| Historical entries | Historic direct to reduced | Fresh direct v2 to powered v2 or reduced v2 |
| --- | --- | --- |
| 8 m/s low, minus and plus, diagnostic and parent-qualified (4) | OFF to LEVEL | OFF to LEVEL, with the two parents still closely ranked |
| 8 m/s high, minus and plus, diagnostic and parent-qualified (4) | LEVEL to OFF after the native checks were omitted | LEVEL in both arms, with the measured margin change above |

All other governor identities and governor margin values stay the same in the powered contrasts. Both direct v1 to direct v2 and direct v2 to roll v2 preserve every governor identity and margin. This readback covers the focused B06 signed matrix. B19 signed evidence, full installed stock screens, qualified method decisions and delivery timing remain pending.

## B19 historical sign controls

The separate five-arm registration uses group SHA-256 faeb21f4b85c66f918e3cfa04f449536294148c1bb19645f39d57c4fcf51e135. It covers 16 historical sign-crossing roles and a 29-role dependency closure. The native checkpoint uses three workers, a 7,168 MiB total ceiling, CPU affinity 0-7 and one math thread per worker. [Group registration](../STATUS.md) [Checkpoint reader](../focused/CHECKPOINT-READBACK.md)

| Arm | Independent readback | Requested roles checked | Native starts and reaps verified |
| --- | --- | ---: | ---: |
| Stock direct v1 | Authenticated interim | 16 of 16 | 75 / 75 |
| Stock direct v2 | Authenticated interim | 16 of 16 | 75 / 75 |
| Stock powered v2 | Authenticated interim | 16 of 16 | 30 / 30 |
| Stock roll v2 | Authenticated interim | 16 of 16 | 75 / 75 |
| Stock reduced v2 | Authenticated in full group | 16 of 16 | 30 / 30 |

After native cleanup and separate readback GOs, the independent reader at 3629f6b02afb5846f3f753af6d540ef725d36c4c authenticated D1 at 09:11 UTC, D2 at 09:26 UTC, P2 at 09:33 UTC and R2 at 09:48 UTC on 17 December 2026. Each readback checked 29 pool jobs, three observed slots, a peak queue-job overlap of three and the start and reap totals above. Each set of 16 selected pitch observations matches the sealed historical role roster, with zero unavailable or rejected observations. Each attempt ledger recorded zero raw-only starts and zero failed native invocations. Each reader used CPU 6, one math thread and a 7,168 MiB cgroup with swap disabled. Each reader and its 15 Git children exited with zero survivors and every scope was inactive. The readbacks launched zero solver processes. [B19 D1 interim projection](b19-sign-direct-v1-interim.json) [B19 D2 interim projection](b19-sign-direct-v2-interim.json) [B19 P2 interim projection](b19-sign-powered-v2-interim.json) [B19 R2 interim projection](b19-sign-roll-v2-interim.json)

| Binding | SHA-256 |
| --- | --- |
| Stock direct v1 configuration | e62d6d94ef330a172f78012d244aecdca7413bc2ee2dbf6f29798711d1e3206c |
| Stock direct v2 configuration | bdfbb1fcc48a9110496c9a691e1ec54d722d5383b70cfeb9a8be73e0cab82a78 |
| Stock powered v2 configuration | 970bed4743b3db4eadb5e356b86143834527d325e1b2b2f3df0a6d0f2ba00a21 |
| Stock roll v2 configuration | de832b8c35959b296d0b4df1d38aea8af51273933c3e1a2d9a653c06430cd8f4 |
| Stock reduced v2 configuration | b673b37ceafc19b17f8709b920c84198a0104847f2904052a123abcfa1557f46 |
| Applied B19 storage calibration | 1c4e823fae085b73ed265a36e4722d28a3d48d241965802254b39817014a7046 |
| B19 D1 durable native compact | cd9139ef85752d80e8a9d2be209f64937b7dae8cdfde5b3a5c6c4cbd05cff673 |
| B19 D1 path-free interim projection | 176971d6a770cde472be55a8e6409bb01a591a39d73c4da9416ef8e5895ec942 |
| B19 D2 durable native compact | d54ec81a86548172ca0667ac506fb9d4868c593ba8a36209d61eb7f6068bcc5e |
| B19 D2 path-free interim projection | 564c2e64116b86872b542b267e1f3fd9df55720e1911e6fbb25136a34694b251 |
| B19 P2 durable native compact | 853c7a54b32b30b4ba9a3525aef432d978a0dbd0d90f77da311d5a7a59e68f5f |
| B19 P2 path-free interim projection | c269def67d85f634582be21d4b57fb92038d9c6f1eff38c50bdcba4689333479 |
| B19 R2 durable native compact | d0b3b20c7b288be4f913282917a9566a2d29488d595473f728ae08a61a837505 |
| B19 R2 path-free interim projection | 087336ed7f501c82c6c471bb3ac3f26ae90024fb8b2972c566b3bc57b265e4c3 |
| B19 X2 durable native compact | 2323cfd9ef91ed663860fbed95797b4075763850440370055490ab32ae917a2a |
| Full B19 sign projection | 5eab74c76543f9929a8ac0fdead8880b04442ee92fa51a51fe403140f5fd39f5 |
| Complete 33-role focused sign continuity | d8222ab8a7ab325d24ca139fe58ed9c521223002c5e6738063bf237910883831 |

The published interim projections match the verified reader outputs byte for byte and contain zero cross-arm comparisons. The complete readback below authenticated all five checkpoints.

### Completed B19 historical sign group

After X2 native cleanup and a separate readback GO, the independent reader authenticated all five arms at 09:57 UTC on 17 December 2026. It verified 285 native starts and reaps across 145 pool jobs and launched zero solver processes. Each arm used three slots with a peak queue-job overlap of three. The readback used CPU 6, one math thread and a 7,168 MiB cgroup with swap disabled. Its reader and 15 Git children exited with zero survivors and the scope was inactive. The full projection matches the verified reader output byte for byte, and the four earlier arm records match their interim projections. [Full B19 sign projection](b19-sign-group.json)

| Focused contrast | Comparable roles | Nonzero reversals | Exact-zero transitions | Maximum absolute pitch delta (N m) |
| --- | ---: | ---: | ---: | ---: |
| Stock direct v1 to stock direct v2 | 16 of 16 | 0 | 0 | 2.5153490401663703e-16 |
| Stock direct v2 to stock powered v2 | 16 of 16 | 16 | 0 | 0.0001890329710243291 |
| Stock direct v2 to stock roll v2 | 16 of 16 | 0 | 0 | 0 |
| Stock direct v2 to stock reduced v2 | 16 of 16 | 16 | 0 | 0.0001890329710243291 |

All 16 roles contributed to each comparison, with zero unavailable or rejected observations. The fresh stock direct v1 values exactly match the archived cold direct v1 observations. The largest direct v1 to direct v2 change occurred at warm-high.launch.established.level, from 2.7378968874976553e-05 to 2.7378968874725018e-05 N m. Stock powered v2 and stock reduced v2 had identical pitch values on the observed roles. Each contrast reproduced ten positive-to-negative and six negative-to-positive historical reversals. Their largest change occurred at design-expected.launch.established.full, from 4.0276571542395556e-05 to -0.00014875639948193353 N m. [Full B19 sign projection](b19-sign-group.json)

## Continuity across all 33 historical pitch roles

The continuity generator at 8bc5f8c639cc2f1717bedcfa3bbfbb83dae56411 used the B06 sign projection committed at ced3c1f64b558a0c39dec81481302238fe393b6c and the verified B19 full projection, with both exact report digests. It authenticated and counted 17 B06 and 16 B19 physical roles for every registered contrast. The earlier B06-only snapshot remains byte-identical and the complete ledger retains its exact B06 entries. [Continuity procedure](../continuity/README.md) [Earlier B06-only continuity projection](b06-sign-continuity.json) [Complete 33-role continuity projection](historical-sign-continuity.json)

Both powered contrasts reproduce all 33 historical reversal directions across all four archived pairs for each wing. Each has 17 positive-to-negative and 16 negative-to-positive reversals, with zero transitions to or from exact zero. The direct v1 to direct v2 and direct v2 to roll v2 contrasts have zero sign changes across both wings. The signed pitch residual and its modeled body-axis Y alias count once. The historical replay retains the separate AVL Y moment. Full installed stock and corrected installed D/AD observations remain pending on every role. The focused sign results cover the 33 historical roles. The broader mission, signed-roll and method decisions use their own registered evidence.

## B19 signed-roll matrix

The separate five-arm signed group uses SHA-256 419dbd5fd07b8b48e52f16c1b809a36bacbe849b5717f3a4b07698898749a294. Each arm includes 48 signed settings and 24 prerequisite roles. The native checkpoint uses three workers, a 7,168 MiB total ceiling, CPU affinity 0-7 and one math thread per worker. [Signed scope](../focused/SIGNED.md) [Independent reader](../focused/CHECKPOINT-READBACK.md)

| Arm | Independent readback | Signed settings checked | Native starts and reaps verified |
| --- | --- | ---: | ---: |
| Stock direct v1 | Authenticated interim | 48 of 48 | 158 / 158 |
| Stock direct v2 | Authenticated interim | 48 of 48 | 158 / 158 |
| Stock powered v2 | Authenticated interim | 48 of 48 | 123 / 123 |
| Stock roll v2 | Authenticated interim | 48 of 48 | 158 / 158 |
| Stock reduced v2 | Authenticated in full group | 48 of 48 | 123 / 123 |

The operator's first direct invocation of the P2 wrapper returned a permission error before allocating a checkpoint or starting a worker. The operator then invoked the same reviewed wrapper through Bash, which produced the single P2 checkpoint.

After native cleanup and separate readback GOs, the independent reader at 3629f6b02afb5846f3f753af6d540ef725d36c4c authenticated D1 at 10:28 UTC, D2 at 10:59 UTC, P2 at 11:24 UTC and R2 at 11:54 UTC on 17 December 2026. Each readback checked 72 pool jobs, three observed slots, a peak queue-job overlap of three and the start and reap totals above. Each readback used CPU 6, one math thread and a 7,168 MiB cgroup with swap disabled. Each reader and its 12 Git children exited with zero survivors and every scope was inactive. The readbacks launched zero solver processes and made zero cross-arm comparisons. [B19 signed D1 interim projection](b19-signed-direct-v1-interim.json) [B19 signed D2 interim projection](b19-signed-direct-v2-interim.json) [B19 signed P2 interim projection](b19-signed-powered-v2-interim.json) [B19 signed R2 interim projection](b19-signed-roll-v2-interim.json)

Each interim arm had 48 balanced native probes with finite travel margins. The 36 settings with parent authority received a focused W5 pass assessment. The 12 settings on the 8 m/s initial LEVEL and FULL parents remain unresolved for W5 because parent authority was unavailable. Each of those parents accounts for both signs at low, nominal and high pitch. The initial STEADY parent and the established LEVEL and STEADY parents had authority on all six settings each. Each arm recorded zero analytical stops, native balance failures, raw-only attempts or failed invocations. Each arm used 96 native starts on the 48 signed settings. Prerequisites accounted for 62 starts each in D1, D2 and R2 and 27 in P2. Each projection retains all margins, the 12 authority gaps and the distinct diagnostic and authority-qualified governor fields. [B19 signed D1 interim projection](b19-signed-direct-v1-interim.json) [B19 signed D2 interim projection](b19-signed-direct-v2-interim.json) [B19 signed P2 interim projection](b19-signed-powered-v2-interim.json) [B19 signed R2 interim projection](b19-signed-roll-v2-interim.json)

| Binding | SHA-256 |
| --- | --- |
| Stock direct v1 configuration | e62d6d94ef330a172f78012d244aecdca7413bc2ee2dbf6f29798711d1e3206c |
| Stock direct v2 configuration | bdfbb1fcc48a9110496c9a691e1ec54d722d5383b70cfeb9a8be73e0cab82a78 |
| Stock powered v2 configuration | 970bed4743b3db4eadb5e356b86143834527d325e1b2b2f3df0a6d0f2ba00a21 |
| Stock roll v2 configuration | de832b8c35959b296d0b4df1d38aea8af51273933c3e1a2d9a653c06430cd8f4 |
| Stock reduced v2 configuration | b673b37ceafc19b17f8709b920c84198a0104847f2904052a123abcfa1557f46 |
| Applied B19 storage calibration | 1c4e823fae085b73ed265a36e4722d28a3d48d241965802254b39817014a7046 |
| B19 signed D1 durable native compact | ea6ca2e619a878f61ba99ab7e794ccfb84646746cd3eb4e8066babddd2518a7e |
| B19 signed D1 path-free interim projection | db2129e9cc9701bb69f2e65dc92b5bb86eba55cf8dd5fd4a29a9c87f16b9cac6 |
| B19 signed D2 durable native compact | 589a3cc1fa0b33da9601edbb83de0ec573f5e4625648512af1fa2a1be3570b7e |
| B19 signed D2 path-free interim projection | 36e1ed01db680e76ca4392cc78e3f84474ea8254e7cf842c7673906acaeab4cc |
| B19 signed P2 durable native compact | 92e1fd0148e495e740a323c72573bb0a046a22e0d593fb6c2a8bc39e746ee639 |
| B19 signed P2 path-free interim projection | 9870f189223c0f5eb226dbb7fb148d6e369b5a977ed02ebc2f2103c0a753836c |
| B19 signed R2 durable native compact | 59b375d112514eaf305c490795d909039793502d6bf6db20b9a2ef4f34dbf051 |
| B19 signed R2 path-free interim projection | 970fdaba928bf40c94c3c84dd9afaa3eac5e061cbf83db78ed25bb3ed3a22929 |
| B19 signed X2 durable native compact | 994efda7f2174f604710be70118251155e158088dd8525626b39e9c531194f3d |
| Full B19 signed projection | da0036cde261793491f93f550ae47f653907a97b27fb1aaac6fb871fcbd20335 |

The published interim projections match their verified reader outputs byte for byte.

### Completed B19 signed group

After X2 native cleanup and a separate readback GO, the independent reader authenticated all five arms at 12:19 UTC on 17 December 2026. It verified 720 native starts and reaps across 360 pool jobs and launched zero solver processes. The five arms each used three slots with a peak queue-job overlap of three. The readback used CPU 6, one math thread and a 7,168 MiB cgroup with swap disabled. Its reader and 12 Git children exited with zero survivors and the scope was inactive. The full projection matches the verified output byte for byte and preserves the four previous arm records exactly. [Full B19 signed projection](b19-signed-group.json)

All 48 settings had comparable balanced native outcomes and finite margins in every arm. Each arm recorded 36 W5 passes with parent authority and 12 unresolved assessments for absent parent authority. The 8 m/s initial LEVEL and FULL parents each account for six unresolved settings. Neither setting coverage nor assessment under parent authority changed in any contrast. No analytical stops, native balance failures, raw-only attempts or failed invocations were recorded. Each arm used 96 starts on the signed settings. D1, D2 and R2 each used 62 prerequisite starts, and P2 and X2 each used 27.

| Focused contrast | Signed margins changed out of 48 | Maximum absolute margin delta (degrees) | Governor identities, ties or margins changed |
| --- | ---: | ---: | ---: |
| Stock direct v1 to stock direct v2 | 0 | 0 | 0 |
| Stock direct v2 to stock powered v2 | 30 | 0.0020176696518072745 | 0 |
| Stock direct v2 to stock roll v2 | 0 | 0 | 0 |
| Stock direct v2 to stock reduced v2 | 30 | 0.0020176696518072745 | 0 |

The powered and combined arms have identical margins on all 48 settings. Each contrast against direct v2 changes the six margins on each of five parents, initial FULL and STEADY and established FULL, LEVEL and STEADY. Both OFF parents and initial LEVEL are exact across all five arms. The largest change is tied at the two signs of established STEADY nominal pitch, from 2.805643525472 to 2.8076611951238073 degrees. The register retains all 30 numerical differences, outcome bases and assessments. No comparison changed classification, parent authority, travel interval, start count per signed setting or gap disposition. Both the diagnostic and authority-qualified governor rankings retain the same governing identities, ties and margins. The overall W5 winners by speed and sign also agree. [Full B19 signed projection](b19-signed-group.json)

The four historical LEVEL and STEADY parent roles each have all six signed settings in every arm. This covers both signs at low, nominal and high pitch. Initial LEVEL remains numerically balanced with no parent authority. The other three parents have authority on all measured settings and retain W5 pass assessments. [Historical coverage decision](../STATUS.md) [Historical deck scope](../AD-COVERAGE.md)

| Parent | Settings checked per arm | W5 disposition in every arm | Maximum absolute delta for either powered contrast (degrees) |
| --- | ---: | --- | ---: |
| 8 m/s initial LEVEL | 6 | Unresolved, no parent authority | 0 |
| 8 m/s initial STEADY | 6 | Pass | 3.3897540010485727e-06 |
| 10 m/s established LEVEL | 6 | Pass | 0.00022139079672722772 |
| 10 m/s established STEADY | 6 | Pass | 0.0020176696518072745 |

## Totals for the four focused stock groups

| Group | Authenticated arms | Requested roles per arm | Verified observations across arms | Pool jobs | Native starts and reaps |
| --- | ---: | ---: | ---: | ---: | ---: |
| B06 historical sign | 5 | 17 | 85 | 165 | 348 / 348 |
| B06 signed roll | 5 | 48 | 240 | 360 | 488 / 488 |
| B19 historical sign | 5 | 16 | 80 | 145 | 285 / 285 |
| B19 signed roll | 5 | 48 | 240 | 360 | 720 / 720 |
| Total | 20 | 129 across the four scopes | 645 | 1,030 | 1,841 / 1,841 |

The groups account for 33 historical pitch roles and 96 signed settings across the two wings. Observations count each requested role once per arm. Pool jobs include each arm's prerequisites. The start and reap totals count each authenticated arm once. All four groups supply four registered contrasts, with zero unavailable numerical observations. The B19 signed group retains 12 settings without parent authority in each arm. Full installed stock, corrected installed D/AD, broader support and diagnostic coverage, qualification and delivery timing remain separate gates. [B06 sign](b06-sign-group.json) [B06 signed](b06-signed-group.json) [B19 sign](b19-sign-group.json) [B19 signed](b19-signed-group.json)
