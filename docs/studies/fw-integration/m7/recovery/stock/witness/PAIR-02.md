# A-PULSE-02 paired heartbeat control

The fresh positive fixture completed on 2026-12-17. The Windows publisher and Linux guest held sequence 0 open concurrently through two later publications. The guest verified the final roster and held all seven deliberately invalid inputs. The original producer and WSL client each returned exit code 0. A released the holder at 20:17:48 UTC after independent Windows and Linux rechecks. [PAIR-01](PAIR-01.md) remains a separate held attempt.

## Scope and runtime diagnostic

B decision `7827e8c5a7f5be81d2d90c4d756901be4d009804` authorized one fresh positive fixture under the [paired plan](PLAN.md), following a separate live diagnostic. The diagnostic exercised `os.statvfs` on actual ext4 and 9p, the original scoped startup, and gate, hot poll and archive on two synthetic 9p records. Its original WSL client exited 0. It used one thread on CPU 0 with a 1 GiB memory limit and no swap. Diagnostic peak memory was about 11.48 MB and scope CPU use was 41,052 µs. The ext4 sample showed 638,990,483,456 B free and 64,703,486 available inodes. The 9p sample showed 912,955,297,792 B free and 1,000,000 projected available inodes. Both reported 4,096 B allocation units. The 9p numbers are the guest view of the mount. The separately checked NTFS capacity applies on Windows. The fixture worker also wrote its original Linux process and cgroup identity before its first capacity check. The diagnostic completed normally, so it supplied no runtime evidence for that early failure path.

| Bound role | SHA-256 |
| --- | --- |
| Disposable diagnostic source | `92f611c4f7f624c8385d17358b6251d02aabbac1e534b285aa2ddd51f7df078c` |
| Diagnostic terminal | `ea873d0eb8be26bf749ceced7b4a9b942f131996fff29ede1493ab1430bd0517` |
| Diagnostic original client wait | `26a837202556b1741918be3e65bb9fef86da574f22c4a72ed617f966c8f07d9b` |
| Windows activation | `5dbdd9b692bc16a2b64711c989b711140a4ba90b061697d7f0340c1be31f36e6` |
| Windows owner and publisher runner | `3ca63b7f71411dc774ba8f8f7b16a537bf8f0892795617be1d16b960e459344e` |
| Numbered publisher source | `bd33d62b6d31b1f710b831a1e03086296201cce93acbf6a48a64632d114d8962` |
| Reader and archival verifier | `57d190ff026e408e480538ea2946fe53ba3e8e324dc116fc3a4f4b5fce0e9ab7` |
| Linux worker | `85c7479d3195bdce92a07dc33673b35e87cae75660805b3776579e1665f90fdb` |
| Guest stager | `d26d3e04df60fce5ada133b6b97bd736f63d878c8b16ba0ba9fcf75f4dd8bbd6` |
| Windows owner of the guest client | `f1afd2ca1816e3d99b87f5e271ef61a8d5ec4320fca0089b16351a684ccdf42d` |
| Outside guest verifier | `f5887ad4ec070578fd61d12669fe8a1d256402c9b36f90fee0a1085d7e3a43d7` |
| Activation card | `af7b8bb2167415cd5fd7518b253f740326857da469645f0444d76ca1900f4865` |
| NTFS root custody | `42bde416422d47e9496136f8ce7d0add2fde87e7cb9ddb79fd2350b54a70f79b` |

## Live overlap and final roster

The 360 s reservation began at 20:14:59.437691 UTC. The Windows publisher reported ready at 20:15:22.9080285. The original guest generation recorded its identity at 20:15:46.285858 and its scoped start at 20:15:46.302072. A independently checked the invocation, cgroup and guest generation by 20:15:55. The guest used one thread on CPU 0 under the 1 GiB memory ceiling with no swap. The scope reported 13,307,904 B of peak memory and 280,047 µs of CPU use at terminal collection.

