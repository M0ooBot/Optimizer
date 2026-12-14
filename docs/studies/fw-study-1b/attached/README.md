# B19 attached demand

Method A is the existing AeroSandbox lifting line. Method B is the stock AVL 3.52 vortex lattice. Both reproduce the archived fitted roots. Both leave the controlled direct B19 onset and weight-support limit unresolved. Method A's largest tested direct lift at 8 m/s falls short of the required 9.0142 N. Method B reaches that force in the inviscid equations with unresolved section attachment. W7 remains the continuity method.

![Direct lift checks and section-margin gaps at 8 m/s](b19-direct-and-margin.png)

The left panel shows fixed-incidence probes on the common B19 model at 8 m/s. Filled circles mark individually screened A states. An intervening refusal breaks the connected branch for later points. The right panel compares section peak Cl minus demanded Cl at a common aircraft incidence of 8°. Breaks and floor ticks show failed local screens. The dashed AVL curve uses a wake-angle proxy and has diagnostic status.

## Native replay and direct load

| Method and convention | Fresh fitted speed | Original lift fit at 0° and 4° | Historical section basis and fit |
| --- | ---: | --- | --- |
| A, production W7 | 9.0540 m/s | −0.03814 to 0.11107 | Root at aircraft CL 0.72694. Fitted demand first reaches the peak at 84.37 mm. The second peak at 303.99 mm has utilization 0.971, and the 346.315 mm elevon midpoint has 0.953. |
| B, AVL streamwise | 7.7269 m/s | −0.11047 to 0.13331 | Root at CL 0.99811. The prior 0–8° direct checks reached CL 0.37482. |
| B, AVL perpendicular | 15.4605 m/s | −0.11047 to 0.13331 | Same aircraft states with the perpendicular section coefficient and corresponding Reynolds convention. Fitted root at CL 0.24931. Its speed is outside the six-speed grid. |

Native AVL used the production target of 40 spanwise strips, which produces 154 actual strips per side. The first repeat used the controlled target of 96 and 192 actual strips per side. Its two roots shifted to 7.7464 and 15.4758 m/s. The production-mesh repeat reproduced the archived lift coefficients and roots with a warm-CG moment reference. The subsequent native-mesh direct B root probes used the frozen issue origin. The lift coefficient and local strip demand are invariant to that datum change. The probes reached the weight within 0.00392 N at 18.973° for the streamwise root and 0.000061 N at 5.913° for the perpendicular root. Independent nearfield section angle remains unavailable at both. [Fresh W7 result](native-a-baseline.json) · [W7 strip fit](native-a-w7-full.json) · [Native AVL fit](native-b-baseline.json) · [Alternate AVL mesh fit](b-alternate-mesh-native-fit.json) · [Direct B root probes](historical/B/retrospective.json)

Ten direct LL16 probes through 24° on the exact original bare aircraft at 9.0540 m/s reached a maximum tested CL of 0.38631 at 14°. That is 4.7903 N, which leaves a 4.2239 N deficit to the 9.0142 N weight target. The 14° point individually passes the local checks. A peak refusal at 0° leaves the connected branch unresolved. The fitted CL of 0.72694 lies well beyond the direct loading demonstrated on this exact mesh. [Direct A root probes](historical/A/retrospective.json)

On the common 8 m/s geometry, LL16 reached aircraft CL 0.3854 and 3.731 N at 14° before declining at higher sampled angles. LL8 reached 3.805 N at 14°. LL16 passed the pointwise screen at 0° and 1°. Its fine peak test refused one positive half-wing strip at 2° and at 4°, and two at 8°, on ties. Both meshes solved the two lower-control forces within 0.003 N. The intervening gaps keep the two direct matches out of the connected branch. The 14° LL16 state itself passed the pointwise screen, with strongest section utilization 0.5873 at 82.80 mm. Farther out, a group near 340 mm had utilization 0.558. At 18° much of the wing fails the local rising-branch screen.

The common B mesh reaches CL 0.72 at 14° and the weight at 17.759°. By the fixed 18° probe zero B strips pass even the diagnostic operating-angle screen. On the capped mesh B reaches the weight at 17.763°. Its 8 m/s lower-control incidence matches change by 0.0022° and 0.0018° between meshes. Those differences quantify load repeatability. B retains the signed wind-axis strip force and streamwise FS `cl`. It reports `cl_norm` and projected Reynolds as convention diagnostics. Native FS `ai` is the Trefftz-plane wake projection. The diagnostic adds the magnitude of a half-Trefftz correction to geometric incidence. Its nearfield angle and attachment remain unverified. [A direct targets](A-demands.csv) · [B direct targets](B-demands.csv) · [A incidence attempts](A-attempts.csv) · [B incidence attempts](B-attempts.csv)

