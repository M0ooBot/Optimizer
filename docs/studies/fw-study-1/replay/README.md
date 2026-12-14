# B19 replay and numerical sensitivity

The original VSM scan reproduces exactly. The 8 m/s threshold is driven by where the diagnostic polar window ends. Its section coefficient reaches the value tabulated at 24° while the aircraft carries about 28% of its weight. The wider lookup still rises at the implicated section and its sampled maximum is itself at the 32° lookup boundary. The available evidence leaves physical first separation, flight stall speed and peak aircraft lift unresolved. Keep the [production W7 and launch references](../../fw3-issue-28/baseline/W7.md). The bare wing is neutral and uncut, with W9 open.

## Experiment 1

At each of the six archived speeds, the original 32/64 panels per half-wing runs started at 0° and carried circulation through the 1° increments. The three original threshold crossings controlled the stop. All 221 states converged and the saved numerical fields and crossing interpolants have zero change. The archive lacked final angle bounds. The new explicit flags show 113 states with at least one final angle above 32° and none outside the Reynolds lookup. The confidence screen failed in 143 states. The adapter counted zero clamped lookup rows on this sweep. Its counter measures queries at the Reynolds-refresh and table-construction level. [Archive comparison](exact-comparison.json) · [Exact states and strips](exact-raw.json.gz)

A separate observer preserved all shared numerical results across the 41 checked states. At 8 m/s the 32/64-half meshes made 467,392 and 1,737,600 native circulation-iteration angle queries, all inside the lookup. Their largest trial angles were 29.00° and 30.03°. The 9 m/s, 32/half track recorded 77,032 calls above the upper endpoint across 1,016,384 trial queries. At 9° geometric incidence, 1,372 trial values exceeded 32° and two final strips exceeded it. Native Picard angle queries, Reynolds table refreshes and final strip violations are different quantities. [Native iteration trace](native-angle-queries.json)

| Panels/half | Archived crossing ° | Refined bracket ° | Refined crossing ° | Lift N | Absolute span mm | Minimum endpoint confidence |
|---:|---:|---|---:|---:|---:|---:|
| 32 | 6.2067 | 6.20–6.25 | 6.2115 | 2.5813 | 82.50 | 0.846 |
| 64 | 6.3122 | 6.30–6.35 | 6.3292 | 2.5563 | 78.75 | 0.858 |

The refined path kept 0–6° in integer steps and used 0.05° steps from 6° to 7°. Both endpoint pairs passed the final α/Re domain and 0.50 confidence screen. The coarser archived 6–7° bracket failed confidence on the upper endpoint on both meshes. Both refined crossings still use the same diagnostic denominator. The archived mass is rounded to 0.9192 kg, giving 9.01427268 N. The exact frozen mass is 0.9191957732 kg, giving about 9.01423 N. At 8 m/s the archived normalization requires aircraft CL 0.931 for weight support. The refined crossings correspond to CL 0.267 and 0.264. At 8 m/s and 7°, replacing the 24° denominator with the largest sampled value in the full lookup shifts the 32/64 ratios from 1.061/1.049 to 0.917/0.907. The section lift and the station stay the same. No full-window crossing occurs within the refined 6–7° interval. [Refined states and strips](refined-raw.json.gz)

The 32-panel upper refined endpoint at 6.25° uses local α 24.14° at the three-quarter-chord control point, 14.24° as the quarter-chord force-direction angle, crossflow speed 4.26 m/s and effective chord 0.1606 m. The geometric chord is 0.3306 m and the section Re is 44,625. The local coefficient is 0.91628 from the native polar and 0.91629 from twice the circulation divided by crossflow speed and effective chord. The final-Re lookup at the same local α gives 0.91628. At the quarter chord that lookup gives about 0.760. Using freestream speed and geometric chord to normalize that same circulation-derived local force gives about 0.126. That coefficient uses a different basis from the polar. The 24° and 32° maximum samples are 0.91364 and 1.05700 at the same station and Re. These checks explain the ratio above unity with the truncated window. The 64-panel case has its lowest-confidence strip at 56.25 mm at 6° and its maximum utilization at 78.75 mm. At the refined endpoints the minimum confidence and maximum utilization coincide in absolute span on both meshes. Left and right may exchange the winning strip under floating-point symmetry.

Across the exact replays, wind-axis lift and drag close to the integrated forces within 4.0 × 10⁻¹⁴ N and 5.8 × 10⁻¹⁵ N. The largest mirror difference of vertical strip force is 6.5 × 10⁻¹² N. Section Re reconstructs exactly from the saved crossflow speed, effective chord and viscosity. The largest normalized circulation residual is 1.61 × 10⁻⁵. These are numerical checks with no physical stall observation.

![B19 lift curves with final polar support marked](b19-lift-vs-incidence.png)

