# Focused checkpoint progress

## B06 historical sign controls

The five-arm registration uses group SHA-256 2e8f91a13339308ab8240496336d3780393e1509b4ca8aacd4761410313f121a. It covers 17 historical sign-crossing roles and a 33-role dependency closure. The native checkpoint profile specifies three workers, a 7,168 MiB total ceiling, CPU affinity 0-7 and one math thread per worker. [Group registration](../STATUS.md) [Checkpoint reader](../focused/CHECKPOINT-READBACK.md)

| Arm | Independent readback | Requested roles checked | Native starts and reaps verified |
| --- | --- | ---: | ---: |
| Stock direct v1 | Authenticated interim | 17 of 17 | 84 / 84 |
| Stock direct v2 | Authenticated interim | 17 of 17 | 84 / 84 |
| Stock powered v2 | Authenticated interim | 17 of 17 | 48 / 48 |
| Stock roll v2 | Authenticated interim | 17 of 17 | 84 / 84 |
| Stock reduced v2 | Pending in this ledger | | |

On 17 December 2026 at 05:58:07 UTC, the initial D1 operator helper failed its startup guard with an ImportError. Its filename, operator.py, shadowed the Python standard-library operator module. The guard exited before cgroup creation, harness staging or worker launch. The failed guard was retained. A fresh explicit GO authorized the uniquely named helper under isolated Python. D1 completed with 84 AVL starts and reaps and no surviving worker groups.

After native cleanup and separate readback GOs, the independent reader at 3629f6b02afb5846f3f753af6d540ef725d36c4c reopened D1 at 06:06 UTC, D2 at 06:16 UTC, P2 at 07:24 UTC and R2 at 07:33 UTC under their live reservations. D2's durable native completion and cleanup were confirmed at 06:15:38 UTC. The launcher verified the durable P2 and R2 native compact digests before readback. Each reader used CPU 6, one math thread and a 7,168 MiB cgroup with swap disabled. Each reader/writer and all 15 Git children exited with zero survivors. The readbacks launched zero solver processes. Each audit verified 17 selected pitch observations with zero unavailable or rejected roles. Each recorded native pool finished 33 jobs with three observed slots and a peak queue-job overlap of three. [D1 interim projection](b06-sign-direct-v1-interim.json) [D2 interim projection](b06-sign-direct-v2-interim.json) [P2 interim projection](b06-sign-powered-v2-interim.json) [R2 interim projection](b06-sign-roll-v2-interim.json)

| Binding | SHA-256 |
| --- | --- |
| Stock direct v1 configuration | e62d6d94ef330a172f78012d244aecdca7413bc2ee2dbf6f29798711d1e3206c |
| Stock direct v2 configuration | bdfbb1fcc48a9110496c9a691e1ec54d722d5383b70cfeb9a8be73e0cab82a78 |
| Stock powered v2 configuration | 970bed4743b3db4eadb5e356b86143834527d325e1b2b2f3df0a6d0f2ba00a21 |
| Stock roll v2 configuration | de832b8c35959b296d0b4df1d38aea8af51273933c3e1a2d9a653c06430cd8f4 |
| Applied B06 storage calibration | 3b2fc6a14eae877c9cacaf420033fc82e75f99eeb538a88bfac0fd6d2e9d03e9 |
| D1 path-free interim projection | bb95ba1f88c8c8ee279ceb768f233f2a717159ee5384850440e7d52025d4df1a |
| D2 path-free interim projection | f6635f600080ee7cf1523799c4f4467091477c1a4351d4ec204c22c0b1a84172 |
| P2 durable native compact | 4086f52cb09ab3dcbeaee60e09991185456fefb8df55906c277e930e520bd441 |
| P2 path-free interim projection | 44d99eb4c49b2bc33ea806cee5a976544c0aabca12a4cca6219cf969beb7417b |
| R2 durable native compact | dc497b1eb07f00b0814bcc5a43b6d0e3ba071bf46f0a27781e37a4119b2d4582 |
| R2 path-free interim projection | 9a9a0cb5352a54666c1a71eebd26b89e56245a100c265f41af690e3fd5a615ce |

All four published projections match their private reader outputs byte for byte and passed the field and path checks. Each operator alias identifies a retained local checkpoint. Readback starts only after operator cleanup and a readback GO. Use the final arm's window to authenticate the complete five-arm group for matched comparisons. Each interim projection records a single arm and contains zero cross-arm comparisons. [D1 interim projection](b06-sign-direct-v1-interim.json) [D2 interim projection](b06-sign-direct-v2-interim.json) [P2 interim projection](b06-sign-powered-v2-interim.json) [R2 interim projection](b06-sign-roll-v2-interim.json)
