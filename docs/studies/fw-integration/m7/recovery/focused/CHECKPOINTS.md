# Single-arm recovery checkpoints

A checkpoint runs one configuration of one public wing under the signed-roll or pitch sign-control stage. Use a fresh private Linux output directory for every attempt. The runner rejects an existing directory and creates a fresh worker and prerequisite states. It keeps a stopped attempt and its evidence. A later separately approved attempt requires a new directory and keeps its own identities. The runner does not retry or replace earlier attempts. [Focused reservation procedure](README.md), [allocation calibration](STORAGE.md)

## Run an approved arm

Set `WING` to `b06` or `b19`. Set `ARM` to one of `stock-direct-v1`, `stock-direct-v2`, `stock-powered-v2`, `stock-roll-v2` or `stock-reduced-v2`. Use the same reviewed package, calibrated filesystem, timeout, CPU affinity and worker memory across all arms in a comparison. `CASE_TIMEOUT_S` is a required case-window deadline in seconds, up to 5,400. Record preparation, dispatch, cleanup and publication separately from any later timing claims.

After the holder confirms the reservation and the session receives its stage-specific approval, run from the linked M7 worktree in WSL. Supply the original nominal saved-index exchange only for `sign`. Each checkpoint repeats the full input and five-arm plan preflight before admitting the selected arm.

```bash
run_checkpoint() {
  local stage=$1
  local destination=$2
  shift 2
  env -u PYTHONPATH -u LD_PRELOAD -u LD_AUDIT \
    taskset -c "$CPU_MASK" "$RECOVERY_PYTHON" -B \
    docs/studies/fw-integration/m7/recovery/focused/native_check.py "$WING" "$stage" "$destination" \
    --git git.exe --reservation "$LINUX_COMMON/fw-solver-native.lock" --reservation-owner "$OWNER" \
    --avl "$STOCK_AVL" --flow5 "$FLOW5_WORKER" \
    --flow5-library "$FLOW5_IO_LIB" --flow5-library "$FLOW5_CORE_LIB" --flow5-library "$XFOIL_LIB" \
    --model-sha256 "$RECOVERY_MODEL_SHA256" --signed-calibration "$CALIBRATION" \
    --signed-calibration-sha256 "$CALIBRATION_SHA256" \
    --arm "$ARM" --timeout "$CASE_TIMEOUT_S" --execute "$@"
}

```

For an authorized signed-roll checkpoint, use the signed stage.

```bash
run_checkpoint signed "$PRIVATE_SIGNED_ATTEMPT"
```

For an authorized sign-control checkpoint, supply the nominal exchange.

```bash
run_checkpoint sign "$PRIVATE_SIGN_ATTEMPT" --bundle "$NOMINAL_SAVED_INDEX_EXCHANGE"
```

Both stages use the calibrated admission and cleanup controls. Before staging, a checkpoint prices its selected arm at the signed matrix ceiling of 72 roles and 720 AVL starts. It reprices that arm using the exact rebound scope before dispatch.

For the separately approved three-worker configuration, pass both `--workers 3` and `--memory-mib 7168` and use `CPU_MASK=0-7`. The 7,168 MiB total includes the coordinator. Use one math thread per worker. The host and cgroup must support the fixed total. Admission also requires 5,760 MiB currently available for three case reservations and the coordinator. The live pool checks outstanding claims as memory availability changes. Before each native case, the storage gate covers that case, the two other possible in-flight cases at the arm’s maximum case ceiling, and the separate protected disk reserve. The pool readback records the largest observed overlap and memory claims and requires an orderly cleanup. These controls are admission checks. Measure elapsed time separately.

The first authorized attempt can establish the group by leaving the expected hash unset. Review the preflight group in `checkpoint.json`. Supply `--expected-group-sha256 "$VERIFIED_GROUP_SHA256"` for each later arm or repeat. The runner records the comparison and refuses a different group before creating a worker pool. An approved three-worker first arm can be invoked as follows.

```bash
run_checkpoint signed "$PRIVATE_SIGNED_ATTEMPT" --workers 3 --memory-mib 7168
```

As an example, the following command pins the group for a later arm with a separately selected `ARM` and fresh destination.

```bash
run_checkpoint signed "$NEXT_SIGNED_ATTEMPT" --workers 3 --memory-mib 7168 \
  --expected-group-sha256 "$VERIFIED_GROUP_SHA256"
```

The `sign` stage uses the same worker and group-pin flags and additionally requires its original nominal `--bundle`. The full mode remains available for either stage by omitting `--arm`. Full mode retains the five-arm output and its 600-second default per arm, and requires the reviewed storage calibration for both stages. The historical seed route remains separate.

## Retain and compare complete evidence

Keep each output directory intact. Its `scope.json` records the full matched physical closure and per-role ceilings for all five configurations. Its `checkpoint.json` fixes the single selected configuration and timeout before dispatch. The group hash covers the sealed request and mission, exact scope, method fingerprints, installed package and modeling dependencies, frozen inputs, storage calibration, resource policy and study sources. For `sign`, it also covers the authenticated baseline used to select the original pitch residual crossings. A different timeout or bound method environment changes the group.

The attempt ID identifies one directory. The holder digest refers to that attempt’s reservation. The preflight binds the worker’s run ID to `focused-<attempt_id>`. The completed compact record echoes that run ID and the digest of the exact worker mission identity. Keep the native events, worker journals, case objects and cleanup receipts under that arm’s original directory. The runner syncs the retained outputs and their directories before publishing the durable compact marker. On a sync failure it reports the failure and preserves the evidence, including a pending marker if one was written. Treat a run with `failure.txt` or without a durably completed marker as incomplete. A completed checkpoint has the distinct `fw-m7-focused-checkpoint-v1` compact schema and contains no cross-arm verdict. Check it alongside the matching complete arms in a subsequent read-only review. Keep failed attempts available for inspection and explicitly identify the intended completed attempt per arm. Do not combine raw work, replace worker identities or transfer solver state between attempts. These controls establish focused public development evidence. They confer no performance, release or qualification claim.
