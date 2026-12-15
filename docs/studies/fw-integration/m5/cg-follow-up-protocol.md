# M5 CG follow-up campaign

Use the same frozen B19 declaration, binaries, primary profile window, native allowances and evidence as the [original M5 campaign](campaign-protocol.md). Use five retained request workers on CPUs 0–7, one math thread per numerical library and the 12,288 MiB request budget. All three arms use the ready queue with local powered prediction and selective roll. Keep grid and variation reductions disabled.

| Arm | Exact reuse delivery | Grid priority |
|---|---|---|
| Worker alias | Worker operation with a 64 MiB reservation | Original |
| Immediate alias | Parent process publishes settled, physically bound aliases | Original |
| Immediate alias with promoted CG | Parent process publishes settled, physically bound aliases | Promoted |

Run one cold request per arm using fresh services. Retain the services for three warm rounds. Use the table order in the cold round and warm round 2. Reverse it in warm rounds 1 and 3. Immediate alias occupies the middle position in all four rounds, so its measurements can include a fixed order effect. Apply the original timer, receipt, resume and evidence commitments. Bind each arm's two scheduler options and retain them in the trace, sample provenance and frozen campaign manifest.

```sh
python -m tools.fw_m5_benchmark compare --cg-follow-up \
  --inputs "$fixture" --avl "$avl" --flow5-worker "$flow5" \
  --memory-mib 12288 --output "$followup"
```

Use the same options and `--resume` after an interruption. Seal, verify, publish and replay with the existing M5 commands. The original matrix remains available without `--cg-follow-up`. Replay or repeat its published measurements from the frozen source recorded in that campaign. In the follow-up checkout, queue requests that omit the alias option inherit the runtime's immediate-delivery default. The explicit worker-alias arm reproduces Campaign 01 delivery.

Compare worker alias with immediate alias to measure the delivery change. Compare immediate alias with immediate alias plus promoted CG to measure priority alone. Compare worker alias with the combined arm for the end-to-end effect. Compare each of the four rounds separately using all 147 cases, the seven held-out rows, signed roll, W6/W12, VSM and both flow5 checks. Retain numerical deltas within the frozen M4 bands, coverage and decisions, signed governors, launch gaps and diagnostic outcomes and warnings. Record native work changes as a failed scheduling parity gate. Use receipt, both CG observations, counts, delivery delays and wait traces to assess timing. Keep the measured priority change separate from any later design or adoption decision.
