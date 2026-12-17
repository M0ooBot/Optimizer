# A-PULSE-03 deliberate early exit

The separate early-exit fixture held at 20:35:01.674985710 UTC on 2026-12-17. Its only finalized heartbeat was 108 ms old at that decision. The guest verified the original Windows producer's owned exit before treating the heartbeat as freshness evidence. It returned the expected held code, 73, with no live gate or archive. A released the holder at 20:36:13 UTC after verifying the original generations and guest scope were clear.

## Scope and clocks

B scoped one disposable early-exit fixture in `661a080a7cc548ea30780804da760943412d2420`. The separate [PAIR-02](PAIR-02.md) acceptance `5b4768c003ac267498cd34c9ba305e0d6c4ce05a` covers only the prior overlap and seven rejection cases. The new fixture used disjoint protected Windows subject and outside roots, a private ext4 guest root, and a 360 s holder from 20:34:06.177810 through 20:40:06.177810 UTC. The guest used one task and one thread on CPU 0, with a 1 GiB memory ceiling and zero swap. The Windows Arm was a short, separately authorized foreground command.

| Event | UTC |
| --- | --- |
| Windows producer ready | 20:34:36.5153794 |
| Guest request entry and sealed arm | 20:34:57.522080012 and 20:34:57.692426316 |
| A verified the live guest invocation, sole PID/TID, holder and Windows generations | By 20:34:57.9825385 |
| A started the exact foreground Arm | 20:35:01.1068927 |
| Windows Arm authorization recorded | 20:35:01.5207059 |
| Sequence 0 timestamp placed in the payload | 20:35:01.566 at millisecond precision |
| Windows observed the atomic publication return | 20:35:01.5760467 |
| Windows recorded intent to exit | 20:35:01.5812910 |
| Original Windows producer OS exit code 67 | 20:35:01.5888172 |
| Original Windows owner observed its wait | 20:35:01.6109524 |
| Guest read the exact final after loading the owned wait | 20:35:01.629791518–20:35:01.643428376 |
| Guest held on the original producer's early exit | 20:35:01.674985710 |
| Guest terminal clock | 20:35:01.716735124 |
| Original WSL client OS exit code 73 | 20:35:02.0508466 |
| Windows guest owner observed the client wait | 20:35:02.0592272 |

Publication returned 25.061 s after readiness, within the 90 s limit. The guest joined its own original arm, the exact single finalized record and the original producer generation through the Windows wait and intent. There were zero pending records and no ordinary Windows closure. The read bracket established an age of 63–77 ms from the payload timestamp. The held decision followed the Windows observed wait by 64.033 ms and measured 108 ms of age. The effective guest cutoff came from its own entry plus 120 s at 20:36:57.522080012, earlier than the holder start plus 240 s. The decision left 115.847 s on both the UTC and monotonic clocks, over the required 15 s audit margin. No success decision, ordinary closure or archive was admitted.

The foreground Arm tool returned exit code 0 in 0.555 s and printed the exact arm receipt hash. A captured the actual foreground outcome. The short process's separate PID and creation time were unavailable. A's targeted PowerShell command-line scan at 20:35:07.52–20:35:07.84 found no remaining process specifying the fixture runner. The original producer tool's attached owner and the separate WSL client's attached owner each exited 0. Independent shutdown checks found the producer and its owner absent at 20:36:00.0978515 and 20:36:01.2243962, and found the guest owner and WSL client absent by 20:36:03.786982. The Linux verifier sealed its same-boot, inactive-manager and physical cgroup absence checks at 20:36:03.762722247. A repeated the four Windows generation and cgroup absence checks at 20:36:10.74–20:36:10.84 and released at 20:36:13. A observed the original guest live before Arm. A second observer arrived after the guest's exit, so the run has one independently captured live guest scope sample.

## Measured resources and retained files

