# M4 native comparison results

The expanded B19 roster contains 147 case rows, including 16 declared dispatch gaps and seven held-outs. Completed requests can retain unresolved physics. The results use the original section table and uncut installation. W5, W7, P1, W9 and W10 remain open. W9 requires the installed CAD and 15 mm propeller-disc clearance after cutting.

The frozen M3 expanded request is a cross-revision correctness reference. The package digests are retained independently and the comparison does not establish cache compatibility. Its diagnostic workload differs from the M4 routine comparison. Flow5 checks selected load points and has separate sensitivity limits. Recurring independent CFD has its own evidence and remains outside routine dispatch, timing and scoring.

See the [release tables](release-tables.json) for content hashes, preparation, critical-path waits, pressure, reservations, case and native-attempt links, day guards, and unresolved states.

## single

Source revision `608769b07e63153b27e574436b63942ca8b8d9f2`. Logical CPUs 0,1,2,3,4,5,6,7 with 5 workers.
20 committed, 0 pending. 0 separate recovery conditioning requests.

| Arm | Samples | Cold s | Warm median [range] s | Observed warm Δ % | Warm peak sampled RSS GiB | Mean occupied workers | Correctness disposition | Timing band |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| disabled | 4/4 | 2056.47 | 1952.47 [1935.02, 1957.41] | — | 7.45 [7.32, 7.45] | 4.34 [4.34, 4.36] | direct reference | — |
| grid | 4/4 | 2181.68 | 2213.97 [2207.53, 2217.63] | 13.39 | 7.46 [7.34, 7.50] | 3.85 [3.84, 3.87] | no automated gate finding; designer review required | investigate and justify |
| powered | 4/4 | 1310.90 | 1338.67 [1335.34, 1340.90] | -31.44 | 7.42 [7.35, 7.44] | 4.36 [4.36, 4.37] | decision and coverage review required | faster |
| roll | 4/4 | 1472.95 | 1495.00 [1478.99, 1503.12] | -23.43 | 7.41 [7.31, 7.43] | 4.10 [4.09, 4.11] | no automated gate finding; designer review required | faster |
| variations | 4/4 | 1962.23 | 1966.97 [1939.53, 1967.95] | 0.74 | 7.49 [7.35, 7.49] | 4.36 [4.34, 4.37] | no automated gate finding; designer review required | normal variation if evidence is equal |

M3 solver package `61de69c286899a8ef436d25062201e0895aa2715f57fd659e51e56593eecfdf5`. M4 solver package `099f646f1fb73467bb5c74c63ae70efdeca9dd926cc2448e0ca3faa7497796b2`.
Warm medians use the committed samples shown. Paired percentage changes require all three warm pairs. Startup is the sampled service startup duration and can repeat within that service. Provenance packaging is outside the receipt time.

| Sample | Receipt s | Startup s | Geometry ≤10 s | Aero ≤60 s | CG and stability ≤90 s | Low speed ≤150 s | Routine ≤300 s | Peak service GiB | Workers busy | Mean busy CPUs | Provenance s | Result publication s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cold-disabled | 2056.47 | 0.06 | 1.16, met | 44.42, met | 1354.12, missed | 44.42, met | 2056.47, missed | 7.13 | 4.29 | 4.35 | 0.86 | 0.16 |
| cold-variations | 1962.23 | 0.06 | 1.19, met | 39.43, met | 1287.33, missed | 39.43, met | 1962.23, missed | 7.18 | 4.35 | 4.41 | 0.44 | 0.16 |
| cold-roll | 1472.95 | 0.07 | 1.17, met | 38.61, met | 1257.18, missed | 38.61, met | 1472.95, missed | 7.16 | 4.11 | 4.17 | 0.46 | 0.12 |
| cold-grid | 2181.68 | 0.06 | 1.14, met | 38.98, met | 1517.13, missed | 38.98, met | 2181.68, missed | 7.18 | 3.87 | 3.92 | 0.45 | 0.15 |
| cold-powered | 1310.90 | 0.05 | 1.13, met | 39.37, met | 645.14, missed | 39.37, met | 1310.90, missed | 7.16 | 4.38 | 4.45 | 0.46 | 0.14 |
| warm-1-disabled | 1935.02 | 0.06 | 0.43, met | 37.88, met | 1262.68, missed | 37.88, met | 1935.02, missed | 7.32 | 4.36 | 4.42 | 0.46 | 0.16 |
| warm-1-variations | 1939.53 | 0.06 | 0.43, met | 38.67, met | 1264.33, missed | 38.67, met | 1939.53, missed | 7.35 | 4.36 | 4.42 | 0.63 | 0.16 |
| warm-1-roll | 1478.99 | 0.07 | 0.43, met | 38.67, met | 1261.05, missed | 38.67, met | 1478.99, missed | 7.31 | 4.09 | 4.15 | 0.44 | 0.10 |
| warm-1-grid | 2207.53 | 0.06 | 0.44, met | 38.89, met | 1527.09, missed | 38.89, met | 2207.53, missed | 7.34 | 3.87 | 3.95 | 0.45 | 0.17 |
| warm-1-powered | 1340.90 | 0.05 | 2.02, met | 40.90, met | 663.43, missed | 40.90, met | 1340.90, missed | 7.35 | 4.36 | 4.46 | 0.74 | 0.21 |
| warm-2-variations | 1966.97 | 0.06 | 0.88, met | 40.53, met | 1281.55, missed | 40.53, met | 1966.97, missed | 7.49 | 4.37 | 4.45 | 0.47 | 0.20 |
| warm-2-roll | 1495.00 | 0.07 | 1.01, met | 39.46, met | 1277.15, missed | 39.46, met | 1495.00, missed | 7.41 | 4.11 | 4.18 | 0.54 | 0.11 |
| warm-2-grid | 2217.63 | 0.06 | 0.69, met | 38.74, met | 1537.23, missed | 38.74, met | 2217.63, missed | 7.50 | 3.85 | 3.92 | 0.46 | 0.18 |
| warm-2-powered | 1338.67 | 0.05 | 0.69, met | 39.93, met | 659.82, missed | 39.93, met | 1338.67, missed | 7.42 | 4.37 | 4.46 | 1.21 | 0.13 |
| warm-2-disabled | 1952.47 | 0.06 | 0.77, met | 40.22, met | 1277.47, missed | 40.22, met | 1952.47, missed | 7.45 | 4.34 | 4.43 | 0.47 | 0.17 |
| warm-3-disabled | 1957.41 | 0.06 | 0.55, met | 38.19, met | 1275.25, missed | 38.19, met | 1957.41, missed | 7.45 | 4.34 | 4.41 | 0.46 | 0.15 |
| warm-3-variations | 1967.95 | 0.06 | 1.02, met | 39.26, met | 1285.71, missed | 39.26, met | 1967.95, missed | 7.49 | 4.34 | 4.41 | 0.46 | 0.16 |
| warm-3-roll | 1503.12 | 0.07 | 0.64, met | 39.48, met | 1284.54, missed | 39.48, met | 1503.12, missed | 7.43 | 4.10 | 4.18 | 0.44 | 0.11 |
| warm-3-grid | 2213.97 | 0.06 | 1.03, met | 39.87, met | 1540.39, missed | 39.87, met | 2213.97, missed | 7.46 | 3.84 | 3.90 | 0.43 | 0.15 |
| warm-3-powered | 1335.34 | 0.05 | 0.67, met | 39.72, met | 658.83, missed | 39.72, met | 1335.34, missed | 7.44 | 4.36 | 4.44 | 0.47 | 0.13 |


