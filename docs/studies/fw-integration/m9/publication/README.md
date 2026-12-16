# M9 publication study

`study_sink.py` is an offline-tested control for measuring the cost of publishing a completed stock DIRECT workload. The hook is scoped to the corrected M7 deployment at `8d70dcd1dae579ee0488bf99043e5a02e33ca01b` and validates the pinned wheel, installed routine service, model and stock AVL before taking a measurement. Use a dedicated study process with the same independently verified wheel and dependencies as the full publication arm. The MCP server and deployed package have no study transport, option or entry point.

The hook takes over `save_routine_run` after the case work and native cleanup have settled. The full arm calls M7's saver, which stages the snapshot, evidence objects and scheduler trace, rechecks the request's bindings and atomically publishes the result. The sink arm only runs the same final recheck. It ends with `study_sink_incomplete` and a null committed receipt before M7 emits its committed event. Both arms run the original workers with their ordinary scratch evidence capture. The harness restores the original saver even when the request or publication raises.

## Running a future isolated pair

1. Reserve the host and independently review the deployment, resources and matched preview. Use a fresh private study root with a `.m9-publication-study` file containing `fw-m9-private-publication-study-v1` followed by a single LF. Create separate copies of the same approved design under that root, with the same design name, input bytes, method, mission, solver pins and scheduler settings. Keep run files and scratch outside Git.
2. In a dedicated process per arm, import the approved routine service and load `study_sink.py` from this directory. Pass the service module, an async callable that invokes a single ordinary independent `run_routine_request`, pinned wheel path, resolved private design path, study root and either `PUBLISH` or `SINK` to `run_arm`. Use the callable directly in the study process. A batch or a production MCP session is outside the hook's scope.
3. Retain both outcomes and their `facts_sha256`. Use `compare(full, sink)` and retain rejected pairs with their reason. The proof compares the ordered public case roster, retained dense case and attempt states, every captured native file hash, full normalized VSM and Flow5 records, checked Flow5 files, decision report and work counts. It removes identified performance fields, worker-local state ordinals and ephemeral run IDs, and maps verified observation hashes to their case bindings. Raw native bytes are compared exactly. Workers can finish in a different order. The parity check fails closed if the resulting work or evidence differs.

`publication_delta_ns` subtracts the sink's recheck interval from the full publication interval. Timing starts after settled-work validation and stops before the additional parity audit reads scratch. The full result has already been published privately if the parity audit subsequently fails. Preserve that private result as failed study evidence. The pair gives a publication cost difference only. Neither arm contributes service timing or estimates savings from disabling worker-side evidence capture.

The private `publication-control.json` includes a supplemental `forensics` record for each arm that produces an outcome. After the measured interval and the original parity checks, it retains the exact Flow5 `worker.json` and `worker.log` bytes and M7-formatted VSM evidence bytes in base64 with their SHA-256 digests and lengths. It also records the original public case source IDs, selected Flow5 source bindings, dense and native attempt hashes, and the relevant original source events. These fields are outside the parity facts. A changed Flow5 worker file still fails raw-byte parity even when its supplemental copy is available for diagnosis. The extra readback can delay the control's final receipt. A missing or oversized supplemental item is recorded in `forensics.issues`, with an 8 MiB aggregate limit on the raw byte payloads to keep the control wire record bounded. Keep the supplemental bytes and process/source identifiers private.

Run the mocked test suite from the checkout root.

```sh
python -B -m unittest discover -s docs/studies/fw-integration/m9/publication -p 'test_*.py' -v
```

The tests cover ordinary publication, sink cleanup and no committed reply, failed publication, mismatched inputs, damaged scratch evidence, and changed numerical, diagnostic and decision evidence. A live pair remains unrun.
