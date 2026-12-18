# Build01 static toolchain diagnostic

One separately authorized read-only diagnostic completed on 18 December 2026. The original Windows invocation and its retained WSL child both returned zero. The Windows invocation ran within 08:45:26.543–08:45:32.459 UTC, with both streams settled by 08:45:32.3557212 UTC. The unchanged guest collector measured 1.191383046 seconds and read 3,778 files totaling 101,815,351 bytes, the same totals as the historical scan. [Diagnostic decision](https://github.com/M0ooBot/Optimizer/commit/40ae948f93e679affd4282cad719d4b02ca56498) · [Original static identification](UI-TOOLCHAIN.md)

The generated glibc loader cache was the only changed role. Its inode, modification timestamp and status-change timestamp differed. Its device, permissions, ownership, link count, length of 126,271 bytes, and raw SHA-256 remained equal. Five other field differences were the boot identifier and four capture-clock values. The new capture ran on a different boot from both the historical reference and the failed Build01 preview.

| Compared inventory | Unchanged | Changed |
| --- | ---: | ---: |
| Role entries | 65 | 1 |
| Symbolic link paths | 31 | 0 |
| Untraversed include-directory alias records | 2 | 0 |
| Header records | 2,380 | 0 |
| Header-owner records | 2,391 | 0 |
| Package index records | 40 | 0 |

All listed inventories retained their original membership. All measured role and header digests agreed, and the installed package status record was unchanged. The new capture’s endpoints agreed on three namespace observations, five relevant mounts, 11 diagnostic-owned loaded files and 22 relevant decoded loader-cache mapping rows. The mount evidence covered 62 present roles and four header trees. The historical capture lacks equivalent namespace, mount, loaded-file and decoded-mapping observations, so those endpoint checks apply only to the new diagnostic. Both OpenMPI directory aliases remained untraversed.

| Retained evidence | Raw SHA-256 |
| --- | --- |
| Historical manifest, 1,105,251 bytes | `bf62e84c06b9691bd8d02e353f93c342587724189b892fc87c9c233e13919869` |
| New collector stdout, 1,105,249 bytes | `50201f1fea4c74ed8331bdcf2a51c82e3bc0f030030f41a8f2f0f9d115525d1a` |
| New stderr with ancillary metadata, 18,050 bytes | `0bf5d0a0575f057ae60d7b54adb3da23996ccfc89b7d22cf03202832f0ded592` |
| Original native start and terminal receipts | `3ab60bf7edd4d7b564a8ccd7b94c690d626a1c2a5324990d0c718d4ee54d4b35` and `850e59cd879ef0976f8ae9b6faceb5372ba3c4616e6709c5b6a81a408cd26823` |
| Original attached Windows callback | `bdb892c4adb10014f01980b78162a1b2e17b8ca001c79a9596ead722600ef509` |
| Offline comparator and full private result | `16c6675d4dd064209d4830abf840c6c618333e57de2a892306e86baccc894228` and `af8735a51f93bfacb0d5330c999a830d3c6d16fb4830593131fc83c5d0c63c24` |
| Unchanged generated loader cache | `c0a0d10239fac98d5d226da51667ccda24fd743e110e0f52e084c431b6255bd9` |

The original callback retains the host pipeline text separately from the raw guest streams. The failed Build01 preview retained the category of difference without its transient input record. Its cause remains undetermined. Build01 stays held, with the original manifest and decision preserved. [Earlier held preview](https://github.com/M0ooBot/Optimizer/commit/6a8b828ec50fd8e17740f39526d13897f20f5992) · [Build01 plan](UI-BUILD-01.md)
