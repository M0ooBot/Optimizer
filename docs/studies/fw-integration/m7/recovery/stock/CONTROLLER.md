# Installed stock single-screen controller

Use this controller only for a separately approved, one-shot, installed public correctness submission. The original course of the service is preserved, including the ordinary atomic loose-file saver and its normal MCP receipt. The controller never sponsors a lease, starts a timing campaign or performs the independent post-receipt verification. Powered and combined v2 remain held. Register and authorize the relevant direct pair first, and treat the roll-only comparison as its own approval. [Stock procedure](../INSTALLED-STOCK.md) · [Current method decisions](../STATUS.md) · [Stock preflight](PREFLIGHT.md)

## Barriers and operator interface

Run the controller from the linked M7 repository root, using the exact registered installed Python and bytecode isolation. The outer supervisor launches the controller at CPUs 0–7 in the reviewed cgroup v2 scope. The controller and outer supervisor share that one scope. Set `memory.max` to 12,884,901,888 bytes and `memory.swap.max` to zero. The outer supervisor admits the reservation, monitors cgroup resources, pressure and live storage, and is responsible for escalation and cleanup if the controller cannot finish. The holder is a separate already-live process. Use a fresh, disjoint mode-0700 capture parent on the same Linux ext4 device as the arm.

The operator supplies a canonical `fw-m7-stock-admission-v1` JSON document and its independently reviewed SHA-256. It has exactly these fields:

| Field | Binding |
| --- | --- |
| `schema` | `fw-m7-stock-admission-v1` |
| `registration_sha256` | Exact canonical preflight registration digest supplied on the command line |
| `holder` | `path` to the main Git common directory’s reservation, exact `owner` and `host`, numeric `pid` and `start_ticks`, and the exact marker `start_utc` string |
| `supervisor` | Outer process `pid` and `start_ticks` |
| `cgroup` | Exact absolute kernel `path` from `/proc/PID/cgroup`, `memory_max_bytes` of 12,884,901,888, `swap_max_bytes` of zero, and `cpu_affinity` of `[0,1,2,3,4,5,6,7]` |
| `hard_receipt_timeout_s` | Approved elapsed receipt ceiling, at most 5,400 seconds. Use an earlier positive service cutoff and a longer MCP transport timeout in preflight. The same numerical ceiling bounds the wait for GO or startup as a separate phase. |
| `cleanup_timeout_s` | Approved cancellation and reap-check window, measured from the stop request or ordinary reply, independently of the receipt clock |

