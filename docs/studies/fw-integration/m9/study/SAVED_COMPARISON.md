# Saved B19 MCP and ordinary API evidence

Run the offline check after both captures have finished and the original run folders are still in their approved design stages. Use the exact corrected M7 installed interpreter, the two reviewed plan digests, the recorded MCP attempt digest and the separately reviewed ordinary API audit digest. Keep the original captures and saved folders in place. The checker reads them and writes only its JSON report to stdout.

```sh
study=docs/studies/fw-integration/m9/study
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 BLIS_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 NUMBA_NUM_THREADS=1
TMPDIR="$DISK_TMP" taskset -c "$AUDIT_CPU" nice -n 19 "$SERVER_PYTHON" -I -B "$study/compare_saved.py" \
  "$PILOT_ATTEMPT" --pilot-plan "$PILOT_PLAN" --pilot-plan-sha256 "$REVIEWED_PILOT_PLAN_SHA256" \
  --pilot-attempt-sha256 "$REVIEWED_PILOT_ATTEMPT_SHA256" --ordinary-capture "$COMPLETED_ORDINARY_CAPTURE" \
  --ordinary-plan-sha256 "$REVIEWED_ORDINARY_PLAN_SHA256" --ordinary-audit-sha256 "$REVIEWED_ORDINARY_AUDIT_SHA256"
```

The checker binds each returned result and its original committed receipt independently to the exact installed M7 saved reader and public projection. It rechecks the published scheduler, input snapshot, thin and dense physical evidence, saved case aliases, raw AVL and Flow5 bytes and VSM object before comparing the arms. Each case's normalized digest covers the public case, full settled record, dense source and the sequence of native attempt states. The separate comparison groups cover bound inputs, decisions, support, diagnostics, warnings and actual work. Physical values keep their original precision. The approved control used the same request and byte-identical preview as the pilot. A change in those original bytes is reported separately from normalized physical input changes.

The normalization removes identified request identities and performance clocks using the publication comparison's existing rules. Raw native files are paired in each case's local attempt order and compared by verified original file digest. Retained-worker attempt counters can differ when an otherwise identical case lands on another worker. The report preserves any such differences separately, alongside CPU and memory sampled over the M7 worker guardian's process tree. These contextual samples are outside the numerical equality check. The sibling observer records the broader client and service process tree.

`matched` records equality over the compared channels. `differences_found` lists the affected group, case channel or native artifact and its original digest where applicable. `unverified` records a failure of the needed capture or saved-evidence bindings. Scheduler trace equality and physical validation against an independent solver remain outside this check. The result provides no performance or service timing claim.

For the finished pilot-only self-check, supply `--self-check` in place of the ordinary capture and its two digests. The installed-wheel self-check verified the pilot's original 151 planned cases, 147 thin states, one reused source, 2,539 content objects and 2,795 saved files. Three in-memory fault checks verified detection of a modified returned warning, a one-ULP pitch residual change and a substituted native AVL deck digest. They left the original data intact. The self-check contains no ordinary API measurement.
