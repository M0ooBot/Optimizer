# Paired synthetic capture control

The synthetic replay isolates M1 storage publication from solver, service and aircraft timing. Two fresh Python hosts received the same fixed payload and input snapshot. Each produced one cold publication, followed by three warm requests in the original alternating order. The reported publication timings include Python allocation tracking in both arms. The startup interval includes fixture construction. Subsequent reads are measured separately from publication. Cold refers to the first publication in a fresh host with normal file caching. [Measurements](synthetic-pairs.json)

| Request | Capture | Publication (ms) | Staging (ms) | Peak Python allocation during publication (bytes) | Evidence (bytes) |
|---|---|---:|---:|---:|---:|
| Cold | On | 856.748 | 854.345 | 482,927 | 510,281 |
| Cold | Off | 1.933 | 1.628 | 51,294 | 1,190 |
| Warm 1 | On | 875.747 | 873.256 | 468,044 | 510,283 |
| Warm 1 | Off | 1.641 | 1.338 | 48,697 | 1,192 |
| Warm 2 | Off | 1.580 | 1.271 | 44,825 | 1,192 |
| Warm 2 | On | 846.992 | 844.182 | 462,780 | 510,283 |
| Warm 3 | On | 842.198 | 839.476 | 462,756 | 510,283 |
| Warm 3 | Off | 2.260 | 1.959 | 44,801 | 1,191 |

The warm paired median was +845.4 ms for publication, +842.9 ms for staging and +509,091 bytes of evidence. The captured index and objects are counted separately, with 459,427 compressed object bytes in each capture. All eight runs copied the same 102-byte input snapshot and recovered identical saved numerical summaries and attempt identities. Capture-off finished with an inconclusive control index, zero objects and explicit unrequested evidence gaps.

Each capture retained an initial attempt and a distinct retry, with 8,193 rows per attempt. The shared consumer reused the retry's 129 compressed object hashes. The store held 258 unique objects across 387 references. Sequential inspection recovered all 8,193 rows of the shared series in exact order across 129 pages. The 1.2 N outlier at strip 38 remained visible. First and final page probes each opened exactly the index and the selected object. On warm runs, the first page read 52,626 bytes and returned 64 rows in a median of 0.55–0.59 ms across the individual runs. The short final page returned one row from 51,077 bytes. The full ordered verification passes took 89.4–102.3 ms. Probe memory peaked at about 8.61 MB of traced Python allocation.

The control used WSL2 on logical CPU 19, one math thread and Python 3.12.14. The largest observed host high-water RSS was 68,136 KiB. Neither arm launched subprocesses during storage or reads. Entry-point profiling on the separate instrumented page probes observed zero solver calls. The timing loops used the process guard without entry-point profiling. Fixture attempt counts represent the saved synthetic cases. The paired command launched the two Python hosts only. The [real B19 timing report](README.md) remains the authority for the one-case native campaign.

The replay also checks exact full solver telemetry, worker resource fields and common phase timings against the saved B19 indexes. Committed service publication and elapsed time remain service-reply fields. Client receipts and sampler counters come from the trace. All eight shipped B19 samples passed the stronger validation. The cold-off mutation controls rejected `native_s=0` and `evidence_staging_s=100` before reading the captured pages.

## Reproduce

Use the repository environment and a separate WSL temporary directory. The JSON retains every timing, all object counts, the page probes and the implementation hashes. Its SHA-256 is `ea29de43606fa594f4262407be8e1115bfb5216d68d5fdbd36bcfd2a28eb6f4a`.

~~~sh
export TMPDIR="$HOME/fw-m6-local/tmp"
export PYTHONPATH=src:.
export OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export BLIS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 NUMEXPR_NUM_THREADS=1
taskset -c 19 python -m tools.fw_m6_cost synthetic-paired > synthetic-pairs-local.json
taskset -c 19 python -m pytest -q tests/test_fw_m6_cost.py
~~~
