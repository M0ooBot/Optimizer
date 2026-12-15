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