Guest cgroup accounting at terminal collection showed 137,263 µs of CPU, a 12,169,216 B memory peak and zero swap. The guest outside verifier measured 16,384 B of preseal retained allocation. At admission and close, ext4 reported 638,989,262,848 and 638,989,258,752 B free, with 64,703,474 and 64,703,473 available inodes. The 9p guest view showed 921,552,474,112 and 921,552,453,632 B free and 1,000,000 projected available inodes at each check. Both reported 4,096 B allocation units. The independent native Windows volume sample reported 921,568,137,216 B free and 4,096 B clusters at admission.

The Windows producer owner sample at 20:35:12.2576114 showed 984.375 ms of CPU and a 121,122,816 B peak working set. The producer had already exited before the first targeted resource sample. The five live WSL-client samples recorded an 8,261,632 B working set and 1,474,560 B of private bytes. They showed no charged client CPU at their sampling instants and establish no terminal CPU or peak. The Arm wall duration is available. Its CPU and memory were unmeasured. The WSL-client capture contained 65 stdout bytes, one held digest and newline, and zero stderr bytes.

The same off-lock Windows `FileStandardInfo` tool as PAIR-02 measured the three retained evidence trees. It found 16 files in 4 directories, including the roots, with 11,861 logical B and 35,064 B of file-data allocation. This covers subject evidence, publisher-side outside evidence and WSL-owner outside evidence. Directory indexes, other NTFS metadata and package files outside those roots are outside the measured file-data sum. The admission allowance remains 16 MiB and 512 file or inode allocations per fixture volume.

| Retained Windows tree | Files | Directories | Logical B | Allocated file-data B |
| --- | ---: | ---: | ---: | ---: |
| Fixture subject | 2 | 2 | 641 | 648 |
| Publisher outside | 8 | 1 | 7,126 | 21,792 |
| WSL owner outside | 6 | 1 | 4,094 | 12,624 |

## Seals

| Reviewed role | SHA-256 |
| --- | --- |
| Windows activation | `10126b6190b0b3750f0cc5028cf14e957cb34898453d47c2ad15c1fa7fb6dc54` |
| Windows runner and Arm implementation | `a4108295013accda87f5688350d4f7cd389420b2bd5cbfc9f3af13457e85f6d0` |
| Windows operator card | `3c439f877644e54709f01e1efc29debc8f02ac21cbe1618223588f91ff483da3` |
| Numbered publisher source | `bd33d62b6d31b1f710b831a1e03086296201cce93acbf6a48a64632d114d8962` |
| Protected Windows root custody | `d99019937a2f7d29090b4539b8405ce7a90eb9c846bbf878ab96617713765548` |
| Guest activation card | `9ba933372b73e73628984cc3685ddd3c781e1f652e6812a1252b65997702ef31` |
| Guest stager | `e7c892ebc641ad1251806c86f4ccae41939318721154b15e2969e20b52e24e05` |
| Attached WSL client owner | `4199b7b0b4c6c552d4feba1f347278660de490138efb4af70ee3b9476b0aa235` |
| Guest worker | `fa7cf35054bda53cf5e78bb7e619444b926ef5f7d140319d8599c0be3b4fa8bc` |
| Guest outside verifier | `49de2a35fafc63e45384154974214d59fe1d01c753498079d7b59f9212b4993a` |
| Seven inert guest tests | `1fb0b3b7b5daaa7f256af989c874ddf2cdba057dfead19cfdaad3f9ef9b0ab07` |
| Off-lock Windows file-allocation source | `108ce00027b66ee532b111088bfbef2935e0d86a1957c8b1976422cf18a01244` |

