# Focused signed-roll stage

Use the registered 48 signed settings and their 24 prerequisite roles on each public wing. Each of the five configurations gets fresh parents. Compare stock-direct-v1 with stock-direct-v2 first. Then compare the powered, roll and combined switches separately against stock-direct-v2. Use the registered physical cases at 8 and 10 m/s, both signs, low, nominal and high pitch, and OFF, LEVEL, FULL and STEADY parents. A projection or a focused partial mission offers no full-screen qualification. [Recovery decisions](../STATUS.md), [pinned focused plan](README.md)

For separately approved one-arm executions of the signed or sign-control stage, use the [checkpoint procedure](CHECKPOINTS.md).

## Before a dispatch window

Both sealed previews independently yield 48 signed settings, 24 prerequisites and these maximum total starts per arm.

| Arm | Maximum AVL starts per wing |
| --- | ---: |
| Stock direct v1 | 720 |
| Stock direct v2 | 720 |
| Stock powered v2 | 594 |
| Stock roll v2 | 720 |
| Stock reduced v2 | 594 |

Budget the exact ceilings of every arm and both retained input copies. Measure allocated bytes from representative same-wing, same-mesh public signed and powered evidence. Supply the largest per-attempt bytes, including the native files and state snapshots, and largest per-case bytes, including dense results and allocated journal and trace overhead. Measure unique files and conservatively charge shared objects to each attempt during admission. Use the larger comparable observation for each category. The helper doubles this estimate and adds a separate 2 GiB host reserve. This budget uses measured sizes and is an admission estimate. Native file sizes have no registered deterministic bound. [Storage admission helper](signed_admission.py)

Before staging, price the registered maximum of 720 starts and 72 cases per arm to check the full planned block.
Once the scope is bound, use its exact ceilings for the remaining checks. Reconcile actual growth and remaining arms between arms. Recheck the host reserve plus the estimated bytes for the whole next case before dispatch and stop when it does not fit. Pass existing wall, worker, CPU, process-tree memory, holder liveness and pin checks too. Keep one worker and one math thread. Record the allocation provenance, estimates, remaining free space and actual bytes in the private run. Keep the existing evidence on an early stop.

Run the signed stage with `--signed-calibration PATH` and `--signed-calibration-sha256 DIGEST` in addition to the [usual focused runner options](README.md). Use the reviewed `fw-m7-signed-storage-calibration-v1` JSON for the same wing and actual output filesystem. It binds the stock AVL digest, 12 chordwise panels, public source digests, measured attempt, case and input bytes, and the Linux device and fragment size. The runner rechecks the filesystem before staging, before each arm and immediately before each native case submission. [Calibration procedure](STORAGE.md)

The private run retains the following storage and cleanup records.

| Record | What it measures or binds |
| --- | --- |
| `signed-admission.json` | Calibration and digest, free bytes before staging, the conservative five-arm estimate at 720 starts per arm and the exact per-arm estimate from the sealed preview. |
| `storage-inputs.json` | Measured staged public inputs and the live frozen worker snapshot, including both roots and nested directory blocks. It records both actual and conservatively charged sizes. |
| Each arm’s `storage-before.json`, case events and `storage-after.json` | Free bytes before the arm and at each case admission, plus measured retained arm allocation after cleanup, including directories and the arm’s logs, objects and projection when available. Shared input allocation is reported separately and alongside the arm. The final measurement excludes its own receipt, later root-level records and transient files removed before measurement. |
| Each arm’s `pool-exit.json` | Holder and coordinator identities, observed pool cleanup, worker memory peaks, failure type and reconciled event counts. The exception recorder runs after pool exit while the attempt journal is still open. |

Actual allocation sums `st_blocks × 512` once per inode and includes directory blocks. The census uses non-following file metadata reads and rejects symlinks, special files and device changes. Conservative sizes apply the calibration’s block floor. Keep measured overruns and any partial or failed arm. The post-cleanup census does not measure peak transient storage. Free-space readings at dispatch are point samples.

The signed runner saves `bound_mission.json` before dispatch. The audit checks it against the sealed mission, verifies the worker package and stock AVL digests, and reopens the staged input bytes against the frozen hashes. Keep the ordinary projections, per-worker journals, raw objects and all receipts. A missing cleanup receipt leaves cleanup unresolved. Verify the holder and any surviving worker groups before releasing the reservation or admitting another arm. The completed-block audit requires observed native reaps.


## Reopen a completed block

Use the standalone audit after all five arms and their journals are closed. It binds the registered roles to the sealed preview and compares the per-case and per-arm native counts with paired start and reap records. For signed cases it verifies dense case hashes and returned native command and lattice objects. It compares the saved coefficients and the actual probe pitch and roll fields with the raw AVL totals file. The native signed rate, pitch setting, matched lift and residual use retained solver observations. The audit treats a finite same-sign endpoint residual pair as a native balance failure even when the parent lacks W5 authority. It labels an inverted interval with zero native starts as analytical and a missing prerequisite or missing travel input as unprobed. Authority, measurement and outcome remain visible independently.

The audit binds every reported roll row and applicable common-travel parent to the rehashed dense observation, including exact reuse. It independently recomputes W4 diagnostic travel from the common parents, reconstructs both stops for each pitch setting, and rebuilds body-X moment at the verified actual CG from the raw coefficients and sealed physical conditions. It checks raw direct control derivatives for the native failure margin. The audit independently ranks each speed, sign and pitch setting for diagnostic and qualified margins. It checks the production speed-and-sign qualified governors and exact ties against the raw case rows. Compare the governing roles, missing authority and changed physical dispositions between arms. For B06, check each of the six historical high-edge LEVEL, FULL and STEADY omissions explicitly. For B19, account for all 48 settings and separately report any retained parent authority gaps. A changed result on a changed trim basis is a matched-role observation. The signed audit does not loosen the separate exact-sign gate for pitch residuals. [Signed audit](audit_signed.py)

```bash
FOCUSED=docs/studies/fw-integration/m7/recovery/focused
nice -n 19 "$SERVER_PYTHON" -B "$FOCUSED/audit_signed.py" "$PRIVATE_B06_SIGNED_RUN" b06 \
  --git git.exe --model-sha256 "$REVIEWED_MODEL_SHA256" > "$PRIVATE_B06_SIGNED_AUDIT"
```

Use a separately approved window for the native run. The full audit requires the signed runner's bound mission output. A historical compact projection or the pinned seed runner cannot supply that proof. This audit is read-only except for its redirected report.
