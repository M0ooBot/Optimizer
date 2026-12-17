# First-round stock direct timing floors

Every nominal warm stock direct attempt missed both targets. Holding the work through last-case accounting at its recorded cost, even a zero-second post-accounting interval leaves B19 more than 1,450 s and B06 more than 428 s above the 300 s delivery ceiling. Complete CG was already late before last-case accounting in all six attempts. These bounds describe the recorded stock direct workload and schedule. They do not bound a different implementation or schedule. [B19 audit](../../timing/b19/report.json) · [B06 audit](../../timing/b06/report.json)

## Client clocks and target misses

Seconds from submission. Complete CG and its miss use the 90 s target. Last case is the observed last-case-accounted client time and the optimistic floor if every later cost disappears. Its miss and final receipt both use the 300 s target. Commit receipt is the earlier client progress event. [B19 phases](../../timing/b19/attribution.json) · [B06 phases](../../timing/b06/attribution.json)

| Warm stock D | Complete CG | CG miss | Last case | 300 s miss at last case | Commit receipt | Final receipt | Final miss |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B19 warm 1 | 1,652.90 | 1,562.90 | 1,750.25 | 1,450.25 | 4,021.50 | 4,026.40 | 3,726.40 |
| B19 warm 2 | 1,660.14 | 1,570.14 | 1,762.17 | 1,462.17 | 3,983.23 | 3,988.05 | 3,688.05 |
| B19 warm 3 | 1,646.73 | 1,556.73 | 1,754.42 | 1,454.42 | 3,933.32 | 3,938.94 | 3,638.94 |
| B06 warm 1 | 678.65 | 588.65 | 738.20 | 438.20 | 2,117.07 | 2,118.65 | 1,818.65 |
| B06 warm 2 | 670.90 | 580.90 | 728.88 | 428.88 | 2,082.24 | 2,083.78 | 1,783.78 |
| B06 warm 3 | 680.71 | 590.71 | 736.23 | 436.23 | 2,091.91 | 2,093.27 | 1,793.27 |

The last observed external reap was `design-high.fast.level` on all six attempts. Even the earliest client-relative endpoint of the attributed reap interval was above 300 s in each run, ranging from 1,749.59 to 1,761.49 s on B19 and from 727.75 to 737.15 s on B06. A last reap identifies the observed terminal native case. Its critical dependency chain and prior queue waits need the scheduler trace. [Attribution clock definitions](../../timing/ATTRIBUTION.md#reading-the-intervals)

## Publication clocks

The exact internal staging duration stops before the saver finishes writing indexes, rechecking bindings and publishing the run. The server pre-saver-to-commit interval is the difference between recorded server markers and includes other work. The client last-case-to-commit interval also spans work outside staging. These summaries do not isolate the full saver call or its flush, reopen and finalization costs. Final less staging is an arithmetic scenario that removes only the measured staging duration, with every other cost fixed. It still misses 300 s in all six attempts. The previous offline storage replay used a different save path and supplies no replacement time for this arithmetic. [Attribution clock definitions](../../timing/ATTRIBUTION.md#reading-the-intervals) · [Offline replay](../baseline/README.md)

| Warm stock D | Staging duration | Server pre-saver to commit | Client last case to commit | Client commit to final | Client last case to final | Final less staging |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| B19 warm 1 | 2,268.04 | 2,270.59 | 2,271.25 | 4.90 | 2,276.15 | 1,758.36 |
| B19 warm 2 | 2,217.84 | 2,220.39 | 2,221.06 | 4.82 | 2,225.88 | 1,770.21 |
| B19 warm 3 | 2,175.71 | 2,178.17 | 2,178.90 | 5.62 | 2,184.52 | 1,763.23 |
| B06 warm 1 | 1,377.35 | 1,378.85 | 1,378.87 | 1.58 | 1,380.46 | 741.30 |
| B06 warm 2 | 1,351.15 | 1,353.33 | 1,353.35 | 1.54 | 1,354.90 | 732.63 |
| B06 warm 3 | 1,354.42 | 1,355.61 | 1,355.68 | 1.36 | 1,357.04 | 738.85 |

## Dependencies for a new feasibility claim

1. Bind each exact direct plan and terminal receipt to its scheduler trace. Reconstruct the complete-CG and full-work dependencies, accounting for conditional work, retractions, retries, VSM, eligible Flow5 and shared producers. Separate time spent waiting ready or awaiting admission from occupied worker time. Find the longest weighted path and its actual driver for each milestone.
2. At fixed observed costs, calculate the maximum of occupied slot-seconds divided by worker count, the weighted dependency path, and comparable reservation MiB-seconds divided by the admitted memory ceiling. Add measured nonoverlapping serial spans separately. The old M5 bounds used different work and cannot supply costs for these six attempts. [Prior archived method](../../feasibility/README.md#work-dependencies-and-opening-overlap)
3. Measure five versus six in a separate authorized public experiment after exact native equivalence. Hold the direct plan, binary, queue policy, affinity, one math thread per library, endpoint clocks and evidence policy fixed. Verify the coordinator, retained workers, children, diagnostic processes, outstanding claims and host headroom together at admission and during runs. The first-round timing audit did not establish continuous claim-adjusted headroom. Six workers remains an experiment. The compliant M8 configuration stays at five and needs its own installed measurement. [Recovery scheduling and gates](../../../../../FW_SOLVER_PUBLIC_RECOVERY.md#c--storage-and-performance) · [First-round disposition](../../TIMED.md)

## Reproduce

The script reads only the four checked-in audit and attribution summaries. It joins the records by original attempt hash and checks the client clock order and recorded target misses before printing the two tables.

```sh
python3 -I -B docs/studies/fw-integration/m9/recovery/feasibility/summarize.py
```
