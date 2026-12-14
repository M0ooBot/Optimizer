# Flying-wing screen validation

The B06 public CG screen finished all 17 stations in every trial. Cold calls met the 60-second goal. Guarded calls completed correctly and missed it. Across three positive controls, the screen retained every one of the 36 original stations that passed full verification and each top proposal passed its full CG matrix. [Reproduce the runs](FW_RUNTIME_FIXTURES.md#standalone-cg-and-development-screens). [Per-station evidence and run digests](../tools/data/fw3-runtime/fw-screen-results.json).

## B06 public CG screen

| Mode | Trial 1 | Trial 2 | Trial 3 | Result | 60-second goal |
| --- | ---: | ---: | ---: | --- | --- |
| Cold | 18.14 s | 18.67 s | 18.17 s | `inconclusive`, guard `unchecked`, 17 conditional blocked stations | 3 of 3 |
| Guarded | 79.46 s | 80.51 s | 75.73 s | `grid_blocked`, guard `valid`, 17 actionable blocked stations | 0 of 3 |

The values are client stdio round trips including publication. The pinned revision used stock AVL 3.52 with SHA-256 `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a`, 18 effective CPUs and one solver thread per child. Cold trials reached 17 workers and guarded trials reached 18. Intermittent short focused tests ran on the host during this series. The timings describe the tested code snapshots and host.

All six requests computed the same two direct failures per station. Each used 17 AVL attempts with no retries, powered trims or launch roll. There were zero unresolved stations and no proposed CG. The fresh warm expected W7 estimate was 8.789 m/s at a declared cruise speed of 12 m/s. W7 took 77.56, 78.59 and 73.93 seconds inside the guarded trials and dominated their critical path. The recorded guarded grid time spans concurrent trim work and the wait for stall validity.

The offline audit independently confirmed the six publications, their input and solver bindings, the ordered trial roster and repeated station evidence. The original guarded trial logs preserved a false failure from a stall-stage metadata check. The corrected audit checks the warm expected labels and accepts extra worker metadata. The original trial file remained unchanged.

The historical B06 full evaluation reported all 17 stations blocked. The current replay tested the standalone screen and left fresh per-station full-verification outcomes unverified for B06. The positive controls below provide the fresh false-discard counts. The original full-verification timing goal remains open. [Historical B06 full evaluation](https://github.com/M0ooBot/Optimizer/blob/4ca52f0828f96556e402e0db3fb40ca20e7377d9/docs/FW_B06_CG.md).

### Uncontended timing confirmation

A separate six-request replay used a fresh local Git clone at solver commit `92e236fa` and benchmark driver `5bca7583`. No tests or other benchmark jobs ran concurrently. The values include the full client stdio round trip and publication.

| Mode | Trial 1 | Trial 2 | Trial 3 | 60-second goal |
| --- | ---: | ---: | ---: | --- |
| Cold | 17.04 s | 17.28 s | 15.96 s | 3 of 3 |
| Guarded | 74.00 s | 73.35 s | 71.13 s | 0 of 3 |

All six calls completed all 17 stations with the same direct W2/W3 failures and 17 AVL attempts per call. The strict offline audit passed. Warm expected W7 took 69.39–72.26 seconds and remained the dominant cost in guarded mode. The raw trials and audit are retained locally in the ignored `runs/pr26-screen-validation/` directory.

## Positive controls and verification parity

| Fixture | Guarded matches / original grid | Full-pass stations | Screen unresolved | Reference unresolved | False discards | Extra candidates | Top choice passed full CG | Screen / fresh verification |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| Compact archived core | 5 / 5 | 5 | 0 | 0 | 0 | 0 | Yes, index 0 | 3.58 s / 84.05 s |
| Aerodynamic ends archived core | 33 / 33 | 26 | 4 | 0 | 0 | 3 | Yes, index 16 | 4.19 s / 412.49 s |
| Compact light public MCP | 5 / 5 | 5 | 0 | 0 | 0 | 0 | Yes, index 0 | 5.22 s / 108.62 s |

Archived controls ran through the shared numerical core. The compact-light screen used the public MCP tool, and its same-revision verification used the all-case evaluator with raw CG capture. Control timings were taken while tests ran concurrently. The archived verification records passed the baseline audit at absolute tolerance `1e-12` and relative tolerance `1e-8`, including requirement and library evidence, solver settings, flight workload and release status. For the aerodynamic-end fixture, W3 still governed the forward end and W2 still governed the aft end. The audit allowed the documented source digest change and kept the AVL build and pitch cross-check settings fixed.

The aerodynamic-end screen had band-overlap rows at zero-based indices 0, 1, 31 and 32. Indices 2, 3 and 30 survived the screen and failed deeper checks. Indices 4 through 29 passed the full CG matrix. The evaluator also checked additional boundary and reporting positions, for 44 verified stations on the aerodynamic-end fixture and eight each on compact and compact-light.

Compact-light is a synthetic numerical fixture. It uses sampled spar and print evidence and Converter checksum placeholders. Its W8 and W9 evidence remained open. Full CG agreement and the three successful top choices concern the sampled numerical criteria. Release and finalist decisions use the separately bound full evaluation.

## Development replay

The public B06 development screen returned all 14 categories in 132.17 seconds with complete planned coverage, zero failed tasks, 23 AVL attempts and five lifting-line calls. The warm expected W7 job took 77.61 seconds, the forward powered cruise trim took 36.60 seconds, and each signed launch roll probe took about 16.3 seconds. These are task times that can overlap. Independent evidence remained available alongside the failed W2/W3 samples and blocked CG grid.

An 8-second B06 development cutoff returned a saved `inconclusive` record in 7.08 seconds. It preserved 19 remaining checks and reported incomplete coverage and a missed timing goal.

The compact-light development screen completed in 12.89 seconds. Its 13.23-second follow-up requested warm forward cruise on and all three warm W7 masses. It reused the warm expected dependency within that request and produced the cruise lift-margin band while leaving the initial record intact. [Public tool examples](MVP_USAGE.md#screen-a-light-revision-and-choose-follow-up-work).
