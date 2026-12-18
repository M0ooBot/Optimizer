# Installed B06 preflight

The default WSL distribution ran the installed package from sealed source `2225e31cf6c71c497fc65ce70e922ad631501335`. The package SHA-256 is `fa606a0c4589dcb30b5211d4a509af54f6473f60972f639e987a49698c3d3068` and the installed model SHA-256 is `55ac4b422e816c5f0c37c467cea94e899af10d7b1461428e1eeb8cb7ca5c6cf3`. The effective loader reproduced the reviewed 10 AVL and 122 Flow5 entries and the exact stock loader seal. The installed Python, model, VSM, native digests, frozen source, original waits and closure seals are in [approval.json](approval.json).

| Installed preview | Plan SHA-256 prefix | Original wait |
| --- | --- | ---: |
| B06, stock-direct-v1 | `31b685aafd41` | 0 |
| B06, stock-direct-v2 | `047098a17448` | 0 |
| B06m7, stock-direct-v2 | `02b3ba9a97ad` | 0 |

The three real previews each bound 159 roles, a 141-case dispatch ceiling, 1,452 native start and operating-point ceilings, and 17 discrete CG points. Each planned five workers in eight CPU slots with one math thread and 12,288 MiB including 384 MiB for coordination. They dispatched zero work, started no native processes and published no runs. The parent arms have identical physical rosters and mission bindings. The v2 parent changes 38 method labels while keeping the direct work bounds. Each arm retains its two Flow5 contour exclusions, its separate VSM diagnostic and the original 8 and 10 m/s launch, 12 m/s cruise, 16 m/s fast and 8 m/s low-speed conditions.

All three previews retain the uncut wing, motor at (368.7, 0, 16.0) mm and thrust point and disc at (401.0, 0, 16.0) mm. W9 remains open for physical CAD, including the 15 mm post-cut disc clearance. The edit binds its own 3.5° export and recomputed geometry and mass inputs.

The separate cancellation preview closed with wait 0. The disposable run reached the installed routine's pre-execution barrier. The guard signalled the exact bound client, whose MCP request 2 was cancelled. An independent review matched the server generation at readiness and acknowledgement, the original server wait 0, the expected client and attached unit wait 1, verified scope closure and the empty run directory. Only the in-process geometry role was dispatched and accounted. Native starts, attempted points, retries and publications were zero.

The original overall verifier returned 1 because it treated the geometry bookkeeping event as worker dispatch. The separate review re-read the original evidence, preserved that exit and confirmed the observed geometry-only event. This control verifies cancellation before worker dispatch. The synthetic late-reply fixture separately checks that the client retains a late commit.

A WSL restart required a second solver-free loader and three-preview check. On the new boot all four operations closed with original waits of 0. The normalized loader record and the three request and preview response files matched the original bytes. The original cancellation evidence was retained. [Current-boot approval](approval-rebind.json)

The first parent v1 run subsequently reached the solver commit event. The client failed to receive the full reply. See the [attempt record](../../STATUS.md). UI readback, engineering acceptance and comparable runtime remain open. [Operation and admission steps](../operator/native_admission.md) · [Bounded trial scope](../SCOPE.md)
