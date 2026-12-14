# M2 direct AVL reference and native cost experiment

The controlled reference uses installed AVL 3.52. It captures one fresh native session per state, with full strip forces and geometry, strip moments about each quarter chord and the selected reference point, stability-axis derivatives, and Trefftz induced drag. B19 is the finned warm expected-mass forward-placement export with the declared 12 m/s cruise. B06 is a separate archived geometry and assembly. This study records attached-flow evidence. Control travel, stall, powered equilibrium, and installation verification remain open.

## Direct references

Every row used one fresh native invocation and one operating point. The twelve stock cases used zero retries and zero lifting-line attempts. Native durations in this table are isolated-case observations on CPUs 8–15 with one math thread, up to three concurrent validation cases, and no paired timing inference.

| State | Strips | Alpha / pitch / roll (°) | Lift (N) | Cm | Trefftz drag (N) | Native (s) |
|---|---:|---|---:|---:|---:|---:|
| B19 finned trim | 380 | 5.89444 / 4.86756 / 0 | 9.01425 | 0 | 0.19092 | 35.158 |
| Fresh repeat | 380 | 5.89444 / 4.86756 / 0 | 9.01425 | 0 | 0.19092 | 34.967 |
| B19 fixed trim commands at CG | 380 | 5.89444 / 4.86756 / 0 | 9.01425 | 0 | 0.19092 | 26.140 |
| B19 same commands, displaced reference | 380 | 5.89444 / 4.86756 / 0 | 9.01425 | 0.02415 | 0.19092 | 26.291 |
| B19 positive roll | 380 | 5 / −2 / +4 | 3.76924 | 0.04451 | 0.10139 | 25.740 |
| B19 negative roll | 380 | 5 / −2 / −4 | 3.76924 | 0.04451 | 0.10139 | 25.983 |
| B19 lift curve | 380 | 3 / −2 / 0 | −0.25442 | 0.05369 | 0.05198 | 25.438 |
| B19 lift curve | 380 | 5 / −2 / 0 | 3.76968 | 0.04458 | 0.07979 | 26.438 |
| B19 lift curve | 380 | 7 / −2 / 0 | 7.80662 | 0.03484 | 0.17222 | 26.238 |
| B19 six chordwise panels | 380 | 5 / −2 / 0 | 3.76881 | 0.04533 | 0.07884 | 4.277 |
| B06 finned trim | 284 | 2.29998 / 10.84749 / 0 | 7.98883 | 0 | 0.21235 | 14.756 |
| B19 bare matched archive at 9.649435 m/s | 308 | 4 / 0 / 0 | 1.87764 | −0.10568 | 0.03344 | 12.901 |

- The B19 trim reached CL 0.41383 with a CDff of 0.0087650. Its lift-to-weight residual was about 0.000014 N. Maximum strip-to-total moment residual was 0.00000361 N m. The stability output gave CLa 5.319097 rad⁻¹ and Cma −0.287471 rad⁻¹. The finned references use the same uncut geometry as the M1 workload.
- The fixed-state reference shift was +18 mm aft, +7 mm right and −12 mm up. Body force was unchanged within printed precision. Each component of the moment differed by at most 0.000060 N m from the body-frame cross-product transfer. Stability- and control-derivative labels retain the native rate normalizations and per-radian and per-degree units.
- The signed roll commands mirrored every strip's vertical body force to 9×10⁻¹⁸ N. The directly measured stability-axis roll derivative was −0.00492833 deg⁻¹ against native Cld02 of −0.004928 deg⁻¹. The lift curve's central derivative was 5.30086 rad⁻¹ against native CLa of 5.30353 rad⁻¹.
- Reducing chordwise panels from 12 to six changed CL by −0.000040, Cm by +0.000750 and CDff by −0.0000436. The native mesh identity and chordwise resolution changed. This mesh sensitivity supplies no production shortcut.
- At the archived density, speed, neutral controls and origin reference, the bare replay matched archived total lift and CDff at recorded precision. Direct FSB integration placed 52.8022% of lift within ±150 mm, compared with the archived binned AVL value of 52.8024%. The independent historical row uses a bare 308-strip mesh, and the mission trim uses a finned 380-strip mesh.

### Published strip coefficient caveat

