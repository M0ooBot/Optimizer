# Ordinary stock CANDIDATE campaigns

Use the exact M7 CANDIDATE wheel from `3f273682a0148bfa5d7cb1e445b33dde3f928593`. Both arms use the normal installed MCP server, stock AVL and the static scheduler. Arm `d` requests `stock-direct-v1`. Arm `r` enables and requests `stock-reduced-v1`. The reviewed D and R plans have their own dependencies, case operations and work bounds. Preserve each as captured. [M7 CANDIDATE](https://github.com/M0ooBot/Optimizer/tree/3f273682a0148bfa5d7cb1e445b33dde3f928593/docs/studies/fw-integration/m7/candidate)

| Plan | Attempts in order | Controller affinity | Admitted slots and workers |
| --- | --- | --- | --- |
| Nominal B19 | D R, R D, D R, R D | 0–7 | 8 slots, 5 workers |
| Nominal B06 | R D, D R, R D, D R | 0–7 | 8 slots, 5 workers |
| Constrained B19 | D R | 14–17 | 2 slots, 2 workers |

Run each plan separately. The first pair is cold. The nominal runs retain exactly one server per arm for three warm pairs after their cold pair. The controller serializes requests. All plans use one math thread and 12,288 MiB admission. The constrained B19 plan controls CPU use and remains outside performance comparisons. The 14,400 s transport timeout leaves the ordinary request without a mission deadline.

## Prepare and launch

Use fresh public design and catalog folders on the reviewed D: 9p/exFAT mount for each arm. Keep the wheel, solvers, private plan, temporary files, resource stream and wrapper output on WSL Linux storage. The server writes scratch beneath the private wrapper output and publishes each ordinary saved run beneath the owning public design's `runs` directory. Before the campaign, reserve at least 2 GiB per planned attempt on D: and 2 GiB available both for the WSL scratch filesystem and on Windows C:. The controller also checks that each next attempt has 2 GiB available in each location. These are operator floors. The previous B19 evidence provides an approximate storage floor, and no measurement established peak scratch.

Generate both fresh nominal or constrained previews through the installed wheel and prepare the reviewed plan using the [CANDIDATE preflight](../candidate/README.md). Run its solver-free deployment verification separately before each live campaign and retain the reviewed report with the plan digest. Confirm physical affinity, admitted memory, exclusive reservation, storage and the source artifacts before launching. Start each separate campaign with fresh output and observer paths that share a private WSL-hosted parent.

```sh
study=docs/studies/fw-integration/m9
TMPDIR="$DISK_TMP" "$SERVER_PYTHON" -I -B "$study/transport/launch_candidate.py" \
  "$PLAN" "$NEW_CAPTURE" --expected-plan-sha256 "$REVIEWED_PLAN_SHA256" \
  --disk-tmp "$DISK_TMP" --observer-cpu "$OBSERVER_CPU" --samples "$PRIVATE_RESOURCE_SAMPLES"
```

Run the supervisor with access to the approved controller CPUs and the separate observer CPU. It pins both processes, validates a complete first sample for the exact controller PID and affinity, then transfers the observer's Linux process descriptor to release the candidate controller. The controller checks observer liveness, available disk and effective host memory admission immediately before each submission. The server's ordinary `plan_ready` fingerprint and returned resource policy must match the reviewed preview. A change, an incomplete result, transport failure or failed saved publication ends subsequent submissions. The controller records the remaining slots and closes retained servers. Confirm full process absence and resource coverage after shutdown.

## Evidence

Keep `operator-plan.json`, `boundaries.jsonl`, `capture-index.json`, the resource stream, each server log, and each attempt's frozen request and preview, raw MCP progress payload text, monotonic receipt frames, and returned structured result private. The local D: saved indexes can also contain operator paths. Server startup, ordinary client submission, progress arrival, committed event receipt, structured result arrival, and teardown have separate records. The client timestamps arrival before serializing the decoded MCP reply. The post-receipt verification retains the saved result and scheduler hashes without copying them to WSL storage. No capture index by itself qualifies a timing claim.

Use the independent disk sampler if comparing storage or planning a later reservation. Provide both known `server-*/tmp` trees, the private capture root, and each owning public design's `runs` directory. The directories may be created later by the controller. Launch this sibling on a separate low-priority CPU before submission and interrupt it after server cleanup so it writes the observed peaks.

```sh
TMPDIR="$DISK_TMP" taskset -c "$DISK_OBSERVER_CPU" nice -n 19 "$SERVER_PYTHON" -I -B \
  "$study/resources/disk_usage.py" --interval 30 --capture "$NEW_CAPTURE" \
  --scratch "$NEW_CAPTURE/$WORKLOAD/server-d/tmp" --scratch "$NEW_CAPTURE/$WORKLOAD/server-r/tmp" \
  --publication "$PUBLIC_D_RUNS" --publication "$PUBLIC_R_RUNS" --output "$PRIVATE_DISK_SAMPLES"
```

The sampler performs metadata-only scans and writes byte totals with monotonic sample windows. It reports scratch, retained private capture, temporary publication staging and retained public runs separately. Combined bytes are the sum within one scan, so its observed peak differs from the sum of the four independent peaks. A scan takes time and can miss transient files between samples or encounter a publication rename. Allocation uses the filesystem's reported `st_blocks` and does not measure physical Windows VHD growth or underlying filesystem compression. Completed public runs are treated as immutable and cached after a clean scan until their saved index changes. Keep sampler activity, incomplete scans and sibling resource observations with the campaign evidence.
