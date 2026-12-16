# M5 B19 diagnostic annex

The promoted CG queue brought the warm median complete CG and stability observation to **308.24 s**, down from **666.41 s** with immediate aliases alone. Its warm median committed receipt was **714.51 s**. All 16 follow-up comparisons qualified. Campaign 01 preserved the numerical and decision evidence and passed one of four scheduling gates. Worker-local electrical caching explains its three failed work-count comparisons. [Campaign 01 report](original/results.json) · [Follow-up report](follow-up/results.json) · [Electrical audit](campaign01-electrical-audit.md)

## Observations and work

Timings are warm medians in seconds. Cold values and all three warm samples are in the campaign reports.

| Campaign and arm | First aerodynamic | Provisional CG | Complete CG and stability | Committed receipt | AVL starts per request | Trim iterations |
|---|---:|---:|---:|---:|---:|---:|
| 01 phase power plus roll | 39.11 | Unmeasured | 646.53 | 857.74 | 106 | 300 |
| 01 direct queue | 38.79 | 149.08 | 1,661.82 | 1,760.76 | 273 | 516 |
| 01 queue power plus roll | 39.07 | 68.31 | 663.12 | 712.64 | 106 | 300 |
| 02 phase power plus roll | 38.28 | Unmeasured | 638.55 | 850.17 | 106 | 300 |
| 02 worker alias | 38.23 | 67.70 | 666.74 | 714.95 | 106 | 300 |
| 02 immediate alias | 38.25 | 42.38 | 666.41 | 718.88 | 106 | 300 |
| 02 immediate alias with promoted CG | 38.26 | 42.90 | 308.24 | 714.51 | 106 | 300 |

All 28 requests met the 10 s geometry, 60 s aerodynamic and 150 s preliminary low-speed observation targets. All missed the 90 s complete CG and 300 s committed receipt targets. The provisional observation consists of the two warm expected grid endpoints and available cruise stability evidence with pending stations and variations marked. Immediate alias delivery exposed provisional CG about 25 s earlier on the warm median. The follow-up used its own common cache policy and alternated the order and reverse order. Inner and outer arm positions remain paired, and three warm observations give a descriptive range.

Campaign 01 used 1,940 fresh AVL starts across 12 requests. Campaign 02 used 1,696 across 16. Both had zero lifting-line attempts and zero retries. Every follow-up request charged 48 electrical solves from 10 available-power owners and 38 required-thrust calls. Each had 34 cache hits and 10 settled owner outcomes. Across the 16 requests this was 768 charged solves and 544 reused available-power requests, from 1,312 electrical lookups. The cache carried evidence within each request. Fresh AVL starts retained unique process identity and deck evidence through replay.

## Waits, capacity and cleanup

In Campaign 01 the queue moved direct grid work ahead of the late variations, yet the complete CG observation still required variation cruise evidence. In the cold queue controls, the grid finished at 272.43 s direct and 177.27 s with power plus roll. Cold-high aft powered cruise finished at 1,650.92 s and 668.39 s. In Campaign 02 the promoted queue moved the complete CG observation into the 301.28–346.09 s range. Its complete routine remained gated by later work. All four promoted requests ended on the cold-high fast power-off to powered-level dependency. In warm round 3 those cases settled at 684.11 s and 714.28 s, with committed receipt at 717.15 s. The same round's phase control settled warm expected at 181.13 s, variations at 563.66 s, grid at 637.67 s, roll at 829.90 s and flow5 at 845.60 s. [Follow-up traces and receipt index](follow-up/release/release.json)

The 346.09 s complete CG observation was the promoted arm's warm round 3. Cold-high aft power-off cruise became ready at 0.054 s, first encountered capacity contention at 0.062 s and submitted at 280.405 s. It started at 280.440 s and settled at 319.104 s. Its level-powered child submitted immediately and settled at 346.091 s. The equivalent power-off case submitted at 237.59, 242.63 and 242.09 s in the other promoted rounds. Three equal-priority powered cruise cases and a launch reference were active around the late admission. The pool recorded zero host-memory waits. The outlier primarily reflects pre-submit capacity and job ordering, with about 40 s more seed admission delay than the other warm rounds.

