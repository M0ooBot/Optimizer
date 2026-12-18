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

The guard's mock controls cover live-to-zombie refresh, reap before observation, invalid poll, same-number PID or parent replacement, wrong cgroup, pidfd unlink and replacement, continuing second-census membership, unbound zombie and unready original group, original wait and final closure. Fourteen synthetic controls passed in Windows and fourteen passed in WSL.

## Observed disposable controls on 18 December 2026

A authorized two solver-free scopes under guard SHA-256 `2c785344759a3a9e98954af4d8faa85034d8191ac6fa7b53e62a2ff62b4e23e7` and control driver SHA-256 `ec41d7603799f551e148968d315d21680a4b502e37eb3db53761ae221f3f7c3e`. Each had a 128 MiB claim and a 75-second phase window. Both used CPUs 0–7, the 12 GiB hard scope cap, one thread per math library and `UMask=0077`. Live holder, boot, available memory, pressure and storage checks passed immediately before each operation. Both used zero swap.

- **Known exit.** The first actual cgroup read included sleeping PID 736 at start tick 14742 under parent 735. The follow-up saw the same leader in `Z`, matching pidfd `Pid=736` and whole-process readiness. The second cgroup read omitted 736 and the guard recorded a `group-pidfd-exited` retirement. The original parent received SIGCHLD and verified child `waitid` and `waitpid` as zero. The attached service waited zero, independent closure cleared and the service ran for 3.397 s, with a systemd-reported peak of 30.6 MiB.
- **Live sibling.** The first actual cgroup read included sleeping PID 753 at start tick 15103 under parent 752. The same leader then reached `Z` while same-group TID 754 remained live and the original process pidfd was unready. The guard held that generation and requested cooperative cancellation. The original parent subsequently received SIGCHLD and verified child `waitid` and `waitpid` as zero. The controlled application returned 130, the attached service waited one, independent closure cleared and the service ran for 3.441 s, with a systemd-reported peak of 30.9 MiB.

| Retained artifact | Known exit SHA-256 | Live-sibling rejection SHA-256 |
| --- | --- | --- |
| Exact zombie and pidfd observation | `aeb81deed23c3c2b815a2dc4688418a72860dd345c2e3c68decff95a1caf32e7` | `f69a608860fc80d73f99ac3ac52964f816c21d734354972b8ee0b4296025d950` |
| Retirement or rejection branch | `d770c3e43897efd703aeb9a0d938215ce155a5ed84c24e52b5fa869733ce3be2` | `c80df63b3cd1966578bef3b81c6c056e7575253f566d23f9f78a81984fda0ba6` |
| Original disposable child wait | `33ca225b1d4acd8f432281ca2b99cf6986352f7ea35208c86e6dfc9cfef01c8c` | `b3b0e0995624383ccd7111a391ef876177bbca3150e4abcfd2e113632142a4f0` |
| Guard terminal | `c249fb138a5b02ac468b32c3a661c710670b59250dc9a0f5834deca71071299f` | `f9c56e4672f197bb10fdcab189f312f3a0c5b84253d9e1f50b8e02d2b90fbce1` |
| Independent closure | `c171e97e2cd0ad63d72b92932fe15b983d87867e3f3013e87aef17cf216ac9f4` | `89a931f35c6cf70b47bbef094154b6f0141295d64873b3d5b3a736ef9a2d2a18` |

These disposable scopes establish the exact guard branch and its live-sibling rejection. The controlled synchronization produces the target race. The mock faults do not supply native work or wait evidence. The canceled B06 result remains held, including its five missing native finish receipts. A separate live admission governs mission dispatch.
