# Read independent focused checkpoints

Use this offline reader after the focused worker has exited and the coordinator has approved a read window. Supply the group digest recorded independently at admission and the reviewed installed model digest. Use the wing and stage requested at admission. Each distinct arm uses its own private checkpoint directory. The same command can inspect a subset while other arms are pending and reports each authenticated arm’s roles and discrepancies. [Focused procedure](README.md) [Signed matrix checks](SIGNED.md)

~~~sh
umask 077
summary=$(mktemp "$PRIVATE_RUNS/checkpoint-audit.XXXXXXXX")
python3 -B docs/studies/fw-integration/m7/recovery/focused/audit_checkpoints.py \
  "$WING" "$STAGE" --git "$GIT" --group-sha256 "$GROUP_SHA256" --model-sha256 "$MODEL_SHA256" \
  --calibration "$CALIBRATION" \
  "$DIRECT_V1" "$DIRECT_V2" "$POWERED_V2" "$ROLL_V2" "$REDUCED_V2" > "$summary"
~~~

An incomplete or rejected group returns exit status 2. Its safe report retains the supplied attempt ordinals, authenticated arms, missing arms and rejection reasons. The verifier reads the original artifacts in place. Keep all checkpoint roots, including failed and duplicate attempts, under private custody. A duplicate configuration blocks comparison. The coordinator can register a fresh comparison group if further work is warranted.

The reader checks the operator-pinned group, equal work timeout, exact sealed mission and input snapshot, reviewed worker and configuration fingerprints, and completion and cleanup records. It requires the approved three-worker, 7,168 MiB profile with CPUs 0 through 7 and one math thread per worker. The pool receipt must show three distinct spawned slots. The reader reconciles the required pool readback with the execution trace for used slots, peak queue-job overlap, reserved memory and native worker lineage. The retained worker run ID must be derived from its own pre-dispatch attempt ID and incorporated in the verified worker identity. It matches solver starts and reaps to relative content-addressed evidence and checks that every captured object has a reference. Raw-only attempts and native failures have separate entries. [Checkpoint reader](audit_checkpoints.py)

Supply the approved calibration file to verify its exact bytes. Without that argument the stored calibration is accepted only if its canonical JSON and final LF reproduce the pinned digest. The reader checks the conservative pre-staging estimate, selected-arm scope and caps, input and arm allocation receipts, and the protected reserve before and after execution. Each recorded case admission must precede or coincide with its pool submission. It must cover that role's exact cap and the largest permitted case in each other worker slot. The reader checks recorded values and arithmetic. A new capacity claim requires a fresh admission measurement.

The signed stage reconstructs the registered 48 settings and their prerequisite closure from the sealed preview and uses the signed matrix auditor for physical outcomes and authority-qualified governors. The sign stage uses the sealed historical 17 B06 or 16 B19 crossing roles, with prerequisites and work limits derived from the sealed nominal direct and reduced previews. It checks each selected returned attempt against the raw pitch balance and keeps unavailable and rejected numerical roles explicit. Pitch residual is counted once across its body-Y alias. [Historical replay](../REPLAY.md)

Comparison starts after all five checkpoint arms authenticate. The report lists all accounted roles and the subset with comparable numerical evidence in every arm. The signed comparison requires the same measurement basis and outcome across the five margins. A balanced travel margin and the equivalent extra command from a native balance failure retain their categorical difference. Their numerical delta is unavailable. W5 authority limitations stay visible wherever diagnostic margins can be compared. The sign comparison uses roles with verified selected measurements in every arm and reports roles excluded for missing or rejected evidence. It distinguishes a nonzero sign reversal from a transition to or from exact zero. These observations cover the checkpoint scope. Method qualification and delivery timing use their registered procedures.