| Campaign and arm | Mean occupied workers | Mean busy logical CPUs | Peak sampled worker-tree GiB | Peak idle-context GiB |
|---|---:|---:|---:|---:|
| 01 phase power plus roll | 3.97–3.99 | 4.23–4.25 | 8.95 | 1.27 |
| 01 direct queue | 4.74–4.78 | 5.00–5.03 | 9.65 | 1.50 |
| 01 queue power plus roll | 4.76–4.77 | 5.03–5.05 | 9.07 | 1.31 |
| 02 phase power plus roll | 3.97–3.98 | 4.22–4.23 | 8.93 | 1.29 |
| 02 worker alias | 4.75–4.77 | 5.01–5.04 | 9.07 | 1.32 |
| 02 immediate alias | 4.76–4.80 | 5.02–5.07 | 9.08 | 1.32 |
| 02 immediate alias with promoted CG | 4.77–4.83 | 5.04–5.10 | 9.12 | 1.34 |

The resource ranges include cold and warm requests. CPU utilization includes the process tree and support work. Worker-tree RSS sums sampled resident pages across processes and can count shared pages more than once. Peak accounted reservations were 8,960 MiB with a 12,288 MiB request cap and eight logical CPUs. Cleanup was 0.05–0.15 s and final publication was 0.09–0.23 s. The reports retain preparation, evidence packing, verification and reply delivery as separate intervals. The queue's raw flow5 timer sums its per-diagnostic submission intervals, which can overlap. The phase arm records one serial flow5 interval.

The 1,580 pool submissions in Campaign 01 and 2,172 in Campaign 02 all started and settled. All 28 requests recorded one clean pool shutdown with no forced termination, reset or host-memory wait. The case ledger retained 147 records in every request. This establishes eventual completion under the measured workload. Lower-priority ready work still waited substantially. Cold-high fast power-off had the longest observed pre-submit wait of 1,602.35 s in the direct queue, 649.01 s in the original combined queue and 645.92–648.72 s across the follow-up queue arms. Those records provide a bounded observation for these requests. Constrained-memory, crash and deadline behavior is separately exercised in the [fault controls](faults/README.md).

## Aerodynamic and diagnostic disposition

- The direct campaign dispatched 130 case rows, reused one and retained 16 declared gaps. Every combined arm dispatched 94 rows, reused one, retained 36 estimate-only rows and kept the same 16 declared gaps. All seven held-outs stayed visible with the same applicability, decisions, supported coverage and values in band. The nine grid stations remained marginal and the proposal inconclusive.
- Each request retained 24 W6 and 24 W12 cruise failures. Warm high-mass aft power-off governed both. W6 yaw stability was 0.022334/rad against 0.040/rad. W12 Dutch-roll damping was 0.01812 against 0.080.
- Both signs of the governing roll commands were directly checked in the 12 of 48 combined roll settings. At 8 m/s the warm expected initial power-off low edge governed with 2.640° travel margin in each sign. At 10 m/s the established power-off nominal edge governed at 2.788° in each sign. W5 stays unresolved.
- The warm expected 8 m/s launch retained an independently supported steady-climb state at 2.071 m/s. Its full and level rows retained incomplete matched strip profile drag. The cold-high and warm-high initial level rows had the same gap. At 10 m/s the warm expected full-thrust state retained 3.671 N axial excess and the steady-climb state 2.588 m/s. The primary lookup evidence remains separate from the +9° sensitivity.
- VSM retained four supported points out of nine and an unresolved wing peak. Flow5 remained bound to warm aft powered cruise and 8 m/s steady climb. The paired physical reconstruction preserved both pitch warnings and the ordered diagnostic evidence. The historical bare CFD case has an unresolved source binding against M5, and 125 flight cases lack a finned CFD match. The [discrepancy register](cfd/LEDGER.md) preserves these findings.
- W7, P1, W9 and W10 remain open. W9 depends on the final CAD installation and the 15 mm propeller-disc clearance after cutting.