| Sample | Longest measured path stage | Stage s | Roll wave s | VSM tail s | Flow5 s | Evidence packaging s | Verification s | Cleanup s | Largest wave wait | Queue and preparation s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cold-disabled | variations | 926.93 | 680.63 | 0.00 | 15.99 | 0.39 | 5.04 | 0.05 | variations | 755.73 |
| cold-variations | variations | 878.80 | 653.40 | 0.00 | 15.87 | 0.37 | 4.96 | 0.05 | variations | 717.07 |
| cold-roll | variations | 863.22 | 195.64 | 0.00 | 15.85 | 0.26 | 3.80 | 0.04 | variations | 707.39 |
| cold-grid | variations | 868.78 | 643.59 | 0.00 | 15.56 | 0.43 | 4.68 | 0.05 | variations | 717.11 |
| cold-powered | roll | 646.04 | 646.04 | 0.00 | 15.50 | 0.30 | 3.65 | 0.04 | roll | 578.15 |
| warm-1-disabled | variations | 869.96 | 650.21 | 0.00 | 16.27 | 0.38 | 5.17 | 0.05 | variations | 711.55 |
| warm-1-variations | variations | 867.43 | 653.98 | 0.00 | 15.71 | 0.38 | 4.83 | 0.05 | variations | 713.12 |
| warm-1-roll | variations | 862.12 | 197.96 | 0.00 | 15.69 | 0.28 | 3.79 | 0.05 | variations | 708.07 |
| warm-1-grid | variations | 874.81 | 656.81 | 0.00 | 16.26 | 1.82 | 5.19 | 0.08 | variations | 716.26 |
| warm-1-powered | roll | 657.12 | 657.12 | 0.00 | 15.87 | 0.27 | 3.86 | 0.05 | roll | 585.87 |
| warm-2-variations | variations | 874.25 | 663.19 | 0.00 | 15.98 | 0.45 | 5.42 | 0.07 | variations | 716.32 |
| warm-2-roll | variations | 877.63 | 197.78 | 0.00 | 15.88 | 0.30 | 3.68 | 0.05 | variations | 717.08 |
| warm-2-grid | variations | 873.15 | 658.34 | 0.00 | 16.16 | 0.44 | 5.12 | 0.07 | variations | 717.68 |
| warm-2-powered | roll | 657.69 | 657.69 | 0.00 | 16.57 | 0.28 | 4.03 | 0.05 | roll | 590.12 |
| warm-2-disabled | variations | 876.74 | 653.17 | 0.00 | 16.15 | 0.37 | 4.98 | 0.07 | variations | 720.33 |
| warm-3-disabled | variations | 877.83 | 660.48 | 0.00 | 15.95 | 0.39 | 5.04 | 0.06 | variations | 715.95 |
| warm-3-variations | variations | 880.27 | 660.34 | 0.00 | 16.11 | 0.36 | 5.10 | 0.07 | variations | 721.97 |
| warm-3-roll | variations | 878.40 | 198.53 | 0.00 | 15.70 | 0.32 | 3.80 | 0.05 | variations | 717.94 |
| warm-3-grid | variations | 877.34 | 651.94 | 0.00 | 16.12 | 0.45 | 4.75 | 0.06 | variations | 722.75 |
| warm-3-powered | roll | 654.95 | 654.95 | 0.00 | 16.15 | 0.64 | 4.51 | 0.04 | roll | 585.38 |


| Sample | Phase | Rows | Dispatched | Reused | Declared gaps | Estimate only | AVL states | Native invocations | Supported strips |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cold-disabled | cruise | 24 | 24 | 0 | 0 | 0 | 60 | 60 | 9120/9120 |
| cold-disabled | fast | 12 | 12 | 0 | 0 | 0 | 29 | 29 | 4560/4560 |
| cold-disabled | launch | 48 | 32 | 0 | 16 | 0 | 80 | 80 | 11666/12160 |
| cold-disabled | static | 6 | 6 | 0 | 0 | 0 | 0 | 0 | — |
| cold-disabled | grid | 9 | 8 | 1 | 0 | 0 | 8 | 8 | 3420/3420 |
| cold-disabled | roll | 48 | 48 | 0 | 0 | 0 | 96 | 96 | — |
| cold-grid | cruise | 24 | 24 | 0 | 0 | 0 | 60 | 60 | 9120/9120 |
| cold-grid | fast | 12 | 12 | 0 | 0 | 0 | 29 | 29 | 4560/4560 |
| cold-grid | launch | 48 | 32 | 0 | 16 | 0 | 80 | 80 | 11666/12160 |
| cold-grid | static | 6 | 6 | 0 | 0 | 0 | 0 | 0 | — |
| cold-grid | grid | 9 | 8 | 1 | 0 | 0 | 8 | 8 | 3420/3420 |
| cold-grid | roll | 48 | 48 | 0 | 0 | 0 | 96 | 96 | — |
| cold-powered | cruise | 24 | 24 | 0 | 0 | 0 | 24 | 24 | 9120/9120 |
| cold-powered | fast | 12 | 12 | 0 | 0 | 0 | 12 | 12 | 4560/4560 |
| cold-powered | launch | 48 | 32 | 0 | 16 | 0 | 38 | 38 | 11666/12160 |
| cold-powered | static | 6 | 6 | 0 | 0 | 0 | 0 | 0 | — |
| cold-powered | grid | 9 | 8 | 1 | 0 | 0 | 8 | 8 | 3420/3420 |
| cold-powered | roll | 48 | 48 | 0 | 0 | 0 | 96 | 96 | — |
| cold-roll | cruise | 24 | 24 | 0 | 0 | 0 | 60 | 60 | 9120/9120 |
| cold-roll | fast | 12 | 12 | 0 | 0 | 0 | 29 | 29 | 4560/4560 |
| cold-roll | launch | 48 | 32 | 0 | 16 | 0 | 80 | 80 | 11666/12160 |
| cold-roll | static | 6 | 6 | 0 | 0 | 0 | 0 | 0 | — |
| cold-roll | grid | 9 | 8 | 1 | 0 | 0 | 8 | 8 | 3420/3420 |
| cold-roll | roll | 48 | 12 | 0 | 0 | 36 | 24 | 24 | — |
| cold-variations | cruise | 24 | 24 | 0 | 0 | 0 | 60 | 60 | 9120/9120 |
| cold-variations | fast | 12 | 12 | 0 | 0 | 0 | 29 | 29 | 4560/4560 |
| cold-variations | launch | 48 | 32 | 0 | 16 | 0 | 80 | 80 | 11666/12160 |
| cold-variations | static | 6 | 6 | 0 | 0 | 0 | 0 | 0 | — |
| cold-variations | grid | 9 | 8 | 1 | 0 | 0 | 8 | 8 | 3420/3420 |
| cold-variations | roll | 48 | 48 | 0 | 0 | 0 | 96 | 96 | — |

Phase counts and stability below use the first committed sample per arm. Every repeat and its case evidence appear in the release tables.

| Sample | Check | Fail | Marginal | Pass | Unresolved | Conditional | Governing case | Metric | Nominal margin | Worst margin |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cold-disabled | W6 | 24 | 0 | 0 | 0 | 0 | warm-high.cruise.pack_aft.off | Cn_beta | -0.01767 | -0.02325 |
| cold-disabled | W12 | 24 | 0 | 0 | 0 | 0 | warm-high.cruise.pack_aft.off | Dutch roll damping | -0.06188 | -0.10046 |
| cold-grid | W6 | 24 | 0 | 0 | 0 | 0 | warm-high.cruise.pack_aft.off | Cn_beta | -0.01767 | -0.02325 |
| cold-grid | W12 | 24 | 0 | 0 | 0 | 0 | warm-high.cruise.pack_aft.off | Dutch roll damping | -0.06188 | -0.10046 |
| cold-powered | W6 | 24 | 0 | 0 | 0 | 0 | warm-high.cruise.pack_aft.off | Cn_beta | -0.01767 | -0.02325 |
| cold-powered | W12 | 24 | 0 | 0 | 0 | 0 | warm-high.cruise.pack_aft.off | Dutch roll damping | -0.06188 | -0.10046 |
| cold-roll | W6 | 24 | 0 | 0 | 0 | 0 | warm-high.cruise.pack_aft.off | Cn_beta | -0.01767 | -0.02325 |
| cold-roll | W12 | 24 | 0 | 0 | 0 | 0 | warm-high.cruise.pack_aft.off | Dutch roll damping | -0.06188 | -0.10046 |
| cold-variations | W6 | 24 | 0 | 0 | 0 | 0 | warm-high.cruise.pack_aft.off | Cn_beta | -0.01767 | -0.02325 |
| cold-variations | W12 | 24 | 0 | 0 | 0 | 0 | warm-high.cruise.pack_aft.off | Dutch roll damping | -0.06188 | -0.10046 |


