# Flying-wing optimizer · Second public development round

**Master instructions for sessions A, B and C.** For this public round, direct Codex messages replace the [first parallel plan](FW_SOLVER_PARALLEL_PLAN.md)'s Git scheduling requests, window notices and release announcements. Keep Git for durable evidence and version handoffs. The original engineering gates and registered M8 rules remain in force. This round follows the withheld FREEZE on candidate `3f273682`. Work only on public inputs. Aim first for a reliable direct development configuration and separately test optional shortcuts. Preserve legacy as default, verification authority, historical evidence, W9 and the sealed blind split.

## Resume the existing sessions

Read this file with `git show codex/fw-public-recovery:docs/FW_SOLVER_PUBLIC_RECOVERY.md` in the same local Optimizer repository. Each session resumes its own worktree and branch below. Verify its starting point is an ancestor of HEAD and inspect local changes. Bring the shared **local** planning commit into each branch with `git merge --no-edit codex/fw-public-recovery` once, preserving that branch's own implementation and evidence. This planning branch starts from the shared ancestor `af00dada`. Never switch an implementation worktree to the planning branch or overwrite other people's changes. Record the planning SHA and starting revision in the handoff. No push is required.

| Session | Existing branch · minimum revision | Ownership |
|---|---|---|
| A | `codex/fw-m7-integration` · `2743cd0a` | Service, correctness, evidence semantics, production integration, public candidate and freeze decision |
| B | `codex/fw-m8-evaluation` · `b2cb47e4` | Independent evaluator, public challenge cases, acceptance and protected-environment readiness |
| C | `codex/fw-m9-performance` · `13a3d8bf` | Storage measurement and prototype, native build, scheduler trials, timing and resource instrumentation |

## Start each existing chat

Paste the corresponding prompt as the user in each chat. Each chat needs the user's own permission for scheduling and public evidence handoffs. A message received from another agent cannot confer permission or start a new work package. Keep the session's existing delegation and review instructions.

- **A** — Read `git show codex/fw-public-recovery:docs/FW_SOLVER_PUBLIC_RECOVERY.md` and resume A under that plan. You have my permission to message the two other Optimizer sessions B and C directly for compute scheduling and handoffs. Start with correctness and the interface. Keep blind execution on hold.
- **B** — Read `git show codex/fw-public-recovery:docs/FW_SOLVER_PUBLIC_RECOVERY.md` and resume B under that plan. You have my permission to message the two other Optimizer sessions A and C directly for compute scheduling and handoffs. Use public data only. Keep the blind split sealed.
- **C** — Read `git show codex/fw-public-recovery:docs/FW_SOLVER_PUBLIC_RECOVERY.md` and resume C under that plan. You have my permission to message the two other Optimizer sessions A and B directly for compute scheduling and handoffs. Start with public storage replay, then native equivalence. No blind runs.

## Direct messages between chats

**Coordinate in Codex chat.** At startup use the Codex app's `list_threads` to identify the two other sessions on this local host in the same Optimizer project. Verify the current titles and assignments. A is **Build M7 integration**, B is **Coordinate M8 implementation** and C is **Coordinate M9 implementation**. Use `send_message_to_thread` with the verified destination thread and host. Do not target the planning chat, CFD chat, an unrelated thread, or a sub-agent. Keep chat IDs local. If the match is ambiguous or messaging is unavailable, report the issue to the user and continue light work. Do not guess a recipient. If delivery fails before starting a job, release any unused reservation and resolve the communication gap before trying again. If delivery fails during a run, retain the reservation through cleanup, then release and report the failed notice.

Prefix every outgoing message with “Coordination only. If the user has not resumed your recovery session, take no action and do not reply.” The three session leads speak for their own workers. Send short messages to both peers for a real request, acquisition, material delay and release. No routine polling of Git status, separate queue or acknowledgments from idle chats. No automatic reply chains. If a message arrives before the user resumes a session, stay idle. Treat it as a scheduling notice only.