The supervisor creates a connected Linux UNIX `SOCK_SEQPACKET` pair before forking and passes the controller end as an inherited descriptor. Its own end sends exactly one `GO\n` packet when the resource gate is ready. It may send `STOP\n` or close its end to request cancellation. A second GO, unknown packet, descriptor closure, replaced holder or dead supervisor stops admission or cancels active work. The controller checks `SO_PEERCRED`, holder and supervisor PID/start identities, pidfds, exact reservation marker, cgroup affinity and hard limits. It authenticates the reviewed reservation helper’s Git blob and SHA-256 `04c50cab8d8d61fcacf3c755dc9ddb7a79a44318e0f22803b80ce688ea576c0c` before executing it. [Reservation helper at the reviewed revision](https://github.com/M0ooBot/Optimizer/blob/9e1d988a13f615187c75c8c95f19e3a7945024f8/tools/fw_m7_faults.py) It does not inherit the control descriptor into MCP. Keep the outer supervisor and holder alive until the capture is sealed and the outer supervisor confirms the cgroup has reaped everything except the supervisor itself. The outer supervisor should send STOP first and use its approved external group escalation only if orderly teardown overruns.

~~~sh
TOOL=docs/studies/fw-integration/m7/recovery/stock/controller.py
"$SERVER_PYTHON" -I -B -X "pycache_prefix=$CLIENT_BYTECODE_ROOT" "$TOOL" \
  "$ARM_ROOT" "$CAPTURE_ROOT" \
  --expected-registration-sha256 "$REGISTRATION_SHA256" \
  --admission "$ADMISSION_JSON" --expected-admission-sha256 "$ADMISSION_SHA256" \
  --control-fd "$INHERITED_SEQPACKET_FD"
~~~

After GO the controller calls `load_registration`, checks the reviewed controller digest and writes a one-shot consumption marker before server startup. Immediately before submission it rechecks the process and lease, all relevant receipt and request bytes, staged public input inventory, sealed server command, working directory and bytecode prefixes. The new server runs with the exact isolated installed argv and environment from preflight. Its real MCP initialization and advertised `screen_design` schema must match the verified preview. The only evaluation call is the sealed full `screen_design` request with `preview: false`. No retry or subsequent invocation may reuse the consumed arm. Report a failed attempt and retain it. Any authorized repeat needs a fresh registration and fresh input tree. [Pinned public M9 capture and response helpers](https://github.com/M0ooBot/Optimizer/blob/13a3d8bf6ddfde82a9f7caa6f723bac1bcf53c53/docs/studies/fw-integration/m9/transport/persistent_mcp.py)

## Cancellation and evidence

The controller preserves all received MCP progress message strings with their progress values and local monotonic and UTC receipt clocks. It timestamps the exact submission, ordinary committed event and structured reply independently of the server's elapsed fields. Startup is cancellable before stdio opens. A latched stop or elapsed startup deadline blocks initialization and submission even if stdio startup returns late. A stop during active work sends the standard MCP cancellation notification using the actual request ID, leaves bounded time for acknowledgement and then unwinds the stdio session. Stdio shutdown and the cgroup reap check run even after an ordinary RPC failure. Cleanup passes only when the controller observes the scope empty by the exact deadline. An empty scope first observed later remains an unverified cleanup. Late or partial messages stay in the original capture. An external forced exit can leave streams and the consumption marker without a terminal index. Treat that as an incomplete capture. No missing progress or receipt is reconstructed.

| Private artifact | Contents |
| --- | --- |
| Arm `registration-consumed.json` and capture `started.json` | Registration and admission hashes, controller identity, reservation marker and helper digests, capture path and clock |
| `admission.json`, `registration.json`, `screen-request.json`, `preview-response.json` | Exact bound inputs to the single call |
| `initialize.json`, `server-tools.json`, `server.log` | MCP startup/version/capability response, tool roster and original stderr |
| `boundaries.jsonl`, `progress.jsonl` | Ordered session/control boundaries and unmodified progress message strings, with separate clocks |
| `reply-envelope.json`, `response.json`, `transport-failure.json` when available | The decoded MCP reply envelope and standalone structured response, or private error/protocol information. Receipt clocks are taken before serialization. |
| `verify-tree-expected.json` | An expected identity for the independent tree verifier, emitted only for a completed receipt eligible for verification |
| `capture-index.json` | `fw-m7-stock-controller-capture-v1`. Written last, with status and receipt clocks, original artefact lengths and digests, and any preserved unverified result candidates. Its exact byte SHA-256 is printed. |

The controller checks ordered progress, native starts and reaps, caps, complete planned accounting and exact plan/configuration identity. It binds the committed event and structured response to the unique canonical parentless saved run. The installed model, original mission and both input hash maps, planned v2 method binding when applicable, exact native deployment and scheduler hash must agree with the admitted deployment and original saved bytes. Structurally valid partial results stay private and are ineligible for complete-screen verification. Reject unmatched receipt, work, paths, bindings or cleanup. A completed controller receipt permits separate offline verification, not a qualification inference. [Post-receipt tree checker](VERIFY-TREE.md)

Pass the emitted `verify-tree-expected.json` and its digest to `verify_tree.py capture` in its separately approved readback window. Follow with the fresh installed MCP and Plane UI reads and the tree recheck. Keep these post-receipt clocks separate from original client observations. No production durability, delivery speed or method adoption credit follows.

The lightweight synthetic tests run with `python -B -m unittest discover -s docs/studies/fw-integration/m7/recovery/stock -p test_controller.py -v`. They exercise the one-shot consumption marker, control frame shape, late stop and timeout during stdio startup, cleanup deadline endpoints, reservation helper digest rejection, receipt/source binding and safe failure cases without reading or running a real deployment.
