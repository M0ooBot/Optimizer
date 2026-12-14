# Progressive fault replay

All thirteen isolated requests met the expected scheduling and publication outcomes. The two successful completion orders produced identical saved evidence. Orderly stop saved an incomplete record after two worker attempts. Cancellation, worker crash, stale binding and failed cleanup left no result file. The [raw receipt and worker log](fault-replay-evidence.zip) records the server event order, client timestamps and files actually published. [Protocol](protocol.md) · [Per-case results](summary.json)

| Replay | Worker attempts | Observed result |
| --- | ---: | --- |
| Cruise first / guard first | 6 each | Cruise arrived provisionally at 0.348 s and was accepted at 0.782 s. With the order reversed, the first aerodynamic evidence was W7 at 0.341 s. Both forms shared one OFF solve between the powered and grid consumers. |
| Guard failure | 4 | Client received cruise provisionally at 0.382 s and superseded it at 0.836 s. Geometry was saved. The dependent powered and grid tasks never entered dispatch. |
| High-mass failure | 6 | The expected-mass W7 estimate remained 9.054025 m/s, above the 8 m/s limit and below the 12 m/s cruise guard. The separate high-mass failure furnished no speed, leaving day-level stall coverage incomplete. |
| Retry succeeds / exhausted | 7 / 5 | Both issued two attempts at the same OFF state. The exhausted request retained the independent geometry and expected W7 evidence. |
| Memory pressure | 6 | One ready task waited with a free worker slot and ran when its reservation fit. |
| Repeated refinement | 11 | Four new states were dispatched. The next refinement request stopped at the declared cap and preserved independent evidence. |
| Orderly stop / cancel | 2 each | A client command followed geometry arriving ahead of the previously dispatched guard. Stop settled the guard and saved both records. Cancel terminated it and saved nothing. |
| Crash / stale binding / cleanup failure | 3 / 6 / 6 | The child exited with code 23, the staged input changed immediately before publication, or a real unlink on a directory failed, respectively. No result or temporary publication file survived. |

The workers replay archived values, including power-off and powered cruise at the frozen warm-forward condition. Delay injection controls completion order. Synthetic memory reservations exercise admission without imposing pressure on the host. The tests establish behavior in this study harness. The separate [runtime experiment](../runtime/) drives the actual MCP and numerical path. This suite did zero CG subdivisions or equilibrium iterations. The largest request attempted 11 jobs over 11 unique states, while the retry scenarios reached the per-state limit of two. Actual client receipt through final ranged from 0.318 to 1.730 s under the short injected delays. These durations reflect fault replay with archived values. The original W7 and launch-speed basis remain in force. B19 stays uncut and W9 stays open.

From the repository root in Ubuntu WSL, run these commands with a fresh output directory.

```sh
python3 -m unittest discover -s tools/fw_study_2/progressive -p 'test*.py'
python3 tools/fw_study_2/progressive/faults.py --output /tmp/fw2-progressive-review
```

The audit checks child exits against dispatched PIDs, reservation and attempt bounds, receipts, published files, guard dependency outcomes and byte-identical evidence between completion orders. It preserves the post-failure directory and audit events while withholding the evidence record. Publication follows child cleanup, and the staged binding is rehashed after record assembly and immediately before the atomic rename.
