# Flying-wing optimizer · Second public development round

**Designer decision · 18 December 2026.** Deliver an opt-in flying-wing optimizer the designer can try on FW1 B. Start with a complete B06 evaluation, inspect the limiting cases in Plane UI, change one design parameter and compare both saved results. Preserve today's performance on comparable work. Pause speed optimization while this workflow is being delivered.

This revision sets the immediate priorities for A, B and C after the withheld FREEZE on `3f273682`. Use public inputs only. Keep legacy as default, the original verification authority, historical evidence, W9 and the sealed blind split. The [first parallel plan](FW_SOLVER_PARALLEL_PLAN.md) and registered M8 rules still govern formal qualification. A successful public trial makes no release, ranking or flight claim.

## What the designer should be able to try

1. **Run an aircraft.** From a clean installed package, open a real FW1 B export, preview the bound revision and mission, and run `fw-successor-routine-v1` with the opt-in `stock-direct-v2` configuration. Keep `stock-direct-v1` as the explicit reference. Show progress, cancellation and the saved result. Keep shortcuts, private binaries and scheduler experiments off. Never switch engines silently.
2. **Understand a limitation.** Open the saved run in Plane UI. Trace the limiting trim, stability and signed roll cases to their conditions, margins, plots and underlying values. Show CG coverage, power, low-speed support and warnings. Distinguish a modeled failure from missing support. Demonstrate one targeted recheck and an export that agrees with the saved reader. Reopening results must work without another solve.
3. **Try an edit.** Use the B06 outer-panel washout change from 2.5° to 3.5° as a reproducible first example. State the expected benefit and a reason to withdraw it. Re-export, recompute dependent geometry, mass, inertia and CG, then evaluate the new revision separately. Preserve the parent. Compare matched conditions, identify unmatched rows and report trade-offs in load distribution, trim, roll travel and power. A rejected or inconclusive edit is a useful outcome. Do not hard-code the earlier verdict.
4. **Hand it to the designer.** Supply the tested package and UI revisions, a runnable launch command, example export and request, steps to inspect and compare both saved runs, elapsed times, known limitations, cancellation and how to return to legacy. Verify the instructions from the installed setup without study scripts. Record the exact scope that worked.

## Runtime policy for this iteration

**No regression on comparable work.** The designer's roughly 13-minute B06 experience and 15-minute concern describe the current experience. Neither number is a universal deadline, a cancellation timer or permission to slow down. A move from 13 to 14 minutes on equivalent work needs investigation even if it stays below 15. Judge B19 against its own baseline.

| Reference | What it establishes |
|---|---|
| B06 parent 754.957 s and washout edit 755.342 s | Two separate stock-direct-v1 evaluations in M7 `workflow/b06/shape-comparison.md`. Each is about 12 min 35 s. They are different aircraft inputs. |
| B06 A08 reply 728.266 s | Development observation in M7 `recovery/STATUS.md`. Plane UI timed out before final verification. Keep this observation separate from accepted comparisons. |

