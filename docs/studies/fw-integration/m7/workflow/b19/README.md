# Restore the DIRECT run

Use this archive alongside the [original client trace](../../direct/README.md). The five ZIP parts contain the public B19 saved evidence and pinned reader wheel. Absolute operator paths from the original records are preserved. The [manifest](archive/manifest.json) hashes to `f4b0f73341ead16216202f5462a14fe46698889817f77229e93375031ecbf53c`.

From the Optimizer checkout, use Python 3.12 with the reader dependencies and a fresh absolute destination for `RESTORED`.

```sh
A=docs/studies/fw-integration/m7/workflow/b19/archive
python -B "$A/archive-tool.py" verify "$A"
python -B "$A/archive-tool.py" restore "$A" "$RESTORED"
python -B "$A/archive-tool.py" replay "$A" "$RESTORED" --python "$READER_PYTHON"
RUN="$RESTORED/designs/flying-wing-1/runs/fw_routine-0f04552c56704bebb3a7d23a98ee0b60"
sha256sum "$RUN/result.json" "$RUN/scheduler.json"
PYTHONPATH=src:. python -B tools/fw_m7_compare.py b19 "$RUN/result.json" comparison.json
```

Expect `54c154c16288e9915b44bed2d53b7d6aa7ba4b5c7cec7f0156e7cfe507ac0c9d` for the result and `74a593ee5bb69f1e7e06847b06612d6c88c68153c293afbde6d03227e9a2d993` for the scheduler. Regeneration from the result alone excludes the separate client clock. Use the captured receipt for client delivery. See the [historical comparison](../../direct/b19-comparison.md) for case IDs, assumptions and warning details.


## Compare the current direct and reduced screens

Use completed B19 screens for both commands. Set `DIRECT` and `REDUCED` to the client capture directories on the capture host. A restored `result.json` works for either arm when the original absolute receipt path is unavailable.

```sh
PYTHONPATH=src:. python -B tools/fw_m7_compare.py b19 "$REDUCED" b19-reduced-history.json
PYTHONPATH=src:. python -B tools/fw_m7_compare.py b19-current "$DIRECT" "$REDUCED" b19-current-pair.json
```

`b19` compares the supplied M7 screen against both sealed M5 arms. `b19-current` requires matching B19 input hashes, mission declarations and stock AVL executable digests. It reports each case’s evidence status, existing numerical tolerance results, the change in work by method, and terminal estimates and retractions from the bound scheduler. The work and numerical delta signs are reduced minus direct. A saved result alone can provide service times and work, while client delivery targets require the client receipt. The report retains package and resource binding differences and leaves the paired timing and qualification decisions open. [Measured reduced run and historical workload replay](reduced.md) · [Performance trial rules](../../../../../FW_SOLVER_SPEED_TRIALS.md)
