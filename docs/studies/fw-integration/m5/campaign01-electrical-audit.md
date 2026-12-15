# Campaign 01 scheduling parity and electrical cache

One of four Campaign 01 phase-versus-queue comparisons passed its frozen scheduling gate. The failures were confined to the number of electrical solves charged. Every paired case agreed on applicability, coverage, decisions and numerical tolerances.

| Round | Phase electrical solves | Queue electrical solves | Phase worker cache keys | Queue worker cache keys | Frozen scheduling gate |
|---|---:|---:|---:|---:|---|
| Cold | 65 | 61 | 27 | 23 | Failed |
| Warm 1 | 66 | 62 | 28 | 24 | Failed |
| Warm 2 | 60 | 63 | 22 | 25 | Failed |
| Warm 3 | 63 | 63 | 25 | 25 | Passed |

Each arm recorded 76 powered prediction lookups per round. The evaluator cached available-power results in each retained worker. Its key used speed, pressure, temperature, auxiliary power, segment duration and open-circuit voltage. A required-thrust lookup still charged its own electrical solve. Different job-to-worker assignments changed how many workers first encountered a given available-power key. The [per-case reconstruction](campaign01-electrical-audit.json.gz) replays every count by job placement and agrees with the committed totals. Each round records both public sample labels and their original result digests. The public sample index is in the [Campaign 01 release](original/release/release.json) under campaign `m5`. For materialization and replay, use the [portable evidence instructions](publication.md).

Across all four scheduling rounds, both flow5 selections used the same physical conditions and the phase and queue arms reproduced the measured residuals, lift and incidence, load evidence and pitch warnings exactly. The raw selection and bound observation records contain worker-local state numbers and observation hashes. Each arm resolves those IDs in its own result. The physical case ordering, normalized bindings and native flow5 evidence agree across arms.

The [four-arm follow-up](cg-follow-up-v2-protocol.md) gives all arms the same request-scoped available-power cache policy. It repeats the phase-versus-queue comparison while preserving the original gate and verdict.
