# M9 process-tree resource sampling

The optional Linux observer records client and server descendants during a public M9 trial. It runs as a sibling of the ordinary transport wrapper and has no service hooks. It sends no MCP requests and changes no worker, math-thread or admission settings. The original M5 host observer measures pressure and competing process families. The M5 pool measures its own retained workers. This observer adds the request wrapper and its visible process tree.

## Capture and match a request interval

Start the observer as a sibling once the wrapper PID is known, before sending the first timed request. Repeat the root argument for a separately launched server that lies outside the wrapper tree. Passing `PID:START_TICKS` compares the supplied process start time against Linux at attachment. Passing only the PID binds the then-observed identity. Grant the observer an unused CPU if the trial permits one and retain its affinity in the header.

```sh
study=docs/studies/fw-integration/m9/resources
python3 -B "$study/sample.py" capture --root "$client_pid" --output "$resource_log"
python3 -B "$study/sample.py" summarize "$resource_log" --from-ns "$submitted_monotonic_ns" --to-ns "$received_monotonic_ns"
```

The summary uses samples fully inside the specified interval in the same Linux monotonic clock domain as the wrapper. Use wrapper startup and cleanup boundaries to review those stages separately. A sample records its acquisition interval, scheduled time, start-to-start gap and skipped cadence slots. The window summary reports the gaps before the first and after the last fully contained sample. The observer ends when tracked processes disappear in a complete scan or when stopped by SIGINT or SIGTERM. Reparented descendants observed earlier remain tracked for cleanup. Detached processes missed before observation and processes between snapshots can escape sampling. An incomplete last line leaves the complete capture prefix available for audit.

Each sample counts a PID and Linux start time at most once, including nested roots. The observer checks start time and parent linkage around each process detail read. It records process identity, the verified parent PID, RSS and CPU affinity ranges. It stores no process names, paths, command lines or environment. It records separately the Linux host's available memory, CPU, memory and I/O pressure, and available CPU frequency and thermal readings. Missing readings stay null. An ambiguous tree scan, unreadable RSS or missing root leaves the aggregate RSS and derived budget headroom unknown. The sample still retains the sum of the RSS values it could verify.

## Budget and claims

The default request budget is 12,288 MiB. Two measures remain distinct. RSS headroom subtracts the aggregate process RSS from the budget. Claim-adjusted headroom additionally subtracts authoritative **unused** reservations. Per-process RSS can count shared pages more than once. A sampled peak can miss short-lived growth.

Without a claims feed, claim-adjusted headroom stays unknown. An optional `--unused-claims` file must describe the aggregate unused portion of nonoverlapping active claims for the exact observed roots, in the same monotonic clock domain. The roots use ascending PID order. Supply the residual separately from RSS, allocated budgets or host available memory. A producer can atomically replace its own feed file. Incomplete, stale, future-dated, mismatched or unreadable data stays unknown. The default maximum age is one second and can be set with `--claim-max-age`.

```json
{
  "schema": "fw-m9-unused-claims-v1",
  "roots": [{"pid": 42000, "start_ticks": 100000}],
  "complete": true,
  "monotonic_ns": 1005000000000,
  "unused_claims_mib": 256
}
```

These files provide sampled resource evidence for a paired trial. Linux host available memory can exceed headroom inside a narrower workload cgroup. Effective memory admission and any six-worker experiment require separate review. Tests construct synthetic procfs and sysfs directories on Windows and run without opening any live process.

```powershell
python -B -m unittest discover -s docs/studies/fw-integration/m9/resources -p 'test_*.py' -v
```
