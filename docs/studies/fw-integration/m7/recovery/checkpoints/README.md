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
| Stock reduced v2 | Pending | | |

After native cleanup and separate readback GOs, the independent reader at 3629f6b02afb5846f3f753af6d540ef725d36c4c authenticated the D1 report at 08:14 UTC, the D2 report at 08:26 UTC, the P2 report at 08:35 UTC and the R2 report at 08:47 UTC on 17 December 2026. Each readback checked 72 pool jobs, three observed slots, a peak queue-job overlap of three and the start and reap totals above. Each reader used CPU 6, one math thread and a 7,168 MiB cgroup with swap disabled. Each reader and its 12 Git children exited with zero survivors. All scopes were inactive. The readbacks launched zero solver processes and made zero cross-arm comparisons.

Each arm recorded two analytical stops at warm-expected.launch.initial.off, one in each direction at high pitch, with an inverted travel interval of [0.2850999999999999, -0.2850999999999999] degrees. The analytical stops used zero native starts and each had a -0.5701999999999998-degree margin. In each arm the other 46 settings returned native balance failures with one native start per setting. An endpoint balance failure is a measured trim outcome. The attempt ledgers recorded zero raw-only starts and zero failed native invocations. Prerequisites accounted for 64 starts each in D1, D2 and R2 and 33 in P2. All 48 settings per arm had numeric margins, parent authority and a W5 failure assessment within the focused matrix. Each projection retains the outcome basis, numerical value, state and gap digests, and diagnostic and authority-qualified governors. [Signed D1 interim projection](b06-signed-direct-v1-interim.json) [Signed D2 interim projection](b06-signed-direct-v2-interim.json) [Signed P2 interim projection](b06-signed-powered-v2-interim.json) [Signed R2 interim projection](b06-signed-roll-v2-interim.json)

| Binding | SHA-256 |
| --- | --- |
| Stock direct v1 configuration | e62d6d94ef330a172f78012d244aecdca7413bc2ee2dbf6f29798711d1e3206c |
| Stock direct v2 configuration | bdfbb1fcc48a9110496c9a691e1ec54d722d5383b70cfeb9a8be73e0cab82a78 |
| Stock powered v2 configuration | 970bed4743b3db4eadb5e356b86143834527d325e1b2b2f3df0a6d0f2ba00a21 |
| Stock roll v2 configuration | de832b8c35959b296d0b4df1d38aea8af51273933c3e1a2d9a653c06430cd8f4 |
| Applied B06 storage calibration | 3b2fc6a14eae877c9cacaf420033fc82e75f99eeb538a88bfac0fd6d2e9d03e9 |
| Signed D1 durable native compact | e036a741415347dacb53c1695dfbe0de450ef7467bfdb47aa2c0ab6816422063 |
| Signed D1 path-free interim projection | 0b681f84eec851239a5020469a030d8f3b7b3dd75d403e06546dbebcf0d5fa4a |
| Signed D2 durable native compact | 9357fcf87fb5b31807c5594e7ebb78065734c400cb13002442fd11f909bc116c |
| Signed D2 path-free interim projection | 87e86011df75fcbc9d213dd01dba34cbede789ec5f45cbc1f5afb56e894afe1b |
| Signed P2 durable native compact | 7035ea6edbac140b93d623ebe3dd262bcb0e9c95c4b55ffa3ac646aa5f523324 |
| Signed P2 path-free interim projection | aec66258f96a6aada3fff667d0006915aa0de89f2f080ad7ea6dc85c3693e2cc |
| Signed R2 durable native compact | 9ac9a8ab54a7241130f50c536cad5cdd9a6b00a22ef5e69d28d766082f0ac82d |
| Signed R2 path-free interim projection | 5217393bdb4ea5ce0ea67b6c389b21700da2692765ad1d75850ad21342ab3978 |

The published interim projections match their verified reader outputs byte for byte. Signed cross-arm comparisons require all five authenticated checkpoints.
