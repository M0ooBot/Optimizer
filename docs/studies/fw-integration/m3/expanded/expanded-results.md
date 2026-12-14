# M3 expanded direct results

The reference uses uncut B19, stock AVL 3.52, 12 chordwise panels, and the primary −7° to +8° section lookup. The timing covers this direct development workload and the guarded bare neutral VSM sweep. Full-routine timing and flow5 checks remain for later milestones.

## Numerical support and model limits

The native decks and captured loads support numerical replay, force and moment closure and signed roll checks. The separate fresh-state parity and mesh evidence check repeatability and numerical sensitivity. The historical launch comparison also uses AVL and NeuralFoil. It varies hinge and lookup details and gives a cross-check within the shared model family.

At the 15° path cap, a supported steady state gives 8 sin(15°) = 2.071 m/s at 8 m/s, or 10 sin(15°) = 2.588 m/s at 10 m/s. The physical prediction is that the modeled aircraft can balance forces and pitch moment at that prescribed speed and path within installed thrust and electrical limits. Maximum climb rate and aircraft flight performance remain unverified. Held-path full-thrust axial excess is a separate observation.

The M2 clean MH45 comparison met the 15% drag target at six of ten cruise points. All four misses underpredicted section drag. Keep that uncertainty on drag-dependent power, endurance and climb feasibility. All 380 matched rows are required for total drag. The loads omit propeller slipstream, propeller torque, and profile and installation drag moments. Bare neutral VSM lost complete operating support above 6° in M2. Fixed-speed direct dispatch proceeds while W7 stays open. Stall, release, the cutout and full-aircraft authority remain unverified.

## Geometry and installation

| Item | Bound value |
| --- | --- |
| Motor XYZ (m) | [0.3947, 0, 0.016] |
| Thrust application XYZ (m) | [0.427, 0, 0.016] |
| Thrust axis | [-1, 0, 0] |
| Disc center XYZ (m) | [0.427, 0, 0.016] |
| Disc diameter (m) | 0.254 |
| Interference | uncut installation needs CAD review |
| Required cutout | Review motor recess and swept-disc cutout in CAD; workbook anticipates disc interference |
| Required post-cut disc clearance (m) | 0.015 |

Both geometry and mass model use the uncut airframe. Keep W9 open until the final CAD clearance check. The case tables record the bound day, mass, battery placement and actual CG.

## Warm expected launch

