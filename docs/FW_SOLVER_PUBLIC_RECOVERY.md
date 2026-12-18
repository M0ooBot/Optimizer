# Flying-wing optimizer · Second public development round

**Designer decision · 18 December 2026.** Deliver an opt-in flying-wing optimizer the designer can try on FW1 B. Start with a complete B06 evaluation, inspect the limiting cases in Plane UI, change one design parameter and compare both saved results. Preserve today's performance on comparable work. Pause speed optimization while this workflow is being delivered.

This revision sets the immediate priorities for A, B and C after the withheld FREEZE on `3f273682`. Use public inputs only. Keep legacy as default, the original verification authority, historical evidence, W9 and the sealed blind split. The [first parallel plan](FW_SOLVER_PARALLEL_PLAN.md) and registered M8 rules still govern formal qualification. A successful public trial makes no release, ranking or flight claim.

## What the designer should be able to try

1. **Run an aircraft.** From a clean installed package, open a real FW1 B export, preview the bound revision and mission, and run `fw-successor-routine-v1` with the opt-in `stock-direct-v2` configuration. Keep `stock-direct-v1` as the explicit reference. Show progress, cancellation and the saved result. Keep shortcuts, private binaries and scheduler experiments off. Never switch engines silently.
2. **Understand a limitation.** Open the saved run in Plane UI. Trace the limiting trim, stability and signed roll cases to their conditions, margins, plots and underlying values. Show CG coverage, power, low-speed support and warnings. Distinguish a modeled failure from missing support. Demonstrate one targeted recheck and an export that agrees with the saved reader. Reopening results must work without another solve.
3. **Try an edit.** Supply the editable B06 parameter file and pin the tested Wing Builder and Airfoil Converter versions. Provide the exact export steps. The previous example used Optimizer `0cc24c4a`, Wing Builder `06946dca` and Airfoil Converter `d77bbdf4` (M7 `workflow/rebind-b06.md`). State the expected benefit and a reason to withdraw it. Change only `wing.washout_deg` from 2.5° to 3.5°. Re-export, recompute dependent geometry, mass, inertia and CG, then evaluate the new revision separately. Preserve the parent.
4. **Compare the two designs.** Reopen both saved v2 revisions in Plane UI after closing the original session. Verify each revision, run ID and selected case. A targeted recheck of the parent cannot stand in for the edited wing. Provide an installed command or UI action that compares matched conditions, identifies unmatched rows and reports trade-offs in load distribution, trim, roll travel and power. Verify the comparison against the saved values. A rejected or inconclusive edit is useful. Do not hard-code the earlier verdict.
5. **Hand it to the designer.** Deliver the tested package and UI revisions, editable example and exports, catalog and mission inputs, runnable launch and evaluation commands, comparison steps, elapsed times, known limitations, cancellation and rollback to legacy. Test the instructions from an installed setup without a source checkout or study scripts. The previous `compare_to` field adds display context only. If the installed comparison is missing, A implements it before handoff.

## Runtime policy for this iteration

**No regression on comparable work.** The designer's roughly 13-minute B06 experience and 15-minute concern describe the current experience. Neither number is a universal deadline, a cancellation timer or permission to slow down. A move from 13 to 14 minutes on equivalent work needs investigation even if it stays below 15. Judge B19 against its own baseline.

| Reference | What it establishes |
|---|---|
| B06 parent 754.957 s and washout edit 755.342 s | Two separate stock-direct-v1 evaluations in M7 `workflow/b06/shape-comparison.md`. Each is about 12 min 35 s. They are different aircraft inputs. |
| B06 A08 reply 728.266 s | Development observation in M7 `recovery/STATUS.md`. Plane UI timed out before final verification. Keep this observation separate from accepted comparisons. |

