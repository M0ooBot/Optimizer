# B06 trial Linux operation guard

Use `guard.py` from A's M7 worktree to run one reviewed operation in WSL. The executable and its arguments still come from the trial handoff. Use the installed program, executable paths and data-bearing environment from the reviewed operation. A controls the common reservation, host admission, deployment checks and final disposition. The scope includes the application, its workers, writers and any browser or monitor it starts. Keep independent host verification outside that scope. [Bounded trial and admissions](../SCOPE.md)

Before starting the command, retain A's verified WSL registration, VHDX attribution and independent Windows backing-volume capacity. `BACKING` points to the ordinary WSL mount for that same volume. This guard also reads backing free space through the Linux mount. `WORK` is the absolute, existing private ext4 working directory without a source checkout. `GUARD_OUT` is a fresh absolute output directory on the same ext4 mount with an existing parent. Use a fresh ext4 `SCRATCH` directory per operation. Preserve the verified `COMMON`, `OWNER`, `HOLDER_PID` and `HOLDER_START_TICKS` for the already held reservation. Read the original start field from `/proc/<holder PID>/stat` and corroborate it with the attached reservation start and marker. `CLAIM_MIB` is the reviewed phase worker reservation, at most 8,960 MiB. Choose `PHASE_SECONDS` from the approved bound for that operation with cleanup time. Use `ARGV` as a Bash array containing the fixed absolute executable and its exact argument list. Record the operation, bindings and command before the launch. Set `GUARD` to the absolute path to `guard.py`.

```bash
UNIT="fw-b06-$(tr -d - < /proc/sys/kernel/random/uuid).service"
if /usr/bin/systemd-run --user --wait --pipe --collect --expand-environment=no \
    --unit="$UNIT" --service-type=exec \
    --property=Delegate=no --property=Restart=no --property=KillMode=process --property=UMask=0077 \
    --property=CPUQuota=800% --property=MemoryMax=12884901888 --property=MemorySwapMax=0 \
    --setenv=TMPDIR="$SCRATCH" \
    --setenv=OMP_NUM_THREADS=1 --setenv=OPENBLAS_NUM_THREADS=1 --setenv=MKL_NUM_THREADS=1 \
    --setenv=NUMBA_NUM_THREADS=1 --setenv=BLIS_NUM_THREADS=1 --setenv=VECLIB_MAXIMUM_THREADS=1 \
    --setenv=NUMEXPR_NUM_THREADS=1 \
    /usr/bin/taskset -c 0-7 /usr/bin/python3 -I -B -S "$GUARD" run \
      --unit "$UNIT" --common "$COMMON" --owner "$OWNER" --holder-pid "$HOLDER_PID" \
      --holder-start-ticks "$HOLDER_START_TICKS" --claim-mib "$CLAIM_MIB" --window-s "$PHASE_SECONDS" \
      --work "$WORK" --backing "$BACKING" --output "$GUARD_OUT" -- "${ARGV[@]}"
then
  UNIT_WAIT=0
else
  UNIT_WAIT=$?
fi
printf '%s\n' "$UNIT_WAIT" > "$GUARD_OUT/original-unit-wait.txt"
```

`systemd-run --wait` returns the actual attached invocation's status. Preserve its original output, `original-unit-wait.txt`, and the installed client's receipt and logs. For runtime comparison use the installed client's submission-to-receipt clock. Keep the surrounding guard and closure clocks separately. If required, check installed code origins, effective math limits, worker count and argument forwarding in the application evidence.

For the separately approved package build, use `--property=CPUQuota=100%` on `systemd-run` together with `--cpu-quota 1` on `guard.py`. The same CPUs 0–7 and inherited affinity filter apply. The guard checks the actual leaf `cpu.max` and matches its ancestor quota chain at each sample. The routine and reader commands use the default eight-CPU quota.

For a reviewed cooperative cancellation, issue `/usr/bin/systemctl --user kill --kill-whom=main --signal=SIGINT "$UNIT"` from a second attached WSL shell after verifying the exact live invocation and main PID against the guard. The guard checks and targets only its original application pidfd with SIGINT. Check the installed client and saved tree for cancellation, any raced commit, and publication behavior. If a job exceeds its operation window or fails a live gate, the guard requests cooperative cancellation once and continues to observe orderly exit. Retain the partial evidence. A owns adjudication if a process survives. Preserve the holder and stop further admissions until cleanup is established.

After the original attached wait, A independently checks the absence of the original cgroup and recorded PID/start generations in a new attached WSL process, while the same holder remains live.

```sh
/usr/bin/python3 -I -B -S "$GUARD" verify-closure --common "$COMMON" --owner "$OWNER" \
  --output "$GUARD_OUT" --unit-wait "$UNIT_WAIT"
```

