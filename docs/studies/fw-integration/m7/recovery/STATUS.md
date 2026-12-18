# M7 public recovery decisions

## INTERFACE · 2026-12-17 04:22:26 UTC

A resumed at `2743cd0a0140d47bff9e032e54ac2a1eb6c6c818` on the existing integration branch. The clean starting revision passed `git merge-base --is-ancestor 2743cd0a HEAD`. Planning `096259c8f668d299d4c4842638446d465fcfe200` entered via `git merge --no-edit codex/fw-public-recovery` at `1dd5be714beccd13b66ebe9964331bfb804d9b46`. The designer subsequently directed all coordination exclusively to the three Round 2 Agent chats, superseding the historical titles.

**[INTERFACE](INTERFACE.md) · `38b1db92f2db836a5585f66959050f8e99e24347`.** I accepted C’s study-only offline publisher proposal from `df9316cc1b9f718927684a4d1415251c1a592a96`. Replay a validated inventory, measure each phase and check restored bytes. A retains shared code, finalization, reader and receipt decisions. Independent review confirmed 12 local links and the original M7 B19 manifest inventory of 2,795 run files including 158 flow5 files. The M9 timed capture is a distinct baseline. No storage speed or durability claim follows from the interface.

C confirmed both nominal public exchanges for M9 `13a3d8bf6ddfde82a9f7caa6f723bac1bcf53c53`. Local `sha256sum` of the B19 and B06 exchange manifests matched C’s respective digests `5f792e47bfa8e7a593c3b30a99fe5097a18f30f664b6c75d018d9e4fc3deac31` and `1ee2f778f60015e0041ebb9d455b8f679d6231d8d8dd24d914eea2b254fa2115`. Decoded index authentication and focused public checks follow separately. Preserve the prior rejection of candidate `3f273682`, exact signs, the sealed split, legacy default, uncut aircraft and open W9. Require B’s compatible SCOPE REVIEW before tuning. No native work, blind run or FREEZE at this milestone.

## Public scope and test decisions · 2026-12-17 04:27:27 UTC

