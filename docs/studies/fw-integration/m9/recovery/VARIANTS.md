# C-STORAGE-02 · Public storage transfer variants

These offline controls start with the verified retained copy from [C-STORAGE-01](BASELINE.md). Its sealed B19 warm 1 D inventory binds all 2,795 files by relative name and exact SHA-256. After the finalizer gate, prepare one verified read-only Linux-native copy. Each method checks that same inventory independently and restores the original loose v1 files on WSL D: 9p/exFAT. This work follows the [M7 storage interface](https://github.com/M0ooBot/Optimizer/blob/38b1db92f2db836a5585f66959050f8e99e24347/docs/studies/fw-integration/m7/recovery/INTERFACE.md) and [M8 scope review](https://github.com/M0ooBot/Optimizer/blob/df5323b468fb8007e2fa9b480a1520fa2d00b4ed/docs/studies/fw-integration/m8/recovery/scope.md).

| Method | Transfer and restore |
| --- | --- |
| `archive` | Encode the whole tree on Linux as one gzip level 1 tar, transfer and verify its SHA-256, then restore the loose files on D:. |
| `chunked` | Use the same encoding in sequential packages of at most 64 MiB of uncompressed payload and 512 members, before tar and gzip framing. Split a larger file across packages and restore it in order. Release each package before encoding the next. |
| `dedup` | Pack one copy of each SHA-256 into an uncompressed tar. After verifying the transfer, restore every relative name, copying duplicate bytes from the verified representative in the hidden destination stage. Report duplicates within this payload. There is no cross-run cache. |
| `incremental` | Copy directly into the hidden destination stage with one active file, 1 MiB copy buffers and no archive. The publication still becomes visible in one directory rename. |

Run `archive`, `chunked`, `dedup` and `incremental` in that order with a single live reservation. The 30-minute scheduling estimate is separate from the cumulative four-hour hard safety limit. The initial capacity admission uses 8 GiB free on D: and 6 GiB free each on guest Linux and the verified Windows VHDX backing volume. After the tiny gate and before any full copy, the preparation process checks capacity again using the allocated size of the prior publication, four retained copies, the largest overlapping transfer package and the 2 GiB reserve. Each arm has separate marked scratch and Linux work roots. The retained run appears beneath its method directory at `variant-b19-warm-1-d-<method>/<design>/runs/<run-id>`. An occupied trial subtree is refused. The source, earlier result and prior captures stay intact.

The path-free JSON records preparation and inventory hashing, encoding, transfer, transfer hashing, restoration, package cleanup, stage verification, pre-rename synchronization, visibility and destination reopen. The archive encoding span includes Linux reads and writes alongside compression. Report logical and allocated tree bytes, package bytes, the admission bound and actual synchronization results. Per-method logical upper bounds count the Linux input, the whole destination tree and both simultaneous copies of the largest possible active package. The block preparation report separately bounds D: logical bytes with all four retained outputs. Directory metadata and the Windows backing mirror are outside these logical bounds. Allocation follows filesystem-reported blocks. The block-wide sampled high-water mark remains unmeasured. Deduplication uses uncompressed packaging, so the comparison with gzip includes both format and the effect of deduplication.

Require exact stage names, sizes and SHA-256 plus successful file and directory `fsync` before rename. The Linux no-replace syscall failed on a fresh D: target. The pinned Windows helper calls `MoveFileExW` with flags 0 in the same exFAT `runs` directory. Its one-byte gate must pass on actual scratch before preparation. The native call and Windows subprocess wall time have separate fields. After rename, sync the relevant directories and reopen every file from the canonical run using new WSL handles. A post-rename failure retains the visible copy with a failed outcome. [Windows capability evidence](WINMOVE.md)

Cancellation observed before the masked native handoff leaves no canonical run. After handoff, the variant completes native receipt checks, synchronization and reopen if it can. The guard allows up to 180 additional seconds of graceful Linux cleanup after stopping dispatch. Keep the holder live if the Windows result is ambiguous, the child has no valid result, or cleanup is unconfirmed. Reconcile the exact private intent file containing the nonce, expected command, stage and target. Independently confirm the Windows helper has exited by PID and start time from the lifecycle journal or, when that row is absent, by its unique nonce and exact executable/command identity. Check and preserve both stage and possible canonical result before releasing. A Linux group cleanup record covers only the Linux process group. The wrapper halts later dispatch on ambiguity and never releases the holder itself.

Both installed-client readbacks remain pending. WSL offline verification supplies no MCP receipt, Plane UI evidence, delivery credit or qualification. The baseline is the historical visibility control. Report clocks from these variants alongside it with the different durability boundaries visible. No real-payload result, throughput claim or selection has been made.

Use the guarded operator entry point once reviewed and authorized. Reserve the registered host with a fresh holder named `C-STORAGE-02`, announce the bounded block and keep the holder terminal open. Point `OLD_SCRATCH` at the marked C-STORAGE-01 scratch root and `ORIGINAL_RUN` at its retained verified copy. Use a dedicated empty Linux preparation root and a separate fresh D: scratch root with only the baseline marker. Use fresh Linux log and binding paths.

~~~sh
m9=docs/studies/fw-integration/m9
python3 -I -B "$m9/recovery/operate.py" --common "$COMMON_GIT" bind-holder \
  --owner C-STORAGE-02 --pid "$HOLDER_PID" --start-utc "$HOLDER_START" --output "$HOLDER_BINDING"
python3 -I -B "$m9/recovery/operate.py" --common "$COMMON_GIT" storage-02 \
  --holder "$HOLDER_BINDING" --logs "$BLOCK_LOGS" --source "$ORIGINAL_RUN" \
  --source-scratch-root "$OLD_SCRATCH" --prepare-root "$LINUX_PREP_ROOT" \
  --scratch-root "$EXFAT_SCRATCH_ROOT" --backing-root "$WINDOWS_VHDX_VOLUME" --timeout 14400
~~~

Run the tests with a tiny disposable fixture in Linux or WSL:

~~~sh
python3 -I -B -m unittest discover -s docs/studies/fw-integration/m9/recovery -p 'test_*.py' -v
~~~

The fixture exercises exact restoration through each method, chunk bounds, corruption, partial writes followed by ENOSPC, cancellation on either side of rename, an interrupted destination reopen, unsupported durability and preservation of an occupied destination.