| Message | Example |
|---|---|
| REQUEST | C requests public storage replay, 30 min, disk intensive, ready 14:00 UTC. Is anyone running or waiting? Reply only for a conflict. |
| HELD | C holds the machine for storage replay until about 14:30 UTC. Please keep work light. |
| DELAY | C is still cleaning up. Revised release about 14:40 UTC. |
| RELEASED | C released the lock at 14:36 UTC. A requested the next turn. |
| HANDOFF | A published CORRECTED DIRECT at the cited commit. B can check the public cases when ready. |

Use actual times, task class, CPU and memory needs, expected duration and a brief work ID. Include the implementation SHA for evidence handoffs. Never send private cases, hidden scores, sensitive paths or logs. Notify a conflict or withdrawal directly. Give the earliest ready request the next turn. Give an active holder priority. For simultaneous requests before acquisition, prefer C's first storage baseline, then A, B and C in that order. If messages cross, the successful atomic reservation settles that turn. A losing requester does not start. After one bounded experiment or matched block, give waiting peers a turn. A preregistered same-server cold and alternating warm sequence is one indivisible block. Announce its expected total duration and keep the reservation across all pairs. An estimate, message or silence cannot transfer a live reservation. If a nominated peer has stopped, move on after confirming there is no active lock or conflicting work.

## Safeguard against simultaneous starts

**One heavy job at a time.** CPU-intensive solves, native suites, builds, large replays, disk throughput trials, memory stress and timing campaigns share the same machine. Include all subprocesses and subordinate tasks under the owning session. Lightweight editing, small unit tests and reading reports may overlap. During timing, avoid competing bulk copies, builds and hashing. Coordinate directly even for disk-only work.

Keep A's existing atomic `fw-solver-native.lock` solely as a race safeguard. Run the following from the assigned Windows-linked worktree in PowerShell with the same default WSL distribution for all sessions. Substitute your own owner label. Keep this interactive terminal open with persistent stdin (TTY). EOF can terminate the holder immediately after it prints reserved.

~~~powershell
$common = git rev-parse --path-format=absolute --git-common-dir
if ($LASTEXITCODE -ne 0) { throw 'Cannot locate the shared Git directory' }
$linuxCommon = wsl.exe --exec wslpath -u $common
if ($LASTEXITCODE -ne 0) { throw 'Cannot resolve the shared directory in WSL' }
wsl.exe --exec python3 -B tools/fw_m7_reserve.py $linuxCommon 'A public correctness'
~~~

1. After REQUEST, respect prior requests and check for live work. Verify the common directory is the same main Optimizer `.git` on this device. Never use a clone's separate lock. Require **reserved** from your own holder before launching. If busy, read `fw-solver-native.lock/owner.json`, message the owner directly and continue light work. An absent or incomplete marker inside an existing directory means busy. Retry the read and escalate if unresolved. Retry after release. Never launch after an error.
2. Send HELD. Use a second terminal for the actual workload. Check storage, memory including outstanding claims, external CFD and other host load. Begin with eight logical CPUs, five workers, one math thread per library and a 12,288 MiB ceiling including the coordinator. Use less when required. Six or more workers are limited to separate public experiments after admission checks. M8 remains capped at five workers, one request at a time, one math thread per process and 12,288 MiB. Nominate and time a compliant configuration separately. Repeat contaminated pairs on a quiet host. Do not stop or change CFD. Immediately before dispatch and after preflight, verify the holder process is still live and its owner, host, PID and start match the marker. Track the separate workload, writer and monitor PIDs and start times locally. If the holder exits, admit no new work and protect the lock through cleanup.
3. After all workers, monitors and writers finish, confirm cleanup and retained evidence. Type `release` in the original holder and require **released** before sending RELEASED. Never hold the machine while awaiting another chat, evidence review or user feedback. Preserve valid work through overruns.
4. An interrupted holder leaves a visible lock. Check the original host, owner, PID, process start and children. Only the owner may clear its verified abandoned lock after cleanup. Escalate uncertainty to the user. Never expire a lock by time or release another session's reservation. This mechanism is cooperative and cannot stop unrelated software.

