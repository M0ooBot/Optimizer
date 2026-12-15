# M5 scheduling follow-up with request-scoped electrical caching

Campaign 01 passed the reduction gates. Its scheduling comparison passed one of four rounds because workers repeated some available-power solves. This campaign repeats the phase versus queue comparison with the same deterministic electrical-cache policy in every arm. Each comparison within this campaign measures changes against a control recorded with that policy. A timing difference from Campaign 01 also includes the cache change. [Campaign 01 electrical audit](campaign01-electrical-audit.md)

Use the [original M5 conditions](campaign-protocol.md) for B19, pinned solvers, the primary profile window, 147 case declarations, numerical and native call allowances, and evidence publication. Run five retained request workers on CPUs 0–7 with one math thread per library and a 12,288 MiB request budget. Enable local powered prediction and selective roll in all four arms. Keep grid and variation reductions disabled. Every arm declares `available_power_cache=request-single-flight-v1`.

| Arm ID | Schedule | Exact reuse delivery | CG priority |
|---|---|---|---|
| `phase-powered-roll` | Phase order | Worker case | Original |
| `worker-alias` | Ready queue | Worker case | Original |
| `immediate-alias` | Ready queue | Parent publishes physically matched settled aliases | Original |
| `immediate-alias-promoted-cg` | Ready queue | Parent publishes physically matched settled aliases | Promoted |

Run one cold request per arm using fresh services. Retain each service for three warm rounds. Use table order in the cold round and warm round 2. Reverse it in warm rounds 1 and 3. This order allows the two outer arms and the two inner arms to swap positions within their respective pairs. Retain service startup, conditioning and worker cleanup evidence under the original rules.

```sh
python -m tools.fw_m5_benchmark compare --cg-follow-up \
  --inputs "$fixture" --avl "$avl" --flow5-worker "$flow5" \
  --memory-mib 12288 --output "$followup"
```

The manifest identifies this matrix as `cg-follow-up-v2`. Use the same command with `--resume` to recover it. Use the [M5 seal, verify, publish and replay commands](publication.md). Publish the follow-up under [its own release](follow-up/release/release.json) using campaign name `m5`. The earlier [three-arm protocol](cg-follow-up-protocol.md) belongs to its recorded source revision.

| Pair ID | Comparison |
|---|---|
| `scheduler-recheck` | Phase power plus roll to queue worker alias |
| `alias-delivery` | Queue worker alias to immediate alias |
| `cg-priority` | Immediate alias to immediate alias plus promoted CG |
| `combined-follow-up` | Queue worker alias to immediate alias plus promoted CG |

Apply all frozen scheduling gates, including exact charged work counts. Retain all decision and coverage checks, numerical bands, all seven held-outs, signed roll governors, W6/W12 failures, launch gaps, and VSM and flow5 evidence. Check exact VSM and flow5 measured diagnostics and warning parity. Validate each flow5 selection and source observation within its own request, then compare the ordered selection and physical evidence between arms. Worker-local state IDs and observation hashes retain their role within each request. Native flow5 decks and result artifacts match independently of run-specific worker logs and timestamps. Either CG milestone can improve while the committed routine target remains open.
