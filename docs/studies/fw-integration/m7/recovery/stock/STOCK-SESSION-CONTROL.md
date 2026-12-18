# Isolated WSL idle-session control

On 2026-12-17, A exercised one unprivileged WSL idle session with a 300 s natural sleep limit, 30 s reserved for startup and 30 s for teardown. The single guest process replaced its startup shell in the same generation. A retained the original foreground WSL client process in the Windows operator console and observed its actual exit. The control acquired no phase holder, read no saved results and ran no solver or reader. No peer requested a conflicting slot. [B’s control decision](https://github.com/M0ooBot/Optimizer/commit/3c21f7666ba3df323097a20d36ffda4ee0bcd7fa) · [Same-boot session protocol](STOCK-SESSION.md)

| Observation | UTC | Result |
| --- | --- | --- |
| Windows client invocation | 18:49:05.046 | Approved command and a 360 s owner window |
| Startup receipt | 18:49:05.099 | Original Windows creation identity and guest PID recorded in 53 ms |
| Guest baseline, midpoint and final samples | 18:49:17.560, 18:49:41.056, 18:50:05.960 | Same unprivileged generation, executable, cgroup, guest boot, mount namespace and root and backing mount identities |
| Guest PIDFD exit readiness | 18:50:09.435 | An approved SIGTERM went to the PIDFD after rechecking the exact original generation |
| Original Windows WSL client exit | 18:50:09.440 | Actual exit code 15, after 64.396 s of owning elapsed time |
| Independent absence check | 18:50:21.509 | Original guest and Windows client generations absent, with the same guest boot |

The separate PowerShell owner then exited explicitly with code 0. The guest exit-readiness observation and the Windows WSL client’s actual exit code identify different events.

## Sampled resource cost

Prelaunch free memory was 10,642 MiB on Windows and 23,222 MiB in the guest. The declared allowance for the idle processes was 256 MiB. Across the three guest snapshots and the final pre-signal recheck, the process had one thread, zero sampled user and system CPU ticks, and 8,096 KiB resident memory and high-water mark. Guest full memory pressure averaged 0.00% over 10 seconds at each of those observations. The two independently sampled Windows client working sets were 8,261,632 and 8,241,152 bytes, with reported peaks of 8,261,632 and 8,269,824 bytes. Both Windows observations reported zero cumulative client CPU. These figures describe the sampled processes.

## Evidence seals

| Record | Raw SHA-256 |
| --- | --- |
| Windows owner and independent client sampler source | `c24a9e40baa2ba782dc34333876520c498ea7d4a4507ab7453ab29bcc6e67f3a` |
| Guest identity, resources and PIDFD source | `12592be88f70936438153de166625c350d22c81ccc452415302c25278d8a717b` |
| Reviewed private operating procedure | `146fe06de71b09f807b1a782ee23dde3d4d13b6822b7a6da4de010f8db85a03d` |
| Guest baseline | `f0fe93fef425f4f911834e85ef6c418f7e95d6829c9df48bb70364ec2b19b53f` |
| Guest midpoint | `9472059ef3c574a00babe15fe6c1910a576e821aace230a131d404cdde2faf11` |
| Guest final sample | `649177efaf1bd0198352905a5ecf85671b7181cbd58ae49b45aa219694e18b03` |
| Exact pre-signal generation and PIDFD exit observation | `6092fb7c7d0223bed824bb1a096bc0d6735f1a4a740c25a93d659adab4c1921f` |

The live control verified startup, independent identity and resource sampling, a controlled early stop and both original exit observations. Natural expiry, ambiguous identity and a boot change remain outside the live evidence. The proposed six-hour per-arm session and continuity across native and reader work still require their own approvals and actual evidence.
