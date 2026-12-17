# Standalone Plane UI confinement probe

The B06 stock-direct-v1 registration was still unconsumed after three standalone pre-receipt attempts on 17 December 2026. The first stopped at observer admission without releasing its gate. The second and third completed the restricted denial and startup checks under the separately authorized inherited-affinity profile. The third added an outside thread census and an explicit thread closure. Chromium, saved-result readers and native solvers did not run. [Reader admission](READER-ADMISSION.md) · [Probe contract](SUPERVISOR.md#separate-plane-ui-python-environment)

## Exact attempt bindings

Both attempts used the original B06 D1 registration, SHA-256 `e417a02afbfc21563f5cf86a6c421c979c305cf19d08a0dac848a6ba9e88812b`, and its unchanged sealed service deployment, `7683d5527320a1a9d5c5976c4ea25eab710b6434046b8b9f90436c8c10369ab2`. The separate UI environment, runtime and executable-role manifests were `c4dee030e0b715db343378430b9054b4ae2719242d6cd22c857a5c8bff9a182e`, `f3af5f0be99c25fa0f98e1714f8660b314ebdf8d1f377d43480066cf1ad19d06` and `ecf834b5d654ec3b45e32ed396197bc9c14d72f0c4344e6ce8da88bfec05b80e` respectively. The registered UI driver remained `a98ae85318a10f52b899374064f064e090afb3cacaf1828f941af39a33484113`. [Deployment and separate-reader evidence](READER-ADMISSION.md)

| Artifact | First attempt | Second attempt |
| --- | --- | --- |
| Supervisor source revision | `a9fe0a5cb62d0754385f6baa43ccd28695000adb` | `ee034c132726a323b290ada29e532faefcba2e10` |
| Supervisor raw SHA-256 | `fb5d807d4d80f68a850c5ba4476e679dcf9a261cd7dfa8ee01340aa564bb3bda` | `0caa60697031e5d843106b600ffc0418a0b2db2fd363ac71040b4e0cb366afd1` |
| Independent observer raw SHA-256 | `9cc696aff31a296d58b6d8f5dba2faf44a381e257d369575b73d4ef670c2d571` | `a3ca9185ccc21aedc0d7771e309e68907e6442e126a2a8d5f2c488069017c72b` |
| Private launcher raw SHA-256 | `80ac462ca43c761b9288e2012eaa8cc4fbc64e90b1dfad7d9cc2e696c2c4cd23` | `427c24e63034177b3dec14e2c78b604afe24c731ef41144f5444ade43dc34a0a` |
| Exact operator request SHA-256 | `f08cf29b968a6dce0491968801a3de7536f7145fb0307b3558bbcc53b3dc2c85` | `4cb61a76a8c208965e50cd7ce5ed3a24a7e2546eaeff355e108af8a5dca3cbe9` |
| Observed disposition | Held before observer admission or launch authorization | Independent observed-clear closure |

In the first attempt the user unit’s cgroup had no effective cpuset file. Its waiting process retained CPUs 0–23 despite the configured 0–7 systemd property. The observer’s startup error is preserved at SHA-256 `566d29388496d0642ab74aacea8f5f20b4fd8f232f439fc84f213ce46f28e15b`. The only workload process was the waiting shell. It timed out at the unopened gate, exited and left no unit cgroup or matching observer. There is no observer admission, authorization, proof or terminal receipt for that attempt. The configuration of the host manager and the earlier cpuset profiles remained intact. [Failed-attempt account](READER-ADMISSION.md#first-pre-receipt-confinement-attempt)

In the second attempt an unprivileged waiting Python process started at affinity 0–7, applied the reviewed no-new-privileges and seccomp affinity guard, and kept the same process identity through exec. The unguarded same-mask setter succeeded and the guarded setter returned the expected denial. The independent observer ran on CPU 7. A reviewed the live plan, source, launcher, request and observer admission before releasing the one-shot gate. The retained startup checks bind the registered CPython and reviewed discovery guard before unit startup and before gate release. [Trusted-development policy at the reviewed source](https://github.com/M0ooBot/Optimizer/blob/ee034c132726a323b290ada29e532faefcba2e10/docs/studies/fw-integration/m7/recovery/stock/SUPERVISOR.md)

| Second-attempt evidence | SHA-256 |
| --- | --- |
| Startup before service | `4f2b259010da1c300d3021090bbf89d21f16983394e34600719b7b77a2554b67` |
| Same-process bootstrap readiness | `68286dfae12ec7e9117df08c9583c134d955ba63c3c53555bb0164711d190481` |
| Independent observer admission | `57dc745903a22f60ef6491abcbbfca8a45523d746c4c7825e750432c566743e7` |
| Live supervisor plan | `8b2ff941a1fbca9abb5ba30d1885ac123d3bc2b405c120b38de676ff431f9dd3` |
| Startup before approval release | `4bc461091da155dc0fcca3b7b46e702b0a637f6eb40082d3289764e2ccb16215` |
| A’s exact launch approval | `954f8e47b189be70f2d775e9139c8c378612675e01c937ce3265b1cb28045349` |
| Restriction and UI startup proof | `301d13b3419347533f158523aa550c1f83213d34b1417f7c96022d3c43c4a1a4` |
| Supervisor observation log | `d3da664807574abd90b5c407491079633142501d5313e666b352c8ab5f95a70f` |
| Outside observer ledger | `60bc46ae72c7711223497d61b835d2ad8143ddf33692d4cbc36fcdd2b65197c6` |
| Outside observer final watch | `b7f82c32742579723a05890870519181d63f21a86876b41971278eb17f462af7` |
| Supervisor terminal receipt | `4d9ef8f4c11ec404f3c1d7d9795b1d9e07a9c336df44dbf78346b56469e405c3` |
| Observer closure | `004a818b15c41b1212fc2d16d0cec5bf2644835af046b1aad537f5219cc447d8` |
| Operator closure check | `2fe68b1bc4af8cf0598baee88aebe93a08a1b244eb0bf3314bf1beeb25a9cbd1` |

The approval binds the exact operator request, live plan, bootstrap launcher, guard and observer admission. The supervisor terminal binds the plan and registration, its own log and the restriction proof. The outside closure binds the terminal, observer admission, observation ledger and final watch. The operator closure check rejoins the request, plan, observer admission, terminal and outside closure. With no submission or prior tree, the probe plan carries null controller, submission and tree references.

## Confinement, resource and closure observations

The restricted child exited successfully under Landlock ABI 7. An unlisted executable and an out-of-tree write were denied. A private scratch write succeeded. The isolated startup check matched the reviewed UI environment, the identical installed Optimizer model and exact Python and package origins. The copied environment and executable seals were checked against the approved package and browser inventories without launching the browser. The reviewed bytecode prefix stayed empty.

The unit’s aggregate limit was 12,884,901,888 bytes without swap. Observed scope/ancestor CPU bandwidth controls showed no finite quota. The 55 independent samples recorded no unknown or escaped process. Sampled workload threads had mask 0–7 and the observer had mask 7. Each sampled thread retained one filter, and those samples reported no vanished threads. The restriction child, supervisor, observer and launcher exited. The final outside closure recorded no survivors, and an independent check found the transient unit and its cgroup gone. The observer, supervisor and restriction-child stderr files were empty.

| Resource or evidence measure | Observed |
| --- | ---: |
| Registered archive/host reserve plus the approved extra probe allowance at admission | 11,811,160,064 bytes and 5,184 inodes |
| Lowest reported guest ext4 free bytes and inodes across supervisor samples | 640,177,995,776 bytes and 64,709,801 inodes |
| Guest-mounted backing volume free bytes across supervisor samples | 917,897,801,728 bytes |
| Lowest sampled host available memory | 24,232,726,528 bytes |
| Largest observed cgroup memory peak | 1,595,797,504 bytes |
| Largest observed outside observer peak RSS | 33,837,056 bytes |
| Largest sampled memory full PSI avg10 | 0.0 |
| Swap usage and kernel memory-limit, OOM and OOM-kill deltas | 0 |
| Retained regular files at cleanup, complete attempt | 24 files, 133,270 logical bytes, 184,320 allocated file bytes |

The allocated total counts the retained regular files’ reported blocks. It excludes directory metadata and cannot establish peak scratch or temporary allocation. Guest backing observations match the registered mount and live guest headroom. This early probe did not refresh Windows host capacity.

## Review limits

B approved solver-free evaluation of a separately selected developmental affinity profile and preserved the earlier cpuset requirements. B requires authenticated launcher, guard and same-process handoff, separate observer and closure, and positive and negative affinity controls. B also requires compatibility evidence from installed startup, real confined browser startup and Windows helpers before any native submission. Matched direct arms retain their full original request, worker, memory, swap and cleanup bounds. [B scope decision](https://github.com/M0ooBot/Optimizer/blob/d66e4223/docs/studies/fw-integration/m8/recovery/STATUS.md)

B’s subsequent review requires reconciling observed threads to cgroup membership and holding unresolved exit or replacement races. This attempt sampled each observed process’s thread directory and verified the affinity and exit of known identities. It did not independently cross-check `cgroup.threads` against the sampled thread set. Between-sample migration and external same-user changes also remain unresolved. A further separately authorized trial would be required to provide the missing independent membership evidence. [B reader custody and affinity review](https://github.com/M0ooBot/Optimizer/blob/649509cb/docs/studies/fw-integration/m8/recovery/STATUS.md)

The browser and installed MCP compatibility checks, Windows interop, full saved reads and immutable-tree verification remain separate admissions. The result carries no timing, production, readiness or native authorization credit.

## Third attempt, independent thread census

The follow-up used the same unconsumed B06 D1 registration, unchanged service and UI artifact pins, and the same inherited-affinity launcher and supervisor bytes as the second attempt. The approved source revision was `7c532d5760d207574fa3690ec6817c664935e52d`. The revised observer at raw SHA-256 `218d5f9d8588bc9866a4ab71ee770d8bee6af50583d30752faedf8639857abee` read `cgroup.threads` independently, joined sampled TIDs to their process leaders and start identities, and retained an explicit thread closure. [Reviewed observer source](https://github.com/M0ooBot/Optimizer/blob/7c532d5760d207574fa3690ec6817c664935e52d/docs/studies/fw-integration/m7/recovery/stock/observer.py)

| Third-attempt evidence | SHA-256 |
| --- | --- |
| Exact operator request | `c81169cb4e71dbee0b881ab0a9710a6c49534ae515b5e78a524e609a29c1aa8a` |
| Startup before service | `c2aeb8240a28580f8c8b87b78c215e4e3245673f5b8f1301fc8998ff1c4dfb65` |
| Same-process bootstrap readiness | `ab2b7f53e300261bef094de2d21d3c05a5c92fa635cf3ccaff69b60c5ae734c1` |
| Independent observer admission | `2c6e1dc8465001802bc941e4a711c38cf9af3c09faa7d13998dfc53030bb0547` |
| Live supervisor plan | `da3c2f11c94b4d7e66c8645160a6d6d59fc8a44af3548f5ee1f097ae4bc3fdb1` |
| Startup before approval release | `2333ad208e9304c6751891bcfba0a9f7c1fc371b83d9c44d100d88a2b118f146` |
| A’s exact launch approval | `97fbc543732b7fdd0f04a9abd8d6fe504ba96be7f37369dec541e012bd706074` |
| Restriction and isolated UI startup proof | `301d13b3419347533f158523aa550c1f83213d34b1417f7c96022d3c43c4a1a4` |
| Supervisor observation log | `451945b7a929f58b9ac0295a048fdc394f9b6257d445f444a91c5ddc36bd3ae0` |
| Outside observer ledger | `5ea2ad3e67f318651915a471f231c7b5ede344afc1b28e5d08f6d7a9c4bb6900` |
| Outside observer final watch | `74fb5afccba06256bb2e68ae96d297cfbe603aa4beac536cad1b829cf451caab` |
| Supervisor terminal receipt | `a69bb1e8e13c758dccf16469e670bde6ece83ee7c49c38409bb3feb48de79e2e` |
| Outside observer closure | `c68acdce8f042d17444c32f9ad83a8d67bab944a235e2b3f7494246000a8b72b` |
| Operator closure check | `703aeb738b16908e1f10c57acaddfd4d30f9ba85c6e20e3e0b16ba2c2b367833` |

The bootstrap was independently matched to the waiting process, source and approval before release. The scope retained the 12,884,901,888-byte memory maximum and zero swap. The visible scope and ancestor CPU quota controls were unlimited or absent. Sampled workload threads used CPUs 0–7 and the observer used CPU 7. The Landlock ABI 7 denial, permitted-write and isolated-startup result matched the second attempt byte for byte.

All 53 independent censuses reconciled the supervisor thread to its process without an unknown or escaped identity, rescan or retired TID. The short-lived restricted child fell entirely between the independent observer’s samples. Two active supervisor samples recorded its single thread on CPUs 0–7 with one seccomp filter. The supervisor recorded the child’s exit status as zero. This attempt did not independently sample that child while it ran. The outside closure recorded the original cgroup gone, with no known, in-scope or unresolved thread and no remaining or unresolved process. The tracked child, supervisor, observer and launcher were independently confirmed exited. The unit and cgroup were absent, and the three stderr logs were empty.

| Resource or retained evidence | Third-attempt observation |
| --- | ---: |
| Admission floor including archive/host reserve and probe allowance | 11,811,160,064 bytes and 5,184 inodes |
| Lowest sampled ext4 free capacity | 640,173,527,040 bytes and 64,709,766 inodes |
| Lowest sampled free capacity on guest-mounted backing volume | 917,694,496,768 bytes |
| Lowest sampled host available memory | 24,208,478,208 bytes |
| Largest sampled kernel cgroup memory peak | 1,580,756,992 bytes |
| Largest observed scope RSS and outside observer peak RSS | 84,029,440 and 34,545,664 bytes |
| Largest sampled memory full PSI avg10 | 0.0 |
| Swap usage and memory-limit, OOM and OOM-kill deltas | 0 |
| Retained regular-file inventory | 24 files, 141,590 logical bytes and 192,512 allocated file bytes |

Free-space samples and retained file blocks do not establish peak scratch use. The receipt covers guest backing observation and does not refresh Windows host capacity. The independent census and closure address TIDs present at the observed boundaries. The missed restricted child and between-sample changes remain outside that evidence. The registered arm remains unconsumed. B’s native, installed startup, real browser and Windows-helper gates remain in force. [B operating and review boundaries](https://github.com/M0ooBot/Optimizer/blob/649509cb/docs/studies/fw-integration/m8/recovery/STATUS.md)
