# TIMED · Public candidate performance

17 December 2026 · [Decision table](README.md#decisions-for-m7) · [Measurement register](service-trials.md#candidate-measurement-register--16-december-2026) · [Installed checks](candidate/README.md#installed-preflight-on-the-public-stages) · [Status](STATUS.md)

**Reject reduced equivalence. Keep direct experimental and legacy as default.** All 18 requests completed. Every request missed the 90 s complete CG target and the 300 s delivery ceiling. Every pair failed the exact pitch-sign check. The six nominal warm pairs yield zero qualifying timing comparisons. The observer could not establish continuous memory headroom including outstanding claims. These results support neither a speedup claim nor a default switch.

## What the designer would see

Warm observations from three requests per arm and wing, in seconds from client submission. Brackets show the minimum and maximum. The paired change is the median of three within-pair percentages. Each miss is the difference between the observed median and the applicable ceiling.

| Public workload and milestone | D median [range] | R median [range] | D miss | R miss | Paired change |
|---|---:|---:|---:|---:|---:|
| [B19](timing/b19/README.md) complete CG | 1,652.90 [1,646.73–1,660.14] | 1,122.85 [1,109.51–1,130.47] | 1,562.90 | 1,032.85 | −32.36% |
| B19 final receipt | 3,988.05 [3,938.94–4,026.40] | 2,709.49 [2,705.93–2,738.75] | 3,688.05 | 2,409.49 | −32.06% |
| [B06](timing/b06/README.md) complete CG | 678.65 [670.90–680.71] | 448.14 [443.25–448.82] | 588.65 | 358.14 | −33.87% |
| B06 final receipt | 2,093.27 [2,083.78–2,118.65] | 1,343.41 [1,338.24–1,349.98] | 1,793.27 | 1,043.41 | −36.07% |

The first geometry and aerodynamic evidence arrived within 10 and 60 seconds respectively on every request. No request established the supported low-speed milestone. An initial launch observation does not establish low-speed support. Provisional CG was later retracted. Complete CG required the grid and applicable cruise evidence. The final clock includes committed progress and delivery of the structured response. See the [B19 ordered table](timing/b19/README.md), [B19 audit](timing/b19/report.json), [B06 ordered table](timing/b06/README.md) and [B06 audit](timing/b06/report.json). Cold server startup preceded submission and took D/R 1.75/1.79 s on B19 and 1.57/1.87 s on B06.

### Why the apparent gains do not qualify

- **B19.** R used 178 AVL starts versus 275 on D. Each used four flow5 processes for 12 operating points, 17 VSM library calls and 48 direct roll probes. Twelve probes per arm lacked a qualifying parent. Every R estimate was retracted. In every pair 16 nonzero pitch residuals changed sign and the same changes appeared in the body Y moments. All 821 bounded comparisons were within their magnitude limits. [M8 reproduced the signs](https://github.com/M0ooBot/Optimizer/blob/e8d6b67c4fe934ee576ca6fee0fada9cbfa955bb/docs/studies/fw-integration/m8/timed/README.md) and then checked the original saved bodies at `3c36e44dc99c2749b8a750734ada6e809ae38007`.
- **B06.** R used 144 AVL starts versus 236 on D. Each pair lost direct evidence for six high-offset roll failures, changed eight governor entries and lost a conditional W3 failure. The high-offset margin appeared about 6.397° less negative when the governing case shifted from a measured LEVEL failure to OFF's unchanged travel precheck. Two R launch cases stopped before AVL because usable seed loads were missing. The 17 pitch sign reversals per pair and 94 missing metric comparisons are separate findings. The overall W3 failure and unresolved W4 and W5 stayed visible. There is no demonstrated false pass. [Exact roles](timing/b06/LAUNCH_ROLL.md) · [M8 verification](https://github.com/M0ooBot/Optimizer/blob/a9cf3ddfd53b094db65d0f715af649589aecbd1a/docs/studies/fw-integration/m8/timed/B06.md) · [M7 disposition](https://github.com/M0ooBot/Optimizer/blob/89e5bf990d1b820c98974b21609829869c60a7c7/docs/studies/fw-integration/m7/STATUS.md)
- **Cost.** Both numerical work and output volume changed. All last-case receipts already exceeded 300 s. Evidence staging on the registered WSL 9p/exFAT path took 2,176–2,272 s on D and 1,531–1,572 s on R for B19. B06 took 1,351–1,377 s on D and 870–879 s on R. This includes staging operations beyond disk I/O. Keep the observed storage cost in the clock. No cross-filesystem adjustment, per-switch attribution or credit for replacing verified evidence with a faster estimate. [Interval definitions](timing/ATTRIBUTION.md) · [B19 phases](timing/b19/attribution.json) · [B06 phases](timing/b06/attribution.json)

## Separate two-worker B19 control

This CPU-only control used one cold request per arm on CPUs 14–17 with two admitted slots, two workers and the same 12,288 MiB ceiling. The installed service did not expose the M6 4,096 MiB limit. No warm median or worker-scaling claim. [Requests and previews](timing/constrained/handoff/manifest.json) · [Audit](timing/constrained/report.json) · [Details](timing/constrained/details.jsonl.gz) · [Phases](timing/constrained/attribution.json)

| Arm | Startup | Geometry | Aero | Launch | Provisional CG | Complete CG | Last case | Staging duration | Commit | Final |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| D | 2.10 | 8.06 | 48.13 | 131.23 | 170.39 | 4,201.13 | 4,353.18 | 2,182.36 | 6,539.15 | 6,545.77 |
| R | 1.74 | 7.74 | 46.68 | 83.61 | 121.49 | 2,832.20 | 2,915.35 | 1,530.34 | 4,449.04 | 4,453.27 |

CG missed by 4,111.13 and 2,742.20 s, delivery by 6,245.77 and 4,153.27 s. Each arm accounted for 151 logical entries. External starts and reaps were 279 D and 182 R. Each recorded one reuse of existing evidence and zero native retries. The solver processes were fresh. R retracted all 180 signed estimates. The 147 matched physical cases show 16 nonzero pitch sign crossings plus their moment duplicates, as in nominal B19. No changed support, governing roles or requirements were found in this pair.

## Host, storage and resource limits

M9 held the shared reservation from 09:57:30 UTC on 16 December through 02:54:05 UTC on 17 December. The three candidate campaigns ran serially, with file audits outside request clocks. One server per arm remained connected through each warm sequence. Each submission started fresh numerical work. B19 began D then R, B06 R then D, and each reversed order every round. Nominal masks used CPUs 0–7 and five workers. All math libraries used one thread. The 14,400 s transport limit did not interrupt a request. No mission deadline was imposed.

| Campaign | Peak tree RSS, MiB | Minimum before unused claims, MiB | Minimum host available, MiB | Peak CPU / I/O / memory pressure, % | Combined peak, allocated bytes | Public retained peak, allocated bytes |
|---|---:|---:|---:|---:|---:|---:|
| [B19](timing/b19/disk.jsonl.gz) | 10,695.36 | 1,592.64 | 9,748.78 | 1.01 / 7.97 / 0.18 | 8,024,498,176 | 7,146,569,728 |
| [B06](timing/b06/disk.jsonl.gz) | 7,651.76 | 4,636.24 | 13,037.64 | 1.06 / 6.55 / 0 | 5,356,441,600 | 4,946,657,280 |
| [Two-worker B19](timing/constrained/disk.jsonl.gz) | 4,981.70 | 7,306.30 | 14,859.68 | 9.78 / 8.69 / 0 | 2,322,886,656 | 1,786,642,432 |

The sibling observer on CPU 19 sampled every 0.5 s. No scheduled slots were missed. Four B19 nominal samples had unknown affinity, with zero observed violations across the three campaigns. Tree RSS sums process readings and can include shared pages more than once. Admission events reported pool reservations. No continuous record reconciles the entire tree with unspent claims between admissions. Six-worker safety is unproven. Host pressure uses the peak 10 s Linux PSI “some” statistic. WSL swap was full at preflight. No frequency or thermal telemetry was available. No competing heavy solver was identified during candidate checks. Earlier external CFD activity was reported on an unconfirmed host. Offline review, routine host load and low-priority sampling remained possible. The two-worker CPU pressure peak is unattributed.

The 30 s disk meter on CPU 18 recorded allocated bytes across active scratch, staging, accumulated public runs and private client capture through closure of each campaign. Retained peaks include the final disk scan after client cleanup. The table excludes observer streams, earlier campaigns and separate archives. These sampled peaks can miss short overlaps. They do not measure host VHD growth. Storage was selected before dispatch to protect the Windows system volume. The earlier Linux publication controls are separate. M8 must assess its own isolation and budget. All three final observations confirmed cleanup and the owner released the shared lock.

## Exact scope for M7 and M8

Planning `af00dada76fa7b86069274c3127081b4c7b7c4c1`. [M7 CANDIDATE](https://github.com/M0ooBot/Optimizer/blob/3f273682a0148bfa5d7cb1e445b33dde3f928593/docs/studies/fw-integration/m7/candidate/README.md) at `3f273682a0148bfa5d7cb1e445b33dde3f928593` fixes the following identities and the VSM and flow5 dependency hashes. [M9 registration](https://github.com/M0ooBot/Optimizer/tree/0235109b36855bc61af210e3286460cfbe38aecd/docs/studies/fw-integration/m9/candidate) preceded all 18 submissions. All six installed previews and the three launch checks passed.

| Binding | Commit or SHA-256 |
|---|---|
| Source | `de3bd999c077e7c7dbba3ab9d10bd3a967fa283a` |
| Plane UI | `ab64350cd9e9277579e2417f2d2068f5659f8c9e` |
| Installed wheel | `07b3c5265e29604fbbe16bacc003808d93f1b6120f8dc3fb291c9bff4f85bfb5` |
| Runtime model | `1bfe21780f626837606f393437315a5c46cfd68c5d70b26fd3d4be2b3668f6ce` |
| Stock AVL 3.52 | `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a` |
| D · `stock-direct-v1` | `e62d6d94ef330a172f78012d244aecdca7413bc2ee2dbf6f29798711d1e3206c` |
| R · `stock-reduced-v1` | `683753ce83ac707cb756831db9aa2e2c6d5b2512bc5c37fd24bcd5f63dd3fec2` |

Both arms used static priority. R added `--routine-experiment stock-reduced-v1`. There was no separate accelerated configuration, so F equals R. D has independent observations but lacks timing clearance. R is unsuitable for substitution. No scheduling or private binary gain enters this result. The [isolated native work](equivalence/README.md) reproduced a 52.62% median warm reduction with byte checks on the tested rebuild. The [scheduling replay](direct/README.md) identified a candidate priority change. Neither was selected for live comparison in this package. The [publication control](publication/README.md) failed strict parity on flow5 evidence. No saving is credited to the incomplete sink.

### Replay and custody

1. Verify the [inventory](inventory.json) using `python -B docs/studies/fw-integration/m9/inventory.py --verify`. Follow the [installed preflight](candidate/README.md), [transport protocol](transport/CANDIDATE.md) and [file audit](timing/README.md) for per-attempt evidence.
2. The [B19](timing/b19/handoff/manifest.json), [B06](timing/b06/handoff/manifest.json) and [two-worker](timing/constrained/handoff/manifest.json) portable bundles contain the original requests and previews. The [exchange](timing/SAVED_RESULT_EXCHANGE.md) verifies each original saved body independently of its client response. Restricted manifest SHA-256 values in that order are `5f792e47bfa8e7a593c3b30a99fe5097a18f30f664b6c75d018d9e4fc3deac31`, `1ee2f778f60015e0041ebb9d455b8f679d6231d8d8dd24d914eea2b254fa2115` and `3e88c9bcd72ca14d47af2a6612cdcb9300bfd20f90b837f6eb7c25568ccd5e8b`.
3. Full records, path-bearing receipts, raw transport and process logs remain on the operator host. Public reports bind their hashes and contain the exact paired signs, receipt intervals, work totals, file inventories and disk traces. The [portable progress and custody notes](timing/WIRE.md) explain the identifier substitutions and how to verify every event. All studies used public designs. No M8 private input or blind score was used.

M7 owns FREEZE and the M10 decision. Retain original uncut aerodynamic and mass models. W9 stays open for physical CAD checks, including 15 mm propeller clearance after cutting. No change to installed AVL, aircraft acceptance, optimization ranking or default service.