| Speed (m/s) | Mode | Support | Profile strips | Pitch (°) | Thrust (N) | Electrical power (W) | Axial excess or residual (N) | Climb rate (m/s) | Climb margin (m/s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 8 | full | unresolved | 378/380 | -4.032 | 7.136 | 135.7 | — | — | — |
| 8 | level | unresolved | 376/380 | -2.023 | 0.8 | — | — | — | — |
| 8 | off | supported | 376/380 | -1.747 | 0 | — | — | — | — |
| 8 | steady | supported | 380/380 | -2.374 | 2.917 | 50.02 | -0.003654 | 2.071 | 0.5706 |
| 10 | full | supported | 380/380 | 0.9529 | 6.51 | 135.7 | 3.671 | — | — |
| 10 | level | supported | 380/380 | 2.54 | 0.4988 | 14.02 | -0.002205 | 0 | — |
| 10 | off | supported | 380/380 | 2.689 | 0 | — | -0.4994 | — | — |
| 10 | steady | supported | 380/380 | 2.078 | 2.823 | 55.4 | -0.002021 | 2.588 | 1.088 |

The electrical power shown for held full thrust describes the installed operating point. When strips are missing, the axial excess remains open. A level attempt with unresolved balance does not supply accepted electrical demand.

## expanded-cold

[Case table](expanded-cold-cases.csv) · [Mission assessment and scope](expanded-cold-mission.json) · [Timing ledger](expanded-cold-timing.json) · [Request hashes](requests/expanded-cold/release.json)

Completed 147 case records with 0 roster omissions and 0 observed bounded exhaustions. The scope ledger lists every selected and omitted ID. Declared gaps count as recorded cases. The 12-state longitudinal and nine-state roll allowances apply per dispatched case. Static thrust consumes zero AVL states.

| Phase | Cases | Dispatches | Reuse | Unresolved | AVL points | Starts | Internal iterations | Retries | Evidence writes worker-s | Phase span s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cruise | 24 | 24 | 0 | 0 | 60 | 60 | 72 | 0 | 5.458 | 1101 |
| fast | 12 | 12 | 0 | 0 | 29 | 29 | 36 | 0 | 1.816 | 1218 |
| grid | 9 | 8 | 1 | 0 | 8 | 8 | 32 | 0 | 0.5993 | 79.41 |
| launch | 48 | 32 | 0 | 20 | 80 | 80 | 88 | 0 | 6.2 | 1196 |
| roll | 48 | 48 | 0 | 0 | 96 | 96 | 288 | 0 | 5.476 | 684.8 |
| static | 6 | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 0.01913 | 935.2 |

Phase spans between first and last worker observations can overlap. Worker-seconds include simultaneous work. These elapsed observations establish no warm-pair speedup.

| Wave | Elapsed s | Gating worker | Queue and prep s | Gating job s | Collect s | Gating cases |
| --- | --- | --- | --- | --- | --- | --- |
| warm_expected | 327.3 | ForkProcess-5 | 0.4948 | 326.8 | 0.005963 | warm-expected.launch.established.off, warm-expected.launch.established.level, warm-expected.launch.established.full, warm-expected.launch.established.steady |
| variations | 899.1 | ForkProcess-1 | 736.8 | 162.2 | 0.002876 | cold-high.fast.off, cold-high.fast.level |
| grid | 79.45 | ForkProcess-5 | 37.8 | 41.65 | 0.001655 | warm-expected.grid.grid-6.off |
| roll | 684.8 | ForkProcess-4 | 610.9 | 73.89 | 0.001664 | warm-expected.launch.established.steady.roll.plus.high |

Server startup 0.7198 s and lock wait 5.618e-05 s. The client received geometry at 0.001091 s and its first aerodynamic value at 36.74 s. The first supported aerodynamic value arrived at 36.74 s. Final receipt was at 1996 s. The direct benchmark observed 87.4% worker job occupancy across the request and a sampled process-tree peak of 7411.3 MiB. The ledger gives actual affinity, CPU utilization, memory pressure, worker readiness and client receipt delays. Phase-resolved peak memory was not recorded.

After the final direct wave, 5.451 s elapsed to receipt. Recorded reduction took 0.09034 s, verification 4.667 s, evidence partitioning 0.4696 s, cleanup 0.05447 s and result publication 0.1683 s. Queue and preparation include preceding jobs on the same worker, isolated in the timing ledger.

The VSM work overlaps direct tasks and its measured tail is in the timing ledger.

First aerodynamic observation met the 60 s target. The 300 s routine ceiling provides context for the expanded direct receipt. The exhaustive grid and roll waves are individually timed, and this campaign omits the full routine roster.

Bare neutral VSM returned operating_support_gap from 9 requested angles, 0 refinements, 17 native solves and 0 retries. 4 states had operating support. The active allowance reserves 104 native solves across at most 13 angles. The retained VSM events record local and wing-peak support gaps.

| Requirement | Assessment | Governing |
| --- | --- | --- |
| P1 | unresolved | — |
| W10 | unresolved | — |
| W2 | marginal | cold-expected.cruise.pack_aft.level |
| W3 | unresolved | cold-expected.fast.off |
| W4 | unresolved | cold-expected.fast.off |
| W5 | unresolved | ['warm-expected.launch.initial.off.roll.minus.low', 2.6396175102522115] |
| W7 | unresolved | — |
| W9 | unresolved | — |

Provisional mechanical roll travel from aerodynamic trims 10.27° with governing surface elevon_left and edge high. The mission ledger lists every contributing state, missing pitch prerequisite and blocked day. A full-day result requires qualified same-run W7 samples at low, expected and high mass.

Expected-mass launch roll rows cover the warm day only. The low- and high-mass full-thrust and steady launch rows are explicit gaps.

| M4 input | Governing eligible case | Selection metric | Value |
| --- | --- | --- | --- |
| climb | warm-expected.launch.initial.steady | climb_margin_m_s | 0.5706 |
| cruise | warm-expected.cruise.pack_aft.level | electrical_power_w | 17.87 |

## sensitivity-plus9

[Case table](sensitivity-plus9-cases.csv) · [Mission assessment and scope](sensitivity-plus9-mission.json) · [Timing ledger](sensitivity-plus9-timing.json) · [Request hashes](requests/sensitivity-plus9/release.json)

Completed 7 case records with 140 roster omissions and 0 observed bounded exhaustions. The scope ledger lists every selected and omitted ID. Declared gaps count as recorded cases. The 12-state longitudinal and nine-state roll allowances apply per dispatched case. Static thrust consumes zero AVL states.

| Phase | Cases | Dispatches | Reuse | Unresolved | AVL points | Starts | Internal iterations | Retries | Evidence writes worker-s | Phase span s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| launch | 1 | 1 | 0 | 0 | 5 | 5 | 2 | 0 | 0.6713 | 143.4 |
| roll | 6 | 6 | 0 | 0 | 12 | 12 | 36 | 0 | 1.259 | 385.8 |

Phase spans between first and last worker observations can overlap. Worker-seconds include simultaneous work. These elapsed observations establish no warm-pair speedup.

| Wave | Elapsed s | Gating worker | Queue and prep s | Gating job s | Collect s | Gating cases |
| --- | --- | --- | --- | --- | --- | --- |
| warm_expected | 143.9 | ForkProcess-1 | 0.475 | 143.5 | 0.00421 | warm-expected.launch.initial.level |
| roll | 385.8 | ForkProcess-1 | 319.5 | 66.26 | 0.001741 | warm-expected.launch.initial.level.roll.plus.high |

Server startup 0.642 s and lock wait 4.699e-05 s. The client received geometry at 0.001359 s and its first aerodynamic value at 143.9 s. The first supported aerodynamic value arrived at 143.9 s. Final receipt was at 530.1 s. The direct benchmark observed 99.8% worker job occupancy across the request and a sampled process-tree peak of 1564.9 MiB. The ledger gives actual affinity, CPU utilization, memory pressure, worker readiness and client receipt delays. Phase-resolved peak memory was not recorded.

After the final direct wave, 0.3523 s elapsed to receipt. Recorded reduction took 0.008495 s, verification 0.2771 s, evidence partitioning 0.03216 s, cleanup 0.01168 s and result publication 0.02233 s. Queue and preparation include preceding jobs on the same worker, isolated in the timing ledger.

This request omitted VSM.

| Requirement | Assessment | Governing |
| --- | --- | --- |
| P1 | unresolved | — |
| W10 | unresolved | — |
| W2 | unresolved | — |
| W3 | unresolved | warm-expected.launch.initial.level |
| W4 | unresolved | warm-expected.launch.initial.level |
| W5 | unresolved | ['warm-expected.launch.initial.level.roll.minus.low', 8.41592612629689] |
| W7 | unresolved | — |
| W9 | unresolved | — |

Provisional mechanical roll travel from aerodynamic trims 16.05° with governing surface elevon_left and edge low. The mission ledger lists every contributing state, missing pitch prerequisite and blocked day. A full-day result requires qualified same-run W7 samples at low, expected and high mass.

| M4 input | Governing eligible case | Selection metric | Value |
| --- | --- | --- | --- |
| climb | — | climb_margin_m_s | — |
| cruise | — | electrical_power_w | — |

This isolated control changes the polar window and retrims the 8 m/s warm expected level case and six roll settings. Its scope omits the low- and high-mass launch rows. Provisional travel comes only from the scoped records. Signed travel margins may therefore change with the available common-travel evidence as well as the polar lookup. [Matched cases and numerical deltas](plus9-comparison.csv)

## mesh-six

[Case table](mesh-six-cases.csv) · [Mission assessment and scope](mesh-six-mission.json) · [Timing ledger](mesh-six-timing.json) · [Request hashes](requests/mesh-six/release.json)

Completed 147 case records with 0 roster omissions and 0 observed bounded exhaustions. The scope ledger lists every selected and omitted ID. Declared gaps count as recorded cases. The 12-state longitudinal and nine-state roll allowances apply per dispatched case. Static thrust consumes zero AVL states.

| Phase | Cases | Dispatches | Reuse | Unresolved | AVL points | Starts | Internal iterations | Retries | Evidence writes worker-s | Phase span s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cruise | 24 | 24 | 0 | 0 | 60 | 60 | 72 | 0 | 4.268 | 462.4 |
| fast | 12 | 12 | 0 | 0 | 28 | 28 | 36 | 0 | 1.708 | 422 |
| grid | 9 | 8 | 1 | 0 | 8 | 8 | 32 | 0 | 0.5401 | 30.85 |
| launch | 48 | 32 | 0 | 20 | 80 | 80 | 88 | 0 | 6.24 | 463.8 |
| roll | 48 | 48 | 0 | 0 | 96 | 96 | 288 | 0 | 5.736 | 317.2 |
| static | 6 | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 0.02288 | 431.9 |

Phase spans between first and last worker observations can overlap. Worker-seconds include simultaneous work. These elapsed observations establish no warm-pair speedup.

| Wave | Elapsed s | Gating worker | Queue and prep s | Gating job s | Collect s | Gating cases |
| --- | --- | --- | --- | --- | --- | --- |
| warm_expected | 112.5 | ForkProcess-2 | 83.78 | 28.75 | 0.003341 | warm-expected.fast.off, warm-expected.fast.level |
| variations | 393.3 | ForkProcess-1 | 368 | 25.28 | 0.003636 | cold-high.fast.off, cold-high.fast.level |
| grid | 30.89 | ForkProcess-1 | 22.84 | 8.052 | 0.001534 | warm-expected.grid.grid-7.off |
| roll | 317.2 | ForkProcess-2 | 304.8 | 12.43 | 0.002235 | warm-expected.launch.established.steady.roll.minus.high |

Server startup 0.9569 s and lock wait 5.215e-05 s. The client received geometry at 0.001704 s and its first aerodynamic value at 7.633 s. The first supported aerodynamic value arrived at 7.633 s. Final receipt was at 858.9 s. The direct benchmark observed 97.6% worker job occupancy across the request and a sampled process-tree peak of 1540.0 MiB. The ledger gives actual affinity, CPU utilization, memory pressure, worker readiness and client receipt delays. Phase-resolved peak memory was not recorded.

After the final direct wave, 5.02 s elapsed to receipt. Recorded reduction took 0.08647 s, verification 4.4 s, evidence partitioning 0.3328 s, cleanup 0.04111 s and result publication 0.1574 s. Queue and preparation include preceding jobs on the same worker, isolated in the timing ledger.

The VSM work overlaps direct tasks and its measured tail is in the timing ledger.

| Requirement | Assessment | Governing |
| --- | --- | --- |
| P1 | unresolved | — |
| W10 | unresolved | — |
| W2 | marginal | cold-expected.cruise.pack_aft.level |
| W3 | unresolved | cold-expected.fast.off |
| W4 | unresolved | cold-expected.fast.off |
| W5 | unresolved | ['warm-expected.launch.initial.off.roll.minus.low', 1.8695923191361192] |
| W7 | unresolved | — |
| W9 | unresolved | — |

Provisional mechanical roll travel from aerodynamic trims 9.924° with governing surface elevon_left and edge high. The mission ledger lists every contributing state, missing pitch prerequisite and blocked day. A full-day result requires qualified same-run W7 samples at low, expected and high mass.

| M4 input | Governing eligible case | Selection metric | Value |
| --- | --- | --- | --- |
| climb | warm-expected.launch.initial.steady | climb_margin_m_s | 0.5706 |
| cruise | warm-expected.cruise.pack_aft.level | electrical_power_w | 17.98 |

## Archived launch comparison

The historical reference uses the inboard-rib hinge, a separate polar grid and 190 symmetric profile entries for 380 native strip-force rows. The M3 reference uses the straight-hinge policy and all 380 entries. The tables compare numerical observations by speed, mode, lookup arm, roll sign and pitch band. Blank drag and axial values identify incomplete coverage. Local aerodynamic roll evidence from an incomplete level parent carries no supported powered authority.

[Launch trim and coverage comparison](historical-launch-comparison.csv) · [Signed roll comparison](historical-roll-comparison.csv) · [Archived replay](../history.md)

## Offline replay and raw retrieval

Keep every file in a request directory together. Replay uses the hash-verified frozen Python code and a project Python environment. The initial installation of project libraries can require internet access. Evidence replay starts no native solver.

```sh
python -m tools.fw_m3_publish replay docs/studies/fw-integration/m3/expanded/requests/expanded-cold
python -m tools.fw_m3_publish extract docs/studies/fw-integration/m3/expanded/requests/expanded-cold CASE_ID /tmp/m3-case
```

Use an exact case ID from the table. Extraction resolves reused rows to their source case and saves every indexed native attempt, intermediate state and digest. Original request file digests and transformed blob digests are listed in each release manifest. Native solver artifact bytes retain their original identities.
