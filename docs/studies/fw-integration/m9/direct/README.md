# M7 DIRECT B19 timing and priority audit

The public installed stock DIRECT run reached complete CG at **1,706.668 s** and returned the committed result at **1,843.869 s**. The last required cruise result arrived **0.599 ms** before complete CG. In the separate fixed-cost replay of that run, the historical promoted-CG priority meets the prespecified limits for consideration in a live comparison. A single public trace supplies no measured scheduling speedup. [DIRECT handoff](https://github.com/M0ooBot/Optimizer/blob/27ca95cee0d2f8f5aef95abc481d0092e4b7850f/docs/studies/fw-integration/m7/direct/README.md) · [Frozen replay protocol](protocol.md)

## Original client and scheduler clocks

| Client observation, seconds from submission | M5 cold direct | M7 stock DIRECT | M5 cold powered and roll reduced |
|---|---:|---:|---:|
| Bound geometry | 0.646 | 0.768 | 0.651 |
| First aerodynamic evidence | 37.341 | 37.554 | 37.581 |
| First physical launch | 37.341 | 74.008 | 37.581 |
| Provisional CG | 147.861 | 43.822 | 68.172 |
| Last grid row | 272.430 | 278.828 | — |
| Last cruise row | 1,650.919 | 1,706.668 | — |
| Complete CG | 1,650.920 | 1,706.668 | 668.390 |
| Final receipt | 1,736.166 | 1,843.869 | 715.360 |

The historical direct and reduced arms are different workloads. The original three warm M5 direct receipts span 1,757.575–1,769.202 s, and complete CG spans 1,630.638–1,665.442 s. The one M7 cold receipt was 107.703 s later than the original M5 cold direct receipt, with complete CG 55.749 s later. These are observations from independent requests with changed work, software and timing boundaries. A paired installed-versus-harness run is still required to quantify integration overhead. [Original M5 campaign](../../m5/original/results.md) · [Case-level audit](audit.json)

M7's final grid row was `warm-expected.grid.grid-7.off` at 278.828 s. The final cruise parent, `design-high.cruise.pack_aft.off`, had no predecessors. It waited 1,551.706 s before its priority-12 dispatch, 122nd of 133. The parent then settled after 39.424 s. Its powered child dispatched 0.191 ms after parent settlement and occupied 113.992 s on the scheduler clock. It accounted for the last of exactly 33 CG and cruise rows. Worker-side complete-CG occurrence followed that accounting by 0.191 ms, and the client followed by 0.599 ms when comparing the two received events. The largest observed delay was waiting for the cruise parent to dispatch. Its counterpart in M5 cold direct waited 1,502.881 s. [Full scheduler, saved result and evidence archive](https://github.com/M0ooBot/Optimizer/blob/7f29f4d3c37d1e3da1f9d715fd4da1354e52b7f1/docs/studies/fw-integration/m7/workflow/b19/README.md)

M7’s final dependency was the late `design-high.fast.off` to `design-high.fast.level` pair. The parent waited 1,669.210 s and the child then occupied 119.690 s. The last case reached the client at 1,831.682 s, the committed progress event at 1,837.040 s and the structured reply at 1,843.869 s. The client tail was 5.359 s to the commit event and another 6.829 s to the final reply. M7’s saved service index separately records 4.259 s for evidence staging. Those intervals overlap and should be kept on their own clocks. Both flow5 outcomes arrived around 1,685.965 s, before complete CG and after roughly 1,438 and 1,491 s of ready wait observed directly in the saved scheduler records. The final receipt was gated by the fast chain. [M7 result discussion](https://github.com/M0ooBot/Optimizer/blob/76f894d3954083553db156f6a73ec48fcd3631de/docs/studies/fw-integration/m7/direct/b19-comparison.md#work-and-receipt)

## Work and resource differences

The published comparator reproduced exactly for all three comparisons. The two direct arms match all 147 mission roles and physical inputs, with 821 metric comparisons within tolerance, 1,095 finite comparisons without a specified tolerance, and zero changed support or check dispositions. Published case names stay distinct, including M5 `cold` and M7 `design` atmosphere labels. The M5 reduced comparisons retain 36 changed roll support descriptions and 36 missing direct measurements. M7 reports 151 logical entries including geometry and three diagnostics. The M7 queue has 133 pool dispatches, 16 coordinator-settled gaps and one immediate alias. The original M5 direct queue used 150 dispatches. Both direct arms preserve all 48 signed roll settings and all applicable diagnostic work.

| Count or resource | M5 cold direct | M7 stock DIRECT | M5 cold reduced |
|---|---:|---:|---:|
| Fresh AVL processes and AVL points | 273 | 275 | 106 |
| Electrical solves | 91 | 109 | 61 |
| Trim iterations | 516 | 516 | 300 |
| Flow5 processes / points | 4 / 12 | 4 / 12 | 4 / 12 |
| Summed AVL worker-seconds | 8,174.68 | 8,542.43 | 3,335.10 |
| Five-slot fixed CG work bound, seconds | 409.80 | 424.70 | — |
| Five-slot fixed full work bound, seconds | 1,664.42 | 1,740.68 | — |

M7 direct full-power launch removed four power-off prerequisites from the graph. The established full-power case at the warm and design expected contexts each added one AVL invocation from the changed initialization. Together these rows used 57.83 more recorded AVL seconds. Total recorded AVL time was 367.75 worker-seconds higher, including 151.24 in roll and 111.28 in launch. At ideal five-slot utilization, that native-time difference has a 73.55 s capacity scale. The case costs include execution conditions at the time of each run, so neither the phase totals nor the capacity calculation establish how much of the receipt difference came from the service integration. Work and dependency bounds use charged dispatch-to-settlement durations and separate native counters. M7's longest CG dependency spans 155.78 s, and the workload divided over five slots governs the larger 424.70 s bound. Unchanged stock work therefore leaves a substantial 90 s CG shortfall even with ideal dispatch.

M7 ran within five configured workers, CPUs 0–7 and one math thread. The 12,288 MiB plan separates 11,904 MiB for workers and 384 MiB for the coordinator. Both direct archives show a peak five claimed slots and 8,960 MiB peak active reservations. Mean occupied pool slots across the sampled pool interval were 4.755 for M7 and 4.808 for M5. Logged pool admission waits summed to 0.642 and 0.787 s respectively. M7 observed about 9.47 GiB of process-tree RSS versus 8.58 GiB for the original M5 cold direct service tree, with differences in sampler scope. The recorded pool intervals identify scheduler ready waits as the dominant recorded delay on the critical cruise and fast chains. The single M7 run supplies no six-worker admission evidence. [Work, graph and resource fields](audit.json)

## Fixed-cost comparison on the actual M7 queue

The untouched M7 static replay reproduced all 133 archived pool dispatches in sequence, matched the governing cases and stayed within **0.006 s** of the archived values for all five required fidelity milestones. The variant enables the historical promoted-CG key with earlier-cruise override off. It holds the negative opening ranks, five slots, memory claims, dependencies and charged dispatch spans fixed. The 16 local gap preparations and immediate alias consume the recorded coordinator intervals and no pool slots. Measured preparation of 1.539 s before first dispatch and 12.203 s after final settlement through client receipt stay outside both replay clocks. The previous three overrides on the separate M5 promoted baseline remain rejected.

| Replay observation, seconds from first dispatch | Static | Promoted CG |
|---|---:|---:|
| First supported physical launch | 72.464 | 72.464 |
| Provisional CG | 42.269 | 42.269 |
| Last grid row | 277.270 | 263.134 |
| Longest cruise parent ready wait | 1,551.701 | 491.660 |
| Longest unrelated ready wait | 1,669.204 | 1,652.245 |
| Complete CG and last cruise | 1,705.117 | 658.560 |
| Last flow5 settlement | 1,684.406 | 1,674.136 |
| Final settlement | 1,830.121 | 1,813.162 |

All frozen screen guards pass. Complete CG improves by 61.38% in this replay, while final settlement improves by 0.93%. The promoted schedule still misses the 90 and 300 s goals by 568.560 and 1,513.162 s on the model clock. The late powered cruise child remains the last CG outcome and picks up 13.484 s of ready wait after its earlier unpowered parent settles. Both schedules end on the same fast pair. The option qualifies only for consideration in a separately registered live comparison on the exact supported workload. [All per-case dispatches and frozen gates](scheduler-results.json.gz)

## Reproduce without a service

The audit reads pinned public Git blobs and uses the archived comparator’s offline `reconcile` functions against the original stored result, client receipt, VSM object and M5 content-addressed archive. The tools verify the scheduler hash in the stored result and the original wire response. They read only the required parts of the public M7 archive in memory and write no recovered run directory.

```powershell
python -B docs/studies/fw-integration/m9/direct/audit.py --verify docs/studies/fw-integration/m9/direct/audit.json
python -B docs/studies/fw-integration/m9/direct/scheduler.py --verify docs/studies/fw-integration/m9/direct/scheduler-results.json.gz
python -B -m unittest discover -s docs/studies/fw-integration/m9/direct -p 'test_direct.py' -v
```
