# Flying-wing optimizer • Three-session implementation plan

16 December 2026 · Master specification for M7–M10 · Optimizer baseline `6608412a2b4af704bde5066227737d0f7b31fdac`

**Outcome.** Deliver an opt-in routine that evaluates a real exported aircraft, identifies limitations and lets the designer compare a specific shape change with its parent. Demonstrate which decisions survive independent testing on unseen designs. Keep legacy as the default. M10 is a decision after the three sessions converge.

This plan governs order, ownership, blind testing and release. It incorporates the Astra review. The linked specifications supply the detailed requirements. Where an older instruction conflicts, follow this plan. Follow the project AGENTS.md for FW1 B.

## Launch three sessions

Use the same local Optimizer repository. Start each session from the **local** branch `codex/fw-solver-m7-plan` at its original planning commit. Verify its parent is the M6 baseline above. Record that planning SHA in each handoff. Create one separate worktree and branch per row using the workspace's worktree rules. Reuse the assigned worktree when resuming. Leave the planning branch, the designer's checkout and all M0–M6 archives untouched.

| Session | Branch | Main responsibility | Detailed instructions |
|---|---|---|---|
| A · M7 integration | `codex/fw-m7-integration` | Make the complete solver usable. Own the combined candidate and M10 report. | [M7 and M10](FW_SOLVER_INTEGRATION.md) |
| B · M8 independent evaluation | `codex/fw-m8-evaluation` | Build the independent checks, hold the private designs and score the frozen candidate. | [M8](FW_SOLVER_GENERALIZATION.md) |
| C · M9 performance | `codex/fw-m9-performance` | Reproduce the native speedup and measure isolated changes on public designs. | [M9](FW_SOLVER_SPEED_TRIALS.md) |

### Prompts to paste into separate sessions

**A** — Read `git show codex/fw-solver-m7-plan:docs/FW_SOLVER_PARALLEL_PLAN.md`. Execute session A from that local branch in your own worktree. Publish the interface contract first. Implement the opt-in service and public workflow, integrate reviewed changes, then coordinate the freeze. Follow the handoff and stop rules.

**B** — Read `git show codex/fw-solver-m7-plan:docs/FW_SOLVER_PARALLEL_PLAN.md`. Execute session B from that local branch in your own worktree. Start the independent evaluator now. Keep blind cases and answers private, publish only commitments before scoring, and wait for the exact frozen candidate before any blind run.

**C** — Read `git show codex/fw-solver-m7-plan:docs/FW_SOLVER_PARALLEL_PLAN.md`. Execute session C from that local branch in your own worktree. Start build reproduction and public trace analysis now. Use the shared interface and timing rules. Submit isolated changes and measured results to A. Stay out of the blind evaluation.

## Order and handoffs

| Stage | A · Integration | B · Evaluation | C · Performance | Required before advancing |
|---|---|---|---|---|
| 1. Start together | Define supported exports, mission validation, configuration IDs, events, schemas, example request and observed response. Reproduce public audit findings. | Design independent input enumeration, scoring and fault injection. Inventory eligible families privately. | Reproduce stock and private builds in isolation. Analyze saved costs and memory. | A publishes **CONTRACT** and a public example. B and C reference its exact commit. |
| 2. Protect the evaluation | Build direct service and prove the public preview agrees with dispatch. | Check the support table, separate design lineages, give A and C a distinct public wing and commit the private protocol and split by digest. | Verify the unchanged historical build and define public trials. No new tuning yet. | B publishes **SPLIT** before threshold, schedule, binary or reduction tuning. A publishes **DIRECT** when the public client works. |
| 3. Public development | Resolve defects, add scoped investigations, run the parent/child/edit workflow, expose optional methods. | Validate the evaluator with public faults and controls. Keep private evidence sealed. | After SPLIT, tune on public data. After DIRECT, test through the real client. Submit isolated commits. | A accepts or excludes each change. B publishes **EVALUATOR READY** after proving the checks can fail. |
| 4. Integrated measurement | Publish **CANDIDATE** with exact integrated source, UI, configuration and binaries. | Verify compatibility without running private inputs. | Measure the actual CANDIDATE using the final service and submit **TIMED** with exact hashes and disposition. | A publishes **FREEZE** only after checking TIMED, EVALUATOR READY and public acceptance. Recheck affected tests after any change. |
| 5. Blind qualification | Freeze changes and preserve prior records. | Run the predeclared arms once, complete the blind reviews and seal scores before disclosure. Publish **SCORED**. | No tuning or competing benchmarks. | Score every attempted case. A failed or incomplete result stays visible. |
| 6. M10 review | Review the frozen build and prepare the release matrix and rollback evidence. | Check the stated scope against the scorecard. | Check the reported performance claims. | Record a decision for each method and supported use. No automatic default switch. |

