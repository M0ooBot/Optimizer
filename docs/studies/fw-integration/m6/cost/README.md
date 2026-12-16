# M6 saved evidence capture and read costs

The paired B19 replay measured one finned, power-off cruise point per request. Capture added a median 16.3 ms to warm staging and 2.551 MB to saved evidence. Overall warm reply changes ranged from −2.722 to +3.763 s and followed variation in native AVL time. The replay establishes the cost of this one-case capture. Routine mission capture cost and any effect on ranking remain unmeasured. [Frozen protocol](PROTOCOL.md)

See the separate [paired synthetic control](SYNTHETIC-PAIRS.md) for the larger retry and shared-output workload.

## Paired capture

| Sample | Capture | Client geometry (s) | Client aerodynamic (s) | Committed reply (s) | Native AVL (s) | Staging (ms) | Peak tree RSS (GiB) |
|---|---|---:|---:|---:|---:|---:|---:|
| Cold | On | 2.412 | 40.916 | 41.317 | 38.208 | 26.1 | 1.548 |
| Cold | Off | — | — | 38.196 | 35.348 | 7.3 | 1.548 |
| Warm 1 | On | 1.302 | 36.390 | 36.789 | 34.802 | 23.4 | 1.551 |
| Warm 1 | Off | — | — | 39.511 | 37.608 | 12.9 | 1.547 |
| Warm 2 | Off | — | — | 35.492 | 33.745 | 5.9 | 1.551 |
| Warm 2 | On | 1.193 | 38.855 | 39.254 | 37.405 | 22.2 | 1.553 |
| Warm 3 | On | 1.206 | 37.977 | 38.379 | 36.503 | 23.6 | 1.553 |
| Warm 3 | Off | — | — | 38.633 | 36.798 | 6.0 | 1.551 |

Warm median replies were 38.379 s on and 38.633 s off. Paired warm AVL differences were −2.806, +3.659 and −0.294 s. Subtracting each measured native interval leaves paired differences of +84, +103 and +41 ms. Staging cost increased in all three warm pairs by 10.4–17.6 ms, and total publication increased by 16.0–20.4 ms. Cold reply cost was +3.122 s, of which +2.861 s was the difference in native duration. Separate cold-host startup took 55.9 and 64.3 ms.

All on requests met the 10 s geometry and 60 s first-aerodynamic targets. Capture-off intentionally suppressed live events. Internal readiness was measured in both arms. Warm paired geometry readiness differences were +77, −13 and +11 ms. The corresponding aerodynamic readiness differences were −2.693, +3.640 and −0.281 s. [Complete timing trace](measurements.jsonl.gz)

Every request ran one native attempt, produced one operating point and used no retries or lifting-line attempts. Capture-off returned an inconclusive control and saved the exact same force, trim and closure as its partner. At 12 m/s, the measured model output was 9.014245 N of lift and 0.208241 N of AVL drag with 5.89444° incidence and 4.86756° symmetric command. All four captures had six verified pages of 64, 64, 64, 64, 64 and 60 strips, plus 391 verified native references. Each stored 2,480,376 bytes of unique objects and 155,987–156,003 bytes of index. Control indexes took 84,970–84,987 bytes and had no objects. Each saved run retained the same 9,376,450 bytes across 96 hash-bound input files. [Replay checks](replay.json.gz)

The run used Intel Core Ultra 9 285, Linux 6.18.33.2 under WSL2 and Python 3.12.14. Source `5545abde5feb055d6d103c90e1b0941d9c1138e8` used stock AVL 3.52 with the M1 binary hash, one native worker, math threads set to one and CPUs 18–22. The 100 ms process-tree sampler recorded shared pages per process and may miss peaks shorter than its sampling interval. The 2026-12-16 03:28:35–03:33:43 UTC capture overlapped M5 work on CPUs 0–7 and separate tests on CPUs 8–10. One-minute host load sampled 6.52–7.49 and available memory 11.75–13.59 GiB. These host counters cover all CPUs. The compressed trace contains both harness and protocol SHA-256 values, the source inventory, package versions, and per-attempt host samples.

## Saved reads

