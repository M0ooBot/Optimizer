# M5 follow-up recovery evidence

WSL2 Linux 6.18.33.2 is the tested routine host. The [M5 worker pool](../../../../../src/planeopt/fw_m5_pool.py) uses Linux CPU affinity, pidfds, process groups and child subreaping. The [comparison lock](../../../../../tools/fw_m5_benchmark.py) uses `flock`. The [application successor service](../../../../../src/planeopt/fw_successor_service.py) explicitly requires Linux supervision. Windows NT 10.0.26300 ran the portable filesystem, scheduler and numerical-budget checks and the Windows native wrapper classification tests. The Windows wrapper uses injected process outcomes in this matrix. Linux is the supported host for the M5 comparison process tree. Bare-metal Linux, other kernels, process escape from the M5 slot group and host failure such as OOM kill of the whole VM remain untested.

| Fault | Evidence and expected boundary |
| --- | --- |
| Cancellation or deadline with overlapping requests | In WSL, one pool completes while a second owns a live `sleep` descendant and an admitted request has work still queued. Closing the first leaves Linux subreaping enabled. Cancelling or expiring the second faults both futures, reaps the descendant, deletes pool scratch, records no successful finish in the failed pool, and restores the original subreaper state. |
| Worker loss | Fresh and retained WSL worker processes exit with code 37 after starting a descendant. The pending job receives the same failure, the orphan PID disappears, pool scratch is removed, and the pool records no successful finish. A separate M1 control kills the supervisor with a detached descendant and checks its independent guardian. |
| Resource pressure | Real WSL workers exercise single-reservation, two-reservation and idle-context-eviction cases. Injected host headroom distinguishes temporary shortage from a request that can never fit. Tests verify the latter fails admission, the former waits, and admitted jobs stay within the measured limits. No system-wide OOM was induced. |
| Stale bindings | Both hosts reject staged M5 completion after an input file, mission, AVL binary or flow5 binary changes. The staged payload is removed. The application successor also rejects a stale parent and a changed mission with the authenticated B19 fixture. |
| Publication failure and competing publisher | Both hosts exercise real staging and independent rename. An injected permission failure at final rename removes the failed stage and leaves the peer commit readable. Injected disk exhaustion and a deadline exactly at the commit check also leave no result or client receipt. WSL covers the comparison-directory lock and the application service's before/after-commit cancellation boundary. |
| Partial evidence and cleanup | An interrupted M5 request keeps pre-fault worker events and writes a partial worker trace when disk permits. If trace writing fails, request cache and process scratch still clear. Both paths leave no result or client receipt. Resume preserves a server result without a receipt under an interrupted label and conditions a replacement warm service before the timed retry. M1/M2 tests cover validated geometry or partial VSM retention through their separate stop-and-save path. |
| Retry accounting and false completion | VSM tests charge failures and Reynolds refresh against the same bounded counter. M5 publication faults reject over-budget AVL, VSM and flow5 reports and substituted duplicate cases. M5 still permits zero automatic AVL retries. Concurrent timing and real process recovery do not establish numerical success for interrupted work. |

The original [stock AVL cutoff and process evidence](../../m5/faults/README.md) stays sealed. The new WSL M5 pool tests start real Python workers and harmless shell subprocesses. The M1 and M2 service fault sweeps use authenticated B19 input files, injected numerical outcomes where needed, and shell fault workers in a Linux filesystem staging tree. The M1 sweep selected 23 tests and passed all 23. The M2 sweep passed all 19. A separate [stock AVL stale-source check](native-stale.json) changed the private intent file after loads, received the expected stale-input error and left the run directory empty. The 39.51-second fault test ran on WSL CPUs 12–14 with a 4 GiB per-process virtual memory limit. The Windows suite passed 66 selected tests with Linux-only tests skipped. The first mounted-checkout service attempts hit startup and publication wait timeouts. The ext4 rerun used the same relevant source and authenticated inputs and passed those assertions. The mounted-checkout results are outside the passing matrix. Python 3.12 warns about forking from a multithreaded process in the direct overlapping-pool tests. There was no deadlock in those runs. The full campaign protocol keeps timed requests sequential.

Run the portable and M5 fault slice from the project environment. Include the repository in `PYTHONPATH` and use a scratch directory with free space. On Windows use `src;.` as the path separator form.

```sh
PYTHONPATH=src:. python -m pytest -q \
  tests/test_fw_m5_pool.py tests/test_fw_m5_publication_faults.py \
  tests/test_fw_m5_schedule.py tests/test_fw_m5_host_telemetry.py \
  tests/test_fw_successor_store.py tests/test_fw_successor_native.py \
  tests/test_fw_successor_vsm.py -k 'not native_b19'
```

On WSL run the application fault tests from a Linux filesystem checkout or source archive. Set `FW_SUCCESSOR_TEST_INPUTS` to the authenticated B19 bundle and include any required solver dependencies in `PYTHONPATH`. The solver-free sweep excludes the real publication and stale-after-native cases. Keep this sweep separate from benchmark timings.

```sh
python -m pytest -q tests/test_fw_successor_service.py \
  tests/test_fw_successor_m2_service.py \
  -k 'not real_publication and not stale_source_after_native_completion'
```

## Campaign load observation

Run `tools.fw_m5_host_telemetry` in another process around the campaign. Use a fresh output file, a fresh readiness marker and the campaign's CPU list. A launcher shell can start the monitor with `--pid "$$"`, wait for the marker and then use `exec` to start the campaign. The pidfd remains tied to that process through exec and wakes the sidecar when it exits, even if killed. A WSL integration test exercises abrupt exit and checks that the log keeps only fixed process-family counts.

The sidecar records UTC and monotonic times, per-CPU non-idle and non-I/O-wait fractions, Linux CPU/memory/I/O pressure and available system RAM. It counts recognizable WSL AVL, flow5 and OpenFOAM processes outside the campaign tree. Its affinity-overlap count indicates contention potential. Processes can share affinity without consuming CPU at the same time. Native Windows load is outside the count. CPU fractions still reflect guest CPU utilization. No process names, paths or arguments are written. The rollup weights CPU interval fractions by overlap with the requested window and reports coverage, available-RAM minimum and peak sampled competitor counts. A short process can begin and end between samples.

```sh
python -m tools.fw_m5_host_telemetry rollup host.jsonl \
  --start 2026-01-01T00:00:00Z --end 2026-01-01T00:01:00Z
```

Use the campaign clock for per-request overlap. The sidecar and client record the same WSL monotonic clock. Roll up completed samples in one pass over the source log with the campaign's `samples.json`. For one request use its `client.json`. Samples without covered monitoring intervals retain empty CPU coverage and zero observed samples.

```sh
python -m tools.fw_m5_host_telemetry rollup "$TELEMETRY_LOG"   --samples "$CAMPAIGN/samples.json" > "$HOST_ROLLUPS"
python -m tools.fw_m5_host_telemetry rollup "$TELEMETRY_LOG"   --client "$CAMPAIGN/warm-3-promoted-stock/client.json"
```
