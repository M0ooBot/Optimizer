# M5 B19 campaign

Follow the [M4 campaign conditions](../m4/campaign-protocol.md) and [frozen reduction protocol](../m4/reduction-protocol.md). Use the exact 147-row B19 fixture, 12 chordwise panels, stock AVL 3.52 with a fresh process per operating point, the VSM sweep and pinned flow5 worker. Run one request at a time on CPUs 0–7 with five workers and one math thread per library. The armed reductions are local powered prediction and selective roll together. Grid and variation reductions stay disabled. Keep CFD outside routine dispatch and note concurrent host activity separately.

The experimental queue runs direct and combined settings. The phase-order control runs combined settings. Use a fresh service for each arm's cold request and retain each service for three warm requests. The cold and second warm rounds run queue direct, queue combined, then phase combined. The first and third warm rounds reverse that order. Each request creates isolated work, processes and evidence. Only eligible reuse within a request is part of the comparison.

Use a shared 12,288 MiB request budget. The AVL reservation accounts for the measured stock native peak above 1,217,000 KiB per process and the accompanying Python context. Charge active reservations and sampled idle context memory to the same budget. The phase-order control uses the same worker pool and allowance as the ready queue.

Run from the timed checkout using the frozen Python environment and suitable scratch storage.

```sh
python -m tools.fw_m5_benchmark compare --inputs "$fixture" --avl "$avl" \
  --flow5-worker "$flow5" --memory-mib 12288 --output "$campaign"
```

Resume with the same command and `--resume`. The manifest freezes source, protocol, hardware and affinity, runtime, Python dependencies, fixture, solver binaries, worker resources and schedule. An interrupted sample keeps its original files under an interrupted label. When a warm service restarts, it completes a separate conditioning request outside the timing sample. Each valid request runs until committed delivery.

The clock starts at submission and ends at client receipt after cleanup and evidence publication. Service startup and provenance packaging are tracked separately. Use the client event log to time bound geometry, first useful aerodynamics, provisional CG with both endpoints, complete CG and cruise stability, and preliminary low speed. Record each receipt, cold and warm distributions, resource and native costs, and elapsed time beyond the observation targets. A missed target does not time out a valid request.

Replay each sample with `python -m tools.fw_m5_benchmark replay "$sample"`. This verifies the committed result and M4 evidence contract without solver calls. Recreate the comparison tables and solver-free per-case audits with `python -m tools.fw_m5_benchmark analyze "$campaign"`. Review reduction effects against queue direct and scheduling effects against phase combined separately. Apply all M4 numerical, coverage and decision gates, including all seven held-out cases. Preserve native and dense evidence, the archived M0–M4 controls and open CFD discrepancies.

The queue starts the power-off references at the two launch speeds in opening slots 3 and 4 because the frozen seeded methods depend on those results. Both full-thrust branches become eligible as soon as their respective references return. The independent sweep starts in slot 5 and the distinct aft grid endpoint takes the first available worker. Direct roll waits for the common travel basis while provisional estimates may be superseded.

Seal the complete raw evidence directory with `python -m tools.fw_m5_benchmark seal "$campaign"`. Keep the directory contents with `archive.json` and record the SHA-256 of that manifest with the results. Confirm the files with `python -m tools.fw_m5_benchmark verify-archive "$campaign"`. The inventory includes completed conditioning requests. Interrupted directories remain locally available for investigation.
