# Experimental M1 client and evidence replay

Use the existing Linux or WSL environment with AVL available for a run. The client is an explicit development entry point. It selects one warm-day, forward-battery, expected-mass, power-off cruise case. Fins are included by default. Append `--bare` to change the geometry or `--avl-command` to select a specific executable.

```bash
PYTHONPATH=src:. python -m planeopt.fw_successor_client run DESIGN b19 CATALOG
```

The client prints NDJSON. Geometry includes the uncut surfaces, installed CG, motor station, thrust point and propeller disc, plus the interference and cutout assessment. The provisional loads event shows totals, axes, force closure and the native strip count. The result event carries the published run ID and path. W9 and W10 remain open.

In an interactive terminal, enter `s` to stop dispatch and save validated evidence, or enter `c` or press Ctrl-C to cancel. In automation, `--stop-after SECONDS` and `--cancel-after SECONDS` trigger the corresponding actions. `--time-limit SECONDS` applies a separate request deadline, including time waiting for the lock. A clean stop can produce an incomplete record with omissions. Cancellation removes unpublished work. `--no-capture` runs a numerical timing control without provisional events or native strip and raw artifact capture.

Replay uses only the Python standard library and reads an existing run directory. Copy the complete `DESIGN/runs/RUN_ID` directory to preserve the index, captured inputs and content-addressed objects. Keep the design directory name when relocating. The first command lists the index. The second loads a single page of up to 64 native strips. Repeat with each returned `next_page` to recover the whole array, or use repeated `--field` options to select columns.

```bash
PYTHONPATH=src:. python -m planeopt.fw_successor_client replay DESIGN RUN_ID
PYTHONPATH=src:. python -m planeopt.fw_successor_client replay DESIGN RUN_ID \
  --case warm-forward-expected-cruise-off --curve native-strips --page 0
```

The reader verifies the requested page's compressed bytes against its SHA-256 in the index. The index and other pages remain readable if one page is lost or altered. For a bounded, hash-verified byte excerpt from a native solver output, call `read_successor_raw(design, run_id, case_id, artifact_id, offset=0, length=65536)` in `planeopt.fw_successor_store`.

Benchmark code can call `await submit_successor(design, revision, catalog_dir, evaluating, capture=True, on_event=callback)` in `planeopt.fw_successor_client`. Reuse the evaluation lock between requests. The return contains `result` and `receipt_s`, with seconds from client entry to each event observed by the client. The synchronous callback runs on the caller's event loop.
