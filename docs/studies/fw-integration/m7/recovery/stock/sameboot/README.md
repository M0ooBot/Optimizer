# Fresh B06 D1 registration for the same-boot comparison

On 17 December 2026, A completed six guarded solver-free scopes. Three full rechecks preserved the unused B06 D2 and B19 D1/D2 registrations. Only after all three closed did A prepare a disjoint B06 D1 root, run one installed preview and seal the new unused registration `f4baf37f0b7577f20ec4e9497bf96dba3b86f2d6a75c94538bd93f6cb20ba7d3`. No solver was dispatched and no saved run was produced. Both earlier consumed B06 D1 registrations and the held probe retain their original evidence and dispositions. [B's one-sequence approval](https://github.com/M0ooBot/Optimizer/commit/6c36769186dcfa1e41f13bfb8dc0a2ab10eb7347) · [Earlier consumed pilot](../PILOT.md) · [Earlier completed native submission](../NATIVE-B06-D1.md)

## Exact cohort

The canonical [renewal manifest](renewal.json) is `a9f14dfc08fb790f465d05a5742702a48a754a110413777d34f444d9c86deef8` under the existing `fw-m7-stock-preview-renewal-v2` schema. It retains `9a23e6c5011b40fbe7e3d6d16d56dbe14c98bfbac89e00a7629c012aaeb040a1` as the original public review in `prior_cohort_sha256`. The superseded public cohort `b38af538354c786f081e48e96773155bfe850277cfd81527622285e325253416` stays separately bound in the actual solver-free result and transitively in the outside release. All four use deployment `7683d5527320a1a9d5c5976c4ea25eab710b6434046b8b9f90436c8c10369ab2`. [Original public review](../previews/review.json) · [Superseded renewal](../renewal/renewal.json)

| Arm | Exact retained or new registration SHA-256 |
| --- | --- |
| B06 D1 | `f4baf37f0b7577f20ec4e9497bf96dba3b86f2d6a75c94538bd93f6cb20ba7d3` |
| B06 D2 | `7cb07d10b9b4ad2a5c77ffd3beac2b81e8ed77e0edb9cb390568120b6e4819c6` |
| B19 D1 | `5e60c9251477291def0dd87b1c22e49e727696a91922f6747c72a2774f9f6aa4` |
| B19 D2 | `b00d65b2a3185495c88833678055feb1fa1717e408d1ea9dfe050a208e4e3bf9` |

For the fresh D1 arm, preparation SHA-256 is `19c0eeccc9edaf774cdf747d0e9c9a65cba0b0e0842897724f375e7a295fe5b9` and preview receipt SHA-256 is `c0ea1d2e55b04f218ef41e5b0b0f140376be805dbb4b208dfbf1175bb8e5062a`. The [public projection](b06-d1.json) SHA-256 `2d86bac91644216a2ebd066a59e1f0d118ff48f59afad59f188abe8bfd0034a9` matches the original in every field except the registration SHA-256. The same full request `84e9a73d`, preview request `28dcaa78`, preview response `0afa1768`, configuration, physical inputs, bounds, order, dependencies and coverage remain exact. The installed preview emitted only `submitted` with zero logical cases and `plan_ready` with 159. All actual dispatch, native start and reap, retry, and estimate counters stayed zero. [Original B06 D1 projection](../previews/b06-d1.json)

## Operation and teardown

A acquired the shared holder at 18:43:24.474383 UTC with a 1,500 s ceiling. The independently held Windows entry helper exited zero at 18:43:58.0116579 UTC. The owned PS7 parent was also reaped with exit zero. The raw Windows stdout and progress-only stderr are retained, with separate SHA-256 binds to the derived record repeating the registered Lxss GUID. The current guest boot, original ext4 device and fragment size, and registered Windows and guest backing identities matched the live entry at 18:44:39.953459 UTC. Distinct recheck and conditional renewal approvals preceded the sole outer execution, with 1,339.406 s remaining at dispatch. The unchanged v3b guard checked the original scope using one CPU quota under affinity 0–7, one math thread, 7,168 MiB and zero swap with the original per-phase deadlines. The three full retained-arm rechecks independently verified registrations, deployed inputs, immutable files and directory identities. Their original scratch and shared bytecode directories remained empty after cleanup. [Six-scope precedent](../renewal/README.md)

| Exact phase | Child start to guarded terminal, UTC | Guarded terminal SHA-256 | Independent outside closure SHA-256 |
| --- | --- | --- | --- |
| B06 D2 recheck | 18:46:08.215702 to 18:46:20.019946 | `6846a2fa99db495ec3107918b4a5ddb41196893ea46a52eda0f53510e32e787e` | `1dc3cc53bd2c5548246a1a80ab66d37a4aea37a5954ca26bac50b49a569e7a6b` |
| B19 D1 recheck | 18:46:22.302887 to 18:46:30.831863 | `9972594ab6ffa90436f65f3e5b9baf5f0c331080823159bab94ff7f7151690e1` | `f51393f71b2de964e60bc8f793165ce2edb0cc739b5bca59dfdbcaba97c1e0ce` |
| B19 D2 recheck | 18:46:33.113320 to 18:46:41.407340 | `ba5141adb1930d43a22236809ce3d411b9f59eb703586a1dac03513b5040cc1d` | `0e9b924b4c6190d803339edbad2b89101b8d787445f96b5e675e886d57189d29` |
| B06 D1 prepare | 18:46:43.753624 to 18:46:53.124517 | `16c42287cac64d623f8f1c31694567dcbe0015ef6b71b6c43206f5f16f71de14` | `162440034f252ee185b0fb638b2954d65886daf50c97c03936abf217ff64d4c4` |
| B06 D1 preview | 18:46:55.544452 to 18:47:08.886846 | `cfca6d8676846f1c1670e272f4f4ee54e302e7cd7692f1b1eab3a2d79e77d514` | `49ab6c88f40e55e435a9973e199dd8ef089256e422c4988a4a74a8a4885bd94b` |
| B06 D1 register | 18:47:11.238045 to 18:47:19.529696 | `6df7f17d81d65a8a28f45c215ff202f10fb0fb36b0b604ee8e2be1449e9308ab` | `6d403a7f7081adc5695339fb2ec655dd8fd9958a56da15bbec03027299609de5` |

The 211 guarded resource samples recorded peak cgroup memory of 1,373,847,552 B, zero swap and guest full-memory PSI avg10 of zero. Minimum sampled guest available memory was 24,000,413,696 B. Minimum ext4 capacity was 639,557,795,840 B and 64,705,918 inodes. The independent Windows entry read 915,123,437,568 B free. The corresponding guest entry observed 915,118,387,200 B, and its guarded minimum was 915,116,699,648 B. These readings count existing occupied artifacts and retain remaining archive and later reader needs separately. The six operations verified the registered Windows backing at admission. Their original Windows queries returned normally. The separate outside Windows scan found no known entry generation, matching PowerShell helper, recent Git candidate or unreadable candidate in either sample.

The final solver-free result was sealed at 18:47:19.802783 UTC and the operator exited zero. Two independent Linux scans found all six original cgroups and all 38 known process generations absent. All four registration consumption markers were absent. Fresh and retained arm scratch directories and the shared client bytecode directory were empty. A released the holder at 18:48:24 UTC after additional independent Windows and Linux exit checks. The independent Windows entry target, parent wait and postchecks carry separate evidence. The solver-free phase resource records report sampled Linux scope resources.

## Handoff seals

| Evidence | SHA-256 |
| --- | --- |
| Byte-identical reviewed solver-free guard | `d342a5a8a474f49da47c5f7ff6d490b22be0a0923fd2eae1136e67ffc523594f` |
| Exact outer renewal operator | `63e9276bbd9d49e9894a1410cc7189e1f7318ecb8649f1b1db1a2a1be5d68bfa` |
| Inert plan | `af1427463180cb318317826bd400ce553bcf48f7a0053a9015043ecc698818dc` |
| Fresh private four-root binding | `b0492a1f2ec9f61adc07082a697248fa412d7fcc46b6d252985fd2a2b3cb3161` |
| Exact live entry and boot/mount custody | `35180d7dbe0f5f0bb3ac8ddd8e3669bbd5ae888efb0e7d452c88578c05ecfb35` |
| Independent Windows entry terminal | `708e74ebe91832ab6001a896758a2b167cf49bad3ec992d04f3507edd5b91936` |
| Recheck approval | `9f73edccd10d40331ff297c61f0bb81268b943e2fdb533c5b410de4c76f79fa6` |
| Conditional D1 renewal approval | `d711095e1ae3b1b2914e3ba2fa41c040586dd94daf49415cf70f16f8633719b9` |
| Solver-free result and six phase joins | `5a6129bda84097225f7afa70f5acd7a1402f6c4a7a8628743be5df0502ddaecc` |
| Independent Linux teardown | `b10adcaf1e538a5038521abdef8f9a217bca5204e2c4f5dd31b63361c648591e` |
| Independent Windows teardown | `1dd2722b244b357bd866470f78fdc391efd1c0be9fbfedcfbce07e7da71af16b` |
| Final independent waits and holder release | `1267efa437faef9579d0c1a3cd0f389841d7d8c7cdbdd4b98f8359e1b8553a45` |

The preparation grants no native, probe or reader admission. Revalidate the new cohort, exact operator and comparator controls and actual live binding at later approvals. Each arm requires independent boot and mount custody from its own native admission through the final tree recheck. A restart or mount change keeps the strict rejection path. The old incomplete pilot, completed native submission and held probe carry no receipt into this fresh cohort. [Same-boot conditions](https://github.com/M0ooBot/Optimizer/commit/6c36769186dcfa1e41f13bfb8dc0a2ab10eb7347)
