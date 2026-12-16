# M9 client timing preparation

The offline checker replays the M7 contract example, three installed public previews, the published B06 cutoff, and completed B19 and B06 DIRECT exchanges. A receipt logger is available for an instrumented client. This study ran zero service invocations and qualified zero service timing pairs. [M7 contract at `f8bf5a8`](https://github.com/M0ooBot/Optimizer/blob/f8bf5a88701dc2564e90684ebcd1bf7e626f5edd/docs/studies/fw-integration/m7/contract/CONTRACT-v1.md)

## Reproduce the public example

```powershell
python -B docs/studies/fw-integration/m9/client/measure.py --example
python -B -m unittest discover -s docs/studies/fw-integration/m9/client -p test_measure.py -v
```

The four files under `fixture/` match the LF bytes at the pinned M7 commit. The replay verifies their hashes and reconciles the declared roster, dispatch, one pending work reuse, one retry, three starts and reaps, two returned operating points, provisional CG retraction and terminal commitment. The test double supplies server elapsed times only. The replay leaves client timing and target misses unset and excludes the example from performance evidence. Tests also cover spoofed milestones, source mismatches, changed mission declarations, monotonic receipt regressions, partial and missing replies, invalid approvals and altered artifacts.

## Replay the installed M7 captures

The installed examples contain 151 logical rows on B19 and 159 each on B06 and B06M7. All three bind the public request, its speed declarations, the exact preview fingerprint preimage, bound cases and work limits. The B06 and B06M7 previews expose both excluded flow5 translations. The installed B06 cutoff additionally exercises real transport, partial readback and subprocess cleanup. [Published previews](https://github.com/M0ooBot/Optimizer/tree/a49bd9f1eb890b1a30881c4e9dd8e9421eb05a23/docs/studies/fw-integration/m7/workflow/previews) · [Published B06 cutoff](https://github.com/M0ooBot/Optimizer/tree/942c9bfbc16318fd45f870ec4e8e48169d8bacaf/docs/studies/fw-integration/m7/workflow/cutoff)

```powershell
python -B docs/studies/fw-integration/m9/client/public_m7.py --verify docs/studies/fw-integration/m9/client/public-m7-replay.json
python -B -m unittest discover -s docs/studies/fw-integration/m9/client -p 'test_*.py' -v
```

The command loads exact bytes from pinned local Git objects and uses the original receipt hashes, recorded client-relative offsets and 252 progress events. It needs the two public M7 commits in the local repository. The checker issues no MCP requests. The cutoff reached geometry at 0.588 s, aerodynamics at 16.482 s, provisional CG at 30.907 s and launch at 33.216 s. It committed a partial result at a client receipt of 89.064 s. The separate 0.932 s server startup is retained. The VSM diagnostic arrived at 12.493 s with unresolved operating support and evidence for seven of nine requested states. The diagnostic receipt stays visible in history, with qualified low-speed and complete-CG times unset. The partial receipt has no full-delivery target miss or paired timing eligibility. [Machine-readable replay](public-m7-replay.json)

The cutoff event ledger reconciles 34 AVL starts and reaps, 29 returned operating points and five cancellations. A logical case can perform several explicitly numbered operating points. Process identities bind each start and reap independently. The task-level AVL ledger's 20 completed invocations has a different scope. VSM's 15 native library calls retain their own method accounting. Both B06 flow5 comparisons were excluded.

## Replay the completed B19 DIRECT exchange

The DIRECT replay reads the original installed client archive from the pinned M7 Git commit and verifies the raw digest of every member. The one B19 screen uses the stock opt-in configuration with five workers. All 854 events reconcile to 130 direct, 16 excluded and five unresolved cases. Of 279 process starts and reaps, 275 are one-point AVL processes. The four flow5 processes returned 12 points. Each selected physical cruise or climb source has one five-point bracket and one one-point direct calculation. The VSM diagnostic's 17 in-process calls remain separate. The exact reuse, case gaps, requirement gaps, warnings and unresolved VSM evidence are retained in the replay. [Published B19 DIRECT](https://github.com/M0ooBot/Optimizer/tree/27ca95cee0d2f8f5aef95abc481d0092e4b7850f/docs/studies/fw-integration/m7/direct) · [Machine-readable replay](public-m7-direct-replay.json)

The provisional CG receipt at 43.822 s was retracted at 1,706.668 s, immediately before the complete CG receipt covering all nine grid and 24 cruise cases. The committed event arrived at 1,837.040 s and the structured response at 1,843.869 s. Their 6.829 s difference is a measured client receipt interval. Both the 90 s complete-CG target and the 300 s committed-delivery target were missed. One public DIRECT run supplies a functional observation and zero paired timing results.

The wire archive predates the corrected reader. On 130 direct case rows it contains a present `reason_code` with a null value, while the pinned v1 case rule allows an omitted field or a nonempty string. The replay identifies each affected row, preserves its explicit null reason fields, and reports the strict case reason-code failure separately from the event and work reconciliation. The corrected reader behavior is documented in the M7 handoff. This audit uses the original bytes and the archived response, with no rewritten result.

```powershell
python -B docs/studies/fw-integration/m9/client/public_m7.py --direct --verify docs/studies/fw-integration/m9/client/public-m7-direct-replay.json
```

## Replay the corrected, uninterrupted B06 exchange

The B06 DIRECT replay reads a separate installed client archive from the corrected service. Its preview request and response match the corresponding earlier cutoff preview bytes exactly. The screen request omits the cutoff and the terminal status is completed. All 782 events reconcile to 159 accounted rows, including 136 direct, 18 excluded and five unresolved. All 236 fresh AVL processes were reaped and returned one point each. VSM made 15 separate in-process calls and its partial-angle observation retains unresolved support. Both unqualified flow5 diagnostic rows remain excluded at zero launches. [Published corrected B06 screen](https://github.com/M0ooBot/Optimizer/blob/520b0b207083d9a58d11a3d367a76e414faa0ad7/docs/studies/fw-integration/m7/direct/B06.md) · [Machine-readable replay](public-m7-b06-direct-replay.json)

All 136 direct B06 rows omit the optional `reason_code` and retain their separate explicit null `reason` fields. The focused strict v1 case reason-code check passes on this original wire result. The older B06 cutoff and older B19 DIRECT artifacts keep their original null reason-code discrepancies. B06 complete CG arrived at 688.690 s, immediately after the provisional retraction. The commit event arrived at 751.670 s and the response at 754.957 s, a 3.288 s interval. Both delivery targets were missed. B06 is a separate functional observation with zero paired timing results.

```powershell
python -B docs/studies/fw-integration/m9/client/public_m7.py --direct-b06 --verify docs/studies/fw-integration/m9/client/public-m7-b06-direct-replay.json
```

## Capture from a real client

Use `ReceiptLog` at the ordinary transport boundary after fetching the solver-free preview. Open the context immediately before submitting the real request. Route progress events to `received` as soon as the client receives them, deliver callbacks in order within the request, and call `response` immediately on receiving the structured committed result. Call `transport_failed` with the reason if transport ends without that result. Archive the actual request, preview, capture and structured result independently. Use a common `clock_id` only for attempts that share the same trusted monotonic clock domain, such as the same host boot and serialized client runner. Each capture is created exclusively and retains received events if the request ends early.

```python
with ReceiptLog(path, request, preview, kind="normal", delivery="ordinary", clock_id=clock_id) as log:
    # In the instrumented client, submit with log.received as the progress callback.
    # Call log.response(actual_result) on transport receipt, or log.transport_failed(reason).
    ...
```

The logger records nanoseconds from `monotonic_ns()`. Offline timing subtracts the client submission timestamp from each client receipt. The final assessment clock includes the later of the matching committed event and the normal structured reply. Server elapsed times remain diagnostic. Geometry, aerodynamic, launch, low-speed and CG observations use their own receipt times and bound sources already accounted for when each observation arrived. The provisional CG receipt remains visible after the retraction, and complete CG requires settled grid and cruise rows. Only currently supported, unretracted applicable observations contribute to the other reported milestones. Publication, solver-time and queue subcomponents may overlap. The logger's synchronous append and flush are part of the captured path, so client instrumentation overhead remains a future measurement.

## Audit a campaign

Run `measure.py --campaign <manifest.json>` to inspect all attempts and recorded exclusions. Optional `--approval <reviewed-approval.json> --approval-sha256 <trusted-digest>` can qualify comparisons after review. Use an independently obtained digest from the approved M7 handoff. File presence, a self-authored approval or the local timestamps alone cannot establish service eligibility. No reviewed DIRECT capture is bundled here.

The campaign manifest uses `fw-m9-client-campaign-v1`. It binds both arms by exact `configuration_fingerprint` and lists each workload with `design_folder`, `revision`, `starting_arm`, and `rounds` beginning with `cold`, followed by named warm pairs. `attempts` is the complete submission-ordered list. Each entry names its `id`, `workload`, `round`, `arm`, `started_utc_ns` and `artifacts` for `request`, `preview`, `capture`, and `result` when one arrived. Artifacts are relative paths with SHA-256 digests of the exact archived bytes. `exclusion_reason` preserves a documented contaminated or otherwise ineligible attempt. A workload may declare a reduced `required_milestones` set for applicable performance claims. Geometry, aerodynamics, complete CG and committed receipt are mandatory for this full-service analysis. A materialized partial result stays partial.

A `pair_parity` artifact per round records the independent reviewer’s `decision`, `synthetic` flag and `result_sha256` array in baseline/candidate order. Those two result digests use canonical JSON. The analyzer checks the paired physical case order, conditions, dependencies, support, gaps and work counters. Producing or accepting the parity record remains independent work. The checker does not independently verify payload-level numerical equivalence, DOE or unchanged scientific decisions. Fuller gates, saved reader accessibility, export provenance and actual build identity belong in the referenced review evidence.

For a declared launch list, the checker binds each launch preview case to its `condition.launch_id` when present, or to the published `launch.<id>.<power setting>` case-ID form where it can identify a role. Each available preview speed must agree with the declared speed for that same role. This preserves the distinction between two launch roles at one speed. The v1 contract does not require a particular launch ID field or prescribe a general case-ID grammar. An opaque preview case, absent declared role, or absent preview speed for a known declared speed is retained as unbound and excluded from timing eligibility. A contradictory role or speed fails trace validation.

Approval record schema `fw-m9-direct-timing-approval-v1` requires an `approved` decision, `handoff` of `DIRECT` or `CANDIDATE`, exact `handoff_commit`, `service_revision`, `service_package_sha256` and `manifest_sha256`. The manifest digest covers each artifact's bound bytes. The externally pinned approval must come from review of the actual release, native/ordinary workflow, public scope, host reservation and pressure, workload applicability, artifacts and independent parity evidence. The checker verifies the named digests and trace structure. It has no authority to clear host contamination, authenticate the service from untrusted captured JSON or issue a release decision.

The report retains cold and warm attempts, incomplete or failed cases and reasons, relative and absolute changes, same-round ranges, median-versus-median percentages and target misses. For each workload it checks one usable cold pair and at least three usable alternating warm pairs. It reports the existing Stage 8 band rather than an adoption decision. Full service claims additionally require the declared distinct public wings and the M9 integrated fingerprint. [M9 timing rules](../../../../FW_SOLVER_SPEED_TRIALS.md#rules-for-every-timing-claim)
