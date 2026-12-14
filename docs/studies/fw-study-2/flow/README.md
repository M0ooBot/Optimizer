# Standalone flow5 reference

The standalone C++ worker and the v7.58 script CLI call the same upstream numerical libraries. The comparison qualifies a reproducible integration boundary for the archived neutral cases. The stock script remains the reference. The archived rectangle is a numerical positive control, and B19 is the frozen uncut bare wing. W7 retains its original comparison and launch-speed basis. W9 stays open. [Protocol](protocol.md)

## Timed replay

All 32 Linux pairs agreed to native text precision, including 160 operating points and their 8,960 strip rows per method. Every timing trial returned all five aircraft operating points at fixed 9.6494354162 m/s. The script and worker each ran 480 independent XFoil jobs across the four timing passes. These are elapsed process times from 64 sequential launches, with four passes and alternating backend order. Cold means first measured invocation with normal caches. The script exports native STL meshes and binary section polars in addition to the common numerical tables. The worker skips those auxiliary formats. Separate input staging and the audit are outside the reported process round trip. [Trial timings, parity and platform provenance](timing-summary.json) · [Cold samples with native CSV and logs](native-timing-samples.zip) · [All Linux reduced states and strips](linux-timing-raw.json.gz) · [Windows replay states and strips](windows-timing-raw.json.gz)

| Case | Script cold s | Script warm median [range] s | Worker cold s | Worker warm median [range] s |
| --- | ---: | ---: | ---: | ---: |
| Rectangle thin | 0.515 | 0.516 [0.415–0.516] | 0.516 | 0.415 [0.415–0.465] |
| Rectangle thick | 1.618 | 1.518 [1.518–1.568] | 1.720 | 1.468 [1.418–1.669] |
| Rectangle thin with XFoil | 9.150 | 8.387 [6.583–8.637] | 10.898 | 8.689 [8.139–10.044] |
| Rectangle thick with XFoil | 4.978 | 4.727 [4.726–4.928] | 6.083 | 4.878 [4.527–5.630] |
| B19 thin | 2.722 | 2.521 [2.270–2.622] | 2.873 | 2.621 [2.320–2.772] |
| B19 thick | 3.775 | 3.775 [3.575–3.775] | 4.429 | 4.277 [3.524–4.327] |
| B19 thin with XFoil | 28.290 | 28.349 [27.693–32.013] | 32.762 | 30.303 [28.797–32.560] |
| B19 thick with XFoil | 30.805 | 30.752 [30.355–34.516] | 31.399 | 31.099 [29.697–32.759] |

The worker offers no B19 speedup in this test. The 13.3% warm-median slowdown on thick inviscid B19 needs explanation before treating this boundary as an optimization. The B19 thin-with-XFoil median was 6.9% slower and the warm ranges overlap. Peak process RSS across the four warm/cold trials fell from 576 to 95 MiB on thin viscous B19 and from 603 to 118 MiB on thick viscous B19. Worker foil jobs allocate and release one XFoil task at a time, while the stock script allocates tasks for all foil and Reynolds pairs before waiting on its thread pool. The longest measured dependency is section polar generation followed by the plane solve. The matrix built once per invocation. There were no retries, adaptive states, CG divisions or viscous-loop iterations in the timing comparison. Native per-angle 2-D iteration counts are unavailable in the released script telemetry. Shared-host timings characterize this component and leave complete-request timing to the independent runtime study.

## Cases and numerical interpretation

At 4°, all 56 strips in each viscous case carry positive profile drag. The B19 thick potential-flow result adds profile drag once and retains its separate native pitching moment and near-field pressure force. Thin and thick surfaces do different aerodynamic work.

| 4° case | Lift N | Drag N | Induced CD | Profile CD | Pitch N m | Strip lift minus far-field lift N |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rectangle thin inviscid | 3.5773 | 0.07407 | 0.005380 | 0 | −0.19027 | +0.005131 |
| Rectangle thick with XFoil | 3.6799 | 0.24320 | 0.005712 | 0.011953 | −0.21686 | +0.005480 |
| B19 thin inviscid | 2.3877 | 0.04409 | 0.003130 | 0 | −0.63568 | +0.003188 |
| B19 thin with XFoil | 2.3877 | 0.20792 | 0.003130 | 0.011632 | −0.63905 | +0.003226 |
| B19 thick inviscid | 2.5767 | 0.05086 | 0.003611 | 0 | −0.70333 | +0.003631 |
| B19 thick with XFoil | 2.5776 | 0.21477 | 0.003613 | 0.011635 | −0.70709 | +0.003655 |

The solver received 47 section angles per foil and Reynolds pair. Ubuntu returned 221/235 for the rectangle thin case, 227/235 for the rectangle thick case and 2,541/2,585 for each B19 viscous case. All expected foil and Reynolds combinations were present and all requested 3-D strip interpolations were covered. The Windows replay repeated the corresponding historical section coverage exactly on all eight archived cases. Its 24 warm runs matched the cold runs. Linux differed from Windows in individual section angles for three cases. Native 3-D coefficients, forces, moments and strips stayed within the frozen tolerances across the platforms. Clamping or a missing 2-D contour, and 3-D strip availability, remain separate coverage checks.