| Sample | VSM | VSM calls | Flow5 | Flow5 calls | Selected outcomes | Flow5 s |
| --- | --- | --- | --- | --- | --- | --- |
| cold-disabled | operating_support_gap | attempted_states 9, lifting_line_calls 0, matrix_builds 17, native_calls 17, picard_loops 17, picard_updates 6982, polar_calls 13, polar_operating_points 182689, re_refresh_row_clips 0, refinement_allowance 4, refinements 0, requested_states 9, retries 0, reynolds_updates 8, supported_states 4, trial_angle_clips 20836, trial_angle_queries 446848, xfoil_calls 0 | enabled | cases 2, native_invocations 4, operating_points 12, retries 0 | climb compared, cruise compared | 15.99 |
| cold-grid | operating_support_gap | attempted_states 9, lifting_line_calls 0, matrix_builds 17, native_calls 17, picard_loops 17, picard_updates 6982, polar_calls 13, polar_operating_points 182689, re_refresh_row_clips 0, refinement_allowance 4, refinements 0, requested_states 9, retries 0, reynolds_updates 8, supported_states 4, trial_angle_clips 20836, trial_angle_queries 446848, xfoil_calls 0 | enabled | cases 2, native_invocations 4, operating_points 12, retries 0 | climb compared, cruise compared | 15.56 |
| cold-powered | operating_support_gap | attempted_states 9, lifting_line_calls 0, matrix_builds 17, native_calls 17, picard_loops 17, picard_updates 6982, polar_calls 13, polar_operating_points 182689, re_refresh_row_clips 0, refinement_allowance 4, refinements 0, requested_states 9, retries 0, reynolds_updates 8, supported_states 4, trial_angle_clips 20836, trial_angle_queries 446848, xfoil_calls 0 | enabled | cases 2, native_invocations 4, operating_points 12, retries 0 | climb compared, cruise compared | 15.50 |
| cold-roll | operating_support_gap | attempted_states 9, lifting_line_calls 0, matrix_builds 17, native_calls 17, picard_loops 17, picard_updates 6982, polar_calls 13, polar_operating_points 182689, re_refresh_row_clips 0, refinement_allowance 4, refinements 0, requested_states 9, retries 0, reynolds_updates 8, supported_states 4, trial_angle_clips 20836, trial_angle_queries 446848, xfoil_calls 0 | enabled | cases 2, native_invocations 4, operating_points 12, retries 0 | climb compared, cruise compared | 15.85 |
| cold-variations | operating_support_gap | attempted_states 9, lifting_line_calls 0, matrix_builds 17, native_calls 17, picard_loops 17, picard_updates 6982, polar_calls 13, polar_operating_points 182689, re_refresh_row_clips 0, refinement_allowance 4, refinements 0, requested_states 9, retries 0, reynolds_updates 8, supported_states 4, trial_angle_clips 20836, trial_angle_queries 446848, xfoil_calls 0 | enabled | cases 2, native_invocations 4, operating_points 12, retries 0 | climb compared, cruise compared | 15.87 |


| Sample | Reference | Applicability differences | Decision differences | Nominal roll replacements | Coverage differences | Rows outside numerical tolerance | Rows with added or missing values | Rows with incompatible values | Held-outs with differences | Gate findings | Review items | Evidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cold-disabled | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-cold-disabled-vs-m3.json.gz) |
| cold-variations | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-cold-variations-vs-m3.json.gz) |
| cold-variations | disabled | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-cold-variations-vs-disabled.json.gz) |
| cold-roll | m3 | 0 | 0 | 36 | 0 | 0 | 36 | 0 | 0/7 | 0 | 0 | [Cases](single-cold-roll-vs-m3.json.gz) |
| cold-roll | disabled | 0 | 0 | 36 | 0 | 0 | 36 | 0 | 0/7 | 0 | 0 | [Cases](single-cold-roll-vs-disabled.json.gz) |
| cold-grid | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-cold-grid-vs-m3.json.gz) |
| cold-grid | disabled | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-cold-grid-vs-disabled.json.gz) |
| cold-powered | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-cold-powered-vs-m3.json.gz) |
| cold-powered | disabled | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 1 | [Cases](single-cold-powered-vs-disabled.json.gz) |
| warm-1-disabled | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-1-disabled-vs-m3.json.gz) |
| warm-1-variations | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-1-variations-vs-m3.json.gz) |
| warm-1-variations | disabled | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-1-variations-vs-disabled.json.gz) |
| warm-1-roll | m3 | 0 | 0 | 36 | 0 | 0 | 36 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-1-roll-vs-m3.json.gz) |
| warm-1-roll | disabled | 0 | 0 | 36 | 0 | 0 | 36 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-1-roll-vs-disabled.json.gz) |
| warm-1-grid | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-1-grid-vs-m3.json.gz) |
| warm-1-grid | disabled | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-1-grid-vs-disabled.json.gz) |
| warm-1-powered | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-1-powered-vs-m3.json.gz) |
| warm-1-powered | disabled | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 1 | [Cases](single-warm-1-powered-vs-disabled.json.gz) |
| warm-2-variations | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-2-variations-vs-m3.json.gz) |
| warm-2-variations | disabled | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-2-variations-vs-disabled.json.gz) |
| warm-2-roll | m3 | 0 | 0 | 36 | 0 | 0 | 36 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-2-roll-vs-m3.json.gz) |
| warm-2-roll | disabled | 0 | 0 | 36 | 0 | 0 | 36 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-2-roll-vs-disabled.json.gz) |
| warm-2-grid | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-2-grid-vs-m3.json.gz) |
| warm-2-grid | disabled | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-2-grid-vs-disabled.json.gz) |
| warm-2-powered | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-2-powered-vs-m3.json.gz) |
| warm-2-powered | disabled | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 1 | [Cases](single-warm-2-powered-vs-disabled.json.gz) |
| warm-2-disabled | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-2-disabled-vs-m3.json.gz) |
| warm-3-disabled | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-3-disabled-vs-m3.json.gz) |
| warm-3-variations | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-3-variations-vs-m3.json.gz) |
| warm-3-variations | disabled | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-3-variations-vs-disabled.json.gz) |
| warm-3-roll | m3 | 0 | 0 | 36 | 0 | 0 | 36 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-3-roll-vs-m3.json.gz) |
| warm-3-roll | disabled | 0 | 0 | 36 | 0 | 0 | 36 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-3-roll-vs-disabled.json.gz) |
| warm-3-grid | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-3-grid-vs-m3.json.gz) |
| warm-3-grid | disabled | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-3-grid-vs-disabled.json.gz) |
| warm-3-powered | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](single-warm-3-powered-vs-m3.json.gz) |
| warm-3-powered | disabled | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 1 | [Cases](single-warm-3-powered-vs-disabled.json.gz) |

Nominal selective roll schedules estimate all eligible settings and begin with 12 direct commands. Estimate-only settings stay visible. A missed governing direct setting disqualifies the trial even when its row still has an estimate.