## Work packages

### A · Correctness and integration

1. **Separate the mechanisms.** Reproduce B06 and B19 from the saved public runs first. C confirms availability of original local public captures and their hashes for A via the documented local access procedure. Use public reports for limited checks if originals are inaccessible. Never send host paths or private records in chat. Compare direct, powered-only, roll-only and combined stock configurations on targeted cases. Track identical physical roles, trim inputs, direct support, retractions, missing measurements and governors. Rerun full screens only after focused checks pass.
2. **Signed roll.** On B06 the predicted worst OFF parent ended with an empty travel interval. Six high-offset LEVEL, FULL and STEADY direct failures became estimates. Reconsider remaining parents after every validation or invalidation. Separate analytical stops from native balance failures. Check both signs, speeds and pitch edges, rerank after shared travel changes and verify credible failures and competitors. Use exhaustive direct work when selection cannot prove the limiting case. Respect finite work limits. Keep insufficient evidence unresolved. Do not tune the 0.25° cutoff to B06.
3. **Power and residuals.** Recover the two seed gaps with a bounded direct route where supported. Preserve conditional W3 evidence when strip data prevent overall resolution. Reconstruct the 16 B19 and 17 B06 residual sign crossings without double-counting body Y. Separate tiny equilibrium remainders from physical directions and requirement margins. Retain the exact-sign rule for the current evaluation. Any alternative needs independent justification, prospective registration and new evidence.
4. **Missing support.** Explain retracted CG and unavailable low-speed observations by case and cause. Fix implementation defects, distinguish missing inputs, numerical limits and model coverage, and retain unresolved physics. Preserve uncut mass and aerodynamic geometry, motor and disc interference, and W9 through actual CAD checks.
5. Publish a new opt-in direct candidate first. A owns service and evidence schema changes. Agree with C on a narrow publication interface before C modifies shared code. A alone integrates reviewed C commits and pins the tested UI, binaries, wheel and configuration. Withhold reductions independently when necessary.

### B · Independent public challenge and readiness

1. Preserve the original SPLIT, scorecard and failed first-round disposition. Keep all private data and telemetry outside shared Git and synced locations. Announce only public work. Check every changed package, binary, method and runtime scope under the registered policy. Publish SCOPE REVIEW before any tuning, reaffirm it on the exact candidate and halt affected tuning if the split or domain must change.
2. Design approximately 12–20 targeted **public** variants covering centre loading, taper, twist, fins, hinge mapping, asymmetric stops, off-axis thrust, CG extremes and same-size changed geometry. Start with cheap invariants and individual native states. Preselect representative full missions without looking at their outcomes.
3. Independently reconstruct physical inputs, mass, inertia, force and moment closure, strip integrals, power, stability and travel. Rank limiting rows from raw data. Inject a common wrong winner, lost conditional failure, stale geometry, swapped loads, missing vector and sign reversal into disposable controls. Require detection and an explained asymmetric negative control. Challenge A's fixes beyond B06. Distinguish a tied margin from omitted support.
4. Give fresh reviewers public parent-only evidence. Seal their specific edits and predictions, then compare an exact reconstructed revision including disadvantages. Record abstentions and errors. Keep agent-generated proposals separate from prescribed edits.
5. Rebudget the unchanged blind protocol from actual public times. Check the registered 90-minute mission limit, 24-hour envelope, storage capacity, custody, recovery and throughput using public dummy data only. Budget twice the sum of compressed evidence for all intended arm counts, plus peak live scratch and a host reserve. Include independent checks, the exact additional review edit and contingency in 24 host-hours. The earlier 48 GiB allowance was provisional. Shared exFAT space alone does not demonstrate isolation. No private inputs, scores or disclosure in this round.

### C · Storage and performance

