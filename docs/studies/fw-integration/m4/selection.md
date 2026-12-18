# M4 experimental selection

2026-12-15. Advance **selective roll and local powered prediction together** to a fresh experimental comparison against all switches disabled. Production adoption stays pending. Single-switch timings establish the basis for choosing the experiment. The combined timing, interactions and gate outcomes require their own paired evidence. [Isolated results](results/results.md) · [Release evidence](release/release.json)

## Correctness and coverage

The four samples per arm covered the 147-row B19 roster, including 16 declared dispatch gaps and seven held-outs. Against both current direct and frozen M3, all isolated arms had zero applicability or gated decision differences, zero gated coverage differences, zero rows outside numerical tolerances and zero held-outs with differences. The roll arm had 36 planned replacements and 36 rows with added or missing values in each comparison. The powered arm had one Flow5 review item in each pairing with current direct. The M3 comparison establishes cross-revision correctness on this roster. Timing uses the current disabled control.

The launch strip count remained 11,666/12,160, with cruise, fast and grid strips fully supported. VSM remained an operating-support gap with four of nine states supported. W2 stayed marginal at `cold-expected.cruise.pack_aft.level`. W6 and W12 each failed all 24 cruise assessments, with `warm-high.cruise.pack_aft.off` governing both. The nominal and worst W6 yaw margins were −0.01767 and −0.02325/rad. The corresponding W12 Dutch-roll damping margins were −0.06188 and −0.10046. W3 and W4 remained unresolved at `cold-expected.fast.off`. W5, W7, P1, W9 and W10 remain open. W9 still requires the final CAD installation and 15 mm disc clearance after cutting. These results use the original section table and uncut installation.

### Selective roll

Each sample estimated all 48 settings and directly checked six of 24 at each speed, using 24 AVL states instead of 96. The other 36 settings remain visible as estimate-only. Across all 48 estimates, the maximum absolute errors relative to the direct roll probes were 0.00650° in required roll, 0.00833° in incidence at the balanced command and 0.00000° in pitch at reported precision. All 48 and all 12 selected for direct checks were within the 0.25° bands. Maximum travel-margin error was 0.00650°.

| Speed | Direct reference governor (one of each tied pair), also measured by selective roll | Estimated governor (one of each tied pair) |
| --- | --- | --- |
| 8 m/s | `warm-expected.launch.initial.off.roll.minus.low`, 2.63962° | Same case, 2.63981° |
| 10 m/s | `warm-expected.launch.established.off.roll.minus.nominal`, 2.78787° | `warm-expected.launch.established.off.roll.minus.low`, 2.78466° |

At 8 m/s, both roll signs of the initial power-off low-pitch case tied for first and were measured in every sample. At 10 m/s, both nominal-pitch signs tied for first directly at 2.78787° and ranked 5–6 in estimates at 2.78824°. Both low-pitch signs tied for first in estimates at 2.78466° and ranked 7–8 directly at 2.79021°. The direct checks recovered both nominal-pitch governors. Keep the per-speed checks and open W5 disposition in the combined gate. A missed direct governor or a changed decision under tighter common travel requires review under the reduction protocol.

The recurring CFD report lists 36 raw band issues, 36 changed decisions and a W5 summary change against both references. Its raw comparisons include unmatched added top-level alpha and the change to estimate-only evidence. The gate audit records the 36 planned replacements separately and finds zero numerical violations, gated decision or coverage disagreements, and zero held-out differences. The raw coverage still drops from 48 direct settings to 12. [Recurring CFD comparison](cfd/single/recurring.md)

### Local powered prediction and Flow5 review

Across cruise, fast and launch, direct AVL states fell from 169 to 74 including power-off cases. Powered-only cases fell from 139 to 44 AVL states. Powered level had 27 first-pass and three support-gap cases, full thrust had two first-pass, one corrected and one support-gap case, and steady climb had four corrected cases. The original support gaps and decisions remain visible.

