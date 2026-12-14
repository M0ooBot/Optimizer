# B19 sparse characterization, coupled trim and CG

Use the sparse response as an attached-flight starting point with a direct check. Retain the production evaluator, the original W7 comparison and its 1.2 × launch-speed basis. Full-geometry AVL and installed propulsion here use the frozen uncut B19. The tested numerical response does not qualify low-speed controllability, combined control authority or complete verification. The frozen workbook locates the motor at (394.7, 0, 16) mm and its mass centre at (391.9, 0, 16) mm. The thrust application and propeller centre share (427, 0, 16) mm in the same aft/right/up datum. Final CAD must verify the installation and 15 mm disc clearance. W9 remains open. [Frozen protocol](PROTOCOL.md) · [Input and solver identities](sparse-surface.json)

## Characterization

The six initial AVL states gave a finite sparse model. Every held-out case missed at least one predeclared coefficient tolerance, most often streamwise body force or induced drag. One of the two opposite or mixed differential-control probes exceeded the yaw-coefficient tolerance, and both exceeded the side-force tolerance. This blocks substituting the sparse response for direct lateral evidence.

| Warm or cold | Speed (m/s) | Alpha / pitch / differential (°) | Direct matched-lift Cd | Sparse Cd error | First-model comparison |
|---|---:|---:|---:|---:|---|
| Warm | 11.5 | 3 / −3 / 0 | 0.0179601 | +0.0002703 | 1.51% drag error |
| Cold | 12 | 8 / +4 / 0 | 0.0307999 | +0.0002653 | 0.86% drag error |
| Warm | 15 | 4 / +6 / 0 | 0.0181347 | −0.0000104 | 0.06% drag error |
| Cold | 14 | 5 / 0 / −4 | — | — | Differential command outside the symmetric drag model |
| Warm | 16 | 7 / −2 / +3 | — | — | Differential command outside the symmetric drag model |

All nine training samples covered each of the two days at each endpoint speed in the streamwise convention. The held-out comparisons use the same direct AVL and matched-section-lift NeuralFoil method as training. The direct check initializes its own stock AVL process, uses no predicted strip loads and evaluates each requested atmosphere and speed explicitly. The perpendicular convention refused 42 strips at the archived powered 12 m/s condition. The archived finned CFD and AVL pitching moment coefficients also separate materially at the same forward-CG neutral 8.39444° endpoint, approximately −0.01251 versus +0.01592. The artificial 0.10 N thrust cap refused powered feasibility, and the injected failed correction left the affected cruise case unresolved while independent power-off evidence remained available. [Held-out forces, derivatives and drag](characterization.json) · [Native inputs and outputs](characterization-native.tar.gz)

## Coupled trim

All ten original non-climb pairs met the force, moment, angle and control comparison tolerances. At warm 16 m/s and low mass the aft powered condition needed +7.896° symmetric elevon. The equilibrium is a local force balance. W3 still applies its original requirement and uncertainty band.

The 12 m/s warm forward installed cruise has a direct check at 5.89455° incidence and +4.77233° symmetric elevon, with 0.51807 N matched-lift drag. The independent sparse-guided check is 5.89825°, +4.74351° and 0.51765 N. Their largest difference among angle and command is 0.02881°. The corresponding directly recomputed axial, normal and pitching residuals meet the frozen tolerances. The [installed context](cruise-level-installation.json) and [190 starboard strip rows](cruise-level-strips.csv) cover both fins and deflected controls by symmetry and preserve the exact geometry and power bindings for profile reruns.

A nominal warm expected cruise case required two direct calls from a generic seed and one direct check from the sparse seed. Stock AVL 3.52 ran on WSL2 CPU 8, one math thread, with other study activity on the host.

| Route | Cold solve (s) | Warm median (s) | Warm range (s) | Scope |
|---|---:|---:|---:|---|
| Direct with bounded corrections | 43.27 | 30.75 | 29.79–31.06 | One installed powered cruise case |
| Sparse and direct guard | 29.45 | 15.63 | 14.94–15.88 | Same cruise case after shared preparation |

Input and solver checks preceded both routes. Building the reusable surface cost 185.05 s. Adding that work to the cold guarded case yields about 214.50 s, before charging further request work. Withheld research cases raised full characterization to 281.29 s. The warm improvement measures the marginal repeated solve for this case, with ordinary OS caching and a live AVL lattice. These measurements do not establish a whole-development speedup or a 60 s first useful result after cold preparation. Full verification stayed outside the comparison.

At full throttle, the launch and cruise points returned sparse-guided states with independently recomputed residuals inside tolerance. The independent root from a generic 12° path seed hit its five-check cap at 24°, before the 40.05° launch and 36.62° cruise solutions. The guarded residual evidence supports the local numerical equilibria. The initial independent comparisons remain recorded as unresolved. A separate seed-only check initialized the direct root from projected available thrust, a 0.5 N starting drag estimate and weight. The original 3° step cap, five-call limit and admissible model domain were retained. Both solved in two direct checks at 40.1137° and 36.6391°. Their path angles differ from the guarded candidates by 0.0685° and 0.0154°. Each paired force, moment and control value meets its original comparison tolerance. Launch uses the frozen 9.05403 m/s W7 estimate and its 10.86483 m/s launch calculation point. The same baseline leaves physical release and climb qualification open. [Full numerical case evidence](trim-results.json) · [Post hoc protocol and direct checks](CLIMB-SEED.md) · [Post hoc results](climb-seed-results.json)

## Feasible CG search

