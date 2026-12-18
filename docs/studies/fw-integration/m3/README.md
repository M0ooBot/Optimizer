# M3 direct mission reference

M3 builds the bounded direct reference for the frozen, uncut B19 mission. The primary reference uses stock AVL 3.52, 12 chordwise panels, the actual CG and the −7° to +8° NeuralFoil lookup. The expanded workload covers static thrust, both launch speeds, cruise, fast flight, direct CG and signed roll, and the bare-neutral VSM diagnostic. Flow5 is reserved for M4. Full-routine performance and adoption remain unmeasured. [Implementation milestone and handoff](../../../FW_SOLVER_IMPLEMENTATION.md#m3--close-the-direct-mission-calculations) · [Mission protocol](mission-protocol.md) · [Expanded results](expanded/expanded-results.md)

## Work and evidence

| Planned work | Evidence and decision |
| --- | --- |
| Refresh the M2 workload on the starting revision | The standard cold request took 47.742 s with VSM enabled and 43.328 s with it disabled. The three alternating warm pairs yielded reply medians of 45.252 and 46.453 s. The warm medians rose 6.83% and 13.78% from the M2 repeat. Differences chiefly occurred in AVL and varied across same-revision blocks under different host loads. [Refresh samples and audit](refresh.md) · [M2 report](../m2/README.md) |
| Reconcile VSM planning and execution | Nine angles used 17 native calls, including eight Reynolds updates, with zero refinements or retries. The plan reserves up to 104 native attempts across 13 angles and enforces both caps before dispatch. B19 retains full operating support through 6°. [Native counters and exhaustion tests](vsm.md) |
| Recover native coefficients and establish a direct capture | Verified STRP headers map `cl`, `cl_perp` and `cd` to `cl_local`, `cl_normal` and `cd_local`. Profile matching uses `cl_local`. Historical values can be recovered from verified raw STRP and are unsupported when the raw data are missing. A stale mapping or missing strip support blocks dependent power. [Historical replay](history.md) · [Direct capture](direct.md) |
| Close the bounded mission calculation and audit it | The reference records actual-CG balance, installed thrust and its moment, held-path axial force, steady climb, electrical and travel margins, direct stability and dynamics where supported, the CG grid and both roll signs at all three pitch settings. The archived audit reconstructs these quantities and the admissible W4 travel basis from the source data. [Expanded cases and clocks](expanded/expanded-results.md) · [Balance audit](balance.md) |
| Check the lookup and mesh sensitivities | The primary 8 m/s lookup leaves full-thrust axial excess and level electrical demand unresolved. The steady-climb state stands on its own balance and support. The +9° arm has a separate identity, level trim and signed roll evidence. Six panels failed eligibility and the 12-panel reference stays in use. Seventeen of 21 retrims missed the 0.25° command tolerance, including all three withheld cases. The conditional cold-low 10 m/s OFF launch W3 assessment moved from pass to marginal. The repeat four-command warm median receipts were 29.872 s at 12 panels and 6.897 s at six. [Historical launch comparison](history.md#archived-launch-comparison) · [Expanded results](expanded/expanded-results.md) · [Mesh comparison](mesh.md) |

Stock AVL 3.52 rewrites shared factorization pivots when CPOML captures the surface mesh. In a reused process the same command shifted pitch moment by about 0.00019 N m and changed a pitch-rate derivative. Resetting the operating inputs preserved the discrepancy. An independent fresh capture passed fixed-control, signed-roll, CG-reference and M2 trim parity. The expanded references use a fresh AVL process per operating point. This supersedes the worker session-reuse instruction in the frozen expanded protocol. A worker can retain its request context and exactly matched observations. [Native defect and parity data](direct.md) · [Frozen expanded protocol](expanded-protocol.md)

## Expanded B19 baseline

The cold 12-panel request published all 147 case records with zero roster omissions and zero bounded exhaustions. It dispatched 130 cases, reused one exact grid duplicate and retained 16 declared variation gaps. The 273 AVL operating points each started a fresh process. The VSM sweep added 17 native calls and the request made zero lifting-line attempts. The independent balance audit checked 380 derived captures with zero discrepancies. [Expanded records](expanded/expanded-results.md#expanded-cold) · [Balance audit](balance.md)

| Client receipt or resource | Cold reference |
| --- | ---: |
| Geometry | 0.001 s |
| Bare-neutral VSM support status | 8.51 s |
| First supported direct aerodynamic value | 36.74 s |
| Final receipt | 1,996.14 s |
| Sampled process-tree peak RSS | 7,411 MiB |

The first supported direct value met the 60 s target. The VSM status records a support gap. The 1,996 s receipt includes exhaustive direct work and exceeds the routine target range. It establishes a cold baseline for this expanded workload. Variations accounted for the longest sequential wave at 899.1 s, followed by signed roll at 684.8 s, warm expected at 327.3 s and grid at 79.45 s. Roll used the most AVL starts at 96, followed by launch at 80 and cruise at 60. The reference used five workers on CPUs 0–7 with one math thread per library. An earlier eight-worker trial hit system memory pressure. The sampled peak describes the whole process tree and has no phase attribution. [Timing ledger](expanded/expanded-cold-timing.json) · [Frozen resource protocol](expanded-protocol.md)

For warm expected 8 m/s launch, the primary lookup matched 378/380 strips at held full thrust and 376/380 at level. The independent steady case matched 380/380 and balanced at the 15° cap with 2.917 N thrust and 50.02 W electrical demand. Its modeled climb rate was 2.071 m/s. At 10 m/s the primary held-path point had +3.671 N axial excess and the separate 15° steady case gave 2.588 m/s. The +9° control supported a new 8 m/s level trim and checked its six signed roll settings in an isolated seven-case request. [Launch states and sensitivities](expanded/expanded-results.md#warm-expected-launch)

W2 was marginal, governed by cold expected aft powered cruise. W3–W5 remained unresolved despite individual trim and roll observations. Cold expected fast OFF limited provisional mechanical roll travel to 10.27° at the left elevon high edge. The nine grid stations were marginal and the grid remained inconclusive with no proposal. For the M4 flow5 checks, the warm expected 8 m/s steady state had the smallest eligible climb margin at +0.5706 m/s, and warm expected aft powered cruise had the highest eligible cruise electrical demand at 17.87 W. [Assessment and selection ledger](expanded/expanded-cold-mission.json)

## Assessment limits and checks

Warm expected mass leads the expanded mission. The other day has its expected-mass trim roster. Low and high masses on both days cover static, airborne OFF and level powered, cruise and fast cases. Full-thrust launch and steady climb at low and high mass, variation roll and other-day roll are explicit gaps. The signed roll matrix uses a provisional mechanical cap whenever W4 is open. An incomplete powered parent remains unresolved even if its aerodynamic roll setting balances. W2 and W3 use signed inclusive margins. W6 and W12 require matched derivatives and inertia as applicable. [Mission scope and acceptance rules](mission-protocol.md)

The bare-neutral VSM gap leaves the local limit, wing peak, W7 and P1 open. Fixed-speed dispatch follows mission declarations. Full-day W7-dependent summaries require supported low, expected and high samples from the same request and context. W9 remains open for final CAD and 15 mm disc clearance after cutting. The installation evidence records the motor, thrust point, disc, interference and required cutout. The aerodynamic and mass models both use the uncut wing. W10 and actual release remain open. [VSM support](vsm.md) · [Balance and installation](balance.md) · [Implementation scope](../../../FW_SOLVER_IMPLEMENTATION.md#1-scope-and-boundaries)

Deterministic checks exercise W2/W3 boundary equality, the full-day prerequisite independently of dispatch, lookup and prior-state binding, missing or stale STRP fields, bounded retry and exhaustion, bad seeds, insufficient thrust and the throttled path-cap follow-up. At `511b082b`, all 203 successor and M2/M3 tests passed in 228.10 s in the WSL Linux Python 3.12.14 environment. The run used fixture variables, VSM dependencies, one math thread per library and CPUs 18–23 through `taskset -c 18-23 python -m pytest -q tests/test_fw_successor*.py tests/test_fw_m[23]*.py`. The subsequent publisher fixes at `bfc99bad` passed the 53-test M3 suite. The earlier direct smoke unit and parser run reported 21 passes and two fixture-gated skips. Native smoke, fresh-process parity, the VSM sweep and archived balance checks supply separate evidence at their declared conditions. [Direct test scope](direct.md) · [Historical regression checks](history.md) · [VSM guards](vsm.md)

These are model calculations with archived numerical checks. The independent balance audit shares the modeled loads and propulsion inputs. The measurement comparison covers clean MH45 sections at the tested Reynolds numbers and lift demands. Six of ten cruise points met the 15% drag target and all four misses underpredicted drag. Carry that uncertainty into drag, power and mission margins. The as-built installation and installed flight performance still need measurements. [Confidence and physical validation](confidence.md) · [Measured section source](../../fw-drag-b/README.md#accuracy-limit)

## Reproduce the evidence

Verify the [M3 release manifest](manifest.md) and the [M0 fixture hashes](../m0/fixtures.md). Each expanded request includes its receipt, event stream, result, provenance, source archive, tracked patch and hash-indexed native evidence. Its replay checks the evidence and repeats mission reduction without a solver. The expanded report links the request directories and replay commands. The release also retains the M2 workload refresh, direct parity, VSM and historical launch replays. Read client receipt clocks for elapsed time and consult worker clocks for phase work. Worker intervals can overlap. [Release inventory](manifest.md) · [Expanded replay](expanded/expanded-results.md) · [Measurement rules](../../../FW_SOLVER_IMPLEMENTATION.md#2-measurement-and-advancement-rules) · [Starting revision and handoff](../../../FW_SOLVER_IMPLEMENTATION.md#4-m3-implementation-handoff)

The expanded captures use unmodified `3ef7cfbf004df81188144fd9f5a56914a2a5bb09`. For mesh capture or replay, keep the final evidence checkout at its release revision and use a separate disposable checkout for the source. Set `EVIDENCE_ROOT` to the absolute path of the M3 directory in the final evidence checkout. In the disposable checkout, switch to the exact expanded revision and overlay only the two mesh tools and their protocol from `511b082be5b69101410d96c90f1f77bbca599a55`.

```sh
git switch --detach 3ef7cfbf004df81188144fd9f5a56914a2a5bb09
git restore --source=511b082be5b69101410d96c90f1f77bbca599a55 --worktree -- \
  tools/fw_m3_mesh.py tools/fw_m3_mesh_compare.py \
  docs/studies/fw-integration/m3/mesh-protocol.md
```

[Mesh replay commands](mesh.md#offline-reproduction) · [Mesh capture and resource modes](mesh-protocol.md#running)
