# B06 D1 held during Windows authority preparation

After the [clock hold](CLOCK-HOLD.md) and [fresh time checks](CLOCK-CHECK.md), A approved a fresh idle session at `7ae4922b`. A held the live reservation from `2026-12-17T23:52:03.613049Z` through the verified release at `2026-12-17T23:53:25.0807949Z`. A observed agreement during the paired startup, entry and close clock checks and separately verified zero exits from the original clock readers and their attached PowerShell consoles.

The Windows authority sealer with SHA-256 `e6a5ea8db0caa9911a38decaa5698a84f2c48fd67ddab935df6db213dfecd370` raised `NameError` at line 71 when it evaluated the undefined name `COHORT` while checking the inert index. It failed before creating a watch request or Windows start approval. The concurrent entry capacity preparation was the only capacity query. Its original Windows backing process ran from `23:52:32.7761982Z` to `23:52:35.4578369Z`, returned code 0, and reported 921,748,430,848 B free. The exact UTC of the sealer error is unavailable.

The original guest idle process was stopped through its verified pidfd and the stop was observed at `23:53:25.854314Z`. The original Windows WSL client exited with code 15 at `23:53:25.8662987Z`. Its wait was observed at `23:53:25.8709507Z` and recorded 166,069 ms elapsed. The attached PowerShell returned 0 separately. The retained Windows start, entry, close and exit records agree on the original client generation. Final checks verified absence of the original guest, holder, Windows client and entry-capacity process. The shared lock and stock scope were absent, the watcher and native attempt roots were empty, and the registered scratch directories were empty. No watcher, native request, solver or reader started. The exact B06 D1 registration remains unused.

## Closed evidence

The original four guest and eight Windows files were independently reopened and hashed. This roster records the sources for fresh sibling archival. The Windows custody receipt is a separate, unchanged input.

| Role | Bytes | Original SHA-256 |
| --- | ---: | --- |
| Guest idle anchor | 905 | `d6f61176aff5b1efebcbdec567a9ddb60d36cef57feee7f9f2997a9c914ad0fd` |
| Guest pre-reservation sample | 905 | `5af1df24ca1ef0472ae3647114d351acf43950fe4b17dbe36b629e1d9e8aa5be` |
| Guest hold check | 905 | `5961ed6c33fadebd384143a2107a5ec69a2b1b65d90a538b9cd0668cf0506f3f` |
| Guest hold stop | 1,041 | `c0d8b7544f93369145e5d845116592b80e0fa32a819533fb6fdbc5fe3ef7664a` |
| Windows idle owner start | 619 | `fa1de1181f36b49909a69555494308bc37ff7a5371cd06d35cfe52c92d5c12c8` |
| Windows idle admission sample | 344 | `fb148ee887e7777b2b593690a0321dec4037e4fe67853811e6295ecd826cf5a5` |
| Windows idle close sample | 344 | `cbf11cb98202e58346c95e85801f2e6a11d40df4b38680cf9daa98408c2b42f2` |
| Windows idle owner exit | 267 | `e629c7c9e4fbcdc2cc69484c86235c3c4d4f47b4c816eec0a63719afd20817a8` |
| Windows entry capacity claim | 244 | `665f5973f6b68c628582af7f659f2f82950a5031a5f3ad56c3080aecb2722abd` |
| Windows entry capacity stdout | 262 | `ddb88603e7514bd3d6137d9c4447cf378d22a18254d227eecead1e9dff0135fe` |
| Windows entry capacity stderr | 1,087 | `d8d9823c391ee03395edd88f35dc4479ef6d2d0877ca720e3acc6d0142931bcf` |
| Windows entry capacity receipt | 667 | `51493d49faba4688cee84178c84b71f7e129cddad974141dd2dd4d8eb9224f70` |

## Prospective fix and isolated checks

The revised sealer at SHA-256 `dcfd4580055c8f95350ea10ea4d8730a7851b99af3eed41772e97963d1d9b334` adds the missing constant for the already approved public cohort digest. Four isolated Windows fixture tests at SHA-256 `86518fee84bf48b96668d928a4c73f04ed731ad60d386b1574f1d108df3d147d` passed with exit code 0. They reproduced the original NameError before either output, exercised both control outputs in the corrected complete path, checked their exact bytes and rejected a repeat, and rejected a wrong B decision, holder or map before output. The tests used disposable fixture paths. They did not create real watcher authority or launch a watcher or workload.

The prospective activation source ledger has 32 roles and SHA-256 `4f254fea2c3d8ce4ebe1ceae51d1814f37f7b5975d483ea47258ae1c4f2b591d`. Its only operational source replacement is the Windows authority sealer. It adds the fixture source and activation card `03068c8a6793156c5f3708b7296024c8f334b99e9eedd8517a35e694c15df62c`. The actual entry wrapper, downstream native request sealer and native launcher retain the preceding reviewed hashes.

A separate six-test in-memory fixture at SHA-256 `92b9f23a5c64e88d68276ee43db9dd46125fdfe4245be895e123bdcd72a93c00` passed. The positive case exercised the corrected Windows sealer, original combined entry wrapper, original request sealer, boot anchor and native launcher request, acceptance and session validators. The other cases rejected a wrong Windows decision, dead holder, missing Windows admission sample, consumed registration and changed raw Windows start approval at their respective boundaries. The fixture supplied synthetic roots, clocks, identities, memory, permissions and FIFO operations. Actual staging and launches remain subject to separate approval.