M1's archived adapter assigned the numerical STRP fields one position too far right. Its saved cl_local contains native cd, its cl_normal contains native cl, and its cd_local contains native cdv. M2 verifies the explicit STRP heading and decodes the corresponding native cl, cl_perp and cd fields. The first B19 trim strip now reports 0.2364643, 0.2365292 and 0.0478879 respectively. Previously published files retain their original values and raw files. Read the raw STRP to recover those quantities from an M1 record. The FSB-derived force vectors, force closure, native totals and Trefftz induced drag use separate fields and retain their recorded values. The study's offline parity tool remaps the initially captured stock cases from their unchanged raw STRP.

The reference uses right-handed geometry axes (aft, right, up) and right-handed body axes (forward, right, down). Wind axes here are body axes rotated by solved alpha at zero sideslip. Lift is minus wind Z force and drag is minus wind X force. AVL's printed totals set the full-aircraft body and wind forces and the dimensional moments about the lattice reference. For each strip, FSB forces use its STRP area with q; FSB moments about its quarter chord use q times its STRP area and chord. Shift each strip moment to the lattice reference in body axes before summing. The summed strip forces and shifted moments are checked against the separately printed whole-aircraft values. Trefftz drag uses CDff times qS. Its reported value differs from the near-field wind-axis drag in the printed force vector.

## Native attribution

The refreshed M1 capture-on warm median allocated 35.609 s of its 37.272 s response to AVL, a median share of 95.58%. A diagnostic relink of the original stock objects first timed bundled LAPACK DGETRF plus DGETRS at 10.628 s of 35.51 s, below the first protocol's 50% gate. The installed executable already uses the bundled LAPACK implementation. The historical OpenBLAS experiment supplied context. OpenBLAS did not run under this protocol.

A second diagnostic measured five VELSUM calls at 25.376 s (66.9% of 37.955 s), two VVOR calls at 1.446 s, DGETRF at 10.105 s, DGETRS at 0.638 s and five AERO calls at 0.012 s. Native totals and stability outputs matched stock byte-for-byte. The first version of this diagnostic wrapper dropped VVOR's final argument and produced a singular factor return for the large matrix. That attempt was terminated. The corrected wrapper passed all 18 arguments and the large factor returned info=0.

Only asetup.f, the source unit containing VELSUM, was recompiled for the bounded experiment. It also contains SETUP, GUCALC, GDCALC, MUNGEA, MUNGEB and GAMSUM. The candidate substituted that object in its original link position with the same compiler and options except -O3 in place of -O. Neither compiler command uses CPU-specific flags or relaxed floating-point semantics. The original positions, paths and other objects, libraries, numerical inputs and settings were preserved. The isolated candidate preflight matched stock on B19 trim, B06 trim and the positive asymmetric command. An initial candidate link moved the object to the end of the link command. Its early samples survive as an invalid protocol attempt. The corrected test repeats every pair with the in-position substitution.

## Reproduce the evidence

The direct archive SHA-256 is 8049a7e626ce70a49aad25f52b572b34b3e08f01aae619cff94f274ea12a2932. The compressed manifest records the length and SHA-256 of each extracted file, including original raw native output from every direct case. Identical files within an archive use tar hard links. Extract in a fresh directory. The replay commands require the repository's Python environment and do not start AVL, lifting line, or another solver. [Direct reference archive](avl-evidence.tar.gz) · [Per-file manifest](avl-evidence-manifest.json.gz)

```sh
study=docs/studies/fw-integration/m2
echo "8049a7e626ce70a49aad25f52b572b34b3e08f01aae619cff94f274ea12a2932  $study/avl-evidence.tar.gz" | sha256sum -c
replay=$(mktemp -d)
tar -xzf "$study/avl-evidence.tar.gz" -C "$replay"
PYTHONPATH=src:. python tools/fw_m2_avl_verify.py stock "$replay/first" "$replay/stock" "$replay/archive"
PYTHONPATH=src:. python tools/fw_m2_avl_verify.py preflight "$replay/first" "$replay/stock" "$replay/candidate"
```

The build kit contains the exact installed stock executable, original link objects and source release, corresponding source for the compiled components, Makefiles, build configurations and toolchain versions. Athena Vortex Lattice 3.52 is by Mark Drela and Harold Youngren. The kit includes the full GPL version 2 license text and the original notices. The archived build logs, run bindings and traces use portable substitutes for private home, workspace and scratch paths. Each archive records the pre-redaction archive SHA-256 and the original and distributed SHA-256 of every edited file in its path-redactions.json. These edits preserve numerical evidence and executable identities. The installed build SHA-256 is fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a. The upstream source tar SHA-256 is 0b588ecea9222f5b625d0af0c87ae31daf3cdba1532cf0bbb36f93d6e854849b. Run the candidate build on the recorded WSL toolchain. The candidate binary itself is reproducible from the kit and is experimental.

