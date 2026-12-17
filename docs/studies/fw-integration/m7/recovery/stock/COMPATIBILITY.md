# Stock B06 D1 solver-free compatibility attempts

These operating records concern held and completed compatibility attempts on the original B06 D1 registration `e417a02afbfc21563f5cf86a6c421c979c305cf19d08a0dac848a6ba9e88812b` under development deployment `7683d5527320a1a9d5c5976c4ea25eab710b6434046b8b9f90436c8c10369ab2`. The successful solver-free mission preview is separate evidence. This later work checks startup under a specific supervision and confinement policy. Each operation has its own reservation and release gate. Native mission admission, browser and reader qualification, performance and deployment readiness remain open. [Reviewed deployment](DEPLOYMENT.md) · [Four-preview handoff](previews/README.md) · [Controller admission](CONTROLLER.md)

## Reviewed tools and attempt controls

| Binding | Exact pin |
| --- | --- |
| Stock source | `885eab1b2fc2a2563c3944ccfd328116ca7ae1c5` |
| Stock supervisor and inherited-affinity guard SHA-256 | `0caa60697031e5d843106b600ffc0418a0b2db2fd363ac71040b4e0cb366afd1` |
| Independent observer SHA-256 | `e10195c3a91b8691312b3cba808873231092cf38995c94bfb84b815f161171bf` |
| Stock preflight SHA-256 | `82401fc4775f03441bb7371bf11f862b7d92874b572d3d1d7321083965f4d9d4` |
| Private inherited-affinity launcher SHA-256 | `8ee666a5e8410a520cde7a4cab6f8653fb9471c33e0a7cc728cc5fd34a030196` |
| Private compatibility operator SHA-256 | `5f9d5d34f4ce9ec4ec748d4e7b0a36d485650e81d746134e7658b04931baffcd` |
| Private compatibility payload SHA-256 | `85ca3ba3ff17ed0ee103fced44789632fb1013b40da7d3d8dba5fba4551bd538` |
| Isolated system Python and Linux Git SHA-256 | `52e0a13e60a981d8c4b6478be2ba5176f69da07948a056bf49cf6f077e30cb41` · `d568b97d259381d6dc350a67339e62f1043b8136a08783e1a956e0b80907aac7` |
| Installed CPython 3.12.14 final and MCP initializer SHA-256 | `f7c6210eb40fadcd3c2889dddd24a15fc2c9f926aec5a03bf9da66e12d581526` · `f66ae17959a1420edb67624dcd79da20860543e1d513b7d5c86ec0250cf8af72` |
| Windows Git and PowerShell PE SHA-256 | `54194a1af7cfb6730448ce14b8f2c1dddd9f950b7f995dc351c1ed16eb179249` · `95ce2acbc6cd9d7f4a22759d39a8d40fc2a53ceeecf068ef856849f0d2076961` |

