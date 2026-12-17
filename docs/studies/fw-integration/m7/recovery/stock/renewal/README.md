# Prospective B06 D1 solver-free renewal

The installed B06 D1 preparation, preview and registration completed on 17 December 2026 after full guarded rechecks of the three unused original arms. The new B06 D1 registration `db295908ee6ef98d13be4d6460188acfc275d4330a967956b48171dc4fc26f1c` remains unconsumed. The proposed cohort carries the original B06 D2 and both B19 registrations forward. B’s review and a separate live admission are still required before any native use. [Original registration handoff](../previews/README.md) · [B’s solver-free recovery scope](https://github.com/M0ooBot/Optimizer/blob/0eadd26ca4c918a51b293881f5f462c49e2c73ed/docs/studies/fw-integration/m8/recovery/STATUS.md)

## Cohort and exact comparison

The [canonical renewal manifest](renewal.json) has schema `fw-m7-stock-preview-renewal-v2` and SHA-256 `b38af538354c786f081e48e96773155bfe850277cfd81527622285e325253416`. Its prior-cohort field authenticates the original [public review file](../previews/review.json) at `9a23e6c5011b40fbe7e3d6d16d56dbe14c98bfbac89e00a7629c012aaeb040a1`. It changes only the B06 D1 registration, preparation and preview receipt digests. All four entries use the original development deployment `7683d5527320a1a9d5c5976c4ea25eab710b6434046b8b9f90436c8c10369ab2`.

| B06 D1 evidence | Original SHA-256 | Prospective SHA-256 |
| --- | --- | --- |
| Registration | `e417a02afbfc21563f5cf86a6c421c979c305cf19d08a0dac848a6ba9e88812b` | `db295908ee6ef98d13be4d6460188acfc275d4330a967956b48171dc4fc26f1c` |
| Preparation | `a705251ec227539ebd1f00b741350d0d762c1269e2a7bcb6c1b27fa2ffeebaa5` | `cedde1424b6aa5c3d567b4f5a0a0ff9273ffb51c3f6394cd5785701f73dda3d6` |
| Preview receipt | `a5459d7acb66bfa96519cf2dba9849f3e75552a924d5d1523b98196c37d5786b` | `75c8ab7444a1fd18a21e425b3fdeab5564904eccae96c149c80a4fd50bd3ee3f` |
| Public projection | [`395ddeae90a28a8feee8bc937147efa0a26bedbc65eec484681cf1eb14396a78`](../previews/b06-d1.json) | [`21a0c76e8fdf045e3f8e558c933653bba5c1c68b54ed2e94c8fa1b35d5da5a25`](b06-d1.json) |

The new public projection differs from the original in `registration_sha256` alone. The ordinary and preview requests retain their exact hashes `84e9a73dde64cbd7baa79b1d1f2b30bd3e98198ee1325785e5258d7fe94833d6` and `28dcaa78103aeb58d51b619fc3e4bb1fbd20a736abd957242c34e078655a7dfc`. The preview response retains `0afa17688f5e06272bd4f24898a9851f2ec05340ac5246950b74f6398a84b923`. The method configuration, plan fingerprint, ordered roles and dependencies, coverage, omissions, model, executables, runtime, original input roster, storage budget and native request limits agree. [Exact original evidence](../previews/review.json) · [Deployment bindings](../DEPLOYMENT.md#exact-bindings)

The installed MCP session negotiated `2025-11-25` and advertised `screen_design` schema `31118a680098be37dc6915dc1335ec11832a1cf69da4fab141c3308a6122e8a5`. It received one `preview: true` call. The events were `submitted` with zero planned cases and `plan_ready` with 159. Every other progress counter stayed zero, including dispatches, native starts, reaps, retries and estimated results. The preview matched the installed recomputation, no saved work appeared and the sealed ordinary request stayed unused. [Advertised schema](../previews/screen-design.schema.json) · [Preflight protocol](../PREFLIGHT.md)

## Admission and verified exits

A acquired the solver-free reservation at 16:22:57.253 UTC with a 1,500 s ceiling and released it at 16:26:50 UTC. A verified the live holder, task headroom and absence of conflicting project scopes. Separate approvals sealed the three original rechecks and the contingent B06 D1 phases. Each phase used its own scope and outside closure, one CPU quota within affinity 0–7, one math thread, 7,168 MiB memory and zero swap, a 180 s guard window and 30 s observation-only cleanup. The registered native resource limits retain the original values. [Original registered resource envelope](../previews/README.md#pending-native-correctness-work)

The three full `load_registration` checks verified the original deployment, sealed inputs, installed plan and public projection using the original shared empty bytecode directory. The installed planner used transient snapshots in each arm’s registered scratch. After each check, the original files, seals and input inventories matched and no snapshot or bytecode residue remained. The separate B06 D1 phases began only after all three outside recheck closures passed. [Registration validation](../PREFLIGHT.md#private-output-and-controller-interface)

| Live capacity | Fresh admission at 16:24:46 UTC | Guarded minimum |
| --- | ---: | ---: |
| Guest ext4 free bytes | 640,159,657,984 | 640,143,568,896 |
| Guest ext4 free inodes | 64,709,115 | 64,708,804 |
| Matching guest backing mount free bytes | 916,610,351,104 | 916,609,368,064 |
| Actual Windows containing volume free bytes | 916,610,351,104 | |
| Guest available memory, bytes | 24,354,906,112 | 23,993,348,096 |

The entry recording independently matched the WSL2 registration, VHDX and actual containing Windows volume to the registered backing identity and guest mount. The minimum columns describe guest samples. All armed phases rechecked actual Windows attribution and headroom against the original applicable floor. The maximum original budget floor was 35,845,775,360 bytes and 26,176 ext4 inodes. The fresh free-space readings already reflect the occupied original pilot, v2 preparation, other retained evidence and installed runtime. The 201 resource samples recorded a 1,375,182,848 B peak, zero swap, zero memory limit or OOM events and full-memory PSI avg10 at 0.00. [Original budget bases](../previews/README.md#observed-admission-and-cleanup)

| Phase | Child start and guard terminal, UTC | Guard receipt SHA-256 | Outside closure SHA-256 | Outside membership SHA-256 |
| --- | --- | --- | --- | --- |
| B06 D2 full recheck | 16:24:49.091–16:25:00.822 | `15c0a3ff484a3bfcd4bcc0f8d272a9304c00e629f80005488ffdb39e5edd9deb` | `ecfbfa88bd30fca75e431c43d585de133563ae2b5834ccb30fa61632710b1978` | `17bfe05de57317cb724e40bc2b8660f98942b4c7774a5a6ce4642806e7e454fa` |
| B19 D1 full recheck | 16:25:02.969–16:25:10.990 | `24d2cb0f72b5e643d601b8f73fdf0a59c0a41eb3ba9816e020ca58b14239ce5c` | `173909d90968b2a5033eb3a64969428618cf5913d1cbdeac2e04fec7dbd9a2fb` | `6c219d9d35075513e8bb405d9705b0ee20f64c1bb8eef0a8df77c23472b16e6f` |
| B19 D2 full recheck | 16:25:13.165–16:25:21.159 | `09f0021900f2c037674b9369267c2179b81f9d89548fe2982321db1d1ee7bd01` | `f2f37fa67e8b39494a392f882fb9f7a053aa0fcb455307f520ef649db217e769` | `131c1827f790b864eccf1503d4e1c91f915df98d6dfaf32ea4d3081e4410b16b` |
| B06 D1 prepare | 16:25:23.425–16:25:32.496 | `432da43afb8635275098fbb0d5814ce0ff6e6516407387d6f3b7018d4028fc7e` | `0e222f72a781e1fab3d280c8afbc5f9fc2f95e844f047d7bfc0ae673c2d66fc3` | `18ea7f81e2aa076e89732c124e36098b6fefaf4a306c7efdfd70d95d339d12ae` |
| B06 D1 preview | 16:25:34.800–16:25:47.317 | `ef7e78af9255e573cad9207102e4f4716b043cc8dc75bced272416588b1f147e` | `be3af22898f0e29eaab6bf221e80ee364b54ed2df4e902a3dd6ffcf50c30260f` | `932d64fd1de4e38817bf6b76c90229ee3f3593faf92cc88067e70f4758592c95` |
| B06 D1 register | 16:25:49.604–16:25:57.092 | `17085f6670fa9cbef6134dcb7b765b23a5381b9ca90a4d6e8f8848c738ebf766` | `59158bb628d18473a4746502dbd9b28241f3b168b12d0d9a9203eef0d32db9cf` | `43039ee518f86bf90ae0f95ba75ce6b66ebf0bb47c7407c62943bee574b7c6c9` |

The operator exited zero after the final seal at 16:25:57.410 UTC. A independently reopened the six terminal, closure and membership proofs, confirmed all six original scopes absent and rechecked that all 37 observed process identities had exited. The live holder remained in place until A’s separate release at 16:26:50 UTC. [Stock scope rules](../SUPERVISOR.md)

| Additional retained public bindings | SHA-256 |
| --- | --- |
| Prospective six-phase solver-free guard | `d342a5a8a474f49da47c5f7ff6d490b22be0a0923fd2eae1136e67ffc523594f` |
| Exact renewal operator | `68d3be7a8cf4fd0aa6d2fcbf66f9801609351d70b9775a6a92f8e63240efc3e4` |
| Inert operating plan and operation intent | `825fb834563b947d80be2e70e7c9ad6010f8317b5cbbfeed233e1190a7e5823d` · `1812915075d52865947f96cbc225f5a74368dc0247ca49d8a53b343651520c6a` |
| Private four-root binding | `e153315d72f3cf8293fc4a84d98cd25da07c8cb4b37e40a2a02a487b7dfff8a7` |
| Separate three-recheck and contingent renewal approvals | `8b4f2e10b807033bba3290804111e27fff51e75d7eff6b96fd64bf4791e49c4b` · `687a0151b44574e0b69b2c6217f5a2a3403602d39d818f22e28944e25f1faf0b` |
| Fresh Windows and guest admission capacity | `61f18cb3d19d25d746d8e85d3c32aa7188561508987d28b0707c97d114aa1e3e` |
| Final renewal and closure receipt | `f4abd9f9e2dd4cf1ba92dea6060f8a7c93803cadfc6e8b927d357a0ded161dbd` |

## Preserved holds and scope of evidence

The original native B06 D1 pilot remains held and consumed. It reached 34 of 159 accounted roles before the observer hold, with neither an ordinary commit nor reply and a missing controller exit in its Windows audit. The separate v2 solver-free renewal passed its three rechecks, then held at 16:09:45.085 UTC during the fresh preparation. Its last active sample lost the previously tracked direct child from the cgroup membership list and still observed that identity in the same group. Cleanup recorded a reaped child and an empty remaining workload. The held preparation did not issue a preview or create a new registration. Its held receipt `a55686f58a8727fcb242188f5143d9886880b4cf0ffd2ff1e25aade276b6d647` and journal `94075899963a33169332437724498bffa122ff16578f7e028b02b9df177e11cf` remain separate from the successful v3b renewal. [Original native pilot hold](../PILOT.md) · [B’s distinction between the two holds](https://github.com/M0ooBot/Optimizer/blob/dafc7d62b3edf1969de1fcfc66ebb01d6ee51694/docs/studies/fw-integration/m8/recovery/STATUS.md)

The v3b guard keeps the anomalous sample and requires exact own-child identity, a positive normal-exit `waitpid` and clean same-scope process and thread membership before it can classify that child as retired. Outside closure requires the scope to be absent or both membership views empty on the original device and inode. Ten synthetic checks cover these controls, including a surviving thread with an otherwise empty workload process view. None of the six live phases exercised the exceptional retirement branch. The separate native observer, its comparison replay, the five-worker solver-free rehearsal and renewed native admission remain under their own review. This handoff grants solver-free registration evidence only. [Native observer evidence rules](../OBSERVER-CHURN.md) · [Independent comparison](../COMPARE-STOCK.md)