All four powered/current-direct pairs repeated the same Flow5 residual changes and review outcomes. Flow5 selected `warm-expected.launch.initial.steady` for climb from that case and `warm-expected.launch.established.steady`. It selected `warm-expected.cruise.pack_aft.level` for cruise from that case and `warm-expected.cruise.pack_forward.level`. Both arms retained all four eligible IDs and both selected IDs.

| Selected check | Disabled → powered axial residual with Flow5, N | Powered minus disabled, N | Disabled → powered pitch difference, N·m |
| --- | --- | ---: | --- |
| Climb | −0.005327 → −0.004974 | +0.000353 | −0.102042 → −0.102039 |
| Cruise | −0.001109 → +0.005892 | +0.007001 | −0.196732 → −0.196692 |

Neither selected case crossed the 0.015 N axial threshold in either arm. Both pitch flags stayed set. The 0.002 N·m pitch threshold applies to the absolute hypothetical residual, computed as Flow5 pressure pitch plus thrust moment. From disabled to powered, that residual changed from −0.102029 to −0.102029 N·m for climb and from −0.196697 to −0.196716 N·m for cruise at the displayed precision. The table reports the Flow5 pressure pitch difference relative to AVL. Disposition for the four reviews is acceptable for the paired experiment, with both diagnostic pitch discrepancies carried forward. The combined comparison must confirm selection coverage and retain the diagnostic outcomes.

## Timing and arm selection

All 20 samples are included. Warm receipt changes in the headline are ratios of each arm's three-sample median to the disabled median. The native environment used CPUs 0–7 and five workers.

| Arm | Cold receipt, s | Warm median [range], s | Warm change |
| --- | ---: | --- | ---: |
| Disabled | 2056.47 | 1952.47 [1935.02, 1957.41] | — |
| Variations | 1962.23 | 1966.97 [1939.53, 1967.95] | +0.74% |
| Roll | 1472.95 | 1495.00 [1478.99, 1503.12] | −23.43% |
| Grid | 2181.68 | 2213.97 [2207.53, 2217.63] | +13.39% |
| Powered | 1310.90 | 1338.67 [1335.34, 1340.90] | −31.44% |

Roll shortened its warm wave from 650–660 s to 198–199 s. Powered shortened the preceding work enough that roll was its longest warm stage at 655–658 s. Every arm still missed the 90 s preliminary CG/stability and 300 s routine targets.

Leave grid disabled. It estimated nine stations, kept every station in direct or reused coverage and saved zero AVL states. Its serial grid gate grouped all nine cases in one worker and took 330–341 s, versus 77–79 s for the disabled grid wave. The serial gate delayed roll and reduced mean occupied workers from about 4.34–4.36 to 3.84–3.87. The grid proposal and guard stayed inconclusive and unavailable. Leave variations disabled. The 75 variation rows produced 39 estimates and 36 unsupported outcomes. One estimate seeded a direct solve that used four AVL states in both arms. There was no direct reuse, and AVL state counts were unchanged in all five variation contexts. Its warm timing was within normal variation and offered no measured benefit.

### Sensitivity to concurrent Windows load

Concurrent Windows load was reported for roughly an hour ending by 23:17 EST on December 14. Approximate request intervals use each raw `client.json` modification time as the end and subtract the receipt duration for the start. The window potentially overlapped warm-1 grid (22:04:33–22:41:21), warm-1 powered (22:41:23–23:03:44) and the early part of warm-2 variations (23:03:45–23:36:32). WSL pressure samples can miss competition on the Windows host.

Each percentage below uses the disabled control from the same warm round. The remaining-pairs column uses the median of the remaining paired percentages. Roll had no identified overlap.

| Arm | Potentially affected pair | Median of remaining pairs | Round 3 alone |
| --- | --- | --- | ---: |
| Grid | Round 1, +14.08% | Rounds 2 and 3, +13.34% | +13.11% |
| Powered | Round 1, −30.70% | Rounds 2 and 3, −31.61% | −31.78% |
| Variations | Round 2, +0.74% | Rounds 1 and 3, +0.39% | +0.54% |
| Roll | — | All three rounds, −23.43% | −23.21% |

The sensitivity leaves the experimental selection unchanged.