The sealed scopes use inherited taskset affinity on CPUs 0–7 with a seccomp affinity guard, one math thread, 12 GiB aggregate memory and zero swap. The recorded CPU bandwidth observations show no finite quota. The independent Linux observer runs on CPU 7 with a one-second thread census. Plans seal a 660 s occupation allowance, up to 100 s for bootstrap, a 360 s supervisor window and a 75 s outside clearance interval. Supervisor controls bind 45 s startup, a 180 s hard receipt field, 45 s cleanup, a 15 s escalation field with observation-only outside cleanup, and 0.25 s supervision samples. Admission budgets require a 1 GiB scope reserve, 2 GiB host memory reserve plus 256 MiB for the outside observer, and full memory PSI avg10 at most 0.1. The MCP plan requires 11,811,160,064 B and 5,184 ext4 inodes plus a matching mounted backing-volume check. The Windows-binding plan retains the original B06 D1 backing floor of 29,749,993,472 B. [Exact stock supervisor source](https://github.com/M0ooBot/Optimizer/blob/885eab1b2fc2a2563c3944ccfd328116ca7ae1c5/docs/studies/fw-integration/m7/recovery/stock/supervisor.py) · [Deployment resource context](DEPLOYMENT.md)

## 17 December 2026 — Installed MCP startup held

The separate solver-free reservation began at 14:36:48 UTC with an approved latest boundary of 14:50:00 UTC. Independent admission was recorded at 14:37:47.256 UTC and the exact launch was approved. The isolated installed server was started under the reviewed guard and Landlock. The client sent one `initialize` request and received zero server frames. The startup import in `dill` received a permission error while opening the null device. Initialization and tool enumeration remained incomplete. The supervisor held at 14:38:26.753 UTC with cleanup verified. The independent closure at 14:38:27.583 UTC found the original scope absent and zero remaining or unresolved process and thread identities.

The outside observer recorded 40 samples. The Linux scope peaked at 308,367,360 B. The observer's own peak RSS was 34,111,488 B, and its completed status-query peak RSS was 33,951,744 B. The scope recorded zero memory-max and OOM events. These observations describe the held startup and its cleanup.

| Retained MCP attempt records | SHA-256 |
| --- | --- |
| Exact operator request | `10593ead67d04135618008ec4d042a6f581b261ab93f69b18fced2f6cc455f87` |
| MCP operation settings | `64440f0b67f9e6475e347501a9adc189e87eb09bdfdd73960f51b8682d6f4346` |
| Scope plan | `038ff91015a7953aed154ec3923483ee0179270bd636f2c07012f26b17761d4e` |
| Independent admission | `12b91986e224474336a5ff3d676253072837f9364a31dfb589f8507822f4807d` |
| Exact launch approval | `208e93a133c1cdfed958a80e0a035bf331550c66f54f6e463679d66e3719f7b7` |
| Held supervisor terminal | `a05bba15100c1a1dd8104aeaaf70ad263997f3aa6a5221807c1625f1e3cf8661` |
| Independent held closure | `4a52e103fe03f71a89e8fca829578493d1407bd5ba1e7133f980ae5d42e57b58` |

## 17 December 2026 — Windows binding held before release

The separate solver-free reservation began at 14:42:27 UTC with an approved latest boundary of 14:56:00 UTC. This attempt prepared a Linux bootstrap, its independent observer, and a separately launched Windows witness for the planned PowerShell handle measurement. The witness process launched in Windows PowerShell 5.1 at 14:43:28.007 UTC with profiles disabled. The startup could not resolve `Get-FileHash` and exited 1 at 14:43:28.329 UTC, before the witness acquired or acknowledged a target helper. The witness host recorded 0.296875 s CPU time and 85,409,792 B sampled peak working set. The terminal peak was unavailable. These figures belong to the failed witness process.

Independent Linux admission was recorded at 14:43:29.764 UTC. No Windows-binding launch approval was emitted and the waiting payload was never released. The target PowerShell and Git helpers, Trace2, registry and volume query, and native workload never ran in this attempt. No supervisor terminal was produced. The Linux observer's separate held closure at 14:45:09.586 UTC found the original scope absent and zero remaining or unresolved process and thread identities.

The outside Linux observer recorded 99 samples of the waiting scope. The Linux scope peaked at 24,141,824 B. The observer's own peak RSS was 34,213,888 B, and its completed status-query peak RSS was 34,103,296 B. The waiting scope recorded zero memory-max and OOM events. The Windows witness and Linux charge are separate measurements.

| Retained Windows attempt records | SHA-256 |
| --- | --- |
| Exact operator request | `0d73304f121fc4fad6718618592bb4712fb93c92449484bd768bd2ece3652716` |
| Windows operation settings | `89f3ced2096e3056e3d31539cb61b721fb4fec9baac6f4b235062066bc12bfd2` |
| Scope plan | `2892ce6c52f3e1be1ed68822cbc7005d7018cb26722cded306be46ac2341f964` |
| Independent Linux admission | `0f4baacaa2f4d4f2abf3786ec65131ad298197c3a497c2241c972b7e2ef33609` |
| Exact original witness source | `55f5ebaa982573b48b4942b322b7b3794bf3fa1a07e6d9909028b4d81819db2e` |
| Exact original witness request | `8f66d6cf212d405279768c7963a52c4267cef68701e0b1bd6e2c54c1a4b0e1ca` |
| Windows witness host start | `ef3e6915e4edeac9935dbccff170bf5f8297e511d42a4d85ac5d4e07f0943b09` |
| Windows witness host exit | `a6ce3c413eeb4bce217acaed16a9f5a76b24024eaace9824a530a2473dadfbcd` |
| Independent Linux held closure | `b9e3ef555e8dc5914b906b83865961b78f9ea2ad10d876b10c5dd294837e956c` |

Keep both attempts in their original restricted evidence stores and preserve the launch gate, partial captures and independent closure records. Reconfirm any later attempt against a fresh protected evidence destination, a separate still-live reservation, its exact operation and independent release approval. Compatibility outcomes remain developmental evidence and carry no reader, Windows binding, browser, native correctness, durability or delivery claim. [Independent release and cleanup procedure](SUPERVISOR.md)

## 17 December 2026 — MCP attempt 02 held before service execution

This separate solver-free reservation began at 14:46:00 UTC with an approved latest boundary of 14:59:00 UTC. Independent admission was recorded at 14:46:50.123 UTC, followed by exact launch approval for the compatibility attempt. The scope used the same sealed limits and MCP settings, with a separately pinned private helper. The guarded spawn failed before service execution. The operator diagnosed a missing syscall argument in the private helper. The supervisor recorded a subprocess failure, no child exit status and empty child output streams. The installed service did not start and no MCP exchange occurred.

The supervisor held at 14:47:31.714 UTC with cleanup verified. Independent closure at 14:47:32.465 UTC found the original scope absent with no remaining or unresolved process or thread identities. The outside observer recorded 42 samples. The scope peaked at 27,160,576 B and the observer's own peak RSS was 34,095,104 B. The scope recorded zero memory-max and OOM events.

| Retained MCP attempt 02 records | SHA-256 |
| --- | --- |
| Exact operator request | `da38356f463ad7a05c7e24a0b6c7b7c7ffcbfa55ae75045e9be96c1432068fd9` |
| Private compatibility helper | `42b2a228cbb4948d5032731b0bdadc586f94b16d231e2a61995c3d11f7d61453` |
| Scope plan | `eb1e98973efe092b38cd9fa0596f17bc3a3daadaecc48ec310e17f6ecc188bb7` |
| Independent admission | `e55c38924bb520f525bcb669a196fe2c088fc6228857255d15339947f68bd255` |
| Exact launch approval | `100a4986c9c54ccc72671693035d8247d4403cf86b651ef61dd56fadc335ce16` |
| Held supervisor terminal | `8f500247b91344c4e965c2886e4a0ab3776026f75c577fc4d6b468de7ac48099` |
| Independent held closure | `36cf69979adbb9e8c21f57b08947ec862124c369458f1c085cb823f0e83618dc` |

Attempt 02 was not retried and supports no installed-service claim. A corrected control requires a newly reviewed private helper, fresh protected evidence, a separate reservation and independent release approval. Retain the original held attempt.

## 17 December 2026 — A-MCP-COMPAT-03 installed handshake completed

This separate B06 D1 solver-free reservation began at 14:51:01 UTC with an approved latest boundary of 15:04:00 UTC. The arm, registered deployment, MCP settings and scope limits matched the preceding compatibility attempts. The exact corrected private helper is `be53591df1cc462d04971ec24df80887c0ad1158fb30ce98bff6242c1916aa12`. It supplied the missing syscall rule-type argument from attempt 02 and retained the narrow response to attempt 01's null-device denial. The only added Landlock write rule targeted the root-owned null character device, major 1 and minor 3, with `WRITE_FILE` alone. A separate tiny disposable kernel control passed before the installed operation. In the admitted scope the device proof also recorded successful reopen, discarded writes and EOF, and denial on an unrelated world-writable device. The kernel control qualified that rule behavior. The installed operation supplied the separate MCP handshake evidence.

Independent admission was recorded at 14:51:52.079 UTC and the exact plan received separate launch approval. The fresh installed server received `initialize`, `notifications/initialized` and `tools/list` in order, with two matching replies. The server reported protocol `2025-11-25` and the complete advertised `screen_design` tool schema matched the registered preview SHA-256 `31118a680098be37dc6915dc1335ec11832a1cf69da4fab141c3308a6122e8a5`. The complete initialization and tool roster were sealed as new observations. An earlier complete metadata baseline was unavailable. Zero tool evaluations ran and the registration remains available for its separately authorized use. [Exact registered schema](previews/screen-design.schema.json) · [Original registration evidence](previews/b06-d1.json)

The server exited 0 with clean EOF and was reaped at 14:52:35.353 UTC. The completed supervisor terminal at 14:52:35.695 UTC recorded verified cleanup. Independent closure at 14:52:36.462 UTC observed the original scope absent with zero remaining or unresolved process and thread identities. The outside observer recorded 44 samples. The Linux scope peaked at 454,713,344 B. The observer's own peak RSS was 34,062,336 B and its completed status-query peak RSS was 33,837,056 B. Memory-max and OOM events remained zero.

| Retained MCP attempt 03 records | SHA-256 |
| --- | --- |
| Exact operator request | `cbfd7355d853c150c1b5c95eef6819069282977a7c2bb38319e7a62a8f6dbb69` |
| Scope plan | `d2bef33e1372250be07a3ebfc60abbaa560595f49078a457b5984c967c8351e9` |
| Independent admission | `bd17426dd937b9fc09c21881301ceae8d68644a8baa5a9dce60afc9b1c9a8ad9` |
| Exact launch approval | `5a3c9d0b7648b4766ebcc5ec387da9643e365f98ab5ede79cfab1db14c0cc383` |
| Admitted-scope device proof | `9f737bf22f194d5a55686589e35aa1ec32babae21776313912b2d5ef8e9db1e3` |
| Handshake receipt | `f9899f3d692128eab53d88cc91ba51573056152689a95249810196d155388c9a` |
| Complete initialization | `c6c096c4ef56f3b2e74b81d9ad40334f563d9a88c7663bc29de897a94c6300ed` |
| Complete advertised tool roster | `fbf71539c97fcd45d0fb30177e93cd139cda52293a0e57ee99d640c9d58bef7d` |
| Completed supervisor terminal | `74f7807c124efc759fa08e332fef9b549630a14d94b29a98333876aa3c40699e` |
| Independent closure | `1bff77967e061e86c445a0d949d0b8e0d192d2cea9520859a9340259bceda4ba` |
| Operator closure recheck | `4f3f40fb1f0b437da595c8e9700150838854cbc6a4d589ba7b52ad47b5c4209d` |

The completed evidence records a successful installed handshake under this exact compatibility scope. Attempts 01 and 02 remain held. Saved-run reads, UI or browser behavior, native dispatch and delivery performance require separate evidence.

## 17 December 2026 — Chromium loopback compatibility held

This separate solver-free reservation began at 14:54:58 UTC with an approved latest boundary of 15:10:00 UTC. Independent admission was recorded at 14:55:48.256 UTC and the exact browser compatibility plan received separate launch approval. The scope retained CPUs 0–7, one math thread, 12 GiB aggregate memory and zero swap. The browser plan sealed a 450 s occupation allowance, 120 s bootstrap, 210 s supervisor window and 60 s outside clearance interval. Its startup, hard receipt and cleanup fields were 20 s, 100 s and 45 s respectively, with one-second supervision samples. Admission required 384 MiB scope reserve, 768 MiB host reserve plus 256 MiB for the outside observer, and full memory PSI avg10 at most 0.5.

The admitted Landlock ABI 7 control passed denial checks for unlisted execution and out-of-tree writing and allowed the private scratch write. The exact null-device control also passed. Chromium then actually launched under the reviewed compatibility driver. Startup aborted when the Chromium ProcessSingleton UNIX socket exceeded the socket pathname limit under the deep private temporary directory. The driver exited 1. It produced no loopback receipt or browser product and earned no loopback or installed UI readback credit. The scope performed no saved-run or native solver work.

The supervisor held at 14:56:34.817 UTC with cleanup verified. Independent closure at 14:56:35.654 UTC found the original scope absent and zero remaining or unresolved process and thread identities. The outside observer recorded 47 samples. The scope peaked at 1,732,976,640 B, the outside observer's own peak RSS was 34,152,448 B, and its completed status-query peak RSS was 34,041,856 B. Memory-max and OOM events remained zero. Preserve the held attempt and its original disposition.

| Retained browser compatibility records | SHA-256 |
| --- | --- |
| Exact operator request | `15e5b2a418747a3e513c2eebe1eadbbe92ff860ae00bb5e6bb4cf0aef53a62df` |
| Reviewed browser compatibility driver | `69fd1237853c0ecd261bb691c8059970124e8985f4a41ee6e27fc33c6a1a89ff` |
| Exact operation settings | `e830c61c40e9d5d8c759b1e039bb298d6c9acb4e63b6dd49c2008ea53c9f5cf1` |
| Scope plan | `646e11926e6da42c003caaa29c736540ae13d7c07a184908b93da933a8cd6c87` |
| Independent admission | `c71a39641153a97c0eebd3d91b0c7e52717b65e5078cea75a6dea114285d093f` |
| Exact launch approval | `516ee7a36ade004a2b5da20a7077b2a4c0b7d4599c5cd7925435d71a0d15ae17` |
| Browser runtime and isolated environment | `f3af5f0be99c25fa0f98e1714f8660b314ebdf8d1f377d43480066cf1ad19d06` · `c4dee030e0b715db343378430b9054b4ae2719242d6cd22c857a5c8bff9a182e` |
| Bound Chromium executable | `eee6647fcd39aee31cbc3e343fc9bf36193baf72d7d984bd6cbf4d131711fcf9` |
| Executable and write restriction proof | `301d13b3419347533f158523aa550c1f83213d34b1417f7c96022d3c43c4a1a4` |
| Admitted-scope null-device proof | `9f737bf22f194d5a55686589e35aa1ec32babae21776313912b2d5ef8e9db1e3` |
| Held supervisor terminal | `a736a7167525b1fe4c45f6f1e4b99272fcee721392e6c6bc2abec406e006c576` |
| Independent held closure | `7399d3d24870c3dcc1284c4ad484a6912a40305186621fb40eeafb3472558576` |

Both the compatibility control and the real supervised Plane UI postcheck need a shorter private Chromium temporary root. The real postcheck also derives its temporary and runtime directories beneath the supervisor output. Bind a fresh short, owned ext4 root with the reviewed device and inode, verify pathname byte headroom including Chromium-generated socket suffixes before launch, and keep the temporary root disjoint from the saved tree. Bind its exact writable scope, reader capacity and independent cleanup. Verify the correction through a separately approved browser control before claiming a successful loopback or relying on the real postcheck. [Reader runtime and confinement](SUPERVISOR.md#solver-free-readers) · [Plane UI readback](UI-READBACK.md)

## 17 December 2026 — A-BROWSER-COMPAT-02 Chromium loopback completed

The separate B06 D1 solver-free reservation began at 15:01:56 UTC with an approved latest boundary of 15:15:00 UTC. The compact launcher used a fresh, owner-only ext4 attempt parent on the registered arm's device. The operator and reviewer independently checked the approved parent identity before the claim and again before the exact plan was released. The predicted Chromium SingletonSocket pathname was 92 bytes, leaving 15 bytes after the terminating NUL in Linux's 108-byte socket address field. The launcher checks byte length, including the generated suffix, and rejects paths above 95 bytes before claiming an attempt. The earlier held pathname measured 171 bytes. [Linux UNIX-domain socket pathname rules](https://www.man7.org/linux/man-pages/man7/unix.7.html)

Independent admission at 15:03:01.506 UTC kept the same CPU 0–7 affinity and seccomp guard, one math thread, 12 GiB aggregate memory, zero swap and independent observer on CPU 7. The plan retained the 450 s occupation allowance, 120 s bootstrap, 210 s supervisor window and 60 s outside clearance interval. It required 1 GiB and 4,096 inodes for phase storage. The existing browser flags and exact runtime were used. Landlock ABI 7 passed the forbidden execution, forbidden out-of-tree write and permitted scratch controls. The reviewed private rule granted only the write bit on the verified null character device. The null-device proof recorded read-write reopen, discard and EOF, and denial of an unrelated world-writable device.

Pinned Chromium 160.0.8195.19 started through Playwright, handled exactly one loopback test request and passed the renderer check. Playwright closed and the guarded process exited 0. The completed supervisor terminal at 15:04:19.317 UTC recorded clean cleanup. Independent closure at 15:04:20.170 UTC recorded the original scope absent and zero remaining or unresolved process or thread identities. The final outside recheck confirmed that all 17 tracked process and thread identifiers, including the observer, were absent, the unit was inactive and the operator exited 0. The observer recorded 78 samples. The scope's sampled memory peak was 1,867,022,336 B. The observer's own peak RSS was 34,480,128 B and its completed status-query peak RSS was 34,263,040 B. Memory-max and OOM counters remained zero.

| Retained browser attempt 02 records | SHA-256 |
| --- | --- |
| Compact inherited-affinity launcher | `0d2dc4e8d2faca260adedd24e0f6036cd0677aaf216a2f29d7d8910218aa8206` |
| Exact operator request | `621f57f1692b5abbea393fa9f578c776272ea703394c2e2d131a809d51c1dfd6` |
| Scope plan | `22ba98f01b32b3d9c7ed6df95d24a5afa6f9db01385739cd98ebd6a6a6c7763d` |
| Independent admission | `9d66c381b992b8fa2ae97f104f2b37431dde55ddb003ec2abbd6b3539cf2271e` |
| Exact launch approval | `c7cb9aec0f525075abd0b54dc4648b0d06ac7a12fd6e4dfed6bc955805c3d10d` |
| Executable and write restriction proof | `301d13b3419347533f158523aa550c1f83213d34b1417f7c96022d3c43c4a1a4` |
| Admitted-scope null-device proof | `9f737bf22f194d5a55686589e35aa1ec32babae21776313912b2d5ef8e9db1e3` |
| Browser loopback runtime receipt | `868214e0fd05b3476bbf489389703382f4b17c43d38b08f58c56a63fa0c9c5eb` |
| Completed supervisor terminal | `63d3d0fd30a74d625db530f1c4ac515072d512df528a4fc3b9c94559a60c7cdf` |
| Independent closure | `b7ec1b752dc8ca202cfb78ac24ae374b47931af0a5e5a68f12aba044d28d1396` |
| Operator closure recheck | `bcc8a52561cc4cffc8bd9ce4247c7fad24e557a6f651205cac385e4a8fd846dd` |
| Final external cleanup check | `b97922feec9d1af39c49ee00bd2a2320b9bfdaac982bab5595cc4c2fab7fb4cf` |

The result establishes Chromium loopback compatibility for this admitted runtime and compact scope. The payload exercised a synthetic page. Installed Plane UI saved-run readback needs its own supervised evidence and exact run joins. No native or saved-run operation occurred and the registration remained unconsumed. Preserve the initial held attempt alongside this result. [Plane UI readback](UI-READBACK.md)

## 17 December 2026 — A-WINDOWS-COMPAT-02 Windows binding completed

The separate B06 D1 solver-free reservation began at 15:06:26 UTC with an approved latest boundary of 15:20:00 UTC. It used the existing 660 s compatibility allowance, 100 s bootstrap, 360 s supervisor window and 75 s outside clearance interval. The Linux workload remained at CPUs 0–7, one math thread, 12 GiB aggregate memory and zero swap. Initial guest availability was 23,769,588 KiB and full memory PSI avg10 was 0. The exact host witness and Linux observer were established before A released the approved plan. This phase read only the Windows backing identity and free space and the linked repository's Git common directory. The installed MCP service and solver were outside this operation. [Original B06 D1 registration](previews/b06-d1.json) · [Inherited affinity and outside observation](SUPERVISOR.md#explicit-inherited-taskset-profile)

The protected Windows evidence directory started empty and allowed only the current owner. A pinned non-elevated 64-bit PowerShell 7 parent launched the separate Windows PowerShell 5.1 witness with a clean environment. The witness used .NET file, SHA-256, JSON and process APIs during its startup. The exact target PowerShell verified the trusted Management, Utility and Storage module file roster and the sources of the eight commands used in the compatibility operation before the actual read. The target confirmed the registered Ubuntu WSL2 registry identity, VHDX and containing Windows volume. The binding read reported 916,868,513,792 B free, above the registered B06 D1 backing floor of 29,749,993,472 B. Registered backing and guest storage still need fresh admission for each full request. [Preview budgets and backing receipt](previews/README.md#observed-admission-and-cleanup)

| Reviewed Windows launch bindings | SHA-256 |
| --- | --- |
| Exact approved stock source | [885eab1b](https://github.com/M0ooBot/Optimizer/blob/885eab1b2fc2a2563c3944ccfd328116ca7ae1c5/docs/studies/fw-integration/m7/recovery/stock/supervisor.py) |
| Owner-only Windows evidence ACL proof | `5fef743b73f248981ad991d38993b4937ec056547eec7fd2d3b0db1cf5832972` |
| Exact Windows Git and Windows PowerShell images | `54194a1af7cfb6730448ce14b8f2c1dddd9f950b7f995dc351c1ed16eb179249` · `95ce2acbc6cd9d7f4a22759d39a8d40fc2a53ceeecf068ef856849f0d2076961` |
| Exact independent host PowerShell 7 image | `f2833e07a5a7d59153ffc63db83bd6b62f6c63ffd8b5b5099a2feadf6b605336` |
| Reviewed private Windows binding payload | `b838d06132bf36798b0dec6f5d068fbd1ca55692535db231dad6fbdfb7f48b1e` |
| Windows witness parent wrapper and .NET witness source | `e8a309255119e60f4d90dbd5c1ad5f2d57d934bc385477d2ebf777b16a5f0adf` · `072cbeca210986e4069896f27643be7fc86829a33f7ba03de5ef24d68302e227` |
| Windows witness request and operation settings | `2a0b79885d740b3b853a50d7e7d2fc7f3fa8fe67d09a03d91c7f875988a18139` · `0d3a5c02bee03a3e6627c48effb32d038a1fcccf055115165ae05f4af583efb6` |
| Exact operator request | `b8f0f6ffd8452967708c6095982d161f2bbfaffe4c6df66bfdda4da05f1f6fbd` |
| Scope plan and waiting bootstrap identity | `755ede3e8ad5b9fa5ef9839c8a06a7287b04bdd9d02cb2f9e95438f5ac5ffffd` · `1f37d55bfccf3ffa55b6fe2e2e4f6d5f15d09307272fa1ea29a998a5493a2082` |
| Independent Linux admission and exact launch approval | `d72132356a49b070f9518732bf76d851815def0bf633666d8fadf4ee5cb5c402` · `30ce0368969b14497e0095c22f41bdb586f5d8f58f8369a1a3797cb5764f850c` |

Independent Linux admission was recorded at 15:07:41.120 UTC. The native PowerShell 5.1.26100.10248 target started at 15:08:24.479 UTC and the separate Windows witness opened a handle to that live process. It recorded target exit 0 at 15:08:26.448 UTC, 1.15625 s of CPU and a maximum sampled working-set high water of 244,383,744 B over three samples. The target's terminal peak was unavailable. The separately measured witness process exited 0 at 15:08:26.480 UTC. It used 0.296875 s of CPU and had a sampled peak working set of 83,070,976 B.

Git then ran the exact direct linked-common-directory lookup. Its native Trace2 start and exit records spanned 15:08:26.566 to 15:08:26.598 UTC with exit code 0 and self-reported version 2.51.2.windows.1. Git Trace2 identifies its own native process and reports its exit. The separately observed Linux bridge also exited 0. The smoke did not acquire an independent Windows OS handle for the short-lived Git process or run a separate Git version command. The PowerShell bridge was separately identified and reaped with exit 0.

The supervisor recorded completed cleanup at 15:08:26.908 UTC. Independent closure at 15:08:27.504 UTC found the Linux scope absent and all known, pending and scoped process and thread survivor sets empty. The operator confirmed the Windows witness parent, witness and two Windows target processes were absent. The Linux observer recorded 46 samples, a 41,811,968 B sampled scope peak, 34,209,792 B peak observer RSS and 34,037,760 B peak completed query RSS. The Linux scope recorded zero memory-max and OOM events. The Windows processes and their resource measurements are outside Linux cgroup, affinity and seccomp accounting.

| Retained Windows outcome records | SHA-256 |
| --- | --- |
| Windows binding summary and actual command-source bindings | `f57a335a02cf170096fb850659ced02c49fdc099d516bd475e3bfebdea0f4190` |
| Native PowerShell readiness and independent Windows handle admission | `f31d23a8978ce5641e76dfa46bd56045e0b89cb83c356eabdf9b23f514695954` · `633fde19c923f0cd35dec58ec93b62fe5f8e5b4a62e08bfb56f5f9a6be035052` |
| Independent Windows handle closure for target PowerShell | `7a867a6fc15fb9130f2e623cf9d7499299831c6cdca0f299116f3c235adc5218` |
| Windows witness process start and exit measured by its parent | `8a5b93d450a723ecc899e66ef0539cfccaec8e74c5b7f042e75d74d50a2020bd` · `efa451fe2c198908314c3430877f950f466373fde084fb3d32a5f999cb07abc4` |
| Native Git Trace2 | `3c12192ea4825a2f92b5fa74db8da623d67ff4a205c2947ea4633f1b8ab2a191` |
| Linux PowerShell and Git bridge exit records | `f1a75ee507bda0816303529b41eba12c4c9e2b22f376f3349905788ed6f0dc0d` · `ccd08e7631c180e598464711c78d8c2b62231f9d3b962e035c418cb37a0330e1` |
| Completed supervisor terminal | `089754f4408b5e245d844d3bd3066b52eb09d38012b16b35c7041fa7938d7aac` |
| Independent outside Linux closure | `039e9fb48e5c59cfedfec2e480debaac929ff3f0050ad6618461fd52eded768a` |
| Operator closure recheck | `42ed883de99f88309b72276263d7596a8c3c634714a6a925c704ea7a95ed4e5c` |

This is Windows helper compatibility evidence for the exact inherited guard and approved interop inputs. Keep the first Windows hold and both attempts' original evidence. A supervisor change confined to optional saved-reader Landlock behavior does not call for repeating this Windows smoke if independent review confirms that the inherited filter, observer, Windows interop path, executables, command arguments, environment and backing lookup remain equivalent. Repin the actual launcher, supervisor and observer for every new implementation approval. Native D1/D2 admission still requires fresh Windows identity and backing checks and an accounting record for the helpers actually invoked by the stock supervisor and controller. No native evaluation, saved-run reopen, throughput, durability or deployment qualification follows from this smoke. [Submission resources and handoff](../INSTALLED-STOCK.md#resource-admission-timing-and-handoff) · [Stock controller](CONTROLLER.md)