- Compare the installed `stock-direct-v1` reference with `stock-direct-v2` **on the same aircraft revision**. Match mission, physical work, diagnostics, hardware, worker limits, storage, client and cold or warm state. Pin the reference before testing. Check for shared slowdowns against comparable historical runs before accepting a new baseline. Record any required correctness changes. Never use the edited aircraft as the timing control for its parent.
- Keep **two timing rows**, one for the 2.5° parent and one for the 3.5° edit. The three planned evaluations provide a new v1/v2 pair for the parent only. For the edit, use the historical 755.342 s observation only if C verifies comparability. Otherwise record its timing comparison as unresolved. Obtain a matching v1 edit run before claiming parity if no usable control exists. The walkthrough can proceed without that claim.
- Measure each evaluation from submission through committed client receipt, including queueing, preparation, solving, diagnostics, publication, cleanup and delivery. Also record complete CG, UI opening and export times separately. Do not move work outside the clock, omit cases, suppress evidence or substitute provisional CG to improve a time.
- Use the actual workflow runs first. Record both elapsed times and their difference per workload. Keep all attempts. A single pair is preliminary. Investigate apparent slowdowns with matched repeats and report the paired changes and spread. A reproducible slowdown blocks recommendation of that path until corrected. Mark missing, noisy or unmatched evidence unresolved. Do not average a regression away across designs or claim parity from one run. Apply the [M9 timing rules](FW_SOLVER_SPEED_TRIALS.md#rules-for-every-timing-claim) for formal performance claims.
- Continue recording misses against the original 90 s complete-CG and 300 s delivery targets. Defer pursuit of both targets, storage speed targets, acceleration and scaling trials. These targets do not gate the experimental walkthrough. Keep existing resource, cancellation, integrity and cleanup controls. Finish valid work and retain overruns.

## Start three fresh chats

Open three **new** chats in the local Optimizer project. Paste one block into each. Starting B and C before A makes it easier for A to find both reviewers without a check-in. Each block grants its own limited authority when sent by the designer. Reading this file alone starts nothing. Leave all previous chats, timers and workers inactive. The new trial identifier is `FW1B-TRY-1218-K7`.

### A · Installed optimizer and Plane UI

```text
FW1B-TRY-1218-K7 A | Installed optimizer
Use this exact first line as your chat title. Work in C:/Users/M0obo/.codex/worktrees/fw-m7/Optimizer on codex/fw-m7-integration from checkpoint 2c30a338 or its descendant. Read git show codex/fw-public-recovery:docs/FW_SOLVER_PUBLIC_RECOVERY.md and follow the fresh-chat startup checks before merging the plan.
Deliver the editable B06 example, installed stock-direct-v2 workflow, Plane UI readback and parent versus washout comparison. Preserve the pause record and drafts. I authorize local implementation, tests, commits and the bounded public B06 runs after the plan's A/B trial decision and live checks. You alone operate the shared heavy workload. You may message only verified new B and C chats for this trial when they have a specific action to take. Start offline. No old chats, blind work, pushes, timers or speed experiments.
```

### B · Independent public review

```text
FW1B-TRY-1218-K7 B | Independent review
Use this exact first line as your chat title. Work in C:/Users/M0obo/.codex/worktrees/fw-m8/Optimizer on codex/fw-m8-evaluation from checkpoint 54f42a9e or its descendant. Read git show codex/fw-public-recovery:docs/FW_SOLVER_PUBLIC_RECOVERY.md and follow the fresh-chat startup checks before merging the plan.
I authorize independent offline public checks, tests and local commits. Review the B06-only scope with A, then verify the saved parent and edit, limiting cases, installation, warnings and trade-offs. Keep the blind split sealed. You may message only verified new A and C chats for this trial when they have a specific action to take. Start with existing public evidence. No old chats, live dispatch, pushes, timers or speed experiments.
```

### C · Runtime regression review

```text
FW1B-TRY-1218-K7 C | Runtime review
Use this exact first line as your chat title. Work in C:/Users/M0obo/.codex/worktrees/fw-m9/Optimizer on codex/fw-m9-performance from checkpoint 6a76938d or its descendant. Read git show codex/fw-public-recovery:docs/FW_SOLVER_PUBLIC_RECOVERY.md and follow the fresh-chat startup checks before merging the plan.
I authorize offline analysis of public timings, lightweight tests and local commits. Establish the parent and edit references now. Review A's actual v1/v2 receipts when available. Flag slowdowns or unresolved comparisons separately. Do not wait for accelerated deployment or TIMED 2. You may message only verified new A and B chats for this trial when they have a specific action to take. No old chats, blind work, live dispatch, pushes, timers or speed experiments.
```

## Fresh-chat startup checks

1. Work only in your assigned existing worktree. Check `git status --short --branch`, `git worktree list`, the current revision and `git merge-base --is-ancestor <checkpoint> HEAD`. Verify the common Git directory belongs to the local Optimizer project. Read applicable `AGENTS.md` files and your own `docs/studies/fw-integration/m7/recovery/STATUS.md` (B uses `m8`, C uses `m9`). Preserve local changes. Resolve a wrong path, branch or ancestry before making changes. Do not reset, recreate or switch the shared worktrees.
2. **A** reads the pause entry at `2c30a338`. The seven listed local files were outside that commit. Preserve any available drafts and compare their hashes with the pause record before use. Mark missing or changed drafts unverified. A clean Git status cannot establish that they were saved. Use `0ac5e751` as the last complete A handoff. Revisit unfinished test infrastructure only if needed for this trial. **B** retains the offline-only scope of `54f42a9e`. **C** uses the current direct workflow independently of the historical acceleration hold.
3. Record the starting revision and resolve `git rev-parse codex/fw-public-recovery`. Confirm this trial identifier is in the plan at that SHA. Merge that exact planning revision locally once with `git merge --no-edit <planning-SHA>` if it is absent and the merge is safe. Record the SHA in your own handoff. No permissions, delegation, background jobs or operational approvals carry over from another chat.
4. Begin independent offline work immediately. Before sending a message or starting live work, use the Codex app's `list_threads` to verify fresh assignments on the same host and project. Match the exact trial tag, role and title. If needed, check the new chat's opening user assignment for the correct worktree. Keep thread IDs local. Never guess, contact a previous chat or send a test message. If a peer is absent or ambiguous, continue independent work and report the specific blocked action when needed.

## Direct messages between chats

**Send only when the recipient can act now.** Use `send_message_to_thread` with the verified destination and host. Ask for a concrete decision, review or fix. Include the commit, evidence path, requested action and any blocker in one short message. Send only to the person doing that work. If A is waiting on both reviews, B and C should record their findings in Git. The reviewer who sees both complete sends A one request to finish the handoff, citing both records. Report a blocking defect to A immediately if work must stop.

- Keep starts, progress, lock acquisition, delays, completion and release in local records. Never send routine notifications, greetings, acknowledgments, availability questions, test pings or duplicate reminders. No mandatory message preamble, group broadcasts or automatic reply chains.
- A requests B's decision on the proposed B06 scope. B returns the decision once so A can act. Once parent and edit evidence is ready, A asks B to verify the engineering and C to check the timings, each in a single message. Combine related findings. Read the latest status before sending to avoid duplicates.
- When blocked, record the next dependency and end the turn. No polling, scheduled wake-ups or messages merely to keep a chat alive. If delivery fails, leave the actionable handoff in the role's status and report the gap. Never infer acceptance from silence. Do not send private data, sensitive paths or thread IDs.

## Safeguard against simultaneous starts

**A alone runs heavy jobs for this trial.** This includes native solves, builds, large replays and disk-intensive checks, with all subprocesses. B and C work offline on small public records. If either needs a heavy check, give A the exact bounded operation and what it will resolve. Keep expensive background copies and hashing out of timing windows. The shared lock protects against collisions without waking other chats.

Keep A's existing atomic `fw-solver-native.lock` solely as a race safeguard. Run the following from the assigned Windows-linked worktree in PowerShell with the same default WSL distribution for all sessions. Substitute your own owner label. Keep this interactive terminal open with persistent stdin (TTY). EOF can terminate the holder immediately after it prints reserved.

~~~powershell
$common = git rev-parse --path-format=absolute --git-common-dir
if ($LASTEXITCODE -ne 0) { throw 'Cannot locate the shared Git directory' }
$linuxCommon = wsl.exe --exec wslpath -u $common
if ($LASTEXITCODE -ne 0) { throw 'Cannot resolve the shared directory in WSL' }
wsl.exe --exec python3 -B tools/fw_m7_reserve.py $linuxCommon 'A public correctness'
~~~

1. Check for active work and confirm the common directory is the main Optimizer `.git` on this device. Never use a clone's lock. Require **reserved** from your own holder. A busy directory, missing owner data or any error blocks dispatch. Read `fw-solver-native.lock/owner.json` if available. Leave other sessions' locks untouched. Continue offline work and report an unresolved conflict to the designer.
2. In a second terminal check capacity, outstanding memory claims, external CFD and host load. Use at most eight logical CPUs, five workers, one math thread per library and 12,288 MiB including the coordinator. Do not stop or change CFD. After preflight and immediately before dispatch, verify the holder's host, owner, PID and start against the marker and live process. Track workload, writer and monitor PIDs and start times locally. If the holder exits, stop admitting work and protect the lock through cleanup. Record contamination and withhold affected timing conclusions.
3. After workers, monitors and writers finish, verify cleanup and retained evidence. Type `release` in the original holder, confirm **released** and record it locally. Release before awaiting any review or feedback. Preserve valid work through overruns.
4. An interrupted holder leaves a visible lock. Check original host, owner, PID, start and children. Only the owner may clear its verified abandoned lock after cleanup. Never expire a lock by time. This mechanism cannot stop unrelated software.

## Sequence and restart rules

Use the existing recovery records under `docs/studies/fw-integration/m7/recovery/STATUS.md`, `m8/recovery/STATUS.md` and `m9/recovery/STATUS.md`. Commit each deliverable before citing its SHA. Include UTC time, protocol, inputs, measured results and next dependency. Use the [message rules](#direct-messages-between-chats) for requests that require action. Verify cited revisions with `git show <branch>:<path>`. Never rewrite sealed studies or edit another session's records.

**Use existing evidence.** INTERFACE, SCOPE REVIEW, PUBLIC CHECKS, STORAGE BASELINE and the focused switch comparisons already exist. Carry forward the rejected shortcuts, incomplete A08 browser check and open discovery findings. Check the latest session holds before live work. Preserve interrupted drafts separately. The original B06 comparison demonstrates the workflow on v1. The corrected installed v2 walkthrough remains outstanding.

**B06 trial decision before dispatch.** A proposes and B independently reviews one bounded trial covering the B06 parent (v1 and v2), the edit (v2), the targeted recheck and reader checks. Specify any conditional v1 edit control or matched repeat and its trigger in advance. Record the scope and decisions in the two status files. The historical M7 `recovery/INSTALLED-STOCK.md` two-wing comparisons and optional switches remain qualification work. This public example has its own record and cannot clear those holds.

Pin the input, package, UI, configuration and resource limits. For each relevant open issue, including Linux process identity and Windows launch identity, identify how to verify it or document why the trial does not depend on that path. Cover safe cancellation, cleanup, storage, saved-data integrity, selection and export. Resolve any applicable blocker before the affected operation. If blocked, name the failing check and narrowest fix. The old A08 run, synthetic browser controls and offline reviews cannot authorize or replace an installed trial.

| Next step | Deliverable | Acceptance for the public trial |
|---|---|---|
| 1. A prepares the installed example | Pin the editable source, exporters, package, UI and commands. B reviews the trial scope. C checks the two historical references. | Record the B06 trial decision. Reuse proven checks. Tie new infrastructure to a specific blocked step. |
| 2. A runs the walkthrough | Evaluate parent v1, parent v2 and edited v2. Save and reopen both v2 designs. | Verify actual browser selections, exports and saved values. Run the installed comparison. Preserve evidence and explain all changes in coverage, margins, warnings or limiting conditions. |
| 3. B and C review the same results | B checks the setup, failures, limiting rows and trade-offs. C reports each revision's control, times, change and uncertainty. | Resolve material discrepancies before relying on affected results. Keep unmatched timing rows open. |
| 4. A hands over the trial | Deliver the tested example and its review with exact revisions, limitations and runtime status. | Verify the designer can repeat the steps using the installed tools and return to legacy. State what remains unverified. |

The trial can proceed on verified public scope while broader testing remains open. Report timing uncertainty explicitly. Never present an unmeasured path as meeting the no-regression requirement. If a dependency is missing, release the machine after cleanup, continue independent light work and record the missing handoff.

## Work packages

Use the relevant checks below for the example. Preserve the full requirements for later qualification. Broader sampling, blind-environment preparation, accelerated comparisons, TIMED 2 and M10 are outside the immediate designer handoff.

### A · Correctness and integration

1. **Separate the mechanisms.** Reuse the B06 and B19 saved replays and focused comparisons. Recheck affected cases when inputs, methods or implementation change. Track identical physical roles, trim inputs, direct support, retractions, missing measurements and governors. Keep powered-only, roll-only and combined shortcuts disabled for the walkthrough.
2. **Signed roll.** On B06 the predicted worst OFF parent ended with an empty travel interval. Six high-offset LEVEL, FULL and STEADY direct failures became estimates. Reconsider remaining parents after every validation or invalidation. Separate analytical stops from native balance failures. Check both signs, speeds and pitch edges, rerank after shared travel changes and verify credible failures and competitors. Use exhaustive direct work when selection cannot prove the limiting case. Respect finite work limits. Keep insufficient evidence unresolved. Do not tune the 0.25° cutoff to B06.
3. **Power and residuals.** Recover the two seed gaps with a bounded direct route where supported. Preserve conditional W3 evidence when strip data prevent overall resolution. Reconstruct the 16 B19 and 17 B06 residual sign crossings without double-counting body Y. Separate tiny equilibrium remainders from physical directions and requirement margins. Retain the exact-sign rule for the current evaluation. Any alternative needs independent justification, prospective registration and new evidence.
4. **Missing support and installation.** Explain retracted CG and unavailable low-speed observations by case and cause. Distinguish implementation defects, missing inputs, numerical limits and unresolved physics. Show motor, thrust point and disc stations in Plane UI with interference and required cutouts. Keep uncut aerodynamic and mass models. Retain promising designs with overlap. W9 stays open through final CAD checks including 15 mm post-cut disc clearance.
5. A owns service and evidence schema changes and pins the tested UI, binaries, wheel and configuration. Publish the experimental walkthrough separately from any later qualification candidate.

### B · Independent public challenge and readiness

1. Preserve the original SPLIT, scorecard and failed first-round disposition. Keep all private data and telemetry outside shared Git and synced locations. Announce only public work. Check every changed package, binary, method and runtime scope under the registered policy. Reaffirm SCOPE REVIEW on the exact candidate and halt affected tuning if the split or domain must change.
2. Reuse the 16 registered public variants and preselected missions. Prioritize affected checks for the B06 example. Preserve the wider CHALLENGE set and its original selections for CORRECTED DIRECT.
3. Independently reconstruct physical inputs, mass, inertia, force and moment closure, strip integrals, power, stability and travel. Rank limiting rows from raw data. Reuse published fault controls for a common wrong winner, lost conditional failure, stale geometry, swapped loads, missing vector and sign reversal into disposable controls. Require detection and an explained asymmetric negative control. Keep challenges beyond B06 for later qualification. Distinguish a tied margin from omitted support.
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
| 4 | B publishes PUBLIC REVIEW. C publishes TIMED 2. B then publishes READINESS. | Both inspect the same candidate. Keep heavy jobs separate under the shared lock. B verifies TIMED 2 evidence and rechecks the actual storage and time budget before issuing READINESS. |
| 5 | A publishes GO FOR REVIEW or HOLD. | Account for all gates, failures, resource readiness and permitted scope. GO FOR REVIEW is a recommendation only. A later explicit FREEZE under the original plan is still required before blind work. |

**Required comparisons.** D is stock direct. Label accelerated direct AD. Compare D and AD on identical work using M9 exact equivalence. When reductions and acceleration are combined, also measure R (stock reduced) and F (accelerated reduced). Apply the registered M4 numerical and decision gates independently to D versus R and D versus F. Require exact M9 native equivalence for R versus F. Hold workload, schedule, worker settings and evidence policy fixed within each binary-only pair. Measure scheduling changes separately. Do not transfer an AD result to F or grant eligibility to an unmeasured fallback.

If missing a dependency, release the machine after cleanup, do independent light work, commit progress and identify the missing handoff. Check again on resume. Do not restart the rejected candidate campaign, grant an untested fallback eligibility or automatically change any default.
