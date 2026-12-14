# Development runtime and hardware replays

This study used the uncut B19 input archive, stock AVL for public development and a separate research executable for the velocity-product experiment. The archived bare-wing first-section W7 estimate remains 9.0540 m/s and fails its 8 m/s requirement. Launch speed retains its 1.2 multiplier. The same estimate admits 12 m/s cruise under the fixed-speed guard. W9 stays open pending final CAD, including the installed 15 mm disc clearance. [Frozen protocol](protocol.md)

The host was a Windows desktop with an Intel Core Ultra 9 285, 24 WSL logical CPUs and a GeForce RTX 5070 shared with the desktop. Windows reported Balanced power mode and NVIDIA driver 610.60. Research builds used FP64 throughout. Affinity, worker budget, process startup and opportunistic host load were recorded per suite. Current public B19 used CPUs 0–7, custom mode, stock AVL, and one native math thread per process. The official progressive comparison uses the same settings. Measured times include queueing, snapshot, calculations, cleanup and receipt of the completed MCP response. Cold starts a fresh server and warm refers to subsequent requests on the same server. The operating-system page cache remained in normal use. Input CAD export preceded the measurement.

## Current public development

| Process state | Client round trip, s | AVL session attempts | Fresh AVL fallback attempts | Lifting-line attempts |
|---|---:|---:|---:|---:|
| Cold | 251.75 | 14 | 0 | 5 |
| Warm 1 | 315.25 | 14 | 5 | 5 |
| Warm 2 | 257.40 | 14 | 0 | 5 |
| Warm 3 | 243.85 | 14 | 0 | 5 |

Warm median was 257.40 s, with a range of 243.85–315.25 s. The 315.25 s trial finished with the same evidence as the others. The request time limit was unset. All four returned the same nine measured CG stations and the same numerical evidence at the declared tolerances. The nine station assessments remained unresolved under the retained W2/W3 evidence and band rules. The public endpoint returned aerodynamic evidence with the final reply, so every first-evidence receipt exceeded 60 s. The cold critical chain was warm W7 (135.68 s), power-off cruise (38.64 s) and powered cruise (70.25 s). Peak observed process-tree RSS ranged from 8,780 to 14,526 MiB. These sums include shared pages. The solver-call evidence counts fresh and warm native attempts. Stock AVL iteration and matrix rebuild telemetry is unavailable in the unchanged public service. [Public timing audit](development-public.json) · [Raw public and pilot requests](development-public-and-pilot-raw.tar.gz)

## Progressive development

The experimental MCP server dispatched B19's fixed 12 m/s warm forward OFF trim before the W7 guard, then used its result as the existing powered-cruise seed. Independent CG station work stayed ready. Final cruise and CG evidence retained the existing same-request guard, and the exact warm expected nominal CG sample reused the OFF result. The original stock block ran first and this block followed on the same CPUs 0–7. They share the same frozen inputs and CPU budget. The shared host load and block order limit attribution of elapsed-time changes to scheduling alone.

| Process state | Geometry and mass receipt, s | First provisional aerodynamic receipt, s | W7 receipt, s | Final reply, s |
|---|---:|---:|---:|---:|
| Cold | 3.81 | 41.60 | 132.26 | 206.40 |
| Warm 1 | 3.59 | 39.25 | 135.16 | 209.22 |
| Warm 2 | 3.46 | 41.18 | 127.61 | 204.35 |
| Warm 3 | 3.20 | 40.53 | 127.56 | 209.01 |

The first observations were 12 m/s, warm expected, power-off results with actual CG, trim and static-margin evidence and a stock AVL method identifier. Warm 3 returned powered cruise provisionally at 113.71 s. In the other three requests powered cruise followed the W7 guard. All four first aerodynamic observations met 60 s. W7 met 150 s and governed when the earlier trim and CG data became admissible. Guarded CG and stability evidence came after 90 s in every trial. All complete progressive replies were within the 180–300 s development interval. Server initialization took 4.71 s for the progressive block and 9.09 s for the public block before client submission.

Warm median fell 48.39 s, or 18.8%, from 257.40 s to 209.01 s (204.35–209.22 s). The longest task chain moved to warm W7 → power-off launch trim → signed roll probe. Peak summed process-tree RSS was 9,782–12,368 MiB. All four runs completed 14 stock AVL session attempts and five lifting-line attempts. They used the same 25 final task identities as the public request plus two explicit fixed-speed calculation nodes. The new nodes account for the work delivered through the existing guarded trim identities. Neither node added a physical state to the matched numerical roster. The complete outputs, outcomes, case coverage, W7 and W9 matched the current public evidence at the declared tolerances. Retain original guards and test client-visible early work for adoption. [Matched progressive audit](development-progressive.json) · [Client and server evidence archive](development-progressive-raw.tar.gz)

