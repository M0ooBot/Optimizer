# Numbered heartbeat disk rehearsal result

The approved 600-second disk-only rehearsal ran on 17 December 2026. A held the reservation from 22:22:11.612632 to 22:26:36 UTC. One Windows publisher and one WSL consumer completed the two synthetic rosters and a detached full archive on the actual NTFS/DrvFS mount. Independent Windows and Linux closure checks returned zero before release. The fixture used no stock helper, Git session, solver, registration, service or reader.

| Original consumer operation | Final head or count | Measured elapsed upper bound |
| --- | ---: | ---: |
| Strict prefix gate | 180 finals | 1.234063433 s |
| Hot poll after five appends | Index 184 | 48.267908 ms |
| Strict late seed | 6,293 finals | 42.023391995 s |
| Hot poll after eight appends | Index 6,300 | 63.782372 ms |
| Detached archive | 6,301 finals | 11.308913420 s |

The large strict seed took longer than the roughly 26-second estimate. It loaded a realistic late cursor for the bounded poll. The guest ran the complete archive once, after the Windows owner's original publisher wait, and verified late indices 6,292 and 6,300 against their earlier raw hashes. All four immutable guest acknowledgement hashes matched the Windows terminal. Outside closure joined those results to the original waits and targeted absence checks without repeating the 6,301-file archive.

The two subjects held 6,486 heartbeat files, 6,490 total regular files and five directories. Windows measured 1,791,962 logical file bytes and 1,817,920 bytes of attributable file-data allocation with a 4,096-byte cluster. File-record and directory-index allocation were unavailable. Native Windows volume free space increased by 208,896 bytes between samples. That figure covers the shared volume and carries no fixture attribution. The guest worked on CPU 0 with one math thread, a 1 GiB hard memory limit and zero swap. Its kernel scope recorded 17,801,216 bytes peak memory and 2,885,527 microseconds of CPU use.

The publisher, its original Windows owner, the original WSL client and its original Windows owner had observed exit zero. Both attached passive monitor tool waits and both independent close commands also returned zero. A separately observed original Windows generations, the guest and its physical scope absent at 22:26:01.2527759 and 22:26:30.4872163 UTC. The independent Windows checks ran at 22:26:15–16 UTC, and the independent Linux checks and closure ran at 22:26:26 UTC.

| Evidence | SHA-256 |
| --- | --- |
| Windows publisher terminal and allocation | ec371efb36a80347d6247c62ec314d1573fd2b1289e697e3908dde228b8cec04 |
| Original Windows publisher wait | b16d7ecfbb8f9e9088cda4e60ed4dd0a1188cd228bb4dfa15fd19ecc3035b1f3 |
| Original Windows owner wait and targeted closure | 9d2ee45697fb8c1a6b60c4ece92082602cf16884e1a33fe922e0ccaecd7ea4fd |
| Original guest process | e50ef26574804ab485dde4e7f5e968781e91cfe904a0eb8dbc7688326d5ea368 |
| Guest result and detached archive | 7fc5590571c76f4296fb2ef051ff0c513027963719b260bdf2abb7cac7ba2090 |
| Guest terminal | c0864a68099753ea5ff19dd46bf5757ac59eb4d4ff3a11d428ec291fda7a5541 |
| Original WSL client wait | 2aa029958acd777115b76b2ca73f4c29a2f15f67e2efbe598c65770957a85e8f |
| Original Windows WSL owner wait and targeted closure | 457e1b0acc5ebce61b350fce5263314abb0e0cfad69890897ad0145a29f4ee65 |
| Independent outside Windows closure | 5bfd9a6573aa8e94c6c4c09ba60f96f1586ae788d3a0e536547c9cb91fe57a81 |
| Independent joined Linux closure | 3c9c36464cd89d7ed7598a632ed613a789f920103a3551aeb35a6b16b2631deb |

These are real measurement brackets from one mount observation with rapid synthetic publication and no cache flush. Continuous 6,300-second cadence, cache-cold I/O, operational helper attribution, matched arm acceptance and speed credit remain outside this result. Plan native polling around the bounded read path and reserve separate time for one full archive after genuine finish and original process settlement.
