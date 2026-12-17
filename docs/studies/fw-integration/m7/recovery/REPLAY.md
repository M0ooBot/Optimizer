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

The first local check verified the exact B06 cold indexes, all 155 physical joins and the 17 paired crossings. The replay stopped at a wire event without a milestone. The extraction now accepts that event shape and the synthetic controls exercise it. Both complete cold replays and the two nominal four-pair replays still need verification after the active storage measurement window. Preserve any uncovered low-speed support limits and verify all prior failures individually before a corrected direct handoff.
