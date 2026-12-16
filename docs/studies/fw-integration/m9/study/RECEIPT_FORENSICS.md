# Corrected B19 MCP and ordinary API differences

The original comparison remains `differences_found` at SHA-256 `a50c087726e7b377e9125dee8c1d473e4961f8df0f1121bf38b028b32ba0f531`. The supplemental field ledger reproduced that original report from the two completed captures and explained every reported difference. The compared numerical and physical evidence, decisions, support and warnings had no unexplained difference. The verified AVL artifacts were byte-identical. The original strict status remains in force.

| Affected evidence | What changed | How it was verified |
| --- | --- | --- |
| 127 public cases | 280 run-local source IDs | Each ID was tied to its original start, returned finish and case-accounting receipt. The physical signatures matched by case, case-local point and native work. All 275 AVL command and lattice digests in each arm matched their saved raw attempt files. The four Flow5 starts matched the same selected cases, phases and point counts. The one alias retained its original returned case. |
| VSM object | 15 clock fields | The wrapper start and finish enclosed all 17 scheduler progress events in each arm. Exact preparation plus sweep time equaled the component total. Each of the nine sample times remained bound to the same angle and sample ID. Every other field in the full VSM object matched exactly. |
| Eight Flow5 worker files | 24 JSON timer values and 22 log timing tokens | The pinned worker build uses a steady clock for the six JSON durations. The audited durations fit inside each returned process interval. The logs changed only the numeric seconds in the listed `done in … s` messages. The comparison checked the surrounding bytes exactly and kept unrecognized differences open. |

The field ledger retains the original source IDs, owning roles, attempt and accounting sequences, selected Flow5 phases, exact before and after clock values and the hashes of the original evidence. It also records the pinned source paths for AVL and Flow5 identities, VSM clock sampling and Flow5 worker timing. It does not supply an independent re-timing of the Flow5 library. The receipt lacks kernel start ticks for the Flow5 processes.

| Client clock from submission | MCP | Ordinary API |
| --- | ---: | ---: |
| Committed progress received | 1,772.547072707 s | 1,770.729194623 s |
| Structured response received | 1,779.405592496 s | 1,770.799923164 s |
| Response after committed progress | 6.858519789 s | 0.070728541 s |

These are separate observed receipts. This pair does not apportion elapsed time to transport, formatting or serialization, and it establishes no performance claim.

## Offline replay

The retained supplemental JSON is `ordinary-comparison-forensics-02.json`, SHA-256 `bdc5adc340270dd4ad06a24d52e9b35ddb72c85da38436ef717419905d155851`. Use the installed corrected M7 interpreter and the same finished captures. Supply a fresh output path to preserve both original reports.

```sh
study=docs/studies/fw-integration/m9/study
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 BLIS_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 NUMBA_NUM_THREADS=1
TMPDIR="$DISK_TMP" taskset -c "$AUDIT_CPU" nice -n 19 "$SERVER_PYTHON" -I -B "$study/receipt_forensics.py" \
  "$ORIGINAL_COMPARISON" --initial-report-sha256 a50c087726e7b377e9125dee8c1d473e4961f8df0f1121bf38b028b32ba0f531 \
  --pilot-attempt "$PILOT_ATTEMPT" --pilot-plan "$PILOT_PLAN" --ordinary-capture "$COMPLETED_ORDINARY_CAPTURE" \
  --git "$GIT" --output "$NEW_SUPPLEMENT"
```

The four focused forensic tests cover wrong returned work, unknown log edits, changed VSM physics and exact handling of unexpected JSON values. The full 29-test study suite passed offline. The real replay started no service or solver and left both original captures unchanged.
