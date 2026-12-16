# Installed B06 rollback and failure checks

Start with [the stock direct parent](../../direct/B06.md) and the identical installed wheel from `8d70dcd1dae579ee0488bf99043e5a02e33ca01b`. The [operator guide](../../../../../FW_ROUTINE_SERVICE.md) explains staging. After the direct screen, use [the default request](../requests/b06-legacy.json) and [M1 request](../requests/b06-m1.json) on that same design. Use their returned run IDs in the [fault driver](../requests/FAULTS.md), including its native arm, all three flow5 library arguments and the same worker as the parent. This run used the driver from `21305fc1` and an isolated copy of the inputs and saved records. One shared reservation covered all native activity.

The [client bundle](faults.tar.gz) has SHA-256 `10534bcd59b0f6610b8d170b259deaca4c3f5c407abfe11e0f4efe7df8dce654`. Extract in a fresh directory. It includes the standalone legacy and M1 client exchanges and the driver transcripts, signals, logs and [summary](fault-summary.json). The isolated designs tree is separate. All checks ran. All three original run trees retained their bytes.

| Check | Observed result |
| --- | --- |
| Default and explicit control | Legacy completed `development_screen-6cc6ecc2693b4c1cae47ca077dc42c43` in 128.783 s. M1 completed `fw_successor-94bb2849cf4c4ed3b35e4312560b8b53` in 18.271 s. The two calls produce different scopes. |
| Rejected requests | Reserved or missing configuration, a legacy request carrying routine options, a mixed invalid selection and four incompatible cross-engine investigations all failed before native dispatch. |
| Resources and binding | Exhausted memory returned `not_started` with `resource_memory_exhausted`. A post-plan input edit was rejected. Neither launched native work. |
| Repeated valid request | Two identical selections of warm forward powered cruise produced a single investigation, four AVL points with four reaps, and one child `fw_routine-c41178d87a274ccea07f7061393c1ff7`. Both incremental logical entries were accounted. Response in 64.934 s. Result SHA-256 `e16db6ea0e2b07e3e18f32304a489178a992f7461e7e5900a3e23994387a9231`. |
| Stop and save | The deliberate signal yielded partial run `fw_routine-f57d124cd4da4b3d9ded819e3a07e4ee`. Four processes started and were reaped, with zero completed native points. All 159 rows were accounted. The earlier [deadline cutoff](../cutoff/README.md) is a separate control. |
| Hard cancel | Cancellation after the first observed start returned the protocol cancellation error. The stream ended at notification and supplies no final reap counter. Process checks found no surviving worker, no run was published and the next queue probe succeeded. |
| Read and restart | Simultaneous evaluation and inventory queries succeeded. A restarted server reopened the legacy, M1, routine parent, completed child and deliberate partial by ID. |

For future rollback, omit the routine engine, configuration and routine-specific arguments on the next screen. Use the recorded engine for a child. Keep the original records and wheel when replaying an investigation. Partial completion, an unresolved physical calculation and protocol cancellation have distinct outcomes.
