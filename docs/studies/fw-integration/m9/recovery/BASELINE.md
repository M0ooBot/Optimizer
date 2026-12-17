# C-STORAGE-01 · Public B19 D storage baseline

Replay the complete saved publication from nominal B19 warm 1 D, with the source fixed before inspecting candidate payloads. This is one first-observed offline storage baseline. Preserve the source and the earlier rejected live [publication comparison](../publication/FORENSICS.md).

The sealed [B19 report](../timing/b19/report.json) has SHA-256 `159ef1981e7ae5e9aa2c26c9789ca75b88a75fe20183199ea77b0701d38bd2ce`. Its warm 1 D row binds 2,795 relative file names and raw SHA-256 digests through the canonical inventory digest `c33f02eb3d62c37720e8e2fb1a97d4e3b4519949dbf863b5c74057d2f380f0eb`. The row also binds `result.json` and `scheduler.json` individually. Verify all bytes and names before publication and again after reopen. The separate [sealed detail ledger](../timing/b19/details.jsonl.gz) contains the underlying file-name and digest map. No source file is rewritten.

## Registered operations

| Phase | Boundary |
| --- | --- |
| Preparation | Scan files and check capacity before copying the original publication into fresh private Linux-native scratch. Time the copy, then separately time verification of every prepared file against the seal and restoration of the saver order from the saved index. Record logical bytes and reported allocated tree bytes where available. |
| WSL D: baseline | Use the registered WSL 9p/exFAT destination and a fresh subtree. Stage alongside the final run, copy the input snapshot, write objects and checked Flow5 files, then write the exact scheduler and result indexes and rename the directory. Match the per-file layout and write order of the pinned routine saver as recovered from the saved index. |
| Read, hash and write | Report separate times and byte counts for reading and hashing the prepared payload and writing and closing files. Time the input snapshot `copytree` read/write/close as one operation and time the atomic rename separately. The baseline wall interval starts before creating sibling staging and ends after its cleanup. Copying existing bytes excludes live serialization and the final service recheck. |
| Compression and flush | The baseline adds no compression, archive, explicit flush or `fsync`. Buffered close is included in writes. Close and atomic rename establish the historical publication boundary. Power-loss durability has no measurement in this phase. |
| Reopen | Read and verify the complete renamed tree in-process. Then run fresh-process WSL verification as a separate observation. This registered run includes a separate post-verification `fsync` probe with file and directory syscall times and errors outside the baseline. |
| Receipt | Use the historical MCP commit and response clocks from the pinned B19 attribution. The new wall measurements cover offline storage. They generate no service receipt and make no simulated client timing claim. |

## Invocation

Follow the peer notices and live host reservation procedure in the public recovery plan before the measured run. Use the guarded operator wrapper with the approved local capture and scratch roots. Prepare the marker once before reserving the machine. It identifies the dedicated scratch root and contains one LF-terminated line.

~~~sh
m9=docs/studies/fw-integration/m9
(set -C; printf '%s\n' fw-m9-public-storage-replay-v1 > "$EXFAT_SCRATCH_ROOT/.fw-m9-public-storage-replay")

python3 -I -B "$m9/recovery/operate.py" --common "$COMMON_GIT" bind-holder \
  --owner "$HOLDER_OWNER" --pid "$HOLDER_PID" --start-utc "$HOLDER_START" --output "$HOLDER_BINDING"
python3 -I -B "$m9/recovery/operate.py" --common "$COMMON_GIT" replay \
  --holder "$HOLDER_BINDING" --logs "$REPLAY_LOG_DIR" --backing-root "$WINDOWS_VHDX_VOLUME" \
  --source "$ORIGINAL_RUN" --prepare-root "$LINUX_PREP_ROOT" --scratch-root "$EXFAT_SCRATCH_ROOT"
python3 -I -B "$m9/recovery/operate.py" --common "$COMMON_GIT" verify \
  --holder "$HOLDER_BINDING" --logs "$VERIFY_LOG_DIR" --backing-root "$WINDOWS_VHDX_VOLUME" \
  --published "$REPLAY_RUN" --scratch-root "$EXFAT_SCRATCH_ROOT" --fsync-probe
~~~

The Linux preparation and exFAT scratch roots already exist and must be disjoint and outside Git and the original owning design. The fresh publication appears under the scratch root at `replay-b19-warm-1-d/<design>/runs/<run-id>`. Use that run directory for the fresh-process check and its post-verification synchronization probe within dedicated scratch. Keep the copies and the source paths local. The path-free JSON summary records the original service source revision and wheel hash plus the replay Python and WSL kernel versions. Review it before publication.

This is a single-writer historical visibility control. The operator reserves the host and creates the scratch subtree exclusively. Concurrent publication and destination-stage verification before rename belong to the later integration tests. Filesystem caching is uncontrolled because the Linux preparation copy and hashing warm source reads. One baseline supports no speedup claim. The historical attempt recorded 2,271.253 s from last case accounted to committed progress, with 2,268.041 s measured inside the original saver before writing the indexes, final recheck and rename. Report the historical and replay intervals side by side without subtracting them. [B19 attribution](../timing/ATTRIBUTION.md)

Compare Linux-native staging and consolidated transfer, archives, deduplication and incremental writes on the identical sealed payload. Exercise corruption, cancellation, full storage and interruption. Check readback with the installed MCP client and Plane UI in fresh sessions. Require final durable transfer and installed-client commit and structured response before crediting service delivery. Assess publication against 30 s added initially and 10 s as the stretch. The registered service ceilings remain 90 s for complete CG and 300 s for committed delivery. C-STORAGE-01 gives no delivery or qualification credit. [M7 storage interface](https://github.com/M0ooBot/Optimizer/blob/38b1db92f2db836a5585f66959050f8e99e24347/docs/studies/fw-integration/m7/recovery/INTERFACE.md)

Run the synthetic tests without an original or any solver:

~~~sh
python3 -I -B -m unittest discover -s docs/studies/fw-integration/m9/recovery -p test_replay_storage.py -v
~~~
