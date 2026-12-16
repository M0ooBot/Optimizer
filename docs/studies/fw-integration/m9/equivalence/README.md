# M9 native VELSUM equivalence

The isolated comparison binds the unchanged historical 64-target velocity summation patch to the M9 rebuilt stock and candidate executables. The separate build recipe and provenance records the source, object, tools and ELF identities. These tests cover AVL numerical equivalence on two public fixed states and the three original B19 states, plus isolated native process cost with evidence capture. M7 client latency and concurrency admission require separate trials. [Build recipe and provenance](../rebuild/)

## Preflight

The checked public geometry has a swept wing, raised tailplane and canted fin. The wing and tailplane use mirrored surfaces. Each run exercises all five resulting surfaces, 34 strips, 206 vortices and CPOML pressure elements, with three independently named controls and a three-axis reference offset. The two decks fix alpha at 4.1°, set opposite sideslip and normalized roll, pitch and yaw rates, and reverse all three controls. The validator checks the solved state, complete STRP, FSB and CPOML coverage, nonempty numeric output, one factorization and process exit. It requires exact raw pairing of totals, STRP, FSB, stability-axis derivatives, the native SB geometry-axis derivative file, CPOML, stdout and stderr. Native stdout supplies the complete visible diagnostic history. These states are fixed commands and have no trim iteration history.

The kernel harness extracts the complete original and changed VELSUM routines from the pinned source files. It substitutes synthetic storage declarations for AVL globals. Both kernels are compiled with the historical GNU Fortran version and flags. Each exercised target, component, and active circulation, freestream, control and design output must match an independent bitwise oracle. It covers 1, 63, 64, 65, 129 and 1,025 targets. Fixed initial sentinel values test inactive control and design channels and selected adjacent guard elements. A cancellation-sensitive dataset tests accumulation order, and reversing only the patched source loop changes every active accumulation and its total for each size greater than one. The 1,025-target case compares 178,350 values per arm and yields 147,600 reverse-order bit differences. The production binary itself is unchanged for the negative control.

The [public report](preflight.json) and [raw preflight evidence](preflight-evidence.tar.gz) retain all four original invocations. The first validator exited after treating two expected startup notices about absent optional files as fatal. The raw captured invocations reached all commands and returned complete outputs with exit 0. AVL's startup in `avl.f` explicitly calls `MASINI` and `RUNINI` for these paths. Offline finalization checks those two exact notices and their fallback statements, preserves the message counts and requires complete byte equality including stdout and stderr. It made no additional native invocation. The archived diagnostic checks remained exact.

## Frozen historical screen

The archive guard binds the M2 raw archive and manifest digests before selecting the original B19 `trim-repeat`, `roll-positive` and `roll-negative` decks. Each uses the 12-chordwise-panel lattice, 380 strips and 4,560 CPOML elements. The screen compares all five historical native numerical files against the archive and requires matching stderr, diagnostic lines and captured iteration rows. The reference trim records four iterations and each signed command records two. Historical FSB contains body-axis strip forces and moments. The historical derivative file uses stability axes. The report reconstructs dimensional total and strip forces and moments from recorded labels, reference dimensions, strip geometry, speed and density.

One initial pair per case is followed by three repeat pairs. Each round processes trim, roll positive and roll negative. In rounds 0 and 2, trim and roll negative start stock, and roll positive starts private. Rounds 1 and 3 reverse the starting arm for each case. Initial pairing starts after the authorized public preflight. Each invocation opens a fresh AVL process for one operating point, one normalwash AIC factorization and zero retries. A failed initial check exits before subsequent repeat pairs. Every attempt captures elapsed wall time, GNU time peak RSS, process exit, exact inputs, native outputs and process snapshots. The host samples retain per-process CPU and RSS with process names, CPU, memory and I/O pressure where reported, and available frequency and thermal readings. Timing attempts use WSL CPU 16 with one math thread per library. The parent M9 reservation covers the heavy window.

The historical screen requires an overall median warm reduction of at least 10%, a median reduction per state of at least 5%, no paired regression of 5% or more including initial pairs, and per-pair private RSS no greater than 105% of stock. All numerical and process gates are prerequisites. Retain any failed or contaminated attempts. A speedup over 20% requires explicit review under the project advancement rules.

## Original result

All 24 attempts matched the archived numerical and diagnostic evidence. Complete stdout also matched the archived stdout byte for byte at every state. The screen ran from 08:01:34 to 08:10:43 UTC on 16 December 2026. All frozen isolated numerical, timing and RSS thresholds passed. The exact screen harness commit is `207be434e37dc52659b9a07418b27f47a39cae16` with SHA-256 `0a2c60855472af7a4ca49605a6e6887352a5fc11de8e59c9ca6f28b9adac8ef4`. The gated comparison order was frozen at `b7c1b982fada12b1907cfab39cf6da03a036830f`.

