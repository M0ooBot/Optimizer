# A-CHURN-01 isolated observer rehearsal

On 17 December 2026, A-CHURN-01 reproduced the original observer’s pending-member hold in a controlled WSL user service, verified the revised observer’s handling of two distinct exit cases, and completed the five-worker churn and cooperative STOP control. Outside closure was verified. The harness exercised the real observer membership functions on an isolated cgroup. It used no installed controller, MCP service, solver, aircraft registration or saved result. [Approved observer revision d74b1055](https://github.com/M0ooBot/Optimizer/commit/d74b10552bf2e38e4d563c1f3eda427458bea0a4) · [B’s rehearsal scope](https://github.com/M0ooBot/Optimizer/commit/0eadd26ca4c918a51b293881f5f462c49e2c73ed)

## Admission and closure

The reservation began at 16:32:17.315024 UTC with an authorized cutoff of 16:37:17.315024 UTC. A independently verified the original holder. The sealed operator open, guarded worker arm, manager start observation and readiness occurred in that order. Readiness took 0.431 s from operator open. The independent verifier and bootstrap offered identical approval bytes, with more than 60 s remaining when A handed off approval. The guarded worker authenticated the release.

| UTC | Observed event |
| --- | --- |
| 16:32:32.775951 | Operator opened the attempt |
| 16:32:33.190033 | Sole guarded worker armed |
| 16:32:33.203983 | Manager start observation sealed |
| 16:32:33.207024 | Exact readiness sealed |
| 16:32:56.014093 | Approved release written |
| 16:32:59.019130 | Cooperative STOP requested while five children remained unreaped |
| 16:32:59 | Manager recorded the original main process exit |
| 16:32:59.378489 | Outside closure sealed with no tracked survivors |
| 16:33:19 | A released the reservation |

The sole waiting worker had the inherited seccomp guard and CPU mask 0–7. The outside observer ran on CPU 7. The unit used one math thread per worker and enforced a 512 MiB memory limit, zero swap and an effective leaf CPU quota of 800,000 µs per 100,000 µs period. After reaping, the last in-scope sample recorded 30,158,848 B current memory, a 49,975,296 B kernel peak, zero current swap and zero memory-max or OOM events. The outside monitor and completed queries each recorded 41,426,944 B peak RSS accounting.

The manager retained the original invocation in active-exited state with zero main PID, a normal exit with status 0 and success. Outside closure observed the original cgroup absent and no tracked survivors. The last kernel resource record was taken inside the scope with only the original main task present. A independently verified the original invocation and empty scope before deactivating only that empty unit. The manager then reported the unit inactive and not found. [Observer closure policy](OBSERVER-CHURN.md)

## Live controls and synthetic coverage

| Real kernel control | Result |
| --- | --- |
| Original observer and an owned child exiting between membership reads | A complete census first established the child’s live identity and ownership. It became a zombie and disappeared from the membership rosters before reaping. The original observer emitted the expected pending-member hold with one unresolved PID. |
| Revised observer and a fresh equivalent owned child | The same timed bracket left the exact generation unreaped. The revised observer recorded the whole-thread-group pidfd exit proof and retired that generation. The parent then reaped it. |
| Revised observer and a zombie leader with a living sibling | The group pidfd remained unready. The census retained the live sibling under the original group and recorded no group retirement. The sibling was released cooperatively and the group was reaped. |

Five guarded workers were present together in the initial churn census. They completed 160 short-lived child reaps. Cooperative STOP then permitted the exact five deliberately delayed reaps and all five worker exits. Including the three dedicated targets, the sealed records account for 173 distinct process generations reaped with status 0. The outside observer accepted 24 churn censuses. The largest contained 11 processes and 11 threads. Reconciliation took at most two attempts in a sample.

The churn censuses recorded 43 new process-owner witnesses. Across consecutive churn samples, 36 process generations retired with absence evidence and two with whole-group pidfd proof. The corresponding thread counts were 36 retirements with absence evidence and two with observed zombie state. The 24 churn censuses recorded no retirements within a single sample. The dedicated revised positive case recorded the same previously owned generation in both its within-sample and prior-sample retirement views. The case of first establishing ownership and proving retirement in the same sample was exercised synthetically.

The separately exercised synthetic fixtures cover cases such as PID generation and ownership conflicts, migration, invalid affinity or filter readings, and shutdown races. The private kit’s ten offline controls exercise approval, lease, readiness, manager, kernel-resource and reap-record checks. These fixtures do not represent live violations observed in this rehearsal. [Observer tests and replay](OBSERVER-CHURN.md)

## Retained SHA-256 bindings

| Evidence | SHA-256 |
| --- | --- |
| Original observer | `e10195c3a91b8691312b3cba808873231092cf38995c94bfb84b815f161171bf` |
| Approved revised observer | `9404b4c4e98d2c1b72006b20deed7df3bd27d7d566a587570bc67c11c2aba067` |
| Private operator and read-only approval verifier | `f3e703ff3781305036adcf8e75d2e4250f60328e242c4fd3d5ef24915c01dc1d` · `8dc2cf181d9440125c14f6a82ffeee19f66bfa24d80a6c30cc5b8d7b17390d1b` |
| Exact bound request | `414bb0f2768c1b84afd09a62568bf215d60e175a6e8aaf11f19244fd849c4dc8` |
| Operator open, worker arm and manager start | `093b0c59aa8b3e898a599524d6fe37b076840ccb355b0509faf0bb84cd28551e` · `9a497a1f25c957276f545fd9686d9af156cf04a20336d9f61c4f64c544d4c074` · `cbfbf2089ab478ba1d70c11e2b091057adf62a1de500a469fb3769b5b451c4d5` |
| Live readiness, exact approval and release | `c27c52f357b4dd9d1c50cd177396040994272883203c05d5a02e1652d9c551c8` · `a78f9f7fdd4ea3808f05e83ae096966f5835ff2c806a9c4ab2d3bb8db6f680be` · `a015f9381f86d7b884b45fc285b5f6f9d66409223382e6c31ec4d725a2c735d9` |
| Original hold, revised whole-group exit and surviving sibling | `48074c85794d96126fce98590089d8aa88d68214624b58b0ebba632cd18a8cc8` · `c4a5a51257150cc29b58b19223614881a08074fe5493b12472683ba02cab0c85` · `229e31bd8de1cbdd38baa99006474c3eb30c84652a67cee45a5499d31c76e82a` |
| Cooperative STOP and sealed worker reaps | `ba170e5045a4f47ed9726a5ef3a2c3195c1a384bc79cb98557828b5c1da90d6b` · `26910ca6f1c16c8c697b8b42c1d28dc047e5fcc539d677e1505b0296f29f1535` |
| Final kernel sample and original manager terminal | `befb5e00593f7d5c43bd51bc7527d873ddfb540ccb0f9ff8df12cda4e61804c5` · `6d2dc87e68340a8c028c142c49f135061b741002593671fbd0a00978563a22b4` |
| Verified outside closure | `c8eb1f2d10c3f5e47dee2a0cdac27596bf0e6a0fd230cd3233fc957d3023a6a4` |

The controlled unreaped-exit pattern reproduced the original error, and the revised observer distinguished it from a surviving sibling. Sampling leaves between-sample activity unresolved. The original B06 pilot did not retain the offending identity and its cause remains unresolved. Its consumed registration and original hold remain in force. A replacement native attempt would require independent review of the revised observer and replay contract, new registration and launch authority. This rehearsal carries no native correctness, completion time, durability or deployment qualification. [Held B06 pilot](PILOT.md) · [Observer limits](OBSERVER-CHURN.md)