Windows held sequence 0 from 20:15:22.906496 through 20:16:52.930171 UTC. The guest opened the same bytes by 20:15:46.379835, held the descriptor through at least 20:15:47.643100 and closed it at 20:15:47.643504. Its conservative monotonic held interval is 1.263264 s, entirely inside the Windows interval. The guest re-read the prior bytes by the held descriptor. Both platforms retained the same sequence 0 hash, `d5e9036bef088a3dab6c8548de07ecda9939a8335ddf902de815ad56780f476b`. While both descriptors were held, Windows published sequences 23 and 24 at 20:15:46.531 and 20:15:47.559. Guest polls observed `23, 23, 24`. Its two gates joined the raw Windows hashes and publication times for sequences 22 and 24 at observed ages of 1,030 ms and 83 ms. The two gate checks took 56.876–153.010 ms and the three polls took 11.676–23.648 ms.

The readback independently hashed the exact final roster 0–87 and recomputed the ordered archive digest from each sequence number and its raw record digest. The 88 finalized records had no pending peer at close, were 276 B each and occupied 24,288 logical B in aggregate. The Windows publication timestamps advanced by 1,017–1,045 ms between adjacent records. Both gate anchors were present in the archive. The producer exited 0 at 20:16:52.9414593, and its original Windows owner observed the completed wait at 20:16:52.962854. The guest began archival checks at 20:16:53.084594, with 53.144 s to the effective cutoff. That cutoff was 20:17:46.228103, which was 120 s from the guest entry clock and earlier than the 20:18:59.437691 holder-relative cutoff. The guest then sealed the terminal at 20:16:53.542845. The WSL client exited 0 at 20:16:53.5550369, with the owner observing its wait by 20:16:53.602. It emitted 65 B on stdout and zero bytes on stderr.

| Negative input | Independently checked fixture and guest decision |
| --- | --- |
| Publication collision | Same-sequence final and pending files plus a failure marker. The guest held the witness as held, closed or ambiguous. |
| Pending only | One pending byte and no finalized heartbeat. The guest held for missing or regressed sequence. |
| Stale | Retained record was 24,951 ms old. The guest held for stale or future publication time. |
| Future | Retained publication time was 274,975 ms ahead. The guest held for stale or future publication time. |
| Sequence gap | Finalized files had sequences 0 and 2. The guest held for a gap or contradictory pending record. |
| Malformed record | The finalized file contained one byte. The guest held for invalid complete UTF-8 JSON-line framing. |
| Identity mismatch | The finalized record differed from its exact admission. The guest held on that binding. |

## Outside cleanup and resource observations

The Windows publisher owner and the Windows owner of the WSL client separately returned exit code 0. The independent producer-side generation scans at 20:17:34.797 and 20:17:35.944 found both original Windows generations absent. The guest-side Windows owner and original WSL client were independently absent by 20:17:37.875. The guest outside verifier also found the original Linux scope inactive and its exact physical cgroup path absent. A conducted outside checks at 20:17:07 and 20:17:48 and released at 20:17:48 UTC. Supplemental Windows guest-side scans at 20:18:11 and 20:18:12 UTC were after release.

The guest reported 24,576 B allocated for its retained preseal output. At admission and close, ext4 reported 638,990,135,296 and 638,990,123,008 B free with 64,703,483 and 64,703,480 available inodes. The 9p guest projection showed 905,619,668,992 and 901,869,174,784 B free with 1,000,000 advertised available inodes at both checks. The independent native Windows volume sample at 20:14:43 reported 910,346,104,832 B free and 4,096 B allocation units. The late independent Windows sample observed 2.375 s of CPU time and a 192,643,072 B peak working set for the producer, and 0.515625 s and 112,943,104 B for its owner. Those samples describe only the two observed processes at sampling time.

An off-lock measurement of the three retained Windows evidence roots used the Windows file handle's `FileStandardInfo` for each file. The fixture subject held 107 files in 18 directories, with 30,155 logical B and 34,112 B of file-data allocation. The publisher outside root held 6 files in one directory, with 5,740 logical B and 13,600 B allocated. The guest-owner outside root held 7 files in one directory, with 12,954 logical B and 24,904 B allocated. These roots total 120 files and 20 directories, including the roots themselves, and 72,616 B of file-data allocation. The measurement covers those three trees. Directory indexes, other NTFS metadata and package files outside those roots are outside the file-data total. The admission budget continues to reserve 16 MiB and 512 file or inode allocations per fixture volume, including room for metadata.