### Concurrent memory pilot

The different-affinity pilot on CPUs 8–15 shared the host with the public block and other study work. It delivered a fixed-speed OFF result and marked it superseded because the warm W7 branch lacked memory under the existing admission policy. The estimated reservation was 5,523 MiB and the pilot observed 2,122 MiB available after the reserve. The first reply was atomically saved at 468.66 s with unavailable W7 and retained observations. A second submission was interrupted immediately after the first record was copied, before a second publication. The matched driver also gates newly ready speculative jobs if the guard is already known to be invalid. The pilot differs in both resource conditions and coverage. [Pilot timing and parity audit](development-progressive-pilot.json)

### Common direct workload

A separate current production MCP request explicitly selected warm expected W7, forward 12 m/s power-off and powered trim, and the existing nine-station CG grid. The server validated the cold stock parent's input and solver bindings, recalculated all selected evidence, and assigned the W7 guard to the new saved run. The request finished in 241.61 s and required 11 stock AVL and five lifting-line calls in 12 completed tasks. The warm W7 → OFF → ON direct chain remained the last dependency. Fresh final records matched the common public numerical evidence. The full development screen also runs 13 separate tasks for geometry, packaging, Reynolds checks, launch static performance and speed, launch OFF and signed roll probes, cruise interpretations and local control travel. Those outputs and their request-level timings stay in the public and progressive blocks. Full verification was outside these replays. [Scoped control audit](development-direct.json) · [Raw scoped control](development-direct-raw.tar.gz)

## CPU and GPU velocity products

The timed replay used a 2,280-vortex attached B19 deck, six prescribed angles, one AVL worker and one independent CPU worker generating real XFOIL polar curves. The same AVL build used four BLAS threads for CPU factorization and switched only its two velocity products to cuBLAS in the GPU arm. Cold and all three warm rounds alternated order. Each timing includes native process startup and exit, input identity checks, transfers, synchronization, extraction and result publication. There is fresh AVL state in every request. Solver identity and the source deck digests are bound in the evidence. [Replay inputs](replay-inputs.json) · [Raw logs including failed outputs](hardware-raw.tar.gz)

| Independent work | Optimized CPU cold, s | GPU cold, s | Optimized CPU warm median and range, s | GPU warm median and range, s |
|---|---:|---:|---:|---:|
| Nine polars, CPUs 8–15 | 1.860 | 1.962 | 1.215 (1.202–1.241) | 1.633 (1.607–1.700) |
| Fifteen polars, CPUs 8–15 | 2.511 | 1.748 | 1.950 (1.830–2.337) | 1.693 (1.671–1.735) |
| Fifteen polars, CPUs 0–7 confirmation | 1.966 | 1.541 | 1.302 (1.281–1.312) | 1.462 (1.453–1.472) |

The nine-polar block completed all 54 polar outputs, and the fifteen-polar block completed all 90. Each produced the same native AVL forces, stability derivatives and convergence across backends. The first paired block used an Ubuntu XFOIL binary that trapped with SIGFPE and produced no accepted polar outputs. The source-built XFOIL 6.99 used by the profile study resolved the infrastructure failure and both modes reran with identical solver inputs. Only the source-built results appear in the timing table. [Failed polar block](hardware-failed-polar.json) · [Nine-polar block](hardware-nine-polars.json) · [Fifteen-polar block](hardware-fifteen-polars.json)

For the nine-polar workload GPU use added 0.417 s (34.4%) to the warm median. The XFOIL worker finished before the first GPU product window in all four GPU trials. With fifteen polars on CPUs 8–15, synchronized GPU product windows overlapped required XFOIL case windows for 0.139–0.173 s per GPU request. Median warm round trip fell 0.257 s (13.2%) in this block. The extended workload had an XFOIL case time of roughly 1.53–1.95 s. The GPU warmed response produced first native lift later in two of the three paired repetitions. CPU-only completion tracked XFOIL in two of three warm repeats, and GPU completion tracked AVL in all three.