| Sample | Direct settings | Candidate direct | Estimate only | Direct AVL states | Candidate AVL states | Direct governor | Candidate governor | Candidate baseline rank | Direct governor measured |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cold-roll | 48 | 12 | 36 | 96 | 24 | warm-expected.launch.initial.off.roll.minus.low (2.64°) | warm-expected.launch.initial.off.roll.minus.low (2.64°) | 1 | yes |
| warm-1-roll | 48 | 12 | 36 | 96 | 24 | warm-expected.launch.initial.off.roll.minus.low (2.64°) | warm-expected.launch.initial.off.roll.minus.low (2.64°) | 1 | yes |
| warm-2-roll | 48 | 12 | 36 | 96 | 24 | warm-expected.launch.initial.off.roll.minus.low (2.64°) | warm-expected.launch.initial.off.roll.minus.low (2.64°) | 1 | yes |
| warm-3-roll | 48 | 12 | 36 | 96 | 24 | warm-expected.launch.initial.off.roll.minus.low (2.64°) | warm-expected.launch.initial.off.roll.minus.low (2.64°) | 1 | yes |

The estimator comparison uses the direct AVL probe at the balanced roll command for incidence. It includes both scheduled direct checks and estimate-only settings. Raw paired case tables retain the original top-level fields and their availability flags.

| Sample | Estimator quantity | Maximum absolute error ° | Case | Tolerance ° | All estimates | Estimates selected for direct checks | Incomparable rows |
| --- | --- | --- | --- | --- | --- | --- | --- |
| cold-roll | required_roll_deg | 0.00650 | warm-expected.launch.established.level.roll.plus.low | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| cold-roll | alpha_deg | 0.00833 | warm-expected.launch.initial.off.roll.plus.low | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| cold-roll | pitch_deg | 0.00000 | warm-expected.launch.initial.steady.roll.plus.nominal | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| cold-roll | travel_margin_deg | 0.00650 | warm-expected.launch.established.level.roll.plus.low | — | — | — | — |
| warm-1-roll | required_roll_deg | 0.00650 | warm-expected.launch.established.level.roll.plus.low | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| warm-1-roll | alpha_deg | 0.00833 | warm-expected.launch.initial.off.roll.plus.low | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| warm-1-roll | pitch_deg | 0.00000 | warm-expected.launch.initial.steady.roll.plus.nominal | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| warm-1-roll | travel_margin_deg | 0.00650 | warm-expected.launch.established.level.roll.plus.low | — | — | — | — |
| warm-2-roll | required_roll_deg | 0.00650 | warm-expected.launch.established.level.roll.plus.low | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| warm-2-roll | alpha_deg | 0.00833 | warm-expected.launch.initial.off.roll.plus.low | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| warm-2-roll | pitch_deg | 0.00000 | warm-expected.launch.initial.steady.roll.plus.nominal | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| warm-2-roll | travel_margin_deg | 0.00650 | warm-expected.launch.established.level.roll.plus.low | — | — | — | — |
| warm-3-roll | required_roll_deg | 0.00650 | warm-expected.launch.established.level.roll.plus.low | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| warm-3-roll | alpha_deg | 0.00833 | warm-expected.launch.initial.off.roll.plus.low | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| warm-3-roll | pitch_deg | 0.00000 | warm-expected.launch.initial.steady.roll.plus.nominal | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| warm-3-roll | travel_margin_deg | 0.00650 | warm-expected.launch.established.level.roll.plus.low | — | — | — | — |


| Sample | Speed m/s | Checked / total | Disabled matrix governor | Estimated governor | Candidate measured governor | Disabled governor measured |
| --- | --- | --- | --- | --- | --- | --- |
| cold-roll | 8 | 6/24 | warm-expected.launch.initial.off.roll.minus.low (2.63962°) | warm-expected.launch.initial.off.roll.minus.low (2.63981°) | warm-expected.launch.initial.off.roll.minus.low (2.63962°) | yes |
| cold-roll | 10 | 6/24 | warm-expected.launch.established.off.roll.minus.nominal (2.78787°) | warm-expected.launch.established.off.roll.minus.low (2.78466°) | warm-expected.launch.established.off.roll.minus.nominal (2.78787°) | yes |
| warm-1-roll | 8 | 6/24 | warm-expected.launch.initial.off.roll.minus.low (2.63962°) | warm-expected.launch.initial.off.roll.minus.low (2.63981°) | warm-expected.launch.initial.off.roll.minus.low (2.63962°) | yes |
| warm-1-roll | 10 | 6/24 | warm-expected.launch.established.off.roll.minus.nominal (2.78787°) | warm-expected.launch.established.off.roll.minus.low (2.78466°) | warm-expected.launch.established.off.roll.minus.nominal (2.78787°) | yes |
| warm-2-roll | 8 | 6/24 | warm-expected.launch.initial.off.roll.minus.low (2.63962°) | warm-expected.launch.initial.off.roll.minus.low (2.63981°) | warm-expected.launch.initial.off.roll.minus.low (2.63962°) | yes |
| warm-2-roll | 10 | 6/24 | warm-expected.launch.established.off.roll.minus.nominal (2.78787°) | warm-expected.launch.established.off.roll.minus.low (2.78466°) | warm-expected.launch.established.off.roll.minus.nominal (2.78787°) | yes |
| warm-3-roll | 8 | 6/24 | warm-expected.launch.initial.off.roll.minus.low (2.63962°) | warm-expected.launch.initial.off.roll.minus.low (2.63981°) | warm-expected.launch.initial.off.roll.minus.low (2.63962°) | yes |
| warm-3-roll | 10 | 6/24 | warm-expected.launch.established.off.roll.minus.nominal (2.78787°) | warm-expected.launch.established.off.roll.minus.low (2.78466°) | warm-expected.launch.established.off.roll.minus.nominal (2.78787°) | yes |


| Sample | Work | Observed execution | Direct AVL states | Candidate AVL states |
| --- | --- | --- | --- | --- |
| cold-variations | Variation cold-expected | 0/15 direct initial-angle seeds | 38 | 38 |
| cold-variations | Variation cold-high | 1/15 direct initial-angle seeds | 23 | 23 |
| cold-variations | Variation cold-low | 0/15 direct initial-angle seeds | 25 | 25 |
| cold-variations | Variation warm-high | 0/15 direct initial-angle seeds | 22 | 22 |
| cold-variations | Variation warm-low | 0/15 direct initial-angle seeds | 25 | 25 |
| cold-grid | Discrete CG | 9 estimated; 0 estimate-only | — | — |
| cold-powered | Powered level | 27 first-pass, 3 support-gap | 113 | 30 |
| cold-powered | Powered full | 1 corrected, 2 first-pass, 1 support-gap | 10 | 6 |
| cold-powered | Powered steady | 4 corrected | 16 | 8 |
| warm-1-variations | Variation cold-expected | 0/15 direct initial-angle seeds | 38 | 38 |
| warm-1-variations | Variation cold-high | 1/15 direct initial-angle seeds | 23 | 23 |
| warm-1-variations | Variation cold-low | 0/15 direct initial-angle seeds | 25 | 25 |
| warm-1-variations | Variation warm-high | 0/15 direct initial-angle seeds | 22 | 22 |
| warm-1-variations | Variation warm-low | 0/15 direct initial-angle seeds | 25 | 25 |
| warm-1-grid | Discrete CG | 9 estimated; 0 estimate-only | — | — |
| warm-1-powered | Powered level | 27 first-pass, 3 support-gap | 113 | 30 |
| warm-1-powered | Powered full | 1 corrected, 2 first-pass, 1 support-gap | 10 | 6 |
| warm-1-powered | Powered steady | 4 corrected | 16 | 8 |
| warm-2-variations | Variation cold-expected | 0/15 direct initial-angle seeds | 38 | 38 |
| warm-2-variations | Variation cold-high | 1/15 direct initial-angle seeds | 23 | 23 |
| warm-2-variations | Variation cold-low | 0/15 direct initial-angle seeds | 25 | 25 |
| warm-2-variations | Variation warm-high | 0/15 direct initial-angle seeds | 22 | 22 |
| warm-2-variations | Variation warm-low | 0/15 direct initial-angle seeds | 25 | 25 |
| warm-2-grid | Discrete CG | 9 estimated; 0 estimate-only | — | — |
| warm-2-powered | Powered level | 27 first-pass, 3 support-gap | 113 | 30 |
| warm-2-powered | Powered full | 1 corrected, 2 first-pass, 1 support-gap | 10 | 6 |
| warm-2-powered | Powered steady | 4 corrected | 16 | 8 |
| warm-3-variations | Variation cold-expected | 0/15 direct initial-angle seeds | 38 | 38 |
| warm-3-variations | Variation cold-high | 1/15 direct initial-angle seeds | 23 | 23 |
| warm-3-variations | Variation cold-low | 0/15 direct initial-angle seeds | 25 | 25 |
| warm-3-variations | Variation warm-high | 0/15 direct initial-angle seeds | 22 | 22 |
| warm-3-variations | Variation warm-low | 0/15 direct initial-angle seeds | 25 | 25 |
| warm-3-grid | Discrete CG | 9 estimated; 0 estimate-only | — | — |
| warm-3-powered | Powered level | 27 first-pass, 3 support-gap | 113 | 30 |
| warm-3-powered | Powered full | 1 corrected, 2 first-pass, 1 support-gap | 10 | 6 |
| warm-3-powered | Powered steady | 4 corrected | 16 | 8 |


