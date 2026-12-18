# Retained B06 hold and the known-generation exit correction

The corrected parent v1 attempt remains held. The guard and client ledgers identify PID 2142, start tick 224068, as the previously tracked AVL process. Its parent PID was 1995 in all twelve successful guard samples. Each row lists PID 2142 in both cgroup membership reads, with one sampled thread on CPUs 0–7 and one inherited seccomp filter. The final failed sample did not retain the complete membership observation. [Original attempt and ledger digests](../preflight/corrected-v1-held.md)

| Guard ledger row | Monotonic seconds | PID / start tick | Observed parent |
| --- | ---: | --- | --- |
| 384 | 2240.959505 | 2142 / 224068 | 1995 |
| 385 | 2241.974636 | 2142 / 224068 | 1995 |
| 386 | 2242.987010 | 2142 / 224068 | 1995 |
| 387 | 2244.000292 | 2142 / 224068 | 1995 |
| 388 | 2245.015376 | 2142 / 224068 | 1995 |
| 389 | 2246.033684 | 2142 / 224068 | 1995 |
| 390 | 2247.049723 | 2142 / 224068 | 1995 |
| 391 | 2248.064416 | 2142 / 224068 | 1995 |
| 392 | 2249.084653 | 2142 / 224068 | 1995 |
| 393 | 2250.101425 | 2142 / 224068 | 1995 |
| 394 | 2251.124422 | 2142 / 224068 | 1995 |
| 395 | 2252.135784 | 2142 / 224068 | 1995 |

Client progress line 491 in request 2 identifies `avl:2142:224068` for `warm-low.launch.initial.level`. Guard row 396 holds at monotonic 2253.152985 s. The terminal record retains the exact PID/start pair in its observed process generations and pidfd retirements. The retired handle confirms a whole-process exit observation. No corresponding native finish receipt or original native wait can be inferred for this attempt. The original service cancellation, 115 accounted cases, 136 start/131 finish progress counts, absent commit and clear attached-wait closure remain unchanged.

The guard keeps the original ready pidfd through both cgroup membership reads. A visible zombie requires matching `/proc/self/fdinfo` PID, start ticks, previously proven live parent generation and original cgroup on bracketed reads. A tracked numeric PID in the second census holds the operation. An exit record never supplies live ancestry. After an accepted second census the terminal retains the exact generation for outside closure. The guard also requires adopted waits to reach `ECHILD` and records a nonzero adopted wait as held. [Independent scope conditions](https://github.com/M0ooBot/Optimizer/blob/879f2ec3fc6b44322861d3ed026676afb3aec762/docs/studies/fw-integration/m8/recovery/STATUS.md)

## Disposable live controls

Use the [guarded launcher](README.md) after A approves the exact source and operation. These controls have no solver or saved result. Use Linux x86-64 system Python, new disjoint private ext4 control and scope output paths, `UMask=0077`, a 128 MiB claim and a 75-second operation window. The exact command replaces the launcher prefix `python3 -I -B -S "$GUARD" run` with the following prefix and keeps all of the normal guard options and resource properties. Create `CONTROL_DIR` as an empty private directory before each operation. Set `CONTROL` to the absolute [control script](guard_exit_control.py) and `MODE` to `known` for the positive control or `sibling` for the independently admitted rejection control.

```bash
prefix=(/usr/bin/python3 -I -B -S "$CONTROL" guard "$MODE" "$CONTROL_DIR" run)
ARGV=(/usr/bin/python3 -I -B -S "$CONTROL" workload "$MODE" "$CONTROL_DIR")
```

The wrapper holds the first real membership sample of a known live child while the disposable workload exits between that read and the normal guard's identity read. It does not substitute a synthetic roster or pidfd. The positive check requires `retirement-branch.json` with `group-pidfd-exited`, the same PID from fdinfo, `listed_before=true` and `listed_after=false`, plus the guard's distinct exit witness. Require `original-child-wait.json` to show SIGCHLD and original zero `waitid` and `waitpid`, then verify the original wrapper/attached zero wait and outside closure.

The rejection workload terminates only its x86-64 Linux thread-group leader with the process-local thread-exit syscall. The same sibling continues as an original thread-group member and the original whole-group pidfd remains unready. Require the sibling witness, the specific guard rejection, cooperative cancellation, genuine final zero wait for the disposable child, and the original nonzero application and attached service wait with independent clear closure. The controls intentionally exercise distinct outcomes. Stop on any unexpected exit, missed branch or incomplete closure and retain the first evidence.

The guard's mock controls cover live-to-zombie refresh, reap before observation, invalid poll, same-number PID or parent replacement, wrong cgroup, pidfd unlink and replacement, continuing second-census membership, unbound zombie and unready original group, original wait and final closure. A live run and observed corrective branch remain prerequisites for a mission.
