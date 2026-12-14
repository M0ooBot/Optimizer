# Progressive fault replay protocol

This experiment submits short requests to an isolated study server. Numerical payloads come from `result.json` in the pinned [uncut B19 archive](../../fw3-issue-28/baseline/b19-frozen.tar.gz), SHA-256 `170576000436dcd8c06dc44837729d69726936da0dc85816e167ea2d6520e4e8`. Workers run in separate processes. Delays and injected failures exercise dispatch and publication. The separate runtime experiment measures real solver execution, including the request that exceeds 300 seconds. This replay creates no new aircraft verdict or physical evidence. W7 retains its archived comparison and W9 stays open.

Each request starts with the frozen geometry observation, warm expected W7 guard, warm forward power-off cruise and an explicitly selected warm high-mass sibling. The high-mass diagnostic only carries its original numerical payload when present in the archive. Injected high-mass failure has no numerical value. A second actual cruise dependent and a grid consumer share the same power-off prerequisite. Schedule no investigation. Keep the 8 m/s W7 policy threshold distinct from the 12 m/s cruise operating guard. The valid archived W7 speed can exceed its requirement while still allowing the warm fixed-speed cruise observation. An unavailable guard leaves both affected cruise and CG work unresolved.

| Replay | Required observation |
| --- | --- |
| Cruise before W7 and W7 before cruise | Provisional observation followed by an acceptance in the first order, immediate guarded evidence in the second. Both produce the same ordered saved evidence and make one prerequisite call. |
| Guard fails after cruise | Live cruise evidence is superseded. No guarded cruise, powered dependent or grid claim appears in the saved record. Independent geometry survives. |
| High mass fails | Warm expected W7 keeps its validated numerical value and original limit comparison. The high-mass sibling carries a gap and no speed. Do not claim complete day-level stall coverage. |
| Retry succeeds and retry exhausted | Exactly two attempts for an allowed numerical failure. The independent branch survives exhaustion. |
| Memory-limited | At least one otherwise ready worker waits despite an available worker slot. The synthetic admission budget is honored, then the task runs. |
| Refinement repeats | The worker asks repeatedly for new states. Stop after four refinements and report unresolved coverage. No investigation starts. |
| Orderly stop | Receive an out-of-order geometry result before the earlier dispatched guard. Stop dispatch after a real client command, settle active workers and atomically save the supported partial subset as incomplete. |
| Cancellation | Trigger the same client event, terminate active workers and publish nothing. |
| Crash | An actual child process exits nonzero without a result. Reap all workers and publish nothing. |
| Stale input | Change the staged binding after cleanup and prior to publication. A fresh check blocks the save. |
| Cleanup fails | An injected filesystem cleanup error is recorded after workers exit and blocks the save. |

Use two concurrent workers and three synthetic memory units per request. A separate two-unit replay forces memory pressure while retaining the same task roster. The budget uses reservations rather than resident-memory measurements. Apply the [bounded allowances](../PROTOCOL.md#progressive-fault-replay) to every run. At most five refinement probes including the original state, 16 unique states per case, 64 per request, two attempts per state, 32 attempts per case and 128 per request. This study consumes zero CG subdivisions and zero nonlinear equilibrium iterations because the workers replay frozen observations. Unit-test the independent limits and reason codes. No retry follows invalid coverage, a crash, a stale binding or cleanup failure. Child delays are deterministic and hold no aircraft implications. No time goal stops a request.

The client timestamps submit, provisional receipt, supersession or acceptance, stop/cancel command and final receipt. The server logs attempts, memory waits, worker exit/cleanup, binding checks, final publication and outcome. Assert actual saved-file presence where allowed and absence after forbidden publication. Measure elapsed time using client and same-host monotonic server clocks. Save unmodified numeric payloads with method, condition, archive ID and snapshot provenance. Exclude timestamps and receipt order when comparing the final evidence between valid completion orders.