## combined

Source revision `608769b07e63153b27e574436b63942ca8b8d9f2`. Logical CPUs 0,1,2,3,4,5,6,7 with 5 workers.
8 committed, 0 pending. 0 separate recovery conditioning requests.

| Arm | Samples | Cold s | Warm median [range] s | Observed warm Δ % | Warm peak sampled RSS GiB | Mean occupied workers | Correctness disposition | Timing band |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| disabled | 4/4 | 2022.96 | 1920.86 [1916.26, 1932.94] | — | 7.47 [7.35, 7.48] | 4.36 [4.35, 4.37] | direct reference | — |
| powered+roll | 4/4 | 865.77 | 858.70 [851.18, 862.30] | -55.30 | 7.37 [7.27, 7.38] | 3.99 [3.97, 3.99] | decision and coverage review required | faster |

M3 solver package `61de69c286899a8ef436d25062201e0895aa2715f57fd659e51e56593eecfdf5`. M4 solver package `099f646f1fb73467bb5c74c63ae70efdeca9dd926cc2448e0ca3faa7497796b2`.
Warm medians use the committed samples shown. Paired percentage changes require all three warm pairs. Startup is the sampled service startup duration and can repeat within that service. Provenance packaging is outside the receipt time.

| Sample | Receipt s | Startup s | Geometry ≤10 s | Aero ≤60 s | CG and stability ≤90 s | Low speed ≤150 s | Routine ≤300 s | Peak service GiB | Workers busy | Mean busy CPUs | Provenance s | Result publication s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cold-disabled | 2022.96 | 0.06 | 1.28, met | 39.52, met | 1337.47, missed | 39.52, met | 2022.96, missed | 7.18 | 4.30 | 4.37 | 0.44 | 0.17 |
| cold-powered+roll | 865.77 | 0.06 | 1.25, met | 39.69, met | 652.73, missed | 39.69, met | 865.77, missed | 7.14 | 3.95 | 4.03 | 0.48 | 0.09 |
| warm-1-disabled | 1932.94 | 0.06 | 0.43, met | 38.47, met | 1259.17, missed | 38.47, met | 1932.94, missed | 7.35 | 4.37 | 4.44 | 0.43 | 0.15 |
| warm-1-powered+roll | 858.70 | 0.06 | 0.44, met | 38.68, met | 645.88, missed | 38.68, met | 858.70, missed | 7.27 | 3.99 | 4.06 | 0.47 | 0.09 |
| warm-2-powered+roll | 862.30 | 0.06 | 0.43, met | 38.47, met | 647.17, missed | 38.47, met | 862.30, missed | 7.37 | 3.97 | 4.04 | 0.48 | 0.08 |
| warm-2-disabled | 1920.86 | 0.06 | 0.43, met | 38.67, met | 1249.71, missed | 38.67, met | 1920.86, missed | 7.47 | 4.35 | 4.42 | 0.43 | 0.17 |
| warm-3-disabled | 1916.26 | 0.06 | 0.57, met | 38.41, met | 1254.96, missed | 38.41, met | 1916.26, missed | 7.48 | 4.36 | 4.42 | 0.58 | 0.15 |
| warm-3-powered+roll | 851.18 | 0.06 | 0.56, met | 38.21, met | 640.48, missed | 38.21, met | 851.18, missed | 7.38 | 3.99 | 4.06 | 0.47 | 0.09 |


| Sample | Longest measured path stage | Stage s | Roll wave s | VSM tail s | Flow5 s | Evidence packaging s | Verification s | Cleanup s | Largest wave wait | Queue and preparation s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cold-disabled | variations | 926.82 | 663.75 | 0.00 | 15.84 | 0.42 | 5.16 | 0.06 | variations | 753.68 |
| cold-powered+roll | variations | 391.54 | 194.35 | 0.00 | 15.78 | 0.21 | 2.51 | 0.04 | variations | 321.86 |
| warm-1-disabled | variations | 865.80 | 652.04 | 0.00 | 15.93 | 0.41 | 5.08 | 0.05 | variations | 711.82 |
| warm-1-powered+roll | variations | 388.59 | 194.26 | 0.00 | 15.66 | 0.17 | 2.56 | 0.04 | variations | 320.79 |
| warm-2-powered+roll | variations | 390.22 | 196.39 | 0.00 | 15.63 | 0.18 | 2.68 | 0.04 | variations | 321.35 |
| warm-2-disabled | variations | 858.04 | 649.48 | 0.00 | 15.72 | 0.66 | 4.96 | 0.06 | variations | 704.29 |
| warm-3-disabled | variations | 860.00 | 639.89 | 0.00 | 15.85 | 0.40 | 4.87 | 0.06 | variations | 705.90 |
| warm-3-powered+roll | variations | 387.24 | 192.18 | 0.00 | 15.61 | 0.15 | 2.57 | 0.04 | variations | 321.81 |


| Sample | Phase | Rows | Dispatched | Reused | Declared gaps | Estimate only | AVL states | Native invocations | Supported strips |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cold-disabled | cruise | 24 | 24 | 0 | 0 | 0 | 60 | 60 | 9120/9120 |
| cold-disabled | fast | 12 | 12 | 0 | 0 | 0 | 29 | 29 | 4560/4560 |
| cold-disabled | launch | 48 | 32 | 0 | 16 | 0 | 80 | 80 | 11666/12160 |
| cold-disabled | static | 6 | 6 | 0 | 0 | 0 | 0 | 0 | — |
| cold-disabled | grid | 9 | 8 | 1 | 0 | 0 | 8 | 8 | 3420/3420 |
| cold-disabled | roll | 48 | 48 | 0 | 0 | 0 | 96 | 96 | — |
| cold-powered+roll | cruise | 24 | 24 | 0 | 0 | 0 | 24 | 24 | 9120/9120 |
| cold-powered+roll | fast | 12 | 12 | 0 | 0 | 0 | 12 | 12 | 4560/4560 |
| cold-powered+roll | launch | 48 | 32 | 0 | 16 | 0 | 38 | 38 | 11666/12160 |
| cold-powered+roll | static | 6 | 6 | 0 | 0 | 0 | 0 | 0 | — |
| cold-powered+roll | grid | 9 | 8 | 1 | 0 | 0 | 8 | 8 | 3420/3420 |
| cold-powered+roll | roll | 48 | 12 | 0 | 0 | 36 | 24 | 24 | — |