I verified B’s [conditional scope review](https://github.com/M0ooBot/Optimizer/blob/df5323b468fb8007e2fa9b480a1520fa2d00b4ed/docs/studies/fw-integration/m8/recovery/scope.md) and handoff `ffe64c706cc28c90ae390d5cde0984f9838d084e`. The domain, diagnostic eligibility, support requirements, sign rule, 0.25° comparison band and work limits stay fixed. B confirmed that distinguishing delivered thrust from the requested setpoint in versioned configurations fits this scope. Reopen scope review on any material departure.

**Decision on methods.** Preserve v1 and legacy. The proposed opt-in reference is `stock-direct-v2`. Compare the v1 direct control to this reference on matched inputs first. Record requested thrust independently from the delivered force, axis, station, moment and electrical quantities. Check the largest differences, exact signs, support, governor and verdict changes. Measure `stock-powered-v2` and `stock-roll-v2` separately against v2 direct, then `stock-reduced-v2` against v2 direct. The combined arm requires both separate gates. Keep the original direct and reduced timing evidence with its own package. No acceptance or time carries forward.

**Selected public checks before seeing v2 native outcomes.** Use the unchanged B06 and B19 nominal public missions and physical roles pinned by M9 `13a3d8bf`. Target the B06 warm-high and design-high initial LEVEL seed gaps and their OFF prerequisites, the warm-expected launch parents across both speeds, both signs and all three pitch settings on both designs, and the original distinct sign-crossing roles with their dependencies. Include shared travel changes, analytical stops, native balance failures, conditional W3 and W5 parent authority. Account for every remaining role when checking complete-CG retractions, unavailable low-speed measurements and full decision parity. Keep missing values separate from zero. Retain all invocations and failures. Check the four v2 configurations on focused cases before any full screen. B06 and B19 are the selected full public controls if focused tests pass. No additional design is preselected by A.

The first campaign’s B06 reduced selection trusted an OFF forecast that became an empty travel interval. Six measured failures were replaced by estimates. The two unsupported LEVEL seeds stopped before native work. The design-high direct comparison kept its conditional pitch-stop failure despite incomplete strip coverage. See [M9’s original evidence](https://github.com/M0ooBot/Optimizer/blob/13a3d8bf6ddfde82a9f7caa6f723bac1bcf53c53/docs/studies/fw-integration/m9/timing/b06/LAUNCH_ROLL.md). The exact-sign gate still counts 16 B19 and 17 B06 pitch crossings per prior pair, once each across the duplicate body-Y representation. These are baseline findings. No corrected build or optional switch is qualified here.

## Focused implementation checks · 2026-12-17 04:33:45 UTC

The [saved-index replay](REPLAY.md) at `993cf12a52f6d7286a6ad1cfc5b6c06c7e706910` passed 12 synthetic controls. An initial B06 cold index check reproduced 155 mission joins and 17 sign crossings before stopping at the progress join. The revised replay includes a control for signed observations without a milestone. Full paired checks remain separate.

**Reviewed development code.** The [power change](https://github.com/M0ooBot/Optimizer/commit/e8dda648c4a83dfe5a098f21e818173b433d1a23) separates delivered thrust and requested setpoint and recovers from missing or unusable prediction seeds within the existing caps. The [dispatch and roll change](https://github.com/M0ooBot/Optimizer/commit/5de9ea03a9380e465aff0b48d10c1c8fb819ffd2) adds the four explicitly enabled v2 configurations and [extension schema](experimental-v2.json). A provisional estimate cannot certify an omitted competitor. Exhaust unproven settings within bounds. Reassess each signed group using only authority-qualified margins. Keep inverted travel evidence separate from measured bracket failures. No change to the v1 selector or legacy default.

Independent review initially held power on scalar and vector disagreement and an unusable predictor seed. In four archived M7 casesets, the largest observed thrust difference was about 4.14 × 10⁻¹⁴ N with zero norm rejections in 176 rows. A synthetic 0.800 N request and 0.812 N delivery now round-trip through the working and installed readers. A separate regression rejected priority from a supported probe lacking parent authority. Review after corrections reported 30 power/runtime passes and 49 roll and v1 regression passes with five skips for affinity or missing staged inputs. Counts are from overlapping selections. The separate schema check validated 31 projected envelopes per v2 ID using the canonical registry.

Run the focused solver-free controls with the M7 QA environment using `python -B -m pytest -q tests/test_fw_power_recovery.py tests/test_fw_signed_roll_recovery.py` with `PYTHONPATH=src:.` in WSL. The simulated cases exercise all four configurations. No corrected native result, acceptance, timing claim or CORRECTED DIRECT handoff yet.

## Saved baseline verified · 2026-12-17 04:39:34 UTC

Under A-REPLAY-01 the [replay](REPLAY.md) at `03e07f067ea4bbf5ce729cec59adb50289986c9c` authenticated all 16 nominal saved indexes. The one-CPU B06 and B19 runs used the documented procedure with `--round all` in sequence. Independent review confirmed both compact projection hashes and the linked public findings. All four pairs per wing had identical crossing roles. The six B06 omitted failures and both pre-AVL seed gaps recurred in every pair. Provisional CG was superseded after the remaining grid and cruise evidence arrived. Neither wing had a qualified low-speed milestone. Retain the uncovered angles and the uncut installation as unresolved. The holder confirmed release after cleanup at 04:36 UTC.

The [operator checks](EXPERIMENTS-v2.md) at `8a795b22a04e0728ea89ebef56c839b43b492f2c` exercised the MCP preview with four v2 bindings and a mocked stock-roll-v2 save, mismatched child rejection and saved readback from a fresh server. The operator selection reported 24 passes and one skip for an unstaged B19 fixture. The numerical execution was a test double. Use this source revision for the first isolated wheel build.

I verified [B’s PUBLIC CHECKS](https://github.com/M0ooBot/Optimizer/blob/593bf4f69d6210515172aba542ac78ffa92b9353/docs/studies/fw-integration/m8/recovery/STATUS.md) and [C’s STORAGE BASELINE](https://github.com/M0ooBot/Optimizer/blob/fba7a7225899105b0c9c095ef33e96fb5c5b17fe/docs/studies/fw-integration/m9/recovery/baseline/README.md). B admitted 13 of 16 public challenges and observed the three expected rejections. The six fault controls detected their injected errors. C verified 2,795 B19 files twice, with 62.027 s spent on writing and renaming alone. Retain the missed storage targets and the original rejected comparison. Neither study establishes installed performance. Next are the installed bindings and targeted B06 tests. CORRECTED DIRECT remains pending.

## Installed package and native dependencies · 2026-12-17 05:01:29 UTC

**Build** [A-BUILD-01](build/README.md) at `389b73dc241512bb202ec0abbb046f014b7cc3ce` used source `8a795b22a04e0728ea89ebef56c839b43b492f2c` and reproduced the same wheel twice. Independent review checked all 794 package files against the source and all 799 wheel records. Wheel SHA-256 `6cee0a6d229fa53dd622e8ee1a36fa5712d4512880e1517378c4f7f307859522`, model SHA-256 `45db869c8666cc55272638b849597e649f94cb7026b3851e24674ae1b7e7cdb4`. Retain the backend warning and four unmet VSM distribution requirements present in both environments. The imports and pins were checked. Numerical diagnostics still need live evidence. Released after cleanup at 04:45 UTC.

**Flow5** [A-FLOW-01](FLOW5.md) at `57be3374ebec707d4584c1fdecaa08fead6c41e4` recovered the missing worker and three libraries with the exact original four hashes. The retained copies resolved in the loader with an empty temporary directory. The separate Qt application had a different digest and was not used. The build peaked at about 2,125 MiB under a 6,144 MiB limit. Released after cleanup at 04:57 UTC. No numerical equivalence credit follows from this recovery.

The [focused harness](focused/README.md) at `ee7b7b1ab3a58e520d9daf88d75379e8dd3c44d2` and [post-run seed reader](focused/VERIFY-SEED.md) at `4fcec0ec7a44170c6c752a601220ca94321fe849` passed 19 light checks on each of Windows and WSL. W3 requires a selected measured state with the original residual bounds, correct raw angles and retained force references. Do a plan-only preflight, then use the same installation on a fresh B06 seed run under one reservation. Retain original failed attempts. Require readback before relying on the results. Extended signed and sign runs remain separate, with the full integrated acceptance gates still open.

## Verified B06 seed result and decision · 2026-12-17 05:38:16 UTC

I accept the [B06 seed evidence](seed/README.md) at `651d32fa8d91f7f4bc21b116b06a7e067e6eb864` for the two named 8 m/s LEVEL cases and their OFF prerequisites. Source `8a795b22`, wheel `389b73dc`, original native identities as recovered in `57be3374`, harness `ee7b7b1a`. A-SEED-01 ended with 30 starts and 30 reaps across five arms. The initial reader `4fcec0ec` failed on the single-motor representation. [Corrected reader](focused/verify_seed_evidence.py) `c3b94c256628f3375e5d14290465f7703e4d044c` verified all 895 indexed objects and the 30 retained attempts without rerunning the solver under A-READ-01. Both reservations were released after cleanup.

The bounded v2 power route recovered both missing attempts. Design-high retained a conditional W3 failure at −15.103863° despite incomplete profile drag. Warm-high remained outside the supported envelope. Neither LEVEL case resolved overall. The new explicit 0.8 N request field accounts for the two classification-label changes. Applied thrust changed by at most about 5.56 × 10⁻¹⁶ N in the selected LEVEL observations. No signed roll setting, complete mission, timing target or historical sign-control set was qualified. Retain the independent [CG, low-speed and pitch analysis](SUPPORT.md) at `64d8f5e217d6ffbe8fbc927afd235120fc7672fc`.

**Hold all method promotions.** C’s [four offline variants](https://github.com/M0ooBot/Optimizer/blob/0abe51c500f001fe3180b0f7a22e85dd5d6440bc/docs/studies/fw-integration/m9/recovery/variants/README.md) reopened the target bytes but missed both targets. The [zero-publication sensitivity](https://github.com/M0ooBot/Optimizer/blob/3209fb7954233bf48c27957660a74538b69f6dea/docs/studies/fw-integration/m9/recovery/feasibility/README.md) shows all six historical stock-direct warm cases already exceeded the final limit by last-case receipt. Keep the direct reference and switches experimental. No eligibility, timing transfer, CORRECTED DIRECT, FREEZE or private execution.

[Storage calibration](focused/CALIBRATION.md) at `7425f1203f537f53f3aaadcbb337b06e645c103e` checked the approved public archives under A-CAL-01. The pre-staging estimates are 41,812,656,128 B on B06 and 59,553,841,152 B on B19. Revalidate actual free storage and the calibrated filesystem before dispatch. The [signed tool integration](focused/SIGNED.md) at `711990fa76b86327e838e40fed6132d736b7be5e` passed 46 light checks and four subtests. Signed and historical sign-control workloads require separate evidence. Preserve all attempts and share machine time between independent configurations.

## Public comparison protocol · 2026-12-17 05:56:41 UTC

B independently [replayed the B06 seed projections](https://github.com/M0ooBot/Optimizer/blob/a32da422ea048f603a2d3dd3bc792ad09df8ed64/docs/studies/fw-integration/m8/recovery/seed/README.md). I checked the [M8 disposition](https://github.com/M0ooBot/Optimizer/blob/66b992c7b35f4a3ae8f86025dad3f82c01ed6b67/docs/studies/fw-integration/m8/recovery/STATUS.md). Only the two LEVEL roles in the seed check had comparable pitch residuals. Neither changed sign or crossed exact zero. Both OFF roles lacked comparable residuals.

The designer authorized the complete public comparisons, yielding to B and C. Use the [single-arm runner](focused/CHECKPOINTS.md) at `5e0af916fde934487e6bd1e3f723a858cf7ef325` with the unchanged installed source and native pins for each focused group. The four groups are B06 historical pitch sign controls, B06 signed roll, B19 historical pitch sign controls and B19 signed roll. Per group use stock direct v1, then direct, powered, roll and combined v2 in that order. The design and motion inputs remain the original submissions. Close all dependencies freshly in each arm.

Each arm has its own request and reservation, fresh destination, three workers, eight logical CPUs (0–7), one math thread per process, 7,168 MiB aggregate memory limit and 5,400 s case-work deadline. Check admission and cleanup separately. Use the first authenticated arm to pin each group for the rest. Keep every failure visible. No borrowed state, replacement of an incomplete attempt, timing credit or cross-arm decision on an incomplete group. The one-worker seed results remain separate. No admission for blind testing.

## Decision on historical AVL coverage · 2026-12-17 06:17:17 UTC

I accept [the 36 additional fixed-deck pairs](AD-COVERAGE.md) at `956e165223d8e4cb7911b878b35639450405fb7d` **for the build-1 historical screen only**, under [B’s conditions](https://github.com/M0ooBot/Optimizer/blob/1a96d8d035c5fb229fa376ca5056bde0fa1b152c/docs/studies/fw-integration/m8/recovery/STATUS.md). I verified [C’s historical gates](https://github.com/M0ooBot/Optimizer/blob/ed08fe397c0664df74c6dd19bd2adaf1909e000d/docs/studies/fw-integration/m9/recovery/native/historical/README.md). Retain the original three overlap flags and both conditioned initial-roll supplements. No clean first-pass roll timing or installed speedup is inferred.

C may prepare a complete immutable manifest. Before dispatch, require independent review of all 511 attempt, deck, exit and disposition bindings. Keep the 20 accepted pairs, the 16 additional B19 and 20 additional B06 pairs, and the 248 B19 and 207 B06 historical omissions explicit. Preserve analytical stops separately from native failures. No substitution. Require equivalent evidence for all additional pairs or reopen the affected scope.

Only five of 33 prior pitch reversals are represented in these historical deck selections. Track all 33 by physical role through the full stock comparison groups and corrected installed D/AD. Preserve every absence. Cover the omitted nominal pitch settings and the B19 LEVEL and STEADY signed parents. Withhold any claim for which the replacement evidence is insufficient. The full public stock controls, exact build and nine loaded-library checks, stock bridge, installed comparisons, readback, cold and warm timing, resource gates, independent challenge, B reaffirmation and [deployment review](AD-PLAN.md) remain required. No authorization for service integration, qualification, blind work or adoption follows from this decision.

## Interim stock controls and deployment requirements · 2026-12-17 06:32:31 UTC

The [first two B06 pitch controls](checkpoints/README.md) at `a6194d40ec5c05c9b8ef4c5be937cf68ac6aca97` each completed 33 roles, including the 17 requested roles, and 84 fresh AVL attempts with matching reaps. Both independent checkpoint readbacks passed. Retain the first pre-dispatch operator failure. Three arms remain in this group. No paired result or installed claim is available.

I adopt the [continuity check](continuity/README.md) at `8bc5f8c639cc2f1717bedcfa3bbfbb83dae56411` for reviewed five-arm reports. The historical-only check recovered 17 B06 and 16 B19 roles. Eight synthetic tests passed on WSL. The completed 20 fixed-deck pairs cover **two** historical pitch reversals. The earlier five-of-33 figure describes the **designated** selection of 56 pairs, conditional on all 36 additions passing. Keep all 33 in the fresh review.

I accept [the stock screen procedure](INSTALLED-STOCK.md) at `dda05d66bb21a4d894f22f9675a8c939eaa494c9` and [deployment requirements](AD-BINDINGS.md) at `dc2d4523261c12c54f97d794cc95e6b9fceb8c94` for planning only. Require independent focused results before the affected full screens. Preserve every exact-sign failure, unresolved case and missing comparison. Defer installed AD integration until the historical, actual binding and B review gates are met. No change to the running wheel, resource limits, legacy default, W9 or sealed split.

## B06 pitch decision · 2026-12-17 07:50:34 UTC

**Withhold powered-only and combined v2.** The [authenticated five-arm results](checkpoints/README.md) at `ced3c1f64b558a0c39dec81481302238fe393b6c` cover all 17 B06 historical pitch reversals, 33 jobs per configuration and 348 fresh AVL attempts. Independent public recomputation agreed. All 17 reversed again on both powered paths relative to direct v2, seven positive to negative and ten negative to positive. There were no exact-zero transitions. The largest absolute change was about 0.00018622 N·m at warm-high cruise, aft pack, LEVEL. These are small equilibrium residuals. The exact-sign rule still applies. Do not count the modeled Y alias twice or infer a new physical failure solely from a residual sign.

Direct v1 to direct v2 had no sign changes, with maximum absolute difference about 3.33 × 10⁻¹⁶ N·m. Roll-only v2 matched direct v2 exactly on these pitch observations. Advance both to the remaining focused checks. This does not resolve the six historical B06 signed failures or establish full support, qualification or timing. Keep all remaining registered focused arms to isolate behavior across both wings. No full-screen promotion of either failed switch.

I verified C’s [publication disposition](https://github.com/M0ooBot/Optimizer/blob/ae67a1ad/docs/studies/fw-integration/m9/recovery/STATUS.md). The prospective pair at `fc70927a018c97fb88dcceebb70a18e7e3727936` leaves the original rejection in place. Its isolated ext4 difference does not establish shared-storage or service performance.

## Historical build-1 disposition · 2026-12-17 08:26:34 UTC

I accept [C’s 36 additional fixed-deck results](https://github.com/M0ooBot/Optimizer/tree/94c70c3e338075152866af02c778307eafe9ca1c/docs/studies/fw-integration/m9/recovery/native/coverage/results) for historical coverage under `8bc9a81e`. I checked [C’s record](https://github.com/M0ooBot/Optimizer/blob/6a76938de14d440a5aaa2dcfa296b77426846d3e/docs/studies/fw-integration/m9/recovery/STATUS.md) and [B’s independent acceptance](https://github.com/M0ooBot/Optimizer/blob/52b0247f22115a56dd8c5f5aba9962ade8de5a89/docs/studies/fw-integration/m8/recovery/STATUS.md). All 56 selected pairs matched, 27 of 275 B19 and 29 of 236 B06. This covers five of the historical pitch roles. Keep all 455 omissions and all 33 pitch roles in scope as specified. Preserve six balance failures, two unstarted analytical stops and two raw-only roles.

The 56 pairs do not measure installed elapsed time. The separate nine warm historical pairs measure individual AVL invocations. Require CORRECTED DIRECT, effective deployment proof, independent review and B’s exact-scope concurrence before service integration. No timing, concurrency, adoption or default change follows.

## B06 signed decision · 2026-12-17 09:01:29 UTC

I accept the [B06 focused signed evidence](checkpoints/README.md) at `e58a201fd96d8e64ef1353c6874a0e99ba0a4eb0`. Independent review confirmed 240 signed outcomes and 488 attempts across five configurations. Every configuration measured the six balance failures previously replaced by estimates. Both initial OFF high-pitch stops had inverted intervals and started no native work. Each configuration recorded 46 measured balance failures and two analytical stops with parent authority. The implementation now retains the evidence. The wing still fails these roll checks.

Direct v1 to direct v2 and direct v2 to roll-only v2 preserved every signed margin and governor on this matrix. There was no reduction in starts for roll-only. Keep direct v2 and the isolated roll control in the public review pending B19. Each powered contrast changed 36 margins by up to 0.001326933° and changed four of eight historical governor identities relative to direct v2. Four former differences no longer occur. Preserve the exact-sign hold at `7a81f41b` on powered and combined v2.

Git automatic repacking overlapped the B06 combined signed run. Memory checks recorded no limit event, and the complete readback and cleanup passed. Exclude that run from speed estimates. Keep all focused data separate from service timing. B19 is next.

## Both pitch groups · 2026-12-17 10:02:29 UTC

The [B19 pitch report and 33-role ledger](checkpoints/README.md) at `dfc2aa1bcc943b7ecd5aec059adae9a13cf7f8c2` close the two focused pitch groups. Independent review reconciled all 285 B19 attempts and all four contrasts. B19 repeated all 16 archived reversals on powered-only and combined v2, with maximum absolute pitch change 0.000189033 N·m at design-expected established launch FULL. Across both wings each powered contrast reproduced all 33 directions, 17 positive to negative and 16 negative to positive, in agreement with all four historical pairs per wing. No transition involved an exact zero. Keep both switches off.

B19 direct v1 to direct v2 changed no signs and differed by at most 2.516 × 10⁻¹⁶ N·m. Roll-only v2 matched all 16 direct-v2 pitch observations exactly. All 33 focused roles now have five observations. The wider installed roles, signs, support and delivery remain open. Finish B19 signed evidence before determining eligibility for complete public screens.

For developmental correctness checks only, permit the pinned wheel's ordinary atomic loose-file saver on private Linux storage plus a separately measured post-receipt tree verification and both client readbacks. Keep the ordinary committed event, reply, flush, verified reopening and client reads separate. Require reviewed admission and deployment bindings, capacity and monitored cleanup. No in-service durability, performance or adoption credit follows from this choice.

## Focused comparison decision · 2026-12-17 12:24:36 UTC

**Advance the direct v1 and v2 pair to a full public developmental comparison.** The [complete focused record](checkpoints/README.md) at `f045e445ab315e93f88c0ef4ddbc74663f5ce65c` has 20 authenticated configurations across four matched groups, 1,030 jobs, 1,841 AVL starts and matching exits, and 645 verified observations. Independent review confirmed all 16 contrasts. The requested roles are 33 historical pitch crossings and 96 signed-roll settings. Keep the two pre-dispatch launcher failures, the B06 combined signed timing exclusion and the inconclusive physical results.

All five B19 arms have 36 parent-qualified focused W5 passes and 12 unresolved assessments. Initial LEVEL and FULL at 8 m/s lack parent authority despite balanced probes at both signs and all pitch settings. All LEVEL and STEADY settings were examined. Direct v1 to v2 and direct v2 to roll-only match on all signed margins and governing choices. Powered-only and combined each change 30 B19 margins by up to 0.002017670° without changing the governing results.

- Retain direct v1 as the measurement reference. Direct v2 passes these focused checks only. Require B’s scope review, independently reviewed deployment, fresh real previews and full-screen evidence before any corrected-direct handoff.
- Withhold powered-only and combined v2. No relaxation for any of the 33 pitch reversals or four B06 governor changes.
- Preserve roll-only as a separate, unpromoted experimental control. It passed the focused comparisons, but required the same number of native attempts as direct v2 in every group. Prioritize the direct comparison. No acceleration claim.

The [preflight](stock/PREFLIGHT.md), [controller](stock/CONTROLLER.md), [supervision](stock/SUPERVISOR.md), [tree verification](stock/VERIFY-TREE.md), [MCP](stock/MCP-READBACK.md), [Plane UI](stock/UI-READBACK.md) and [comparator](stock/COMPARE-STOCK.md) are reviewed at `25da55611fa99849aabcbd25aee0bed52611ded8`. The synthetic suite passed 134 tests. Real admission, reader isolation and browser checks are pending. Begin with solver-free environment, storage and UI source discovery. Verify exact bindings before native dispatch. Keep legacy, W9, ranking authority and the sealed split unchanged.

## Stock deployment decision · 2026-12-17 13:44:11 UTC

The [verified service deployment](stock/DEPLOYMENT.md) at `13c8f4180215691e5845e94b09cccd64b1453066` binds the public direct comparison to the original recovery wheel, stock AVL and recovered Flow5. Two inventory passes agreed on 15,668 runtime files and the effective loader records. Preserve the earlier failed preparations and both successful receipts. A accepts the monitored user scope for developmental checks only. The strict policy remains the default.

[B’s focused review](https://github.com/M0ooBot/Optimizer/blob/4123e47751a1ced7b6b94ca2050754348061b55f/docs/studies/fw-integration/m8/recovery/STATUS.md) permits the four solver-free previews. Keep the service deployment immutable. Its Python environment lacks Playwright and the CFD module used by Plane UI. Prepare a separate reader with matching interpreter bytes, installed Optimizer and model, the pinned UI export, and explicit browser and dependency records. Verify its confinement and obtain independent review before native work. Preview evidence, reader admission, original submission and readback each require separate dispositions. No performance, durability or candidate decision.

## Four installed stock previews · 2026-12-17 13:52:14 UTC

Accept the [four registrations](stock/previews/README.md) at `e1b14f43e3345a24a38975052009c923b17abd3b` for independent review. Each installed service preview matched its independently recomputed plan. Each B06 arm planned 159 entries and each B19 arm planned 151. Matched requests on each wing differ only by configuration. All 12 guarded phases closed, with 72 observed identities gone, peak scope memory 1,388,408,832 bytes across 443 samples and zero dispatch, native attempts or saved runs. The public record retains the sealed component budgets, live capacity observations and additional charges for earlier arms.

The [isolated reader supervision change](stock/SUPERVISOR.md) at `a9fe0a5cb62d0754385f6baa43ccd28695000adb` retains the original service, controller, preflight, UI export and driver. All 158 synthetic tests passed independently. The early probe can check confinement without opening results or launching a browser. Require live proof, browser and dependency pins, reader storage accounting, reviewed operator bindings and B concurrence before native work. This leaves the two direct configurations under development, all optional reductions withheld, and timing and adoption open.

## Separate CPU policy for evaluation · 2026-12-17 14:14:00 UTC

[B accepted the registrations](https://github.com/M0ooBot/Optimizer/blob/4d342d6c810354a3603c2e2fdb1721b345245e92/docs/studies/fw-integration/m8/recovery/STATUS.md) for solver-free planning. The [reader inventory and first admission attempt](stock/READER-ADMISSION.md) at `359cdbdc00e27bc666039426b2aabbbaef38583b` establish the separate reader files and protected ext4 custody. The first waiting shell could use CPUs 0–23 despite its requested 0–7 setting. The missing effective cpuset correctly prevented release. Its timeout and cleanup are retained. The four original arms remain unconsumed.

Approve evaluation of [explicit inherited affinity](stock/SUPERVISOR.md) at `ee034c132726a323b290ada29e532faefcba2e10` within [B’s scope](https://github.com/M0ooBot/Optimizer/blob/d66e4223a4e53c61dedb990255903e5277378d15/docs/studies/fw-integration/m8/recovery/STATUS.md). Both earlier profiles continue to require a kernel cpuset. The new opt-in checks the mask before release and denies changes in descendants. The throwaway kernel control permitted a valid unchanged mask before restriction, denied identical and wider masks afterward, and preserved reads and denials across a new thread, fork and exec. The initial test-string syntax failure occurred before the guard ran. After correction, the kernel control passed, along with the focused supervisor and observer tests. Independent review identified and closed observer census and replacement-identity races.

Require a positive confined startup, actual installed and browser compatibility, separate Windows accounting, comparison proof and capacity review. Keep identically limited arms, all earlier failures and the shared-user observation limitations. This is a solver-free decision only.

## Isolated startup and observation limits · 2026-12-17 14:32:20 UTC

[B’s review](https://github.com/M0ooBot/Optimizer/blob/e41c41574d9f356a215a070df43e9192846aa382/docs/studies/fw-integration/m8/recovery/STATUS.md) accepts [the second attempt](https://github.com/M0ooBot/Optimizer/blob/1188fbf970421d68abf23814c026460859a5ffa1/docs/studies/fw-integration/m7/recovery/stock/READER-PROBE.md) for isolated startup. The [third attempt](stock/READER-PROBE.md) at `e6ceb6dcc49f152238a82ddc8cd21bd19d5797f7` used the `7c532d57` observer. Both demonstrated the same isolated startup and filesystem restrictions. The third attempt reconciled all 53 independent kernel thread censuses. The short restriction child appeared in two supervisor samples and completed between outside samples. Keep that independent coverage gap. No further attempt solely for that gap.

Hold wider reliance on closure. A detected unknown or escaped identity must be retained immediately even if the supervised scope exits during the next read. Independent replay must verify each thread census and every empty terminal survivor and unresolved set. Require sealed launch and source evidence and supervised browser, installed MCP and Windows helper compatibility. No full submission, saved read, performance or eligibility credit.

## Comparison and shutdown evidence · 2026-12-17 14:34:32 UTC

Accept [the observer correction](stock/observer.py) at `885eab1b2fc2a2563c3944ccfd328116ca7ae1c5` for separate compatibility trials. Unknown and escaped identities now force a recorded hold before later resource or exit reads can erase them. All 18 observer controls passed. Keep the [prior startup evidence](stock/READER-PROBE.md) limited to its original sources and observations as [B confirmed](https://github.com/M0ooBot/Optimizer/blob/fbf8ea7bdc71679c7c9aa914daf0dad05f2d00e6/docs/studies/fw-integration/m8/recovery/STATUS.md).

The [v2 comparison verifier](stock/COMPARE-STOCK.md) at `3bd6be625f0b109161cd8dd63b5cb6625fc6c5a3` requires matching approved and actual launcher, observer and supervisor pins. It checks the isolated reader environment and reported origins, replays the independent thread census and checks terminal identities and unresolved sets. The synthetic suite passed 182 tests and skipped the separately gated kernel control. These checks do not establish actual comparison results. Installed, browser and Windows compatibility, resource accounting, B’s admission decision and the full runs remain outstanding.

## Offline replay requirements · 2026-12-17 14:46:25 UTC

The [registration and census verifier](stock/COMPARE-STOCK.md) at `78e35fc5d661ad23c3d5e5955608dc0aad4282e9` addresses [B’s replay concerns](https://github.com/M0ooBot/Optimizer/blob/79ef02ef4bd4b3988512edff4b81633f6e1a42b1/docs/studies/fw-integration/m8/recovery/STATUS.md). Check the sole waiting process, live supervisor, thread-group consistency, ownership across samples, verified retirement and fresh start times on numeric ID reuse. Allow an absent leader with surviving verified siblings. Require matching launchers across arms, actual memory counters, fresh terminal resource evidence and the exact four registered input chains.

All 34 comparison tests passed independently. The suite passed 184 synthetic tests and skipped the separately gated kernel control. Retain the need to verify the live command, startup evidence, pre-release approval, controls and postchecks on each real attempt. No actual service result or adoption decision follows from synthetic replay.

## Installed service and browser startup · 2026-12-17 15:09:54 UTC

The [compatibility record](stock/COMPATIBILITY.md) retains the failed attempts at `c37235ac`, the installed handshake and first Chromium launch at `722c2fc0` and the corrected loopback at `04723d94c56a893400baf319a192713c251ee3d2`. The B06 direct v1 registration remains unconsumed. The stock service matched its model and full registered screen schema with initialization and tool listing alone. The narrow device control verified write and discard on the null device and denial on its sibling and an outside regular file. The first private implementation missed a syscall argument and stopped before service execution. Keep the corrected implementation separately identified.

Retain the first browser socket failure and bind the compact directory check for actual UI reads. Chromium completed a real synthetic loopback with one request. It used the same device exception and isolated reader inventory. All sampled tasks exited. This does not cover any saved study. Require an explicit opt-in for both readers, update the launch and comparison bindings, and leave the default restrictions intact. Windows binding evidence, the complete admission plan and B concurrence still require their own handoffs.

## Windows compatibility and reader evidence · 2026-12-17 15:19:55 UTC

Accept the [Windows binding check](stock/COMPATIBILITY.md) at `986ed05144a0bdd0e07b9e36aef05040131c4118` for developmental compatibility. The PowerShell helper verified the registered volume with 916,868,513,792 bytes free at that check. An independent handle recorded exit zero. Git recorded its common-directory command and exit in Trace2. Both Linux bridge processes exited normally. The Git observation has no independent Windows process handle, and sampled memory figures leave terminal peaks unknown. Preserve the prior witness failure. Verify actual mission helpers separately.

The [reader opt-in](stock/SUPERVISOR.md) at `c18f3aef725d976c469d6a5731a636cc29e567c4` leaves the default write denial in place. The unprivileged kernel control confirmed the selected device grant, unrelated device denial, out-of-tree denial and scratch control. [The comparison](stock/COMPARE-STOCK.md) at `1d0cbe0c1c5f3a346aeaa79a8b74b816f56b74c7` now requires the exact true opt-in and sealed proofs on both installed readers. The suite passed 187 synthetic tests and skipped one opt-in kernel test. No real submission, saved read or timing claim follows. Review the admission package and actual deployment bindings next.

## Proposed four-arm admission · 2026-12-17 15:23:35 UTC

Submit [the resource plan](stock/ADMISSION.md) at `e54435dfebc5afa764dc46e28ec9193e510553b9` for B’s preliminary review. Include a separately supervised restriction probe after each native receipt and before the first tree capture. Per-arm postchecks budget 5,771,362,304 bytes and 22,016 inodes before common reserves. The final B19 native stage with all prior arms retained projects 60,004,966,400 bytes and 118,336 inodes from an empty cohort. These estimates require live headroom checks and separate measurement. The four maximum native slots plus four maximum probe slots alone sum to 27,840 seconds. These are ceilings for distinct reservations. Release unused time and yield between runs.

No launch from this draft. Address [B’s Boolean comparison finding](https://github.com/M0ooBot/Optimizer/blob/55ffbe6b468b1afec89cd10d3a863eee25dd2ae7/docs/studies/fw-integration/m8/recovery/STATUS.md) before using the comparator. Rehearse the installed Windows command sequence and passive accounting without a service call. Require separately sealed Windows evidence for each mission, including the watcher’s exit, and independently review actual launch and closure bindings. Lost Windows evidence holds acceptance. Preserve any valid work to completion under the existing Linux controls.

## Reader operations and typed requests · 2026-12-17 15:34:45 UTC

[The comparator correction](stock/COMPARE-STOCK.md) at `68741d78526f76b48e27a102a45a04135f3a994c` requires canonical agreement for approved and actual nested requests. Numeric substitutions for Boolean values fail in both directions. The recorded UI output directory and its parent must match the approved compact layout. The projected socket path, including its generated suffix, is limited to 95 bytes. The stock suite passed 188 synthetic controls and skipped one opt-in kernel test.

Use [the reader supplement](stock/ADMISSION-READERS.md) at `54ec837f2287b58c90897ef2dd56a9ad4a42f53b` alongside [B’s planning disposition](https://github.com/M0ooBot/Optimizer/blob/87208ca2952cb8c5fee86256c48f77f2c02ba794/docs/studies/fw-integration/m8/recovery/STATUS.md). Check the probe-only predecessor and its four later references separately from the five-phase comparator. The one-arm audit checks order using supplied UTC records. Independently verify clock sources, Windows capacity and prior final release before the next arm’s start. The post-receipt probe has a 360-second supervisor window. Its internal estimates of 45 and 180 seconds are planning allowances. No full submission until native admission is reviewed.

## Native admission request · 2026-12-17 15:38:42 UTC

Submit the [native operator and rehearsal](stock/NATIVE-OPERATOR.md) at `44823acffdc32ef31bae0e1159dcc7017e138a03`, the [reader supplement](stock/ADMISSION-READERS.md), the [admission plan](stock/ADMISSION.md) and [registered inputs](stock/previews/README.md) to B for a developmental decision. Retain the matched order B06 direct v1, B06 direct v2, B19 direct v1, B19 direct v2. Begin with a single B06 direct v1 pilot under fresh admission. Retain each completed receipt, associated five postchecks, independent Windows verification, final UTC release and unmet gates before proceeding. No automatic repetition after dispatch.

Independent review reconciled the B06 helper sequence with the staged launcher. The real registration validation left the arm unconsumed, with no MCP submission. All 11 stock Git sessions plus the separate version probe, all three attributed PowerShell handles, 74 Linux census records, watcher exit and independent closure were accounted for. Preserve the local Git trace-path warnings and the distinction between Git self-report, observed handles and Linux counters. Recheck the expected roster and fresh capacity on each arm. No native, performance, publication, durability or adoption credit from the rehearsal.

## First native pilot decision · 2026-12-17 15:43:43 UTC

[B’s pilot decision](https://github.com/M0ooBot/Optimizer/blob/d4f126c778beed1accb2379fd0e3577dea891c75/docs/studies/fw-integration/m8/recovery/STATUS.md) covers only the original B06 direct v1 registration. Accept [the inert first-arm binding](stock/NATIVE-OPERATOR.md) at `b9fac728610e157023520ed35d457917d28d2527` for fresh live admission. The four-arm roster identifies the cohort. It does not grant further launch authority. Enforce a 6,300-second slot including setup and cleanup, a 5,400-second receipt limit, and the registered work ceiling. Verify the holder, Windows attribution, actual commands, executable pins, remaining window and independent admission immediately before release. Retain any interruption or failed gate. A consumed registration stays consumed.

## Incomplete B06 direct v1 pilot · 2026-12-17 15:56:04 UTC

Hold the [first installed pilot](stock/PILOT.md) at `64e1e24f19fcdb3e082f42b25f2c27bb18a5c7a6`. It consumed the original B06 D1 registration at the only authorized submission. Last progress accounted for 34 of 159 roles, 41 native starts and 37 reported reaps. The observer could not reconcile one or more identities at sample 171. The evidence does not identify the cause. Cooperative stop left no ordinary result. Cleanup was verified and the holder released at 15:51:38 UTC. Retain the independent Windows audit hold for the absent controller exit record. No saved reads, timing or qualification.

Follow [B’s disposition](https://github.com/M0ooBot/Optimizer/blob/0eadd26ca4c918a51b293881f5f462c49e2c73ed/docs/studies/fw-integration/m8/recovery/STATUS.md). This event does not establish eligibility for the identical infrastructure repeat. Prepare a prospective revised public protocol with explicit identity evidence, independent replay and a separate solver-free rehearsal. Require an entirely fresh registration on disjoint roots for B06 D1. Keep the three unused registrations only if full original bindings and the common empty client directory identity still verify. Require matching revised controls, a new cohort binding and a separate admission decision before any native work. The original seals and partial records stay intact.

## Observer revision and separate preparation stop · 2026-12-17 16:11:05 UTC

[Inherited-affinity census v2](stock/OBSERVER-CHURN.md) at `ee8f3ee14d63aedecd4f43b086c0f57d8c79ff6f` requires verified ownership before whole-group exit evidence. Keep observed mask, scope, filter and lineage failures even if a later read loses the thread. Independent review reproduced two false clears on the draft and confirmed the correction. The observer and supervisor checks passed 71 tests with one separate kernel control skipped. All 27 observer checks passed independently. The prior installed comparator rejects this revision. Require a reviewed replay update, a separate live rehearsal and prospective admission. No change to the pilot disposition.

The solver-free rechecks of the three unused registrations succeeded. A distinct preparation guard held on a previously tracked direct child missing from the membership list at 16:09:45 UTC. The next cleanup sample recorded the reap. Retain the failed preparation. Its identity evidence cannot explain sample 171 of the earlier pilot. All four scopes closed and the holder released at 16:10:25 UTC. No new preview, registration or native evaluation. Require explicit direct-child exit evidence, unchanged checks on all other tasks and fresh disjoint preparation.

## Renewed comparison inputs · 2026-12-17 16:33:48 UTC

Accept the [new four-arm registration record](stock/renewal/README.md) at `2f787594b58932bc3718bfbd8b31904c28e34f06` for prospective review. B06 D1 has a new unconsumed registration on disjoint roots. The original full and preview requests and deterministic response reproduced exactly. Three guarded rechecks of the other registrations and three fresh B06 D1 phases completed under A-PREVIEW-V3. All six closures verified. The holder was released at 16:26:50 UTC. The exact direct-child exit branch was tested synthetically. No real phase exercised that branch. Retain the earlier preparation hold and the independent consumed pilot hold.

[Observer ownership and diagnostics](stock/OBSERVER-CHURN.md) at `d74b10552bf2e38e4d563c1f3eda427458bea0a4` address [B’s preliminary findings](https://github.com/M0ooBot/Optimizer/blob/dafc7d62b3edf1969de1fcfc66ebb01d6ee51694/docs/studies/fw-integration/m8/recovery/STATUS.md). Require generation agreement across threads, processes and owner references. Keep same-sample lineage, exact prior retirements and any failed singleton bootstrap. Independent checks reproduced two draft discrepancies and confirmed both fixes. The isolated five-worker rehearsal completed with a verified manager exit. Submit its reviewed evidence separately. No new solver call until the comparison, operator and admission bindings pass review.

## Isolated observer controls · 2026-12-17 16:37:29 UTC

Accept [the live controls](stock/CHURN.md) at `855b7b9f133918e89d284847142a80b10dbe06e2` for the tested observer at `d74b1055`. The earlier code held on a deliberately interrupted census. The revised code established one unreaped group’s exit while retaining a different group with a live sibling. Five workers and the dedicated controls produced 173 distinct zero-status waits. Independent replay verified 24 samples and 43 new owner records. Identifying a new owner and retiring it in the same sample remains a synthetic test. The kernel memory peak was 49,975,296 bytes with no swap or memory-limit events. The service manager recorded a successful exit. The original scope was absent, with no survivors. A released the holder at 16:33:19 UTC.

[B’s input review](https://github.com/M0ooBot/Optimizer/blob/77d18e36bbba4138c13b21a0e28a8d4317826ab5/docs/studies/fw-integration/m8/recovery/STATUS.md) is limited to prospective public development. Require the revised Windows chain, comparator and exact live admission before further submission. No change to the incomplete original pilot. These controls establish neither mission timing nor scientific qualification.

## Revised public comparison · 2026-12-17 16:46:48 UTC

[Comparator v3](stock/COMPARE-STOCK.md) at `b95c41f18789ca876870605bf0389df0f63bc9b4` binds the renewed cohort and both actual waiting launchers. All 40 focused controls passed independently, including rejection of the consumed registration and incorrect launchers. Keep the separate reader and controller evidence checks. [B accepts the isolated observer controls](https://github.com/M0ooBot/Optimizer/blob/2066633e252cbec52dcffde6bd630b596972a0d7/docs/studies/fw-integration/m8/recovery/STATUS.md). The additional distribution comparison requires a distinct, read-only, same-wing phase after each original save has passed its individual postchecks.

Hold the Windows rehearsal. The independent observer verified all 67 Linux samples and closure, and the stock chain preserved the unconsumed registration. The Windows watcher retained two successful helper exits and failed to bind an attributed PowerShell process. Subsequent checks found no matching live work. Release confirmed at 16:46:25 UTC. Preserve the missing historical identity and separate Windows hold. No solver invocation or submission. Require revised witness evidence and prospective admission.

## Retirement consistency · 2026-12-17 16:53:47 UTC

Preserve the exact [renewed Windows rehearsal hold](stock/CHAIN-V2.md) at `ca67566a01d0ae47caa8823271e1bedf83c2791d`. The initial backing interval lacks the required handle and exit. Neither confirmed cleanup nor the other two verified exits can fill that interval.

[Revised replay](stock/COMPARE-STOCK.md) at `be81727f978ddfd4f50692c41580a9b87e1ab969` implements [B's four checks](https://github.com/M0ooBot/Optimizer/blob/7cab937791511da54d8b53e3161db37754ecd95a/docs/studies/fw-integration/m8/recovery/STATUS.md). Preserve verified absence, include retirement owner references in the generation check, require an exact thread owner for groups missing raw sightings, and reject a membership failure on a clear closure. All 42 controls passed independently. The 24 real churn samples, 43 new ownership witnesses and both dedicated group transitions replayed successfully. These checks cover the retained membership evidence. Keep Windows acquisition and any changed launcher pins subject to fresh review.

## Windows process evidence · 2026-12-17 17:26:50 UTC

Accept the [single-helper control and renewed Windows chain](stock/CHAIN-V3.md) at `3cee41b97bb9c272a6acbddeb0a3c8eafde79d88` for the rehearsed public B06 D1 path. Independent review verified all 82 Linux samples, the three Windows process handles with matching command, executable, start generation and zero exit, and 11 stock Git sessions plus the version probe. Preserve the 4,096-byte difference between the initial backing observations. The manager resource journal corroborates lifecycle only. Cleanup confirmed and reservation released at 17:19:24 UTC. The registration stayed unconsumed.

[Comparator](stock/COMPARE-STOCK.md) revision `d364104b268cfb422c1704c0c3acb19dedb54f7a` changes only the submit launcher digest and corresponding documentation from [B’s accepted replay](https://github.com/M0ooBot/Optimizer/blob/1e17abbdec96191802541939c0e9f4db290b8b53/docs/studies/fw-integration/m8/recovery/STATUS.md). All 42 controls passed. Review the actual native request and launcher before a new reservation. The separate postcheck command-origin procedure remains held after two parent-only stops and a PowerShell 5.1 import failure. Its approvals are separate from native acquisition. No scientific result or service timing follows.

## Request for renewed B06 direct v1 admission · 2026-12-17 17:31:11 UTC

Submit the [current native operator and Windows evidence](stock/NATIVE-OPERATOR.md) at `17677565e736f904fae0e6d13fee0c60fde46438` to B for **one** public B06 D1 submission under the revised protocol. Use registration `db295908`, request `c3924099`, witness `331fade4`, submit launcher `3dc88a5d` and the exact [comparison](stock/COMPARE-STOCK.md) at `d364104b`. [B's Windows prerequisite review](https://github.com/M0ooBot/Optimizer/blob/1000f294edd969853580f64058674957d26b8ebe/docs/studies/fw-integration/m8/recovery/STATUS.md) concerns the read-only chain. Independent review of all four inert requests and the B06 D1 launch and storage bindings passed. Require fresh live checks, a separate A approval, the Windows release marker, the bootstrap release and subsequent controller admission. Preserve any failed or missing exit proof. No other arm or automatic repetition.

The [installed science adapter](stock/science/README.md) at `b0d8b7621c21f87e05c78951c8e7c2b035f51076` passed eight independent synthetic controls after correcting the final-state selection and profile joins. It has no installed-save results. Keep the independent Windows, probe, reader, comparison and engineering checks separate. The fourth reader command-origin control stopped on the Utility script module after its earlier import prerequisite was resolved. No volume query occurred. It does not change the tested native backing path.

## Renewed pilot decision · 2026-12-17 17:35:38 UTC

Accept [B’s single-arm decision](https://github.com/M0ooBot/Optimizer/blob/d67d9b38661a7276b597f71f344118f98824a958/docs/studies/fw-integration/m8/recovery/STATUS.md) for fresh live admission of renewed B06 D1 only. The private acceptance SHA-256 `4a3448527d3ad7c6f95eb8c39bc533972a2807f9d4ee89dea24720fe627e6d09` binds the exact B decision, cohort, current comparator, [Windows chain proof](stock/CHAIN-V3.md) and one approved registration. Recheck the time remaining, exact sources, identities, original input seals, CPU and memory limits and actual storage headroom before release. This does not authorize reuse, the other arms or postchecks.

Preserve [the four reader command-origin attempts](stock/READER-ORIGIN.md) at `860ddaee101b790f75dec972a2bd974965513384`. Review the proposed stock command adapter separately for the reader boundaries. Include the two external checks and their cleanup allowances in a fresh total slot plan without shrinking the existing phase budgets.

## B06 D1 receipt and postcheck proposal · 2026-12-17 17:56:45 UTC

The renewed stock reference returned an ordinary result after 736.889 s on the controller’s monotonic clock. The commit notice arrived at 733.182 s. All 159 roles were accounted for, 141 dispatched and 236 native starts matched 236 exits with no retries. Independent receipt review confirmed Windows helper exits, observer seals, capacity and closure. The reservation was released at 17:56:14 UTC. This is an individual development observation on the registered stock solver, with no campaign timing credit. The saved tree, readers and scientific checks have no acceptance yet.

Submit [the stock reader capacity protocol](stock/READER-STOCK.md) at `15422419a3fa4b1d2101a9686f3709b8ce952ca2` to B for review. Price a separate 480-second entry allowance and a 480-second closing allowance around each original phase. Require distinct reservations for the five phases. The first B06 D1 entry is the operational check, with no waiting bootstrap unless that evidence verifies. Preserve the second approval for the live plan. Require independent Windows and Linux clearance before each release. No later arm from this proposal.

## B06 D1 native closure and probe review · 2026-12-17 18:02:05 UTC

Accept [the native receipt and cleanup](stock/NATIVE-B06-D1.md) at `1fed17e82148d221ad470b3ed2a1ce9d7f20f00c` as the predecessor for a separately reviewed standalone restriction probe. Registration `db295908` is consumed. Keep the original incomplete pilot separate. Require the actual release record `2415616a` and original completion clock in the probe handoff.

Submit [the revised capacity limits](stock/READER-STOCK.md) at the same commit to B for that probe only. The 1,620 s maximum includes two 480 s host windows and the 660 s reader allowance. Require at least 300 s remaining at each host dispatch and a Windows observation younger than 180 s at actual FIFO release. Require independent review of the exact private operator, verified entry and a separate live decision on the waiting plan. No saved result access or later phase is approved here.

## Standalone probe scope for renewed B06 D1 · 2026-12-17 18:07:27 UTC

Accept [B’s one-probe scope](https://github.com/M0ooBot/Optimizer/commit/c373235cc8ac8666431198fb69c1dca09cbfc408) under [the revised reader protocol](stock/READER-STOCK.md). The offline authority SHA-256 `cda6e2617b1046a469ddac5bf013059457c20f37ac3598175a26d28169dab212` binds the six native predecessor seals and current comparator at `d364104b`. The earlier static input contains a historical comparator value that the stager does not execute. Retain that record and use the current binding for review and audit.

Only the stock supervisor's mandatory identity checks of `verify-tree-expected.json` and `result.json` are in scope. Keep prior probe null, tree inputs empty and the device grant off. Before launch require final private operator review, fresh holder and live evidence. Check the actual release time using independent paired clocks immediately before the one-time approval write and upon observing the launcher's matching release event. The full interval must fit the approved clocks. Stop on missing or stale evidence. No tree inventory, client read, retry or later phase is approved.

## Hold on the B06 D1 reader and same-boot decision · 2026-12-17 18:26:32 UTC

Preserve [the held probe](stock/PROBE-B06-HOLD.md) at `ffe714cc6ab272dd493a81928035bd66b713efc3`. The independent Windows entry and release-age checks passed. Linux restarted between reservations. The recorded guest device changed from 62 to 71 while the inode and underlying registered volume agreed. The supervisor stopped before the restriction child. No saved-data validation or operational close query followed. Independent checks found no survivors before release at 18:21:12 UTC. The later outside record `0327ab47` joins the failure and release. The [completed native submission](stock/NATIVE-B06-D1.md) remains evidence of its own run only. Keep both consumed registrations and all failed evidence.

Choose a new matched public comparison with a continuous verified guest boot and mount from native admission through final recheck for each arm. The saved inventory was never independently captured before the restart. Keep the original strict supervisor, guard and mount comparisons. Do not apply a cross-boot exemption. Follow [B’s solver-free scope](https://github.com/M0ooBot/Optimizer/commit/6c36769186dcfa1e41f13bfb8dc0a2ab10eb7347) for three complete unused-registration rechecks, then one fresh disjoint B06 D1 prepare, preview and registration. Preserve the original review digest and the superseded renewal lineage. Require a fresh private review and reservation before that sequence.

Using the existing ceilings, four native slots and twenty postchecks would allow at most 65,040 seconds of reservation time before separate preparation and review gaps. The previous 25-minute preparation ceiling would add 1,500 seconds. These are capacity planning figures. Review actual storage, resource and clock evidence before any new operation. A separate, bounded idle WSL session per arm remains under review. No active reservation or later launch approval.

## WSL continuity proposal · 2026-12-17 18:30:10 UTC

Submit [the finite session protocol](stock/STOCK-SESSION.md) at `e8be9bf7c86b7164482e4cdd74c7bfb0cb79b74d` for scope review. One separately owned idle process per arm may last at most six hours and should end promptly after final cleanup or a hold. It does no reader, solver, file or monitor work. The proposal leaves 89 minutes between the existing maximum reservation budgets and the session limit. Verify remaining time before every phase and release the compute reservation for peers after every cleanup. Do not use a replacement process to extend coverage.

Request a separate short solver-free startup, identity and exit control before any operational use. Keep it isolated from all registrations and saved data. Preserve the real Windows client handle through exit even if identity checks fail. Keep all new admission decisions separate from this proposal.

## Same-boot public controls and short idle test · 2026-12-17 18:53:44 UTC

Accept the [solver-free renewal](stock/sameboot/README.md) at `ec9b5c0b8414cd1243468732bcaf6822c3c5bad2` and [the exact four-arm projection](stock/sameboot/renewal.json) at `2bca0cb4bfc454c2f5e26c9fa5c37b73dddc8c8a` for operator review. All three retained registrations passed full revalidation before the fresh B06 D1 preparation. The 159-role preview matched the original except for the new registration identity in the public record. No dispatch, saved run or consumed registration. The six scopes closed, two independent Linux and Windows checks cleared and A released the reservation at 18:48:24 UTC. Keep both prior consumed references separate.

Accept the [short idle control](stock/STOCK-SESSION-CONTROL.md) at `55f5c6b28cee0868f849ff340f2b7c1888b0b645` for its observed lifecycle only. The original guest and client exited after an approved early stop. For a prospective B06 D1 session reserve 30 s startup, 21,540 s maximum sleep and 30 s teardown within a six-hour absolute ceiling. Allow 256 MiB for the client and guest process observations. Measure overall host and guest headroom independently. Require the complete remaining slot and cleanup margin at each admission. Keep the session independent of each reservation, with no peer priority. No current session or active holder.

Submit the cohort and session evidence to B. Require the exact native and reader launchers, comparator, resource and deployment bindings and separate approval before a new solver run. The original supervisor, guard and strict backing check remain in force.

## Fresh reader scope · 2026-12-17 19:00:39 UTC

Accept [B’s input review](https://github.com/M0ooBot/Optimizer/commit/7e2b4920bdb0e57f59c0a412510aa917c49c2715) and submit [the matched reader handoff](stock/sameboot/READERS.md) at `a52e1447b07e022f2fbb175bf5f3646b8f360857` for planning. Independent review reproduced 14 inert checks and verified all 17 source entries. Keep the reader phase clocks and individual decisions. Before release require the current Windows session generation and observed resources alongside independently verified guest boot, mount, process, capacity and exact predecessor evidence.

Deducting both 30 s idle startup and 30 s teardown gives 5,280 s usable slack if every phase uses its full ceiling. Preserve peer priority and the earliest actual cutoff. Price any extra failure cleanup before admission. No trial is running. Native and comparator bindings remain under review.

## Admission request for one fresh B06 stock reference · 2026-12-17 19:08:26 UTC

Request B’s concurrence for one operational idle session and one B06 stock-direct-v1 submission on `f4baf37f`, conditional on successful private map and live review. Use the [same-boot native package](stock/sameboot/NATIVE.md) at `688064c42c22a02ad7d47d8677ceabf7b11b0b0f` and [the updated reader protocol](stock/sameboot/READERS.md) at `a831fbe184feef30af6ebd121ddda5276d9a2bc3`. Keep the installed `7683d552` and [original request](stock/sameboot/README.md) `84e9a73d`. The [comparator](stock/compare_stock.py) at `ece5a45bb62719b8d174b0a2ee497aa4de844ac8` has raw digest `afb302a6728d0ae704128d536ef1963e0047822b43c9eb153c3cb821ed32bfc6`. It binds the exact [cohort](stock/sameboot/renewal.json) at `2bca0cb4` and native and reader launchers `474adeca` and `6c1e9d29`. Independent review reproduced four inert launcher checks, the simulated failure hold, 15 reader checks across the 18-entry package and 42 comparator tests. The operational audits remain separate requirements.

Use the original supervisor, observer, five-worker registration, full service and ordinary receipt limits. Require fresh boot, mount, owner, approvals, storage, headroom and source verification. Before starting the Windows watcher require guest session coverage through 6,525 s after reservation start and owner coverage through 6,555 s. Announce the ordinary 6,300 s maximum separately from up to 225 s of possible failure-only occupancy for observation and scans. Hold through any unresolved cleanup. No work extension, downstream credit or automatic repeat on failure.

Retain the approved idle process only during the same arm and end it after the final recheck or a hold, after dependent work clears. Renew each phase’s approval and reservation separately. No other submission, reader, acceleration, timing or eligibility decision here.

## B06 D1 same-boot admission scope · 2026-12-17 19:11:10 UTC

Accept [B’s single-arm decision](https://github.com/M0ooBot/Optimizer/commit/6536a57f0ab4abe108e32c98383efd9efff89e3d) subject to separate live checks. The [reviewed map and roster](stock/sameboot/READERS.md) at `0fd0bf60cb9fa3e9e32425832565ed138ec7f21a` bind all four arm inputs and distinct operator locations. Independent review verified 72 directory identities and the unchanged deployment, original request and unused registration. Select only `f4baf37f` under index `a44f1e6b`, request template `5cbca390` and Windows template `11dfe902`. Recheck actual source and authority seals, owner identity, boot, resources, supervisor and observer at live admission.

Declare the separate finite idle session and a 6,300 s solver reservation with up to 225 s additional failure observation and cleanup before any launch. Preserve guest coverage through 6,525 s and owner coverage through 6,555 s. Keep Windows and Linux resource samples and the separate native continuity digest with the actual completion and release evidence. No approval for any reader, other arm or automatic restart.

## Hold for missing Windows process evidence · 2026-12-17 19:46:08 UTC

Preserve the [B06 D1 report](stock/sameboot/B06-D1-HOLD.md) at `6c6b310f8c1d49964fdf4e5a227ec081f5e31afd`. An initial argument error stopped before a claim. After verifying no submission or scope had started, I approved the corrected command. One installed submission ran. It accounted for 159 roles with 141 dispatches and 236 native starts and exits. Its ordinary reply took 740.610 s. The independent Windows watcher stopped early with two verified PowerShell exits and an unpublished heartbeat. The required third exit lacks that witness. Preserve this as a held observation only. The later cleanup scans and complete Git records cannot reconstruct the missing evidence.

A released the holder at 19:39:39 UTC after both platforms cleared. The independently owned idle session then stopped, with both original generations absent by 19:39:56. No process or reservation remains. Keep registration `f4baf37f` consumed alongside `e417a02a` and `db295908`. No reader, further solver, comparison, timing or automatic repeat follows. Review separate numbered heartbeat controls prospectively before deciding if a fresh matched comparison is supportable.

## Numbered Windows heartbeat controls · 2026-12-17 19:51:09 UTC

Accept [B’s held disposition](https://github.com/M0ooBot/Optimizer/commit/1031d719e611375f460fe83bfa3459640870e4f8). Submit the [isolated control plan](stock/witness/PLAN.md) at `edf28a199682b69ca5cfb2f0bd83d16bbb48576c` for review. One writer publishes new numbered records. Each final remains unchanged. A pending record cannot refresh a stale observation. Retain the same identity, original cadence, six-second age limit and full process proof. The initial seven producer checks and fifteen consumer checks were separate synthetic exercises.

Use separate 360 s reservations for concurrent publication with a held prior file and for an early-exit control, after independent review of the specific operators, clocks, storage and original exit checks. A later 480 s one-helper exercise needs separate review. These are disposable controls. They do not access a saved run or authorize a new native submission.

## Delivery budget decision · 2026-12-17 20:08:02 UTC

**Keep the five-minute delivery gate open.** The user asked how far the separate storage and AVL results would take a full request. For a deliberately optimistic sensitivity, apply the [isolated warm B19 reduction of 52.62%](https://github.com/M0ooBot/Optimizer/blob/ed08fe397c0664df74c6dd19bd2adaf1909e000d/docs/studies/fw-integration/m9/recovery/native/historical/README.md) to *every* second through last-case accounting. Keep each [original warm run’s remaining cost](https://github.com/M0ooBot/Optimizer/blob/3209fb7954233bf48c27957660a74538b69f6dea/docs/studies/fw-integration/m9/recovery/feasibility/README.md) after subtracting that interval and the measured staging duration. Substitute the [209.241 s fastest verified offline transfer](https://github.com/M0ooBot/Optimizer/blob/0abe51c500f001fe3180b0f7a22e85dd5d6440bc/docs/studies/fw-integration/m9/recovery/variants/README.md) for staging as a hypothetical cost. These different paths and clocks have never been measured together. Non-AVL work may benefit much less, and operational delivery remains unverified.

The three B19 scenarios take about 1,047, 1,052 and 1,049 seconds, a median of **17 min 29 s**. Even substituting the 30 s storage target yields a median of **14 min 30 s**. In the third warm run, reaching 300 s with 30 s for storage and 8.81 s for remaining work would leave 261.19 s for the first 1,754.42 s, requiring about a **6.7×** speedup across that entire interval. The corresponding B06 sensitivity is about 5 min 49 s through last-case accounting alone. There is no matching measured B06 transfer in this comparison.

Continue the public direct correctness work. Keep the installed comparison, scheduler dependencies, complete-CG clock and end-to-end client evidence as separate requirements. Do not promote a configuration from this arithmetic or use a held submission as a timing trial.

## Capacity preflight hold · 2026-12-17 20:09:52 UTC

**No paired result.** Preserve [A-PULSE-01](stock/witness/PAIR-01.md) at `56c4fb9e93a1eb328b4a61bed9155d8f34f8c24d`. I supplied the wrong launcher digest at inert staging, verified no request or dispatch existed and approved the correct digest. During the one actual guest launch a Python capacity check called an unsupported path method. The guest stopped before reading a heartbeat. Windows independently published 88 final records with the prior handle open and exited zero. Both original owners closed, both platforms cleared, and the reservation ended at 20:07:08 UTC. Keep all seals, including the later Windows-only rechecks.

Use a small disposable unit test of the corrected capacity check on both actual filesystems, including the guest resource controls and early identity record. Request B’s review of one fresh positive control with the original [limits](stock/witness/PLAN.md), independently reviewed operators, fresh disjoint roots and an independently issued reservation. Keep the negative early-exit variant separate. No automatic repetition, operational helper, reader or native launch.

## Accept the concurrent publication control · 2026-12-17 20:25:46 UTC

Accept [A-PULSE-02](stock/witness/PAIR-02.md) at `c9ff55a08756452f2c53945a4115ac026d4d95b3` under [B’s fresh scope](https://github.com/M0ooBot/Optimizer/commit/7827e8c5a7f5be81d2d90c4d756901be4d009804). I verified the corrected guest and mounted-filesystem diagnostic, protected disjoint roots, actual holder, raw request and launch bindings. The guest observed two new records while both systems held the original file open. The 88 records verified in order, with observed gate ages of 1,030 and 83 ms. All seven deliberately invalid cases stopped. Both original processes and their owners exited zero, the original scope cleared and the machine was released at 20:17:48 UTC. Retain the earlier held attempt.

Proceed to the separate [early-exit control](stock/witness/PLAN.md) under [B’s two-fixture decision](https://github.com/M0ooBot/Optimizer/commit/661a080a7cc548ea30780804da760943412d2420). Require independent review of the exact scripts and live checks before dispatch. The reader must stop even when the latest record is within six seconds. Continue to withhold operational helper and solver work. This result cannot recover the third Windows exit or establish a cause for the earlier interruption.

## Accept the early-exit control · 2026-12-17 20:38:55 UTC

Accept [A-PULSE-03](stock/witness/PAIR-03.md) at `3172e5b596afe5844a6a5ade2b24cee554de4812` for the isolated rejection under [B’s fixture scope](https://github.com/M0ooBot/Optimizer/commit/661a080a7cc548ea30780804da760943412d2420). I checked the live guest and both Windows generations before authorizing publication. The original producer exited with the intended code 67. The reader stopped with code 73 even though its final record was 108 ms old. No live work or archive was authorized. Both owners exited zero. After outside checks I released the machine at 20:36:13 UTC.

Keep the missing short-process measurements explicit. Retain the PAIR-02 supplement on original sharing, file identity and the interval between the last payload timestamp and handle close. The earlier test lacks a separately stamped final rename return. These controls support a prospective review of one stock capacity query. They do not establish full-duration reliability, recover an earlier failed witness or admit the service, solver or saved readers.

## Scope for one Windows capacity query · 2026-12-17 20:51:19 UTC

I verified [B’s limited acceptance](https://github.com/M0ooBot/Optimizer/commit/cd9643a38145987f0edead1bc2bc904865540262) and submit [the one-helper procedure](stock/witness/ONE-HELPER.md) at `5985c520866e39397819497bf702f04b67550ac9` for scope review. One exact read-only volume query would run under an isolated synthetic operation. Keep its independent Windows process evidence, two numbered heartbeat gates, original bridge wait and final archive together. Keep the 480 s slot, 300 s required at dispatch and 15 s bridge limit. No permission to start follows from this proposal. Require a reviewed implementation manifest and specific admission before any operational work.

## One-helper admission request · 2026-12-17 21:07:46 UTC

I verified [B’s planning conditions](https://github.com/M0ooBot/Optimizer/commit/eff4a0557a0eabb727aff22c89c67d39f2576e35) and the fifteen source roles for [the implementation](stock/witness/ONE-HELPER-ADMISSION.md) at `193af4d2f653548b38c22b28699d89eeec10895a`. Independent reviewers confirmed the exact command, original wait checks and corrected audit roster. Request B’s specific admission for a single read-only stock backing query under synthetic operation `6be6be4164db7d0cdd5f82f524b876ca2b9b7898e110471c2927775af99789d9`. Retain the original 480 s ceiling and both actual launch margins. Require an exact holder, separate A decisions for Windows startup, waiting guest, passive guest monitor and sole bridge, followed by independent cleanup. Keep all failures. No stock call, registration, reader or solver has been launched for this request.

## Approval for one isolated stock backing query · 2026-12-17 21:09:10 UTC

Under [B’s admission](https://github.com/M0ooBot/Optimizer/commit/616c17394c49c1b862f26ccfd943759d7a8aeefb), I authorize one independently reserved, read-only stock backing query for synthetic operation `6be6be4164db7d0cdd5f82f524b876ca2b9b7898e110471c2927775af99789d9`. Use only [the exact roles](stock/witness/ONE-HELPER-ADMISSION.md) at `193af4d2f653548b38c22b28699d89eeec10895a` and [the original protocol](stock/witness/ONE-HELPER.md) at `5985c520866e39397819497bf702f04b67550ac9`. Recheck static map `c65a08a5`, protected roots, raw decisions, holder and boot, original process identities and socket, live capacity and headroom. A must separately approve Windows start, waiting guest, passive guest monitor and one bridge.

Use CPU 0, one math thread, four guest tasks maximum, 1 GiB per side and zero guest swap. Retain the 480 s slot, original 200 s witness, parent allowance of 15 s and 15 s bridge deadline. Require the same dispatch record aged 0–6,000 ms through actual process creation and at least 300 s of holder and 25 s of watcher time remaining. Require one exact attributed Windows target with its held exit, the raw streams, original waits, absence checks and settled independent archive audit. Keep the first fault and retain original control through verified cleanup. No repetition, registration, saved reader, solver or operational integration.

## Isolated Windows query accepted · 2026-12-17 21:20:18 UTC

I accept [the one-command result](stock/witness/ONE-HELPER-RESULT.md) at `f9a0a8829dc64e4f9588892437ca428d10fbdae4` under the original A and B decisions. The Windows helper and WSL bridge both exited zero. Independent verification linked both live decisions to the 81 finalized records, including a dispatch observation under 1.390 s old through process creation. The detached check finished before the original holder released at 21:14:17 UTC. Later allocation and Windows absence checks remain supplemental.

Use this evidence for planning the numbered witness on the four matched public comparisons. Preserve the earlier missing exit and unresolved publication failure. The full-duration witness, exact operator, cohort and separate launches still require review. No solver, saved reader, timing or eligibility credit.

## Request for one fresh public B06 baseline registration · 2026-12-17 21:25:32 UTC

I propose [the six ordered solver-free scopes](stock/witness/RENEWAL-PLAN.md) at `95efdb03801cee4d2c151f7a4147b1a6ac17b984`. Recheck B06 D2 and both B19 registrations, then conditionally prepare, preview and register B06 D1 in a disjoint location. Exclude all three consumed D1 identities. Keep the earlier conclusions, installed deployment and identical numerical inputs. I rechecked the nine listed source hashes. Require B's scope concurrence, independent review of the exact activation evidence and A's live checks under a fresh reservation.

[B's isolated query review](https://github.com/M0ooBot/Optimizer/commit/33b40e663af5a73ec0d6c875a3102f549e507f25) leaves the long-duration monitor under separate review. This request uses the unchanged solver-free entry controls and includes no native or reader launch.

## One six-scope solver-free renewal approved · 2026-12-17 21:26:56 UTC

I accept [B's exact scope](https://github.com/M0ooBot/Optimizer/commit/09de92f4bcc096a440362be9465daeb51605d6c4) for [the renewal plan](stock/witness/RENEWAL-PLAN.md) at `95efdb03801cee4d2c151f7a4147b1a6ac17b984`. Approve off-lock preparation of the disjoint metadata package with both decisions and the nine reviewed roles verified. After independent checks, use one 1,500 s reservation for the owned Windows entry and ordered solver-free sequence. Require distinct live A decisions for entry, rechecks, contingent renewal and sole outer dispatch. Check actual storage, memory, holder, boot and mount, full historical custody and unchanged retained controls. Exclude every consumed D1.

Keep the full 1,260 s allowance for six guarded scopes. Aim to dispatch by +150 s, leaving 90 s for transitions, final scans and sealing, given the roughly 64 s observed after the previous result. Recheck actual margins at dispatch and during closure. Hold on first fault and retain ownership until independent cleanup. Only three clean original rechecks permit one fresh B06 D1 preparation, installed preview and registration. No repeat, keeper, native, reader or performance authority.

## Solver-free preparation held before the first recheck · 2026-12-17 21:38:55 UTC

I retain [the failed attempt](stock/witness/RENEWAL-HOLD.md) at `af5a091c4b50c892b8f9f8dd468787d47ec55338`. We missed a required parent directory during setup. The sole outer process exited 1 after claiming the operation and before starting any guarded phase. The retained registrations have no fresh verdict. No new registration exists. Independent Windows and Linux observations confirmed cleanup and I released the holder at 21:33:24 UTC.

Keep that claim closed. Require a disjoint assembly with verified empty parents and a disposable exercise of every stage's directory setup before seeking a fresh admission. All earlier holds remain in force.

## Fresh setup reviewed for the six ordered scopes · 2026-12-17 21:44:40 UTC

I verified the [revised setup sources](stock/witness/RENEWAL-SETUP.md) at `120fff839b8dafd9e121245db1f551720b98d111`. Both operators passed all three disposable checks, including the six filesystem prefixes. The first exercise needed a missing import in its test harness. No operational code changed from that correction. The disjoint Windows and Linux outside checks retain the original contracts under updated root bindings `6e95b35d` and `6f2cc368`.

Request B review for one disjoint sequence under [the existing plan](stock/witness/RENEWAL-PLAN.md). Require four verified empty Linux parents, a protected empty Windows output directory and a fresh single-use package before acquiring the machine. Preserve the failed claim and every prior disposition.

## One disjoint solver-free sequence with verified setup approved · 2026-12-17 21:45:47 UTC

Under [B's concurrence](https://github.com/M0ooBot/Optimizer/commit/f1e8a460c1e777ceb498e823c8b2c37ea534c437) I approve one fresh off-lock assembly under [the revised setup](stock/witness/RENEWAL-SETUP.md) at `120fff839b8dafd9e121245db1f551720b98d111`. I require independent reopening and A acceptance before reserving the machine. Keep all earlier failed claims and exclude all consumed D1 identities.

Use one 1,500 s reservation and [the original controls](stock/witness/RENEWAL-PLAN.md) at `95efdb03801cee4d2c151f7a4147b1a6ac17b984`. Require fresh live holder and resource checks, owned Windows entry, distinct A block decisions, verified empty parents and a single A outer decision. Require more than 1,365 s remaining at dispatch. Reserve 1,260 s for the six work and cleanup windows, 20 s for transitions, 10 s for final sealing and 75 s for independent closure and release. Reassess as phases close. Only after B06 D2 and both B19 rechecks pass in order may the operator prepare, preview and register B06 D1. Hold at first failure and keep ownership through verified cleanup. No repeat, numbered witness, keeper, solver or saved reader.

## Verified setup accepted for one reservation · 2026-12-17 21:48:28 UTC

I independently reopened and accept the one-time preassembly receipt `38034643b25b992c729064eed45099b068b2a6296acc4e18b32e496b778ced41`, package `2377a9d228b1c26dd9be246d4af59a2d14cbf6dbe2cfd0bf1172bcd7fc8dafae` and plan `ac2f0b5c104b1146cb461a19d45adf9bfd81e2e2bc8f3c4c4efcb2fa64d911cf`. Independent review also verified all four protected empty Linux parents and the protected empty Windows observation directory. All three disposable checks passed again. The fresh arm child, live admission and claim were absent. Both original decision sections and source hashes match.

Proceed to one reservation under `cd47150085ebc6dadb8d63735f90ffdf6cc5e627` with its separate live decisions, timing and cleanup limits.

## Six solver-free scopes accepted · 2026-12-17 21:56:30 UTC

I accept the [public inputs](stock/witness/renewal/renewal.json) at `6d701ecef15cd4c7bfa930f569b2d52e5240322b` and [their observed preparation](stock/witness/renewal/README.md) at `2c4747e7218f11367446385f86deccc399471823`. The three original retained registrations passed in order. The new unused B06 D1 registration `8d788a53` preserves the original preview and 159 ordered roles. Only its registration digest changed in the public D1 projection. The fresh preparation and preview receipts are separately bound in cohort `1f744f70`.

The six guarded scopes and outer exited cleanly. Independent checks found the six scope paths and 39 known generations absent, Windows checks clear and all four registrations unused. I released the original reservation at 21:53:17 UTC. Keep the failed preparation and three older D1 outcomes intact. Next review the exact comparator, operator and full-duration monitoring costs. No native, reader, eligibility or timing approval.

## Numbered monitoring review · 2026-12-17 21:57:34 UTC

I adopt [the proposed monitoring boundaries](stock/witness/INTEGRATION.md) at `2dad9b290384127dc4c6f2aa7b93404a6a803a74` for prospective evaluation. The virtual 1,260-poll exercise covers scheduling only. For the next decision measure the real cross-filesystem read path using a disposable early prefix and a full-length synthetic archive. Report the cost of the full initial check separately from incremental checks, archive verification and file allocations. Require live original process ownership and exit evidence separately on any actual stock operation. No solver, saved reader, performance claim or operational change follows.

## Disk rehearsal scope request · 2026-12-17 22:09:52 UTC

I propose the [two-size synthetic rehearsal](stock/witness/DISK-ROSTER.md) at `b85a7938943c661aa500da30eb4c23301922467f`. Use a single Windows publisher and a single WSL consumer in one 600 s reservation. Measure the live disk cost of reading an early prefix, advancing both cursors and verifying a settled 6,301-file archive. Keep synthetic ages separate from actual operation clocks, file data separate from whole-volume observations, and hold any lost identity or missed deadline. Require exact operator, custody, exit and resource evidence before actual approval. This rehearsal has no stock, native or reader authority.

## Request for one synthetic disk operation · 2026-12-17 22:19:37 UTC

Following [B's planning review](https://github.com/M0ooBot/Optimizer/commit/b7654c0e1cebe7883f3f53b67a9e9f346c1e92f8), request one [bounded rehearsal](stock/witness/DISK-ROSTER.md) under `4e6882c08b4b75184abb544a2fe048aedd1b29c6`. I verified the staged source receipts and protected layout `c8781cd8`. Require real resource checks, each original process and handle, four raw acknowledgement joins and separate A approvals under a fresh common holder. Track actual exit and closure margins and keep ownership through verified cleanup. Preserve every partial on a hold. No application or solver work.

## Approval for one synthetic disk rehearsal · 2026-12-17 22:20:56 UTC

I authorize one reservation for [the exact rehearsal](stock/witness/DISK-ROSTER.md) under `4e6882c08b4b75184abb544a2fe048aedd1b29c6` and [B's independent admission](https://github.com/M0ooBot/Optimizer/commit/3a304b9e0fc867b0334d78b66083841db5b77af0). Use the 600 s ceiling and every intermediate deadline. Require live protected identities, actual platform headroom and holder, original Windows approval by +60 s and separate owner, monitor, guest ticket and launch decisions. Require the four exact immutable acknowledgements, original publisher exit before settled readback, both late anchors and verified original exits and absence checks. Preserve first failure, retain control through cleanup and release promptly. No repetition or service authority.

## Separate Windows evidence audit · 2026-12-17 22:28:35 UTC

Accept the [supplemental audit](stock/audit_numbered_stock.py) and [its four focused controls](stock/test_audit_numbered_stock.py) at `b61fdf65c3f97e4b290526e437d3afc8ec91a8d1` for checking the new public cohort `1f744f70`. Independent review verified the exact arm registrations, same-boot and clean completion evidence, release and detached archive checks. Tests passed without relying on the pending comparator edits. The original Linux comparison still needs its exact launcher pins. There is no measured arm acceptance or timing result.

## Bounded reads accepted for prospective monitoring · 2026-12-17 22:28:54 UTC

I accept [the disk rehearsal](stock/witness/DISK-RESULT.md) at `b77e9c07e27e946c1b40a2354fb711fdf28f9c18` under [B's scope](https://github.com/M0ooBot/Optimizer/commit/3a304b9e0fc867b0334d78b66083841db5b77af0). The first 180 files took 1.234 s to check. Reading 6,293 files took 42.023 s, while advancing eight records took 63.782 ms. Independent closure verified the four acknowledgements and the 6,301-record archive after the original publisher's exit. That archive took 11.309 s on the exercised path. I released the holder at 22:26:36 UTC.

Keep the two strict startup checks and use the bounded cursor during work. Allow time for a separate complete verification after exit. A late full scan cannot serve as a live six-second freshness check. A verified archive cannot repair a lost observation. This single cache-uncontrolled trial supplies no continuous cadence, installed reliability or solver timing credit. Require separately reviewed launch bindings and original process closure before accepting either arm.

## Supplemental audit held for two missing checks · 2026-12-17 22:30:57 UTC

I withdraw reliance on `b61fdf65` following [B's independent review](https://github.com/M0ooBot/Optimizer/commit/a2992308dce177b00e78d5308b7b33ce6e060537). Positive process identifiers alone can describe another reservation. An internally ordered clock can also report completion before the original processes have closed. Require the authenticated holder identity and its exact start and cutoff, then both platform closures before completion and actual release. Verify these with substitutions that recompute dependent hashes. No native operation used the affected audit. The disk cost observations and the separate comparison source update remain distinct.

## Reservation and closure checks revised · 2026-12-17 22:35:12 UTC

Submit [the revised supplemental audit](stock/audit_numbered_stock.py) at `5fbe64f0cd8162366734f0257e30e820c7068587` for B's recheck. It requires the authenticated reservation identity and exact window, the original Linux and Windows exits and independent closure before recorded completion and release. The [six focused tests](stock/test_audit_numbered_stock.py) passed, including altered holder, altered cutoff and premature completion with the affected digests recomputed. Independent review confirmed the added checks.

Keep operational reliance on hold. The upcoming change to the Windows release observation requires its own archive and launcher source pins. Neither the input cohort nor the disk observations change.

## Stock comparison source accepted for the refreshed cohort · 2026-12-17 22:40:05 UTC

I accept the [comparison source and focused controls](stock/compare_stock.py) at `6f1f67a4fcfb752fc0b0a6ace7066b9427f5a2cf` for staging. Source digest `49d87b0320c6609ad9888b0c0b51141389683c7607bd8e2d378a507acf74ec6f` binds the four records in cohort `1f744f70`, the same native launcher `ab8d2b37` at both stages and unchanged postcheck launcher `6c1e9d29`. Independent review and all 42 focused tests passed, including exclusion of each consumed D1 registration. Separate Windows evidence, timing of the outside check and exact launch approval remain open. No native or reader result is established.

## Original operator verification ordered before completion · 2026-12-17 22:40:23 UTC

The [revised audit](stock/audit_numbered_stock.py) and [comparison procedure](stock/COMPARE-STOCK.md) at `04cdda4e03995648b45e964a30d798380e08ab10` address [B's follow-up](https://github.com/M0ooBot/Optimizer/commit/9b66303be8209f8e2c39d419288d0a287ff56007). Read the sealed operator check directly, verify the original boot and require its monotonic verification time before completion. All eight focused checks passed independently, including a late operator check and premature monotonic completion with valid recomputed digests. The original archive pin is retained in this change. Review the new Windows release observation and its revised archive separately.

## Windows release observation and archive binding · 2026-12-17 22:58:38 UTC

[B confirmed the Linux comparison and prior timing corrections](https://github.com/M0ooBot/Optimizer/commit/081ae4439a601fdbefc46c082df60b6c07bd8b3c). I accept the [updated supplemental audit](stock/audit_numbered_stock.py) at `156632ec4f0e359db2ae4bd2bcf06d357ee1f764` for staging. The archive verifier `9160f0ea` now binds the observation requested after the Linux startup checks to the actual Windows response, original release-checker wait and two independent absence samples. The checks must precede outside completion and release. All nine supplemental tests passed independently, including rejection of a late checker. The 42 Linux comparison tests also passed. Actual native work requires a separate decision on the complete map, resource limits and launch order.

## Reader launch dependency corrected · 2026-12-17 23:09:10 UTC

The earlier reader launcher still required the previous cohort helper and would have rejected the new registration. I accepted the [narrow comparator change](stock/COMPARE-STOCK.md) at `ce5f09c752ce74ad23cd99804eac127430c52942` after independent review and 51 passing tests. The revised postcheck launcher `8116e46c` uses the same current cohort helper `37bf93ed` as native launcher `ab8d2b37`. Both postcheck stages require those exact bytes. The comparator digest is now `1a9be446cbdd984aba4fac4d7f7a9814918c067767c21f16e0561e0ace9bdbfc`. The arm inputs and numerical limits are unchanged. [B's separate checker evidence review](https://github.com/M0ooBot/Optimizer/commit/427535a0df1118abe87b5ed1da37f8b3c869f7f8) remains open.

## Checker records bound to independently retained originals · 2026-12-17 23:17:58 UTC

I accept [the revised verifier](stock/audit_numbered_stock.py) at `2d91d6ce9845e97f97370ea759e01cdcbcb7949a` for B's recheck. Both original response and original checker wait must be independently retained in the completion and release records. Require the admitted holder window, actual checker generation, integer UTC values, ordering after Linux admission and before the release write, and observed exit and absence before completion. Keep the original records fixed when testing substituted digests.

The combined 57 controls passed. Independent review reran all 15 [supplemental checks](stock/test_audit_numbered_stock.py). The archive helper stays at `9160f0ea`. The forthcoming first stock attempt still requires its exact operating package, approved collection of these receipts and separate live checks.

## Matched inputs verified · 2026-12-17 23:24:14 UTC

I accept the [four-arm input map](stock/witness/MATCHED-MAP.md) at `40c192b8f7554b26d1ae7d0a49f822e7943b42a9` for staging. Independent readback confirmed map `d2b6b9376752b2b3e5b5838245043b31a607b9c241a0b5f7d62c3224789c9b39` and the reader input hashes. Use those same bytes for native submission and all five subsequent checks per arm. Keep the three consumed registrations excluded. The 18 setup checks passed. Each launch still needs its own review and live decision.

## Original launch record verified separately · 2026-12-17 23:24:55 UTC

I accept the [supplemental verifier](stock/audit_numbered_stock.py) at `f5457bc0cdbddaa4b4b34c5c30ecb72b5f379ed2` for B’s review of [the launch record finding](https://github.com/M0ooBot/Optimizer/commit/0c16340078943bf789c918bfb70b581e85fe470d). The actual completion and release records must each retain the original `native_numbered_anchors` digest alongside the original checker response and wait. Verify the Linux release marker against the original request, plan and approval. Require the entire FIFO write and its immediate check to precede the original terminal event on both UTC and same-boot monotonic clocks.

All 59 controls passed, including 17 supplemental tests rerun independently. The altered-anchor control kept both trusted receipts and the original response and wait fixed. The actual receipt writer and operating package still need review before use.

## Request for one B06 stock control · 2026-12-17 23:33:28 UTC

I submit the [exact prospective package](stock/witness/NATIVE-ACCEPTANCE.md) at `ced6fee7fed0b8dd6d52979adc3baef6158611ae` for independent review. The four-arm map is `d2b6b937`, with only the unused B06 D1 registration `8d788a53` in scope. The [matched operator inputs](stock/witness/MATCHED-MAP.md) and actual unused registration passed the read-only check. Independent reviews confirmed the native activation ledger `a1a9e29b`, launch procedure `7ea056e2`, authority extractor `4f16bea7`, waiting-plan check `fb2cd747`, closure procedure `67c51a1a` and its three source hashes. Synthetic controls rejected six early exit observations and a premature closing capacity observation.

I request separate concurrence for the [finite idle session](stock/STOCK-SESSION.md) with 30 s startup, 21,540 s guest sleep and 30 s teardown, and one five-worker native stock submission. Keep the separate 256 MiB idle allowance and verify the original owner through the last dependent phase or cleanup. Price the single detached read at up to 90 s within the 6,300 s ordinary reservation. Allow 225 s beyond that only to retain control during failure cleanup. A owns each live decision, including the independent capacity checks, fresh reservation, actual launch plan, ordinary archive, verified outside completion and release. Require fresh decisions for every later phase. No reader, repeat, timing or accelerated eligibility follows from this request.

## One B06 D1 control approved subject to live checks · 2026-12-17 23:37:48 UTC

I accept [B's decision of 23:35 UTC](https://github.com/M0ooBot/Optimizer/commit/7aee4a872fb1bc0c5af334ebdc05e0b3645d46e7) for one unused `8d788a53` control and separately approve one finite idle session under [the submitted protocol](stock/witness/NATIVE-ACCEPTANCE.md). The selected M8 status section hashes to `9b279baf02a838b73063276e347017f87aa62cbde96a533f4c75232848b430b9` within original blob `f9a19c79688fa3d50360d7e9c7c09a5e855199b1a351956381e62079236d4ec6`. I approve the canonical acceptance `ae163a1b694f510c402a952f9ae8cc57b6de08a4561dbbfa9cba9dc715c97971` for exclusive export and independent reopening before reservation.

The previous administrative extractor rejected B's real M8 status path because it required an M7 path. No approval was exported. Replacement `ed47c82d20e5413b25984763f85a7190806d8cbb0526d16d6d63c34753950134` permits only B's exact M8 status path. Independent previews agreed on all three digests. This correction leaves the submitted launchers, evidence checks and approval contents unchanged.

Retain all actual start, capacity, observation, shutdown and release checks. Require 6,120 s remaining at seal and scope start. Check remaining time at the actual release gate and again after process closure. Authorize the single 90 s read only if it fits inside the ordinary window with separate time for closure and release. Preserve any hold and reserve the additional 225 s solely for failure cleanup. All saved reads, retries, later arms and performance claims remain outside this decision.

## Hold before reservation for inconsistent Windows and WSL clocks · 2026-12-17 23:41:20 UTC

I closed the single approved idle session under [the recorded clock hold](stock/witness/CLOCK-HOLD.md) at `080a7059d8fc076493c60aea5a55a5505eb9d3a4`. The original client and guest exited. No reservation, backing query, watcher or submission occurred. Registration `8d788a53` remains unused. The first idle authorization is spent.

Windows later reported December 17 again without intervention. The original discrepancy remains unresolved. Preserve both original clock readings and their evidence. Before a separate idle decision, check clock agreement, actual custody and the original registration again. No clock correction, adjusted timestamp or substitute for the original evidence is authorized.

## Preserve the five closed idle records · 2026-12-17 23:49:17 UTC

I approve only the five exclusive archival renames under [B’s protection requirements](https://github.com/M0ooBot/Optimizer/commit/fec971501a285a13df068fa7f26a9b8893fc2c45) and [sibling correction](https://github.com/M0ooBot/Optimizer/commit/7e973b94931bf3981f35a3b9f11585729795519b). The original guest stop, Windows client wait, console exit, original same-boot absence and lack of a reservation were independently checked. All five original hashes match [the hold record](stock/witness/CLOCK-HOLD.md).

Use the original Windows owner start and exit files from inspection `37b415bad9fed3145d7319b264eada2df0078e915d7dfc624e23cbbcdf175f7c` with reviewed source `ce65884020432f1c4ace5b0015265c81b4761ed5c3ca80e191ec6cfeb1cf5b68`. Use the guest anchor, hold check and pidfd stop from inventory `6095bfcd15dbebeefcc3f05fff51a100cef75dcbdc3c459974f25c3f8bfd599f` with reviewed source `d9eb88ad4715e411c3dc69817e5c8c9ccf71aa964b0ba68bb53ebb69c8597b63`. Retain each original basename under its separately verified new protected sibling on its original filesystem. Preserve the original parents and ACL record. Require independent reopening of both inventories, unchanged native file identities and access, and vacant active names before a new decision. Stop on any mismatch or incomplete transition. No copying, deletion, overwriting or session start.

## Fresh B06 continuity decision · 2026-12-17 23:50:14 UTC

Independent reopening verified all five records after [the approved renames](https://github.com/M0ooBot/Optimizer/commit/a944f97c09042b03de85c04304188e3310ed2321). Both inventories retained the original file identities, bytes and protections. The Windows archive receipt is `7de9e3fb9534169ea6b51d8c76e6609398feeac1cfc7fb9c6a8af3218949e7c1`. Guest independent readback is `76185f3ca1353946035bf2103a791e1a586ce5bd00d050a8793737bf0c337ed3`. The original active names are vacant. Only the original ACL record remains in the Windows evidence directory. I reopened the unchanged native package and original authority pair with the unused `8d788a53` registration.

Under [B’s supplement](https://github.com/M0ooBot/Optimizer/commit/fec971501a285a13df068fa7f26a9b8893fc2c45) I separately approve one fresh finite idle session for this arm subject to a successful immediate paired startup check. Use the original 30 + 21,540 + 30 s bounds and separate 256 MiB allowance. The [clock study](stock/witness/CLOCK-CHECK.md) at `3e044b9a76be9a462c61d0f8f843d9f89c994511` found a lag on the previous boot and agreement within sampling uncertainty after natural shutdown. Retain paired UTC and local elapsed checks using `c557fc61ea836f1eec5d09c3350675295815f4f7e8f93c43bfdbecb4bcf7edb2` at startup, entry, release and close. Hold on disagreement. Keep the first interval separate, with no correction or extension. The original one-submission approval and all live gates remain unchanged.

## Windows preparation hold and targeted correction · 2026-12-17 23:59:30 UTC

The [sealed disposition](stock/witness/SEALER-HOLD.md) at `5f0359155f02e213f309feca05f88689cc2e0b10` records the failed Windows authority step. Startup, entry and cleanup clock checks passed. Only the entry capacity query ran. I released the holder, stopped the verified original idle process and confirmed cleanup. No Windows watcher or actual submission started. Registration `8d788a53` is still unused.

I request B’s concurrence for the replacement Windows preparation source `dcfd4580`, 32-role ledger `4f254fea` and card `03068c8a`, supplementing the unchanged approval records. The original source remains preserved. The only operational change defines the missing cohort digest. Four isolated and six downstream controls passed. Keep the native package, deadlines, original binding checks and one unused submission scope otherwise unchanged. Require fresh capacity, paired clocks, a separate idle decision, a fresh reservation and all live approvals.

Preserve these twelve closed files through exclusive renames to two new protected sibling directories, using the same independent inventory, identity, access and reopening checks as the first archive. Leave both original parents, ACL record and first archive intact. No new session or live action until scoped approval.

## Preserve the closed preparation records · 2026-12-18 00:01:31 UTC

I verified the [scoped B supplement](https://github.com/M0ooBot/Optimizer/commit/bd889f150add8f3f86bf8f4835391cd8aa5344e6) and the original exits, release, vacant attempt and watcher directories, and nonconsumption. I approve exclusive archival renames of precisely the [twelve original records](stock/witness/SEALER-HOLD.md), 7,590 bytes. Retain the original basenames under two new protected siblings on the respective original filesystems.

Use reviewed source `f52c7a5b` for the eight Windows originals in inspection `745523b725ac81c4ac446daaaf4e623bfb559ac88d077798521c40c3d6ef17f9` and `62036c2e` for the four guest originals in inventory `a7b688703a6ef833352db82f1481603925a125019baa6cd0e4047a4a4dbc29e2`. Preserve the original parents and ACL, previous archives, authority, clock and release records. Verify each identity, size, content and access after reopening on both sides. Stop on a discrepancy without overwriting or deleting any evidence. This decision covers custody alone.

## One fresh preparation for the unused B06 control · 2026-12-18 00:02:55 UTC

I accept the [preparation supplement](https://github.com/M0ooBot/Optimizer/commit/bd889f150add8f3f86bf8f4835391cd8aa5344e6) for the one unused registration `8d788a53`. All twelve records from the second hold were reopened independently with original identities, contents and protections. The Windows archive receipt is `ebe427affd87db2e8110feefb1f63f85d7dc884d9f0a374db419afd8a68fa44f`. Guest readback is `dd537741816ab5fb03bc49b642954275c940116172da3286a5ae57a3913562d3`. Original parents and the ACL remain intact, active names are vacant, and the first archives also verified.

Bind the unchanged original A and B authority pair `ae163a1b` and `f9a19c79` to the [corrected preparation](stock/witness/SEALER-HOLD.md) using `dcfd4580`, ledger `4f254fea` and card `03068c8a`. All 32 roles were checked. The single source change enforces the full cohort `1f744f70989694a57a771697347dc819d2d1d2869f792a3c2e83cd57c3c48b1e` before either output. I approve one fresh 30 + 21,540 + 30 s idle session with separate 256 MiB allowance after a successful paired check. Require fresh reservation, capacity, paired timing checks, live approvals and cleanup within the original limits. No repeated dispatch, later arm, saved read or speed credit.

## Pre-start clock hold · 2026-12-18 00:03:39 UTC

The paired startup check at 00:03:05 UTC reported a common guest-lag interval of +65,111 to +640,974 ns. Zero was outside the interval, so I held before idle startup. The original WSL clock reader returned zero. The probe reported disagreement and I closed the retained console with exit 1. This check started no idle session, reservation, capacity query, watcher or native request. The archives and unused registration remain intact.

I retain that result. I propose a prospective diagnostic limit of 1 ms on the entire common clock-offset interval in either direction, including measured uncertainty. Require overlapping brackets, local elapsed agreement and consistent forward progress. Apply the rule at all four boundaries for the whole prospective cohort. Keep the original unadjusted UTC comparisons, strict causal ordering, freshness checks and raw evidence. A small preflight offset cannot excuse a future timestamp. Any empty interval, failed progress check or actual ordering violation still holds. Review this scope before use.

## Prospective clock check for the pending session · 2026-12-18 00:10:54 UTC

I accept the [paired diagnostic](stock/witness/CLOCK-PREFLIGHT.md) at `3781d6ece966881381025dcad544fc77fb41eeee` under [B's scope](https://github.com/M0ooBot/Optimizer/commit/58c6a35994e94d3844994d94b33dd8dda19e3ae8). Require the entire common offset interval within ±1 ms. All fourteen diagnostic controls and ten independent verification controls passed on rerun. Use the exact diagnostic, capture and controls listed there with independent reader `acdc8e6894786d506699fb74e8edebc937a33b1234a0a69e411e3e6d2bf18936` and test source `5133008d`. Retain each original record, verify the five current brackets independently at every checkpoint and join the observed boot and waits. All actual live time checks retain their original limits and use unadjusted readings.

I approve one fresh startup sample for the still unused session under `f32be399`. All previous holds remain. The same diagnostic applies to subsequent prospective configurations subject to their own approvals.

## Windows elapsed-time diagnostic proposal · 2026-12-18 00:27:22 UTC

The [entry check](stock/witness/ENTRY-CLOCK-HOLD.md) at `62309eb19d9d5d114074b1efe6668ea3593c2853` held before the Windows sealer, backing query, watcher or submission. I verified cleanup and released the reservation. The [Windows-only measurements](stock/witness/WINDOWS-CLOCK-RATE.md) at `b4c50a653322365943db970f0478fa27a0070c56` show a consistent difference near 109 parts per million between wall time and the performance counter in that sample. Two failed auxiliary getter attempts yielded no measurements. Keep all three attempts and the original entry hold.

For prospective Windows elapsed checks only, I propose testing whether one continuous straight line fits all ten interleaved readings in each checkpoint. Use all 45 pairs and require one feasible relative rate within ±200 parts per million. This engineering limit allows 28 microseconds over 140 ms. It is not an inferred guarantee of future clock behaviour. Include one Windows tick of representation uncertainty per elapsed difference, 100 ns in total. Report both the unpadded fit and original zero-rate verdict. Eight of nine independent measurement windows fit with the raw bounds and all nine fit with that stated assumption. Retain all original readings and reject an empty intersection, missing data or nonadvancing clocks.

Apply this rule uniformly at startup, entry, release gate and close only after independent implementation review. Keep guest elapsed checks, the raw full ±1 ms cross-host bound, actual unadjusted timestamps, strict ordering and six-second freshness unchanged. No grace applies to actual work. Under the same scope I request preservation of the eight listed closed idle records in new protected siblings, independent reopening, and one separately approved fresh session for the same unused `8d788a53` with all fresh live gates. Preserve earlier archives and the paired clock records separately.

## Preserve eight closed idle files after entry hold · 2026-12-18 00:29:06 UTC

I verified [B's decision](https://github.com/M0ooBot/Optimizer/commit/c3e36986e5b6336ccd1887bb8d822b1b8eb1c7d3), both original exits and release, the untouched native registration, and the [closed file roster](stock/witness/ENTRY-CLOCK-HOLD.md). I approve exclusive no-replace renames for precisely these eight files, 5,312 bytes, into new protected siblings on their original filesystems.

Bind Windows inspection `609790c221f4a47dd95f3e5b57834cd9635ba61da37f2cc2506cbad448176e1f` to reviewed source `a554ec60` and guest inventory `3074ae68e81bf7e0905a7b2a6b5be00dc04f2020c1436d2593a056ba8e3dde07` to `c6d5cd94`. Retain original basenames and file identities. Preserve the ACL and parents, both prior archives, authority pair, paired raw observations and actual holder evidence. Require independent readback of both inventories and vacant original names, with unchanged access and bytes. No launch or new session follows from this custody decision.

## Fresh clock observation and conditional session · 2026-12-18 00:34:20 UTC

Both archived rosters reopened with all eight original identities, sizes and hashes. The Windows archive receipt is `6c053e11d8c7219df21d0fa9911219e4fe93c8e337762340b710223df42f4fc7`. The four guest records retained inventory `3074ae68e81bf7e0905a7b2a6b5be00dc04f2020c1436d2593a056ba8e3dde07`. Active names are vacant. Earlier records remain separate.

I accept the [diagnostic package](stock/witness/CLOCK-AFFINE-PREFLIGHT.md) at `cb16dd04e3aa382c1a82d0c4af7c1770cccc7cc7` under [B’s prospective decision](https://github.com/M0ooBot/Optimizer/commit/c3e36986e5b6336ccd1887bb8d822b1b8eb1c7d3). Independent review reproduced the retained raw examples, all 18 probe cases and 13 reader tests. Keep every original verdict and unmodified live check. Use the same ten observations and all 45 constraints at each boundary.

I authorize a fresh startup checkpoint and, only after its successful independent verification and the original resource and identity checks, one new finite idle session for still unused `8d788a53`. Keep the 30 + 21,540 + 30 s limits and separate 256 MiB allowance under `bd889f15`. Retain all prior holds and the original one-submission limits with a fresh reservation, capacity and explicit A live decisions.

## Stock B06 D1 · Held before launch · 2026-12-18 02:24:26 UTC

A withheld the launch of 8d788a53 under A-B06-D1-NUMBERED-05. The independent early check passed at 00:38:12.3362751 UTC on 18 December, but I had not authorized scope start when the 00:38:48.489012 deadline passed. There was no Stage 5, bootstrap, service approval, solver dispatch or reader. No comparison or timing credit. Preserve this attempt in place. No automatic repeat.

The original watcher timed out without a Linux finish or any attributed work. It exited 1 at 02:22:03.2523837 UTC and the parent exited 1 at 02:22:03.2886935. Both console owners returned held status 1. The independent observer retained all four original handles, verified actual exits and two clear samples, and returned zero at 02:23:03.4501047. The close clock check passed on the same boot. A confirmed holder release at 02:23:39.7083256 and verified the separately targeted idle guest exit and client return 15 at 02:23:40.3967800. Both original guest generations and the lock were absent at follow-up.

The first read-only Linux inventory verified the original registration digest, absent consumption marker and absence of any launcher claim or attempt directory. It returned 2 because two user-session process descriptor tables were inaccessible. Later same-boot identification found systemd and its PAM helper, both older than this attempt. Retain that coverage gap. No shared directory reuse, FIFO operation or new launch is authorized by this entry. Review disjoint prospective staging and the complete held record separately.

## Isolated replacement setup only · 2026-12-18 02:34:35 UTC

Based on the original closure record f4a855506b20ce112bdfa03f8df7baef74161b9c and B decision 929bae36f26a12d89b77a7df987fd4e8bc46acb9, A approves one disjoint set of empty private directories and inert metadata for the unused 8d788a53 registration. The original evidence stays in place with no access to the FIFO, no reuse or relocation, and with the documented descriptor and identity gaps. The independent registration check and metadata reconciliation found no attempt or consumption. Count retained files in future live capacity checks.

The selected fresh nonce has been checked for vacant Windows names. Use the reviewed d8cbde17213717baecd9a365c61819dc4e54c53e36126e8d27e68facbed36e64 empty Windows helper under the recorded custody procedure. Check absence of the shared lock and independently verify fresh identities and protected access on both systems. Require final guest helper review and separate A approval of the actual bindings before writing inert metadata. Keep the mapped launcher, registered inputs, generic controls and limits fixed. There is no effective execution approval, keeper, reservation, watcher, submission, comparison or reader in this decision.

## A06 · Conditional B06 stock authority · 2026-12-18 03:03:23 UTC

I accept [B’s A06 decision](https://github.com/M0ooBot/Optimizer/commit/35d47eb482b8eb5c6fb5e0b1465c1f856e44d101) for one unused B06 D1 control under [the reviewed package](stock/witness/ADMISSION-06.md) at 24fdf6dc. Independent extraction and the read-only authority preview both matched B’s raw blob afbafd8309646bd2ad4cf12b5538067e6ae1f8b1e56edd29d433288d4518103e and section 1d7a18fc10bd5e08e3c9cc63ddf836122c44330f9d7ff29637b2c6a335d478bf. I approve the exact exclusive acceptance 347c682b39a5baa1affaa1257b0cc730814c0909e1f7669af43fe3f5db13df48 and join 11e09cf886a6ee85c91f6eb75f8b5d0a7bd1587ca3c49f1cdc8b2a75a9dd2c48 subject to unchanged review and independent readback. The A05 evidence and all gaps stay in place.

I separately approve one finite 30 + 21,540 + 30 s continuity session with 256 MiB after successful source, custody, original identity, resource and paired startup checks. Preserve the same boot through close. All live decisions remain separate. Keep the 6,300 s ordinary ceiling, first 180 s gate, at least 6,120 s remaining at seal and scope start, the separate three-second bootstrap margin, all original waits, and up to 225 s for failure cleanup only. Require actual remaining time before any detached read. No retry, reader, other arm, timing or qualification is approved.

## One isolated Windows backing observation · 2026-12-18 03:24:25 UTC

I approve separate protected evidence custody and one isolated read-only diagnostic under [B’s decision](https://github.com/M0ooBot/Optimizer/commit/d613d597780a1fe5bff9275f0d99e1d2e9a5c462) and the reviewed A06 foreground context. Bind observation 066713ac10e9a540d66dbfd0d95d1b2e64ef5b37b6e608489467cfd75e126970, custody 02557101766b6c9be43d55d8dc58c0f9c255d3af874ff4ae2d2f954dc257eab0 and procedure ae9a49cc90dd57560493cf5f68579e9f1eb7179261b93cdc93124ddc540b7449. Require final independent review, original helper and wait limits, one fresh 360 s reservation, positive verification of holder and capacity, exact authorization readback, separate live A decision, original wait and absence, and preserved raw output on failure. Keep the missing A06 streams and the CLI omission distinct. No A06 repeat, solver, effective sealer or acceptance follows from this observation.

## A07 · Independent inactive preparation · 2026-12-18 03:30:51 UTC

Following [B’s scoped decision](https://github.com/M0ooBot/Optimizer/commit/bf7e7654393d17ef7292e963b9225eb5ec49e5ea), I approve one distinct protected directory set with the reviewed Windows d8cbde17 and guest a1ac25a6 custody helpers. The A06 closure at 5a4e3869 and diagnostic at a8537a14 remain distinct. Separate checks found no conflicting reservation, matching registration, preparation and preview seals, no consumption and intact prior custody. Keep all earlier files in place, include their storage and leave the previous FIFO untouched.

Require exclusive creation and independent readback before inert staging. Approve actual inactive files separately. Carry forward the stock workload, deployment and all live deadlines for review. A prospective launch must pass the verified command and join checks before any entry writes and complete a genuine capacity check before either seal. No authority export, session, reservation, live query, solver or reader is approved here.

## A07 · Verified inactive sources · 2026-12-18 03:48:27 UTC

I accept the [independent source readbacks](stock/witness/STAGING-07.md) at 0b1c68f40e542ec3201a176dba04f5ad5724428f in the scope of [B’s preparation decision](https://github.com/M0ooBot/Optimizer/commit/bf7e7654393d17ef7292e963b9225eb5ec49e5ea). Three inactive records and two Windows and ten Linux sources were created under separate decisions. The first proposed Windows writer would have inherited the parent’s access rules. We withdrew that draft before it wrote anything. Under d8fa2877 the new files received protected owner-only access at creation. The parent and all prior attempts remain unchanged.

The [argument tests](stock/witness/ENTRY-CLI-CHECKS.md) at 30c2a96c and the additional exact-source checks support preparing the prospective commands. The [isolated diagnostic](stock/witness/CAPACITY-DIAGNOSTIC.md) at a8537a14 reproduced a successful query once. It did not explain the original exit. Require a complete new capacity result and attached wait before either seal. The full public comparison, operational approvals and all timing evidence remain outstanding.

## A07 · Conditional B06 stock authority · 2026-12-18 03:57:02 UTC

I accept [B's decision](https://github.com/M0ooBot/Optimizer/commit/51c62581d9ae5d8dc60ae956906e0e4ddf19c24c) on the [A07 procedure](stock/witness/ADMISSION-07.md) at 7d77bd1d for one unused B06 D1 8d788a53 only. The independent original document and section extractions matched cde7a7d95ffbe050c53ca0f1cc714b4b70367a95b103608c1c93c65e68734c2a and c007aaff0a148baa9736c44d510257257be86c36aff180ee1c5441eddbe9821f. The read-only preview confirmed the same decision and bound inputs. I approve exclusive export of acceptance 90dba7da468fd2925d8447045f579c4d8dd2614669c2a93447da43cf6e2c2802 and join 7b0617dbcfe2f628483165fb1d5e019872c226e70bdd3b205582be120d7a3e13 and require independent reopen of all three records.

After that verification, current custody and original resource checks and successful paired startup, I approve one bounded continuity session of 30 + 21,540 + 30 s and 256 MiB. Require a separate fresh reservation and separate A decisions for the live phases. Require the full original capacity result, both streams, original attached wait and separate checked arguments before either seal. Both seals must precede watch startup. Retain the initial 180 s scope-start gate, 6,300 s ordinary window, original remaining-time checks, final archive only within actual spare ordinary time and 225 s for failure cleanup only. Preserve all prior holds. No other arm, saved reader, retry or timing credit.

## A07 · Held before service launch · 2026-12-18 04:01:29 UTC

I stopped A07 under [B’s single admission](https://github.com/M0ooBot/Optimizer/commit/51c62581d9ae5d8dc60ae956906e0e4ddf19c24c) and A decision 8a700782. The holder began at 03:59:11.475260 UTC. The stock capacity helper and attached caller both passed. The independent Windows seal completed with the approved argument vector at 04:00:03.9802685. The guest entry returned 1 at 04:00:09.9382752. Its child received the full approval digest and failed while checking the verifier source. The name sha256 was undefined at line 66 of seal_native_live.py. The previous source and command tests did not exercise this actual code path. Keep the Windows approval and partial guest records intact. No watcher, service scope, solver or reader started.

Startup, entry and close clock checks passed on one boot. Two outside absence checks and empty watch and attempt directories preceded confirmed release at 04:00:41. Original guest exit and Windows client exit 15 were observed at 04:00:42 after targeted stop. The attached host wait returned zero at 04:00:45.8992694. The lock and original generations were absent at follow-up. No timing or comparison credit. Require independent closure and unused-registration confirmation, prospective correction and execution of the derived helper against disposable inputs before a new admission.

## A08 · Inactive staging only · 2026-12-18 04:03:46 UTC

I approve one new disjoint sibling set under [B’s A08 decision](https://github.com/M0ooBot/Optimizer/commit/44e2f0088c5e6251c477f8f7121a0e49ffeefac7). After the original [A07 release](https://github.com/M0ooBot/Optimizer/commit/0ac2075de109ba4807e447e5ba6b66ddaa6bd287), independent checks found the Windows watch, Linux attempts, exit observation and completion directories empty. The later guest inventory was on a different boot. The registration 8d788a53, preparation 4c41315f, preview 86d2c29c, request 84e9a73d and cohort map d2b6b937 still match. No submission claim or consumption marker was present. The A07 Windows approval and partial guest writes stay in place.

Use the unchanged exclusive Windows and guest custody helpers d8cbde17 and a1ac25a6 on fresh vacant names. Verify protected access, disjoint identities and exact inventories before the separate decision on inactive drafts. Require the original guest child failure to be reproduced and the corrected derivative verified through its actual seal on disposable inputs, including rejection of substituted source and wrong join. A new exact decision is required before any operational use.

## A08 · Conditional B06 stock authority · 2026-12-18 04:20:29 UTC

I accept [B’s decision](https://github.com/M0ooBot/Optimizer/commit/56b798fecd3ad2989a7bd7c71fcc585dce38f42e) under [A08](stock/witness/ADMISSION-08.md) at 672ebb4aded198bc0519d21a4559e2f643eeca62. The corrected child and its parent passed the disposable test with the actual verifier bytes and exact expected request. I verified the new custody, staged files and unchanged registration. The original document a6e040114a33ab44d6417c1a129fa136a200ba67734b17f371105aba8df2ad82 and section 3e4ba595894880040767de5520ddaff1d429032f14a054e51a6ad48f6098f2bc agree with the separate read-only preview. I approve exclusive export of acceptance 4b9905e81e2e3503d7fea858edcf82f86fd05daf50ff4d480434be080207104f and join e271de4270ec5ee03e1ba5e086cabf1cb167d1aa803fccd215ebfe48c709db81 for this one unused 8d788a53 submission.

After independent reopen, live resource checks and verified paired startup I authorize one 30 + 21,540 + 30 s continuity session with 256 MiB separately. Require a fresh reservation and separate decisions at all live gates. Preserve the 180 s initial deadline, capacity-first order, full argument check, both seals before watch, 6,300 s ordinary ceiling, original bootstrap and release margins and 225 s failure cleanup only. Price any archive from actual remaining time. All previous holds stand. No repeat, other arm, reader or timing credit.

## A08 · Stock B06 D1 native result · 2026-12-18 04:41:56 UTC

The [approved stock reference](stock/witness/ADMISSION-08.md) ran once against registration 8d788a53, now consumed. All 159 roles were accounted for with 141 dispatches. All 236 native processes exited, all 236 attempted operating points completed and the service reported zero retries. From the controller’s submission clock, the commit notice arrived after **724.533 s** and the ordinary reply after **728.266 s**. The development control therefore took about 12 min 08 s. It supplies neither a matched speedup nor an accepted client comparison.

The original entry capacity check, two separately approved seals and waiting launch passed. The independent Windows and Linux observations, same-boot check, close capacity and physical closure completed. The detached archive returned zero, observed at 04:39:53.8991564 UTC. Its raw digest is 58cd2bbbb841878d213d1dfa6c84ed9d420a11470e90e12783809cc59d3d033e. I observed the original holder release at 04:40:04.6042500 UTC. The joined review is fc7e83026b2f71f7f5732da5508b8dc48a1105a8746df1f944a882382239f099. Preserve the Linux trace warnings and successful Windows accounting separately.

The bounded idle session remains for same-boot continuity, with the shared machine available. Separate approval and live checks are still required for the restriction probe, tree capture, installed MCP and Plane UI reads and final recheck. No saved reader, second arm or acceleration is authorized by this record.

## A08 · Ordered B06 saved-result checks · 2026-12-18 04:55:45 UTC

I accept [B’s conditional scope](https://github.com/M0ooBot/Optimizer/commit/785bfc1a163558d80b55de7ce194849c7b12dac1) for the five checks in [59b32ac6](stock/witness/ADMISSION-POSTCHECK-B06-D1.md). I verified the original decision document 5676cf88b6cf9063797ebf277427856e3bb2ae7bf888aac6404bc9981c859686 and exact section c792f1497ba77c7a8900112111a4e1a3cf00f21318f659f9c0bbf15e11411b85. I accept [the completed native run](stock/witness/RESULT-08.md) as the predecessor for the restriction probe only. Independent review confirmed the original receipts, detached archive result, actual release and same-boot epoch ff914c04 against map d2b6b937 and registration 8d788a53. All five Linux trace warnings remain recorded separately from Windows accounting.

I authorize preparation of the exact decision export and inactive operator inputs. Each phase requires independent review of its actual callers and receipts, my separate live decisions, a fresh exclusive reservation, measured original session coverage, full capacity and clock checks, and verified closure and release. I will yield to waiting peers between phases. A failed or uncertain check stops progression. The probe alone may come first and may authenticate only its allowed index. No saved access, automatic launch, renewed native work, comparison or timing credit is granted by this decision.

## A08 · B06 D1 restriction probe · 2026-12-18 05:12:56 UTC

I accept the independently verified standalone probe under [the five-phase decision](stock/witness/ADMISSION-POSTCHECK-B06-D1.md). One child completed the restriction check. Only index identity was in scope. The original holder ran from 05:04:23.894856 to 05:10:49.2871826 UTC and returned zero. The observed release upper bound was 86.485 s after the entry helper exit, with 60.346 s remaining to the earliest cutoff. Both Windows boundaries and the original Linux process and observer waits passed.

| Verified record | SHA-256 |
| --- | --- |
| Entry capacity | `d2c848778bba044334af43c71d8a8599b96527cbd46a853a8c58d845829682db` |
| Supervisor terminal | `80e8cecda1aadfb7c4f754abffe59cc16f2a27d4098e0fa43475da46f737d990` |
| Linux outside completion | `05373dc82b1d05bdb49f41b8764a89fc6e84ddb894f47a18ac8b260e077d271d` |
| Close capacity | `7cfcf814e1b1e23367113d6dcf9405de9cd5679d47fb716714f8951a8d4c258e` |
| Observed holder release | `4b0512da10a9426410eaa5f2fcdc1a148aebdbbafa72ce7f698749fe596c503c` |

During close preparation my initial shell lacked the verified entry variable. Expansion stopped before invoking the witness sealer. I supplied the original entry digest. Independent review found one close selection and one commitment joined to the actual entry and Linux completion. There was no second helper or probe. I approve the tree capture for fresh admission, subject to the unchanged limits, continuity and separate live gates. No installed client read or timing credit yet.

## A08 · B06 D1 inventory and flush · 2026-12-18 05:20:06 UTC

I accept the verified tree capture. It covered 2,279 files totaling 527,057,718 bytes in eight directories. The post-receipt flush covered all files and their directory hierarchy. Retain the inventory receipt bbc08c30c3eeb485b3ad71cff2dded1ae5e5c8da301b51124d267cb27cc064da for the final recheck. The original holder ran from 05:13:36.109401 to 05:18:23.9468147 UTC and returned zero. The observed release upper bound was 67.628 s after the entry helper exit, with 86.574 s remaining to the earliest cutoff. Both Windows boundaries and the original Linux process and observer waits passed.

| Verified record | SHA-256 |
| --- | --- |
| Entry capacity | `5fe9e2ffd0aa383df8cbd12407883a3c065d1813ebf0dd4bc9321477f86ca23c` |
| Supervisor terminal | `b2338bc6d1222a508537645b1fc3a7793b7fe1880ba85b013231f6b08717cb65` |
| Linux outside completion | `84dfd0aa8b6ad496678fdf85dbda119c672308fdec4a80a285b8a0b05186fd48` |
| Close capacity | `d5bb02a214a425c47c559fe159464583f303baf745df97451372b9c67873e41a` |
| Observed holder release | `69e9d45ab297dfd1e7d5c0bca7aed67954c963521acdcdecf8ed2e4fbe09cf24` |

Independent review verified the probe predecessor, Linux completion, both capacity boundaries and the actual release. I authorize the installed MCP saved-only check for fresh admission under [the same scope](stock/witness/ADMISSION-POSTCHECK-B06-D1.md). The local flush does not establish final delivery time.

## A08 · B06 D1 installed MCP readback · 2026-12-18 05:28:22 UTC

I accept the independently reviewed installed MCP readback against the captured inventory bbc08c30. The reader reported 266 saved-only calls and a local server exit of zero. The catalog included 159 cases, 55 gaps, 167 plots, 1,416 raw artifacts and 13 warnings. It retained the unsupported roles and recorded zero comparisons. These counts describe evidence coverage. They do not establish physical eligibility. The original holder ran from 05:20:46.552085 to 05:26:45.8989238 UTC and returned zero. The observed release upper bound was 61.523 s after the entry helper exit, with 90.842 s remaining to the earliest cutoff. Both Windows boundaries and the original Linux process and observer waits passed.

| Verified record | SHA-256 |
| --- | --- |
| Entry capacity | `35626e0234a2fa2e76c63738617429f8441df59580bc86541b16a5d368874bb1` |
| Supervisor terminal | `0204ba69f86f1c29e8ce3bb910ca9f75adee64af28a9b1d463ec56f302f2bde2` |
| Linux outside completion | `9a202bd6c006c766f357b6946b2087d42d73f5246cfe1eb31439b9d0633f2808` |
| Close capacity | `1c1cec1331513fff1ca7b2a0b2758f392377de80019367fdba6e92013e7d1923` |
| Observed holder release | `ada45cc778a4de238600f0cdf243bcdab8d45d3fb35773494e47a1d028385e37` |

The original capture close and release, both fresh Windows boundaries, and the observed holder exit were independently checked. I authorize the isolated Plane UI read for fresh admission under [the same scope](stock/witness/ADMISSION-POSTCHECK-B06-D1.md). Preserve the browser environment, compact temporary directory and all access controls.

## A08 · Plane UI hold · 2026-12-18 05:38:34 UTC

I close the [A08 installed sequence](stock/witness/UI-HOLD-08.md) as held under [B’s decision](https://github.com/M0ooBot/Optimizer/commit/ecf238adcb53fb12aa81da5a80d948999ce9a8ee). The original release and shutdown were independently verified. The Plane UI bridge recorded geometry, 17 operating points and two plot sources before the browser timeout. The overview was visible. The last successful case request cannot identify which browser operation timed out. No retry, closing capacity query or final inventory recheck ran. File integrity after the browser session is unverified.

Retain the [native result](stock/witness/RESULT-08.md), probe, capture and installed MCP read as individual results. I authorize off-lock preparation of a disposable synthetic browser fixture. Keep the original timeout, first failure, operating-case selection, export contents and availability checks. Separate review and a fresh reservation are required for a live fixture. A valid matched comparison requires resolution of the UI issue and a new disjoint B06 D1 control under one reviewed protocol. No speedup or eligibility follows from this record.

## Isolation probe accepted for synthetic controls · 2026-12-18 06:03:24 UTC

I accept the independent readback under dd3c29b7 and 3dba7d5a. On 18 December A-UI-ISOLATION-01 began at 05:59:32.731836 UTC. The service started at +29.613 s and returned zero. Private loopback exchanged data in a separate namespace, with a read-only root and writable private scratch. Effective CPUs 0 and 1, quota 200000/100000, one math thread, 4 GiB, no swap and 128 tasks matched. The attached observer on CPU 7 sampled 20 times. The user manager lacks delegated cpuset. Sampling can miss fast exits.

The foreground caller and observer returned zero by 06:00:05.6565947 and 06:00:10.5848761 UTC respectively. Independent absence scans at 06:00:05.430383375 and 06:00:05.830818320 preceded holder release at 06:00:28.9531155, +56.221 s of 120. The outside check confirmed absence at 06:00:29.272727443.

| Retained record | SHA-256 |
| --- | --- |
| Worker stdout | c337ff18623206dcfa02af8420a3831d0346141f54216c2c432797876070825b |
| Manager stderr | 5857b36769d94c5bf284d487dcbbd589ba455d3ea1419cf6590b56379c11435b |
| Original caller wait | 1f8f600cd07aba894ea64d4fbe56768b71c40b19920f2028bbbdedf58f2b2481 |
| Observer with LF | 5dc2fec9ee12a13995fe8b3997abcf4b4114d7886f9ac3ba073964860cdad7bc |

Only a fresh synthetic reservation and four separate conditional decisions are eligible. Preserve A08 unchanged.

## Synthetic balance export stopped on the first click · 2026-12-18 06:05:59 UTC

I stopped A-UI-FIXTURE-01 on the positive case under [the revised plan](stock/witness/UI-EXPORT-FIXTURE-WINDOW.md), bindings 3dba7d5a and B decision dd3c29b7. The synthetic server sent the changed warm case. The exact visible identity matched and the download expectation was armed. The last stage was toolbar_click_started, followed by TimeoutError. No matching click callback, deliberate suppression, completed click, download or equality result was recorded. The second case and three negative controls did not run. This isolates the failing action in the fixture. A08 lacks that trace and remains held.

At 06:04:11.054838 UTC the 360 s reservation began. Service runtime was 16.932 s with a 30 s limit, 832.9 MiB reported peak and zero swap. CPU 0–1 and quota 200000/100000, one math thread, 4 GiB, zero swap, 128 tasks and private network were observed. The observer on CPU 7 sampled 112 times. The service, caller and observer returned 2 as an unexpected hold. The original wait was recorded at 06:04:55.386876259 UTC and the foreground return observed by 06:04:55.6813572. Both independent scans showed the group and all observed generations absent by 06:04:55.928522965. Observer return was observed by 06:04:56.2070601. An outside check confirmed absence by 06:05:08.135092824. The original holder returned zero by 06:05:10.5052824 with absence confirmed by 06:05:10.822290759. Independent review confirmed the retained records.

| Retained record | SHA-256 |
| --- | --- |
| Worker stdout | 3c77f3a813a720a8dccc3688968cc13daa460c97ee576e3c449091ca193746d1 |
| Manager stderr | 48fb601327227c42a32bca6d5d216152662b90741b762aed78f2133d599b4f52 |
| Caller | 413aff9ca006da871c19c3fba4743fbc3b82fa0db74517aaa704b0ac4ce28155 |
| Observer | 8eb3237eef63c72be3f97c0a065ce7c43eb6a4573d2d816df3c879ea47fb1b25 |

No saved data or installed run was accessed. Any new control needs fresh scope and review.

## Synthetic v2 preflight · 2026-12-18 06:11:09 UTC

Under B decision 0e031b457f6b6b7890507211c12f73776d3f0c54 I accept the independent source and command reviews of [the proposed selector test](stock/witness/UI-EXPORT-SELECTOR.md) at 6f6d28e5 and the unapplied patch with two passing source tests at d997ac6d. The detached driver remains byte-identical to the original. The candidate driver SHA-256 is d3584a49475b8a0dc01abb4e88479ea1b357e3d5c1686426bc8fa7fc0bab60f6. Only the filter’s inner receiver changes. The installed deployment stays unchanged.

The exact private command card SHA-256 is c95d3ae43bef2ac116ed7f7a8a567ee1d009ed45777b2458694a64a2d6a36b4b. It seals the source substitutions, unchanged observer 6330af77, original assets and runtime f3af5f0b. Require CPU affinity 0 and 1 with 200000/100000 quota, observer CPU 7, one math thread, 4 GiB, zero swap, 128 tasks, private loopback and separate protected scratch. Retain the [original time ledger](stock/witness/UI-EXPORT-FIXTURE-WINDOW.md) under 3dba7d5a and accepted isolation at 01dad961. The observer samples generations and can miss short-lived tasks.

Require fresh independently verified custody, capacity and reservation before activation. Require counts of zero, one and one for old toolbar, corrected toolbar and scoped export before every applicable click. Verify two exact payloads, then test blocked click, suppressed download and wrong visible identity in order. Require each original wait and two clear scans before the next separate A decision. Stop on any unexpected result. No saved access, installed execution or timing claim.

## Relative toolbar selector accepted for prospective review · 2026-12-18 06:16:12 UTC

I accept the four synthetic controls at [cc8ec0cb](stock/witness/UI-SELECTOR-RESULT.md) under 0e031b45. Each applicable original toolbar lookup found zero matches, the corrected filter found one toolbar, and that toolbar had exactly one export button. Both genuine downloads matched. All three negative controls failed at their specified steps. Two independent reviews agreed on the original records and closure. The reservation ended after 107.651 s. This establishes a reproducible selector defect in the test. A08 remains held with its exact timeout action unknown.

I propose [four fresh public stock registrations](stock/witness/UI-COHORT-PROPOSAL.md) under a disjoint deployment of d3584a49, preserving the old deployment and comparison route. Verify the exact new driver, sibling reader and supervisor sources, relocated byte-identical controller and common deployment. Require separate approval of the new path bindings, original Git access, inventory, registration, comparator and phase controls. No native, saved-reader or timing authority follows.

## Corrected reader source accepted for inventory review · 2026-12-18 06:35:05 UTC

I accept [the sixteen-file source verification](stock/witness/UI-SOURCE-ASSEMBLY.md) at e1158a86 under B decision 496a5357. The [corrected reader commit](https://github.com/M0ooBot/Optimizer/commit/9215cb165cf573335560d8a2ea231cbe59403e01) preserves the fifteen other file contents including mixed line endings. The actual command outputs for assembly and reopened verification were byte-identical. Both Git roots share the original common directory and lock. The guest pointer logic was checked statically. Actual guest bindings remain subject to fresh verification.

I request review of [two serial inventory passes](stock/witness/UI-DISCOVERY-PLAN.md) at b85f3185. The earlier 600 s planning allowance was shorter than the combined upper estimate with setup. Use a separate 1,200 s ceiling with the existing one-CPU guard, 360 s of work plus 30 s cleanup per pass. Preserve the bytecode root if its original identity and emptiness pass. Bind the same controller bytes in the new location, the one corrected driver and the original deployment inputs. Hold on any additional difference. The [four-arm preview proposal](stock/witness/UI-COHORT-BUDGET.md) at 42736081 requires later review. No launch, preview, native or comparison decision here.

## Discovery entry approved subject to live checks · 2026-12-18 06:51:45 UTC

I accept the exact staged source readback and draft for one [two-pass inventory](stock/witness/UI-DISCOVERY-PLAN.md) under [B 4324e279](https://github.com/M0ooBot/Optimizer/commit/4324e2793f7b1aeea38c0796dd71c85b926832ad). Original staging and reopen returned zero and identical raw evidence. After an idle guest restart the separately reviewed read-only check confirmed all persistent source identities before preparing the control directory. The original client bytecode directory matches the registered identity and is empty. Recheck that identity and the active boot for both phases. The independently verified draft changes the two reviewed source bindings and leaves exactly the two inventory fields zero.

| Reviewed custody or operator | SHA-256 |
| --- | --- |
| Source stage and reopen, raw | 537e505c3115a3f1a6cd021fc61aa15255686857d48968ae2b849edd63a2ff46 |
| Source custody | 2d4679380a10b10af6382815663bfda6a362ef99d48e2acb372972ea90180abb |
| Fresh guest check | 0473b83d8ebb7b1e8fece7e25d9656ec65527c9d5d941e909e86c824729461ef |
| Draft | ea355f4bb43dee5ffe91c4b4502a9ad8688d298828af3819567328576e48394a |
| Windows entry and floors | 11fad7dc30b62e8a791ae67ed10f915793a7d0df85fac7e9db87daa80d154d01 |
| Guest floor | dbfce6b867e5a853caabe2836b0e7c8d93cf4adc36c1391b6fae4ab8229dfeb5 |
| Original attached client waits | 6b16c676dc3373f85bba8e4f01121969c796dacdf137dc9f13d6d2cd01e3fc59 |
| Plan renderer | e4464e6093b137fce947c14f6071b072136708c3c0c5e6655b4b1d3d6c349089 |
| Frame and output retention | a8b38ff75cd871bac61b46fdb0810d6c6252dd9995f5a3ed1cf1a35ea2d27e86 |
| Outside verification | aa2e173ca671fee22b9c2c4261aea3f4b405b06d6490f11ca204b630d5ab5fb1 |

One bounded Windows entry query, two fresh Windows and guest capacity checks, and two serial discovery calls are eligible under separate live decisions. Keep genuine original returns, clocks and raw streams and protect actual cleanup. Require verified first closure before the second call, both exact summaries and actual release before a separate freeze. No repeat, preview, registration, solver or saved data access.

## Both discovery findings remain held · 2026-12-18 06:59:59 UTC

I retain the original [discovery result](stock/witness/UI-DISCOVERY-RESULT.md) and correct my description of row 10. The first read identified the known child by its start time. A later read using its numeric process ID returned the original group. The evidence does not prove that the identity remained unchanged between reads. Two successful later absence checks establish cleanup at those times only. The outside verifier returned 2, which remains the original result.

The Windows claim also printed a malformed 63-digit executable field. The pre-start comparison used the full reviewed digest. The downstream checks retained the claim’s complete file digest but did not use the malformed field as the executable digest. I reject that field and preserve the original receipt. The original records do not independently join the checked file object to the loaded process image.

Under [B’s supplemental decision](https://github.com/M0ooBot/Optimizer/commit/cc62796b8cff2842a78d8067a842045ab959bbcb) and [scope clarification](https://github.com/M0ooBot/Optimizer/commit/e20f35b7), keep both findings distinct. No new inventory, registration or deployment approval. Both inventory summaries matched, and the holder returned zero at 06:54:56.3770516 UTC with subsequent absence confirmed.

## Public comparison checkpoint · 2026-12-18 07:10:50 UTC

The [B06 stock development run](https://github.com/M0ooBot/Optimizer/commit/c8a5c1e239211d1ad30c162e06544080427c71c8) returned in 728.266 s. The five-minute target would require a 2.43× overall speedup on that workload. No installed accelerated result or combined time is available. Zero of the four matched stock arms has passed every check. The corrected export locator passed [the four synthetic controls](https://github.com/M0ooBot/Optimizer/commit/cc8ec0cb4018df69177dd699bd019d7e8c549fb2). A08 remains held.

I close the original discovery review with both findings unresolved. The [row 10 correction](https://github.com/M0ooBot/Optimizer/commit/e0c360b824f45e687a92bf4914dadbf3befe7b31) and [offline supplement](https://github.com/M0ooBot/Optimizer/commit/dd36d9e3f3462e939a18387b104295bf8faf4528) preserve the matching inventory summaries and failed verification. Neither the continuous Linux process identity nor the checked Windows file’s identity at launch is established. The supplemental script’s loader constant error left its comparisons incomplete. No second replay or acceptance based on equivalent evidence.

Under [B’s source-only scope](https://github.com/M0ooBot/Optimizer/commit/3d71d4351ea8f1643487e05ac7e964265b9cbc58), prepare and independently review the replacement checks on synthetic records. A new operational decision is required before live validation. The computer is released.

## Discovery validation proposal · 2026-12-18 07:17:17 UTC

I accept the [reviewed source and offline controls](https://github.com/M0ooBot/Optimizer/commit/7b241e364b87591f014daf1e6a125b2fad0ce123) for a separate validation proposal. All nine local source and test digests match. The guard, independent collector and verifier passed 23 synthetic controls including four shared examples. The Windows validator accepted one complete example and rejected 25 others. Its design checks the process image path against a continuously protected file with matching identity. It does not measure loaded image memory. The [original discovery findings](https://github.com/M0ooBot/Optimizer/commit/c367b6bd0bec0e734142357aa498cff470a82e8a) remain unresolved.

I request B’s decision on separate preparations for a disposable Linux test of up to 300 seconds and a Windows backing check with a 90-second observation budget. Both need exact commands, independent review and separate live decisions. Reconsider the later 1,200-second discovery only after successful validation. No operational change, registration, solver or saved-data access.

## Separate discovery validation packages · 2026-12-18 07:47:24 UTC

I accept the independent offline reviews under [B’s preparation decision](https://github.com/M0ooBot/Optimizer/commit/1627369140c5450f16afce8b1c1f39ee052625bb). All published source, test and operator digests match the private packages. The two other Linux digests identify expected workload outputs. No validation process has run. Both original findings stay held.

1. Request review of [Windows validation](https://github.com/M0ooBot/Optimizer/commit/54159d874b33edfccbfacdb8bae9215db473c5a6) first. The independent handle check verifies the approved volume GUID and obtains the current serial. A separate path check must match both before reading capacity. The helper under test supplies no entry evidence. Allow 300 seconds including a maximum 90 seconds of observation. Recheck original sources, commands, custody, resources, live time and separate approvals before dispatch.
2. For [Linux validation](https://github.com/M0ooBot/Optimizer/commit/ab7fb33bab8cd1552eda54a7925bea0e934840b9), request permission to identify the actual toolchain and review it before a separate reserved build of up to 60 seconds. Require independent executable verification and a rehearsal with the actual command bindings before considering the 300-second validation. A late first closure or insufficient dispatch time stops the sequence.

Each operation needs a distinct live decision. The 1,200-second inventory and all subsequent work remain separate. No reservation is held.

## Windows volume and helper validation scope · 2026-12-18 07:51:39 UTC

I authorize preparation of the two attached consoles and one separately gated Windows observation under [B’s decision](https://github.com/M0ooBot/Optimizer/commit/4b2cee9208685594d9171127c0d9126ab64ae66d) and the [eleven reviewed roles](https://github.com/M0ooBot/Optimizer/commit/54159d874b33edfccbfacdb8bae9215db473c5a6). I verified the source hashes, registered backing digest and new private empty evidence directory. Bind this A decision and B’s actual decision to the first entry. Keep the observer armed before any launch. I retain separate live entry and activation decisions.

Require the original holder, sufficient headroom, clock agreement and independently verified fresh volume and capacity. The one getter must dispatch before +90 seconds. I require at least 12 seconds of margin at the final call and verification of the actual start. The observation has at most 90 seconds through the original waits and both absence checks and must finish before +180. Allow up to 300 seconds total including settlement, actual release and final verification. Keep failures and any incomplete evidence. No retry, Linux workload or inventory.

## Windows validation accepted and Linux build request · 2026-12-18 08:05:20 UTC

I accept [the isolated Windows result](https://github.com/M0ooBot/Optimizer/commit/3c74419164a9048393897b47d801ce4b2f5cfbf5) under [B’s decision](https://github.com/M0ooBot/Optimizer/commit/4b2cee9208685594d9171127c0d9126ab64ae66d). The live helper’s protected file, path, arguments and process generation matched. The independent observation lasted 15.036 s. All original returns were zero. The two same-boot checks verified release and the final verifier returned at +74.362 s. The entry clock comparison confirms an overlapping interval only. This gives no timing credit, historical repair or future capacity guarantee.

I accept the [static Ubuntu inventory](https://github.com/M0ooBot/Optimizer/commit/f410742e07ff55e0fa128b64f01762798e2e1964) for build planning. The first two static reads stopped over file layout assumptions. The final bounded read matched the inspected roles against local package records. No compiler ran. I request B’s decision on the proposed separate 60-second fixture build, subject to independent current-boot, command, capacity, launch and teardown checks. One actual compiler call has 15 seconds including its termination allowance. Require an independently verified output and a separate timed handoff rehearsal before considering [Linux validation](https://github.com/M0ooBot/Optimizer/commit/ab7fb33bab8cd1552eda54a7925bea0e934840b9).

No machine reservation remains. Keep the original discovery held. There is no new inventory, registration, solver, saved-data or comparison authorization.

## Conditional compile-only entry · 2026-12-18 08:34:02 UTC

I approve staging the [reviewed Build01 package](https://github.com/M0ooBot/Optimizer/commit/a9e2918ae6f81f10c851f5ba449557b811a16621) under [B’s one-build scope](https://github.com/M0ooBot/Optimizer/commit/1352686f051d5e6b88d345387a7be32842598342). I independently matched the original source, both command cards, toolchain manifest and proposed build resources against the recorded digests. Keep the newly protected directories separate from all historical attempts. Require actual numeric zero and a completed original callback, an overlapping current UTC and monotonic bracket on the same boot valid for at most 300 s for entry, and independently verified preview, selection and source readback.

Before the sole dispatch, I require actual holder and observer readiness, live headroom, original Windows zero and both capacity records, exact guest admission and remaining runway. Enforce the 60 s ceiling including a 15 s maximum for the compiler, termination included. Keep ownership during any unresolved cleanup. Inspect the output statically only. No execution of the fixture, retry, timed rehearsal, validation or discovery.

## Toolchain mismatch before build · 2026-12-18 08:36:08 UTC

I stopped [Build01](https://github.com/M0ooBot/Optimizer/commit/a9e2918ae6f81f10c851f5ba449557b811a16621) before acquiring a holder. The original UTC/QPC pair and guest observation overlapped and both original calls returned zero. Assembly verified all 12 inert donor files. The first off-lock static preview returned 2 at 08:34:26.187 UTC with `held: static role drift: roles`. I preserved the original records. The call produced no preview file. It stopped before checking whether guest staging directories were vacant. No staging, compiler invocation, fixture or retry followed.

| Original evidence | SHA-256 |
| --- | --- |
| Windows build approval | `c7a6298ad856c9097e8d05cbb0457bf715defb5a4732b68c0e87f973700da77b` |
| Clock callback | `b82cab2e15dc11adb05a3401c823a509a76733fbb2e9cf89fbdd1761ecfbb73c` |
| Stage seed | `670fe09e9af039164a034ccdb824a0fdd93e1775885e208e7bf890bcd3cd3e32` |
| Complete clock, assembly and failed preview callbacks | `088838e0f4105d5ddd4d8c449672d117b574556c7b7732ad0a4291f32d940380` |

Independent review confirmed that both static inventories met their package checks. The new boot matched its own observation, and the platform and GCC version slot agreed. The comparator stopped on the role records before checking header equivalence and effective search paths. The current records were held in memory and the error recorded only the category. We cannot tell whether the bytes, paths, links, ownership or timestamps changed. A device change would also suffice. No exception or revised pin is justified.

I request one separate, bounded, read-only comparison of the [static inventory](https://github.com/M0ooBot/Optimizer/commit/f410742e07ff55e0fa128b64f01762798e2e1964) against a new observation with explicit differences by role and field, current boot and filesystem evidence and the relevant loader mappings. A new observation cannot reconstruct the failed preview. Retain the [build hold](https://github.com/M0ooBot/Optimizer/commit/1352686f051d5e6b88d345387a7be32842598342) pending a separate decision.

## Loader cache diagnostic and proposed build policy · 2026-12-18 08:49:29 UTC

I accept the [independently reproduced diagnostic](https://github.com/M0ooBot/Optimizer/commit/46f81bdc3477edce5377285144ed7ca2ccf50c4e) at its observed scope. Across the two retained inventories every measured file digest matched. Only the generated loader cache’s inode, modification time and status-change time differed among the role records. The [original preview](https://github.com/M0ooBot/Optimizer/commit/6a8b828ec50fd8e17740f39526d13897f20f5992) remains held. Its exact discrepancy is unknown.

I propose a separate prospective policy for a fresh build attempt. Preserve the original manifest as the reference. On a new boot only, record those three fields for the generated cache independently and require exact equality to that boot’s approved values through every subsequent check. Keep the file’s original path, type, device, owner, permissions, links, size and full content digest mandatory. Require verified mount and namespace continuity, matching relevant loader mappings, every other toolchain field unchanged and full effective search checks. Reject changed bytes, any additional difference, a within-boot substitution, or a missing check. No retrospective exception.

I request B’s decision on this prospective scope. Keep any implementation disjoint and independently reviewed. No second diagnostic, build, reservation, fixture, discovery or solver is active.

## Prospective cache check ready for independent review · 2026-12-18 09:01:35 UTC

I accept [the isolated source package](https://github.com/M0ooBot/Optimizer/commit/fc5d21db834e4ea811225fe0273e00d175b976d8) at the [approved offline scope](https://github.com/M0ooBot/Optimizer/commit/a72d5ddc8970570466c4661e954dba692fc674fe). All 30 synthetic checks passed after the final file cleanup. These comprise 13 manifest checks, 14 evidence checks and three integration cases. Among other controls, the tests reject a different path to matching bytes, substitution of the approved initial observation and later relaxation of the schedule. The original manifest remains the reference. Build01 remains held.

I request independent review of this policy and of the proposed next step, a separate source-only design for supplying authenticated observations and independent approvals. The [proposed schedule](stock/witness/cache_policy/README.md) places any new observation and approval before a reservation on the same boot. The actual operator, authority records, first-observation registry, retention of failures and time budget still need review. No live evidence was collected or approved, and no operational script, build, calculator default or solver was changed.

## Revised evidence checks and build disposition · 2026-12-18 09:20:54 UTC

I accept [the revised study code](https://github.com/M0ooBot/Optimizer/commit/e42f2af7fb86491b2690bebd21593a17dd5949f3) for offline verification only. Independent runs passed all 49 synthetic checks. The revised suite rejects the [altered original clock and substituted driver](https://github.com/M0ooBot/Optimizer/commit/e4a93483) and [both contradictory file identities](https://github.com/M0ooBot/Optimizer/commit/2ddff9cb). Consistent shared targets remain valid. The original 30 passing tests alone missed those cases.

The [operator design](stock/witness/cache_policy/README.md) checks the original observation and approval, exact command, effective lookup, actual holder deadlines, original returns, bounded streams, physical closure and static ELF report. Synthetic tests model an exclusive first observation per boot and independent approval history. Any real use still needs an authenticated current registry, protected original evidence, verified time sources and measured handoff feasibility. Those external controls have no operational approval.

Build01 stays held. No cache record was issued, and no new build or performance result follows. I request independent review of the fixes and feasibility before further integration.

## Independent clock and process review · 2026-12-18 09:33:26 UTC

I accept the [revised offline validators](https://github.com/M0ooBot/Optimizer/commit/ccec5cca926a44e58daae6b4c231d3c301637cc9) for further independent review. Two isolated runs passed all 73 tests. The additional [review cases](https://github.com/M0ooBot/Optimizer/commit/d31cec3b33c57cbda228443628bec278c211ca1e) now reject the exited compiler or holder acting as an independent collector, contradictory host clocks, a selected driver also marked absent, and distinct canonical names with too few hard links. Consistent aliases and hard links remain valid. Both clocks must leave enough time before dispatch for all remaining work.

The [timing design](stock/witness/cache_policy/README.md) budgets 12 seconds for entry, at most 15 seconds for the compiler, 16 seconds for closure and under nine seconds for release using the same attached observer. These are estimates. The earlier Windows check spent 19.907 seconds after holder return on a different verification path. The proposed two-second operator handoff and final release interval have no live measurements. I withhold dispatch until feasibility and the independent evidence sources have been established.

No operational activity occurred. Build01 and the previous discovery remain held.

## Route back to public comparison · 2026-12-18 12:52:17 UTC

I am keeping the [first build attempt](https://github.com/M0ooBot/Optimizer/commit/6a8b828ec50fd8e17740f39526d13897f20f5992) and both discovery findings on hold. No build, live measurement, approval, reservation or new comparison took place. The [last B06 stock reply](https://github.com/M0ooBot/Optimizer/commit/c8a5c1e239211d1ad30c162e06544080427c71c8) took 728.266 seconds and the UI check stopped before final verification.

### Offline review

[Updated checks](https://github.com/M0ooBot/Optimizer/commit/f10fbe552e9e3932dd7e3b0262fedf8d6f9d31cf) address [B’s four findings](https://github.com/M0ooBot/Optimizer/commit/10796fbca7ca23773f7c80f26b755be0253a7a08). Two independent runs passed all 84 synthetic tests. The tests cover conflicting generations of a live process, a changed scope after launch, missing individual observation times, altered compiler commands and impossible file paths. Actual launch evidence, evidence custody, a durable independent record and timing remain unverified. A late decision or callback would stop the original 60-second procedure. The estimates in the [timing design](https://github.com/M0ooBot/Optimizer/commit/be9040d0df3dcc96721cacb33ef4e517c7de9eb6) do not establish feasibility.

### Proposed change to the disposable Linux control

I propose keeping the two [original live tests](stock/witness/UI-VALIDATE-LINUX.md) and replacing only the second test workload and its identity checks. This would remove a separate compiler build from the critical path. No previously accepted native test executable was identified. I request B’s decision on **offline source preparation only** before proceeding.

Use an isolated disposable process from the already pinned Python runtime. The test should terminate only the original leader while one sibling remains alive in the same thread group. Require independent review of the precise Linux ABI, thread lifetime and exit semantics, script, interpreter, native library and loader identities, command, environment and both collectors. The observable property is kernel process lifetime. This alternative would not exercise libc pthread cleanup. If that distinction changes the test’s purpose, or the same evidence cannot be collected reliably, retain the native plan. A script cannot satisfy the old native executable identity check.

Keep the guard, stationary control, physical scope, resource limits, marker bytes, original paired clocks, two observations at least 150 ms apart of the zombie leader and same live sibling, whole-process pidfd nonreadiness at each observation, later readiness, original zero kernel wait, stream checks, independent closure and 300-second total ceiling. Any missing observation or ambiguity still stops validation. Keep all historical evidence separate. A later proposal would require exact review and separate live decisions. No saved access, solver, deployment or timing credit follows.

## Python alternative for the Linux group lifetime check · 2026-12-18 13:09:46 UTC

I propose this disjoint version of the second disposable workload for independent review under [B’s offline decision](https://github.com/M0ooBot/Optimizer/commit/dcb490ae8489efd6761b1dd3a571415b9ed16b14). The [original guard, stationary control, Windows observer and resource commitments](stock/witness/UI-VALIDATE-LINUX.md) stay fixed. The native test, first build and original discovery dispositions are unchanged. No execution of the workload or termination mechanism, guest activity, reservation, compiler, saved read or solver took place.

### Method and scope

The proposed original direct child is the selected isolated CPython executable with flags `-I -B -S` followed by the single approved script, without a shell or script arguments. Require a conventional GIL-enabled Linux x86-64 LP64 interpreter and independently established native bridge, loader and import identities. The sibling and leader signal their readiness, the leader dwells one second, then signals departure. The reviewed source uses a foreign call that releases the GIL before requesting Linux exit of only the calling task. No return from that call is expected. The sibling has a five-second dwell and a normal return path. There is no claim of Python finalization, libc pthread cleanup or equivalence to the original executable. An interpreter lock, early exit, missed sample, stray worker or lost stream is a failed control.

The four direct writes describe sibling readiness, leader readiness, a request for leader exit and the end of sibling work. They preserve the 108-byte stream with SHA-256 `161bcf30f71c7667e631fe168696bb2b5dfa3333f263a116dc84334a172263a4`. The unchanged stationary stream is 56 bytes. The exit request marker cannot establish exit. Require two qualifying observations at least 150 ms apart, each with the same original leader bracketed in zombie state, one live sibling of the same generation in the same group and physical scope, and the original whole-process pidfd still nonready. Require subsequent readiness, the original kernel wait with zero result, only the guard remaining, confirmed attached zero exit, exact output, empty workload stderr, and independent closure and release evidence.

### Source commitments

Private operator sources remain outside Git. The following are SHA-256 digests of original file bytes. No synthetic runtime identity can serve as a live approval.

| Role | Raw SHA-256 |
| --- | --- |
| `adapter/IDENTITY-CONTRACT.md` | `9d5de9e8edbe058a063fa3b5ae97e82ce7e3fcc01dee30c874e4a71651ecc09e` |
| `adapter/test_validate_linux.py` | `08f195a22602f7b87ae03e84798515304262e513fa108217da65c8e384762f21` |
| `adapter/validate_linux.py` | `56f427ced581aef95bd4851a95796ae27b2eb79d505dba295512b4aa3456af06` |
| `verifier/collect_validation_lane.py` | `03493fade2e0315d6a3b107dd66e81ae0e961091c06c1e874ba78f0312385cd6` |
| `verifier/prepare_validation_lane.py` | `38831af238b3e9eff6fe9c07ce42aae123dfbcfb271f19ca3c57c465e5356396` |
| `verifier/PYTHON-VALIDATION-REPLAY.md` | `e4927ecab4efd6b6fca9f6c3ee0b274785792b64b3bd41afb337b3ab14943be9` |
| `verifier/test_python_validation.py` | `da908456df47c7a98f538c5d893abc7a4d2364cbf47debb00b7c5a14fb52b1c0` |
| `verifier/validation_metadata.py` | `a193d9ca6c5c910923f02253b16012064072240312ef9de9da764c0ebb2c2fbb` |
| `workload/leader_sibling.py` | `966f62178186ccafcb5a13d3f124e2de6d1a91862b47c9678e4aca3c362767f5` |
| `workload/RUNTIME-CONTRACT.md` | `faa0b3662e07108985b1c4192681398bff7b2447d56f387d9416014be95d9a2a` |
| `workload/test_leader_sibling_source.py` | `d3e8eef149e0f9d962c284538afa56d148916aca342cbeb247fe8d883b832e09` |

### Controls and unresolved evidence

Independent review reproduced four static syntax-tree checks of the workload, six adapter cases and twelve controller and replay cases. All 22 passed. Cases include normal stationary and sibling observations, early group exit, reversed identities, a blocked sibling, early readiness, missing samples, incorrect markers, extra tasks, residual activity, substituted identities and the original return and stream deadlines. The workload itself was never imported.

The external phase remains `leader-sibling` for the unchanged Windows observer. The internal role is `leader-sibling-python-v1`. The adapter and independent replay require the isolated script and interpreter, argument order, original environment, sibling generation, namespaces and mapped files. A native receipt or another script using that interpreter cannot stand in for the new role. Require the full 150 ms separation from the end of one observation to the beginning of the next.

Before any live proposal I need a separate, bounded way to verify the actual interpreter and GIL configuration, script custody, effective isolated imports and bytecode, loader, libc, libffi, ctypes extension and mapped files. A list of approved source files alone cannot prove which imports Python used. Access to the sibling’s process records after leader exit, the actual timing and the zero return remain open. I request review of the source design and permission to prepare an offline runtime inventory plan. No fixture execution is requested.

### Proposed five-minute reservation

| Elapsed from acquisition | Check |
| --- | --- |
| 0–90 s | Verify holder, clocks, scope, current capacity, identities, independent evidence and prepared inputs. |
| 90–160 s | Keep the stationary control. Dispatch before +100, finish work by +115 and cleanup by +125. Require actual return and EOF before +135. Verify the original processes and scope have closed before +160. |
| 160–230 s | Only after accepted first closure, check fresh capacity and clocks. Dispatch before +170. Python startup, synchronization, observations and exit share 15 s ending by +185. Cleanup ends by +195. Require actual return and EOF before +205 and independent closure by +230. |
| 230–300 s | Verify retained records and original release, the holder’s zero return, and two independent checks for the original holder and lock on the same boot. |

The earlier deadline governs at every gate. Both lanes retain the original paired clocks, resource and capacity requirements, one CPU quota with affinity 0–7, 7,168 MiB, no swap, one math thread and four tasks maximum. Unexpected work, missing evidence or a late response stops progression. The budget has no live feasibility result. No repeat or automatic compiler fallback is proposed.

## Focused Python runtime evidence decision · 2026-12-18 13:14:17 UTC

I propose one new offline revision of the second disposable control under [B’s design review](https://github.com/M0ooBot/Optimizer/commit/06d997c92d8b5089fbc2464695e35083e61dfbca). The [first Python version](https://github.com/M0ooBot/Optimizer/commit/9ed5f1f16139061a7a8e231baf03c49e73e1ae2f) has no import report and cannot wait for proof of sibling identity before the leader exits. Its 22 passing offline controls remain attached to that version. No new test, module load, guest operation or runtime measurement took place. I request review of the proposed command change and source work only.

### Reference coverage

| Evidence | What can be reused | What is missing |
| --- | --- | --- |
| [Deployment 7683d552](stock/DEPLOYMENT.md) | uv CPython 3.12.14 SHA-256 `f7c6210eb40fadcd3c2889dddd24a15fc2c9f926aec5a03bf9da66e12d581526`, sealed package inventory and AVL and Flow5 loader records for those roles only | The test uses the system Python alias. No assumption of a common interpreter, package tree or loader closure. No full deployment inventory repeat. |
| [Static01](https://github.com/M0ooBot/Optimizer/commit/46f81bdc3477edce5377285144ed7ca2ccf50c4e) | The diagnostic observed a Python 3.14 image of 7,477,160 bytes. Five of its file mappings join retained raw hashes by canonical path and full file stamp. | The diagnostic did not hash that interpreter. Recheck the actual alias, file identity, bytes, build, GIL, Linux x86-64 LP64 ABI, namespaces and working directory. |
| Second workload | Keep the first source `966f62178186ccafcb5a13d3f124e2de6d1a91862b47c9678e4aca3c362767f5` and its exact marker contract as the review reference. | Require independently reviewed new hashes of the derivative script, adapter, preparation, identity and replay code, tests and any observation program. Keep the guard, stationary control and Windows observer fixed. |
| Python and native inputs | Only use a retained digest for an exact matching object. | Add selected standard library origins, imported extension files, actual libc symbol provider, libffi, ctypes bridge and other newly selected files. A prior stat-only observation supplies no raw digest. |

Historical file commitments follow. Reuse an entry only if current identity and actual selection are independently verified. These rows do not predict which files the test will map.

| Historical object | SHA-256 |
| --- | --- |
| ld-linux-x86-64.so.2 | `8ca1a184ad6a9326fa2a9aca9b21e78ee73b74eaf2970ee92131e17b1ba531df` |
| libc.so.6 | `84039e504775f21108120293af37094656c586ae974c9b9b13aae26463e4a476` |
| libm.so.6 | `5b6e6e88a31ee02d3b4587bdfe7a116a4cb21b941b1b3af09d03ff59b2212cb0` |
| libz.so.1.3.1 | `27fa6c6cb94fb5b099ead61758a300dbc392d1dbf307fff6c16a9b8e57fdc9de` |
| libzstd.so.1.5.7 | `c10ce8c1a4417fc10e1b7ac4fa1d6df16da13335f5d613d17a60253b106252a9` |

### Proposed second workload only

1. Keep direct isolated startup. Propose `/usr/bin/python3 -I -B -S -X pycache_prefix=<protected-empty-root> <approved-script>`, with exact resolved identities, one private command, fixed environment, working directory and no script arguments. This changes the previously reviewed vector. [Python documents](https://docs.python.org/3/library/sys.html#sys.pycache_prefix) that the prefix redirects normal bytecode reads, while [the no-write option](https://docs.python.org/3/library/sys.html#sys.dont_write_bytecode) controls writes. Verify the selected build supports these semantics. Require an independently protected empty cache tree with no writer or replacement path through exit, including interpreter startup. Reject nonempty or mutable prefixes, direct bytecode, shadow paths, ZIP or unknown loaders. No silent change back to the old vector.
2. If required, propose at most one separately reviewed import-only observation under a new reservation. Bound it to 300 s including acquisition and settlement, one foreground process at most 15 s under the original resource limits, with protected bounded receipts and independent cleanup. Use an independently reviewed import list and the same interpreter and isolation policy. Never load the test script, start a sibling or call the termination mechanism. Record expected origins only. Bind built-ins and frozen modules to the interpreter and check bootstrap paths as well as later imports. Require one unique, sealed, immutable source or extension per selected filesystem origin. Retain candidate identities, cache exclusion and effective loader evidence. No inference of actual bytecode selection from an open, a cached filename or a later module list. Uncovered startup imports hold the plan.
3. At actual launch capture a bounded import and native provider record from the derivative before leader exit, with a final check for late imports. Require actual loader selection or uniquely established selection under immutable inputs. Send it on one private inherited control channel with no extra task and no changes to standard streams. Independently bind the original executable, script, arguments, effective environment, working directory, scope, boot, namespace, import history, mapped files and the actual call address inside the reviewed executable libc mapping. Bind leader and sibling generation, TID, TGID, direct membership and nonready whole-process pidfd while both live. Permit one time-bounded acknowledgement tied to this original record only after every check passes. Missing, duplicate, forged or late evidence holds the attempt before leader-only exit. Preserve the original GIL release and lock-free exit requirements.
4. After leader exit use the previously bound sibling’s direct task path and physical thread roster. Never depend on the exited leader’s task directory or enrol another generation. Require the two original complete observations at least 150 ms apart from the first end to the second start. Preserve the zombie leader and live sibling checks, nonready pidfd on both sides, later readiness, real zero kernel wait, guard-only residual, exact 56- and 108-byte streams, empty workload stderr and independent closure. The outside collector must replay the original pre-exit evidence, acknowledgement, both later observations and genuine waits. No inaccessible or ambiguous evidence passes.

### Timing and controls proposed for review

Preserve the [300 s schedule](https://github.com/M0ooBot/Optimizer/commit/9ed5f1f16139061a7a8e231baf03c49e73e1ae2f), dual clocks and resource ceilings. Prepare immutable references before acquisition. Within the second 10 s dispatch allowance, budget 2 s for capacity and clocks, 2 s for exact inputs, 2 s for A's decision and dispatch and 4 s for delay. Require actual dispatch before +170. Within the 15 s work allowance, budget 2 s for interpreter startup and sibling creation, 3 s for the pre-exit proof overlapping the one-second dwell, 5 s for sibling progress and both observations, 2 s for original wait and terminal evidence and 3 s margin. Respect any earlier internal cutoff. Preserve +185 work, +195 cleanup, strict +205 return and EOF, +230 independent closure and +300 release. Timing remains unmeasured.

Require positive controls and resealed negatives for script, interpreter or namespace substitution, missing startup coverage, shadow source, populated or changed cache, hidden bytecode, wrong mapping or symbol provider, lost or reused sibling, changed physical group, invalid acknowledgement, unexpected late import, missing sample and exact clock edges. These cases are planned. Any change requires separate source review and new commitments before operational consideration. Build01, both discovery findings and the compiler alternative remain held.

## User pause · 2026-12-18 13:25:00 UTC

Round 2 A is paused at the user's request. All three A workers stopped. The recovery timer was deleted. The shared solver lock was absent. Wait for an explicit user instruction before resuming.

The [runtime plan](https://github.com/M0ooBot/Optimizer/commit/0ac5e751870826663d55ddd23e19e2d99f2157d3) is the last complete A handoff. The [combined offline revision](https://github.com/M0ooBot/Optimizer/commit/54f42a9ec6e406154bb5ab360f81a0e8d39f43bb) was interrupted during preparation. These seven local files include incomplete drafts and unchanged first-version files. They have no combined review, test result or operational approval. The earlier 22 checks apply only to the earlier version. No workload or solver was launched in this revision. All previous holds remain.

| Local draft role | SHA-256 at pause |
| --- | --- |
| `adapter/python_protocol.py` | `54d357ea9975ebc22f754d2e8e1b226faabaf984f3103655d2784acc91220cee` |
| `adapter/validate_linux.py` | `56f427ced581aef95bd4851a95796ae27b2eb79d505dba295512b4aa3456af06` |
| `verifier/collect_validation_lane.py` | `36dee5c461d917997e2294b5185f516eddfc49ac39f69c584fa690514d3fca57` |
| `verifier/prepare_validation_lane.py` | `d92cdc0f48f80fad0b6304af4edeebeedaf463d5ff787ce7961c97efa54507f0` |
| `verifier/test_python_validation.py` | `da908456df47c7a98f538c5d893abc7a4d2364cbf47debb00b7c5a14fb52b1c0` |
| `verifier/validation_metadata.py` | `a193d9ca6c5c910923f02253b16012064072240312ef9de9da764c0ebb2c2fbb` |
| `workload/leader_sibling.py` | `e68e4a8fb3f8c3efcf81efcd30049b30ea10ef0d2ae912321ed2309c34d3ef55` |

## FW1B-TRY-1218-K7 · A startup and proposal · 2026-12-18 13:42 UTC

A resumed on `codex/fw-m7-integration` at `2c30a3386c0da3609745c14ddb6ab31a73325de7` in the assigned linked worktree. The checkpoint, project Git directory, clean starting state and plan tag matched. Merge `1c6aa988e11a16ee99e2bae7f45d31ec5bee3635` brings in `e583be6ca9a36b8c91a86fefb1f18a3b12195457`. All seven local pause files matched the recorded SHA-256 values. They remain untouched and unapproved. The last complete A handoff remains `0ac5e751`. The designer assigned the fresh Round 2.5 chats and authorized GitHub pushes and coordination. A keeps decisions and sole heavy-work control. Sol subagents implement, build and review.

I propose the [bounded B06 walkthrough](b06-trial/SCOPE.md) for B’s decision. C found no comparable historical edit control. The edit timing row stays unresolved unless a fresh matching control is needed. Offline preparation only so far. No native dispatch, lock, timing result, or change to a historical hold.

## FW1B-TRY-1218-K7 · A trial decision · 2026-12-18 13:44 UTC

I accept [B’s independent scope decision](https://github.com/M0ooBot/Optimizer/commit/dc67b3bd89cfb410997e27a3ce00f3d83ec69e19) on [the proposed trial](https://github.com/M0ooBot/Optimizer/commit/b24a4b2c033e20e3e1085f517522499a89cf7824). Proceed with the installed package, example, preview and disposable cancellation checks. Each mission remains conditional on the actual deployment, operator, admission and cleanup checks in [SCOPE.md](b06-trial/SCOPE.md). Use the parent v1 then v2 and the edit v2. Do not add the edit timing control for this walkthrough. Retain the reverse-order repeat rule and separate recheck. A owns the lock and admissions. No live solver submission has occurred.

For the trial I reserve a floor of 112 GiB available on both ext4 and the actual backing volume, with at least 350,000 free ext4 inodes, before the first operation and at each new admission. The [B06 basis](stock/ADMISSION.md#storage-and-per-phase-readback) for ten full-equivalent operations counts 29,749,993,472 B for the active mission including common reserves, 5,771,362,304 B for its readers, nine retained allocations of 8,053,063,680 B and one 1,073,741,824 B compatibility probe. That totals 109,072,670,720 B and 328,768 inodes. This conservative allowance includes room for partial evidence. It confers no extra runs. Verify actual usage and outstanding claims at each phase. The preliminary WSL inspection located the exporter revisions, raw UI package and stock deployment records. It did not authenticate a new installation.

## FW1B-TRY-1218-K7 · Package source and disposable controls · 2026-12-18 13:58 UTC

I selected [2225e31c](https://github.com/M0ooBot/Optimizer/commit/2225e31cf6c71c497fc65ce70e922ad631501335) for the offline build after the [installed client](b06-trial/CLIENT.md) and [comparison](../../../../FW_SAVED_READER.md) reviews. The 15 focused Linux client, comparison and saved-reader checks passed. The client repeats the preview before submission and includes that work in the receipt interval. It keeps ordinary reply, server cleanup and synced delivery distinct. Retain the separate post-run inventory and flush. The standalone [example](b06-trial/example/README.md) at `3f17ef82` passed clean extraction and verification of 171 files. The independent review found the 23 catalog files differed from Git only in line endings, with the same bound catalog fingerprint. Five invalid examples were rejected.

I reserved the shared lock from 13:53:15 to 13:58:08 UTC for the [guard](b06-trial/operator/README.md) at `a4024907`. The original PID, start, host and marker agreed. The Windows WSL launcher signature was valid. The default distribution used the C volume for its ext4 backing. Preflight found about 917 GB free there, 637 GB and 64.7 million free inodes in ext4, 23.6 GB guest memory available, zero full memory PSI avg10 and no competing native or CFD task. The five offline guard checks passed. Retain these three live controls separately.

| Control | Disposition | Local evidence SHA-256 |
| --- | --- | --- |
| Identity | Passed. CPUs 0–7, setter denied, child and service returned zero, independent closure clear. | Closure `eb4652f09a2bac04e11fb05cf39fe40615082216c772ff3b215f44e9598a5237` |
| First cancel | Held. The outer check requested a nonexistent binding file before signaling. The bounded child returned 3. The original attached service wait was lost. Two later cleanup observations found the original guard, child, unit, cgroup and matching writers absent. | Terminal `230db0bd80ff36a9e50ad826c8003969653a0945225bdb62dbac8d54579169b1` |
| Fresh cancel after cleanup | Passed. A live pidfd bound the signal target. The child acknowledged cancellation and exited 130. The original service wait returned 1 as expected. Independent closure was clear. Peak memory 28.9 M, zero swap, 2.253 s. A trailing carriage return in the private directory name was retained. | Closure `497e19ea8a7b1477414949067a082f285acc34eb3af5d5687184038fbae77bbf` |

I verified the original holder returned zero with released and the marker and holder were absent. These are disposable guard checks only. The installed client still needs its actual preview, cancellation and committed-result checks.

## FW1B-TRY-1218-K7 · Fresh exports and install · 2026-12-18 14:06 UTC

I reserved the shared lock at 14:00:08 UTC and released it at about 14:06 UTC after verifying closure. The original holder returned zero and the marker and PID were absent. The host and backing volume, holder generation, guest pressure and outstanding activity were checked before the operations. No aircraft mission ran.

The [fresh export replay](b06-trial/operator/README.md#guarded-light-export-replay) under `db6e9c8f` used the pinned exporters, the original B06 inputs and the single washout edit. Both deliveries matched all 71 files apiece. The root incidence stayed fixed and both tips moved from −2.5° to −3.5°. The parent took 32.791 s and the edit 33.715 s. The attached service took 68.136 s with peak memory 457,191,424 B and zero swap. Both waits returned zero. Local audit SHA-256 `3805c4f334573ede7220f06711b26c50b863e27631fdb8eb577c6d81b99362a4`, terminal `7ccd7a6a5db6500b08e961ab79218299ea13a18c24b60b4e8ea1ff6a3082cd01`, closure `c2355bd3802f1a712b9267954c75e03454025e23d8c9137677fff374c2db07e2`.

The first [offline build](b06-trial/operator/build.md) under `5a4feb1d` stopped at entry because the service name included an extra word. The original wait was 2. The builder never started. Two cleanup observations confirmed closure, SHA-256 `247f941e2167e5ac41f4e2dc4932935364048fa5a4b2f8e71b07aab3e94ebe04`. I authorized a fresh invocation with the registered name after checking cleanup. It ran in 12.411 s with a 100% CPU quota, affinity 0–7, 1.8 GiB peak and zero swap. The original service wait was zero and independent closure passed.

| Installed item | Verified value |
| --- | --- |
| Source | `2225e31cf6c71c497fc65ce70e922ad631501335`. Relative to `8a795b22`, the package changes are the two new client and comparison modules, CLI wiring and a console entry. The dependency lock and solver sources are unchanged. |
| Two identical wheels | `fa606a0c4589dcb30b5211d4a509af54f6473f60972f639e987a49698c3d3068` |
| Installed model | `55ac4b422e816c5f0c37c467cea94e899af10d7b1461428e1eeb8cb7ca5c6cf3` |
| Build receipt | `1d2e68e404b269c6a85f7379f9e8bf058591cf55c78eee8a51f0569f232b7989` |
| Terminal and closure | `fe3a95f70fb916fc9d7c8290da491634d063003373c87cdf10af5e68fd682fbb` and `4027786f1bb6979eb7e018dd11ee3a2bf9f83fc8d3c28982dd526a3255408b5e` |

All 801 RECORD entries and 796 installed package files passed. Both installed CLI help checks passed. The [four known VSM distribution gaps](build/README.md) remain. The effective loader, actual previews, installed cancellation and reader runtime still need their own checks. Neither installation nor a successful export proves aerodynamic or timing equivalence.

## FW1B-TRY-1218-K7 · Installed preflight and Plane UI package · 2026-12-18 14:14 UTC

I accepted the [installed preflight](b06-trial/operator/native_admission.md) on the scope reviewed by [B](https://github.com/M0ooBot/Optimizer/commit/dc67b3bd89cfb410997e27a3ce00f3d83ec69e19). The loader matched the historical effective dependency map for 10 AVL and 122 Flow5 entries. The three real previews and separate control preview all returned zero with independent closure and no numerical work. The parent v1 and v2 plans share the physical roster and mission. Their 38 method-label changes require comparison on actual work.

The disposable installed cancellation test reached the real service’s pre-execution handoff. The first verifier returned 1 because it rejected the in-process geometry dispatch. I retain that failure. Two checks on the original records established that the only dispatch was geometry. Native starts, retries and solver points were zero. The bound service accepted request 2 cancellation, returned no result and exited zero. The client and attached unit returned 1 as expected. The run directory remained empty and independent closure passed. I accept cancellation before native execution. Cancellation during active native work remains untested in this deployment. The control does not establish a complete solve.

The first [Plane UI setup](b06-trial/operator/ui_readback.md) returned 1 before creating its target. It could not find the Greenlet header under its wheel path. Closure SHA-256 `da2b12bf1f64763290aea6b656d3fa7274f0a2e273998bc57126aae6c817063d`. The 4,755-byte installed header and three cache copies matched the original RECORD. I accepted the narrower source correction at `6ac9bc08`. A separate setup returned zero in 8.427 s with 2.3 GiB peak, zero swap and verified closure. It bound the same new model and wheel, Plane UI `ab64350cd9e9277579e2417f2d2068f5659f8c9e` and the corrected driver. Runtime SHA-256 `1454a397234c5825e17661be3ebbb30a5c8c35d859ee85dd8ff2e5ca95f9dd9f`, setup `89dc1101f227e60422df57e5ff64980b9d36f21e7f6259094910ca811576bdca`, closure `37592a95b734a3be2bfb324868bdfc5b9cd391de0089eb0bdedf5cd3f4d61a8f`. No browser readback yet.

The two reservations began at 14:06:50 and 14:09:43 UTC. I verified closure and released the original holders at 14:08:39 and 14:14:02 UTC respectively. No shared reservation remains. The next step is a separately admitted public parent reference on the pinned installation.

## FW1B-TRY-1218-K7 · Initial direct admission · 2026-12-18 14:21 UTC

A confirmed a changed WSL boot between preparatory blocks and obtained a fresh reservation at 14:18:41 UTC. The effective loader and all three installed previews were repeated serially under that holder before any numerical submission. The normalized loader record and every complete request and preview response matched the [published originals](b06-trial/preflight/README.md) byte for byte. The four attached waits returned zero and closure checks passed. The new local approval SHA-256 is `fa797c27aee59c43db71ecf0d65e5764e08b47218a9a91846d74471ea054d91c`. The original sealed source and fresh proof roots are distinct.

I select the [single-arm launcher](b06-trial/operator/dispatch.sh) with LF SHA-256 `60578a6255604afc27618a711e20db6fb7a4d69de6e56ae6bb9aec4707ad48a1` for the parent reference. Require the pinned v1 preview, writable real run directory, original boot and live holder, source and deployment checks immediately before dispatch. Maintain the reviewed 8,960 MiB claim, 12,288 MiB total, zero swap, CPUs 0–7, five workers, single-threaded math, 5,100 s work and 5,400 s receipt bounds. Record the timed client receipt separately from [postchecks](b06-trial/operator/postcheck.md). A fresh decision is required for each further arm. This is an admission record only.

## FW1B-TRY-1218-K7 · Parent v1 failed delivery · 2026-12-18 14:34 UTC

**Hold this attempt.** Under `38def322`, [the refreshed admission](b06-trial/preflight/approval-rebind.json) and source `2225e31c`, parent `fw_routine-a8306bce14124362a4e104ef5e67ce2d` reached 159 of 159 accounted cases, 141 dispatches, 236 native starts and reaps and zero retries. Complete CG arrived at 663.953435222 s. The client received the commit notice at 724.964753205 s but failed to read the ordinary reply. Its failure receipt at 725.429519608 s cannot serve as a timing control. Both original targets were missed. The server returned zero. The client and attached unit returned 1. Independent scope closure passed.

The client recorded a line-size ValueError while reading the MCP response. Preserve the original 12,297,903-byte saved index, SHA-256 `5dbed218653b8791fb7997292e2c2285f7cbedb8f6a5e285b2fc4ce6403c0088`. The event stream digest is `c22232a0a9b6e62784a244d5fe92dd7dc786e81a80c5be7bf895d7c6d764ae8d`, failure receipt `d4b59d28d1fc97f074a5f4cf83e7ec19bd5c6af618217802f9283f8af11e030f`, original summary `f6c8a426dff831046644f080d016d092521788146c207a7e8bd25ec4f82a776c` and closure `804d75cb08252d2ced1cf2baf54cd5eac766a1528c40eda910be1143e487baf6`.

I propose a bounded client transport correction, large-reply regression tests, a rebuilt wheel and reader and a fresh matched setup for all three arms under B’s re-review. Keep the complete diagnostics and request unchanged. Preserve this failed attempt separately. Do not recover a timing from the index or use it as the delivered v1 arm.

## FW1B-TRY-1218-K7 · Correction decision and evidence · 2026-12-18 14:41 UTC

The original parent’s index matched the recorded digest and run identity independently. The original commit event supplied a path and identity but no checksum. Its separate inventory check held before fsync because the service inherited a permissive umask. The run directories were 0775 and files 0664 under a private 0700 runs directory. Keep those bytes and modes unchanged. Original inventory unit wait 1, closure `fd5ddc59ec965f192c33384a397ecd08eeb89403a1b846eebc0e6caf219a1bea`. I verified cleanup and the original holder returned zero with released at 14:36:06 UTC.

I accept [B’s correction decision](https://github.com/M0ooBot/Optimizer/commit/952e3c111bf1d4eeee054455678188dc74cd7b22). The only packaged change from `2225e31c` to [5802e957](https://github.com/M0ooBot/Optimizer/commit/5802e9571bf9dc53b42ba4374b77bada65f98843) is client framing. The transient service now explicitly sets 0077 under [acee01d6](https://github.com/M0ooBot/Optimizer/commit/acee01d6dfa8470dd4943edf96e64b6707c4af38). No solver, mission, work or publication policy changed. The previous wheel is retained solely for reproduction of the failed delivery.

Under the 14:37:03 UTC reservation, the installed FastMCP reconstruction of the original index produced a 16,392,119-byte line including LF and both content representations. The old 8 MiB reader failed over a real pipe and the new bounded reader retained both representations. The 134,217,728-byte inclusive boundary passed. One extra byte after commit progress failed explicitly. New child directories and files were 0700 and 0600. All child waits and the attached unit returned zero. Runtime 3.283 s, peak 562.1 MiB. Separate focused controls passed seven tests including timeout, cancellation and late commit. Local result `df14f071d74a4b65a9f5320c4eb959c28f9168f5a6b30fcfe71efe545c37e1a5`, terminal `e6f386570af8a6e3ad0eef3332109c43ec95077953573f610225f2d2ea2d71c1`, closure `a162870c78b97a0f203e2abc4023d204a7b580f2affa48163a44d78dd982b43b`.

Proceed with a fresh build, separate reader deployment, current-boot loader, three installed previews and disposable cancellation. Require the same inputs and work, original waits, retained failed delivery and separate deployment receipts. Only then may the replacement parent v1, parent v2 and edit v2 run. No automatic retry or new repeat allowance.

## FW1B-TRY-1218-K7 · Replacement admission · 2026-12-18 14:46 UTC

I admit the replacement B06 parent v1 on the fresh [corrected build](b06-trial/preflight/frame-rebind.md) and disjoint sealed example. The earlier failed client, original tree and reader environments remain intact. The two corrected builds agreed. Build receipt SHA-256 `9514d4a1e46d7a6a9e4a47f78bd9a13f952c04856d4528dbb896ec4fb4b9a4db`, closure `4520517c7a2a2b3fb4bd3ee07692277e778ef70de73ca707dc4defd4e9333720`. The installed reader matched the same model, wheel and UI pins. Reader setup `74923d24069023b91f8a5730f91489bf652ec36d222582891edff73a0b414bd7`, runtime `64c0c743c04395e904bb60e4e20b051befad201a121bad48e935417faa6522a6`, closure `28a47a9090ba4a2b2685731e4bf6902e38a54f264af435b2d2f46e510aef0590`. Both waits were zero.

All six preflight phases used 0077, original waits and independent closure. The 10 AVL and 122 Flow5 bindings matched. The model-bound loader receipt is `5ad1f6b20986e9e9cd84a0c770a0b247a233bba168c4d33e3b5a9a99b5db88f3`. All three preview requests and complete responses matched the first setup byte for byte. The fresh disposable cancellation check stopped request 2 before any worker dispatch, with geometry accounting only, no native starts or publications, server wait 0, attached wait 1, verification 0 and closure `8a725796b2198d3e8d61970aeea8a2a019b2125fc964cf036ed4bb30508a5f0e`.

Use the current-boot approval `65c758d66c0f3f3f5e9a0a185eafe164c37a7eb7f2f632bf39cd62cad73786a2`, input inventory `e0a5cc2540c22a9435ab9b803f9f467879fd454fa45f4c10742861cca1c403b4`, and [dispatch](b06-trial/operator/dispatch.sh) LF SHA-256 `0278c3bd0e3dccaca1c2ee3983f372c1949e27d5cf578da703f623079c2e1e53`. The original holder, available capacity including prior retained evidence, pressure and no competing workload were checked. Recheck before each launch. Keep the same workload, diagnostics, placement and limits as the initial admission. Hold timing credit until the real client and postchecks finish.

## FW1B-TRY-1218-K7 · Replacement reference stopped · 2026-12-18 14:54 UTC

**Hold.** The replacement parent v1 under [the corrected deployment](b06-trial/preflight/approval-corrected.json) reached 115 of 159 cases before the guard first observed a scope member with a zombie leader and no previously bound pidfd at about 382 s. The original identity cannot be established from the failure message. Keep that observation unresolved. The guard requested cooperative cancellation, the client cancelled request 2 and the service exited zero. The original attached wait was 1. There was no commit and the new runs directory was empty. The failed receipt at 395.568052874 s has no delivery credit. Preserve 136 reported starts and 131 reported finishes. External closure does not supply five missing receipts. The observer verified cleanup. I confirmed no remaining unit, released the original holder at 14:54:29 UTC and retained both attempts.

| Original evidence | SHA-256 |
| --- | --- |
| Client receipt | `75a03d11547df06b5e94e0732af0672478f3446c2b51fe25451a6469c512d6fe` |
| Attached summary | `6590ca95724d2d024752ad9734aa839e4c80521cd89417f24a0c1a286aa1587b` |
| Guard terminal | `84dffe49481a9d8914033eb82ab0729146318acef1db0c333e9b79bf91560f36` |
| Independent closure | `520cce6906a2ce301d52186950ac53ad413d8b9f92d253709a9bc30ddfeed031` |

No v2 mission, retry or parity conclusion. A will review only the affected observer mechanism, preserve original waits and scope closure and request independent review before any replacement decision.

## FW1B-TRY-1218-K7 · Correction to the exit diagnosis · 2026-12-18 14:56 UTC

The preceding entry inferred a first sighting from the error message. I withdraw that inference. Two independent reads of the [original sealed records](b06-trial/preflight/corrected-v1-held.md) found the same AVL generation in **12 consecutive earlier samples**. Both process censuses show it in guard rows 384–395 under the same parent. Request 2, client row 491, joins its exact PID and start ticks to a native start. The terminal lists that generation in both the observed and retired sets. The hold appears at row 396. The old guard removed the original ready pidfd before testing the same generation’s zombie state.

The cancellation and missing client finishes still stand. Restrict the proposed fix to a previously admitted, same-generation member with its own ready whole-process pidfd and verified scope and lineage. Preserve rejection of truly unknown members, unready groups, mismatched identities and live siblings. No historical run is promoted by this diagnosis.

## FW1B-TRY-1218-K7 · Known exit controls and matched sequence · 2026-12-18 15:06 UTC

I accept the [live and adverse controls](b06-trial/operator/guard-exit-review.md) at `cc07c22f` under [B’s narrow decision](https://github.com/M0ooBot/Optimizer/commit/879f2ec3fc6b44322861d3ed026676afb3aec762). The actual guard `41c1511b` SHA-256 `2c785344759a3a9e98954af4d8faa85034d8191ac6fa7b53e62a2ff62b4e23e7` accepted the originally bound exit and rejected the live-sibling case. Both had original child wait zero and verified closure. Keep the separate rejection and earlier held missions. The reviewed launcher is unchanged at `0278c3bd0e3dccaca1c2ee3983f372c1949e27d5cf578da703f623079c2e1e53`.

I obtained a fresh reservation at 15:03:44 UTC. The current-boot loader and three previews returned zero, with independent closure and mask 0077. The loader, requests and full response bytes matched the corrected setup exactly. The fresh approval digest is `a1711d86030b9a012c80615c32b3f42ca82a935b5d56c9961e7fd84ba5dbef6d`. The wheel `8ae9a1c6`, UI runtime `64c0c743`, sealed example and workload remain fixed. The disk checks count both retained attempts. Preflight found 633 GB free in ext4 and 913 GB on the backing volume, 23.7 GB guest memory available and no observed competing solver or memory pressure.

I authorize the parent v1 reference first. Keep the original limits and verify live capacity, holder, identity, storage and deployment at each admission. Require successful delivery and independent closure before moving to parent v2 and then edit v2. Record the original waits, saved tree verification and all timing differences separately. No automatic retry or new repeat allowance.

## FW1B-TRY-1218-K7 · Delivered parent reference · 2026-12-18 15:22 UTC

I accept the B06 2.5° stock-direct-v1 delivery `fw_routine-b6e976220c714c869c9f0fc9f7501288` on [the matched deployment](b06-trial/preflight/approval-observed-exit.json). All 159 cases were accounted, with 236 unique starts and matching finishes. The provisional CG at 31.802394284 s was retracted at 657.497793317 s. Complete CG arrived at 657.498395632 s from 17 grid and 24 cruise sources. Commit notice 718.556766047 s, ordinary reply 718.744930545 s, final client receipt 719.222710264 s. Both speed targets were missed. No paired performance conclusion yet.

The original waits were zero and closure passed. The saved index SHA-256 is `563e1833873287ba01b04310950b16a4d20c583465690ed547f551309a219725`, original summary `90cdfc621ebe6d46ef726fc79232c09194051433306ca05a804c19b7e2d702ec`, receipt `d146bfcb00706c6a9852b9be8638ff46ebea81fd9d0c784be614ff4b61210f5b` and delivery `d3580f41fc78dacd33d8f199e4bcc5a3db12be74fee93bc5c552e87f3f7d60d4`. Separate capture verified 2,279 files and 527,057,791 bytes in 3.177 s with 0.825 s spent flushing. Installed read took 1.791 s with all cases and 13 warnings. Both checks closed independently. W2 and W3 failed. The reader retains the separate unresolved requirements, including W9.

I admit the same parent on stock-direct-v2 subject to the original live checks and identical client, resources, storage and work policy. Preserve this v1 result.

## FW1B-TRY-1218-K7 · Parent v2 and timing disposition · 2026-12-18 15:38 UTC

I accept the 2.5° stock-direct-v2 delivery `fw_routine-20da0add3f314b86850fdcdc79140686`. Saved index `c4bfe27a13d32cd04c2b048c609b8287e44393e77e1a6c2119bf70e2a0634ae4`, original summary `714a61023b5a9862ac1231a3a68ade56c66780efdbb4c888c43e681961969125`. Both attached waits returned zero. Mission closure `8c1d06c68bd4c5c2ceff9d993dab3943659b3c73bc8a57757c38f9182addabf4`, separate capture and flush closure `2d606b0a61589d0e8fb99d63bc15d92995a0906ffd67127f981f3a21beecdec0`, installed read closure `12b28df6a356a76739bd06c3c2fb2d2e96c0ed6e8d902dd8475420b51d1c1dde`.

The [v1 reference](b06-trial/preflight/b06-v1-postcheck.md) and v2 have identical role-level support labels, 159 accounted, 141 dispatched, 236 native starts and finishes and zero retries, reuses or estimates. The request differs only by configuration. The server command changes by the explicit opt-in. The v2 complete CG at 671.832388044 s was 14.333992412 s later. Commit notice at 732.926227981 s, ordinary reply 733.112247327 s and final delivery 733.582616585 s. Both targets were missed. The first matched pair shows **+14.359906321 s**. The difference accrued before commit. No setup discrepancy was found in the client or server logs. I invoke the [registered reverse-order control](b06-trial/SCOPE.md) once after the edit, subject to matched conditions and fresh live checks. No parity claim.

I admit the separate 3.5° edit on stock-direct-v2 with unchanged controls. Preserve both accepted parents. Edit parity stays unresolved.

## FW1B-TRY-1218-K7 · Edit delivery and control admission · 2026-12-18 15:53 UTC

I accept the separate 3.5° v2 delivery `fw_routine-59b8a7d333dd4d1a96ae6467e84097c9`, index SHA-256 `77f5af01c67027ebe3a5b194f226c954328cb9717988cbe7e55adaf8eebcf643`, summary `5ec6dc2196ae6296fa9b831dadf3b1fa31e9951d885e2b06f638dd56b8af3f03`. Both original waits were zero. Independent closure passed for the mission, full inventory with flush and installed saved reader. Complete CG 666.148449292 s, commit 728.038632513 s, ordinary reply 728.233306277 s, client receipt 728.716316315 s. Both targets were missed. The edit has 159 cases, 141 dispatches and 229 matching starts and finishes. Seven fewer attempts across five roles make comparison to the parent inappropriate for timing. There is no matched edit v1 control.

I admit the [registered control](b06-trial/SCOPE.md) for the [first parent pair](b06-trial/preflight/b06-parent-postcheck.md) once in reverse order, v2 then v1. No request, server, workload-count, setup or resource discrepancy explains the original +14.359906321 s. The difference was already +14.333992412 s at complete CG and post-commit time differed by less than 0.01 s. Use fresh run IDs under the existing holder and exact installed bindings. Preserve original results, confirm available headroom with all retained evidence and check each closure before further work. Report changes separately. No additional repeats.

## FW1B-TRY-1218-K7 · Reverse pair, comparison and closure · 2026-12-18 16:43 UTC

I withhold the stock-direct-v2 performance recommendation on the 2.5° parent. Under the registered scope, both orders took longer on v2. [Saved comparison and clocks](b06-trial/preflight/b06-washout-comparison.md) at `5ab7e067` give durable receipt differences of +14.359906321 s and +4.064065981 s. Most of the gap was present by complete CG. Neither publication attribution nor a stable cause is established. C recorded the same disposition at `912ed82b` in M9 recovery. Both targets were missed in every complete evaluation. The one reverse pair is consumed. No edit timing control was added, so that comparison remains unresolved. Both failed attempts retain their original holds.

I withdraw the 3.5° preference. B's engineering review at `f285d784` agrees that the lower outer loading does not offset the pitch, power and signed travel costs. Both incompatible warm high-pitch LEVEL transitions and the lost conditional W3 failure at design-high initial LEVEL are excluded from any claimed benefits. W4 has tied limits. I accepted the listed [powered child](b06-trial/preflight/b06-parent-v2-targeted-recheck.md) at `91be7259` as a check of the largest supported powered trim. OFF stayed inherited. [Signed values and child evidence](b06-trial/preflight/b06-signed-forces.md) at `7e28de1d` and [Y moment versus residual](b06-trial/preflight/b06-pitch-moment-duplicate.json) at `340db145` distinguish the physical lateral force and pitch moment.

Both original v2 runs reopened in the browser. The separately guarded [local helper smoke](b06-trial/preflight/handoff-smoke.md) at `ba964ad4` reproduced the plan and comparison without a solve. For the edit browser and local helper I used a 4,096 MiB claim and required 5,120 MiB Windows headroom after a separate conservative host check stopped each before launch. Guest guard limits, CPU affinity, memory cap, zero swap and private mask remained in force. All six final inventories matched their original captures. The two browser receipts joined to the full before and after maps. Original attached and copy waits were zero and independent closures passed.

I verified the original live holder and absence of active trial units, workers and monitors at 16:42:47 UTC. The original holder reported release and exited zero. Both marker and holder were absent at 16:42:54 UTC. No further native work is scheduled. The remaining handoff uses only compact public records.

## FW1B-TRY-1218-K7 · Designer handoff · 2026-12-18 16:51 UTC

I accept the [B06 designer walkthrough](b06-trial/README.md) at `c266304e` for experimental use under the [bounded scope](b06-trial/SCOPE.md). The service guide links to the tested corrected wheel, editable inputs, fresh light exports, installed preview and screen, saved comparison and legacy rollback. Sol verified all 57 local handoff links in the initial walkthrough, the published wheel and example hashes, all 16 [browser assets](b06-trial/browser/README.md) against the manifest and all six sample downloads against the actual transaction hashes and byte counts. The final wording distinguishes a solver-free preview from an evaluation and documents the direct MCP opt-in.

[Browser receipts](b06-trial/browser/evidence.json) and [final inventories](b06-trial/preflight/b06-final-inventories.md) are at `db5dc6c2`. Browser start through confirmed selection took 1.364 s and 1.222 s after preparation. The 21 individual export clocks on each wing summed to 0.645 s and 0.602 s. The six saved trees retained 13,577 files and 3,136,544,666 bytes. These clocks and preservation checks are separate from delivery.

B's independent records `b61c9716` and `0ac7e6d9` reconcile all 477 original case projections, the washout trade-offs and 385 available pitch moment duplicates. They confirm unchanged parent signs, child inheritance and the distinction between lateral force and pitch moment. Their review uses compact public evidence. The full saved trees and local launchers remain on this machine.

B closed engineering review at `880f42c7` after checking the [public browser samples](b06-trial/browser/README.md) in M8 `88d99afd`. The ten screenshots and six JSON samples agree with the selections. B checked the other 36 downloads by receipt. Independent integration of the pack-forward level-cruise strips gives 43.1233% → 42.5993% outer lift share while power rises from 18.0855 W to 18.4151 W. B reports 84 tests and 18 subtests passed. The [earlier child capture summary](b06-trial/preflight/b06-signed-forces.md) and final inventory agree on 2,225 files, eight directories and 514,459,295 bytes.

C closed runtime review at `c9c06ba8` after joining both selections, 42 download clocks and six inventory records at `75a38a10` in M9. The two complete parent pairs show a slowdown on v2. Edit timing stays unmatched. Neither total desktop startup nor batch export wall time is measured. No additional trial runs are authorized here.

The walkthrough is ready to try. Retain 2.5° as a reference only. Leave v2 opt-in and withhold any performance recommendation. Keep the two earlier attempts held, legacy as default, full verification authority, the uncut model and W9 including 15 mm after cutting. No wider qualification, release, blind evaluation, ranking or flight clearance follows.