**How sessions communicate.** Each owner commits a public `STATUS.md` under their own `docs/studies/fw-integration/m7/`, `m8/` or `m9/`. Append milestone name, UTC time, planning SHA, dependency commits, evidence paths, commands, outcomes, restrictions and next action. Commit a deliverable first and cite its SHA in the status entry. The status commit itself can be located from the branch. Keep operational requests in the owner's own file. B publishes only nonrevealing status and commitments before scoring.

Use local Git to read another session's status. For example, run `git show codex/fw-m7-integration:docs/studies/fw-integration/m7/STATUS.md`. Read the cited commits directly. Uncommitted changes in another worktree are invisible to this workflow. Do not assume automatic synchronization, messaging or resumption. If a dependency is absent, continue independent tasks and recheck at the next handoff. When blocked, commit progress and report the exact missing event and resume command or task. Never invent a successful handoff or wait indefinitely.

**One integration owner.** C may bring A's published DIRECT commit into C's branch. A imports only reviewed C implementation commits and keeps measurements linked to the tested revisions. B runs the evaluator against the exact frozen service in an isolated clean checkout or package. Keep evaluator code separate. A alone assembles the release and references B and C evidence by immutable commit. Never reset, force-push or edit another session's branch. No external publication is required.

## Session A · Own the service

**Do first.** Own `src/planeopt/` service, mission, roster, validation, storage, readers, MCP entry points, public schemas, client integration and related tests. Agree with C on the scheduler extension points, counters and feature switches before either modifies shared code. Coordinate any Plane UI changes in its own checkout. Record its exact revision.

