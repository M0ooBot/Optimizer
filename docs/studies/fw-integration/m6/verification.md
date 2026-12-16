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