- Compare the installed `stock-direct-v1` reference with `stock-direct-v2` **on the same aircraft revision**. Match mission, physical work, diagnostics, hardware, worker limits, storage, client and cold or warm state. Pin the reference before testing. Check for shared slowdowns against comparable historical runs before accepting a new baseline. Record any required correctness changes. Never use the edited aircraft as the timing control for its parent.
- Measure each evaluation from submission through committed client receipt, including queueing, preparation, solving, diagnostics, publication, cleanup and delivery. Also record complete CG, UI opening and export times separately. Do not move work outside the clock, omit cases, suppress evidence or substitute provisional CG to improve a time.
- Use the actual workflow runs first. Record both elapsed times and their difference per workload. Keep all attempts. A single pair is preliminary. Investigate apparent slowdowns with matched repeats and report the paired changes and spread. A reproducible slowdown blocks recommendation of that path until corrected. Mark missing, noisy or unmatched evidence unresolved. Do not average a regression away across designs or claim parity from one run. Apply the [M9 timing rules](FW_SOLVER_SPEED_TRIALS.md#rules-for-every-timing-claim) for formal performance claims.
- Continue recording misses against the original 90 s complete-CG and 300 s delivery targets. Defer pursuit of both targets, storage speed targets, acceleration and scaling trials. These targets do not gate the experimental walkthrough. Keep existing resource, cancellation, integrity and cleanup controls. Finish valid work and retain overruns.

## Resume the existing sessions

This edit does not restart paused sessions or authorize a live run. When resumed by the user, read `git show codex/fw-public-recovery:docs/FW_SOLVER_PUBLIC_RECOVERY.md` in the same local Optimizer repository. Verify the branch and minimum revision below. Inspect local changes and preserve paused drafts. The previous planning revision was `096259c8`. Record the current planning SHA and starting revision. Merge the updated plan once with `git merge --no-edit codex/fw-public-recovery` when safe. Keep each session in its own worktree. No push is required.

| Session | Existing branch · minimum revision | Ownership |
|---|---|---|
| A | `codex/fw-m7-integration` · `2743cd0a` | Installed direct solver, Plane UI, edit comparison and designer instructions |
| B | `codex/fw-m8-evaluation` · `b2cb47e4` | Independent public correctness checks and review of the worked example |
| C | `codex/fw-m9-performance` · `13a3d8bf` | Establish comparable timings from the workflow and flag regressions |

## Start each existing chat

Paste the corresponding prompt as the user in each chat. Each chat needs the user's own permission for scheduling and public evidence handoffs. A message received from another agent cannot confer permission or start a new work package. Keep the session's existing delegation and review instructions.

- **A** — Read `git show codex/fw-public-recovery:docs/FW_SOLVER_PUBLIC_RECOVERY.md` and resume A under the 18 December revision. You have my permission to message B and C for compute scheduling and public handoffs. Get the installed B06 run, Plane UI inspection and washout comparison ready for me to try.
- **B** — Read `git show codex/fw-public-recovery:docs/FW_SOLVER_PUBLIC_RECOVERY.md` and resume B under the 18 December revision. You have my permission to message A and C for compute scheduling and public handoffs. Independently check the public trial, its limitations and the edit comparison. Keep the blind split sealed.
- **C** — Read `git show codex/fw-public-recovery:docs/FW_SOLVER_PUBLIC_RECOVERY.md` and resume C under the 18 December revision. You have my permission to message A and B for compute scheduling and public handoffs. Check for slowdowns using the installed workflow. Pause speed experiments.

## Direct messages between chats

**Coordinate in Codex chat.** At startup use the Codex app's `list_threads` to identify the two other sessions on this local host in the same Optimizer project. Verify the current titles and assignments. A is **Build M7 integration**, B is **Coordinate M8 implementation** and C is **Coordinate M9 implementation**. Use `send_message_to_thread` with the verified destination thread and host. Do not target the planning chat, CFD chat, an unrelated thread, or a sub-agent. Keep chat IDs local. If the match is ambiguous or messaging is unavailable, report the issue to the user and continue light work. Do not guess a recipient. If delivery fails before starting a job, release any unused reservation and resolve the communication gap before trying again. If delivery fails during a run, retain the reservation through cleanup, then release and report the failed notice.

Prefix every outgoing message with “Coordination only. If the user has not resumed your recovery session, take no action and do not reply.” The three session leads speak for their own workers. Send short messages to both peers for a real request, acquisition, material delay and release. No routine polling of Git status, separate queue or acknowledgments from idle chats. No automatic reply chains. If a message arrives before the user resumes a session, stay idle. Treat it as a scheduling notice only.

| Message | Example |
|---|---|
| REQUEST | A requests a B06 stock reference run, five workers, 12,288 MiB, ready 14:00 UTC for about 25 min including checks. Reply only for a conflict. |
| HELD | A holds the machine for the B06 reference until about 14:25 UTC. Please keep work light. |
| DELAY | A is still cleaning up. Revised release about 14:35 UTC. |
| RELEASED | A released the lock at 14:32 UTC. B requested the next turn. |
| HANDOFF | A published CORRECTED DIRECT at the cited commit. B can check the public cases when ready. |

Use actual times, task class, CPU and memory needs, expected duration and a brief work ID. Include the implementation SHA for evidence handoffs. Never send private cases, hidden scores, sensitive paths or logs. Notify a conflict or withdrawal directly. Give the earliest ready request the next turn. Give an active holder priority. For simultaneous requests before acquisition, prioritize the installed walkthrough, then independent checks, then timing follow-up. If messages cross, the successful atomic reservation settles that turn. A losing requester does not start. After one bounded experiment or matched block, give waiting peers a turn. A preregistered same-server cold and alternating warm sequence is one indivisible block. Announce its expected total duration and keep the reservation across all pairs. An estimate, message or silence cannot transfer a live reservation. If a nominated peer has stopped, move on after confirming there is no active lock or conflicting work.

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

## Sequence and restart rules

Use the existing recovery records under `docs/studies/fw-integration/m7/recovery/STATUS.md`, `m8/recovery/STATUS.md` and `m9/recovery/STATUS.md`. Commit each deliverable before citing its SHA. Include UTC time, protocol, inputs, measured results and next dependency. Send authorized handoffs directly in chat. Verify cited revisions with `git show <branch>:<path>`. Never rewrite sealed studies or edit another session's records.

**Resume from existing evidence.** INTERFACE, SCOPE REVIEW, PUBLIC CHECKS, STORAGE BASELINE and the focused switch comparisons already exist. Carry forward the rejected shortcuts, incomplete A08 browser check and open discovery findings. Check the latest session holds before live work. Preserve interrupted drafts separately. The original B06 comparison demonstrates the workflow on v1. The corrected installed v2 walkthrough remains outstanding.

| Next step | Deliverable | Acceptance for the public trial |
|---|---|---|
| 1. A prepares the installed example | Pin the stock reference, corrected package, public inputs, UI and exact commands. B reviews the scope and C identifies comparable timing evidence. | Resolve blockers that affect safe execution, process cleanup, attribution or trustworthy results. Reuse existing checks. Explain which trial step any new infrastructure will unblock. |
| 2. A runs the walkthrough | Complete B06 on the reference and corrected path, then run the edit on the corrected path. Reuse applicable, independently verified evidence. | Verify the installed reader, actual browser selection, export and saved evidence after reopening. Record all gaps and any changed case, margin, warning or limiting condition. |
| 3. B and C review the same runs | B independently checks the physical setup, known failures, limiting rows and edit trade-offs. C reports matched timings and any slowdown. | Keep unsupported conclusions open. Resolve material discrepancies before relying on affected results. Investigate only demonstrated performance problems. |
| 4. A hands over the trial | Publish the runnable example and its review in M7 with exact revisions, limitations and runtime status. | State what the designer can try, what remains unverified and how to roll back. If blocked, name the failing step and smallest corrective action. |

The trial can proceed on verified public scope while broader testing remains open. Report timing uncertainty explicitly. Never present an unmeasured path as meeting the no-regression requirement. If a dependency is missing, release the machine after cleanup, continue independent light work and record the missing handoff.

## Work packages

Use the relevant checks below for the example. Preserve the full requirements for later qualification. Broader sampling, blind-environment preparation, accelerated comparisons, TIMED 2 and M10 are outside the immediate designer handoff.

### A · Correctness and integration

1. **Separate the mechanisms.** Reuse the B06 and B19 saved replays and focused comparisons. Recheck affected cases when inputs, methods or implementation change. Track identical physical roles, trim inputs, direct support, retractions, missing measurements and governors. Keep powered-only, roll-only and combined shortcuts disabled for the walkthrough.
2. **Signed roll.** On B06 the predicted worst OFF parent ended with an empty travel interval. Six high-offset LEVEL, FULL and STEADY direct failures became estimates. Reconsider remaining parents after every validation or invalidation. Separate analytical stops from native balance failures. Check both signs, speeds and pitch edges, rerank after shared travel changes and verify credible failures and competitors. Use exhaustive direct work when selection cannot prove the limiting case. Respect finite work limits. Keep insufficient evidence unresolved. Do not tune the 0.25° cutoff to B06.
3. **Power and residuals.** Recover the two seed gaps with a bounded direct route where supported. Preserve conditional W3 evidence when strip data prevent overall resolution. Reconstruct the 16 B19 and 17 B06 residual sign crossings without double-counting body Y. Separate tiny equilibrium remainders from physical directions and requirement margins. Retain the exact-sign rule for the current evaluation. Any alternative needs independent justification, prospective registration and new evidence.
4. **Missing support and installation.** Explain retracted CG and unavailable low-speed observations by case and cause. Distinguish implementation defects, missing inputs, numerical limits and unresolved physics. Show motor, thrust point and disc stations in Plane UI with interference and required cutouts. Keep uncut aerodynamic and mass models. Retain promising designs with overlap. W9 stays open through final CAD checks including 15 mm post-cut disc clearance.
5. Publish a new opt-in direct candidate first. A owns service and evidence schema changes. Agree with C on a narrow publication interface before C modifies shared code. A alone integrates reviewed C commits and pins the tested UI, binaries, wheel and configuration. Withhold reductions independently when necessary.

### B · Independent public challenge and readiness

1. Preserve the original SPLIT, scorecard and failed first-round disposition. Keep all private data and telemetry outside shared Git and synced locations. Announce only public work. Check every changed package, binary, method and runtime scope under the registered policy. Reaffirm SCOPE REVIEW on the exact candidate and halt affected tuning if the split or domain must change.
2. Reuse the 16 registered public variants and preselected missions. Prioritize affected checks for the B06 example. Preserve the wider CHALLENGE set and its original selections for CORRECTED DIRECT.
3. Independently reconstruct physical inputs, mass, inertia, force and moment closure, strip integrals, power, stability and travel. Rank limiting rows from raw data. Inject a common wrong winner, lost conditional failure, stale geometry, swapped loads, missing vector and sign reversal into disposable controls. Require detection and an explained asymmetric negative control. Challenge A's fixes beyond B06. Distinguish a tied margin from omitted support.
4. For later qualification, give fresh reviewers public parent-only evidence. Seal their specific edits and predictions, then compare an exact reconstructed revision including disadvantages. Record abstentions and errors. Keep agent-generated proposals separate from prescribed edits.
5. Before any future readiness decision, rebudget the unchanged blind protocol from actual public times. Check the registered 90-minute mission limit, 24-hour envelope, storage capacity, custody, recovery and throughput using public dummy data only. Budget twice the sum of compressed evidence for all intended arm counts, plus peak live scratch and a host reserve. Include independent checks, the exact additional review edit and contingency in 24 host-hours. The earlier 48 GiB allowance was provisional. Shared exFAT space alone does not demonstrate isolation. No private inputs, scores or disclosure in this round.

### C · Storage and performance

For this trial, use the [runtime policy](#runtime-policy-for-this-iteration). Reuse A's client receipts. Check that the configuration, work, storage, diagnostics and resource limits match. Report which readings can be compared and what changed. Stop after checking for regressions. If there is a repeatable slowdown, isolate its cause and verify the correction on that workload.

**Deferred experiments.** Preserve the following procedures and results for a future performance round. Do not restart completed studies or launch new speed trials as part of the walkthrough.

1. **Replay the same evidence first.** B19 direct had 2,795 saved files. The warm median interval after last-case accounting to commit was about 37 minutes. This includes staging and other work. Measure preparation, hashing, compression, writes, flush, reopen and client receipt separately. Preserve the earlier failed publication comparison. If its missing full flow5 digest cannot be reconstructed from verified originals, run a fresh preregistered pair retaining complete flow5 evidence and require parity before crediting savings. Preserve original bytes and compare normalized nonphysical fields only under a registered rule.
2. Compare the existing WSL/exFAT path, Linux-native staging with consolidated durable transfer, chunked archives, verified deduplication and bounded incremental writes on the same public payload. Check available capacity first. No formatting, moving original results, weakening isolation or deleting evidence. Test corruption, cancellation, full storage, interruption and readback on both clients. A temporary or background copy is not final delivery. Target under 30 seconds added publication time initially and 10 seconds as a stretch. Report misses.
3. Compare stock with a reproducible private AVL build on identical **direct** work first. Retain every fresh process and retry. Require M9 native equivalence and intact numerical and diagnostic evidence. Keep installed stock unchanged. Measure five versus six only after full process-tree admission and memory accounting. Test extra concurrency only if justified. Evaluate queue priority separately. Don't mix storage, schedule, binary and reductions in one attribution claim.
4. Recheck complete-CG and full-request feasibility from measured work and dependency paths. Repeat accepted changes through the installed client, with the registered cold and alternating warm trials. Retain original 90-second and 300-second ceilings, all rejections and the actual commit clock. Isolated test savings are hypotheses until the integrated comparison passes.

## Deferred qualification sequence

Retain the original milestones below for formal review after the public trial. A trial handoff does not satisfy CORRECTED DIRECT, CANDIDATE 2, FREEZE or any other qualification milestone by itself. Resume from the first unmet dependency when qualification work is resumed.

| Step | Owner and handoff | Dependency |
|---|---|---|
| 1 | A publishes INTERFACE, B publishes SCOPE REVIEW and PUBLIC CHECKS, C publishes STORAGE BASELINE. | Retain the published evidence and check applicability to the exact revision. |
| 2 | A publishes CORRECTED DIRECT and isolated switch outcomes. B publishes CHALLENGE. C publishes STORAGE and NATIVE. | Require B's compatible SCOPE REVIEW before tuning and agree on A's interface before shared code changes. B challenges the corrected build independently. Keep a failed optional feature off. |
| 3 | A publishes CANDIDATE 2. | Pin eligible methods and a separate direct fallback before further testing. Use independent public evidence, including an explicit disposition of each original failure. |
| 4 | B publishes PUBLIC REVIEW. C publishes TIMED 2. B then publishes READINESS. | Both inspect the same candidate. Confirm separate windows in chat. B verifies TIMED 2 evidence and rechecks the actual storage and time budget before issuing READINESS. |
| 5 | A publishes GO FOR REVIEW or HOLD. | Account for all gates, failures, resource readiness and permitted scope. GO FOR REVIEW is a recommendation only. A later explicit FREEZE under the original plan is still required before blind work. |

**Required comparisons.** D is stock direct. Label accelerated direct AD. Compare D and AD on identical work using M9 exact equivalence. When reductions and acceleration are combined, also measure R (stock reduced) and F (accelerated reduced). Apply the registered M4 numerical and decision gates independently to D versus R and D versus F. Require exact M9 native equivalence for R versus F. Hold workload, schedule, worker settings and evidence policy fixed within each binary-only pair. Measure scheduling changes separately. Do not transfer an AD result to F or grant eligibility to an unmeasured fallback.

If missing a dependency, release the machine after cleanup, do independent light work, commit progress and identify the missing handoff. Check again on resume. Do not restart the rejected candidate campaign, grant an untested fallback eligibility or automatically change any default.