- Run the [baseline audit](studies/fw_m8_baseline_audit.py) on the planning baseline. Resolve the [public findings](FW_SOLVER_GENERALIZATION.md#public-defects-and-controls-to-address-before-freezing). Separate aerodynamic input metadata from installed thrust and power. Trace all consumers. Test planner/roster agreement at 90°, duplicate declarations, missing metrics and opposite signed roll limiters.
- Implement `fw-successor-routine-v1` with stock direct first. Derive the mission from the bound revision. Verify the installed package works without study files. Preserve the legacy and M1 selectors, immutable parent and child evidence, cancellation, resource limits and rollback.
- Demonstrate public B19 and a second eligible design, including one exact geometry edit. Recompute dependent inputs. Inspect warnings, plots and arrays with and without Plane UI. Coordinate the single M7 CFD register and carry forward all ten IDs.

**Keep out.** No private cases, independent scoring code, edits to frozen records, silent engine fallback, changes to requirements, production ranking or full verification. Keep unqualified geometry diagnostics explicit. Preserve the uncut motor and propeller installation model and open W9 until actual CAD clearance.

## Session B · Own the blind evaluation

**Work independently.** Own evaluation tools, tests and evidence. Use a private location outside shared Git, developer worktrees, shared logs and synchronized evidence folders for inputs, answers and identifiable intermediate outputs. Isolate the candidate's temporary runs and telemetry too. If isolation is unavailable, stop before exposing the set. Never use a production eligibility, margin, governor or verdict function to supply its own expected answer.

1. **Freeze the split before tuning.** Follow [M8 sampling](FW_SOLVER_GENERALIZATION.md#81--split-by-design-ancestry). Withhold at least six independent parents across three families, one prescribed edit per parent and a separate reserve family. Record ancestry, near duplicates, exclusions, scoring code, thresholds, retries, budget and random seed. Publish a salted digest of a canonical private manifest. Keep the salt private until disclosure. A material scope change requires rechecking the split before tuning resumes.
2. **Independently find the limiting case.** Verify normalized geometry, hinge, section, control sign, thrust and reference mappings for every parent and edit. Recompute margins and rank all applicable rows from raw evidence, by speed, parent, pitch and sign as relevant. Investigate the union of independently found and reported limiters, ties and boundary cases. Use the independent decks required by M8. Inject the same wrong winner in both public comparison arms and require detection, alongside the existing fault tests.
3. **Keep reviewers blind.** Give fresh reviewers only the parent evidence and objectives. Exclude variant histories, direct answers and comparison metadata. Retain access traces and seal their specific proposed edits, predicted directions and withdrawal conditions before revealing results. Score prescribed variant selection and an independently proposed exact edit separately.
4. **Define useful evidence.** Predeclare constraint precedence, materiality, near ties, uncertainty, abstention and minimum informative pairs per claim. For a cross-family selection claim require a decisive, independently supported comparison in each claimed family and evidence of both improvement and regression across the campaign. Otherwise narrow the claim. An inconclusive edit gives no credit for successful advice. Never reward guessing or count abstentions as wins. Keep every missed failure, unsupported pass, false exclusion and decision reversal visible.
5. **After FREEZE only**, run the matrix below and deliver family-level results and disclosed provenance. Exposed cases become regression cases after a fix. Qualify the changed claim on fresh evidence. Leave unanswered physical questions open.

**Keep out.** No production fixes, threshold advice based on hidden results or interim scores to developers. Never change the test population to help a method pass.

## Session C · Own performance experiments

Own private build recipes, isolated scheduler experiments, profiling tools and performance tests. Use an isolated operator or clean build environment for reproduction and record actual independence. Put new policy code behind A's agreed interface. If editing an existing scheduler file is necessary, agree which session owns it first. Keep defaults untouched.

- **Check feasibility before tuning.** From archived private warm trials, grid plus cruise consumed 471.03, 454.33 and 438.03 native worker-seconds. At unchanged costs the median ideal minimum is 90.87 s with five workers or 75.72 s with six. The target is 90 s. For each workload calculate total required work divided by admitted workers and the longest dependency chain. Use the larger lower bound, accounting for opening work, overlap and memory. Never count a reused case twice.
- Reproduce the velocity-only change and byte checks. Test five versus six workers only when memory permits. Test scheduling separately and preserve launch and grid progress. Submit each change independently. Measure combined client delivery on A's exact CANDIDATE. Use the [M9 timing rules](FW_SOLVER_SPEED_TRIALS.md#rules-for-every-timing-claim).
- If private AVL fails, qualify stock timing independently. Record early evidence, complete CG and committed results separately. Keep all attempts, missed targets and resource pressure visible.

**Keep out.** No access to B's cases, no changes to solver installation, numerical limits, workload definitions, public APIs or default settings. No native process reuse, hidden shortcuts, lifting-line or CFD dispatch.

## Shared compute and qualification rules

**One heavy workload at a time on the same machine.** Before a benchmark, heavy native suite or blind campaign, announce its owner and window in the owner's status. Acquire an exclusive host-wide reservation shared across worktrees. Use an atomic create of the same lock directory under the absolute Git common directory, named `fw-solver-native.lock`. Record owner, host, PID and UTC start. Only its owner releases it after cleanup. Check a stale reservation with its owner. Never assume an old timestamp means it is safe to remove. Lightweight edits and offline tests can continue. Record external CFD and other host load. Repeat contaminated timing pairs in a clean window without interfering with the CFD investigation.

**Freeze the comparison matrix.** Before disclosure, A records each candidate fingerprint, the decision to be tested, the eligible fallback and rollback. B fixes the applicable arms and run order. Use identical inputs and diagnostics across compatible arms.

| Arm | Configuration | What the comparison establishes |
|---|---|---|
| D | Stock AVL, exhaustive direct work | Baseline correctness against independent M8 checks. Also evaluate as a standalone fallback if declared. |
| R | Stock AVL, candidate reductions and the same schedule and worker settings as F | D versus R measures shortcut error against the declared numerical and decision gates. |
| F | Candidate binary with the same workload and settings as R | R versus F measures native equivalence on matched work. D versus F measures end-to-end decision preservation. |

When reductions and binary both change, require all three arms on every blind parent and variant. Collapse identical arms only with a recorded reason. Require exact native evidence under the M9 rules. Investigate changed work or different operating points before claiming equivalence. Additional claims about individual switches need isolated evidence. With 12 designs, three arms require at least 36 complete mission runs before extra checks. Budget using measured public costs plus independent decks, repeats, storage and uncertainty. Insufficient budget reduces the qualified scope, never the disclosed denominator.

**M10 disposition.** A stock fallback must have its own predeclared M7 workflow, M8 scores, M9 timings and supported domain. A failed combined candidate cannot confer eligibility on a different combination. Record experimental-only, supervised use within a defined scope, or a recommendation for a later switch. Obtain explicit acceptance before changing any default. CFD can continue after closure. Reopen affected findings as evidence arrives. The [M10 release checklist](FW_SOLVER_INTEGRATION.md#m10--release-decision) remains in force.