On the six-speed A primary baseline the first unresolved section peak occurs at 0° at 7.0, 9.0 and 11.5 m/s, at 2° at 8 m/s, at 6° at 10.5 m/s, and at 10° at 9.6494 m/s. Peak ties and endpoints can leave later individual states valid. The baseline has no connected high-speed anchor or supported limit-speed bracket. B's nearfield angle gap likewise leaves its speed bracket unresolved. [A speed events](A-events.csv) · [B speed events](B-events.csv) · [A bracket inventory](A-speed-brackets.json) · [B bracket inventory](B-speed-brackets.json)

## Geometry and section sensitivity

The common cases use the uncut B19 geometry, mass, atmosphere, neutral controls and warm CG at x=0.3064936194 m and z=0.0074930102 m. A uses 2,272 strips per half for LL16 and 1,136 for LL8. B uses 12 chordwise panels and target 96 for 192 actual strips per half. Frozen target 192 asks for 257 per half and fails during native setup. Stock AVL has a compiled limit of 5,000 vortices. The capped target 123 uses 206 actual strips and 4,944 vortices, which challenges B across a narrower mesh interval than frozen. Independent B solves at 8 and 11.5 m/s at 0°, 4° and 14° give identical normalized coefficients and at most 2.78×10⁻¹⁷ N maximum rescaled strip-lift error. Each result says whether it uses verified zero-Mach scaling. [Common geometry audit](../geometry/cases.json) · [Amendments](AMENDMENTS.md) · [Target-192 failures](b-secondary-target192-refusal.json) · [Direct speed-scaling check](b-stock-avl-speed-scaling.json)

The fitted strip contour blends the enclosing exported sections at the strip centre. The common peak check searches −22° to 32° in 0.25° increments and refines the positive interior peak in a ±0.25° window by 0.05°. A builds the coarse table at seven per-strip Reynolds knots and shares mirrored contour fits. The fine peak and operating tests use the actual strip Reynolds number and incidence independently on each side. B uses the local streamwise Reynolds to build its exact table. Coarse lookup failures, fine-grid ties and endpoints, weak confidence, an off-branch operating angle or an unresolved contender can stop attachment qualification. Numerical strip loads stay visible through all assessment outcomes.

The XFOIL 6.99 sensitivity uses the same smooth fitted contour for 24 sampled A/B strips at Re 81,731–170,812. The sample includes the inboard candidates, outer fitted peak and elevon midpoint. Both section models use Mach 0, Ncrit 9 and free transition. Executable inputs use integer Re and the polar's three-decimal operating angle. All 24 operating samples returned. Twenty-three XFOIL peaks were bounded and 22 also had complete sampled paths from operating incidence to the refined peak. The last reaches the 32° endpoint. In the bounded comparisons sampled XFOIL peaks exceed recorded NeuralFoil peaks by 0.0066–0.0200 Cl. Operating Cl differences on the same contour range from −0.0047 to +0.0316. The B operating angle keeps its proxy status in both models. The sample quantifies numerical source sensitivity on the exported contour. B19 measurement, as-built geometry and separation remain unresolved. [Targeted XFOIL points](targeted-xfoil.csv) · [Native XFOIL runs](targeted-xfoil-raw.tar.gz)

Study 1's C. Fox MH45 measurements supply a separate clean physical control. Both section models met the 0.05 Cl attached MAE target in all four ascending Reynolds blocks. Their bounded peak errors still included +18.7% for NeuralFoil and +14.9% for XFOIL at Re 61,400, and angular errors of 2.58° and 2.08° at Re 203,700. Contour and panel tests changed some comparisons, and XFOIL lacked some return points. These physical results apply to the measured MH45 section and conditions. [Physical section comparison](../../fw-study-1/sections/README.md) · [MH45 contour and panel sensitivity](../../fw-study-1/mh45/README.md)

## Neal et al. wall specimens

The five retrospective RPI specimens each have a nominal geometry and a Figure 2 trailing-edge sweep variant. Both use the nominal root datum, reference dimensions, 127 mm mean chord and Re 247,500. The planform can change slightly when the printed angle determines the trailing-edge station. Each model reflects the wing at an idealized wall and uses the NACA 0015 section. A used 16 and B 96 strips per half. Each returned 120 fixed numerical states across both representations from 0° to 22° by 2°. Both supplied zero qualified events across ten model geometries. All observation interval and location scores abstain. Measured first reversed flow and local numerical demand have different definitions.

Across 60 matched geometry points for each method, the largest absolute lift changes are 0.000254 for A at 14° and 0.000135 for B at 22°, both for the unswept tapered wing. Forty A points pass the pointwise screen in both geometries. B's differences remain purely numerical. The rounding test leaves the unknown as-built specimen, fence and wall effects outside its scope. [Geometry audit and source](../rpi/README.md) · [Matched geometry shifts](rpi/geometry-differences.csv) · [Event coverage](rpi/events.csv)