```sh
build_bin="$replay/build-kit/AVL3.52rel09032025/bin"
chmod u+x "$build_bin/avl"
PATH="$build_bin:$PATH" PYTHONPATH=src:. python tools/fw_m2_avl_build.py "$replay/build-kit" "$replay/relinked" --candidate velsum-o3
```

The relinked stock guard compares every allocated ELF section except the GNU build ID against the pinned installed ELF. The link environment emitted a different GCC comment and build ID. Its numerical code, initialized static data and allocated section addresses and sizes matched. Build metadata binds the changed source file, new object's SHA-256, full compiler and linker arguments, original objects and runtime library identities. The measured candidate SHA-256 is 8db53ade16485d17d084da084bf15ad07f2747cbf1e301df7bfebb4c351c8b17.

## Paired client benchmark

Capture stayed enabled in both arms. Each of the eight requests published all 380 strip rows and returned the bound case to the client. Fresh persistent Python hosts started immediately before their respective cold requests, in 0.049 s for stock and 0.052 s for the candidate. Each request had fresh numerical state. Threads were limited to one and the process tree was constrained to CPUs 0–7. The warm-3 candidate overlapped an M2 integration smoke test on CPUs 16–23 from 20:51:53 UTC through its reply. The cold comparison and first two warm pairs had the same timing direction.

| Request | Arm | Geometry (s) | First loads (s) | Committed reply (s) | Native AVL (s) | Peak tree RSS (GiB) |
|---|---|---:|---:|---:|---:|---:|
| Cold | Stock | 1.747 | 39.180 | 39.468 | 37.211 | 1.539 |
| Cold | Candidate | 1.615 | 41.457 | 41.742 | 39.615 | 1.536 |
| Warm-1 | Stock | 1.009 | 38.972 | 39.319 | 37.715 | 1.542 |
| Warm-1 | Candidate | 1.036 | 40.865 | 41.155 | 39.614 | 1.539 |
| Warm-2 | Candidate | 0.979 | 40.457 | 40.740 | 39.266 | 1.543 |
| Warm-2 | Stock | 0.986 | 37.720 | 38.008 | 36.509 | 1.545 |
| Warm-3 | Stock | 0.947 | 38.573 | 38.868 | 37.412 | 1.545 |
| Warm-3 | Candidate | 0.963 | 40.733 | 41.075 | 39.559 | 1.543 |

The candidate's median warm reply rose 5.68% from 38.868 s (38.008–39.319) to 41.075 s (40.740–41.155). Individual warm pairs added 1.837, 2.733 and 2.208 s. Native AVL rose 5.74% from 37.412 s (36.509–37.715) to 39.559 s (39.266–39.614). Median stock native share was 96.06%. Cleanup took 0.214–0.264 s and publication 0.066–0.079 s. The trace carries queue and binding time, service and client milestones, sampled process-tree utilization, memory pressure and evidence stages. The candidate preserves all checked evidence but increases elapsed time on this slice. The installed build remains the default. Both arms delivered geometry within 10 s and first aerodynamic loads within 60 s. This one-case experiment leaves the complete-routine target unmeasured.

Offline checks recovered all eight committed curves and checksummed raw artifacts. Replay binds each arm to its frozen executable and inputs, compares each committed result with the client reply, checks the exact native command deck and reconstructs the committed physics from its raw outputs. Numerical agreement covered loads, trim, stability and control derivatives, Trefftz drag, strip moments and coverage. The accepted request set used eight native invocations and eight operating points with zero retries and zero lifting-line attempts. Offline replay used zero native invocations. The benchmark archive includes the completed trace, saved runs, exact source and harness snapshot behind the measured package hashes, and the stopped first pairing attempt. Bytecode entries in the measured hash inventory are incidental and the included source matches every other package file hash. [Benchmark evidence archive](avl-benchmark-evidence.tar.gz) · [Per-file manifest](avl-benchmark-evidence-manifest.json.gz) · [Replay result](avl-benchmark-replay.json)

```sh
echo "7e48af791680b75df30ff8bb15cd6d57380831ee875ba93fa505a12de189df2f  $study/avl-benchmark-evidence.tar.gz" | sha256sum -c
paired=$(mktemp -d)
tar -xzf "$study/avl-benchmark-evidence.tar.gz" -C "$paired"
PYTHONPATH=src:. python tools/fw_m2_avl_verify.py pairs "$paired"
```
