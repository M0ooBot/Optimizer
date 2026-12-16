# Retained MCP transport for M9

This page describes the [DIRECT](https://github.com/M0ooBot/Optimizer/blob/27ca95cee0d2f8f5aef95abc481d0092e4b7850f/docs/studies/fw-integration/m7/direct/README.md) stock transport used for the [single live pilot](../pilot/README.md). For the later D/R measurements, use the [CANDIDATE procedure](CANDIDATE.md). The wrapper submits the ordinary `screen_design` MCP request over stdio. In nominal paired campaigns it starts one isolated server for each arm per workload, submits each arm’s cold request on its first connection, and keeps both sessions for three alternating warm pairs. The next workload uses new servers and the opposite starting arm. There is one active request at a time. Unit tests remain offline.

The wrapper allows the reviewed DIRECT stock method, `avl-stock-3.52-v1`, on both arms. The request uses `stock-direct-v1`. Operator-side startup passes the pinned stock path and exact stock digest to the installed server. Requests carry no operator paths. The reserved `avl-velsum64-v1` method needs actual M7 registration and a new reviewed binding before it can enter this wrapper. Both arms have the same approved wheel, package model digest, and Flow5 deployment. A stock-only run cannot serve as the velocity comparison.

## Operator plan

Use a JSON file with schema `fw-m9-transport-plan-v1` and obtain its exact SHA-256 through the independent M7 review. Files use `{ "path": "...", "sha256": "..." }` bindings. Relative paths are resolved from the plan’s directory. Keep the capture and the staged designs in private, distinct output locations.

| Field | Required material |
| --- | --- |
| `handoff` | `name` is `DIRECT`. `commit` is the reviewed full Git object ID. |
| `arms.baseline` and `arms.candidate` | `method` is `avl-stock-3.52-v1`. `server_python`, `wheel` and `stock_executable` are file bindings. `package_model_sha256` is the expected installed model digest from M7. |
| Optional `arms.*.flow5` | One regular `worker` file binding and exactly three `libraries` file bindings. Both arms use the same deployment. Include it for a preview that admits Flow5. |
| `workloads` | An ordered list of unique `id` values, alternating `starting_arm`, and expected installed `input_hashes` from M7. Each `arms.baseline` and `arms.candidate` entry provides the frozen `request` and `preview` file bindings plus its staged `designs_root` and `catalog` directory. |
| Optional `transport_timeout_s` | The MCP transport timeout defaults to 14,400 seconds, following the M7 guide. B19 DIRECT delivered in 1,843.869 seconds. An override must exceed 300 seconds. Requests omit a mission deadline. |

Prepare the frozen previews separately so the first measured request starts on a fresh server. Each approved interpreter is invoked through its lexical venv entrypoint. A separate isolated Python probe identifies the package without importing Optimizer and checks that its installed `planeopt` file inventory and bytes match the wheel. Server startup uses isolated Python as well. Every committed or partial reply must match the frozen preview and the approved model, stock binary, and input hashes. The preview caps worker count at five, allowed CPU slots at eight, admitted memory at 12,288 MiB, and math threads at one.

Run only in an authorized live service window, once the independent plan is available.

```sh
python3 -B docs/studies/fw-integration/m9/transport/persistent_mcp.py APPROVED_PLAN NEW_PRIVATE_OUTPUT \
  --expected-plan-sha256 REVIEWED_PLAN_SHA256
```

## Captured evidence and limits

Each attempt retains the pinned request and preview bytes, the original text of each MCP progress payload, the ordinary monotonic client frames, and the structured result received from MCP. The transport library decodes the structured reply, which is stored as canonical JSON. The unmodified progress text is available in `wire.jsonl`, including a rejected progress payload. `boundaries.jsonl` records the client PID, clock domain, and monotonic and UTC timestamps for campaign, server startup, submissions, responses, and cleanup. A sibling resource observer can align with those boundaries and follow the client’s process tree. It runs separately from the wrapper.

The attempt clock starts immediately before `call_tool` and records progress at the callback and the structured result as soon as `call_tool` returns. Server initialization and cleanup have their own boundaries. A late callback is retained in the boundary stream for exclusion review. A transport error, mismatched structured reply, invalid progress, or unexplained status ends further submissions and closes the opened sessions. Planned slots skipped after the failure stay in the capture index. A valid committed partial result keeps its own raw evidence and receives no timing qualification. The campaign auditor reconciles a structured `not_started` reply with its terminal reason, identity, and work counters. It retains geometry prepared before native dispatch as diagnostic evidence and excludes the attempt from completed timing samples.

The capture index reports observations and does not issue a timing claim. Before using a capture, review the actual live packaging and handoff, stock identities, pristine public workloads, physical case parity, complete supported evidence, host reservation and pressure, affinity, and full-tree resources including the other idle server. The wrapper does not measure headroom, prove exclusive reservation, or generate independent parity or timing approval. [M9 service trial register](../service-trials.md) · [M9 client audit](../client/README.md)

## One cold B19 stock pilot

The pilot requires the exact corrected DIRECT service revision and wheel, the stock digest, and an ordinary unbounded B19 screen with five workers, eight CPU slots, 12,288 MiB, one math thread, and both qualified VSM and Flow5 diagnostics. The one-request pilot and the eight-request paired workload require different plans. A pilot capture is ineligible for a comparative claim.

Use the installed pilot venv with its reviewed two-line `.pth` file. It contains the two approved absolute dependency roots in their original order and no executable code. Check its bytes and the corrected wheel SHA-256 before the reservation. Put output and temporary files on WSL-hosted disk outside the M7 deployment and designs. After the shared reservation begins, capture a fresh B19 preview using the corrected venv, stock binary, and Flow5 deployment on CPUs 0–7. Use the ordinary M7 preview command with `--source` and `--dependency-root` omitted. Its preview process must exit before starting the pilot. A preview made on CPU 19 is a non-nominal check and does not bind this pilot.

For the preview and pilot, constrain affinity with `taskset -c 0-7`, use an explicit disk-backed `TMPDIR`, and set `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS`, `BLIS_NUM_THREADS`, `NUMEXPR_NUM_THREADS`, and `NUMBA_NUM_THREADS` to `1`. The wrapper also applies these settings to its server. Use the approved B19 request bytes with `preview` omitted and no requested deadline.

Generate a proposed plan for review using the fresh preview `response.json` and staged operator artifacts. The helper verifies the pilot deployment pins, derives the corrected package model digest from the wheel, and binds the archived public B19 input hashes. It does not launch preview or service.

```sh
study=docs/studies/fw-integration/m9/transport
TMPDIR="$DISK_TMP" "$SERVER_PYTHON" -I -B "$study/prepare_pilot.py" --git git.exe \
  --request "$B19_SCREEN_REQUEST" --preview "$B19_NOMINAL_PREVIEW" \
  --server-python "$SERVER_PYTHON" --wheel "$CORRECTED_WHEEL" \
  --dependency-paths "$PILOT_DEPENDENCY_PTH" --stock-executable "$STOCK_AVL" \
  --flow5-worker "$FLOW5_WORKER" --flow5-lib "$FLOW5_IO_LIB" --flow5-lib "$FLOW5_LIB" \
  --flow5-lib "$FLOW5_XFOIL_LIB" --designs-root "$PILOT_DESIGNS" --catalog "$PILOT_CATALOG" \
  --output "$PILOT_PLAN"
```

Use `--git git.exe` for a Windows-linked worktree in WSL. Inspect the plan, solver and library pins, complete preview, authenticated B19 inputs and effective resources before obtaining its independently reviewed SHA-256. Confirm storage, process cleanup and the host reservation before submission.

Run the guarded pilot launcher in the reviewed WSL environment. `OBSERVER_CPU` is a reserved logical CPU outside 0–7. `NEW_PRIVATE_OUTPUT` and `PRIVATE_RESOURCE_SAMPLES` must be fresh paths with existing parent directories. The launcher starts the pilot on CPUs 0–7 with the thread and temporary-directory settings above. It holds the pilot on a private socket and starts the resource observer as a sibling. It requires a flushed, complete initial sample with the expected root identity, exact pilot and observer affinity, and host available-memory reading. A failed observer or a 15-second startup timeout cancels before dispatch. The pilot rechecks the live observer's Linux process descriptor immediately before the tool call.

```sh
TMPDIR="$DISK_TMP" "$SERVER_PYTHON" -I -B "$study/launch_pilot.py" "$PILOT_PLAN" "$NEW_PRIVATE_OUTPUT" \
  --expected-plan-sha256 "$REVIEWED_PLAN_SHA256" --disk-tmp "$DISK_TMP" \
  --observer-cpu "$OBSERVER_CPU" --samples "$PRIVATE_RESOURCE_SAMPLES"
```

The launcher cancels an active pilot on observer failure, Ctrl-C or SIGTERM. Successful exit requires a completed pilot, clean MCP teardown and a terminal resource record confirming the tracked tree is gone. On abnormal exit it first interrupts the client, then attempts emergency cleanup of any sampled descendants whose live PID and start ticks still match. The MCP service starts its own process group, and a descendant can escape periodic sampling. Independently verify that the pilot service, guardian and native workers have all exited before releasing the reservation, including after emergency cleanup. The default observer has no unused-claims feed, so claim-adjusted headroom remains unknown. Keep full raw transport evidence with its installation paths private. Publish only a redacted or compact audit with provenance and the exact bindings, and keep the pilot separate from any later paired attempt.

## One isolated study control

`launch_study.py` uses the same supervisor for one independently reviewed direct API or publication control. It binds the exact plan digest and mode before startup. The study controller checks the observer again before it hands the request to the isolated service process. Follow the [study procedure](../study/README.md) for mode-specific plan binding and offline comparison.

## Offline tests

```powershell
python -B -m unittest discover -s docs/studies/fw-integration/m9/transport -p 'test_*.py' -v
```

The tests use fake MCP sessions, mocked venv discovery, and local temporary files. They exercise retained lifetimes, serial order and rotation, wire payload preservation, partial and failed outcomes, rejection of unregistered binaries, and installed wheel identity checks without launching MCP or the numerical service. The Linux-only study test transfers a real observer process descriptor between inert child processes and checks refusal after observer failure.