## Verification scope and next measurements

Each cell shows the held-out cases agreeing on applicability, decisions, coverage and numerical bands. Pair qualification also checks work and diagnostic evidence.

| Campaign and pair | Cold | Warm 1 | Warm 2 | Warm 3 |
|---|---:|---:|---:|---:|
| 01 reductions | 7/7 | 7/7 | 7/7 | 7/7 |
| 01 scheduling | 7/7 | 7/7 | 7/7 | 7/7 |
| 02 scheduler recheck | 7/7 | 7/7 | 7/7 | 7/7 |
| 02 alias delivery | 7/7 | 7/7 | 7/7 | 7/7 |
| 02 CG priority | 7/7 | 7/7 | 7/7 | 7/7 |
| 02 combined follow-up | 7/7 | 7/7 | 7/7 | 7/7 |

The 8 m/s primary profile gaps remain in each complete request. The archived +9° trial was a seven-case sensitivity with 140 omitted rows. It found supported profile coverage over 380/380 strips for the one warm expected 8 m/s level case and included six signed roll settings. It used 17 fresh AVL starts and carries its own outcome and scope. This sensitivity does not change the primary profile assessment. [Archived sensitivity and request scope](../m3/expanded/expanded-results.md#sensitivity-plus9)

Each timed request included two flow5 comparisons using four native invocations and 12 operating points. The warm medians across all arms ranged from 14.69 to 15.15 summed native worker seconds and 15.21 to 15.66 s from the first flow5 slot admission to the last settlement. The phase control serializes this interval behind its roll wave. The queue can overlap it with optimizer work. The warm median evidence packing stage took 0.17–0.38 s and evidence verification 2.46–4.88 s. VSM used 17 native calls, 17 matrix builds, 6,982 Picard updates and eight Reynolds refreshes per request. Its nine requested states, four supported states and zero retries were identical between arms. [Campaign 01 report](original/results.json) · [Follow-up report](follow-up/results.json)

The native control matrix used fresh serial, retained reverse-order, retained concurrent and memory-constrained layouts. All 16 observations matched their physical case digests and each used a fresh stock AVL process. The control included a changed CG reference, changed same-size geometry, changed profile policy and single-native admission under constrained memory. Real deadline and cancellation tests checked process reaping and absent final results. The test matrix also covered failed workers, delayed and reversed completion, scoped exact reuse, bounded retries, and temporary versus permanent memory refusal. This demonstrates fresh stock per point inside both fresh and retained worker contexts. Full-routine timing used retained workers only. The isolated pivot repair has parity in its captured native scope. A [separate full-request diagnostic](native/private-pivot-pair.md) checks the two fresh-process builds at mission level. It carries no timing or reuse claim. [Fault and session controls](faults/README.md) · [Private pivot experiment](native/pivots.md)

The next timing experiment should reduce measured native work. The promoted arm's warm median summed AVL time was 3,337 s, or about 667 s at perfect occupancy of the same five workers. The isolated profile attributes 51–64% of native time to velocity summation and 29–40% to LU factorization. Test a velocity-summation or state-budget change against fresh stock, retaining complete force, moment, derivative, strip and mission evidence. Track the pre-submit age of equally ranked cruise references in that next cold/warm comparison to detect recurrence of the complete-CG tail. Matched finned CFD, the final installed clearance check, independent dynamic evidence, and design-to-design comparison remain open in the [discrepancy register](cfd/LEDGER.md). [Native cost attribution](native/attribution.md)
