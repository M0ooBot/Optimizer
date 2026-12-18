# Regression record

All tests below ran on the designer's device with Python 3.12.14. For Linux runs, use WSL2, offscreen Qt, an isolated temporary directory on the Linux filesystem, the project dependency environment, and `src`, the root and the VSM dependency directory on `PYTHONPATH`. Set native math libraries to one thread. Extract source from the stated Git revision with LF line endings. Preserve the repository history for the Git-backed B19 archive tests. Use the [M0 B19 inputs](../m0/fixtures.md) with `FW_SUCCESSOR_TEST_INPUTS` set to the authenticated input directory and `PLANEOPT_M1_B19_DESIGN` to its `designs/flying-wing-1` subdirectory. Test counts overlap.

| Revision | Check | Result |
|---|---|---|
| `72b69008` | Windows, `python -m tools.fw_m5_manifest` | 105 sealed files verified. |
| `f2e2f5c9` | Windows, M4 CFD replay, stability, diagnostic views and M5 publication faults | 31 passed. Eight Qt and one Linux-only case skipped. |
| `f2e2f5c9` | WSL, M4 stability, diagnostic views and M5 publication faults | 35 passed, including the nine platform/dependency cases. |
| `3fe84058` | WSL CPUs 21–22, successor native, service and M2 service | 59 passed in 240.43 s. Both Windows-only status tests skipped. Real finned and bare B19 and the service publication checks used stock AVL. |
| `407503bd` | Windows, `tests/test_fw_successor_native.py -k windows` | Both termination-status checks passed. |
| `725cc905` | First legacy compatibility run on WSL CPU 23 | 268 passed, 10 failed, 12 skipped, one deselected. The first setup attempt lacked the bundle schema. The executed suite included it. |
| `407503bd` | WSL CPUs 8–10, all scheduling, screen runtime and server lifecycle tests plus the service stdio tool inventory | 76 passed in 135.92 s. This covered all failures and skips above. |
| `7a10542f` | WSL CPUs 8–10, complete legacy compatibility suite including SAE, scheduling and aerodynamic regressions | **290 passed**, one deselected in 255.83 s. |
| `7a10542f` | WSL CPU 17, real MCP successor screen and child investigation | Four passed and one assertion failed because the native run also returned elapsed time and trim iterations. The six expected counters matched. |
| `a6a77f68` | Same live MCP suite on CPU 17, exact counters plus positive native telemetry | **Five passed** in 86.29 s. The compatible duplicate selection dispatched one new trim. Both 380-row arrays matched. Invalid, foreign and stale selections caused no additional dispatch. Parent bytes were unchanged. |
| `a6a77f68` | WSL CPUs 18–22, combined M3 through M6, reader and successor regression | **456 passed**, two Windows termination cases skipped in 354.40 s. The two Windows cases passed separately above. The initial staging lacked study files and yielded 31 collection errors and 41 failures. Restoring the study tree and Git history resolved these without code changes. |
| `adc2f241` | WSL CPU 20, service and client compatibility after independent review | 23 passed with one native test excluded from the solver-free check. Changed parents, callback edits, queued selection mutation and capture-disabled evidence covered. |
| `cedbf45f` with the reader updates | Windows, distribution, archive and saved-reader checks | 83 passed. The controls include invalid matched conditions, strip and fin gaps and exact native matches. |
| `2506ade5` | Windows Python with `-S`, ready-made historical archive, no site packages | Read 4,544 stations in 18 pages with only the standard library and project code. The matched summary returned 28.94389094 percentage points. Rechecked all 105 M5 sealed files separately. |
| [Plane UI `09c9312`](https://github.com/M0ooBot/Plane-UI/commit/09c931287f9612864bd8ca75499f3a6182c7d264) | WSL CPU 18, actual B19, M1, M2, index-only M3, complete and detached M5 | **20 passed** in 27.27 s. The earlier UI at `c9be0f6` had three failures against the stricter comparison and missing-file reader. The revised comparison fixture uses physical conditions. Detaching two partitions added 714 missing entries, retained the two flow5 warnings and removed the unavailable curves. |
| `df42679a` | WSL, Plane UI with the stricter dense observation check | 18 passed and two failed. Absent evidence partitions incorrectly disabled independent index warnings. Reader `aa85e255` now distinguishes an absent partition from contradictory evidence. |
| [Plane UI `74ce839`](https://github.com/M0ooBot/Plane-UI/commit/74ce839f89933338de98eea7414c026a97354d01) and Optimizer `966693d1` | WSL CPU 17, five viewer, import and evaluation test modules | **23 passed** in 39.61 s. Checks include the actual M1 comparison shape and omission, the bare M2 planform with installed fin data present, verified point export, active axes, both missing and corrupt evidence, and intentional parent changes. The controlled shape fixture uses a temporary FW1 record. Foreign Tern imports remain blocked in the FW1 UI. |
| `966693d1` | WSL combined suite | 601 passed, three Windows-only cases skipped and one failed. The allowlist test compared a symbolic link with its resolved path. All 19 variant tests passed on the same linked study layout after the test-only adjustment at `a25e429e`. |
| `966693d1` | WSL CPUs 8–10, legacy compatibility suite after review | **290 passed**, one deselected in 255.82 s. |
| `59e27899` | Clean LF extraction with a disposable bare object store, WSL CPUs 18–22, M3–M6, saved reader and successor | **602 passed** in 372.52 s, three Windows-only cases skipped. All three passed on Windows with `tests/test_fw_successor_native.py tests/test_fw_m6_manifest.py -k 'windows or junction'`. |
| `8d0049cf` | Focused reader checks | 40 passed. Removing a complete evidence entry or its whole inventory retained independently bound flow5 warnings and withheld unverifiable curves. Reuse checked the original case. |
| [Plane UI `ab64350`](https://github.com/M0ooBot/Plane-UI/commit/ab64350cd9e9277579e2417f2d2068f5659f8c9e) and Optimizer `8d0049cf` | WSL CPU 17, five viewer, import and evaluation test modules | **23 passed** in 40.27 s, including a delayed comparison response and unavailable parent. The selected point and its export stayed readable. |
| `5222f2a1` | After integrating the sealed campaign, Windows M5 follow-up inventory, all M6 modules and saved reader | **162 passed**, three symlink controls skipped because Windows denied creation. All three passed on WSL. The follow-up inventory verified 56 files and the original inventory verified all 105. |

Nine first-run failures involved a test expecting spawned workers and CG reservations on a host restricted to one CPU. Their assertions passed unchanged with three CPUs. The other failure compared the exact MCP inventory with a list that omitted the earlier mission stability tool and the eight new reads. The revised test checks all 17 names. Platform skips, unsupported parallelism and missing study inputs do not count as passes.

## Commands

Run the entry controls from the Optimizer root. In WSL, use a Linux filesystem staging directory for the native service cases. The archive tests can use the original Git worktree.

~~~sh
python -m tools.fw_m5_manifest
python -m pytest -q tests/test_fw_m4_cfd_replay.py tests/test_fw_m4_stability.py tests/test_fw_m4_diagnostic_views.py tests/test_fw_m5_publication_faults.py
python -m pytest -q tests/test_fw_successor_native.py tests/test_fw_successor_service.py tests/test_fw_successor_m2_service.py
python -m pytest -q tests/test_fw_successor_compatibility.py
python -m pytest -q tests/test_fw_results.py tests/test_fw_m6_archive.py tests/test_fw_m6_cost.py
python -m pytest -p no:cacheprovider -q tests/test_fw_m[345]*.py tests/test_fw_m6*.py tests/test_fw_results.py tests/test_fw_successor*.py
~~~

Use at least three available CPUs for the legacy compatibility suite. Run separately from successor timing. The project's excluded long optimization test remains excluded.

~~~sh
python -m pytest -q tests/test_mvp_service.py tests/test_fw_sae_regression.py tests/test_mvp_aero.py tests/test_mvp_fw_service.py tests/test_mvp_screen_service.py tests/test_mvp_server_lifecycle.py tests/test_mvp_fw_development.py tests/test_mvp_fw_study_schedule.py tests/test_mvp_screen_runtime.py tests/test_mvp_fw_screen.py tests/test_mvp_mission.py tests/test_mvp_models.py tests/test_mvp_flight.py tests/test_mvp_controls.py tests/test_mvp_power.py
~~~

The M5 follow-up began its eight-core campaign at 22:25:04 Toronto on 15 December. It ran on 0–7. M6 used 8–10 for the legacy repeats, 17 for successor investigations and 18–22 for the sequential capture pairs. Other development checks ran intermittently on spare CPUs. The measurements describe a shared machine.

For the legacy suite, run from an extracted source tree with `GIT_DIR`, `GIT_INDEX_FILE` and `GIT_WORK_TREE` unset. One test initializes a disposable repository and creates a fixture commit. The first post-review attempt inherited a history path and wrote the fixture to the local planning branch. The attempt was stopped after 43 passes and one failure. The erroneous configuration and local commit were reversed. The original planning branch and its remote matched at `bddcbb05`, the staging area was empty, and tracked source contents matched the original. The independent rerun above used normal repository discovery. Use a separate, disposable Git object store for read-only historical fixture tests.

## Review findings

Independent code review found stale parent checks before an event callback, mutable selection lists during a lock wait, cross-case evidence substitutions and overlays based on insufficient conditions. Preserve the original review artifacts, including the [incomplete concurrent trace](review/D-first.trace.txt). Rejection and availability are separate checks. Invalid evidence must not generate a curve or recommendation, and a problem in one partition must leave independent evidence accessible. See the [diagnostic acceptance record](acceptance.md) for the client checks and the [review log](review/README.md) for the blind exercises.

## Release verification

The [M5 follow-up verification record](../m5-follow-up/verification.md) at `d678ae84` includes 16 original checks and 16 portable replays. The [release index](../m5-follow-up/release/release.json) SHA-256 is `ffdbb153846739cc2ee0a46aaf8c759a104304810558ecffb4cce3f24fe6647c` across 34 chunks. The M6 review independently confirmed that all 12 comparison records passed the six exact checks, each reviewed seven held-out cases, each retained 106 native attempts on both sides, and no case discrepancies or numerical disagreements were listed. The nominal original used in the pressure comparison has the same result digest as the published campaign's cold stock entry.

Run from the Optimizer repository root with Python 3.12, `src` and the checkout on the Python path. Verify the companion revision independently in Plane UI using `git rev-parse HEAD`. Its recorded SHA identifies the reviewed Git tree. The Optimizer inventory does not inspect a separate working copy.

~~~sh
python -m tools.fw_m5_manifest
python -m tools.fw_m5_followup_manifest
python -m tools.fw_m6_manifest --ui-revision ab64350cd9e9277579e2417f2d2068f5659f8c9e
python -m tools.fw_m6_cfd_handoff --verify
python -m tools.fw_m6_tern
python -m tools.fw_m6_pressure verify docs/studies/fw-integration/m6/performance/release
~~~

The M6 inventory binds study artifacts, reader and replay sources, the M5 evidence pins and the companion commit. Ordinary documentation and source text use LF-normalized hashes. Byte-bound JSON inputs, pressure index and binary archives use exact hashes. The archive member index is checked separately from the complete numerical replay. See the [paired campaign replay commands](../m5-follow-up/manifest.md) and the [standalone pressure replay](performance/README.md#reproduce-without-launching-a-solver). Keep this inventory immutable and record any later review in a successor version.
