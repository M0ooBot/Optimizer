# Solver-free compatibility regression

The planning baseline is `af00dada76fa7b86069274c3127081b4c7b7c4c1`, whose parent is `6608412a2b4af704bde5066227737d0f7b31fdac`. The initial run used the service source in `40d6558ae8a819babb8584b17e1ddfc219c75423`. The repeat used the source with the narrow MCP context correction at `3e594283d891e42560725399fd3b808bad8eab0e`. The corrected `mvp_server.py` has LF-normalized SHA-256 `1bab19917fd3148bcbfd0050b7e8a0bb7a1fb412adad104ca4e24adc2f00a834`. The tested model package fingerprint is `b6e5d4dc96de0f87c4c968325e83f8566c07422a4c94a5ee2cd9e5c2477ef77d`.

| Check | Outcome |
| --- | --- |
| Initial selection | 59 passed and 2 failed in 67.30 s. The in-process legacy parent/child and legacy/M1 rollback tests both failed at `screen_design` before dispatch. Direct `FastMCP.call_tool` supplies a context object without a transport request. The progress wrapper tried to access that request unconditionally. |
| Focused repair check | 3 passed in 30.81 s. Both existing tests passed, and an actual MCP session still received progress for the estimated-roll parent and its direct child. |
| Full repeat | 61 passed in 71.17 s. The exact initial selection completed with no skips. |
| Integrated M9 schedule-only repeat | 61 passed in 73.06 s with no skips at `de3bd999c077e7c7dbba3ab9d10bd3a967fa283a`, the M7 import of `4513094040ea45a9b599a9c9bec1fb7d4f1aaff3`. |

The correction handles the absence of transport context during the lookup and delegates without a progress callback. An existing client progress token still receives progress through the original path. Exceptions from the tool continue to propagate.

## Run the exact selection

Run from the M7 Optimizer checkout in WSL. The commands use the QA virtual environment and low-priority CPU 20. Set `PYTHON` to the same QA interpreter if its location differs.

```bash
PYTHON="$HOME/.venvs/optimizer-fw-qa/bin/python"
export PYTHONPATH=src:.
export TMPDIR="$HOME/fw-m7-coord/tmp"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1 NUMBA_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1

taskset -c 20 nice -n 19 "$PYTHON" -B -m pytest -q -p no:cacheprovider \
  tests/test_fw_sae_regression.py \
  tests/test_mvp_service.py::test_mvp_service_stdio_writes_immutable_evidence \
  tests/test_mvp_service.py::test_comparison_ranks_disjoint_ranges_and_reports_reversals \
  tests/test_mvp_fw_candidate.py::test_verify_finalist_compares_shared_geometry_and_installation \
  tests/test_mvp_screen_service.py::test_parent_child_uses_new_evidence_and_keeps_the_parent_immutable \
  tests/test_fw_successor_compatibility.py::test_mcp_switch_and_rollback_keep_saved_engines_isolated \
  tests/test_fw_successor_compatibility.py::test_python_child_rejects_unsupported_saved_scopes_before_start \
  tests/test_fw_results.py::test_m1_saved_pages_are_exact_scoped_and_independently_verified \
  tests/test_fw_results.py::test_legacy_development_and_investigation_keep_source_state_and_supersession \
  tests/test_fw_results.py::test_saved_m2_vsm_plot_and_peak_keep_unsupported_rows \
  tests/test_fw_successor_store.py \
  tests/test_fw_successor_m2.py \
  tests/test_fw_m3_history.py \
  tests/test_fw_m4_results.py::test_archival_flow5_component_remains_a_standalone_control \
  tests/test_fw_m4_results.py::test_historical_comparison_retains_model_and_only_canonicalizes_binary_path \
  tests/test_fw_m5_priority_replay.py \
  tests/test_fw_m5_schedule.py::test_runtime_alias_proof_rejects_altered_or_incomplete_evidence \
  tests/test_fw_m6_variant.py::test_frozen_tern_compares_exact_edit_and_modeled_tradeoffs \
  tests/test_fw_m6_variant.py::test_read_rejects_other_run_and_verifies_exact_parent_bytes \
  tests/test_objectives.py
```

For the focused repair and progress check, set `PLANEOPT_M7_B19_INPUTS` to the verified M0 snapshot containing `designs/flying-wing-1` and `catalog`. The test runs the experimental scheduler with a simulated numerical pool.

```bash
export PLANEOPT_M7_B19_INPUTS=/path/to/verified/frozen-b19/inputs

taskset -c 20 nice -n 19 "$PYTHON" -B -m pytest -q -p no:cacheprovider \
  tests/test_mvp_screen_service.py::test_parent_child_uses_new_evidence_and_keeps_the_parent_immutable \
  tests/test_fw_successor_compatibility.py::test_mcp_switch_and_rollback_keep_saved_engines_isolated \
  tests/test_fw_routine_experimental_service.py::test_mcp_publishes_runtime_roll_estimate_then_direct_child
```

## Coverage and deliberate exclusions

- The SAE reference exercises unrelated-aircraft verdicts through stdio, criterion renames, and compound requirements. The legacy service tests cover default selection, immutable saved evaluations, lineage and comparison ranking. [SAE controls](../../../../../tests/test_fw_sae_regression.py) · [Legacy service controls](../../../../../tests/test_mvp_service.py)
- The M1 controls cover explicit routing, rollback, incompatible parent rejection, and exact saved pages. The M2–M6 controls cover independent method gaps, VSM pages, historical strip recovery and mission binding, archival flow5 separation, queue and alias replay, and frozen Tern comparison with parent byte verification. [Engine compatibility](../../../../../tests/test_fw_successor_compatibility.py) · [Saved readers](../../../../../tests/test_fw_results.py) · [Tern comparison](../../../../../tests/test_fw_m6_variant.py)
- The full finalist geometry and installation comparison has its existing verification test. The objective registry tests check the reported objective and surrogate ordering. The Pareto entry points have no dedicated test in this checkout. The source identity check below covers both. [Finalist verification](../../../../../tests/test_mvp_fw_candidate.py) · [Objective ordering](../../../../../tests/test_objectives.py)
- The selection excludes real optimization, native solver launches, browser rendering and timing benchmarks. The unmarked native M1 MCP test, M5 real-pool variants, and the separate Git-object-backed M6 archive suite are outside this selection. The M6 Tern fixtures are checked in and read directly. The repository’s default `not solve and not slow` marker filter remains in force. The separate B06 workflow records actual stock execution and rollback. [B06 fault and rollback evidence](b06/faults.md)

## Source scope against the planning baseline

The comparison below is byte-identical at the Git source level. From WSL on a Windows-backed worktree, use `git.exe` if Windows Git created the worktree registration.

```bash
git.exe diff --exit-code af00dada76fa7b86069274c3127081b4c7b7c4c1 -- \
  src/planeopt/solve.py src/planeopt/cli.py src/planeopt/mission.py \
  src/planeopt/mvp_evaluate.py src/planeopt/mvp_candidate.py \
  src/planeopt/mvp_fw_candidate.py src/planeopt/mvp_fw_development.py \
  src/planeopt/mvp_fw_development_catalog.py src/planeopt/mvp_screen_history.py \
  src/planeopt/gui/runindex.py
```

The `evaluate_candidate`, `compare_candidates`, and `verify_finalist_export` MCP tool bodies also match the baseline. `screen_design` and `investigate` retain the `legacy` default and the existing explicitly selected M1 route. The routine engine requires its own explicit selector and configuration. Shared M1 emergency cleanup now waits for discovered descendants to exit. Saved-reader changes add M7 evidence access and preserve the older schema routes tested above.
