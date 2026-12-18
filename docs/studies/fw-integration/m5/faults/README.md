# M5 worker and deadline controls

A 38-second B19 request started two stock AVL 3.52 processes for forward and aft power-off cruise. Both exited and produced case observations approximately 36.86 seconds after geometry was emitted. Two more AVL processes started, the request deadline interrupted them, and the pool reaped its process groups. The request directory contained no committed result. The recorded physical inputs, process start times, native counts and settlement order are in the [deadline trace](b19-queue-deadline.json).

The captured run used d8707525, two retained workers and a 2,560 MiB planning cap from the original smoke. Later M5 commits increased the AVL reservation based on measured native RSS. The current replay uses a 4,096 MiB cap for the same two-worker opening.

```bash
export PYTHONPATH=src:.:/tmp/fw-m2-vsm-deps
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
export TMPDIR="$HOME/fw-m5-runtime-tmp"
mkdir -p "$TMPDIR"
python -m tools.fw_m5_deadline_smoke \
  --inputs /tmp/fw-m0-b19/inputs --avl "$HOME/.local/bin/avl" \
  --output "$TMPDIR/b19-deadline-replay" --workers 2 --memory-mib 4096 --deadline 38
```

| Control | Evidence |
| --- | --- |
| Fresh and retained worker lifecycle | Real Linux subprocess tests check distinct process identities in fresh mode and retained identity across jobs when the budget permits. |
| Deadline and cancellation | Tests start a real native descendant, interrupt its request and check that its process entry is gone before returning. The B19 smoke tested native stock AVL under concurrent cutoff and recorded completed and interrupted work. |
| Process crash | A worker exits with code 37. The parent rejects the failed request and does not admit its queued successor. |
| Single, concurrent and memory-constrained admission | Pool tests exercise one CPU slot, two concurrent slots and two slots constrained to one active reservation. A full-capacity dispatch evicts an idle retained context. Another test controls host memory measurements to distinguish impossible jobs from temporary pressure. |
| Reverse and delayed completion | Scheduler tests reverse real process or fake numerical completion order and compare the settled report and flow5 selection. |
| CG and exact reuse | The native smoke changes the reference between forward and aft cruise, showing distinct stock processes and lattice hashes. The ready-queue test verifies an exact forward-grid alias uses the completed forward cruise evidence. |
| Retry charging and session policy | VSM tests exercise retry and Reynolds-refresh charges under the same finite per-angle budget. The timed route enables no automatic AVL retry and rejects stock AVL process reuse whenever M5 attempt tracing is active. |
| Same-size geometry and changed polar | The standalone native-control matrix below implements these qualification controls. All four layouts completed and agreed for each physical case. |

The standalone matrix compares stock observations from fresh serial, retained reverse-order, retained concurrent and memory-constrained requests. It compares case digests after removing profile wall timings, checks fresh stock process identity for every operating point, and verifies that the same-size mesh change, different CG and different lookup policy independently alter their identified inputs.

```bash
taskset -c 12-19 python -m tools.fw_m5_native_controls \
  --inputs /tmp/fw-m0-b19/inputs --avl "$HOME/.local/bin/avl" \
  --output "$TMPDIR/b19-native-controls.json"
```


The run used an LF-normalized Git export of 8c3c5a06 for the solver and worker runtime. The standalone comparator used 8b4a874c, which removes elapsed times from the parity digest and records native time separately. The initial comparator attempt was cancelled after the wall-time field was identified. Its log digest and the accepted run bindings are in the [control provenance](b19-native-controls-provenance.json).

All 16 observations used distinct stock AVL processes and matched their case-specific digest across worker layouts. Each case retained 380 strips and the same 1,140 CDCL warnings across layouts. The synthetic same-size geometry change altered the lattice fingerprint. The CG perturbation changed the moment reference and the baseline pitch moment from 0.09765 to 0.22282 N·m. The changed polar used the same lattice with a different lookup policy digest. The memory-constrained layout admitted one native worker at a time. The complete [native controls](b19-native-controls.json) include process identities, numerical summaries and admission events.

## M5 publication and contention review

The prior [M1 lifecycle replay](../../m1/faults.md) concerns the application successor service and its single-case request. Its asynchronous evaluation-lock waiter can expire before snapshotting, and its stop-and-save path can publish validated partial work. M5 benchmarks a full 147-row B19 request through the experimental comparison service. It holds a nonblocking campaign filesystem lock to exclude a second writer, stages each receipt in its own directory and counts completion after the result reaches the client. An interrupted folder without a client receipt is preserved on resume. A restarted warm service runs a separate conditioning request. Those controls exercise different entry points.

| Concern | Earlier M1 coverage | M5 coverage |
| --- | --- | --- |
| Concurrent publication and contention | An expired queued waiter leaves no later publication. Separate requests get distinct records. | Two request publishers stage concurrently and commit independent result payloads. A contending comparison cannot move past the directory lock to construct the frozen comparison binding or start a service. |
| Disk, stale inputs and deadline at commit | Index write and cleanup failures block publication. Post-load source changes and invalid parent bindings are rejected. Cutoffs include queued time. | After a request stages its payload, injected disk exhaustion, changed fixture bytes, changed executable bytes and a deadline exactly at the check all leave no completed result or client receipt and remove the pending payload. |
| Resume after interruption | The application service distinguishes partial stop-and-save from cancelled work. | A materialized server result without a client receipt is preserved under an interrupted label. A warm replacement service conditions separately before the measured retry. |
| Duplicate and out-of-order work | The assembly unit reorders valid case reports and rejects conflicting duplicate records. | Queue tests reverse numerical completion, compare settled results and explicitly reject a duplicate case result returned for a different active job. Pool tests attach a repeated pending job to its original future. |
| Budget and repeated work | M1 dispatches one operating point in its scoped benchmark. | M5 accepts exact configured bounds and rejects AVL point/process-count mismatches, VSM state/native-call/refinement overflow and flow5 invocation overflow. The VSM unit tests charge retries and Reynolds refreshes to the same per-angle cap. Pool and scheduler tests distinguish waiting from work that cannot fit alone. The available-power cache has separate owner, hit and waiter-deadline tests. |
| Service, worker and native descendants | The application supervisor fault suite injects crashes, missing outputs and deadline/cancellation. | M5 pool tests inject worker failure and cancel or time out simulated native descendants. The earlier B19 deadline run exercised the stock AVL path within a real request and verified reaping without a committed result. |

The added [M5 publication fault tests](../../../../../tests/test_fw_m5_publication_faults.py) inject deterministic faults at the actual runtime staging, commit, and benchmark lock boundaries. They use fake fixture files, fake numerical outcomes and private scratch. This test slice exercises concurrent staging through the M5 publisher. Its solver workloads and runtime scheduling are covered by the separate queue, pool and campaign evidence. The timed campaigns submitted only one full routine at a time. M5 rechecks the recorded input and executable bytes before the final rename. The timed host keeps those input files frozen through dispatch. If a process stops after server rename but before client delivery, the receipt still treats that directory as interrupted and resume preserves it for investigation.

Run the M5 boundary and simulated work tests from the project environment on Linux or WSL.

```sh
export PYTHONPATH=src:.
python -m pytest -q tests/test_fw_m5_publication_faults.py tests/test_fw_m5_pool.py \
  tests/test_fw_m5_schedule.py tests/test_fw_m5_power_cache.py tests/test_fw_m5_benchmark.py
```
