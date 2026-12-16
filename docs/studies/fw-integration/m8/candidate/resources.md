# Public resource estimate for the stock candidate

**Planning estimate only, 16 December 2026.** Use the [M7 nomination](https://github.com/M0ooBot/Optimizer/tree/3f273682a0148bfa5d7cb1e445b33dde3f928593/docs/studies/fw-integration/m7/candidate) and [M8 study limits](../decision-policy.md#operating-envelope). There is no private timing or aircraft-specific size information here. Replace these planning inputs with M9's exact-package measurements when available.

## Time on one host

The original [public B19 direct run](../direct/trace.md) finished in 1,843.869 s. The [public reduced run](https://github.com/M0ooBot/Optimizer/blob/e264bbbf376f31793f61b7fb995d38c1d47ecfdc/docs/studies/fw-integration/m7/workflow/b19/reduced.md) finished in 1,219.806 s. Their packages differ. Use the sum, 3,063.675 s per D/R pair, to size a serial window. No speedup can be attributed from those two observations. Both missed the 90 s complete-CG and 300 s response targets.

| Public planning scenario | Requests | Nominal host time | Unpacked evidence proxy |
| --- | ---: | ---: | ---: |
| Registration minimum of 12 designs with D and R | 24 | 10.21 h | 15.29 GiB |
| Add one exact proposed edit and use the already matched parent | 26 | 11.06 h | 16.56 GiB |
| Also allow an additional matched parent comparison if authorized by the protocol | 28 | 11.91 h | 17.84 GiB |

The last row is a capacity sensitivity, not permission to repeat a completed mission. Count only the exact registered comparison, preserving first attempts. F duplicates R under this nomination, so no third execution or separate native claim is available. The planning scenarios omit setup, newly assembled independent decks, boundary investigations, external interruptions, evidence verification, reviewer time and uncertainty. At twice the observed per-pair times the last scenario alone takes 23.83 h. The registered 24 host-hours are therefore a budget to check again before launch. Any shortfall remains in the denominator.

Use a single request, five workers, static scheduling, eight CPU slots, one native math thread per process and the nominated 12,288 MiB service ceiling. A 14,400 s transport timeout is separate from the study's 90-minute per-mission ceiling. Do not change the mission declaration to enforce a study cutoff. Keep timed-out work visible. M9's earlier pilot, private binary results and scheduler proposals do not supply candidate timings.

## Storage and isolation

- The [public B19 direct manifest](https://github.com/M0ooBot/Optimizer/blob/7f29f4d3c37d1e3da1f9d715fd4da1354e52b7f1/docs/studies/fw-integration/m7/workflow/b19/archive/manifest.json) contains 2,796 files totaling 807,650,987 bytes. The five compressed ZIP parts total 258,369,234 bytes. The package includes the replay wheel.
- M7's operator reported 560,428,917 apparent bytes and 565,125,120 allocated bytes for the full public reduced B19 saved run on WSL ext4. The separate client and preview occupied 15,077,376 and 1,032,192 allocated bytes. The published 6,330,153-byte comparison subset omits native objects. Do not extrapolate from it. A sampled scratch measurement of 465 MiB is a lower bound. Neither the continuous scratch high-water mark nor the combined peak is known.
- The table uses the sum of the two unpacked sizes per design, without assuming deduplication. Twice the 14-pair estimate is 35.68 GiB before client data, temporary files, independent decks and operating-system reserve. Plan for **at least 48 GiB of dedicated free space** as a provisional working allocation, with extra host headroom. This is a planning allowance. Verify it against measured peaks and the actual final workload before authorizing dispatch.
- C: had about 8 GiB free at the handoff. The Ubuntu virtual disk is backed by C:. Its guest free space cannot establish host capacity. D: had about 1.6 TiB free but uses exFAT. Capacity alone does not establish custody. Use isolated encrypted storage with enforceable private permissions for temporary, result, cache, telemetry, reviewer and recovery paths. Validate the isolation and recovery path using disposable public material first. Keep secrets and identifying paths outside shared records. Do not place private plaintext on exFAT.

**Before launch** recheck the exact deployment, both physical volumes, simultaneous publication and scratch, independent reviewer isolation, selected diagnostics, no competing benchmark, required reservation and cleanup. Stop if the execution environment cannot meet the [registered custody rules](../PROTOCOL.md#selection-and-custody). This note neither provisions storage nor authorizes any run.

## Publication time risk, 16 December 2026

M9 reported an interim observation during the [first nominal B19 D attempt](https://github.com/M0ooBot/Optimizer/blob/13571890/docs/studies/fw-integration/m9/STATUS.md) around 12:50 UTC. All 279 external processes had exited. About 14 minutes into publication from WSL over 9p to the public exFAT destination, roughly 1,087 of an expected 2,795 files had staged. File sizes vary. This count cannot establish completion time, byte throughput or the cause of the delay. Await the sealed client receipt and publication evidence. Keep the entire interval in end-to-end timing.

The 26-request public planning scenario above leaves **12.94 host-hours** for all additional work. That is at most **29.85 extra minutes per request** on average before reserving any time for independent decks, verification, setup or contingencies. As a sensitivity check, adding 30 minutes per request to that scenario would total 24.06 hours, already beyond the 24-hour budget. The baseline includes its original publication time. Only incremental costs belong in this sensitivity calculation. This arithmetic does not predict private runtimes.

Before dispatch, measure a disposable public archive with a representative file count and size distribution through the proposed isolated storage path. Include staging, final publication, readback and recovery. Record elapsed time, file and byte totals, and overlapping scratch and destination peaks. Check access controls and encryption separately. Rebudget from the actual public evidence without adding a second publication charge to a measured end-to-end time. Keep the 90-minute mission limit, full denominator and existing stopping rules even if storage is ample.