## Routine candidate timings

Each pass computes the same primary base at 8 m/s and 0°–6° by 1°, including both direct lower-target refinements and unresolved-state bookkeeping. A used nine native LL calls per pass. B used three native processes for nine states. All four passes returned nine states for each method with zero retries. Each timing worker used one numerical thread. Other research workers were active on the host. Warm trials retained geometry and the coarse section table and reran the loading solutions.

| Method | Cold candidate loop | Cold polar preparation | Startup and imports | Warm median and range | Sampled peak RSS |
| --- | ---: | ---: | ---: | --- | ---: |
| A, LL16 | 348.63 s | 65.75 s | 1.72 s | 216.53 s, 214.55–264.66 s | 5.34 GB |
| B, AVL | 119.25 s | 1.24 s | 1.43 s | 124.47 s, 120.24–131.45 s | 1.48 GB |

The loop includes native loading and direct section assessment. File I/O is timed separately. The research suite used up to three LL16 workers and up to four XFOIL workers, each with one mathematical thread. Per-group limits were 24 unique angles, four refinements per load target, eight event refinements and one permitted retry after failure. The largest matrix group used 16 angles. The completed B series recovered 13 individual states after one batch timed out. The frozen target-192 refusal consumed the separate one-retry allowance. Counts distinguish candidate states, native solver requests, reuse and sampled section controls. There were zero new physical specimen runs. [A timings and calls](A-timing.json) · [B timings and calls](B-timing.json) · [Attempt accounting](attempt-accounting.csv)

## Replay and artifacts

The fresh runs used WSL Python 3.12.14, AeroSandbox 4.2.10, NeuralFoil 0.3.3, NumPy 2.4.6 and SciPy 1.18.0. Each worker used one numerical thread. Build the B19 and RPI fixtures from the pinned input before running. Use the exact stock AVL build. The frozen executable hash is in the Study 1 input. Keep each replay directory separate until publication.

```sh
export PYTHONPATH=src:.
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m tools.fw_study_1b.attached.native --method A --frozen-root /tmp/frozen --out /tmp/native-a
python -m tools.fw_study_1b.attached.native --method B --frozen-root /tmp/frozen --avl /path/to/avl --out /tmp/native-b
python -m tools.fw_study_1b.attached.run --method A --fixtures /tmp/geometry --variants base --resolution primary --speeds 8 --out /tmp/study-a-base
python -m tools.fw_study_1b.attached.run --method B --fixtures /tmp/geometry --variants base --resolution primary --avl /path/to/avl --out /tmp/study-b-base
python -m tools.fw_study_1b.attached.retrospective --study history --method A --fixtures /tmp/geometry --frozen-root /tmp/frozen --native-evidence /tmp/native-a/native-baseline.json --out /tmp/history-a
python -m tools.fw_study_1b.attached.retrospective --study rpi --method A --fixtures /tmp/rpi-fixtures --out /tmp/rpi-a
python -m tools.fw_study_1b.attached.run --method A --fixtures /tmp/geometry --benchmark-repeats 4 --out /tmp/timed-a
python -m tools.fw_study_1b.attached.publish --runs /tmp/study-a-base /tmp/study-b-base --rpi /tmp/rpi-a --histories /tmp/history-a --out /tmp/attached-evidence
python -m tools.fw_study_1b.attached.figures --out /tmp/attached-evidence
python -m pytest -q tools/fw_study_1b
```

Use the complementary `retrospective` and benchmark commands with `--method B` and the exact AVL path. For the eight common variant runs pass `--speeds 8` and both meshes. The complete publication prioritizes six primary baseline speeds and nine cases at 8 m/s on both meshes. Other-speed variants are unavailable under the supported-anchor and work rules. Some early batches retain extra fixed numerical angles already underway when the shorter schedule was approved. Replay the eight LL8 variants with `--fixed-angles 0 1 2 3 4 5 6` and the B primary six-speed base with `--fixed-angles 0 1 2 3 4 5 6 8 10 14 18 22 24`. To exercise the original frozen AVL secondary refusal independently, use B, base, secondary, 8 m/s and `--avl-secondary-target 192`. Its raw outcome is retained outside the common matrix. Work-stage and tested schedule are in each `batch.json`. The common raw span records include full-span force per strip in wind-axis lift, local demand, polar status and signed section margin when available. Native AVL decks and machine-readable strips accompany the directly solved groups. Each eligible `loading-fit.csv` preserves the 0° and 4° local loading fit. Aggregate CSVs add sampled branch refusals to raw fixed and refined states. [Locked study rules](PROTOCOL.md) · [Common state data](states/) · [RPI raw states](rpi/) · [Historical direct attempts](historical/)
