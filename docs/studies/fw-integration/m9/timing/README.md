# CANDIDATE timing and evidence audit

[TIMED disposition](../TIMED.md) · [B19](b19/README.md) · [B06](b06/README.md) · [Two-worker B19](constrained/report.json) · [Delivery phases](ATTRIBUTION.md) · [Original saved records](SAVED_RESULT_EXCHANGE.md) · [Client traces](WIRE.md)

Replay each captured campaign separately. The audit binds the [registered stock D/R CANDIDATE](../service-trials.md) to the reviewed operator plan, ordinary MCP progress, client receipt clock, public saved runs and the sibling observer. It covers the nominal B19 and B06 cold pair and three alternating warm pairs per wing. The B19 CPU-only control uses CPUs 14–17, two slots, two workers and 12,288 MiB admission. Its single D→R cold pair contributes no nominal observation or timing claim.

The installed source is `de3bd999c077e7c7dbba3ab9d10bd3a967fa283a` and the exact wheel SHA-256 is `07b3c5265e29604fbbe16bacc003808d93f1b6120f8dc3fb291c9bff4f85bfb5`. Both arms use the same installed model, stock AVL, static priority and eligible diagnostics. B06 retains both planned `flow5_geometry_unqualified` gaps and permits no Flow5 process events. B19 records observed Flow5 processes and operating points separately. In-process VSM calls come from the bound method ledger and remain separate from external subprocess counts. The audit does not assume the number of provisional R estimates, final direct probes, retries or method calls.

## Replay the original evidence

Keep the reviewed plan and the original capture, resource sample, published run folders and server logs in place until this audit has verified and hashed the retained evidence. Run the offline reader through the exact [installed CANDIDATE deployment](../candidate/README.md). Set the audit to an available low-priority CPU away from any live measurement and use Linux-native capture storage. The saved audit walks and hashes the original run files, so allow time for reading the public D: 9p filesystem.

```sh
m9=docs/studies/fw-integration/m9
GIT='/mnt/c/Program Files/Git/cmd/git.exe'
TMPDIR="$DISK_TMP" taskset -c "$AUDIT_CPU" nice -n 19 "$SERVER_PYTHON" -I -B "$m9/timing/audit.py" \
  "$PRIVATE_CAPTURE" "$PRIVATE_RESOURCE_SAMPLES" --plan "$REVIEWED_PLAN" \
  --plan-sha256 "$REVIEWED_PLAN_SHA256" --observer-cpu "$OBSERVER_CPU" --git "$GIT" \
  --details "$NEW_CASE_AND_INVENTORY_JSONL" --report "$NEW_REPORT_JSON"
```

The audit checks the exact candidate interpreter and installed wheel payload. Its saved reader compares the official result projection to the original structured response and verifies the scheduler, input snapshot, case and attempt objects, and Flow5 artifacts against their bound hashes. It writes no data to the campaign or official run folders. Keep the original private transport material and the verified full public run archives. The compact report records original hashes and binds the separate JSONL detail file. Review those summaries for private identifiers before publishing.

For M8 review, each case entry in the detail file includes its saved-result SHA-256, case pointer, observed support and hashes for the dense case or the aliased source where present. The audit recomputes the installed M7 observation-summary hash from the thin saved row and its dense evidence before extracting the unrounded signed pitch residual, body-axis moment and force vectors, AVL moment about the actual CG, native load totals, available units, axes and reference. Reused cases must bind to the original dispatched source. Any native reuse receipt must identify returned work owned by that source. The paired report associates sign changes with the pinned comparator's physical case correspondence, both exact result digests and field-level pointers. It preserves signed zero, magnitudes and missing values. Existing numerical tolerances and decision comparisons still apply. Signed residual differences, changed support, governors and diagnostic dispositions remain review items for M8.

The client reconstruction retains each milestone and both the committed progress receipt and structured response. Signed roll estimates have their own receipt history and cannot satisfy a milestone. Each finalization or retraction rebinds to the actual case and saved scheduler. A transport interruption after submission stays a failed attempt with its original captures. A skipped slot with an original submission is reported as interrupted even if an older controller did not seal its attempt index.

Use the report's attempt and pair issues next to the descriptive timing tables. It exposes missing arms, failed validation, changed evidence, absolute target misses, cold startup, teardown, actual work differences and warm ranges. The observer summaries include observed RSS, affinity, cadence, headroom, pressure and frequency or thermal signals where available. The scheduler separately records pool headroom after outstanding claims at admitted starts. If a proposed job waits for host memory, the audit records the remaining headroom after active claims and the hypothetical slack if the proposed claim were added. A negative hypothetical slack records a denied admission. Unmeasured whole-tree unused claims leave the claim-adjusted resource gate open. The report retains descriptive observations from completed client pairs while leaving an incomplete or unqualified campaign ineligible. The audit cannot replace independent scientific parity and host review.

## Public regression evidence

The published R B19 reference contains 996 genuine events, 168 provisional signed roll estimates and 168 retractions. Of those retractions, 120 followed changed authorization and 48 followed direct probes. The archived client received complete CG at 1,157.817 s and its structured response at 1,219.806 s. The saved scheduler and parent evidence bind all estimate sources. The archive is a comparison subset, so its missing raw full-run files cannot support a new qualification. Neither it nor the earlier D archives contribute to the new candidate campaign.

```sh
python3 -I -B "$m9/timing/public_replay.py" --git "$GIT"
FW_M9_TEST_GIT="$GIT" python3 -B -m unittest discover -s "$m9/timing" -p 'test_*.py'
```

The tests replay exact archived R observations, the published D preview archive and the archived B06 exclusion. Mocked transport, filesystem and interruption cases verify evidence bindings without starting a service or solver.
