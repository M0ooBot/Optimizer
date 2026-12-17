# Public candidate review before blind qualification

**Withhold qualification for the nominated stock methods.** Stock reduced (R) loses direct failure evidence on B06 and fails exact pitch-sign agreement on both public designs. Stock direct (D) remains an independent, unqualified reference. There is no separate final binary in this nomination. Keep legacy as the default.

This is M8's review of the [public candidate](https://github.com/M0ooBot/Optimizer/tree/3f273682a0148bfa5d7cb1e445b33dde3f928593/docs/studies/fw-integration/m7/candidate) under the [registered policy](../decision-policy.md). M7 [accepted the B06 rejection](https://github.com/M0ooBot/Optimizer/commit/89e5bf990d1b820c98974b21609829869c60a7c7). The evidence covers two public designs and repeated runs. It contributes zero blind designs to the generalization claim.

On 17 December 2026 M8 checked [M9 TIMED](https://github.com/M0ooBot/Optimizer/blob/dc38efdb47d0c5111f2cfe3413f48d65d5ecbaee/docs/studies/fw-integration/m9/TIMED.md) against the sealed campaign reports and all 18 authenticated saved result indexes. [M7 withheld FREEZE](https://github.com/M0ooBot/Optimizer/commit/1b60bd1b567fd01f505cf1e759d31b3fc1cfb264). **Stop at public review.** There is no blind score, change to the registered population or recommendation for adoption.

## Separate observations

Times are seconds from submission to the final structured response, including publication. The nominal cells report medians of three warm observations per arm. The control cells report individual cold observations. All 18 requests missed both the 90-second complete-CG and 300-second response targets.

| Campaign | Requests | D response | R response | Finding per pair |
| --- | ---: | ---: | ---: | --- |
| [B19 nominal](README.md) | 8 | 3,988.05 | 2,709.49 | 16 pitch sign crossings. Checked decisions agree. |
| [B06 nominal](B06.md) | 8 | 2,093.27 | 1,343.41 | 17 pitch sign crossings. Six direct failures replaced by estimates, eight changed governor entries and a lost conditional pitch-stop failure. |
| [B19 CPU-only control](control.md) | 2 | 6,545.77 | 4,453.27 | 16 pitch sign crossings. A single cold pair adds no warm observation. |

The [control registration](https://github.com/M0ooBot/Optimizer/blob/5fb074b8d1eda6c2a9ecde83a40a564ae49c086f/docs/studies/fw-integration/m9/service-trials.md) uses two workers and two CPU slots with 12,288 MiB admission. The 4,096 MiB setting was unavailable. The [two-worker observations](https://github.com/M0ooBot/Optimizer/tree/573eafe59e53dbf5791d25041a4daf32829bdb72/docs/studies/fw-integration/m9/timing/constrained) include no samples of remaining process-tree memory after unused reservations. Neither the observed RSS nor a smaller worker count establishes safe operation with a lower memory cap.

The control took 109.10 minutes D and 74.22 minutes R. D would exceed the 90-minute M8 mission ceiling by 19.10 minutes. That comparison is a planning check. M9's public control ran under its own limits. The control cannot substitute for the nominated five-worker configuration, and the CPU change cannot be isolated from run order and system conditions with a single pair.

The [independent two-worker comparison](control_checks.md) reproduces the 147 physical roles and checked numerical decisions of all four nominal B19 pairs. It verifies each run's own Flow5 links. Different local state identifiers cannot be borrowed across attempts. All nine D/R pairs failed sign agreement. Zero of the six nominal warm pairs qualified for timing claims.

## Decision boundaries

- Preserve the signed residuals, changed support, conditional failures, missing values and unresolved outcomes. Keep the W5 parent-authority requirement and all registered tolerances. A negative estimate is evidence of concern, without the qualifying direct probe.
- The [time and space check](budget.md) is still open. Public 13-pair scenarios range from 12.42 hours using B06 observations to 24.20 hours using B19 observations before independent work. These are examples from distinct workloads on public storage. Neither bounds private execution. Recheck actual protected storage, isolation, recovery and host headroom.
- Protected capacity remains unverified. C: had about 5.38 GiB physically free at review, below the provisional 48 GiB workspace allowance. The public exFAT volume cannot hold private plaintext. There was no private staging or throughput trial. No M8 host reservation is active.
- Keep the [split](../SPLIT.md) intact. Any changed package, reduction policy or runtime scope requires review against the original registration. Recheck the eligible arms, public evidence, budget and isolated environment before considering a future freeze. Do not submit private inputs without explicit M7 FREEZE and verified execution prerequisites.

## Reproduction and limits

The [full public test command](../candidate/README.md#reproduce) passed 432 tests and 11 subtests on Windows with the three public campaign pins available. The 15 focused control tests also passed in WSL. Follow the separate [B19](saved.md), [B06](b06_saved.md) and [two-worker](control.md) instructions for restricted replays. The saved indexes and public records support independent arithmetic, identity checks and decision reconstruction. The original scheduler, dense native objects and raw process and transport streams were outside this exchange. Tests that correctly detect failed gates count as passing tests. No solver was run for this review.