| Retained evidence | SHA-256 |
| --- | --- |
| Holder marker | `564efc8015f455a018e2b0038d75aa4296b026cec2673972e97dadb3daf959b1` |
| Windows manifest | `1cc9e37bd756fb718f602bcb87fcb4dc7b74ab3b4f68720a1dbec36ea305231c` |
| Windows owner claim | `d42e3bd3f3fdd59781864c0b419ef67b1748148255e30dfb23ff8ed409bad95b` |
| Windows owner start | `5c883bd696c778f618a7a54d626850832bab56d5ecdc121fe259455abd3b5fab` |
| Windows ready | `c625e1c7278f6cdc30ec9b0e5ec66a1b90cb87e52d8743e80083760df433faa2` |
| Windows fixture admission | `be8ac0b04b601fc85d31e83fbf9833b0f67f0c78599ca08db76a62271373fc1e` |
| Guest request | `41ae63f6932ae04a14c8a3b60a7bdcf807a1a2b32935ab6acf195aa911219f27` |
| Guest dispatch | `46624575e1c4e644f7c91e3504cca2d32a4afacc629b5722d4ae05a5191beede` |
| Guest entry claim | `3802ddf1a0e67486dcce93537ef8e1434ce262be1bab1dc9fd0153e15c3c5943` |
| Guest process identity | `ec1d886d2cb03f30d9a7223de0486fd3cbc48e80bf37baac35ea5d4dd2e8dedf` |
| Guest arm and its exact Windows copy | `f11670a9d1418fd1f08204d545c3f657c001cd693bc7260812012d61cb58446c` |
| Windows Arm | `2e5cfab9d739ff6aa60f28f0913a4dfd34b29dc9f5faf6549158709bda45bf6b` |
| Windows producer intent | `022e72ecfade61c216d948a1007ed5196889700fc9b023bdd62507f243336fd2` |
| Sole finalized heartbeat | `3ae61e31f84588d8e18b082c9bcaac7ff8dac4ab1bd2d5a37ef0b5c8e3d922c6` |
| Original Windows producer wait | `d9e5842f0a85fd8198ea207b9a6c82a056d747cc1919cb7e46c1c3d15436b9e5` |
| Original WSL client start | `a382970bbee386e39cf9b497237f771db4ccdcb29067d56ecad780e49148e422` |
| Original WSL client wait | `f09a506ce2226546b99d44581b7c694e393d42b7e48f61fa5dc64872f38ce852` |
| Intentional held outcome | `c556d1c8b9fff2f902b2f4c01e794c9f5b1ee3c7463f721f204e598fb36ae38d` |
| Independent Windows producer closure observations | `7fe2446eb9e8d1fc62102292bbee64a8e1b839d29ff7e77f7cc2808764f94a54` |
| Independent guest and scope closure | `c64201af46751f20b239962d964829f0dc120e119f516f04592f5c24e2e0b414` |
| Off-lock Windows file-allocation receipt | `af97c21492a1d5110f0db9caefd5090a18a0d6d4c93e18b2dc6bf6ac62d470b0` |

## PAIR-02 supplement requested by B

PAIR-02 sequence 87 carried the timestamp 20:16:52.218 UTC, 690.029 ms before readiness plus 90 s at 20:16:52.9080285. The runner samples that payload time immediately before the publication call. The exact return from the final rename lacks a separate timestamp in PAIR-02. Retained last-write metadata is consistent at 20:16:52.2187967. The earlier record's Windows handle closed at 20:16:52.9301712, 22.143 ms after readiness plus 90 s. The owned producer wait was observed at 20:16:52.962854, within the separate holder-relative close bound. Those are separate publication, handle and process observations.

The reviewed Windows runner opened sequence 0 with `FileAccess.Read` and `FileShare.Read`, which excludes write and delete sharing. The two hashes through that original handle agreed with the guest's retained bytes. The guest opened sequence 0 read-only with `O_NOFOLLOW` and checked its descriptor against the pathname before and after the overlap. Its sealed projected device was 71, inode 562949954100727, with one link. The pinned checker also required equal mode, size, modification time and change time. Those ancillary values and a separate Windows file ID were outside the recorded proof.

PAIR-03 confirms one explicit hold after an observed early producer exit with a fresh final heartbeat. It used no stock helper, registration, saved run, native service or solver. It supplies no operational timing or qualification, and it does not diagnose the earlier held native run.
