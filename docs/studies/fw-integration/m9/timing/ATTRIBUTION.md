# Attribute candidate delivery and storage from sealed evidence

The [B19 attribution](b19/attribution.json) uses the sealed Linux client capture and the audit report, detail inventory and disk stream at `8c98b813`. It reads no official result from D:. The audit had already bound the saved index and scheduler digests to the original receipt. This analysis independently checks the sealed bytes and audit bindings and uses that recorded inventory for exact saved file counts. The same entry point accepts the separate B06 nominal and B19 CPU-only audits once their sealed files are available.

```sh
m9=docs/studies/fw-integration/m9
GIT='/mnt/c/Program Files/Git/cmd/git.exe'
TMPDIR="$DISK_TMP" taskset -c 18 nice -n 19 "$SERVER_PYTHON" -I -B "$m9/timing/attribution.py" \
  "$PRIVATE_B19_CAPTURE" --evidence "$m9/timing/b19" --commit 8c98b813 --git "$GIT" \
  --report-sha256 159ef1981e7ae5e9aa2c26c9789ca75b88a75fe20183199ea77b0701d38bd2ce \
  --disk-sha256 99460b3a3042223db039d306cd17468aa5fa2667d47984fc73999cce9c457322
```

Use `--output` to write a new report. When the evidence directory already holds the original `report.json`, `details.jsonl.gz` and `disk.jsonl.gz`, omit `--commit` and use that directory. Keep the sealed capture private, including the operator plan and original receipts. A failed prefix without audited client timing retains its artifact hashes and byte counts with an explicit missing timeline.

## Reading the intervals

- Client intervals start at ordinary MCP submission. The timestamps for last reap event arrival, last case accounting, committed progress and structured response are direct client observations. The actual process reap occurrence comes from `occurred_elapsed_s` on the last timestamped native finish. Supervisor cleanup notifications and VSM library calls are separate. The tool converts the actual reap to a client-relative interval using causality: the handler starts after submission, and each published service event arrives after emission. The tightest event leaves an 8–14 ms origin region in B19, using a 1 µs rounding allowance. The same-host clock and causal assumptions apply to that region.
- M7's worker-and-cleanup field is a duration measured inside the worker supervision phase. The evidence-staging duration ends before the saver writes its scheduler and result indexes, performs its final recheck and renames the run into place. The post-accounting client interval also includes other work before commitment. The commit-to-response gap measures the two client observations. Server startup precedes submission.
- The response-to-next-controller-boundary interval includes the wrapper's saved-result and scheduler binding work along with any other between-request bookkeeping. The sealed evidence supplies no separate timer for that check or the later offline audit. Neither interval contributes to request delivery time.
- Exact private lengths come from the hash-checked capture files. Exact original public file counts come from the signed audit inventory. The sealed artifacts supply sampled public size increments from scans that match expected cumulative file counts before and after each commit. The report keeps exact public bytes unset. Disk window peaks use scans overlapping the named interval and count fully contained scans separately. The UTC and monotonic origin check tests consistency against the campaign endpoints and leaves the whole disk stream available if the temporal join fails. Combined bytes come from one scan across all monitored groups. Allocation follows filesystem `st_blocks`; physical host storage and short-lived peaks require other observations.

## B19 findings

| Attempt | Last case accounted receipt, s | Saver evidence staging, s | Commit receipt, s | Structured response, s |
| --- | ---: | ---: | ---: | ---: |
| Cold D | 1,739.9 | 2,271.7 | 4,014.9 | 4,021.7 |
| Cold R | 1,174.9 | 1,531.4 | 2,709.2 | 2,713.2 |
| Warm 1 R | 1,150.7 | 1,548.2 | 2,701.8 | 2,705.9 |
| Warm 1 D | 1,750.2 | 2,268.0 | 4,021.5 | 4,026.4 |
| Warm 2 D | 1,762.2 | 2,217.8 | 3,983.2 | 3,988.0 |
| Warm 2 R | 1,170.9 | 1,530.6 | 2,704.5 | 2,709.5 |
| Warm 3 R | 1,158.9 | 1,571.5 | 2,733.5 | 2,738.8 |
| Warm 3 D | 1,754.4 | 2,175.7 | 3,933.3 | 3,938.9 |

Each D run retained 2,795 files and each R run retained 2,056. The sampled logical increase was about 806 MB for D and 560 MB for R. The combined sampled disk peak was 6,359,887,099 logical bytes and 8,024,498,176 reported allocated bytes. The wrapper's next recorded boundary followed each structured response by 0.356–0.435 s.

R published and retracted 180, 180, 168 and 168 signed-roll estimates in order. Each R run retracted 48 for superseding direct evidence. The other retractions followed changed authorization or selection. Each arm finished with 48 direct numerical roll probes. Twelve per arm lacked a qualifying parent for authority, leaving W5 unresolved. Each D/R pair had 32 signed pitch or body-y moment polarity changes across 16 physical cases, with the original full-precision values in the published timing detail. Each pair had 13 warnings per arm and matching selected warning decisions and source IDs. Two numeric warning signatures changed per arm within each pair.

The campaign has eight completed attempts and four observed pairs. Three of those are warm pairs. The audit qualifies zero timing pairs because claim-adjusted headroom is unknown. [M8 independently confirmed the sign failures](https://github.com/M0ooBot/Optimizer/blob/e8d6b67c4fe934ee576ca6fee0fada9cbfa955bb/docs/studies/fw-integration/m8/timed/README.md). These measurements describe the individual attempts and their retained storage.

```sh
python3 -B -m unittest discover -s "$m9/timing" -p 'test_attribution.py'
```
