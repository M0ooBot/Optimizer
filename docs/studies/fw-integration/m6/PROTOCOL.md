# M6 review protocol

15 December 2026 · Optimizer `6d179cbd` with the three planning contracts at `72b69008`. The companion Plane UI branch starts at `533cab5`. Both worktrees use `codex/fw-solver-m6`. The default evaluator and ranking stay unchanged.

## Evidence and compatibility

Use the [six diagnostic tests](../../../FW_RESULTS_AND_DIAGNOSTICS.md#6-acceptance-tests) without retuning their tolerances. Exercise the same reads through the Python adapter, MCP and Plane UI import. Check raw values, provenance and gaps before inspecting rendered output. Require zero solver calls during review, an intact source tree, bounded pages and exact source values behind plots. For B19, preserve the distinction between the original development record and the matched replay. Use the pinned M3 cruise cases and the [M4 CFD protocol](../m4/cfd/PROTOCOL.md) for the independent equation and span checks. Include the held-out cold-low forward powered cruise case from the frozen seven in the release check. Retain the two flow5 pitch warnings independently of axial closure.

Test each engine as a source of saved records and each as a destination for future requests. Before dispatch reject stale identities, incompatible parents, invalid selections and unbound comparisons. Distinguish a deduplicated request from a repeated numerical attempt. Require evidence for the selected question and its prerequisites, an unchanged parent and no silent promotion to a broader workload. Preserve the established full evaluator's prerequisite policy. Run service, scheduling, history, aerodynamic and unrelated aircraft regressions. Keep legacy numerical exercises outside successor dispatch.

## Read cost and performance

Measure the same case and attempt sets with capture enabled and disabled. Include a large paged array, shared data and separate retries. Record time to first evidence, publication and reply, bytes, process memory, first plot and repeated reads. Compare cold requests and three alternating warm pairs with equal work. Report a synthetic storage or render measurement separately from aircraft throughput. A capture-off trial cannot establish routine completion.

For routine performance, apply [§2 of the implementation specification](../../../FW_SOLVER_IMPLEMENTATION.md#2-measurement-and-advancement-rules). Share [M5 follow-up](https://github.com/M0ooBot/Optimizer/tree/codex/fw-solver-m5-follow-up/docs/studies/fw-integration/m5-follow-up) trials only when the source path, numerical work, capture, publication and measured client delivery correspond. Record gaps for unmatched conditions. The stock reference uses the promoted five-worker queue, immediate verified matches, request-scoped exact power sharing, opt-in powered prediction and selective roll. Retain phase-order and direct controls. Account for all 147 rows, 16 declared gaps, four dispatched gaps, both signs of roll, all nine CG stations, 24 cruise rows, nine VSM states and both eligible flow5 selections.

Check 10 s for geometry, 60 s for aerodynamic evidence, 90 s for complete CG and cruise stability, 150 s for low-speed evidence and 300 s for final reply. Record two-endpoint provisional CG separately. Preserve every miss. Never stop a valid request for missing a target. Compare supported coverage and governing outcomes before interpreting a time change. Include difficult cases, early stops, deadlines, resource pressure, failure and recovery separately from nominal timings. Apply the 5%, 10% and 20% review bands to paired warm medians only.

M5 has machine priority. Its coordinator reserved logical CPUs 0–7 for full timings and 16 for isolated work. Keep M6 development lightweight on other CPUs, with a separate temporary directory. Defer competing benchmarks until the machine is available. List host overlap and any resulting limits on interpretation.

## Review and release

Freeze reviewer inputs and scoring before revealing evidence. The [review procedure](../../../FW_ENGINEERING_REVIEW.md) is the only guidance supplied to blind reviewers. Record the actual tool reads and each independent assessment. Require a reconstructible trial and a separate evaluation of its exact dimensions before crediting a follow-up.

Keep all ten IDs in the [shared register](cfd/LEDGER.md). A pending computation leaves the question open. Preserve uncut aerodynamic and mass models. Record installation interference, proposed relief and the open W9 clearance check. Do not change the default engine without a separate explicit decision after review.