The v7.58 XML reader stores `Max_XFoil_Iterations`, `From_Zero` and `Foil_Panels` values, while the script uses the default 100 iterations, one ascending section range from −8° to 15° and `initGeometry()` for its repanel option. Consequently the archived input coordinates determine the panel discretization. The standalone worker reproduces these effective settings. Each workload uses one mesh and one Type 1 task, and preserves 896 thin or 1,820 thick triangles and the native flat wake. Keep the [archived Windows inputs](../../fw3-issue-28/adapters/flow5-raw.zip) for future parity work.

## Isolation and continuation

The persistent worker resets upstream object tables between requests. It rebuilds the mesh and regenerates section polars for every changed input. A → changed same-size rectangle B → changed B polar → failed B19 → A reproduces the corresponding clean processes. B's tip shift changes the 4° moment from −0.21686 to −0.24953 N m without changing its panel count. Changing Ncrit from 9 to 7 moves B's 4° profile CD from 0.011951 to 0.011834. The failed B19 run uses the archived 481-point coordinates and same-process XFoil settings. It records 55 failed foil initializations and zero supported 3-D operating points. The worker refuses external .plr input, including the deliberately malformed import. A second one-process sequence reproduced A before and after the malformed import. The script and worker report zero aircraft operating points for the malformed import even though both processes exit with code zero, so consumers need to check output coverage and the worker status. The earlier trial with unnamed in-memory polars replaced entries in the global registry and also failed. Naming each foil/Re polar before insertion corrected that failure. [Isolation outcomes](isolation-summary.json) · [Native outputs, failed smoke and continuation replays](native-isolation-evidence.zip)

The flow5 ascending and descending requests keep their submitted order. The standalone plane task executes descending when passed a reversed list. The stock Type 1 script sorts the requested values before execution. The flat-wake viscous-interpolation-only comparison preserves its numerical outputs under either execution order. A stateful solver still requires distinct continuation identities. The pinned 32-strip per half VSM replay gave 2.413378647 N ascending and 2.328930327 N descending at 4°. All 16 points matched clean processes. The study dispatcher used distinct keys derived from each angle history, initial circulation and bound inputs. A key containing only the 4° endpoint aliases the two runs. [Continuation comparison](vsm-path-comparison.json)

## Build and replay

Ubuntu 26.04 on WSL used GCC 15, Qt 6.10.2, the distribution OpenBLAS and OCCT 7.9.2. The build starts from tagged source `498394f34520513bb110a0d7a21c230f97ae943b`, bundled XFoil 6.94 and qmake projects. The Ubuntu patch changes OpenBLAS library and header names and removes one GCC-incompatible warning flag. It applies to a separate source tree. Links against the pinned libraries are recorded alongside the binary hashes. [Ubuntu compatibility patch](ubuntu-build.patch) · [Build packages](build-packages.txt) · [Initial build errors](build-attempt-errors.txt) · [Executable and library hashes](binaries.sha256)

From the repository root in WSL, install qmake6 and Qt development headers, OCCT data exchange, Gmsh, OpenBLAS and LAPACKE development packages, plus CMake and Ninja. Use fresh paths. The build shell caps compilation at three jobs. Numerical trials use one solver and one math-library thread.

```sh
bash tools/fw_study_2/flow/build-wsl.sh /tmp/fw2-flow-review-build
root=/tmp/fw2-flow-review-build
export LD_LIBRARY_PATH="$root/build/flow5-lib:$root/build/flow5-io-lib:$root/build/XFoil-lib"
python3 tools/fw_study_2/flow/replay.py --reference "$root/build/flow5-app/flow5" \
  --worker "$root/worker/fw2_flow5_worker" --output /tmp/fw2-flow-review-timing
python3 tools/fw_study_2/flow/replay.py --reference "$root/build/flow5-app/flow5" \
  --worker "$root/worker/fw2_flow5_worker" --suite isolation --output /tmp/fw2-flow-review-isolation
python3 tools/fw_study_2/flow/analyze.py /tmp/fw2-flow-review-timing /tmp/fw2-flow-review-timing.json
python3 tools/fw_study_2/flow/analyze.py /tmp/fw2-flow-review-isolation /tmp/fw2-flow-review-isolation.json
python3 -m unittest discover -s tools/fw_study_2/flow -p 'test*.py'
```

For the Windows replay pass the official v7.58 `flow5.exe` as `--reference` and omit the worker. For VSM, unpack the pinned [B19 input archive](../../fw3-issue-28/baseline/b19-frozen.tar.gz) and use the [Study 1 environment](../../fw-study-1/replay/) and adapter pin. Point `--bundle` to its B19 geometry directory.

```sh
python tools/fw_study_2/flow/path_replay.py --bundle /tmp/b19-inputs/inputs/designs/flying-wing-1/geometry/b19 \
  --output /tmp/fw2-vsm-review
```

Retain the headless worker for further integration. The comparison verifies solver plumbing, snapshot and failure handling on the archived neutral cases. It supplies no new aerodynamic accuracy claim or power and maneuver verdict. Finned and deflected-control drag, matched-lift trim, quantitative wind-tunnel transfer and physical installation remain separate checks.