The nine-point original warm expected cruise grid spans 306.4936–309.9450 mm aft of the root reference. Its 18 W2 and W3 status labels matched the new fixed-reference estimates, with zero changed governing cases. The original grid has nine unresolved outcomes under its model bands. The largest static-margin error across the grid was 0.001570 MAC and the largest elevon error was 0.01106°. W2 governs throughout after expressing its margin in units of its own model band. The fixed-reference estimate places the top diagnostic nominal rank at the forward endpoint. The recorded robust, nominal and favorable margins retain their signs at both ends. No crossing appeared in the supported point predictions and the continuous common installed interval stays unresolved.

Direct checks at the reported forward point, the nearby +0.05 mm point and the original interior use direct AVL lift and pitch constraints and newly computed stability derivatives. A separate set uses the low, expected and high mass tracks at their forward, intermediate and aft points. A transverse and vertical stress varies from +5/−5 mm to −5/+5 mm over each track's actual installed XYZ. Those nine powered checks rebalance thrust at each CG and compare the signed reserve as the experimental drag shifts by ±0.005 Cd. The W2 and W3 calculations preserve the original uncertainty bands, with separate added interpolation allowances of 0.002 MAC and 0.10°. The stress equations cover longitudinal trim and held-trim slopes. Lateral and directional equilibrium, full W3 mode coverage and W7 validation remain separate requirements. [Per-station values and work counts](cg-results.json) · [Native rebased runs](cg-native.tar.gz)

The native moment-transfer residual at the artificially displaced XYZ was below 2 × 10⁻¹⁵ N m. The direct solver uses the new XYZ reference in its own report. Transferring moments leaves lift and forces unchanged at that fixed state. Retrim solves a different operating state and evaluates the local derivatives there. The nine original grid estimates avoided all nine native point solves within that prediction-only calculation. New direct boundary/track/stress work is additional. All 12 scheduled B19 stations and nine powered guard checks completed, with no budget truncation or additional CG split. The CG run took 494.65 s on the shared host and made 24 native calls, including two fixed-state moment checks. The 16 characterization, 60 trim and 24 CG actions totaled 100 stock AVL actions and 91 profile evaluations, within the frozen limits. The tighter synthetic bound and post hoc climb rechecks are reported separately. This experiment certifies no continuous B19 interval and excludes no unsampled B19 region. [Full-XYZ native checks](climb-seed-results.json) · [Original screen archive](../../fw3-issue-28/baseline/b19-frozen.tar.gz)

| Analytic challenge | Independent sample points | Feasible samples | Certified regions / actual regions | False inclusions or exclusions |
|---|---:|---:|---:|---:|
| Narrow, primary bound | 17 | 2 | 0 / 1 | 0 |
| Disconnected, primary bound | 21 | 4 | 0 / 2 | 0 |
| Missing support, primary bound | 23 | 9 | 2 / 2 | 0 |
| Narrow, tighter known bound | 13 | 2 | 1 / 1 | 0 |
| Disconnected, tighter known bound | 21 | 9 | 2 / 2 | 0 |
| Missing support, tighter known bound | 17 | 10 | 2 / 2 | 0 |

The first conservative adaptive rule found feasible points inside the narrow and disconnected cases and left their intervals unresolved. The second rule uses a tighter mathematical enclosure from the known endpoint slopes and certifies pieces of every synthetic feasible region under the same split cap. Its certified edge errors are inward and range from 0 to 0.00775 of the normalized domain. It carries the open support gap through both surrounding regions. The analytic slope bound is known for these challenges. A corresponding conservative physical bound for B19 remains unavailable. [Primary challenge ledger](interval-challenges.json) · [Tighter-bound protocol and results](INTERVAL-FOLLOWUP.md) · [Tighter-bound raw results](interval-tighter-bound.json)

## Native CDCL warnings and drag accounting

The original decks each contain 384 explicit zero CDCL cards. In the pinned AVL source, CDCL initializes its drag and drag derivative to zero, then emits the ordering warning and returns when the three lift breakpoints are not strictly increasing. The grouped logs show 11,020 warnings in sparse preparation, 5,700 in the held-out checks, 44,460 in the independent trim session, 23,940 in the sparse-guard session, and 36,480 in CG. The two post hoc sessions add 9,120 warnings, including the interrupted first driver. The 106 successful primary and post hoc full-precision totals all report exactly zero native viscous Cd. The main route ran 220 native Newton report rows with one normalwash factorization in each of its five native sessions.

Axial balance uses the independent matched-lift profile term plus one AVL Trefftz induced term. Neither the native CDCL value nor the native near-field CD enters the axial drag sum. Moment transfers use the AVL body-axis forces, and direct held-control stability checks use AVL's inviscid derivatives. This verifies consistent numerical closure for the declared model. Viscous force or moment derivatives, propeller wash and physical axial drag remain unverified. [Native calls, Newton rows, and CDCL counts](avl-accounting.json)

## Reproduce

Use the pinned original AVL executable and verified archive. Recorded Python is 3.12 with AeroSandbox 4.2.10 and NeuralFoil 0.3.3. NumPy, SciPy and the other package versions are in the sparse-surface metadata. Linux commands below assume a shared checkout and a new output path. Keep the native output directories to inspect solver commands, reports, strip files and refusals.

```bash
export PYTHONPATH=src:.
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m tools.fw_study_2.trim.characterize --out /tmp/trim-study
python -m tools.fw_study_2.trim.run_trim \
  --frozen /tmp/trim-study/frozen --surface /tmp/trim-study/sparse-surface.json \
  --characterization /tmp/trim-study/characterization.json --out /tmp/trim-study/trim
python -m tools.fw_study_2.trim.run_cg \
  --frozen /tmp/trim-study/frozen --surface /tmp/trim-study/sparse-surface.json \
  --trim-results /tmp/trim-study/trim/trim-results.json --out /tmp/trim-study/cg
python -m pytest -q tools/fw_study_2/trim
```
