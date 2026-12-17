# Focused signed-roll stage

Use the registered 48 signed settings and their 24 prerequisite roles on each public wing. Each of the five configurations gets fresh parents. Compare stock-direct-v1 with stock-direct-v2 first. Then compare the powered, roll and combined switches separately against stock-direct-v2. Use the registered physical cases at 8 and 10 m/s, both signs, low, nominal and high pitch, and OFF, LEVEL, FULL and STEADY parents. A projection or a focused partial mission offers no full-screen qualification. [Recovery decisions](../STATUS.md), [pinned focused plan](README.md)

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

After the seed stage is closed, integrate the new helper into the signed runner. Register the PID file descriptor and record the holder and local coordinator identity before creating its pool. Place the pool context and its exception recorder inside the open attempt journal. The recorder drains the journal after pool exit, writes a durable private receipt for both normal and exceptional exits, and distinguishes a verified pool exit from a failure before cleanup could be demonstrated. Treat missing cleanup evidence as unresolved. Verify the holder and any surviving worker groups separately before releasing the reservation or admitting another arm. Apply the signed runner integration after the seed block closes. The executing signed stage requires `--signed-calibration PATH` and `--signed-calibration-sha256 DIGEST` in addition to the [usual focused runner options](README.md). The calibration JSON uses schema `fw-m7-signed-storage-calibration-v1` and contains `wing`, `avl_sha256`, `chordwise_panels` equal to 12, a nonempty array `source_sha256` of reviewed public evidence digests, and measured `largest_attempt_bytes`, `largest_case_bytes` and `input_bytes`. The signed runner must also save the complete canonical bound mission as `bound_mission.json` before dispatch. The audit checks its digest against the sealed preview. The bound mission supplies the signed mechanical stops and pitch band. The audit checks the worker package and stock executable digests and reopens the staged inputs against the frozen file and catalog hashes. Record admission budgets and cleanup receipts locally. Preserve the ordinary arm projections, event ledger, per-worker journals, durable `pool-exit.json` receipts and raw objects. A failed or interrupted block still needs cleanup evidence. The completed-block audit does not treat supervisor accounting as an observed native reap.

## Reopen a completed block

Use the standalone audit after all five arms and their journals are closed. It binds the registered roles to the sealed preview and compares the per-case and per-arm native counts with paired start and reap records. For signed cases it verifies dense case hashes and returned native command and lattice objects. It compares the saved coefficients and the actual probe pitch and roll fields with the raw AVL totals file. The native signed rate, pitch setting, matched lift and residual use retained solver observations. The audit treats a finite same-sign endpoint residual pair as a native balance failure even when the parent lacks W5 authority. It labels an inverted interval with zero native starts as analytical and a missing prerequisite or missing travel input as unprobed. Authority, measurement and outcome remain visible independently.

The audit binds every reported roll row and applicable common-travel parent to the rehashed dense observation, including exact reuse. It independently recomputes W4 diagnostic travel from the common parents, reconstructs both stops for each pitch setting, and rebuilds body-X moment at the verified actual CG from the raw coefficients and sealed physical conditions. It checks raw direct control derivatives for the native failure margin. The audit independently ranks each speed, sign and pitch setting for diagnostic and qualified margins. It checks the production speed-and-sign qualified governors and exact ties against the raw case rows. Compare the governing roles, missing authority and changed physical dispositions between arms. For B06, check each of the six historical high-edge LEVEL, FULL and STEADY omissions explicitly. For B19, account for all 48 settings and separately report any retained parent authority gaps. A changed result on a changed trim basis is a matched-role observation. The signed audit does not loosen the separate exact-sign gate for pitch residuals. [Signed audit](audit_signed.py)

```bash
FOCUSED=docs/studies/fw-integration/m7/recovery/focused
nice -n 19 "$SERVER_PYTHON" -B "$FOCUSED/audit_signed.py" "$PRIVATE_B06_SIGNED_RUN" b06 \
  --git git.exe --model-sha256 "$REVIEWED_MODEL_SHA256" > "$PRIVATE_B06_SIGNED_AUDIT"
```

Use a separately approved window for the native run. The full audit requires the new signed runner's bound mission output. A historical compact projection or the pinned seed runner cannot supply that proof. This audit is read-only except for its redirected report.
