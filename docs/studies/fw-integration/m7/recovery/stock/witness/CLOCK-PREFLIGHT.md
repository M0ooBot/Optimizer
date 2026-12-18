# Prospective paired-clock preflight limit

The December 18 startup check at 00:03:05 UTC measured a common guest-lag interval of +65,111 to +640,974 ns. That result remains held under the original requirement that the interval contain zero. The original WSL clock reader returned 0 and the retained PowerShell console closed with exit 1. The held check started no idle session, reservation, capacity query, watcher or native submission. [Original hold and proposal](https://github.com/M0ooBot/Optimizer/commit/16c8616fb941e1947da753045facc74f3e5ef3a2)

For fresh startup, entry, release and close checks, independently recompute the interval from every raw bracket. If L is the largest lower bound and U the smallest upper bound in integer nanoseconds, require `−1,000,000 ≤ L ≤ U ≤ 1,000,000`. The endpoints are inclusive and the full interval includes measurement uncertainty. Require valid, ordered samples, a current boot binding, forward progress and local UTC-to-elapsed agreement. A bound 1 ns outside the interval, an empty intersection, malformed or nonadvancing samples, or a clock step that violates those checks holds the gate. The older 354 ms lag also fails. [Prior clock results](CLOCK-CHECK.md) · [Independent decision](https://github.com/M0ooBot/Optimizer/commit/58c6a359)

The maximum sampled absolute offset is 2% of the 50 ms release poll. This prospective preflight preserves the original UTC timestamps, chronological comparisons and six-second live freshness checks. A Windows observation even 1 ns in the guest’s future still fails the actual live gate. The paired sample does not predict clock behaviour beyond the measurement interval or confer launch or timing authority.

| Role | SHA-256 |
| --- | --- |
| Prospective paired diagnostic | `eb5d401a5aed4cf712014c0082464ee2f9e9fac52a27f64c7d3833ebc65aa7f7` |
| Exclusive raw stdout capture | `e2cef54e64a0d591a69d3e3155a5901e6ef94bbc8fb85f33495756e4f67b2bbb` |
| Isolated synthetic controls | `f57dffea3e8d535b6653a38a29cbc45d153084adbe508234d8ca1929c808691a` |

Fourteen isolated PowerShell controls passed. They covered zero, both exact endpoints, each 1 ns overrun, empty intersection, large lag, failed elapsed agreement, the original held input under both diagnostic rules, the separate optional uncertainty cap, malformed and nonadvancing samples, and forward and backward UTC steps. A separate in-memory check confirmed preservation of the original line terminator and UTF-8 representation and rejection of extra or unterminated records. The prospective probe and capture were not run against WSL during this validation.
