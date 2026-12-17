# M9 performance decisions

This is session C for the [parallel plan](../../../FW_SOLVER_PARALLEL_PLAN.md). The [trial rules](../../../FW_SOLVER_SPEED_TRIALS.md) and the [handoff log](STATUS.md) govern advancement. All results here concern public development work. Keep legacy as default and keep the installed AVL intact.

## Decisions for M7

**[TIMED · Reject reduced equivalence and keep legacy as default.](TIMED.md)** All 18 candidate requests completed. Both stock configurations missed the complete CG and delivery targets on both public wings. The reduced configuration changed the governing cases on B06. Direct remains an independent experimental control. No service speedup, six-worker eligibility or release claim follows from these results.

[M7 withheld FREEZE](https://github.com/M0ooBot/Optimizer/commit/1b60bd1b567fd01f505cf1e759d31b3fc1cfb264) after reviewing the [original handoff](https://github.com/M0ooBot/Optimizer/blob/dc38efdb47d0c5111f2cfe3413f48d65d5ecbaee/docs/studies/fw-integration/m9/TIMED.md). [M8 authenticated all 18 saved indexes](https://github.com/M0ooBot/Optimizer/blob/8689a2080f733a5a010cee7178b697b0c275d505/docs/studies/fw-integration/m8/timed/disposition.md) and confirmed the disposition. These repeated runs cover two public designs only. The blind population remains sealed.

| Change or question | Evidence to date | Disposition |
|---|---|---|
| Stock reproducibility | [Two clean builds](rebuild/README.md) reproduced the installed binary and the stock link inputs. The original GCC startup objects mattered. | Keep the exact stock digest. No installation changes. |
| Velocity summation | [Native checks](equivalence/README.md) covered six kernel sizes, four new public deck invocations and 24 historical B19 invocations. The original nine warm comparisons gave a median 52.62% reduction. | Bind only the tested private digest beginning `8ed4e544`. Keep the second build and historical binary distinct. Require a matched-work integrated comparison and review before adoption. |
| Why the historical 55.87% gain was plausible | [Matched trace analysis](feasibility/README.md) shows that every matched native-work case got faster across four pairs. The warm median of paired changes was 54.14%. The ratio of the two warm medians gives 55.87% savings. | The scale is consistent with lower per-point costs. Neither measure predicts M7 delivery. |
| Five versus six | With fixed public B19 private pool costs, median five-worker floors are 97.44 s for complete CG and 317.38 s for all work. Six-worker arithmetic gives 81.20 and 264.48 s. Six large reservations leave 1,536 MiB before additional costs and 1,152 MiB after the M7 coordinator reserve. | Keep five as the control. Six needs actual-mesh admission, explicit M7 support and a separate trial. |
| Extra overrides on M5's promoted queue | [32 fixed-cost replay scenarios](schedule/README.md) preserved work. Joint priority saved 0.68% on the five-worker warm median pool clock and delayed complete CG by 0.32%. Fast-only priority delayed CG by 10.36%. Cruise-only left the dispatch order unchanged. | Reject all three additional overrides at both slot counts. The six-slot reference replay still took 124.54 s for CG. |
| Historical CG promotion on M7's static queue | [DIRECT replay](direct/README.md) reproduced all 133 original dispatches in order. Promoting CG changed modeled complete CG from 1,705.12 to 658.56 s and last settlement from 1,830.12 to 1,813.16 s. | Nominate the single priority change for an isolated live comparison. The simulated 61.38% CG reduction leaves a 568.56 s miss. No change in defaults. |
| Earlier client controls | [Client audit](client/README.md) reconciled three installed previews, both complete direct runs and the 252-event B06 cutoff. The 89.064 s partial receipt had 129 unfinished entries. | Separate from candidate timings. The [publication controls](publication/README.md) failed strict parity. No saving credited. |
| Candidate D and R | [B19](timing/b19/README.md) and [B06](timing/b06/README.md) each completed eight requests. Both missed 90 s for complete CG and 300 s for final receipt. The [CPU control](TIMED.md#separate-two-worker-b19-control) reproduced B19 sign failures. | No qualified warm pairs. R lost [six direct roll failures and a conditional launch failure](timing/b06/LAUNCH_ROLL.md). Keep D unqualified and reject R substitution. |

Historical B19 delivery still missed complete CG by 61.42 s and committed delivery by 28.14 s. No aircraft disposition changes. Keep the original uncut mass and aerodynamic models and W9 open for CAD inspection, including the required 15 mm clearance after cutting.

The public [M8 SPLIT](https://github.com/M0ooBot/Optimizer/blob/3d6d3fd7a2c591cc150ab3ce5be03ec82ba200fa/docs/studies/fw-integration/m8/SPLIT.md) allowed the scheduling experiment. The [guarded client](transport/README.md) and [resource observer](resources/README.md) ran a single cold [corrected-wheel pilot](pilot/README.md). Its 1,779.406 s receipt and the ordinary API control's 1,770.800 s receipt remain separate observations. The [original byte comparison](study/ordinary-comparison.json) flagged changes in case source IDs and diagnostic files. The [field audit](study/RECEIPT_FORENSICS.md) traced them to equivalent native work and clock fields. It found no unexplained numerical change in the checked evidence.

The [six installed CANDIDATE previews](candidate/README.md#installed-preflight-on-the-public-stages) use M7's later nominated wheel. The [campaign procedure](transport/CANDIDATE.md) and [client timing and signed-value checks](timing/README.md) cover stock direct and the combined stock reductions, with a separate two-worker control. No accelerated binary or changed scheduler is included in this nomination. M7 owns real dispatch, admission and server-side configuration.

M7 imported the [scheduling option](https://github.com/M0ooBot/Optimizer/commit/4513094040ea45a9b599a9c9bec1fb7d4f1aaff3) at [`de3bd999`](https://github.com/M0ooBot/Optimizer/commit/de3bd999c077e7c7dbba3ab9d10bd3a967fa283a) for isolated testing. The new operator flag `--routine-scheduler promoted-cg-v1` applies to stock direct only. Keep `static-v1` for the [registered B19 pilot](pilot/README.md) on the earlier corrected wheel. The [publication study](publication/README.md) separately compares full publication with an incomplete study sink after the same worker capture and cleanup. The sink has no committed receipt and cannot furnish a delivery time.

The [B19 study driver](study/README.md) uses the corrected M7 numerical workload for both the ordinary API control and separate publication studies. The historical cold M5 control used 273 AVL starts and 91 electrical solves, versus 275 and 109 in M7. Its elapsed time cannot isolate the cost of integration. Keep the [MCP pilot audit](pilot/AUDIT.md) and private study receipts separate, and record the [public storage location and scratch separation](pilot/README.md#storage-check-before-the-nominal-pilot) for each comparison.

## Installed stock observations

Each row is a single complete functional run captured by M7, in seconds from client submission. The two wings have different workloads, diagnostics and wheel revisions. The complete CG clock includes the grid and applicable cruise evidence. The final receipt includes the structured response after the commit notification.

| Public wing | Provisional CG | Complete CG | Miss over 90 s | Final response | Miss over 300 s |
|---|---:|---:|---:|---:|---:|
| [B19](client/public-m7-direct-replay.json) | 43.82 | 1,706.67 | 1,616.67 | 1,843.87 | 1,543.87 |
| [B06](client/public-m7-b06-direct-replay.json) | 33.67 | 688.69 | 598.69 | 754.96 | 454.96 |

The B19 cruise parent that determined complete CG was ready for 1,551.71 s before dispatch. Its final dependent settled less than a millisecond before the client received complete CG. The fast-flight chain governed final delivery. The [M9 corrected-wheel preview](pilot/README.md) retained all 151 logical entries on a single available CPU. Its constrained resource fingerprint cannot authorize a nominal five-worker pilot.

## Recheck this study without a solver

From the repository root, run `python -B docs/studies/fw-integration/m9/inventory.py --verify` against the [published inventory](inventory.json). It binds the study files including the tool itself. It excludes the rolling status log, its own inventory output and caches. Check the Git commit separately. Text hashes use LF line endings and archive hashes use stored bytes.

See the [native replay steps](equivalence/README.md#commands) to check raw outputs, process records and both arms of three repeated pairs. Four synthetic public-deck invocations, 24 original B19 invocations and six supplemental B19 invocations are in the full archive. The smaller preflight archive repeats the same four public invocations. Three original pairs overlapped other-core activity. All six repeat invocations matched the archive, with no new overlap flagged. Substituting the clean warm trim pair leaves the warm median reduction at 52.62%. Both initial roll repeats ran after conditioning and remain separate.

From the repository root use `python -B -m unittest discover -s docs/studies/fw-integration/m9/client`, replacing `client` with `feasibility`, `equivalence`, `schedule`, `transport`, `resources`, `direct`, `pilot`, `publication`, `study`, `candidate`, `timing` and `timing/b06` for the other suites. Use `python -B docs/studies/fw-integration/m9/inventory.py --self-test` for the inventory checks. The [installed preview and cutoff checks](client/README.md#replay-the-installed-m7-captures) and [DIRECT audit](direct/README.md#reproduce-without-a-service) require the cited public M7 objects in local Git history. Keep the M5 and M6 archives present for historical replays. None of these checks launches a solver.

## Reproduction protocol • 16 December 2026

Start from planning commit `af00dada76fa7b86069274c3127081b4c7b7c4c1` with parent `6608412a2b4af704bde5066227737d0f7b31fdac`. Before SPLIT, allow only historical reproduction, public numerical checks of the unchanged historical build, offline analysis and trial design. No performance tuning. A fresh build directory on the original WSL host provides isolation. This is a second automated operator on a shared installation. It cannot establish portability to another compiler or machine.

1. Rebuild the stock and velocity-only AVL 3.52 executables in private directories. Record hashes, tools, flags, input order, CPU and dependencies. Bind every measurement to the actual binaries. Investigate any difference from the archived objects and executables. Never substitute a normalized digest for an executable identity.
2. Check the unmodified scalar summation and the archived 64-target tiling at counts bracketing 64 and larger partial tiles. Require source order, complete coverage and exact results. Check a separate public multi-control geometry with offsets, rates and opposite commands for byte agreement. Preserve the native evidence. These are correctness checks only.
3. Apply the [frozen native screen](../m5-follow-up/native/protocol.md) to B19 trim-repeat and both signed commands. Use WSL CPU 16 with one thread per math library. Rotate the starting arm across states and alternate each pair according to the [pre-run amendment](#isolated-order-amendment-before-the-first-timed-sample). Require the initial pair to pass before repeats. Each point starts a new process. No retries. Keep attempts, outputs, diagnostic comparisons, raw elapsed time, RSS and host conditions. A mismatch blocks advancement until classified.
4. Require the archived outputs byte for byte, matching warnings and stderr, one factorization and successful completion per sample. Require at least 10% median paired elapsed reduction over nine warm pairs, at least 5% per state, strictly better than a 5% regression on every pair including initial pairs and private peak RSS at most 105% of paired stock for every pair. Preserve any contaminated result and repeat both arms in a clean window. Keep conclusions limited to native reproduction.
5. Reconstruct archived workload and dependency lower bounds before varying any policy. Distinguish arithmetic feasibility from resource admission, and both from measured performance. Count reused numerical work once. Explain the historical 55.87% change before considering promotion.

## Service trials and handoff requests

M7 owns the public contract and defaults. Please publish the exact DIRECT commit, example request, client event and result schemas, binary selection and fingerprinting, worker and scheduling extension points, resource admission and trace counters. M8 owns SPLIT and the second public wing. Only the public handoffs are inputs here.

After the required handoffs, freeze workload identities and limits before running. Compare study versus service and normal publication versus a measurement-only sink, retaining separate stock direct evidence. Test worker count alone if the actual mesh, coordinator, processes, retained state and concurrent diagnostics fit 12,288 MiB on eight logical CPUs. Test priority separately with predeclared wait, launch and grid bounds. Assess the combined result only on the exact M7 CANDIDATE. No release claim follows from an isolated trial, an archived trace, a partial workload or a sum of independent gains.

For service claims use B19 and a second eligible public wing, rotating the starting arm, plus a separate constrained run. Use one fresh-server cold request per arm and three alternating warm pairs with reset numerical state, like-for-like diagnostics, one math thread and all attempts recorded. Time submission through committed client receipt, including cleanup. Report geometry (10 s), first aerodynamic observation (60 s), launch, low speed (150 s), provisional CG, complete grid and cruise stability (90 s) and final delivery (180–300 s) separately. Preserve absolute misses, ranges and paired changes. Maintain the [advancement bands](../../../FW_SOLVER_IMPLEMENTATION.md#2-measurement-and-advancement-rules), numerical gates and separate workload accounting. A stock fallback requires its own evidence.

## Pinned inputs and checks

These are Git blob IDs at the planning commit. Recheck with `git ls-tree af00dada docs/<file>` using the paths below. The timing and review rules apply to this revision.

| Path under docs | Git blob |
|---|---|
| FW_SOLVER_PARALLEL_PLAN.md | `75ca822e47be9821d679c759b2a04d3f285f1ad4` |
| FW_SOLVER_SPEED_TRIALS.md | `c8af783b6e24775e28ae225936f5487e2403560d` |
| FW_SOLVER_IMPLEMENTATION.md | `f64739148f5925809bbfd7071ee03a1bdc3a5d42` |
| FW_SOLVER_INTEGRATION.md | `c1f3212c918fbe3930d3d57cb792c0e7c1434c53` |
| FW_SOLVER_GENERALIZATION.md | `6a737c1d60d39378e0068378e807d53be93c476f` |
| FW_SOLVER_ARCHITECTURE.md | `5c8e8083721e2350b2fd0a2d9356d670788099ec` |
| FW_ROUTINE_EXECUTION.md | `ba88d527772b7eba245e7a702a5448d01f2c5e8e` |
| FW_RESULTS_AND_DIAGNOSTICS.md | `9adc6707e7098978cf4f0e85773d9924503c9a1f` |
| studies/fw-integration/m5-follow-up/native/protocol.md | `12eda2ce736e3dc0d195aff571d1c4ac5d7d0c7a` |

From the M9 checkout on Windows with Python 3.13.14, the following read-only checks passed on 16 December 2026. The M6 study directories and verification tools are unchanged. Counts are per inventory and may overlap.

| Command | Verified |
|---|---|
| `python -B -m tools.fw_m2_manifest` | 32 frozen artifacts |
| `python -B -m tools.fw_m5_manifest` | 105 files |
| `python -B -m tools.fw_m5_followup_manifest` | 56 files |
| `python -B -m tools.fw_m6_manifest` | 55 files |

M8's [public registration](https://github.com/M0ooBot/Optimizer/blob/07e5eb69cc551664409ec4ba72fa313f844268bf/docs/studies/fw-integration/m8/PROTOCOL.md) identifies B06 for development. The complete export at `0cc24c4a122885c07a5ffc4e9c1c4145e2b3c5ae` includes the geometry tree `3b928e8d57d06a04003e93242e72e6a19a5d3f82`, confirmed with `git rev-parse 0cc24c4a:designs/fw1-b/flying-wing-1/geometry/b06`. Eligibility remains subject to M7's support table and actual import. Neither an older B06 result nor a synthetic control can replace the second integrated mission.

### Isolated order amendment before the first timed sample

The M9 rotation rule applies across the three native workloads. This supersedes the common starting arm in the [first protocol](https://github.com/M0ooBot/Optimizer/blob/3a8161151bbed9c274fc73ff3a2b211c01da1cd2/docs/studies/fw-integration/m9/README.md). Run trim-repeat, positive roll, then negative roll within each round. On rounds 0 and 2 use stock first on trim and negative roll, private first on positive roll. On rounds 1 and 3 reverse every pair. Round 0 is initial. All initial pairs must pass before repeats. Alternation within each state, thresholds, archived diagnostics, independent fresh processes and single CPU 16 are unchanged. No timed screen samples preceded this clarification.

Use the clean stock binary `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a` and clean private build 1 `8ed4e54477d2a28cbcbb85b7a07ba660e1f950bdbcff127550a7df54bd7accab`. Build 2 is a reproducibility check only. The four untimed public deck invocations matched. Their original validator flagged the two absent optional companion files. The source initializes default mass and run data in that case. Preserve the messages, classify only those exact notices and retain the original failed validation. This affects the synthetic deck validator only.
