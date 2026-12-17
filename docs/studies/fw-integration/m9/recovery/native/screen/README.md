# B19 and B06 isolated AVL screen

**All 20 captured stock-direct attempts matched exactly in fresh stock D and private AD processes.** The screen covered 11 B19 and nine B06 pairs, with 40 fresh AVL processes and no retry. Both installed stock and the tested private build matched their registered executable digests and all nine recorded runtime library bindings. Tool revision `82918575452bb96f035585de64bb810cba43bd6b`. [Registered method](../README.md) · [20 individual pairs and evidence hashes](screen.json)

Both fresh arms matched the captured deck, commands and foil companions, totals, body forces, stability derivatives, strip loads, CPOML and merged diagnostics at the `done.run` barrier. That comparison retains the trim iterations and warnings in the historical snapshot. The two fresh arms also matched their complete merged logs and `done.run` bytes. The harness checked AVL 3.52, one normalwash factorization, the original successful exit, the complete output set and AD peak RSS at or below 105% of D in every pair. D and AD order alternated by captured start. [Native harness](../run.py)

| Captured role | B19 original ordinals | B06 original ordinals |
| --- | --- | --- |
| `design-expected.cruise.pack_aft.level` | 11, 12, 13, 14 | 12, 13, 14, 15 |
| `design-expected.launch.established.full` | 43, 44, 45 | 35, 36, 37 |
| `warm-expected.launch.established.full.roll.minus.high` | 32, 33 | 25 |
| `warm-expected.launch.established.full.roll.plus.high` | 31, 32 | 26 |

| Peak RSS per AVL process | Stock D, KiB | Private AD, KiB |
| --- | ---: | ---: |
| B19 | 1,217,476–1,217,756 | 1,217,536–1,217,684 |
| B06 | 698,504–698,692 | 698,484–698,708 |

The largest paired AD RSS increase was 0.0292%. The observer recorded a sampled tree peak of 1,218.68 MiB, with 1,338 complete samples out of 1,343 total, zero unknown-affinity samples and terminal tracked-process absence. Zero samples contained claim-adjusted headroom. Sampled RSS can miss transient peaks and supplies no whole-tree admission proof for more concurrency. The observer’s compact close record binds the privately retained sample stream by SHA-256. [Observer binding](screen.json)

On 2026-12-17, the preparation reservation ran from 05:37:50 to 05:40:52 UTC. Independent manifest review followed after release. The replay reservation ran from 05:42:46 to 05:54:28 UTC. Within that window, the supervised screen used one AVL process at a time on CPU 0, one math thread per library and the observer on CPU 19. The report was written at 05:54:18.877 UTC and the observer close record at 05:54:19.389 UTC. Two earlier preparations stopped before any solver launch. The first omitted the recovery directory from the isolated Python import path. The second rejected the captured `AFIL` spelling. The corrected parser recognizes both AVL spellings and keeps the exact companion-set and digest checks. The failed local evidence stays distinct from the accepted screen.

The screen supplies exact native evidence for these 20 captured attempts. It has zero eligible service timing comparisons. The full direct expansion remains unrun and would require 511 fixed-deck pairs, or 1,022 fresh AVL invocations, separate admission, and capacity for the full staged inputs, both output trees and observer records. On the screen’s resource configuration that is roughly five hours of serial replay by extrapolation. The workload mix and I/O may change that estimate. Recalculate from the admitted full manifest and verify physical Windows backing space, ext4 blocks and inodes, and live memory with outstanding claims. Installed AD delivery, service performance, concurrency changes and reduction equivalence remain separate gates. [Full-pass prerequisites](../README.md#fixed-screen-and-expansion)

## Reproduce the public projection

Use the private WSL root of the completed third attempt. The command reads only the compact raw report, observer close, review summary and reference manifest. It checks their original SHA-256 digests, the status and pair order, the RSS gates and the terminal observer binding. The projection copies individual case ordinals and library basenames. The private artifacts, raw process identities and sample stream stay local. [Projection](project.py)

```sh
study=docs/studies/fw-integration/m9/recovery/native/screen
python3 -I -B "$study/project.py" "$LOCAL_NATIVE_SCREEN_ROOT" --verify "$study/screen.json"
```