The same fifteen-polar test on CPUs 0–7 used the slots released after the development and direct calls. The GPU median increased by 0.159 s (12.2%) against CPU even with 0.131–0.148 s of device and XFOIL case-window overlap. The matched numerical evidence again included 90 polar points, six AVL states, seven AVL Newton iterations and 925 XFOIL viscous iteration rows per request. CPU delivered first native lift at about 0.70 s in each warm confirmation, and GPU at about 1.05 s. The overlap metric uses device submission to synchronization and whole XFOIL case windows, including CPU launches, file work and parsing. Actual CPU and GPU execution overlap within those windows is unprofiled. The first CPU cold request also encountered the shared Python worker's one-time imports. Warm intervals provide the comparable throughput measurements across the two affinity sets. [0–7 confirmation audit](hardware-fifteen-polars-confirmation.json) · [Raw confirmation](hardware-confirmation-raw.tar.gz)

Each GPU request uploaded 249,523,200 bytes of velocity matrices once, uploaded 2,134,080 bytes of circulation inputs and downloaded 12,804,480 bytes of products. Each arm performed 26 velocity products across six solves and seven Newton iterations, with one influence-system factorization. A GPU request's observed process-tree RSS was about 1,129–1,139 MiB warm, and the corresponding CPU runs were roughly 724–734 MiB. Total observed GPU memory was a system measurement including the desktop. It peaked between 3,075 and 3,298 MiB across the recorded hardware GPU runs. The CPU-only system measurements and instrumented transfers give the context for those totals.

Persistent A→B→A kept the same vortex dimensions while changing outer-section incidence. The reopened A matched fresh stock at full printed force and stability precision, and the instrumented GPU generations advanced 2→4→6 with a matrix upload each time. A prescribed CL of 50 failed in a separate A→failure→A process and wrote no forces or derivatives for its failed state. The following A matched the fresh reference. These controls exercise one physically unachievable trim and one equal-size shape change. The complete public B19 GPU path remains untested. It would require a single-device work queue with a complete repeated parity check. Based on the isolated comparisons, retain the CPU backend. [Matrix and failure replay audit](hardware-recovery.json)

## Replay

Use the bound repository package, Python 3.12, the `mcp` and `cad` extras, and stock AVL on the path. For the isolated backend experiment use the MIT AVL 3.52 archive and the staged OpenBLAS library named in the [build provenance](hardware-build.json). Install cuBLAS 12.8.4.1 into a temporary package directory and expose its library directory together with `/usr/lib/wsl/lib` to both modes. Use the verified source-built XFOIL 6.99. Set the outer-process native math limits to one.

```sh
export PYTHONPATH="$PWD/src:$PWD"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m tools.fw_study_2.runtime.build_avl "$avl_source" "$build" "$openblas"
python -m tools.fw_study_2.runtime.replay prepare docs/studies/fw3-issue-28/baseline/p06-raw.tar.gz "$decks"
LD_LIBRARY_PATH="$cuda_libraries" taskset -c 8-15 python -m tools.fw_study_2.runtime.replay suite \
  "$build/avl-study2" "$xfoil" "$decks" "$nine_polars"
LD_LIBRARY_PATH="$cuda_libraries" taskset -c 8-15 python -m tools.fw_study_2.runtime.replay suite \
  "$build/avl-study2" "$xfoil" "$decks" "$fifteen_polars" --extended-polars
LD_LIBRARY_PATH="$cuda_libraries" taskset -c 0-7 python -m tools.fw_study_2.runtime.replay recovery \
  "$build/avl-study2" "$stock_avl" "$decks" "$matrix_check"
```

Extract the pinned B19 archive twice into fresh Linux directories. Each directory contains an `inputs` subdirectory. Use separate output paths and the same CPU set. Follow the protocol for independent supplemental timings. Run the audit on each evidence directory to reproduce the tables and compare matched numerical evidence.

```sh
taskset -c 0-7 python -m tools.fw_study_2.runtime.development "$public/inputs" "$public_evidence"
taskset -c 0-7 python -m tools.fw_study_2.runtime.development "$progressive/inputs" "$progressive_evidence" --progressive
taskset -c 0-7 python -m tools.fw_study_2.runtime.development "$public/inputs" "$direct_evidence" \
  --repeats 1 --direct-parent "$public_parent_run_id"
python -m tools.fw_study_2.runtime.audit replay "$fifteen_polars" "$hardware_summary"
python -m tools.fw_study_2.runtime.audit recovery "$matrix_check" "$matrix_summary"
python -m tools.fw_study_2.runtime.audit development "$progressive_evidence" "$screen_summary" \
  --baseline "$public_evidence/trial-1.json"
```