Phase counts and stability below use the first committed sample per arm. Every repeat and its case evidence appear in the release tables.

| Sample | Check | Fail | Marginal | Pass | Unresolved | Conditional | Governing case | Metric | Nominal margin | Worst margin |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cold-disabled | W6 | 24 | 0 | 0 | 0 | 0 | warm-high.cruise.pack_aft.off | Cn_beta | -0.01767 | -0.02325 |
| cold-disabled | W12 | 24 | 0 | 0 | 0 | 0 | warm-high.cruise.pack_aft.off | Dutch roll damping | -0.06188 | -0.10046 |
| cold-powered+roll | W6 | 24 | 0 | 0 | 0 | 0 | warm-high.cruise.pack_aft.off | Cn_beta | -0.01767 | -0.02325 |
| cold-powered+roll | W12 | 24 | 0 | 0 | 0 | 0 | warm-high.cruise.pack_aft.off | Dutch roll damping | -0.06188 | -0.10046 |


| Sample | VSM | VSM calls | Flow5 | Flow5 calls | Selected outcomes | Flow5 s |
| --- | --- | --- | --- | --- | --- | --- |
| cold-disabled | operating_support_gap | attempted_states 9, lifting_line_calls 0, matrix_builds 17, native_calls 17, picard_loops 17, picard_updates 6982, polar_calls 13, polar_operating_points 182689, re_refresh_row_clips 0, refinement_allowance 4, refinements 0, requested_states 9, retries 0, reynolds_updates 8, supported_states 4, trial_angle_clips 20836, trial_angle_queries 446848, xfoil_calls 0 | enabled | cases 2, native_invocations 4, operating_points 12, retries 0 | climb compared, cruise compared | 15.84 |
| cold-powered+roll | operating_support_gap | attempted_states 9, lifting_line_calls 0, matrix_builds 17, native_calls 17, picard_loops 17, picard_updates 6982, polar_calls 13, polar_operating_points 182689, re_refresh_row_clips 0, refinement_allowance 4, refinements 0, requested_states 9, retries 0, reynolds_updates 8, supported_states 4, trial_angle_clips 20836, trial_angle_queries 446848, xfoil_calls 0 | enabled | cases 2, native_invocations 4, operating_points 12, retries 0 | climb compared, cruise compared | 15.78 |


| Sample | Reference | Applicability differences | Decision differences | Nominal roll replacements | Coverage differences | Rows outside numerical tolerance | Rows with added or missing values | Rows with incompatible values | Held-outs with differences | Gate findings | Review items | Evidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cold-disabled | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](combined-cold-disabled-vs-m3.json.gz) |
| cold-powered+roll | m3 | 0 | 0 | 36 | 0 | 0 | 36 | 0 | 0/7 | 0 | 0 | [Cases](combined-cold-powered+roll-vs-m3.json.gz) |
| cold-powered+roll | disabled | 0 | 0 | 36 | 0 | 0 | 36 | 0 | 0/7 | 0 | 1 | [Cases](combined-cold-powered+roll-vs-disabled.json.gz) |
| warm-1-disabled | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](combined-warm-1-disabled-vs-m3.json.gz) |
| warm-1-powered+roll | m3 | 0 | 0 | 36 | 0 | 0 | 36 | 0 | 0/7 | 0 | 0 | [Cases](combined-warm-1-powered+roll-vs-m3.json.gz) |
| warm-1-powered+roll | disabled | 0 | 0 | 36 | 0 | 0 | 36 | 0 | 0/7 | 0 | 1 | [Cases](combined-warm-1-powered+roll-vs-disabled.json.gz) |
| warm-2-powered+roll | m3 | 0 | 0 | 36 | 0 | 0 | 36 | 0 | 0/7 | 0 | 0 | [Cases](combined-warm-2-powered+roll-vs-m3.json.gz) |
| warm-2-powered+roll | disabled | 0 | 0 | 36 | 0 | 0 | 36 | 0 | 0/7 | 0 | 1 | [Cases](combined-warm-2-powered+roll-vs-disabled.json.gz) |
| warm-2-disabled | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](combined-warm-2-disabled-vs-m3.json.gz) |
| warm-3-disabled | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](combined-warm-3-disabled-vs-m3.json.gz) |
| warm-3-powered+roll | m3 | 0 | 0 | 36 | 0 | 0 | 36 | 0 | 0/7 | 0 | 0 | [Cases](combined-warm-3-powered+roll-vs-m3.json.gz) |
| warm-3-powered+roll | disabled | 0 | 0 | 36 | 0 | 0 | 36 | 0 | 0/7 | 0 | 1 | [Cases](combined-warm-3-powered+roll-vs-disabled.json.gz) |

Nominal selective roll schedules estimate all eligible settings and begin with 12 direct commands. Estimate-only settings stay visible. A missed governing direct setting disqualifies the trial even when its row still has an estimate.

| Sample | Direct settings | Candidate direct | Estimate only | Direct AVL states | Candidate AVL states | Direct governor | Candidate governor | Candidate baseline rank | Direct governor measured |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cold-powered+roll | 48 | 12 | 36 | 96 | 24 | warm-expected.launch.initial.off.roll.minus.low (2.64°) | warm-expected.launch.initial.off.roll.minus.low (2.64°) | 1 | yes |
| warm-1-powered+roll | 48 | 12 | 36 | 96 | 24 | warm-expected.launch.initial.off.roll.minus.low (2.64°) | warm-expected.launch.initial.off.roll.minus.low (2.64°) | 1 | yes |
| warm-2-powered+roll | 48 | 12 | 36 | 96 | 24 | warm-expected.launch.initial.off.roll.minus.low (2.64°) | warm-expected.launch.initial.off.roll.minus.low (2.64°) | 1 | yes |
| warm-3-powered+roll | 48 | 12 | 36 | 96 | 24 | warm-expected.launch.initial.off.roll.minus.low (2.64°) | warm-expected.launch.initial.off.roll.minus.low (2.64°) | 1 | yes |

The estimator comparison uses the direct AVL probe at the balanced roll command for incidence. It includes both scheduled direct checks and estimate-only settings. Raw paired case tables retain the original top-level fields and their availability flags.

| Sample | Estimator quantity | Maximum absolute error ° | Case | Tolerance ° | All estimates | Estimates selected for direct checks | Incomparable rows |
| --- | --- | --- | --- | --- | --- | --- | --- |
| cold-powered+roll | required_roll_deg | 0.00670 | warm-expected.launch.established.level.roll.plus.low | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| cold-powered+roll | alpha_deg | 0.00833 | warm-expected.launch.initial.off.roll.plus.low | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| cold-powered+roll | pitch_deg | 0.00294 | warm-expected.launch.established.level.roll.plus.nominal | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| cold-powered+roll | travel_margin_deg | 0.00670 | warm-expected.launch.established.level.roll.plus.low | — | — | — | — |
| warm-1-powered+roll | required_roll_deg | 0.00670 | warm-expected.launch.established.level.roll.plus.low | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| warm-1-powered+roll | alpha_deg | 0.00833 | warm-expected.launch.initial.off.roll.plus.low | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| warm-1-powered+roll | pitch_deg | 0.00294 | warm-expected.launch.established.level.roll.plus.nominal | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| warm-1-powered+roll | travel_margin_deg | 0.00670 | warm-expected.launch.established.level.roll.plus.low | — | — | — | — |
| warm-2-powered+roll | required_roll_deg | 0.00670 | warm-expected.launch.established.level.roll.plus.low | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| warm-2-powered+roll | alpha_deg | 0.00833 | warm-expected.launch.initial.off.roll.plus.low | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| warm-2-powered+roll | pitch_deg | 0.00294 | warm-expected.launch.established.level.roll.plus.nominal | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| warm-2-powered+roll | travel_margin_deg | 0.00670 | warm-expected.launch.established.level.roll.plus.low | — | — | — | — |
| warm-3-powered+roll | required_roll_deg | 0.00670 | warm-expected.launch.established.level.roll.plus.low | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| warm-3-powered+roll | alpha_deg | 0.00833 | warm-expected.launch.initial.off.roll.plus.low | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| warm-3-powered+roll | pitch_deg | 0.00294 | warm-expected.launch.established.level.roll.plus.nominal | 0.25 | 48 within / 0 outside | 12 within / 0 outside | 0 |
| warm-3-powered+roll | travel_margin_deg | 0.00670 | warm-expected.launch.established.level.roll.plus.low | — | — | — | — |


