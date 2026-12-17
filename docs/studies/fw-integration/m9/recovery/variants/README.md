# C-STORAGE-02 B19 storage variants

All four methods restored and reopened the sealed B19 warm 1 stock direct publication. Each retained loose v1 tree matched **2,795 files and 806,429,904 logical bytes**, including all original Flow5 evidence. Each reported **1,042,415,616 allocated tree bytes**. Every arm missed the 30 s added-publication target and 10 s stretch target by the time the saved run first became visible. [Registered protocol](../VARIANTS.md) · [Fixed source](../SOURCES.md)

The arms ran once in order using the same verified read-only Linux input. Filesystem caching was uncontrolled. The earlier loose-file control measured 62.027 s for its narrower write-and-rename interval. The variant visibility interval also includes the pre-rename stages below. This block supplies offline parity and storage observations. Installed MCP and Plane UI readback, delivery timing and qualification remain pending. [Loose-file control](../baseline/README.md)

## Elapsed times and target misses

All values are seconds from the start of each arm. Visible measures elapsed time through the successful no-replace rename receipt. The saved run becomes visible within the native rename call. Verified wall includes the post-rename directory sync, full canonical readback and cleanup. Positive deltas are misses against the stated target.

| Method | Visible | Visible Δ vs 30 s | Visible Δ vs 10 s | Verified wall | Verified Δ vs 30 s | Verified Δ vs 10 s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Archive | 137.023 | +107.023 | +127.023 | 227.661 | +197.661 | +217.661 |
| Chunked | 154.964 | +124.964 | +144.964 | 238.396 | +208.396 | +228.396 |
| Dedup | 161.965 | +131.965 | +151.965 | 250.869 | +220.869 | +240.869 |
| Incremental | 122.742 | +92.742 | +112.742 | 209.241 | +179.241 | +199.241 |

The native one-byte gate occupied 5.086 s of guarded subprocess time. The shared Linux input preparation occupied 18.236 s. The four method subprocesses occupied 229.636 s, 239.675 s, 252.737 s and 211.502 s in registered order. The sum of all six child spans was 956.872 s, with 989 s under reservation.

| Recorded phase, s | Archive | Chunked | Dedup | Incremental |
| --- | ---: | ---: | ---: | ---: |
| Source scan and capacity | 0.056 | 0.050 | 0.047 | 0.044 |
| Verify Linux input inventory | 0.444 | 0.485 | 0.504 | 0.420 |
| Encode, including Linux I/O | 5.432 | 5.280 | 1.015 | — |
| Transfer, write and close | 16.091 | 13.077 | 44.761 | 75.944 |
| Verify transferred package digests | 1.004 | 1.348 | 2.688 | — |
| Restore, write and close | 68.132 | 90.682 | 67.175 | — |
| Remove temporary packages | 0.017 | 0.117 | 0.034 | — |
| Verify staged loose files | 19.985 | 19.214 | 19.108 | 19.739 |
| File and directory sync before rename | 23.573 | 22.255 | 23.220 | 23.025 |
| Atomic rename phase | 1.807 | 2.128 | 2.962 | 2.997 |
| Windows helper subprocess, within rename phase | 1.340 | 1.678 | 2.478 | 2.530 |
| Native rename call, within helper | 0.124 | 0.121 | 0.133 | 0.120 |
| Directory sync after rename | 0.011 | 0.010 | 0.011 | 0.012 |
| Verify canonical loose files after rename | 90.592 | 83.395 | 88.852 | 86.460 |

Every arm succeeded on 2,795 file and 31 directory sync calls before rename and five directory sync calls after rename. Phase clocks omit some orchestration overhead, and the two Windows helper rows are nested in the rename phase.

## Transfer and retained storage

| Method | Package encoding | Packages | Transferred bytes | Largest observed package, bytes | Logical active upper bound, Linux or D: individually | Logical active upper bound, combined |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Archive | gzip level 1 | 1 | 289,843,023 | 289,843,023 | 2,423,963,856 | 4,847,927,712 |
| Chunked | gzip level 1 | 13 | 289,848,923 | 25,231,565 | 941,399,248 | 1,882,798,496 |
| Dedup | Uncompressed tar | 1 | 808,294,400 | 808,294,400 | 1,615,164,112 | 3,230,328,224 |
| Incremental | Loose files | 0 | 806,429,904 | — | 806,429,904 | 1,612,859,808 |

The two gzip transfers were each 35.94% of the logical source bytes. Chunking added 5,900 transfer bytes in this attempt and reduced the largest individual package. Dedup identified 88 duplicate files covering 352,360 logical bytes. Tar framing left its transferred representation 1,864,496 bytes larger than the loose input. The archive and dedup arms differ in both compression and deduplication.

The four loose outputs retained **3,225,719,616 logical bytes** and reported **4,169,662,464 allocated tree bytes** in total. The shared Linux input reported 812,855,296 allocated tree bytes. Transfer packages were temporary. The D: block logical upper bound including all four outputs was 4,843,253,568 bytes, and the capacity gate required 7,934,680,064 free bytes. Per-arm active bounds include the Linux input, destination tree and both simultaneous copies of the conservatively bounded package. They exclude earlier retained arms, directory metadata and the Windows backing mirror. A combined block-wide high-water mark was not sampled.

## Reservation and exact artifacts

The holder reserved at 04:57:16 UTC and released at 05:13:45 UTC on 17 December 2026. Tool revision was `b75d9e06e8d306dd7b4fe27c1867da019142d206` and checkout HEAD at launch was `86848699f119e30476f767b3da537b4d58196ca3`. One worker ran at a time on CPUs 0–7. Reported free space before dispatch was 607 GiB in the guest, 903 GiB on Windows C: and 1.6 TiB on D:. Available WSL memory was 20,739 MiB. All six guarded children exited zero, each stderr was empty, and no helper process or Linux group remained at release.

| Exact path-free JSON | SHA-256 |
| --- | --- |
| [Finalizer gate](gate.json) | `be5119898a0a37e738b46c3454a8b05be0c5119458e236324636ae267fe5fc89` |
| [Verified Linux preparation](prepare.json) | `9b6c70a3d6cc269dfcea3c901accf05c82dba54ad848926cd76f8d5d4314efe0` |
| [Archive](archive.json) | `64db43ae00be5b2225770fcb66d8fe8b4ee2aceffcda36ed1a9fd7ae6f249f2a` |
| [Chunked](chunked.json) | `4320a469ee0fe8d33bc423f2e69c24374e1a11e2e3d33e64ca7cf278f17263be` |
| [Dedup](dedup.json) | `51939dbb1dd23fcfbe3a32e3bdcf5337236624d75d4265af090670018d146ca2` |
| [Incremental](incremental.json) | `c559c95e1bd27cad194423ec6719a5d334bb0efd678a5295b98f6069ae8a855e` |
| [Closed block](block.json) | `96b2b8fa7b55306e5496f1e04945979d8302b061a2e8c0836fc5a7ee4161f864` |
