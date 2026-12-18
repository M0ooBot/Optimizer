# Public baseline replay

The replay reads the exact M9 nominal B19 and B06 exchanges and their public audit, decoded details and redacted wire at `13a3d8bf6ddfde82a9f7caa6f723bac1bcf53c53`. It checks both compressed and decoded saved-index digests for each selected pair, joins physical roles by the sealed comparison with independent saved-condition checks, and resolves case evidence references against the saved index. The exchange contains indexes. Native object verification remains with the original M9 audit. The replay launches no solver and reads no live catalog. [Baseline replay](replay_baseline.py) · [Synthetic controls](test_replay_baseline.py)

## Procedure

Use an approved local bundle directory and the Git executable that can read the M9 revision. Keep the original bundle local. Run the tool from the Optimizer checkout in the agreed light read window, one wing and one CPU at a time. The default round is `cold`. Select `--round all` only in a coordinated quiet window. The output is one compact JSON object with input hashes, physical findings and client offsets from submission. Save that projection only after review.

~~~bash
tool=docs/studies/fw-integration/m7/recovery/replay_baseline.py
taskset -c "$AUDIT_CPU" nice -n 19 python3 -I -B "$tool" b06 \
  --bundle "$B06_BUNDLE" --git "$GIT" --round cold
taskset -c "$AUDIT_CPU" nice -n 19 python3 -I -B "$tool" b19 \
  --bundle "$B19_BUNDLE" --git "$GIT" --round cold
python3 -B -m unittest discover -s docs/studies/fw-integration/m7/recovery -p test_replay_baseline.py
~~~

## Historical observations

M9 recorded 16 nonzero residual sign crossings per B19 pair and 17 per B06 pair. In each role the modeled body-axis Y value duplicates the signed pitch residual. Count one crossing and retain the separately defined AVL Y moment and W3 margin. Preserve the exact-sign evaluation rule.

B06 recorded two R launch initialization gaps before any native attempt and six R estimate-only omissions where D retained signed-roll native failures. The two high-offset OFF roles stopped at the inverted travel precheck in both arms. The D design-high LEVEL launch retained a conditional W3 failure despite unresolved matched strip drag. The complete direct grid and cruise stability observation supersedes provisional CG. Low-speed progress carries an unresolved bare-neutral VSM diagnostic, with seven of nine supported angles on B06 and four of nine on B19. Neither wing qualified a low-speed milestone. These are historical reports. The pinned sources are `docs/studies/fw-integration/m9/timing/b06/LAUNCH_ROLL.md`, `docs/studies/fw-integration/m9/timing/WIRE.md` and each nominal wing's `report.json` and `README.md`.

## A-REPLAY-01

All eight nominal pairs completed on 2026-12-17 at 04:36 UTC. The two wing replays ran sequentially under the shared reservation on one WSL CPU, with peak RSS of 224,300 KiB for B06 and 304,004 KiB for B19. Both runners and their Git children exited. The compact projections bind the exact saved indexes, scheduler references, M9 audit, detail and wire digests.

| Wing | Saved indexes | Identical crossing roles in all four pairs | Projection SHA-256 |
| --- | ---: | ---: | --- |
| B06 | 8 | 17 | `f04d0933a4c50f3be9670b53f9b4318ae5fd6c140d1f0630a4634d462b506a31` |
| B19 | 8 | 16 | `582a09e0705d1cfa3f94dff008d53f5551f2dea597e900a38b22fae9973e5e83` |

B06 reproduced the two initialization gaps, six omitted native roll failures and two OFF travel prechecks in each pair. In all eight B06 attempts the provisional CG view had 15 grid roles and 21–22 cruise roles still pending. B19 had seven grid and 22 cruise roles pending in every attempt. Complete CG superseded the provisional view with 41 B06 or 33 B19 sources. Every low-speed diagnostic remained unqualified for the milestone at seven of nine supported VSM angles on B06 and four of nine on B19. [B06 replay](replay-b06.json) · [B19 replay](replay-b19.json)
