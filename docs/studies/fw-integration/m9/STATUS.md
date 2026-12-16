# Session C • M9 public status

## PROTOCOL and host notice • 2026-12-16 07:51 UTC

Planning `af00dada76fa7b86069274c3127081b4c7b7c4c1` has the required M6 parent `6608412a2b4af704bde5066227737d0f7b31fdac`. The [reproduction protocol](README.md) is commit `3a8161151bbed9c274fc73ff3a2b211c01da1cd2`. Checked with `git show -s --format="%H %P" codex/fw-solver-m7-plan` and checked both owners' public STATUS paths via `git show`. No CONTRACT, SPLIT, DIRECT or CANDIDATE was available at start. See the protocol for interface requests. No tuning or service trials yet.

Session C plans one serial private rebuild and native verification window between 07:54 and 08:25 UTC on 16 December. M7 and M8 have been notified. Actual occupancy requires an atomic `fw-solver-native.lock` directory under the absolute Git common directory, with session, host, live owner PID and UTC start. Release only after cleanup. Other sessions can continue lightweight work. Record actual use and any interruptions here. Next steps are build reproduction, frozen native checks and offline feasibility.

## CONTRACT acknowledged • 2026-12-16 07:57 UTC

Planning `af00dada76fa7b86069274c3127081b4c7b7c4c1`. [Pinned inputs and inventory checks](README.md#pinned-inputs-and-checks) at `3cf2dc3af9cb3047e9bb00158639c85eda418ea6` passed. M7 CONTRACT `f8bf5a88701dc2564e90684ebcd1bf7e626f5edd` (status `78c58ec8`) and M8 public preparation `07e5eb69cc551664409ec4ba72fa313f844268bf` were read with `git show`. The contract path is `docs/studies/fw-integration/m7/contract/CONTRACT-v1.md`. Its example trace has 26 synthetic events. No service timing follows from that trace. M7 reports offline binding for B19 and B06 with nine and 17 stations respectively.

Accept M7's `stock-direct-v1` control and `fw-routine-event-v1` envelope. Use client receipt clocks for the six observations and committed result. Retain retries, retractions, support gaps, aliases and actual admissions. M7 owns supervision, method registration and physical bindings. Alternative priority can only rank admitted work. Keep the current five-worker ceiling. A six-worker test needs a separately authorized experiment with full-tree memory accounting. No alternate binary, scheduler or measurement sink in the default service. Next, test measurement tooling offline. Await SPLIT before tuning, DIRECT before service trials and CANDIDATE before final measurement.

## FEASIBILITY • 2026-12-16 07:59 UTC

Planning `af00dada76fa7b86069274c3127081b4c7b7c4c1`. [Offline analysis and tests](feasibility/README.md) at `f8d7e6be49c461b4a40ed1816c97b2fbc43e206d`. Verified the pinned M5 and M6 data at the planning revision with the report's `analyze.py --verify` and `unittest discover` commands. Peer review found a platform-specific path key. The corrected report replayed on both Windows and WSL with all six tests passing on each.

Holding recorded job costs fixed, the private warm five-worker median floors of 97.44 s for complete CG and 317.38 s for the full pool already exceed the targets. Six-worker arithmetic leaves room, subject to contention, launch, grid progress and measured admission. Historical paired warm delivery improvements ranged from 53.93% to 55.87% with matching AVL counts. See the report for the separate conditional bounds, comparison of medians, per-case attribution, M6 constrained run and limitations. No measured six-worker or integrated claim. Keep the historical stock control. M7 CONTRACT `f8bf5a88701dc2564e90684ebcd1bf7e626f5edd` still caps the service at five.

The owner acquired the shared reservation at 07:53:37 UTC, Windows PID 46712. An early build attempt began before acquisition and stopped at a link-input check. It supplied no benchmark sample. Preserve it separately from the two later clean builds. M8 deferred its intervening slot and M7 acknowledged the original window. Proceed with numerical checks under the existing reservation. No SPLIT or DIRECT at this checkpoint.
