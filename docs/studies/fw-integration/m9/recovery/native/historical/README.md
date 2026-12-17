# Historical build-1 AVL disposition for AD

**Accept the registered isolated numerical, timing and RSS thresholds for exact private build 1.** The existing solver-free verifier replayed the public archive's four offset-deck invocations, 24 original B19 invocations and six supplemental invocations. The archive binds stock `fcdbc8da…` and build 1 `8ed4e544…` to the frozen harness and its source digest. The compact result gives full executable, archive, source, report and build-record digests and the nine registered runtime library hashes. Build 2 and the historical M5 private executable fall outside this acceptance. [Reproduced values and pins](result.json) · [Exact build record](../../../rebuild/rebuild-evidence.json) · [Archive and verifier](../../../equivalence/README.md) · [A's AD plan](https://github.com/M0ooBot/Optimizer/blob/71c31cef/docs/studies/fw-integration/m7/recovery/AD-PLAN.md)

## Boundary and public deck coverage

- The extracted scalar and tiled VELSUM kernels matched the bitwise source-order oracle at **1, 63, 64, 65, 129 and 1,025 targets**. The checks cover circulation, freestream, control and design outputs, inactive channels and adjacent guards. A changed accumulation-order control exposed differences at every nontrivial size. At 1,025 targets the check compared 178,350 values per arm and found 147,600 reverse-order differences. [Kernel source and archived check](../../../equivalence/README.md#preflight)
- The independent swept wing, mirrored raised tail and canted fin gave five surfaces, 34 strips, and 206 vortices and pressure elements. It held a three-axis offset and 4.1° incidence. The matched pair of commands reversed sideslip, all three rates and aileron, elevator and rudder. Both D/AD comparisons matched the native numerical bytes, stability and geometry-axis derivatives, stdout and stderr and had one factorization and successful exit. The first validator rejected two optional-file startup messages. Source-checked offline finalization kept both messages and verified their default fallbacks and matching counts. The four original invocations remained the denominator. [Public preflight](../../../equivalence/preflight.json)

## Original B19 screen and separate recaptures

The original B19 decks used 12 chordwise panels, 380 strips and 4,560 CPOML pressure elements. All runs used a fresh AVL process with one point, one normalwash factorization, successful exit and zero retry. The verifier matched archived inputs, totals, body and strip evidence, derivatives, CPOML, stderr and full stdout, including warnings and trim history. Trim retained four iteration rows and each signed command retained two. The one-thread CPU-16 native clock measures isolated process execution on the historical stack. [Archived method and clocks](../../../equivalence/README.md#frozen-historical-screen)

| Original B19 state | Initial D / AD, s | Repeat 1, s | Repeat 2, s | Repeat 3, s | Warm median reduction |
| --- | ---: | ---: | ---: | ---: | ---: |
| Trim | 36.49 / 14.72 | 39.85 / 14.21 | 38.39 / 14.16 | 39.10 / 14.11 | 63.91% |
| Positive roll | 28.53 / 14.21 | 28.36 / 13.31 | 28.09 / 13.31 | 28.61 / 13.76 | 52.62% |
| Negative roll | 29.57 / 13.41 | 28.10 / 13.66 | 28.36 / 13.56 | 28.16 / 13.36 | 52.18% |

The nine warm pairs gave a **52.62%** median reduction against the ≥10% gate. Each state passed ≥5%. The smallest reduction across all 12 pairs was **50.19%**, passing the strictly below 5% regression gate, including the initial pairs. Largest AD RSS increase was **0.0079%**, below the 105% of paired D ceiling. These historical reductions exceed the 20% threshold for explicit advancement review. [Individual original pairs](result.json)

The original host review flagged both initial signed rolls and repeat 1 trim for corroborated multicore Python activity on other cores. It observed no corroborated competing work on CPU 16 or OpenFOAM activity. The overlap rule uses adjacent observations, and intermittent competition can fall between samples. Both arms of each flag were recaptured in original order, with no further flags and exact native parity. The positive and negative **initial** roll recaptures were after conditioning and are supplemental; clean first-pass roll recaptures remain unobserved. [Host and recapture evidence](../../../equivalence/README.md#recapture-result)

| Recaptured B19 pair | D / AD, s | Native reduction | Treatment |
| --- | ---: | ---: | --- |
| Positive roll initial | 28.22 / 13.36 | 52.65% | Conditioned supplement |
| Negative roll initial | 28.06 / 13.76 | 50.95% | Conditioned supplement |
| Trim repeat 1 | 39.55 / 14.31 | 63.81% | Clean warm sensitivity |

Using the clean trim recapture in the warm sensitivity changes trim's median from 63.91% to 63.81% and leaves the nine-pair median at 52.62%. The archived original results retain their values, order and overlap flags. [Original and recaptured rows](result.json)

## Coverage decision and remaining installed gates

Recommend the narrower historical evidence basis before integration, **subject to B's concurrence and A's recorded disposition**. The older kernel, multi-control and three-state timing material establishes isolated prerequisites for the exact tested build. The separately accepted recovery screen establishes exact evidence on 11 B19 and nine B06 captured direct invocations. It leaves **264 of 275 B19 and 227 of 236 B06 invocations outside that screen, 491 total**. The three older M2 B19 cases supply no assumed overlap with that denominator. Unseen fixed decks, rare diagnostics, new trim and dependency paths, and system-level evidence retention remain risks. [Recovery screen and limits](../screen/README.md)

Require fresh D and AD from the **same new v2 installed wheel**, with separate service processes and actual executable and library binding checks. Compare all fresh launches, reaps and retries, native bytes, signs, support, governors, warnings and diagnostics, including B19's eligible Flow5 and B06's exclusions. Require durable installed MCP and Plane UI readback, including the registered constrained reads, the cold and alternating warm delivery block, continuous resource admission evidence and the five-worker cap. Repeat the old-wheel D versus new-wheel D comparison separately. B must reaffirm scope on exact nomination pins. This disposition supplies zero installed AD, service timing, concurrency, production or readiness qualification. [A's installed comparison plan](https://github.com/M0ooBot/Optimizer/blob/71c31cef/docs/studies/fw-integration/m7/recovery/AD-PLAN.md)

## Reproduce from the public archive

The command verifies the pinned 3.2 MB archive and raw build Git blob, extracts only into temporary scratch, invokes the original offline verifier and checks this projection. It starts no solver. Use `--git git` in a Linux-native checkout.

```sh
study=docs/studies/fw-integration/m9/recovery/native/historical
python3 -I -B "$study/project.py" --git git.exe --verify "$study/result.json"
```