| Sample | Speed m/s | Checked / total | Disabled matrix governor | Estimated governor | Candidate measured governor | Disabled governor measured |
| --- | --- | --- | --- | --- | --- | --- |
| cold-powered+roll | 8 | 6/24 | warm-expected.launch.initial.off.roll.minus.low (2.63962°) | warm-expected.launch.initial.off.roll.minus.low (2.63981°) | warm-expected.launch.initial.off.roll.minus.low (2.63962°) | yes |
| cold-powered+roll | 10 | 6/24 | warm-expected.launch.established.off.roll.minus.nominal (2.78787°) | warm-expected.launch.established.off.roll.minus.low (2.78466°) | warm-expected.launch.established.off.roll.minus.nominal (2.78787°) | yes |
| warm-1-powered+roll | 8 | 6/24 | warm-expected.launch.initial.off.roll.minus.low (2.63962°) | warm-expected.launch.initial.off.roll.minus.low (2.63981°) | warm-expected.launch.initial.off.roll.minus.low (2.63962°) | yes |
| warm-1-powered+roll | 10 | 6/24 | warm-expected.launch.established.off.roll.minus.nominal (2.78787°) | warm-expected.launch.established.off.roll.minus.low (2.78466°) | warm-expected.launch.established.off.roll.minus.nominal (2.78787°) | yes |
| warm-2-powered+roll | 8 | 6/24 | warm-expected.launch.initial.off.roll.minus.low (2.63962°) | warm-expected.launch.initial.off.roll.minus.low (2.63981°) | warm-expected.launch.initial.off.roll.minus.low (2.63962°) | yes |
| warm-2-powered+roll | 10 | 6/24 | warm-expected.launch.established.off.roll.minus.nominal (2.78787°) | warm-expected.launch.established.off.roll.minus.low (2.78466°) | warm-expected.launch.established.off.roll.minus.nominal (2.78787°) | yes |
| warm-3-powered+roll | 8 | 6/24 | warm-expected.launch.initial.off.roll.minus.low (2.63962°) | warm-expected.launch.initial.off.roll.minus.low (2.63981°) | warm-expected.launch.initial.off.roll.minus.low (2.63962°) | yes |
| warm-3-powered+roll | 10 | 6/24 | warm-expected.launch.established.off.roll.minus.nominal (2.78787°) | warm-expected.launch.established.off.roll.minus.low (2.78466°) | warm-expected.launch.established.off.roll.minus.nominal (2.78787°) | yes |


| Sample | Work | Observed execution | Direct AVL states | Candidate AVL states |
| --- | --- | --- | --- | --- |
| cold-powered+roll | Powered level | 27 first-pass, 3 support-gap | 113 | 30 |
| cold-powered+roll | Powered full | 1 corrected, 2 first-pass, 1 support-gap | 10 | 6 |
| cold-powered+roll | Powered steady | 4 corrected | 16 | 8 |
| warm-1-powered+roll | Powered level | 27 first-pass, 3 support-gap | 113 | 30 |
| warm-1-powered+roll | Powered full | 1 corrected, 2 first-pass, 1 support-gap | 10 | 6 |
| warm-1-powered+roll | Powered steady | 4 corrected | 16 | 8 |
| warm-2-powered+roll | Powered level | 27 first-pass, 3 support-gap | 113 | 30 |
| warm-2-powered+roll | Powered full | 1 corrected, 2 first-pass, 1 support-gap | 10 | 6 |
| warm-2-powered+roll | Powered steady | 4 corrected | 16 | 8 |
| warm-3-powered+roll | Powered level | 27 first-pass, 3 support-gap | 113 | 30 |
| warm-3-powered+roll | Powered full | 1 corrected, 2 first-pass, 1 support-gap | 10 | 6 |
| warm-3-powered+roll | Powered steady | 4 corrected | 16 | 8 |


## flow-control

Source revision `608769b07e63153b27e574436b63942ca8b8d9f2`. Logical CPUs 0,1,2,3,4,5,6,7 with 5 workers.
8 committed, 0 pending. 0 separate recovery conditioning requests.

| Arm | Samples | Cold s | Warm median [range] s | Observed warm Δ % | Warm peak sampled RSS GiB | Mean occupied workers | Correctness disposition | Timing band |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| disabled | 4/4 | 1944.58 | 1933.32 [1883.12, 1956.53] | — | 7.38 [7.30, 7.41] | 4.38 [4.37, 4.39] | diagnostic timing control only | — |
| flow5 | 4/4 | 1928.96 | 1955.79 [1921.57, 1984.50] | 1.16 | 7.47 [7.36, 7.49] | 4.35 [4.34, 4.35] | diagnostic timing control only | — |

flow5 advancement band withheld. Routine case ledger incomplete or scope differs. Eligible flow5 diagnostic coverage missing or changed.
M3 solver package `61de69c286899a8ef436d25062201e0895aa2715f57fd659e51e56593eecfdf5`. M4 solver package `099f646f1fb73467bb5c74c63ae70efdeca9dd926cc2448e0ca3faa7497796b2`.
Warm medians use the committed samples shown. Paired percentage changes require all three warm pairs. Startup is the sampled service startup duration and can repeat within that service. Provenance packaging is outside the receipt time.

| Sample | Receipt s | Startup s | Geometry ≤10 s | Aero ≤60 s | CG and stability ≤90 s | Low speed ≤150 s | Routine ≤300 s | Peak service GiB | Workers busy | Mean busy CPUs | Provenance s | Result publication s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cold-disabled | 1944.58 | 0.06 | 1.20, met | 42.65, met | 1281.78, missed | 42.65, met | unmeasured | 7.18 | 4.37 | 4.43 | 0.46 | 0.18 |
| cold-flow5 | 1928.96 | 0.06 | 1.20, met | 39.84, met | 1266.25, missed | 39.84, met | 1928.96, missed | 7.18 | 4.33 | 4.40 | 0.45 | 0.16 |
| warm-1-disabled | 1883.12 | 0.06 | 0.46, met | 38.70, met | 1242.23, missed | 38.70, met | unmeasured | 7.30 | 4.39 | 4.44 | 0.47 | 0.16 |
| warm-1-flow5 | 1921.57 | 0.06 | 0.45, met | 37.89, met | 1251.05, missed | 37.89, met | 1921.57, missed | 7.36 | 4.35 | 4.42 | 0.47 | 0.16 |
| warm-2-flow5 | 1984.50 | 0.06 | 0.43, met | 39.08, met | 1294.15, missed | 39.08, met | 1984.50, missed | 7.47 | 4.35 | 4.41 | 0.48 | 0.35 |
| warm-2-disabled | 1956.53 | 0.06 | 0.77, met | 39.21, met | 1286.36, missed | 39.21, met | unmeasured | 7.41 | 4.37 | 4.43 | 0.55 | 0.18 |
| warm-3-disabled | 1933.32 | 0.06 | 0.61, met | 39.06, met | 1270.17, missed | 39.06, met | unmeasured | 7.38 | 4.38 | 4.44 | 0.60 | 0.16 |
| warm-3-flow5 | 1955.79 | 0.06 | 0.53, met | 39.17, met | 1274.53, missed | 39.17, met | 1955.79, missed | 7.49 | 4.34 | 4.41 | 0.42 | 0.15 |


