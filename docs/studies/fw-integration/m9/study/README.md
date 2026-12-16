# B19 direct API study

This driver submits one cold public B19 request to the installed, corrected M7 service in a dedicated Linux process. It uses the same `screen_design_request` entry, five-worker stock DIRECT plan, eight CPU slots, 12,288 MiB admission ceiling, VSM and Flow5 diagnostics as the nominal B19 MCP pilot. The historical M5 study used a different dependency graph, work counts and receipt boundary. The supported comparison is between the corrected M7 MCP and private JSONL delivery paths, subject to paired review of the work and published results.

| Mode | Service work and publication | Private endpoint |
| --- | --- | --- |
| `ordinary` | The installed M7 API and original saver run without the study hook. | The controller receives the structured result after progress, including the committed event. |
| `publication-full` | The study hook calls the original saver, measures that call, then records parity facts. | The controller receives the same structured result and separate publication facts. The hook's parity audit is part of this mode's elapsed request. |
| `publication-sink` | The study hook runs the final check at the publication boundary, captures parity facts, then terminates before commitment. | The controller receives the private incomplete control outcome. A structured response or committed event fails the attempt. |

The parent stamps submission immediately before writing the request and timestamps each complete JSONL record on arrival before it decodes or stores the payload. The private receipt includes the M7 request and save, the JSONL delivery envelope and its serialization. Process startup, installed-wheel verification, child cleanup and offline client audit have separate boundaries. Progress uses the same 20 ms drain interval as the corrected MCP path. The ordinary report records time to the committed event and time to the structured result separately. Its capture has a study-specific schema and remains ineligible for an ordinary MCP campaign. The public case reason fields remain as returned, with a count of strict v1 violations in the compact audit.

## Prepare an approved attempt

Use the [nominal B19 pilot procedure](../transport/README.md) to stage the exact stock deployment and obtain a fresh nominal preview. Prepare one private draft plan per mode using `prepare_pilot.py`. Add a top-level `study_mode` matching the requested mode before review. The study checks the complete plan digest, exact corrected M7 wheel and model, B19 request, installed wheel payload, reviewed dependency roots, stock AVL and Flow5 pins. Each mode requires its own reviewed digest and separately staged public design. The publication modes also require a private study root containing the design and a file named `.m9-publication-study` with the single LF-terminated line `fw-m9-private-publication-study-v1`.

Keep the private plans, temporary files, logs and captures on WSL-native storage. Public design and catalog trees and official run publication may be on the reviewed D: mount. Use the same filesystem and matching fresh public inputs for each arm. Keep the output folder outside both staged design and catalog roots. Independently review scratch space, host reservation and full-tree resource sampling before any launch. Use the [process-tree observer](../resources/README.md) as a sibling on a separately reserved CPU, starting before submission, and retain the cleanup evidence. This driver does not implement the MCP pilot launcher's observer handshake.

```sh
study=docs/studies/fw-integration/m9/study
taskset -c 0-7 "$SERVER_PYTHON" -I -B "$study/api_driver.py" \
  --mode ordinary --plan "$ORDINARY_PLAN" --plan-sha256 "$ORDINARY_PLAN_SHA" \
  --output "$NEW_ORDINARY_CAPTURE"
```

For either publication mode, supply the matching mode, plan, reviewed digest and fresh output, plus `--study-root "$PRIVATE_STUDY_ROOT"`. The controller sends termination on timeout or cancellation and records what it observed of the child exit. Verify that the full descendant tree is gone from the independent resource evidence before releasing the host reservation. A failure after a successful normal publication can leave an official run folder, so retain the attempt and inspect that folder before any separately authorized retry.

## Review the receipts

Keep the sealed `private/` inventory private. It includes the exact plan, request, preview, raw protocol stream, timestamped capture, available terminal payloads and private stderr. These files can contain local paths. The path-free `audit.json` binds their hashes and records failure, response status, observed endpoints and child cleanup. The official saved result stays in its staged public design tree.

For the MCP versus ordinary API comparison, use the same deployment, preview, work, input bindings, publication filesystem and cold/warm conditions. Check complete cases, support, decisions, evidence and native work, with independent resource and host records from each arm. Use the structured receipt as the end point in both arms. This compares the observed M7 delivery paths, including scheduling and serialization differences in the wrappers. It cannot apportion historical M5-versus-M7 time or attribute a difference to a service stage on its own. A strict validation failure, incomplete receipt or unresolved parity leaves the comparison unqualified.

For publication only, review and retain the plan and audit digests for both separately captured control arms. The offline comparison verifies both original protocol streams and their terminal artifact bindings, then invokes the hook's full numerical parity check. It reports the bounded saver-call interval difference after the sink recheck. The result remains ineligible as service timing.

```sh
python -B "$study/api_driver.py" \
  --compare-publication "$FULL_CAPTURE" "$SINK_CAPTURE" \
  --full-binding "$FULL_PLAN_SHA" "$FULL_AUDIT_SHA" \
  --sink-binding "$SINK_PLAN_SHA" "$SINK_AUDIT_SHA"
```

## Offline tests

```powershell
python -B -m unittest discover -s docs/studies/fw-integration/m9/study -p 'test_*.py' -v
```

The tests use in-memory installed API, process and stream doubles. They exercise deployment-argument propagation, receipt ordering, failed child exit and cancellation, strict audit failure, sink exclusion, split staging, and offline cross-arm artifact verification. No live request was run for this implementation.
