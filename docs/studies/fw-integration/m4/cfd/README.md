# M4 OpenFOAM development review

14 December 2026. Candidate B19, frozen M3 direct reference; no parent substitution. The entry selections are the bare historical point and the two M3 cruise cases selected by the [frozen protocol](PROTOCOL.md). This review used one stock AVL attempt and zero OpenFOAM and lifting-line invocations. It leaves the separate FW-4 acceptance review, W9 and powered and dynamic validation open.

## Bare neutral B19

At 4°, 9.6494354162 m/s and 1.1828451563 kg/m³, the historical comparator correctly flags Replay LL16 and stays quiet for the archived AVL. The self comparison gives zero difference. The symmetric redistribution shifts 0.030 N out of ±50 mm without changing total or ±150 mm lift. Its inner share drops 1.60 points and the difference is visible in the span bands. The historical warning stays quiet. Dropping a strip leaves the comparison unchecked. Fins and a speed mismatch are refused.

| Series | Total strips (N) | Lift in ±50 mm (N / %) | Lift in ±150 mm (N / %) | Strip sum minus solver total (N) |
| --- | ---: | ---: | ---: | ---: |
| Replay LL16 | 1.5643784 | 0.090246 / 5.77 | 0.373237 / 23.86 | +1.1e−13 |
| Replay AVL | 1.8775928 | 0.342336 / 18.23 | 0.991413 / 52.80 | −4.34e−5 |
| OpenFOAM 438,042 | 2.1351467 | 0.350332 / 16.41 | 1.057800 / 49.54 | −4.7e−8 |
| OpenFOAM 719,232 | 2.3354564 | 0.394056 / 16.87 | 1.160771 / 49.70 | −8.4e−8 |
| Current AVL | 1.8775952 | 0.342336 / 18.23 | 0.991412 / 52.80 | −4.10e−5 |

The OpenFOAM rows above use the original rounded overlay forces. Use the native bin boundaries at ±475 mm for plotting and integration. The saved wall-field integration closes within 2e−12 N on both grids. The exact AVL projected span ends at ±473.708 mm. Uniform force density within each native CFD end bin puts 0.000949 N coarse and 0.001046 N fine outside that overlap. This residual is coverage geometry under the stated assumption. It does not change the native integrated totals. The two CFD grids differ by +9.38% in lift and +0.16 percentage point in ±150 mm share, fine relative to coarse.

The M4 adapter on CPU 16 under WSL reproduced the M2 native strip forces and both shares exactly. The same executable SHA-256 is recorded by M2 and M4. It produced 308 strips at 12 chordwise panels, origin reference, 12.15 native seconds. An initial preparation passed the revision subdirectory in place of the aircraft directory; it stopped while reading intent, before dispatch. The completed call used the aircraft directory. Offline replay recovered the M4 reference exactly; for M2 it checked matching case, lattice, forces and state because the current reparser's moment representation differs from the frozen M2 serialization.

Current AVL lift is 0.258 N below the coarse and 0.458 N below the fine CFD. Its central shares are 3.26 and 3.10 points higher; its inner shares are 1.82 and 1.36 points higher. Its central force is lower despite the higher share. These differences and the grid spread remain separate from the warning control. The metadata and local OpenFOAM mesh point hashes match for both grids. Two grids, fully turbulent SA, no prism layers and no independent final-wall section overlay leave quantitative grid convergence and model accuracy open. Archived last-80 lift ranges were 0.00033 / 0.00101 N and face median y+ 49.59 / 27.69. The archived setup omitted thrust and cutouts.

![Native lift density and cumulative force](span-loads.png)

