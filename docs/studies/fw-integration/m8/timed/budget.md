# B19 capacity check for the stock package

**The public B19 storage path does not demonstrate enough time for the registered study.** Keep the [24-hour budget and 90-minute per-mission ceiling](../decision-policy.md#operating-envelope). The scenario below uses only public B19 data. It does not predict private runtimes or grant access to private inputs.

## Time through the structured response

The [eight M9 B19 observations](https://github.com/M0ooBot/Optimizer/tree/8c98b81376702ca272269e0f08c739b7de87f012/docs/studies/fw-integration/m9/timing/b19) include publication over WSL 9p to public exFAT. D took 4,021.669 seconds cold and R took 2,713.185. The three warm responses per arm have medians of 3,988.049 and 2,709.493 seconds. The response follows the commit event and includes the time the client actually waited. Do not add publication time twice or substitute the time of the last solver exit.

Use one measured cold pair plus the sum of the two warm medians for each additional pair. These are sensitivity calculations based on a single public design, with no guarantee that another workload or filesystem will behave the same way.

| Public planning scenario | Distinct D/R pairs | Host hours through responses |
| --- | ---: | ---: |
| Twelve designs only | 12 | 22.34 |
| Include an exact review edit with its existing matched parent | 13 | 24.20 |
| Allow one further parent pair if the protocol requires it | 14 | 26.06 |

All eight observed missions finished within 90 minutes. Even the middle scenario exceeds 24 hours before startup outside the request, independent decks, verification and contingency. The first row alone omits the required review edit. Preserve the original denominator and do not skip difficult cases, suppress diagnostics, or assume a change of arm to make the budget fit.

## Evidence storage

The observed final public allocation was 7,146,569,728 bytes for four pairs. The highest combined sample was 8,024,498,176 bytes (7.47 GiB). Sampling can miss peaks. Subtracting the final allocation from a peak at an earlier instant does not measure scratch usage.

As a sensitivity check, scaling the final allocation by 13/4 gives 21.63 GiB. Doubling that figure gives 43.26 GiB before scratch, independent decks and host reserve. This uses allocated public bytes with filesystem overhead. It cannot establish the [registered compressed-evidence allowance](../decision-policy.md#operating-envelope). The [initial 48 GiB proposal](../candidate/resources.md) is still provisional. No protected volume was provisioned or tested in this review.

## Before any dispatch

Recheck the sealed B06 results, the CPU-only control separately, and M9 TIMED. Measure the intended isolated path using disposable public evidence with a representative file count, byte distribution and publication procedure. Verify access controls, encryption, recovery, staging overlap and physical backing storage. Account for compression, readback, independent work and uncertainty. Leave private data off the public exFAT volume. Require adequate time and capacity, M7 FREEZE, candidate verification and a separate exclusive reservation. If these conditions fail, leave unperformed work visible and withhold affected claims.
