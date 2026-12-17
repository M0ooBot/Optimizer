# Focused public native checks

The first block runs B06’s two registered initial LEVEL cases and their exact OFF prerequisites across stock-direct-v1, stock-direct-v2, stock-powered-v2, stock-roll-v2 and stock-reduced-v2. Each arm dispatches from fresh inputs and retains its own OFF states. The roles are warm-high.launch.initial.level, warm-high.launch.initial.off, design-high.launch.initial.level and design-high.launch.initial.off. The registered arm limits are 48, 48, 30, 48 and 30 AVL process starts respectively. [Recovery decision](../STATUS.md) · [Original seed and signed-roll findings](https://github.com/M0ooBot/Optimizer/blob/13a3d8bf6ddfde82a9f7caa6f723bac1bcf53c53/docs/studies/fw-integration/m9/timing/b06/LAUNCH_ROLL.md)

The next blocks use the same five arms. Run each authorized wing and block independently.

| Stage | Scope |
| --- | --- |
| seed | B06’s two LEVEL gaps and their two OFF prerequisites. Inspect both native recovery and W3’s conditional result. |
| signed | All 48 signed launch roles for each wing at 8 and 10 m/s. The four parents are OFF, LEVEL, FULL and STEADY. Each uses both signs and all three pitch settings. Include the fresh common-travel prerequisite closure, including exact OFF observation sources. |
| sign | Reconstruct the distinct 17 B06 or 16 B19 cold-pair roles from the authenticated nominal exchange with the existing baseline replay. Run those matched roles and fresh declared prerequisites. Complete exact-sign parity requires a full screen. |

The harness uses the immutable direct proof in the M9 portable handoff to authenticate each request and preview. It stages the exact B06 fixture at 0cc24c4a122885c07a5ffc4e9c1c4145e2b3c5ae or the B19 frozen baseline archive at a78b47fbd62a3b83396267892227eb41eb526409 through the M7 workflow loaders. It invokes the routine service snapshot, input reader, bindings and planner. It checks every original physical role, declaration gap, resolved mission digest and stock-direct-v1 configuration fingerprint. Both v1 and v2 execute under the pin for the reviewed recovery deployment. The sign stage also authenticates the saved exchange. [M7 fixture loaders](../../../../../../tools/fw_m7_workflow.py) · [B06 portable manifest](https://github.com/M0ooBot/Optimizer/blob/13a3d8bf6ddfde82a9f7caa6f723bac1bcf53c53/docs/studies/fw-integration/m9/timing/b06/handoff/manifest.json) · [B19 portable manifest](https://github.com/M0ooBot/Optimizer/blob/13a3d8bf6ddfde82a9f7caa6f723bac1bcf53c53/docs/studies/fw-integration/m9/timing/b19/handoff/manifest.json)

The study passes the closed scope into the routine’s ready queue and process group pool. The production case worker handles trim, powered prediction, direct verification, roll and evidence capture. Its runtime checks enforce the per-role native limits, fresh-process ledger, prediction limits and roll parent authority. The harness merges settled scoped records and checks the arm’s journal against its evidence. Diagnostic availability is bound to the nominal mission. VSM, Flow5, complete-CG support, full mission decisions, installed-client receipts and timing eligibility require the later registered screens. [Case worker](../../../../../../src/planeopt/fw_successor_runtime_worker.py) · [Ready queue](../../../../../../src/planeopt/fw_m5_schedule.py) · [Native ledger](../../../../../../src/planeopt/fw_successor_runtime.py)

## Operating procedure

1. Confirm the coordinator has the allocated shared-host window. Request an estimate of 20–25 minutes for the five-arm B06 seed block and allow the live holder to extend through valid work and cleanup. The 600-second cutoff per arm bounds a stalled arm independently of the reservation estimate. An arm reaching it retains private partial evidence and blocks subsequent comparisons until reviewed. The five-arm worst-case workload-clock allowance is 50 minutes plus preparation and cleanup. Later blocks need separate estimates from measured seed work and their planned starts.
2. From the Windows-linked M7 worktree, acquire the existing holder in its own persistent interactive terminal. Leave stdin open. Record the owner, host, PID and UTC start locally. Require the printed reserved state and send HELD through the active coordinator. [Shared reservation procedure](../../../../../FW_SOLVER_PUBLIC_RECOVERY.md)

~~~powershell
$common = git rev-parse --path-format=absolute --git-common-dir
if ($LASTEXITCODE -ne 0) { throw 'Cannot locate the shared Git directory' }
$linuxCommon = wsl.exe --exec wslpath -u $common
if ($LASTEXITCODE -ne 0) { throw 'Cannot resolve the shared directory in WSL' }
wsl.exe --exec python3 -B tools/fw_m7_reserve.py $linuxCommon 'A focused B06 seed'
~~~

3. In a second terminal in the same WSL distribution, enter the linked M7 worktree and check the permitted CPU mask, host load, current memory, approved private native Linux space and reviewed runtime paths. Keep the public exchange and original fixtures read-only. The script stages its private input copy and freeze. The coordinator supplies the pinned installed Python, stock AVL path, approved Flow5 worker and three libraries, reviewed recovery package-model SHA-256 and the WSL path for the same main Git common directory. Record the separate wheel or package seal and source revision locally. The stock AVL digest is fixed in the service. This block admits one case worker with one numerical thread, a 1,792 MiB case reservation, 384 MiB coordinator allowance and up to 12,288 MiB total, reduced when the host supplies less. The private destination needs 2 GiB free. The harness retains a PID file descriptor for the holder, rechecks its ownership before each arm, samples worker group memory through the process pool, and stops admitting cases if the holder exits.

~~~sh
taskset -pc $$
free -m
df -hT "$PRIVATE_RUNS"
ps -eo pid,ppid,lstart,pcpu,rss,comm --sort=-pcpu | head -n 16
test -x "$RECOVERY_PYTHON" &&
test -x "$STOCK_AVL" &&
test -x "$FLOW5_WORKER" &&
test -r "$FLOW5_IO_LIB" &&
test -r "$FLOW5_CORE_LIB" &&
test -r "$XFOIL_LIB" &&
test -r "$LINUX_COMMON/fw-solver-native.lock/owner.json"
~~~

4. After those checks and an explicit GO from A, launch the block from that same WSL worktree root. Use a fresh destination under a permission-restricted directory on the private Linux filesystem. Omit the execute flag to run the authenticated input and plan preflight alone. The executable form runs the same preflight before admitting cases. For later authorized blocks, change the wing and stage together. Supply the nominal saved-index bundle only for the sign stage.

~~~sh
FOCUSED_RUN="$PRIVATE_RUNS/b06-seed-$(date -u +%Y%m%dT%H%M%SZ)"
umask 077
env -u PYTHONPATH -u LD_PRELOAD -u LD_AUDIT \
  taskset -c 0-7 "$RECOVERY_PYTHON" -B \
  docs/studies/fw-integration/m7/recovery/focused/native_check.py b06 seed "$FOCUSED_RUN" \
  --git git.exe \
  --reservation "$LINUX_COMMON/fw-solver-native.lock" \
  --reservation-owner 'A focused B06 seed' \
  --avl "$STOCK_AVL" \
  --flow5 "$FLOW5_WORKER" \
  --flow5-library "$FLOW5_IO_LIB" \
  --flow5-library "$FLOW5_CORE_LIB" \
  --flow5-library "$XFOIL_LIB" \
  --model-sha256 "$RECOVERY_MODEL_SHA256" \
  --timeout 600 \
  --execute
~~~

5. Keep the holder through case accounting, native reaps and private evidence closure. Monitor the coordinator PID in binding.json and worker-group identities in the local events.jsonl, worker-events and queue.json. Native process records include process start ticks to distinguish PID reuse. Use an interrupt for an early operator stop and verify each owned process group is gone before release. A missing marker or holder loss requires the established cleanup and abandoned-lock procedure. Compare the recorded starts and reaps, scope, pool admission and memory to the preflight caps. Type release in the original holder. Send RELEASED after the holder prints released. Preserve each failed attempt in its original private directory.

## Evidence and review

Each arm retains the exact deck, command and native output objects captured by the production worker, its attempt journal, logical results, supporting conditions, scope, pool trace and work counts. The snapshot and package, binary, model, declaration and reservation bindings stay local. The final compact projection is saved as compact.json and emits allowlisted physical roles, values and digests. It includes analytical roll stops, native balance failures, missing parent authority, shared travel, signed governors, W3 conditionality and W5 authority. It records requested setpoint, delivered catalog force, installed axis and point, reconstructed thrust force and moment, and pack and channel electrical power. Pitch residual counts the duplicated total body Y once. Exact nonzero crossings, transitions through zero, unavailable observations, support changes and largest matched deltas retain their original precision. W9 stays open in the bound uncut installation pending actual CAD checks. Review the compact output before putting it in a public report.

The light checks authenticate the two portable previews and exercise scope closure, role matching, signed zero and missing distinctions, independent thrust and power reconstruction, roll classification and path filtering. Run them from the worktree root. On WSL with Windows-linked Git metadata, set FW_FOCUSED_TEST_GIT to git.exe if Git discovery needs an override.

~~~sh
python -B -m unittest discover -s docs/studies/fw-integration/m7/recovery/focused -p test_focused.py -v
~~~