| State | Initial stock / private, s | Repeat 1, s | Repeat 2, s | Repeat 3, s | Warm median reduction |
| --- | ---: | ---: | ---: | ---: | ---: |
| B19 trim | 36.49 / 14.72 | 39.85 / 14.21 | 38.39 / 14.16 | 39.10 / 14.11 | 63.91% |
| B19 roll positive | 28.53 / 14.21 | 28.36 / 13.31 | 28.09 / 13.31 | 28.61 / 13.76 | 52.62% |
| B19 roll negative | 29.57 / 13.41 | 28.10 / 13.66 | 28.36 / 13.56 | 28.16 / 13.36 | 52.18% |

The nine-repeat-pair median reduction was 52.62%. The smallest reduction across all 12 original pairs was 50.19%. Largest private peak RSS increase was 0.008% and every attempt stayed near 1,217,600 KiB. These results measure the same isolated B19 operations as M5, whose median repeat reduction was 54.50%. M2's native profile attributed 66.9% of its instrumented stock trim to VELSUM. The historical attribution and repeated isolated effects support investigating the native change under the explicit review for improvements above 20%. Client delivery and the complete CG milestone still require M7 measurement.

The original period included corroborated multicore Python activity during initial roll positive, initial roll negative and repeat 1 trim. Process `%CPU` in `ps` is cumulative. The review requires an active-window value above 100% and an adjacent observation of the same PID or a related high-CPU child. These are conservative overlap flags. The sampling showed no corroborated competing work on CPU 16 and no OpenFOAM-related process. Maximum sampled 10-second `some` pressure was 6.45% CPU, 0% memory and 0.54% I/O. WSL supplied no frequency or thermal sensors. The original results remain intact alongside separate after-conditioning recaptures.

## Recapture result

Both arms of the three flagged pairs reran in their original within-pair order from 08:11:16 to 08:13:34 UTC. All six attempts matched the archived evidence. The same overlap screen flagged no recapture, with a maximum sampled 0.19% CPU pressure, 0% memory pressure and 0.01% I/O pressure. These process snapshots can miss activity between samples.

| Original observation | Recaptured stock / private, s | Reduction | Private RSS change |
| --- | ---: | ---: | ---: |
| Initial roll positive, recaptured after conditioning | 28.22 / 13.36 | 52.65% | −0.016% |
| Initial roll negative, recaptured after conditioning | 28.06 / 13.76 | 50.95% | +0.004% |
| Repeat 1 trim | 39.55 / 14.31 | 63.81% | +0.001% |

Substituting the trim repeat recapture for the flagged original changes the trim median from 63.91% to 63.81%. The overall warm median stays 52.62%. The two recaptured initial observations remain supplemental and retain their after-conditioning labels. The full portable archive contains four public invocations, 24 original historical attempts and six recaptures, with the recaptures bound to the original report and selected raw-file inventories. [Full screen evidence](screen-evidence.tar.gz)

## Commands

Run from the M9 repository root on the recorded WSL toolchain after acquiring the shared reservation. A new output directory holds the raw attempts.

```sh
study=docs/studies/fw-integration/m9/equivalence
build="$HOME/fw-m9-native-1"
out="$HOME/fw-m9-equivalence-1"
stock=fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a
private=8ed4e54477d2a28cbcbb85b7a07ba660e1f950bdbcff127550a7df54bd7accab
python3 -B "$study/verify.py" preflight "$out" --cpu 16 --build "$build" --stock-sha "$stock" --private-sha "$private"
python3 -B "$study/verify.py" screen "$out" --cpu 16 --build "$build" --stock-sha "$stock" --private-sha "$private"
python3 -B "$study/repeat_pairs.py" inspect "$out"
python3 -B "$study/repeat_pairs.py" repeat "$out" "$HOME/fw-m9-equivalence-repeat-1" --cpu 16 --build "$build" --stock-sha "$stock" --private-sha "$private" --pair 0 roll-positive --pair 0 roll-negative --pair 1 trim-repeat
```

The full portable archive SHA-256 is `074a18d292dbc05a46b959e502d7d59861b97dae35a42f71b01782fbdc35be98`. The preflight-only archive SHA-256 is `017df3cfe0d0bd143f5e833e7573bc29b68b8be3bd48bee960b53d2d72c0ef9c`. Portable replay verifies the manifests, reruns all evidence comparisons and cross-checks the original and recaptured data with zero native launches. The command also accepts an unpacked preflight-only archive.

```sh
study=docs/studies/fw-integration/m9/equivalence
replay=$(mktemp -d "$HOME/fw-m9-equivalence-replay.XXXXXXXX")
tar -xzf "$study/screen-evidence.tar.gz" -C "$replay"
python3 -B "$study/pack_evidence.py" --verify "$replay"
python3 -B -m unittest discover -s "$study" -p test_evidence.py -v
```

The portable archive replaces the executable path token in each GNU time command header with the arm name. It retains affinity, the original file SHA-256 and the distributed SHA-256. Raw numerical evidence, process observations and captured deck bytes are unchanged. The checked-in kernel driver and public geometry use LF. The archive records the original mixed-ending capture hashes and the LF equivalents. Replay normalizes line endings only when comparing the local checked-in geometry with the captured reference. Every native attempt input still has to match the raw captured reference byte for byte. Byte-identical files are hard-linked inside the tar. The extracted kernel source comes from the AVL source inputs attributed to Mark Drela and Harold Youngren and distributed under GPL version 2 in the M2 build kit.
