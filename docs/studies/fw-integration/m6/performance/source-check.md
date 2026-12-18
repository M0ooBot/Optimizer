# Scope of the two routine measurements

The [M5 follow-up campaign](../../m5-follow-up/campaign-protocol.md) is the nominal matrix for this review. It uses Optimizer `4b82da0111121c573bc40477b3a13f21ed8573a7`. The supplemental [reduced-resource request](protocol.md) uses `e0b8e9a0ac319bd0de7e3bff5228bb0f85ae5764`. These are different revisions and different allocations. Compare their coverage and evidence. Never compute a paired speedup from these two samples. Only the matched arms within the nominal campaign support a timing comparison.

## What changed on the measured path

The mission declaration, native solver wrapper, worker pool, M5 runtime and gates, M4 client clock and publication path, and M3 evidence writer were unchanged between the revisions. The benchmark CLI added a standalone promoted-stock selector and checks the actual settings against the selected arm after dispatch. The paired campaign path was unchanged. Both measurements end at receipt of the committed result. Time to reopen that result, import it into Plane UI or render a plot is separate.

The two Git revisions differ in 15 Python files under `src/planeopt`. Six implement archive and saved-result reads. Client and service changes allow opt-in single-case investigation and saved evidence access. The successor store change factors out page and excerpt reads. Those service endpoints do not dispatch the benchmark. The VSM event module moved NumPy import into the function using it. The stability view and the mission routine import the same roster builder from a solver-free module.

The moved `_finite` and `build_roster` definitions have identical bytes and the same static-point constant. Each command below emits SHA-256 `e5f288719422d2d0cea88de635ba1d012d2e4a3df17eb7f9b3a29916800b76d7`.

~~~sh
git show 4b82da01:src/planeopt/fw_successor_mission.py | sed -n '48,139p' | sha256sum
git show e0b8e9a0:src/planeopt/fw_successor_roster.py | sed -n '9,100p' | sha256sum
git diff 4b82da01 e0b8e9a0 -- src/planeopt tools/fw_m5_benchmark.py
~~~

A whole-package fingerprint changes even for a new read-only module. Preserve each original identity and verify source membership before any cross-revision diagnostic. The approval boundary remains unchanged. A match here does not establish interchangeability of arbitrary builds or justify changing defaults.

## Capture scope

The constrained archive contains 158 source members from the LF extraction. All 158 match Git. The extraction included the mission and benchmark protocol documents but omitted the separate [M3 VSM comparison specification](../../m3/vsm-protocol.json) normally collected through the M3 protocol filename pattern. It is an input to the standalone M3 comparison and manifest. The live benchmark does not read it for dispatch or calculations. The separate file is pinned at SHA-256 `be412f71575fddaa71c870db578967572cab983ffb74b56bbab871805b3531d7`. Preserve the measured archive exactly. To reproduce this capture layout, stage the LF source and move that one file outside the extraction before launching the [supplemental request](protocol.md). Verify the separate file from Git.

The original M5 record, the [M5 recovery work](../../m5-follow-up/recovery/README.md), and M6's [single-case capture pairs](../cost/README.md) answer separate questions. A successful nominal result cannot cover a publication failure. A successful read of a historical run cannot establish the time spent capturing a new full mission.
