# A-PULSE-01 held before paired heartbeat observation

The 17 December 2026 positive Windows–WSL fixture ran under a 360 s reservation beginning at 20:04:25.001722 UTC. The Windows producer completed its own sequence and exited zero. The WSL worker failed during its initial capacity check before opening a heartbeat. The combined fixture is held. A verified process and cgroup absence at 20:07:01 UTC and released the holder at 20:07:08 UTC. This was one disposable positive fixture. It produced no stock-helper, early-exit variant, solver, saved-data or registration evidence. [B’s fixture-only decision](https://github.com/M0ooBot/Optimizer/commit/661a080a) · [Reviewed plan](PLAN.md)

## Activation and exit

| UTC | Observation |
| --- | --- |
| 20:04:54.779 to 20:04:55.587 | The original Windows owner started one publisher. The publisher opened the first finalized file with a held handle and sealed readiness. |
| 20:04:59.407 to 20:05:06.347 | A supplied Windows producer-runner digest `3ca63b7f` to the guest-staging argument that expected Windows guest-owner digest `94436825`. The first stage exited 1 before dispatch. By 20:05:03.015 A had observed the failure and verified that both guest request and dispatch records were absent. A separately approved the corrected inert stage. It exited 0 between 20:05:05.896 and 20:05:06.347. |
| 20:05:36.534 to 20:05:36.789 | One actual guest dispatch started one original WSL client. The guest raised `AttributeError` at `PosixPath.statvfs()` in its first filesystem-capacity check. The client exited 1 at 20:05:36.696779 and its owner directly observed the exit at 20:05:36.788484. |
| 20:06:25.613 to 20:06:25.651 | The Windows publisher closed its original held handle, sealed its Windows-only result, and exited 0 at 20:06:25.629857. Its original owner observed the exit at 20:06:25.651119. |
| 20:07:01 to 20:07:08 | Independent checks at 20:07:01 and 20:07:05 confirmed both Windows owner consoles, the producer and WSL client absent, the guest cgroup absent, and the holder identity intact before A released it. |

The guest retained its one-shot claim and held receipt. Its original client yielded zero stdout bytes and 878 stderr bytes, with no capture overflow. The traceback establishes the invalid filesystem-capacity call. The failure preceded the guest-start receipt, so no live guest worker PID/start generation or cgroup path was captured by the worker. The exact user scope and physical cgroup were checked independently at cleanup. The separate original guest-owner console exited 0 after its child’s verified exit 1. The Windows publisher’s original owner console separately exited 0.

## Windows-only observations

The producer held finalized index zero open for 90.029 s and obtained the same raw digest before and after later publications. It reported final index 87 and no producer failure. Retained Windows files independently showed the complete positive sequence 0–87, no pending file, and 24,200 logical bytes. The complete Windows subject contained 107 files and 30,050 logical bytes, including fixture evidence and metadata files. Positive producer timestamps were 1,002–1,066 ms apart. This is publisher timestamp cadence. The guest produced no held descriptor, overlap, gate and poll latency, negative-case decisions, or final ordered cross-platform archive.

| Fixture branch | Retained finalized indices | Retained pending files |
| --- | --- | ---: |
| Positive | 0–87 | 0 |
| Deliberate destination collision | 0 | 1 |
| Interrupted pending | None | 1 |
| Stale and future | 0 each | 0 |
| Gap | 0 and 2 | 0 |
| Malformed and wrong identity | 0 each | 0 |

The seven negative branches retained seven finalized records and two pending files totaling 1,927 logical bytes. The Windows producer’s deliberate collision retained native error 183 at `publish_no_replace`. Those files and the producer-side collision evidence do not establish consumer behavior. Total heartbeat payload was 26,127 logical bytes, excluding metadata. At 20:05:45 UTC, after the guest client exited and while the Windows producer remained live, the owner and producer samples recorded 0.594 s and 2.594 s cumulative CPU and working sets of 109,780,992 B and 188,313,600 B. The early guest-client sample was 8,269,824 B working set. These were sampled process costs. Two supplemental Windows-only absence checks at 20:07:36.273 and 20:07:36.511 corroborated the original owner and producer exits after release. They were separate from A’s earlier release checks.

## Retained seals

| Evidence | Raw SHA-256 |
| --- | --- |
| Positive fixture manifest | `69e0cd24b788b1ac2ecd87dafd63b501e247c3a7063db2ce67186d2236859eee` |
| Windows owner start and ready | `7de4abd85d97f6127913f2f2776674074fbe8ca7dee42cdc5e287c909a2245c2` · `1b238d2681dbc8082d70bf4de7acf2d99e64f54a278d09d22346f9ca0ed328dd` |
| Corrected guest request and dispatch | `65da12ebab1bb898cf4176d2d437838027f1f6ab1962d8332e0e3cd84f982c7c` · `d9d713471515f5e79c87c10ef4fff324ad02041b2ad8f41a6ae15cd916b8e38e` |
| Guest-held receipt and original Windows WSL-client exit | `aef521dfdde5f7f030268a99f09161db1b91f512c10ce5bb75e4b900d3023a85` · `d9adc87d4332ffe6e45a4d3e8b35d99ee716206a672bba80914bf12d26510f7e` |
| Original client raw stderr | `af18fdf3173c4b16ebca90e58359dd013127f28bb96f3d61bba48b8bec9092fb` |
| Windows-held index zero and final index 87 | `6440d1d7b88e330feb2a4690120370209fe830581e00c8df1138b52ab9f8651b` · `19387b197a0e98f02ba8ec2af71cb8a3af77dd66f5d0227be8dc47898f9e684a` |
| Deliberate collision | `26f24481fae2018c2ae8a2df5276bf9a1b2134da72846e7bb4a65c5bde0d7302` |
| Windows fixture closure and producer terminal | `2170f91ae5ede134b5ce2d38628496674f0a62780522536e4068a2e0c77c774a` · `187a53ab3b78612183a4319fbe74586c62d038170d276e6014efd66bedacc4c8` |
| Original owner’s actual producer wait | `233c144a0bc34e08a44148d16a8f433008fc4a80e9d586f734aaa2d2debc355d` |
| Windows process-cost sample | `4e9688a7dee3474e11939481a24cc2c209bc76eb05a5d15f0cb417dc12b237db` |
| Supplemental Windows-only final join and ordered positive heartbeat index | `0d877d2703a95f92fded3b298e73435fb6010fc88309f701cda06460d28a842d` · `2930e2b8775a3aa7cb5357a0761acd9897045d0c2878f557d98a4020c6cc5f08` |