`closure.json` binds the exact terminal receipt and original wait. A clear tree can accompany a failed or held operation. Require the operation and applicable evidence to pass before relying on the result. Missing receipts or unresolved survivors require an independent cleanup check before releasing the holder. The guard records sampled generation, ancestry, membership and resource observations. The hard resource controls and affinity filter apply inside the original delegated user-service cgroup. The sampled checks leave between-sample migration and short-lived identities that disappeared before identification unresolved. Keep unrelated same-user service management out of the live interval. This guard has offline controls and needs the separate disposable live admission and cancellation check before trial use.

Run the synthetic offline controls with `python3 -B -m unittest discover -s docs/studies/fw-integration/m7/recovery/b06-trial/operator -p 'test_guard.py'` from the M7 worktree.

## Private creation mask control

After A grants a separate disposable control, use the guarded launch above with fresh `GUARD_OUT` and `SCRATCH` paths and an unused absolute `MASK_OUTPUT` under a disjoint writable ext4 directory. Use `CLAIM_MIB=128` and `PHASE_SECONDS=75` for the standard-library child. This command checks the inherited mask without setting it, then verifies directory and file creation modes. It exercises no installed client, solver or result tree.

```bash
mask_probe='import json, stat, sys
from pathlib import Path

value, = [line.split()[1] for line in Path("/proc/self/status").read_text().splitlines() if line.startswith("Umask:")]
if value != "0077":
    raise SystemExit(f"Expected inherited umask 0077, observed {value!r}")
directory = Path(sys.argv[1])
directory.mkdir()
file = directory / "created-file"
with file.open("x", encoding="utf-8") as stream:
    stream.write("umask check\n")
directory_mode = stat.S_IMODE(directory.stat().st_mode)
file_mode = stat.S_IMODE(file.stat().st_mode)
if (directory_mode, file_mode) != (0o700, 0o600):
    raise SystemExit(f"Unexpected created modes: {directory_mode:04o} and {file_mode:04o}")
print(json.dumps(dict(umask=value, directory_mode=f"{directory_mode:04o}", file_mode=f"{file_mode:04o}")), flush=True)'
ARGV=(/usr/bin/python3 -I -B -S -c "$mask_probe" "$MASK_OUTPUT")
```

Retain the observation and original wait, then check the guard closure independently. This control is pending live approval. The received `0077`, `0700` and `0600` prove the configured mask was inherited by the disposable child and effective at creation. Use the same property for the refreshed installed preview, the cancellation control and compared evaluations.

## Disposable live checks

Use the guarded launch above for each smoke check with separately chosen output, scratch and invocation identities. The only child is the Python [smoke program](smoke_child.py). It imports only the standard library and checks that the requested affinity is inherited and that setting even the same affinity is denied. `SMOKE` is its absolute path.

```bash
CLAIM_MIB=128
PHASE_SECONDS=75
ARGV=(/usr/bin/python3 -I -B -S "$SMOKE" identity)
```

Expect stdout `state=ready` with the original operation PID/start, the same cgroup as the guard, CPUs 0–7 and `setter=denied`. The original child returns zero and the external closure check clears. For the second check use independent paths, then repeat the same guarded launch with the following command.

```bash
ARGV=(/usr/bin/python3 -I -B -S "$SMOKE" cancel)
```

Once the `ready` message appears, verify the unit's invocation and main PID and send SIGINT to the guard main as described above. The smoke program waits at most 45 seconds. Require its `cancelled` observation, PID-bound `cooperative_cancel` with `sent=true`, original child return code 130, the original attached service wait returning 1, and separate verified closure. The guard's `hold` records the expected operator request. This check exercises the gate, pidfd and signal path without proving the installed client's cancellation or saved-result behavior. The approved installed disposable cancellation check is still required before mission dispatch.

The [cancellation smoke controller](cancel_smoke.py) can run this one control with the exact holder fields, backing mount and a fresh ext4 `--output`. It binds the ready child to the admitted guard using the original `systemd-run` announcement, entry and GO records and live user-manager properties. It signals the main guard by its original pidfd and always keeps the attached `systemd-run` wait, including when a readiness or identity check fails.

## Guarded light-export replay

Use the example's verified input tree, its one change to the copied parameter file at `EDITED_PARAMETERS`, and the pinned exporter checkouts in the [example instructions](../example/README.md#export-the-one-parameter-edit). Use a fresh `REPLAY_OUT` outside the example and checkout trees. `REPLAY` is the absolute path to [export_replay.py](export_replay.py). Set `WB_PYTHON` to the reviewed Wing Builder venv Python so CAD and workbook dependencies resolve there. Use a phase resource ceiling reviewed by A for geometry, local logs and cleanup.

```bash
ARGV=("$WB_PYTHON" -I -B "$REPLAY" --example "$EXAMPLE" --builder "$WING_BUILDER"
      --converter "$CONVERTER" --edited-parameters "$EDITED_PARAMETERS" --output "$REPLAY_OUT")
```

Use the separate guarded launch and closure above. Inspect `audit.json`, the generated revision sources and the byte checks for the two `delivery` folders. Preserve the reference tree. If a generated manifest differs even with matching section bytes, retain the full generated delivery, identify the changed binding and withhold the exact replay claim. Only confirmed revisions enter the installed preview.
