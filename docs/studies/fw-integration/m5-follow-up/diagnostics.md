# M5 follow-up diagnostics

The four arms completed one cold request and three alternating warm rounds on the frozen B19 workload. Receipt measures client submission through the reply after publication. Server startup, request preparation, slot wait, work, cleanup and publication are available separately in the saved records. The reference uses the promoted ready queue, five retained request workers, exact request-scoped power sharing and immediate verified aliases. Every AVL operating point starts a fresh native process in all four arms. [Campaign protocol](campaign-protocol.md) · [Results and per-request timing summaries](results.json)

## Timing and disposition

| Arm | Cold receipt (s) | Warm receipts in round order (s) | Warm receipt median (s) | Change vs stock | Complete CG median (s) | Distinct worker processes |
|---|---:|---|---:|---:|---:|---:|
| Promoted stock | 718.28 | 755.04, 743.55, 706.49 | 743.55 | Reference | 341.61 | 5 |
| Earlier cruise | 738.79 | 739.85, 724.01, 695.08 | 724.01 | −2.63% | 314.86 | 5 |
| Fresh workers | 728.55 | 750.77, 744.39, 724.44 | 744.39 | +0.11% | 330.39 | 149 |
| Private AVL | 348.23 | 347.88, 328.14, 323.97 | 328.14 | −55.87% | 151.42 | 5 |

All 16 requests met the bound geometry, first aerodynamic observation and preliminary low-speed targets. All missed 90 s for complete CG and stability and 300 s for a committed routine assessment. For private AVL, the median misses were 61.42 s and 28.14 s respectively. Its provisional 24.30 s median covers an early subset. Full CG still requires every grid station and cruise row.

Keep the promoted schedule. Earlier dispatch reduced complete CG by 7.83% at the warm median, while its full-receipt difference was within the Stage 8 normal variation band. It saved 11.41–19.54 s in the three warm receipts and took 20.51 s longer in the cold receipt. Retain five workers. Fresh workers removed idle worker residency but had mixed paired changes from −4.27 to +17.95 s warm and added 10.28 s cold, with unchanged numerical coverage. The private solver advances to further paired experiments only. Its warm receipt improved by 382.52–415.41 s per pair with full parity. Keep stock as the default.

