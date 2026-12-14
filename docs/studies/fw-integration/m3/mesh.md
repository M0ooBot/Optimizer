# M3 B19 chordwise mesh sensitivity

Six chordwise panels fail the B19 shortcut eligibility checks. Seventeen of the 21 cases miss the fixed-command and retrim tolerances, including all three withheld cases. The 12-panel mesh remains the mission reference. Both arms use stock AVL 3.52, the same spanwise discretization, frozen uncut airframe, installation, atmosphere, section controls and primary −7° to +8° NeuralFoil lookup. Each native point starts a fresh AVL process and captures its own CPOML. [Comparison evidence](mesh-compare/comparison.json.gz) · [Mesh protocol](mesh-protocol.md) · [Direct parity and native process policy](direct.md) · [M3 baseline](README.md)

## Paired fixed-command timing

Each timed request includes forward cruise OFF at 12 m/s, held-path full thrust at 10 m/s, and both signed fixed roll states at 8 m/s. It runs four fresh AVL starts with full strip loads, profile matching and derivatives. The hosts use CPUs 0–7 and one math thread per library. Both timing blocks start with separate cold hosts, check the cold numerical evidence, and run warm pairs in 12/six, six/12, 12/six order. The receipt clock includes durable evidence and result publication. It starts after server readiness. The separately recorded cold startup times span 0.57–0.63 s.

| Timing block | Panels | Cold receipt (s) | Warm 1 / 2 / 3 (s) | Warm median (s) | Warm range (s) |
| --- | ---: | ---: | --- | ---: | --- |
| Initial | 12 | 28.116 | 28.722 / 29.397 / 28.825 | 28.825 | 28.722–29.397 |
| Initial | 6 | 6.765 | 6.560 / 11.642 / 6.561 | 6.561 | 6.560–11.642 |
| Repeat | 12 | 29.292 | 29.872 / 30.109 / 29.844 | 29.872 | 29.844–30.109 |
| Repeat | 6 | 6.892 | 6.897 / 6.957 / 6.871 | 6.897 | 6.871–6.957 |

The initial six-panel warm-2 request took 11.642 s. Its four workers each spent 11.16–11.20 s in case execution while their individual native intervals remained 5.01–5.10 s. The delay lies outside those native intervals and the evidence leaves its cause unresolved. The repeat retains that sample in the initial block and places all three new six-panel warm receipts inside 6.871–6.957 s. The two 12-to-six warm-median receipt ratios are 4.39 and 4.33. All four command comparisons passed the numerical checks in every cold and warm pair. [Initial timing evidence](mesh-timing/) · [Repeated timing evidence](mesh-repeat/)

