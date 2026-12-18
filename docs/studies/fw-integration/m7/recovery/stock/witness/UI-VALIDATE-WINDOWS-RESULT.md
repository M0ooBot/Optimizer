# Windows discovery validation result

A completed one isolated Windows path and file-identity validation on 2026-12-18 UTC. The original read-only backing getter ran once and exited zero. The attached Windows owner, independent outside console, reservation holder and final same-boot verifier each returned zero in their own tool calls. This closes the Windows validation only. The original discovery remains held, and the separate Linux validation and any later integrated discovery require their own decisions. [A’s decision](https://github.com/M0ooBot/Optimizer/commit/fcd5166a5dfb2896e1340fc45e89e035f397e021) · [B’s decision](https://github.com/M0ooBot/Optimizer/commit/4b2cee9208685594d9171127c0d9126ab64ae66d) · [Windows plan and limits](UI-VALIDATE-WINDOWS.md) · [Original held findings](UI-DISCOVERY-SUPPLEMENT.md)

| Original event | UTC, 2026-12-18 |
| --- | --- |
| Holder start | 08:00:02.370789 |
| Windows paired clock bracket, containing both guest UTC samples | 08:00:12.5093861–08:00:12.5940946 |
| Same-handle volume identity, then fresh Windows capacity | 08:00:22.8352397–08:00:22.8416080 and 08:00:27.6456125–08:00:27.6515533 |
| Windows observation opened | 08:00:32.4982024 |
| Native dispatch, original process start and live image observation | 08:00:38.3510933 / 08:00:38.3533908 / 08:00:38.3867212 |
| Original getter exit, owner’s observed native wait and stream capture | 08:00:39.7882857 / 08:00:39.8269199 / 08:00:39.8307078 |
| Actual attached owner return observed | 08:00:46.183 |
| Two independent Windows absence samples and observation finish | 08:00:47.3557221 / 08:00:47.5225214 / 08:00:47.5340322 |
| Actual outside console return observed | 08:00:56.763 |
| Holder release request through observed original return | 08:00:56.765–08:00:56.826 |
| Same-boot absence checks completed and final verifier return observed | 08:01:16.517327753 / 08:01:16.682798752 / 08:01:16.733 |

The registered volume GUID matched on both sides of the same-handle NTFS serial read. The fresh capacity check matched both identifiers before and after sampling 920,556,339,200 caller-available bytes against the 35,845,775,360-byte floor. Available physical Windows RAM was 11,027,353,600 bytes and served as telemetry. One serial getter was used. Its live sample showed one thread and the two original Windows consoles each sampled 22 threads. There was no hard Windows thread cap or RAM reservation.

The held executable handle supplied the approved full SHA-256 and file identity. That identity matched at dispatch, during the live process observation and after the original wait. The exact issued path, ordered arguments and working directory matched the sealed claim. The getter retained 321 stdout bytes and zero stderr bytes, with EOF for both. The native run recorded 1,479 ms elapsed within the unchanged 25 s wait plus 2 s stream allowance. The result establishes file and path identity for the observed process. Loaded image memory was outside scope.

The actual native dispatch and process start were before holder +36 s, within the +90 s entry limit. Windows observation finished about 15.036 s after opening by the retained UTC and QPC brackets and before both observation cutoffs. The original holder returned by +54.456 s. The final verifier matched the original boot and found the original holder generation, lock directory and marker absent in two samples. Its actual zero return was observed by +74.363 s within the 300 s holder ceiling.

Both original Windows consoles used the reviewed no-profile `-Command` input sequence `1669391ea8ae211c3beb0d4963540b739caad1062e0f3026f1f3730791ce6e5c`, with the two held-state booleans explicitly initialized to false. The original Windows owner and holder tool envelopes were serialized once at capture and transferred as Base64 for exclusive byte-preserving publication. The retained terminal display repeats column 80 on some wrapped lines. Receipt digests were calculated directly from the original files and callback records.

| Retained evidence | Raw SHA-256 |
| --- | --- |
| Volume seed | `5c7e0b5c1f8fc0fd00876918b60a221f6b3f9643d197a0a555d699f2d3a63c94` |
| Same-handle volume identity | `844fd86dcd4387e9eba53f652b3a3b2b01f84104c7a0bb241bda75c01c7f3352` |
| Bound context | `4ee6b72c594a5c8ec304ddc68a0325f31c1e8a04a961632a810f2e4183772a07` |
| Fresh capacity | `98729ff1648423cb2e319ed3037918ca4b07d1feaeb4578fe293320d9b8532ce` |
| Observation window | `dcb1f1cf7979938cc7f1d074f67ee434296f27d7bc9aa26e727bb212fe1b8be2` |
| Verified executable claim | `95b80a87afaf93dc8fa9195400bed9c9e61a3aff1bf90aaa90274898d1b449c4` |
| Getter terminal | `fe703ed2b1f922755fd28c72d4b356d5fd69362e855efa12b082431fc186d60a` |
| Getter stdout | `9d161c4f54e064cf2c77fd7b672b4b8e384c4f4ad1df3a594906d69e3cd6dcdc` |
| Getter stderr | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| Original Windows owner tool result | `b32ad1c35c0348384eac94391a2c4c712b163644970fa4ed3fc81fd8e12796ff` |
| Windows owner wait | `a3a0a7013009dbe0dc7d633556a26119509c878b4bbeeeab0c673be9b976f115` |
| Independent Windows absence record | `836278a75b859927f0a955eb71b2b91bd48aaeb41d0f72983abe7013d6654212` |
| Joined Windows observation | `066d5f6f2ff034d80d40a4996c68ce9b801312e2303e002ab91487fe43f684fd` |
| Original holder tool result | `2362337322a0f8a4e26ab6f10dca37a3298f4ea9dad78231b113084e9f41e701` |
| Original tool callbacks through owner return | `e2d84b9e57b0d8794aaa320c5e17ae7b85e90088baa913f5a244dfc40f46f902` |
| Original tool callbacks through outside return, holder release and final verifier return | `0bbf4aec999738ad3aeb89401fbc3156504a16c04423ef54fcc61755d1c8c175` |
