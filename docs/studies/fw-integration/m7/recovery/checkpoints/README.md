# Focused checkpoint progress

## B06 historical sign controls

The five-arm registration uses group SHA-256 2e8f91a13339308ab8240496336d3780393e1509b4ca8aacd4761410313f121a. It covers 17 historical sign-crossing roles and a 33-role dependency closure. The native checkpoint profile specifies three workers, a 7,168 MiB total ceiling, CPU affinity 0-7 and one math thread per worker. [Group registration](../STATUS.md) [Checkpoint reader](../focused/CHECKPOINT-READBACK.md)

| Arm | Independent readback | Requested roles checked | Native starts and reaps verified |
| --- | --- | ---: | ---: |
| Stock direct v1 | Authenticated interim | 17 of 17 | 84 / 84 |
| Stock direct v2 | Pending in this ledger | | |
| Stock powered v2 | Pending in this ledger | | |
| Stock roll v2 | Pending in this ledger | | |
| Stock reduced v2 | Pending in this ledger | | |

On 17 December 2026 at 05:58:07 UTC, the initial D1 operator helper failed its startup guard with an ImportError. Its filename, operator.py, shadowed the Python standard-library operator module. The guard exited before cgroup creation, harness staging or worker launch. The failed guard was retained. A fresh explicit GO authorized the uniquely named helper under isolated Python. D1 completed with 84 AVL starts and reaps and no surviving worker groups.

After native cleanup and a separate GO, the independent reader at 3629f6b02afb5846f3f753af6d540ef725d36c4c reopened D1 at 06:06 UTC under the live reservation. The reader used only CPU 6, one math thread and a 7,168 MiB cgroup with swap disabled. Its reader/writer and all 15 Git children exited with zero survivors. It launched zero solver processes. The audit verified 17 selected pitch observations and reported zero unavailable or rejected roles. The recorded native pool finished 33 jobs with three observed slots and a peak queue-job overlap of three. [D1 interim projection](b06-sign-direct-v1-interim.json)

| Binding | SHA-256 |
| --- | --- |
| Stock direct v1 configuration | e62d6d94ef330a172f78012d244aecdca7413bc2ee2dbf6f29798711d1e3206c |
| Applied B06 storage calibration | 3b2fc6a14eae877c9cacaf420033fc82e75f99eeb538a88bfac0fd6d2e9d03e9 |
| D1 path-free interim projection | bb95ba1f88c8c8ee279ceb768f233f2a717159ee5384850440e7d52025d4df1a |

The copied projection matches the private reader output byte for byte and passed the field and path checks. Each operator alias identifies a retained local checkpoint. Readback starts only after operator cleanup and a readback GO. Use the final arm's window to authenticate the complete five-arm group for matched comparisons. The D1 projection records a single arm and contains zero cross-arm comparisons. [D1 interim projection](b06-sign-direct-v1-interim.json)
