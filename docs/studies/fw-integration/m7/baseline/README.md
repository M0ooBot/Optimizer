# M7 entry audit

On 2026-12-16 at 07:48–07:49 UTC, session A ran the public audit on the unchanged planning checkout `af00dada76fa7b86069274c3127081b4c7b7c4c1`. Its only parent is M6 `6608412a2b4af704bde5066227737d0f7b31fdac`. No native calculation ran. Use that planning revision for this replay because the audit verifies the original source hashes.

```sh
python3 -B -S -m tools.fw_m5_followup_manifest
python3 -B -S docs/studies/fw_m8_baseline_audit.py > audit.json
sha256sum audit.json
```

The first command verified all 56 files. Under Ubuntu on WSL with Python 3.14.4 the [audit output](audit.json.gz) has SHA-256 `a412e3d153a9444f324f2ae49e909686560c10f84ff318883b12b42a42225cff` after decompression. It includes the nine normalized input hashes.

- All 16 historical requests represent one mission. Each has 38 positive-thrust records whose nested aerodynamic inputs show power off and zero thrust. Of those, 34 have supported results. Read installed propulsion from the integrated state. Preserve the separate inviscid inputs. The discrepancy by itself cannot establish a force error.
- At 89.99° both planning paths accept the climb limit. At 90° the old planner accepts the declaration while the roster marks both primary steady cases invalid. At 90.01° the planner rejects it.
- A duplicate day and mass passes the old planner and fails the roster. A duplicate placement fails the planner but reaches a 147-row roster. Both require validation before indexing.

These are regression controls. The historical answers provide no independent score for a new design.

## Planning inputs

Git blob hashes at the planning commit, reproducible with `git ls-tree af00dada -- docs/FW_*.md`.

| Specification | Git blob |
| --- | --- |
| [Parallel plan](../../../../FW_SOLVER_PARALLEL_PLAN.md) | `75ca822e47be9821d679c759b2a04d3f285f1ad4` |
| [Integration](../../../../FW_SOLVER_INTEGRATION.md) | `c1f3212c918fbe3930d3d57cb792c0e7c1434c53` |
| [Implementation](../../../../FW_SOLVER_IMPLEMENTATION.md) | `f64739148f5925809bbfd7071ee03a1bdc3a5d42` |
| [Routine execution](../../../../FW_ROUTINE_EXECUTION.md) | `ba88d527772b7eba245e7a702a5448d01f2c5e8e` |
| [Results](../../../../FW_RESULTS_AND_DIAGNOSTICS.md) | `9adc6707e7098978cf4f0e85773d9924503c9a1f` |
| [Independent evaluation](../../../../FW_SOLVER_GENERALIZATION.md) | `6a737c1d60d39378e0068378e807d53be93c476f` |
| [Performance](../../../../FW_SOLVER_SPEED_TRIALS.md) | `c8af783b6e24775e28ae225936f5487e2403560d` |