| Sample | Longest measured path stage | Stage s | Roll wave s | VSM tail s | Flow5 s | Evidence packaging s | Verification s | Cleanup s | Largest wave wait | Queue and preparation s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cold-disabled | variations | 869.20 | 656.90 | 0.00 | 0.00 | 0.38 | 5.20 | 0.05 | variations | 712.24 |
| cold-flow5 | variations | 865.19 | 641.06 | 0.00 | 15.92 | 0.38 | 5.05 | 0.06 | variations | 710.55 |
| warm-1-disabled | variations | 853.88 | 635.59 | 0.00 | 0.00 | 0.40 | 4.61 | 0.06 | variations | 706.03 |
| warm-1-flow5 | variations | 861.33 | 648.88 | 0.00 | 15.98 | 0.41 | 4.96 | 0.06 | variations | 705.08 |
| warm-2-flow5 | variations | 888.14 | 667.24 | 0.00 | 15.57 | 1.51 | 5.53 | 0.06 | variations | 722.56 |
| warm-2-disabled | variations | 880.70 | 663.12 | 0.00 | 0.00 | 1.95 | 4.76 | 0.06 | variations | 720.25 |
| warm-3-disabled | variations | 871.14 | 657.79 | 0.00 | 0.00 | 0.40 | 4.66 | 0.06 | variations | 715.30 |
| warm-3-flow5 | variations | 874.87 | 659.78 | 0.00 | 15.82 | 0.41 | 4.96 | 0.05 | variations | 714.70 |


| Sample | Phase | Rows | Dispatched | Reused | Declared gaps | Estimate only | AVL states | Native invocations | Supported strips |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cold-disabled | cruise | 24 | 24 | 0 | 0 | 0 | 60 | 60 | 9120/9120 |
| cold-disabled | fast | 12 | 12 | 0 | 0 | 0 | 29 | 29 | 4560/4560 |
| cold-disabled | launch | 48 | 32 | 0 | 16 | 0 | 80 | 80 | 11666/12160 |
| cold-disabled | static | 6 | 6 | 0 | 0 | 0 | 0 | 0 | — |
| cold-disabled | grid | 9 | 8 | 1 | 0 | 0 | 8 | 8 | 3420/3420 |
| cold-disabled | roll | 48 | 48 | 0 | 0 | 0 | 96 | 96 | — |
| cold-flow5 | cruise | 24 | 24 | 0 | 0 | 0 | 60 | 60 | 9120/9120 |
| cold-flow5 | fast | 12 | 12 | 0 | 0 | 0 | 29 | 29 | 4560/4560 |
| cold-flow5 | launch | 48 | 32 | 0 | 16 | 0 | 80 | 80 | 11666/12160 |
| cold-flow5 | static | 6 | 6 | 0 | 0 | 0 | 0 | 0 | — |
| cold-flow5 | grid | 9 | 8 | 1 | 0 | 0 | 8 | 8 | 3420/3420 |
| cold-flow5 | roll | 48 | 48 | 0 | 0 | 0 | 96 | 96 | — |

Phase counts and stability below use the first committed sample per arm. Every repeat and its case evidence appear in the release tables.

| Sample | Check | Fail | Marginal | Pass | Unresolved | Conditional | Governing case | Metric | Nominal margin | Worst margin |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cold-disabled | W6 | 24 | 0 | 0 | 0 | 0 | warm-high.cruise.pack_aft.off | Cn_beta | -0.01767 | -0.02325 |
| cold-disabled | W12 | 24 | 0 | 0 | 0 | 0 | warm-high.cruise.pack_aft.off | Dutch roll damping | -0.06188 | -0.10046 |
| cold-flow5 | W6 | 24 | 0 | 0 | 0 | 0 | warm-high.cruise.pack_aft.off | Cn_beta | -0.01767 | -0.02325 |
| cold-flow5 | W12 | 24 | 0 | 0 | 0 | 0 | warm-high.cruise.pack_aft.off | Dutch roll damping | -0.06188 | -0.10046 |


| Sample | VSM | VSM calls | Flow5 | Flow5 calls | Selected outcomes | Flow5 s |
| --- | --- | --- | --- | --- | --- | --- |
| cold-disabled | operating_support_gap | attempted_states 9, lifting_line_calls 0, matrix_builds 17, native_calls 17, picard_loops 17, picard_updates 6982, polar_calls 13, polar_operating_points 182689, re_refresh_row_clips 0, refinement_allowance 4, refinements 0, requested_states 9, retries 0, reynolds_updates 8, supported_states 4, trial_angle_clips 20836, trial_angle_queries 446848, xfoil_calls 0 | disabled | cases 0, native_invocations 0, operating_points 0, retries 0 | — | 0.00 |
| cold-flow5 | operating_support_gap | attempted_states 9, lifting_line_calls 0, matrix_builds 17, native_calls 17, picard_loops 17, picard_updates 6982, polar_calls 13, polar_operating_points 182689, re_refresh_row_clips 0, refinement_allowance 4, refinements 0, requested_states 9, retries 0, reynolds_updates 8, supported_states 4, trial_angle_clips 20836, trial_angle_queries 446848, xfoil_calls 0 | enabled | cases 2, native_invocations 4, operating_points 12, retries 0 | climb compared, cruise compared | 15.92 |


| Sample | Reference | Applicability differences | Decision differences | Nominal roll replacements | Coverage differences | Rows outside numerical tolerance | Rows with added or missing values | Rows with incompatible values | Held-outs with differences | Gate findings | Review items | Evidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cold-disabled | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](flow-control-cold-disabled-vs-m3.json.gz) |
| cold-flow5 | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](flow-control-cold-flow5-vs-m3.json.gz) |
| cold-flow5 | disabled | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](flow-control-cold-flow5-vs-disabled.json.gz) |
| warm-1-disabled | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](flow-control-warm-1-disabled-vs-m3.json.gz) |
| warm-1-flow5 | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](flow-control-warm-1-flow5-vs-m3.json.gz) |
| warm-1-flow5 | disabled | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](flow-control-warm-1-flow5-vs-disabled.json.gz) |
| warm-2-flow5 | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](flow-control-warm-2-flow5-vs-m3.json.gz) |
| warm-2-flow5 | disabled | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](flow-control-warm-2-flow5-vs-disabled.json.gz) |
| warm-2-disabled | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](flow-control-warm-2-disabled-vs-m3.json.gz) |
| warm-3-disabled | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](flow-control-warm-3-disabled-vs-m3.json.gz) |
| warm-3-flow5 | m3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](flow-control-warm-3-flow5-vs-m3.json.gz) |
| warm-3-flow5 | disabled | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0/7 | 0 | 0 | [Cases](flow-control-warm-3-flow5-vs-disabled.json.gz) |


## Standalone controls

These requests provide component or correctness evidence and are outside paired timing claims.

| Control | Status | Case rows | Receipt s | Evidence |
| --- | --- | --- | --- | --- |
| flow-component | archival flow5 component diagnostic only | — | — | — |


| Control | Arm | Cold s | Warm median [range] s |
| --- | --- | --- | --- |
| flow-component | enabled | 18.70 | 15.33 [15.18, 15.41] |
| flow-component | disabled | 3.54 | 0.38 [0.37, 0.39] |