| Captured run | First plot (ms) | Renderer (ms) | Plot source bytes | Median 64-row read (ms) | Page source bytes |
|---|---:|---:|---:|---:|---:|
| Cold | 478.9 | 456.2 | 214,887 | 1.87 | 165,776 |
| Warm 1 | 75.2 | 70.2 | 214,894 | 1.70 | 165,783 |
| Warm 2 | 78.0 | 72.0 | 214,888 | 1.33 | 165,777 |
| Warm 3 | 102.0 | 87.1 | 214,878 | 1.64 | 165,767 |

Each captured run had one first plot and five repeated page measurements in the same Python process. The first plot included Matplotlib import and font discovery. The renderer returned all 380 plotted rows and replayed the same PNG bytes. No operating-system cache was flushed. The separate instrumented pass proved that every 64-row read opened exactly one index and one compressed object, returned values identical to the native reader and allocated at most 8.88 MB of traced Python memory. Full render opened the index and the six selected curve objects. The inspection process peaked at 103.7 MB RSS. Plotting and page reads used zero solver calls. The process guard and entry-point probe permitted two Fontconfig discovery calls during renderer initialization. Offline measurements used CPUs 15–16, one math thread, Matplotlib 3.11.1 and psutil 7.2.2. Read and instrumentation times are recorded separately in the report.

The synthetic store run retained two distinct outputs of 8,193 rows each, including one retry. A third case linked to the verified attempt and reused its 129 object hashes. Three curve references per page location yielded 387 total references to 258 unique objects. One read returned 64 rows after opening only the 50,471-byte index and a 1,770-byte page. The median of five reads was 0.84 ms. It recovered the 1.2 N outlier at strip 38, which a stride-two display sample skips. The 509,898-byte capture used the production store and synthetic attempt metadata. Recorded attempt counts describe the fixture. The measured reader made zero solver calls. [Synthetic measurements](synthetic.json)

The store checks passed four tests, including an injected ENOSPC during object capture. The six targeted service fault cases passed on the pinned WSL-local source in 9.12 s. They covered ENOSPC during index staging, cancellation of a dummy running worker, and task and scope cancellation on both sides of commit. The earlier Windows-mounted run passed disk and running cancellation and timed out at the four commit gates. The pinned service rerun reached the gates without changing their timeout or test logic. The dummy worker launched no aerodynamic solver.

## Reproduce offline

The [portable trace](measurements.jsonl.gz) preserves all requests and events with 20 exact resolved executable paths replaced by the label `avl`. Its decompressed SHA-256 is `4c2d18086c346d9976f18abe222d433379c9304f165426f93776f50c8cf9b72a`. The [run package](runs.tar.gz) retains both arms and uses the same executable label in saved indexes. Its SHA-256 is `10156867c5f4e923514be3c8fd5dacbe1c69570fe145c239cddcfdbef6b0fc60`. The original measurement sizes in [replay.json.gz](replay.json.gz) include the original path bytes in the indexes. The portable replay checks size against the local copy and keeps native object hashes and input bindings exact.

~~~sh
export PYTHONPATH=src:.
export OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export BLIS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 NUMEXPR_NUM_THREADS=1
bundle=docs/studies/fw-integration/m6/cost
replay_dir=$(mktemp -d)
tar -xzf "$bundle/runs.tar.gz" -C "$replay_dir"
gzip -dc "$bundle/measurements.jsonl.gz" > "$replay_dir/measurements.jsonl"
python -m tools.fw_m6_cost campaign "$replay_dir" > replay-local.json
python -m tools.fw_m6_cost synthetic
python -m pytest -q tests/test_fw_m6_cost.py tests/test_fw_successor_store.py
~~~

On Linux, set `FW_SUCCESSOR_TEST_INPUTS` to the authenticated M1 fixture parent to reproduce service fault tests. Use `test_disk_failure_prevents_publication`, `test_cancellation_interrupts_real_descendants_and_publishes_nothing` and `test_cancel_on_either_side_of_commit` from `tests/test_fw_successor_service.py`.

To repeat the paired native campaign in a fresh output directory, run the [M1 harness](../../../../../tools/fw_successor_benchmark.py) under `taskset -c 18-22` with the explicit `--m6-affinity` flag, the M6 protocol path and the exact source revision. Keep the published trace and replay evidence intact.