The sampled peak active process-tree RSS was 5.50–5.52 GiB at 12 panels and 2.11–2.12 GiB at six. These samples can miss short-lived children or work between the last sample and receipt. The host CPU and reaped-child counter omits CPU of still-live workers. Each retained timing sample has four native starts and four states. The paired results describe this four-command request through receipt. Full-routine performance remains unmeasured. [Measurement rules](../../../FW_SOLVER_IMPLEMENTATION.md#2-measurement-and-advancement-rules)

## Complete retrim arms

| Panels | Logical CPUs | Workers | Case records | Fresh AVL starts | Final receipt (s) |
| --- | --- | ---: | ---: | ---: | ---: |
| 12 | 0–7 | 5 | 147 | 273 | 1,996.140 |
| 6 | 8–15 | 2 | 147 | 272 | 858.946 |

Both workloads cover the full 147-record mission roster, including declared gaps and the guarded bare-neutral VSM sweep. These concurrent cold requests use different worker counts and disjoint CPU affinities. Their receipts establish the elapsed workloads under those configurations. [12-panel timing ledger](expanded/expanded-cold-timing.json) · [Six-panel timing ledger](expanded/mesh-six-timing.json) · [Expanded results](expanded/expanded-results.md)

## Numerical comparison

The frozen decision roster covers 21 warm expected cases. It includes forward 12 m/s OFF and level cruise, held-path full and steady launch at both speeds, and both signed roll commands at three pitch settings for each powered level launch parent. Aft 16 m/s OFF and level flight and the interior `grid-4` OFF cruise point are the three withheld cases.

The fixed comparison reused nine verified 12-panel expanded observations and captured 12 new 12-panel roll points at explicit alpha, control and signed rate with profile matching. The six-panel arm captured all 21 commands fresh. The fixed captures retained zero matrices between points. Their receipts were 87.104 s for the 12 new reference points and 38.701 s for the 21 six-panel points. [12-panel fixed capture](mesh-compare/fixed-12/) · [Six-panel fixed capture](mesh-compare/fixed-6/)

| Decision cases | Fixed-command misses and main differences | Retrim misses and absolute command changes |
| --- | --- | --- |
| Forward 12 m/s OFF and level cruise | 2 of 2. Lift falls 0.170–0.173 N | 2 of 2. Elevator 0.280–0.283° |
| Held-path full and steady at 8 and 10 m/s | 0 of 4 | 0 of 4 |
| Signed roll at 8 m/s | 6 of 6. Absolute rolling-moment change 0.0246 N m | 6 of 6. Aileron 0.417–0.419° |
| Signed roll at 10 m/s | 6 of 6. Absolute rolling-moment change 0.0366–0.0368 N m | 6 of 6. Aileron 0.398–0.401° |
| Withheld aft 16 m/s OFF and level | 2 of 2. Lift falls 0.417–0.422 N and pitch moment changes 0.0224–0.0225 N m | 2 of 2. Elevator 0.344–0.348° |
| Withheld `grid-4` OFF | 1 of 1. Lift falls 0.186 N | 1 of 1. Elevator 0.294° |

The fixed-command lift and body-moment bounds are 0.10 N and 0.02 N m per component. Both signed 10 m/s high-pitch roll settings also lose 0.113 N of lift. At 8 m/s the low and nominal pitch settings of both signs have incomplete fixed-command profile support. Matched counts fall from 354 to 346 of 380 at low pitch and from 370 to 361 at nominal pitch. The missing strip IDs and both 380-strip load tables are in the evidence. [Comparison evidence](mesh-compare/comparison.json.gz)

At fixed commands the maximum area-weighted RMS strip lift coefficient change is 0.00939 against the 0.10 bound. The largest relative changes are 6.57% for CDff, 0.101% for CLa, 2.84% for Cma and 4.88% for signed Cld02. All meet their respective 10% and 5% bounds. The largest retrim changes in electrical power and strip lift coefficient RMS are 0.609% and 0.00597. The command misses dominate retrim eligibility. At 8 m/s, the held-path full-thrust result still has incomplete profile support. The steady cases on both meshes meet the axial and electrical checks at the 15° cap and give the same modeled climb margins of +0.571 m/s at 8 m/s and +1.088 m/s at 10 m/s. [Comparison evidence](mesh-compare/comparison.json.gz) · [Expanded case tables](expanded/expanded-results.md#expanded-cold)

The 147-record mission comparison also changes the conditional local W3 assessment for cold-low 10 m/s OFF launch from pass to marginal. The mission-level W2 assessment stays marginal and W3–W5 stay unresolved. The governing case IDs and selected M4 inputs are identical. Cold expected fast OFF still limits provisional W4 travel at the left elevon's high edge, with the cap decreasing from 10.275° to 9.924°. The smallest W5 diagnostic travel margin stays at the low-pitch negative setting of warm expected 8 m/s OFF launch and decreases from 2.640° to 1.870°. The warm expected aft powered cruise input for M4 rises from 17.87 to 17.98 W. [12-panel mission assessment](expanded/expanded-cold-mission.json) · [Six-panel mission assessment](expanded/mesh-six-mission.json)

The sensitivity shares the uncut airframe, installed-mass assumptions and the clean-section drag uncertainty. W7 remains open for installed stall, W9 for final motor and propeller-disc clearance, and W10 for actual release. [Model and installation limits](expanded/expanded-results.md#numerical-support-and-model-limits)

## Offline reproduction

Use the benchmark WSL Python with the dependencies listed in the [mesh protocol](mesh-protocol.md#running). Set `EVIDENCE_ROOT` to the absolute path of the M3 evidence directory in the release checkout, `BENCH_PYTHON` to the benchmark virtual environment's Python executable, and `VSM_DEPS` to the benchmark VSM dependencies. Use a separate disposable source checkout with both revisions available to prepare the exact expanded source and overlay.

```sh
git switch --detach 3ef7cfbf004df81188144fd9f5a56914a2a5bb09
git restore --source=511b082be5b69101410d96c90f1f77bbca599a55 --worktree -- \
  tools/fw_m3_mesh.py tools/fw_m3_mesh_compare.py \
  docs/studies/fw-integration/m3/mesh-protocol.md
export PYTHONPATH="src:.:$VSM_DEPS"
"$BENCH_PYTHON" -m tools.fw_m3_mesh replay "$EVIDENCE_ROOT/mesh-timing"
"$BENCH_PYTHON" -m tools.fw_m3_mesh replay "$EVIDENCE_ROOT/mesh-repeat"
"$BENCH_PYTHON" -m tools.fw_m3_mesh replay "$EVIDENCE_ROOT/mesh-compare" \
  --reference "$EVIDENCE_ROOT/expanded/requests/expanded-cold" \
  --sensitivity "$EVIDENCE_ROOT/expanded/requests/mesh-six"
```

Replay verifies the archived source, solver identity and raw evidence, checks the fixed operating states, and repeats both expanded mission reductions. It uses zero native solves. [M3 evidence and source instructions](README.md#reproduce-the-evidence) · [Release manifest](manifest.md)
