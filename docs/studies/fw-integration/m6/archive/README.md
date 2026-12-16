# Frozen B19 saved evidence

The offline fixtures are materialized from pinned Git objects. The preparer verifies source SHA-256 values and leaves the original records and source repository unchanged. If the checkout lacks the two history objects, fetch them before preparing the fixtures.

~~~sh
python tools/fw_m6_archive_prepare.py /path/to/fixtures/flying-wing-1
PYTHONPATH=src python -m pytest -q tests/test_fw_m6_archive.py
~~~

| Run | Source and result |
|---|---|
| development_screen-a2f7ff2f38ca418da9bb273e6b6df495 | The [frozen development screen](https://github.com/M0ooBot/Optimizer/blob/7ee65fea58c91c74c5b9592afe211769bf32a6ea/docs/studies/fw3-issue-28/baseline/b19-frozen.tar.gz). The warm expected mass case reports a historical W7 failure at 9.0540 m/s. The output extrapolates from 0° and 4° at 9.649435 m/s. The section peak lies at 84.37 mm and the competing outer peak lies at 303.99 mm and 97.10% utilization. The 4,544 section stations carry signed coordinates and source indices. |
| b19-matched-replay | The [matched replay](https://github.com/M0ooBot/Optimizer/blob/7ee65fea58c91c74c5b9592afe211769bf32a6ea/docs/studies/fw3-issue-28/baseline/README.md) binds the manifest and scorecard cases to saved common bins and native strip curves at 4°, neutral controls and 9.649435 m/s. LL16 and AVL strip loads total 1.564378 and 1.877593 N. Closure against the respective solver totals is approximately 0 and −0.0000434 N. The share within ±150 mm is 23.86% and 52.80%, a difference of 28.94 percentage points. |
| b19-low-speed-study | The [8 m/s study](https://github.com/M0ooBot/Optimizer/blob/e5315509e90fca25a7b00b40b761a79d5dc65e8e/docs/studies/fw-study-1/README.md#what-caused-the-warning) preserves the 6.21° and 6.33° historical lookup-window crossings, their supporting samples and coverage gaps. The wing peak and physical stall remain unresolved. |

The solver-free tests cover unequal meshes, different controls and surface scope, asymmetric commands, incomplete strips, near-zero lift, failed cases, and withdrawal of the modeled peak bracket when a flank is missing or unsupported. The fixture comparison warning records the observed disagreement. A separate test exercises a configurable threshold.

The blind review command takes the fixture parent in FW_REVIEW_ROOT, a JSON map of design folder names to exact authorized run ID arrays in FW_REVIEW_RUNS, and an append-only audit path in FW_REVIEW_TRACE outside the fixture parent. It dispatches an evidence read and records the SHA-256 of the exact response JSON before its terminating newline. It blocks process launches and fixture writes in the reader process.

~~~sh
PYTHONPATH=src python -m tools.fw_m6_review_read flying-wing-1 b19-matched-replay list_results section=warnings
~~~