| Retained artifact or observation | SHA-256 |
| --- | --- |
| Holder marker | `431538208a9e7dc713b76e816d29f2412dffc64f892092868e32fe6450df2951` |
| Fixture manifest | `b704cc2fb164dfe08219b9a1415de82a2333494ed2d8bc2000825416a9c54690` |
| Windows owner claim | `341df2129db7b736d801fb72c37b9efa6466cea10fc0c2fcf8b079bbe0f5bbf3` |
| Windows owner start | `fdd776b8009d8d73c6f56d8504fe868a48c2bab7e87e3fadf3ef8dc337ead1e3` |
| Windows ready | `875aac9bd2f27c6913cace400312a8ae1bb82c626608b5fdf4ac55ea4cad0608` |
| Windows live closure | `72bb8f4a3c65692ce83d52b14987c9681a1acc248917c8e40ae9d9f9d0801afe` |
| Windows producer terminal | `60abc0fc4f3d4ee60c6d7ede58353df44c0a44718471bcc3380128054ab53aed` |
| Original producer wait | `7475cf7034c6381e600016f18582c17f69780b1faceaf7b4dd1e18888a989955` |
| Outside Windows producer observation | `3a270b173284ead8922b4ce52aff331977bd70989dee1053bbf480949ec44f5b` |
| Guest request | `78dff8ac65898e87f3ac827e5c7481a377de2f42a4d9eacc489bcce5acec1a16` |
| Guest dispatch | `2c375f1fd4846163cd16eb88cefc1a130cfb09cec822d90539672eeb14bd16b8` |
| Guest entry clock and claim | `4d05b30af96c7cfd3b9fe3dae2bdaa8e3d0fe394980b8f7881a264bc61f73f67` |
| Original guest client start | `4c4b2aa8e270811fa14fd8c2529cfea3e5a0a3c1cb897fba41f2cf99c3d7619f` |
| Original guest client wait | `5add12c63adba5d469dc0e1af93dcea2069e7f8f3ec6599a0001ba06520edf9e` |
| Early Linux process identity | `08acee47abb3c41dd3d7f722a318b3a3dc3157abe9b17b91fae26439ac9f08f2` |
| Linux scoped start | `58d3511365b03053da75a3837bbb6bad98073df8c0ea6df88c283f2d973f1808` |
| Independent live guest observation | `e6ab0df894bdc8e1f253ca95ebf6bf60684cadb233702c8b7f88ae302b17ab74` |
| Linux descriptor overlap | `8e24eca46bce7dadaf2726e03ddd45ef85cb7b67e182dec9353eba58f0f8cc2e` |
| Linux fixture terminal | `46edb4390bd3ee9ddd5182a12e2e3abbfc06dcfe2bb25525586726807b164a38` |
| Ordered final roster | `9b7d4f0a81a5f9a690d2c74f0a07084853447735eefcf9ce491d510b4f27761e` |
| Outside Linux closure | `cf7c36fedbbc8aa42f04e25f2bcc1dff9a6ebb78cf88b920ab6e69cf13da9c6f` |
| Supplemental post-release guest-side Windows scans | `021de1e57ce8b0f8867753494c1461419ba68bbfd758822eb7ce1c3b197a69bf` |
| Off-lock Windows file-allocation source | `108ce00027b66ee532b111088bfbef2935e0d86a1957c8b1976422cf18a01244` |
| Off-lock Windows file-allocation receipt | `0e9b5530fe36337c31f7ea335e0978acc86f8cdae1bb0486ced123fe95ce00eb` |

This result covers the positive paired fixture and the seven listed consumer negatives. The deliberate early-exit fixture requires separate evidence. No stock command, registration, native service, solver or saved result was used, and this fixture provides no credit for those operations or for production timing.