[Span metrics and source hashes](span-results.json) · [M4 native evidence](avl-bare4.tar.gz) · [Frozen Issue 28 setup and histories](https://github.com/M0ooBot/Optimizer/tree/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw3-issue-28/cfd)

## Cruise stability

All 24 direct cruise states fail both W6 and W12. The two selected states use their own matched saved inertia, CG, mass and trim. For W6 both rolling slopes have the required negative sign and each yaw slope misses 0.040/rad. There are no matched full-span finned CFD sideslip points, no central-difference check, no perturbation-size or grid sensitivity and no CFD-derived replacement slopes.

| M3 condition | α / symmetric command (°) | Cnβ / Clβ (per rad) | W6 yaw margin (per rad) | Dutch damping / margin to 0.080 | Spiral root (1/s) / doubling (s) | Roll root (1/s) / constant (s) |
| --- | --- | --- | ---: | --- | --- | --- |
| Warm high, aft, OFF | 6.97432 / +4.96207 | +.022334 / −.177355 | −.017666 | .018119 / −.061881 | +.011163 / 62.09 | −11.96125 / .08360 |
| Cold low, forward, level | 4.48297 / +5.93525 | +.0256 / −.1479 | −.0144 | .070765 / −.009235 | +.016464 / 42.10 | −18.22521 / .05487 |

The independent calculation uses dimensional lateral velocity, stability axes, qS forces, qSb moments, and pb/2V and rb/2V for rate coefficients. It transforms the full physical inertia and solves the angular equations with a reaction that suppresses pitch acceleration at symmetric trim. Both symmetric Ixz entries are retained; Ixy and Iyz are at roundoff, and the zero-pitch-torque diagnostic gives the same roots at reported precision. The saved Dutch pairs are −.065061 ± 3.590074i/s and −.270824 ± 3.817518i/s. Every root matches within 1e−12/s. No independent propulsion dynamics, rate derivatives or validation of the inertia are implied by numerical parity.

The 25% one-at-a-time coefficient band reproduces the declared direct-reference sensitivity scale and also exercises the unvaried derivative. Inertia sensitivities use the observed extrema across the 24 M3 workbook tensors as diagnostic substitutions into one case at a time. Warm damping moves most with Clp (.02046 below zero to .04115), Ixx (.01812 to .06253) and Clβ (−.00028 to .04022). For cold low forward level, Clp, CYβ or Clβ can each push damping above .080 at one edge of the band. Changing Ixx over the observed range lowers it to .04712. These substitutions leave the actual trim, aerodynamic rate derivatives and geometry unchanged. Even a measured change in the steady derivatives would leave the rate derivatives and damping physically unresolved. [Independent calculations and full sensitivity data](dynamics-results.json)

## Cruise pitch, controls, launch and FX

The archived finned neutral 12 m/s sweep compares nominally the same common-CG states over 3.39444°, 5.89444° and 8.39444°. Fine CFD versus AVL at 5.89444° was CL .333968 versus .301891 and pitch +.03075 versus +.18145 N·m. Coarse CFD gave CL .302850 and pitch +.06915 N·m. The AVL equivalent +4.06° command offset is a local sensitivity. [Neutral setup and sweep](https://github.com/M0ooBot/Optimizer/blob/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw3-issue-28/cfd/README.md#full-neutral-pitch-and-next-model)

| Warm expected state | α / symmetric command (°) | AVL lift / weight | Aero pitch (N·m) | Installed thrust pitch (N·m) | Total modeled pitch (N·m) | Compatible CFD |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| Forward 12 m/s OFF | 5.89444 / +4.86756 | 1.00000 | 0 | 0 | 0 | Missing actual deflection |
| Forward 12 m/s level | 5.89828 / +4.74482 | .99403 | +.004502 | −.004453 | +.000049 | Missing actual deflection and propulsion effects |
| 8 m/s OFF | 13.14349 / −1.74654 | 1.00000 | 0 | 0 | 0 | Missing angle/speed and control match |
| 10 m/s OFF | 8.39814 / +2.68858 | .99999 | 0 | 0 | 0 | Missing angle/speed and control match |

The powered lift differs from weight because the transformed thrust and aerodynamic drag also contribute to the normal balance. Thrust moment is included once. Slipstream, torque, drag moments, stall and release lack evidence. Signed roll and symmetric pitch-response CFD at the actual controls are absent. No compatible parent pair is available; changes in the C4 and C5 series serve only their own geometry comparisons. The separate CFD checkout at ac096957368c1ebcfb6f4d2325e74c6019cc1897 has RC v1 baseline, refined, tail and winglet results. The local Issue 28 WSL inventory contains the bare, neutral finned, C4/C5 and FX families. Neither inspected inventory adds a matched B19 sideslip, deflected cruise, signed roll or launch result.

At Re 100k and 4°, the FX 63-137 true-scale finer SA result gives lift 8.3–9.0% above the tunnel branches, CD +.00012/+ .00144, and a nose-down CM error of .03009/.02205. At fixed angle the drag result is substantially closer than absolute pitch; tunnel support and walls were omitted and pointwise experimental uncertainty is absent. The pitch error has similar magnitude to the neutral B19 CFD-vs-AVL difference in coefficient units. These results leave absolute pitch, total drag transfer, transition and stall unresolved. [Measured FX comparison](https://github.com/M0ooBot/Optimizer/blob/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw3-issue-28/cfd/README.md#measured-4-result)

## Coverage and next checks

| Question | Entry coverage | Owner / next check |
| --- | --- | --- |
| Bare neutral 4° | One covered physical point on two grids; compared | Optimizer development / rerun offline checks and match current path if the adapter or extraction changes |
| Neutral 12 m/s pitch | Three archived finned angles on two grids; reviewed separately | CFD workbench / retain neutral sensitivity and inspect final mesh sections |
| W6 decision cases | Two missing matched steady CFD cases | CFD workbench / prioritize warm high aft OFF, full-span, three signed flows; then second perturbation and grid |
| W12 decision cases | Two checked offline; zero independent dynamic matches | Optimizer development / retain both failures, use independently supported dynamic derivatives and inertia when available |
| Actual cruise pitch | Two uncoupled conditions missing CFD geometry at trim | CFD workbench / one power-off deflected snapshot before any retrim; separately inspect level power with thrust moment applied once |
| Controls and launch | Two launch references and symmetric and signed control responses uncovered | CFD workbench / seek same conditions if an actual disagreement can affect the design |
| Independent FX comparator | One measured 4° point reviewed on two numerical grids | CFD workbench / check matched lift, wall and transition sensitivity before trusting absolute pitch or drag |

The smallest W6 proposal is one actual deflected finned geometry at the warm-high aft OFF fixed trim, with β 0°, −2°, +2°. Old 12 m/s coarse meshing took 108 s and a 500-iteration analogous solve took 232 s on eight ranks. The direct time budget from those logs is about 13.4 minutes; allow 15–25 minutes plus CAD export/mesh parity, and review bias and margin before adding ±1° and an alternate grid. The old fine endpoint solves took 272–289 s apiece. One coarse deflected pitch snapshot has a 5.7 min mesh-plus-solve baseline, with 8–15 min planning allowance excluding export; if consequential, add two systematically refined grids and repeat the FX support check. A later cold-low powered directional check can compare aerodynamic contribution alone; powered moments and slipstream remain separate. [Proposed exact input states](proposed-states.json) · [Preparation recipe](PREPARATION.md)

## Offline replay

The native archive SHA-256 is c225d20dfc9666de42aa639d5b0294cd74d363d18236482410e589da896d7b14. The pinned M2 archive hash and retrieval procedure are recorded in the [M2 AVL report](../../m2/avl.md). The replay verifies all native inputs and archived data against [per-file SHA-256 pins](replay-inputs.json) and reconstructs AVL force from FSB, strip area from STRP and boundaries from CPOML. Git must have the Issue 28 source revision a78b47fbd62a3b83396267892227eb41eb526409 available locally. Use the repository Python environment. In WSL over a Windows Git worktree, set FW_CFD_GIT=git.exe so the archived blobs resolve correctly. A normal Linux checkout uses git. The commands below make zero solver calls.

```sh
study=docs/studies/fw-integration/m4/cfd
avl=$(mktemp -d)
m2=$(mktemp -d)
tar -xzf docs/studies/fw-integration/m2/avl-evidence.tar.gz -C "$m2"
tar -xzf "$study/avl-bare4.tar.gz" -C "$avl"
PYTHONPATH=src:. python -m tools.fw_m4_cfd_replay /tmp/span-results.json --avl "$avl" --m2 "$m2/stock/archive-bare4"
PYTHONPATH=src:. python -m tools.fw_m4_cfd_dynamics /tmp/dynamics-results.json
PYTHONPATH=src:. python -m tools.fw_m4_cfd_proposal /tmp/proposed-states.json
PYTHONPATH=src:. MPLBACKEND=Agg python -m tools.fw_m4_cfd_plot "$avl" /tmp/span-loads.png
PYTHONPATH=src:. python -m pytest -q tests/test_fw_m4_cfd_replay.py
```
