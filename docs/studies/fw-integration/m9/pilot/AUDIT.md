# Nominal B19 pilot evidence audit

Set `study` to the M9 directory. Before dispatch, compare the prepared plan and its pinned artifacts with public M7 DIRECT. From a Windows-linked checkout in WSL, supply the Windows Git executable.

```sh
"$SERVER_PYTHON" -I -B "$study/pilot/check.py" plan "$PILOT_PLAN" \
  --expected-plan-sha256 "$REVIEWED_PLAN_SHA256" --git '/mnt/c/Program Files/Git/cmd/git.exe'
```

This checks the reviewed plan bytes and referenced deployment files, derives the package model digest from the pinned wheel, and compares the nominal preview, request and input provenance with the pinned DIRECT exchange. The report lists the names of any differing fields and exits with status 1 on a difference. Host observations belong in the resource audit.

Run this after the guarded launcher has exited. Use the original private capture directory, the separate resource sample file, the independently reviewed operator plan digest and the reserved observer CPU.

```sh
"$SERVER_PYTHON" -I -B "$study/pilot/audit.py" "$NEW_PRIVATE_OUTPUT" "$PRIVATE_RESOURCE_SAMPLES" \
  --expected-plan-sha256 "$REVIEWED_PLAN_SHA256" --observer-cpu "$OBSERVER_CPU" \
  --report "$NEW_PORTABLE_REPORT"
```

The tool writes to stdout when `--report` is omitted. It exits with status 1 if the pilot failed or any evidence check found a mismatch. The report still contains hashes for the available originals and identifies the failed checks. Keep failures alongside any later work.

The audit checks the operator plan, the frozen request and nominal preview, byte-for-byte attempt artifacts, progress messages, the client receipt clock and transport cleanup boundaries. It replays logical cases, support, coverage, observation retractions, attempts, operating points and the returned result. It checks the corrected case `reason_code` encoding. The report includes milestone receipt times, target misses, commit-to-response delay and work-count differences from the unpaired M7 DIRECT reference.

The observer is bound to the same pilot PID and monotonic clock boundaries. The audit verifies a complete pre-dispatch sample, summarizes resource use during the request and the wider campaign, and checks for a terminal sample confirming absence of the tracked tree after campaign cleanup. Sampled RSS, pressure, affinity, and missed sampling intervals describe the observed process tree. Claim-adjusted headroom is null when the claim feed is unavailable. Use the host release checklist to verify absence of workers outside the sampled tree and to confirm storage and any unrelated activity.

Verify saved run-index retrieval with the pinned installed readers after teardown. This compares the installed public projection of the committed index with the ordinary structured receipt and checks the saved scheduler digest. The service adds `timing.committed_receipt_s` after commitment. The saved check requires that field on the receipt and the audit checks the independent client clocks.

```sh
"$SERVER_PYTHON" -I -B "$study/pilot/check.py" saved \
  "$NEW_PRIVATE_OUTPUT/b19/cold-baseline/result.json" "$PILOT_DESIGNS/flying-wing-1"
```

Optionally add `--scheduler "$PRIVATE_SCHEDULER_JSON"` to verify the scheduler file against the returned digest, reconcile pool submit/start/finish and report pool dispatches separately from logical dispatches. The evidence report contains only fixed keys, digests, controlled status labels and numeric summaries. Keep the original logs, result and deployment paths private. A single cold pilot supplies zero eligible service timing pairs.

```powershell
python -B -m unittest discover -s docs/studies/fw-integration/m9/pilot -p 'test_*.py' -v
```

The audit tests re-envelope the pinned archival B19 client events within synthetic launcher receipts. They exercise original bytes and rehashed mutations, clock and root binding, cleanup, the corrected case schema field and path redaction without starting a service.