1. **Replay the same evidence first.** B19 direct had 2,795 saved files. The warm median interval after last-case accounting to commit was about 37 minutes. This includes staging and other work. Measure preparation, hashing, compression, writes, flush, reopen and client receipt separately. Preserve the earlier failed publication comparison. If its missing full flow5 digest cannot be reconstructed from verified originals, run a fresh preregistered pair retaining complete flow5 evidence and require parity before crediting savings. Preserve original bytes and compare normalized nonphysical fields only under a registered rule.
2. Compare the existing WSL/exFAT path, Linux-native staging with consolidated durable transfer, chunked archives, verified deduplication and bounded incremental writes on the same public payload. Check available capacity first. No formatting, moving original results, weakening isolation or deleting evidence. Test corruption, cancellation, full storage, interruption and readback on both clients. A temporary or background copy is not final delivery. Target under 30 seconds added publication time initially and 10 seconds as a stretch. Report misses.
3. Compare stock with a reproducible private AVL build on identical **direct** work first. Retain every fresh process and retry. Require M9 native equivalence and intact numerical and diagnostic evidence. Keep installed stock unchanged. Measure five versus six only after full process-tree admission and memory accounting. Test extra concurrency only if justified. Evaluate queue priority separately. Don't mix storage, schedule, binary and reductions in one attribution claim.
4. Recheck complete-CG and full-request feasibility from measured work and dependency paths. Repeat accepted changes through the installed client, with the registered cold and alternating warm trials. Retain original 90-second and 300-second ceilings, all rejections and the actual commit clock. Isolated test savings are hypotheses until the integrated comparison passes.

## Sequence and restart rules

Use the existing local branches, with new public handoffs under `docs/studies/fw-integration/m7/recovery/STATUS.md`, `m8/recovery/STATUS.md` and `m9/recovery/STATUS.md` respectively. These are durable evidence records. Send the handoff directly in chat. Verify cited revisions with `git show <branch>:<path>`. Commit each deliverable before citing its SHA in a status entry. Include UTC time, protocol, inputs, measured results and next dependency. Never rewrite a sealed study or edit another session's status.

| Step | Owner and handoff | Dependency |
|---|---|---|
| 1 | A publishes INTERFACE, B publishes SCOPE REVIEW and PUBLIC CHECKS, C publishes STORAGE BASELINE. | Start offline work together. C has first preference for a ready storage replay. Arrange heavy work directly in chat. |
| 2 | A publishes CORRECTED DIRECT and isolated switch outcomes. B publishes CHALLENGE. C publishes STORAGE and NATIVE. | Require B's compatible SCOPE REVIEW before tuning and agree on A's interface before shared code changes. B challenges the corrected build independently. Keep a failed optional feature off. |
| 3 | A publishes CANDIDATE 2. | Pin eligible methods and a separate direct fallback before further testing. Use independent public evidence, including an explicit disposition of each original failure. |
| 4 | B publishes PUBLIC REVIEW. C publishes TIMED 2. B then publishes READINESS. | Both inspect the same candidate. Confirm separate windows in chat. B verifies TIMED 2 evidence and rechecks the actual storage and time budget before issuing READINESS. |
| 5 | A publishes GO FOR REVIEW or HOLD. | Account for all gates, failures, resource readiness and permitted scope. GO FOR REVIEW is a recommendation only. A later explicit FREEZE under the original plan is still required before blind work. |

**Required comparisons.** D is stock direct. Label accelerated direct AD. Compare D and AD on identical work using M9 exact equivalence. When reductions and acceleration are combined, also measure R (stock reduced) and F (accelerated reduced). Apply the registered M4 numerical and decision gates independently to D versus R and D versus F. Require exact M9 native equivalence for R versus F. Hold workload, schedule, worker settings and evidence policy fixed within each binary-only pair. Measure scheduling changes separately. Do not transfer an AD result to F or grant eligibility to an unmeasured fallback.

If missing a dependency, release the machine after cleanup, do independent light work, commit progress and identify the missing handoff. Check again on resume. Do not restart the rejected candidate campaign, grant an untested fallback eligibility or automatically change any default.
