# B06 parent reverse-order v2 control

The 2.5° parent ran first in the reverse-order control under `stock-direct-v2`. The saved run is `fw_routine-a9e45b16b094471eb8152e842dbdc1b9`, index SHA-256 `250a49f93257716b3bd942bfc491b61cecbc39ae6481a8af05ecb3774d6066f5`. Its request, plan, configuration, model and AVL identities match the first parent v2. The first pair and edit retain their original identities. [First pair](b06-parent-postcheck.md) · [Edit](b06m7-v2-postcheck.md) · [Trial scope](../SCOPE.md)

| Observation | Reverse v2 |
| --- | ---: |
| Provisional CG from four sources, event line 60 | 32.547866184 s |
| Retraction, line 760 | 677.382485269 s |
| Complete CG from 41 sources, line 761 | 677.382803111 s |
| Commit notice | 739.558060692 s |
| Ordinary reply | 739.751135374 s |
| Durable client receipt | 740.286684806 s |
| Excess over complete-CG and receipt targets | 587.382803111 s / 440.286684806 s |
| Separate capture including fsync | 3.349571826 s |
| Fsync within the separate capture | 0.857163206 s |
| Separate installed reader | 1.862732422 s |

The reverse-order v2 complete-CG clock was 5.550415067 s longer than first v2. Durable delivery was 6.704068221 s longer. Both runs missed both targets. The paired timing disposition uses the separate reverse-order v1 outcome.

The mission, capture and installed read returned zero original waits and closed independently. Capture verified and synced 2,279 files, 527,223,526 bytes and eight directories, with the runs and design directories also synced. The saved reader reopened 159 cases and reported the same 13 warnings. Both v2 runs planned and accounted for 159 logical roles, dispatched 141, and matched each of 236 native starts to a successful reap and a completed operating point. The per-role native-start count was identical across all 131 roles with launches. No retry, reuse or estimate occurred. The separate VSM count remains 15. Planned support stays at 136 direct, 18 excluded and five unresolved. Requirements, stability, CG, signed-roll ranks, installation and warnings match the first v2 saved-reader projections. The mission charged a peak of 6,042,087,424 B and recorded zero scope swap and full memory pressure avg10. [Original bindings, complete clocks and per-role counts](b06-v2-reverse-postcheck.json)