![B19 spanwise utilization and model confidence](b19-span-utilization-confidence.png)

## Experiment 3

All 208 neutral states converged at 8 and 10.5 m/s. With solver physics fixed, the 32/half, 1° upward path was compared with 16 and 64 panels/half and with separate 32/half angle-step, downward continuation and fresh-zero initialization changes. The downward track started with zero circulation at 14°. The 0.5° step used the same range and direction. Common states in the table passed both runs' final α/Re and confidence screens. Each comparison attempted 15 shared angles at each speed. [Pair-level numerical comparisons and failed screens](numerics-summary.json) · [Full neutral strips](numerics-neutral-raw.json.gz)

| Change | Common screen passes at 8/10.5 m/s | Max ΔCL on common states | Max Δ local utilization | Max Δ limit station |
|---|---|---:|---:|---:|
| 32→16 panels/half | 7 / 6 | 0.00908 | 0.136 | 7.50 mm |
| 32→64 panels/half | 7 / 6 | 0.00690 | 0.0391 | 3.75 mm |
| 1°→0.5° upward | 7 / 6 | 1.8 × 10⁻⁹ | 8.8 × 10⁻⁹ | 0 mm |
| Upward→downward | 7 / 6 | 0.00915 | 0.142 | 15.0 mm |
| Carry→fresh zero | 7 / 6 | 0.00915 | 0.142 | 15.0 mm |

Across all converged pairs, including unsupported states, the largest changes from mesh density are 0.0262 CL and 67.5 mm at the maximum-utilization position. The largest differences from direction or fresh-zero initialization are about 0.0238 CL and 30 mm. Halving the upward step stays within 3.4 × 10⁻⁷ CL even across the unsupported pairs. The sampled lift maxima at 14° are 5.39–5.51 N at 8 m/s and 9.26–9.49 N at 10.5 m/s. Each is an unsupported endpoint with no sampled bracket for the maximum. The path differences reveal numerical initialization sensitivity. A physical hysteresis comparison would require observed direction-specific forces and a controlled time history.

At 4° and 6°, each ±1° symmetric control and its zero-command comparator start from the same neutral circulation at that angle. All 16 triads converged. Ten passed the full final polar screen, including both meshes at 4° across the four speeds and both meshes at 6° and 8 m/s. Positive trailing-edge-down command raises lift and decreases nose-up pitch moment on supported states. At 4° and 8 m/s, the 32/64 estimates are −0.00392/−0.00385 N·m per degree, and at 16 m/s they are −0.01426/−0.01344 N·m per degree. Symmetric roll is at roundoff. This fixed-incidence finite difference is diagnostic. See the [signed controls study](../controls/) for differential roll and trim eligibility. [Control attempts and native moment closure](numerics-control-raw.json.gz)

![Symmetric bare-wing pitch finite difference versus speed](b19-symmetric-pitch-vs-speed.png)

## Reproduce

Run from the checkout root with the pinned [adapter requirements](../../../../tools/aero29/adapters/requirements.txt) and the verified B19 archive. Set `$py` to the interpreter in that environment and `$bundle` to the B19 revision directory under the archive's extracted `inputs/designs/flying-wing-1/geometry/b19`. Use a fresh directory for new output.

```powershell
$env:PYTHONPATH = 'src;tools/aero29/adapters'
& $py -m tools.aero29.verify_evidence
& $py -m tools.fw_study_1.replay.run exact --bundle $bundle --output $out
& $py -m tools.fw_study_1.replay.run refined --bundle $bundle --output $out
& $py -m tools.fw_study_1.replay.run timing --bundle $bundle --output $out
& $py -m tools.fw_study_1.replay.trials --bundle $bundle --baseline "$out/exact-raw.json.gz" --output $out
& $py -m tools.fw_study_1.replay.numerics --bundle $bundle --output $out
& $py -m tools.fw_study_1.replay.plot $out
& $py -m unittest tools.fw_study_1.replay.test_replay -v
```

Python 3.13.14, VSM 2.3.0 at `a2a91cb02c05cef4c0201dfe2a666eba8e941f0f`, AeroSandbox 4.2.10, NeuralFoil 0.3.3, NumPy 2.2.6, SciPy 1.18.1 and Numba 0.68.1 ran on Windows with one worker and one math thread. The 221-state replay took 57.3 s including preparation and diagnostics, with another 2.36 s for imports and 312 MiB process high-water RSS. The matched nine-state timing was 6.52 s from a fresh process with the installed caches intact and 1.86 s in the same warm process, including new geometry and polar setup each time. The process high-water RSS values were 302 and 355 MiB. Timings exclude final compressed output writes in the exact/refined replay. The experiment 3 JSON records the neutral and control run timing together. [Timing sample](timing.json) · [Geometry variants and eligibility](../geometry/)
