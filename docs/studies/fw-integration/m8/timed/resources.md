# B19 timed receipt and capacity replay

The eight sealed nominal B19 receipts all report completed client responses. Every complete-CG delivery missed 90 s and every final structured response missed 300 s. In the three warm pairs, R’s median paired time was 32.36% lower for complete CG and 32.06% lower for the final response. All three pairs remain descriptive because the observer recorded zero samples with whole-tree claim-adjusted headroom.

## Client clock and work

| Receipt in execution order | Complete CG (s) | Final response (s) | Response after commit event (s) | Provisional roll estimate versions |
| --- | ---: | ---: | ---: | ---: |
| Cold D | 1,617.739 | 4,021.669 | 6.752 | 0 |
| Cold R | 1,126.310 | 2,713.185 | 3.961 | 180 |
| Warm 1 R | 1,130.475 | 2,705.928 | 4.097 | 180 |
| Warm 1 D | 1,652.903 | 4,026.402 | 4.902 | 0 |
| Warm 2 D | 1,660.137 | 3,988.049 | 4.820 | 0 |
| Warm 2 R | 1,122.855 | 2,709.493 | 5.026 | 168 |
| Warm 3 R | 1,109.512 | 2,738.753 | 5.290 | 168 |
| Warm 3 D | 1,646.731 | 3,938.938 | 5.621 | 0 |

Each complete-CG observation binds all 33 grid and cruise source cases and follows the provisional observation and its replacement retraction. The endpoint uses client submission through final structured response, with cold server startup reported separately. Geometry and first aerodynamic evidence met their 10 s and 60 s targets. One R run delivered its first aerodynamic observation from a launch case. Every bare low-speed observation was delivered before its 150 s target time but carried unresolved support, so the qualified low-speed clock remains absent.

Each D receipt reports 275 AVL processes and each R receipt 178. Both arms report four Flow5 processes and 12 Flow5 points, 17 in-process VSM calls, one exact reuse and no retries per receipt. External process and point totals are 279/287 for D and 182/190 for R. Each total reconciles starts with reaps or attempted points with completions. Each receipt accounts for 151 logical entries with 130 direct, 16 excluded and five unresolved. Each R run supersedes 48 provisional estimates with direct roll probes and retains no terminal estimate-only row. The 696 provisional R estimate versions across these four runs are publication traffic, with 192 replaced by direct probes and 504 retired when evidence or selection changed.

## Sampled capacity

The verifier recomputes the following maxima from 897 disk scans. Sample starts were up to 30.005 s apart. The combined maximum uses an individual scan’s sum. The individual group maxima occurred at different scans.

| Scanned tree | Maximum allocated bytes | Maximum file bytes |
| --- | ---: | ---: |
| Combined | 8,024,498,176 | 6,359,887,099 |
| Public retained | 7,146,569,728 | 5,467,467,513 |
| Private-retained aggregate | 107,597,824 | 107,431,686 |
| Publication stage | 997,457,920 | 782,178,687 |
| Scratch | 824,922,112 | 818,863,257 |

The combined allocated peak is about 7.47 GiB and the combined file-size peak is about 5.92 GiB. The sampler reported three entries disappearing during scans, zero unreadable entries and zero skipped links or special files. The scans describe the monitored trees and can miss shorter peaks and unrelated allocations. They do not measure a transferable free-space floor.

The campaign tree window contains 53,701 summarized samples. The terminal observer summary contains 53,705, with a peak observed process-tree RSS of 10,695.36 MiB against 12,288 MiB service admission, leaving 1,592.64 MiB of observed RSS headroom at that peak. The minimum recorded host available RAM was 9,748.78 MiB. Scheduler receipts separately report 8,352–9,442 MiB at admitted starts after outstanding scheduler claims, five busy slots at peak, zero host-memory wait observations and no outstanding slots at cleanup. Four affinity samples were unknown. The summary reports zero observed affinity violations and no measured frequencies or temperatures.

The sampled RSS margin and scheduler admission checks refer to different populations and timestamps. Neither establishes worst-case whole-tree capacity or fills the missing claim-adjusted samples. Free-space snapshots at admission used a 2 GiB per-attempt public reserve. The campaign-level public reserve was 16 GiB. These observations describe the sealed B19 execution and do not set the next workload’s capacity budget.

## Replay boundary

The verifier reads four Git blobs from `8c98b81376702ca272269e0f08c739b7de87f012` and verifies their exact bytes, including the decompressed attempt detail digest. Disk peaks come from the raw public scan stream. Client timing, native work and RSS checks use the sealed compact summaries and their overlapping detail records. The compact package supplies digests for the original wire receipts, saved raw run artifacts and high-frequency resource samples. Those original byte streams are absent from this replay. It checks the file-hash inventories and reconciles the reported counters without claiming to reparse each native attempt or memory sample.

Run these commands from the Optimizer worktree with Windows Python and pytest available. The verifier reads no host volumes, uses no WSL session, and runs no service or solver.

```powershell
python -B docs/studies/fw-integration/m8/timed/resources.py
python -B -m pytest --noconftest -q docs/studies/fw-integration/m8/timed/test_resources.py
```
