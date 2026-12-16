# What the B19 handoff establishes

**Staging the evidence took more than half of the final response time in all eight attempts.** Even the earliest last-case receipt, 1,150.68 seconds after submission, was already well past the 300-second delivery target. A faster publication path alone cannot bring these recorded timelines within the target.

## Timing boundary

Use the [M9 attribution table](https://github.com/M0ooBot/Optimizer/blob/77bb2e602ccf020cb451c8ffaaf29927eaec6dbc/docs/studies/fw-integration/m9/timing/ATTRIBUTION.md) and [machine-readable intervals](https://github.com/M0ooBot/Optimizer/blob/77bb2e602ccf020cb451c8ffaaf29927eaec6dbc/docs/studies/fw-integration/m9/timing/b19/attribution.json). The staging interval is the server's measured duration for preparing saved evidence. It excludes the final scheduler and result indexes, recheck and publication rename. The response clock runs from client submission to the structured response. The two durations overlap.

| Observed on the public 9p/exFAT path | D · direct | R · reduced |
| --- | ---: | ---: |
| Files retained per attempt | 2,795 | 2,056 |
| Last case accounted at client, seconds | 1,739.91–1,762.17 | 1,150.68–1,174.88 |
| Evidence staging, seconds | 2,175.71–2,271.65 | 1,530.63–1,571.52 |
| Staging as a share of the same attempt's response | 55.24–56.49% | 56.44–57.38% |

In the cold pair and warm pairs 1–3 respectively, the difference in staging durations amounted to 56.58%, 54.51%, 53.75% and 50.34% of the difference in final response times. Each fraction divides D minus R staging time by D minus R response time within the same pair. Both the work and the number of published files changed. These fractions describe timing differences. They cannot isolate the causal effect of the filesystem, a solver optimization or an individual switch.

The [earlier time budget](budget.md) already includes staging. Do not add or subtract it when applying the end-to-end limit. Keep the 90-second CG target separate. The [resource qualification gap](resources.md) and [pitch sign failure](signs.md) remain open independently of storage speed.

## Public records and follow-up

The [public handoff](https://github.com/M0ooBot/Optimizer/tree/e57503fb58c59ac4016fd079ab927daaf2b14554/docs/studies/fw-integration/m9/timing/b19/handoff) supplies one request and one preview per arm, together with eight sets of digests. The returned client result, saved result and scheduler are different objects. Check each against its own digest. The compact handoff omits saved result bodies. After M9 signals readiness, verify decompressed local bytes before further decision reconstruction and keep path-bearing originals out of Git.

M9 reports matching warning decisions and source identities with two differing numerical warning signatures per arm in each pair. Preserve those differences. Each arm ended with 48 direct signed probes. Twelve had no qualifying parent, leaving W5 unresolved. The [M9 clarification](https://github.com/M0ooBot/Optimizer/blob/f38e63011d40755df9e0be89debedcf3ea11755d/docs/studies/fw-integration/m9/timing/ATTRIBUTION.md#b19-findings) agrees with the [M8 decision scope](identity.md).

## Replay

Use the M8 worktree with the M7 and M9 public Git history. The replay checks the reported durations and their ordering against the available client clocks. The raw server events for staging are outside the portable release. This check cannot time a new publication or independently measure that interval from an original trace.

```powershell
$env:PYTHONPATH = '.'
python -B docs/studies/fw-integration/m8/timed/handoff.py
python -B -m pytest --noconftest -p no:cacheprovider -q docs/studies/fw-integration/m8/timed/test_handoff.py
```
