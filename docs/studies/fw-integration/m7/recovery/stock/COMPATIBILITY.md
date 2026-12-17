# Stock B06 D1 solver-free compatibility attempts

These operating records concern two held compatibility attempts on the original B06 D1 registration `e417a02afbfc21563f5cf86a6c421c979c305cf19d08a0dac848a6ba9e88812b` under development deployment `7683d5527320a1a9d5c5976c4ea25eab710b6434046b8b9f90436c8c10369ab2`. The successful solver-free mission preview is separate evidence. This later work checks startup under a specific supervision and confinement policy. Each operation has its own reservation and release gate. Native mission admission, browser and reader qualification, performance and deployment readiness remain open. [Reviewed deployment](DEPLOYMENT.md) · [Four-preview handoff](previews/README.md) · [Controller admission](CONTROLLER.md)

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