The sampled WSL telemetry found up to three other AVL processes and one other flow5 process on the host, with no sampled campaign affinity overlap and no OpenFOAM processes. The observer is cadence-limited and does not classify Windows host processes. Receipt ranges overlap for the stock schedules, so a small difference within that band does not establish a speed gain. The private-arm effect was consistent and far larger than the spread. [Host receipt windows](host/rollup.json) · [Timing and target results](results.md) · [Stage 8 bands](../../../FW_SOLVER_ARCHITECTURE.md#8-measure-performance-from-the-first-working-component)

## Dispatch, fairness and critical path

| Warm median observation (s) | Promoted stock | Earlier cruise | Fresh workers | Private AVL |
|---|---:|---:|---:|---:|
| Longest ready-to-submit cruise-parent wait | 276.64 | 147.91 | 262.95 | 121.68 |
| Longest ready-to-submit wait outside cruise and grid | 670.30 | 652.00 | 669.66 | 296.34 |
| Last grid case received | 178.90 | 263.71 | 175.43 | 75.78 |
| Last cruise case received | 341.60 | 314.86 | 330.39 | 151.42 |
| First launch case with a physical result | 41.02 | 38.97 | 38.14 | 16.79 |
| Summed native AVL wall time | 3,469.95 | 3,397.38 | 3,370.02 | 1,473.79 |

Earlier dispatch reduces the parent bottleneck but shifts waiting to grid work. The last grid case arrives 84.81 s later at the warm median. The first launch result remains early and the longest non-CG wait does not increase at the median. All expected work settled. The policy replay preserved the opening and observed a maximum streak of three CG promotions when another job fit. Long waits for low-priority variations remain visible. [Dispatch policy replay](cruise-policy-replay.md) · [Per-case waits and client observations](results.json)

The final receipt chain in 14 of 16 requests starts at `cold-high.fast.off` and ends at its dependent `cold-high.fast.level`, followed by verification, publication and reply. Cold promoted stock ended on `cold-high.launch.initial.off` followed by `cold-high.launch.initial.level`. In warm round 3, the earlier-cruise arm ended on `cold-high.launch.established.off` followed by `cold-high.launch.established.level`. Private AVL still spent 296.34 s at the warm median waiting to submit the cold-high fast parent. The two fast jobs together occupied about 29 s on the median private receipt, and the post-work interval was about 3 s. Private AVL's 1,473.79 summed native seconds alone imply about 295 s at ideal five-slot utilization. The observation is a capacity approximation because durations include concurrent runtime effects and the full request also does non-AVL work. The next paired full-receipt experiment should test a bounded further reduction in work or eligible native cost. A separate CG experiment should address the cruise dependency chain while retaining all nine grid stations and launch priority.

Each request ran 146 case jobs, one VSM job and two flow5 jobs. AVL used 106 invocations, 106 starts, 106 operating points, 48 electrical solves and zero retries. The 149 workers in fresh mode are unique across completed jobs. The retained arms used five throughout. Peak sampled service-tree RSS medians were 9.39, 9.38, 9.19 and 8.85 GiB in table order. Average busy logical CPUs remained near five. Coordinator ready waits dominated the terminal chain. The sum of pool admission waits was below one second at every arm's warm median. [Resource, critical-path and process records](results.json)

## Coverage and governing evidence

Each request retained 147 records. It dispatched 94, immediately reused one, preserved 36 estimate-only rows and exposed 16 declared gaps. Four dispatched launch rows remained unresolved for incomplete matched strip profile drag. They were `cold-high.launch.initial.level`, `warm-expected.launch.initial.full`, `warm-expected.launch.initial.level` and `warm-high.launch.initial.level`. The nine grid stations remained marginal with an inconclusive proposal. All seven held-outs agreed in applicability, coverage, decision and numerical checks in each pair. The reference set comprises the on/off pairs for cold expected aft cruise, cold low forward cruise, warm high aft cruise, and the warm expected grid station 4 power-off case. [Per-pair outcomes and held-out case IDs](results.json)

- **W5** retains 48 roll estimates and 12 direct settings, leaving 36 estimate-only settings. Both signs of the 8 m/s initial power-off low-pitch case governed and were directly observed, as did both signs of the 10 m/s established power-off nominal case. All four ranked first for their corresponding signs. Each of the 12 pairs records the same incomplete-estimator review item. W5 stays open, and the primary 8 m/s lookup gaps remain separate from the archived +9° sensitivity.
- **W6** and **W12** fail on all 24 cruise rows in every arm. `warm-high.cruise.pack_aft.off` governs both. The saved directional derivative is 0.022334 rad⁻¹ against 0.04 rad⁻¹, and the Dutch roll damping ratio is 0.018119 against 0.08. The independent W12 equation reconstructions use the saved derivatives and inertia. Physical validation remains open.
- **VSM** attempted nine states and supported four, with an unresolved peak and identical work and results in all pairs. W7, P1, W9 and W10 remain open. The timed mass and aerodynamic model remains uncut. Final motor and disc cutout and the installed 15 mm disc clearance remain CAD checks. [Previous decision checkpoint](../m5/cfd/CHECKPOINT.md) · [Current recurring checks](results.json)

All 12 pairs passed the strict numerical, coverage and decision checks. The exact native checks preserve the inputs, five raw AVL numerical sections, per-attempt warning and convergence lines, aggregate counts other than elapsed native time, dense cases, diagnostic evidence and final numerical report. Signed roll governors and unresolved cases survived all worker and solver changes. [Exact comparison records](results.json)

## Flow5 and CFD

The legacy field `flow5_matches` is false in all four earlier-cruise pairs and all four fresh-worker pairs. It is true in the four private AVL pairs. The eight false entries each produce the generic review item “Eligible flow5 diagnostic outcomes changed.” Comparing the original audits shows only `state_id` differences in the eligible and selected rows. These numbers are local to a worker's observation sequence.

| Selection | Promoted and private local IDs | Earlier cruise local IDs | Fresh workers local IDs |
|---|---|---|---|
| Warm expected powered cruise, forward and aft | 2, 3 | 5, 6 | 1, 1 |
| Warm expected steady climb, initial and established | 5, 4 | 5, 4 | 2, 2 |

The separate checks rederive both selections from each request's committed records, verify the local IDs and full observation SHA-256, and compare physical inputs, outputs and native evidence. All 12 pairs have zero physical parity issues, zero diagnostic numerical or decision changes, and both expected warnings. The selections remain `warm-expected.cruise.pack_aft.level` and `warm-expected.launch.initial.steady`, with hypothetical pitch residuals of −0.196716 and −0.102029 N·m. Their adjusted axial residuals of +0.005892 and −0.004974 N remain within tolerance. Each request ran four flow5 native invocations and 12 operating points for these two checks. Flow5 remains diagnostic and separate from the optimizer's scoring and from CFD validation. [Flow5 reviews and bindings](results.json)

The recurring audit reviews every arm and round. All 125 applicable finned flight rows per request still lack a compatible independent CFD match. The lift-validation branch reproduces the historical bare result on both grids. The separate fresh stock and private AVL replay preserves the original matched bare comparison. The later exploratory transition work leaves independent finned, deflected, installed and dynamic validation open. Keep all ten findings in the shared register and keep OpenFOAM outside routine dispatch and timing. [CFD workbench review](cfd/workbench.md) · [Fresh bare cross-check](cfd/bare.md) · [Shared discrepancy register](../m6/cfd/LEDGER.md) · [Platform recovery limits](recovery/README.md)
