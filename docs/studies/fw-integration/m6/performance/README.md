# B19 under reduced resources

The [predeclared constrained run](protocol.md) finished and replayed on 15 December 2026 Toronto. It missed the complete CG target by **686.35 s** and the final reply target by **1,445.08 s**. Preserve the full calculation and expose intermediate results with their support limits. Do not use this allocation for a promise of interactive completion.

## What arrived at the client

| Client observation | Target, s | Nominal stock cold, s | Constrained cold, s |
|---|---:|---:|---:|
| Bound geometry and installation | 10 | 0.646 | 0.638 |
| Supported aerodynamic value | 60 | 39.123 | 34.766 |
| Launch loading and control | reported | 39.123 | 71.540 |
| Provisional CG endpoints | reported | 47.922 | 109.943 |
| Preliminary low speed | 150 | 39.123 | 80.420 |
| Complete CG grid and cruise stability | 90 | 316.082 | 776.350 |
| Committed client reply | 300 | 718.276 | 1,745.076 |

These are separate cold observations. The [source check](source-check.md) explains why only the [nominal campaign](../../m5-follow-up/campaign-protocol.md) supports paired timing claims. The reduced allocation used WSL CPUs 14–17, two retained workers and 4,096 MiB scheduler admission while the M5 campaign ran on 0–7. The constrained process ran at nice 15 with single-threaded math. WSL swap was nearly full. Peak sampled service tree RSS was 3.697 GiB, peak reservations were 3,584 MiB and the pool recorded no memory waits. Host availability was 12.28 GiB before and 10.78 GiB after. This tests a smaller allocation under concurrent load. It is not an OOM test.

The service averaged 1.975 occupied workers. The 106 fresh AVL starts took 3,354.83 summed seconds. Dividing by two gives a 1,677.41 s ideal floor even before dependencies and other work. Startup took 0.831 s, provenance capture 0.558 s, evidence verification 2.834 s, publication 0.125 s and committed reply delivery 0.0011 s. The largest observed case delivery delay was 0.171 s. Clock times overlap. Publication is not the main constraint. Retain request-local reuse and investigate cost per native state before adding concurrency on a memory-constrained host.

## Evidence parity

The [comparison with cold-promoted-stock](stock-comparison.json) verifies the two source revisions and package identities independently. The original result hashes begin `26806d31` for nominal and `0847c4d2` for constrained. The [portable record](release/release.json) redacts private paths and rebinds the resulting digests. The verified portable reply begins `514e5127`. No original was modified.

- **147 rows, zero differences in case work.** Both have 94 dispatched, one reused, 16 declared gaps and 36 estimate-only settings. Four dispatched rows remain unresolved. Both used 48 electrical solves, 106 AVL operating points, 300 trim iterations, no retries and no lifting-line attempts. All 1,224 evidence objects replayed.
- **No decision, applicability, coverage or numerical disagreements.** All seven held-out cases were checked. Both records retain 24 modeled failures each for W6 and W12, nine marginal CG stations and four supported VSM states out of nine. The grid does not establish a feasible interval.
- **Review flags retained.** The first flow5 comparison flags a changed selection record. Comparing all selection fields except request-local state IDs gives identical data. The two physical comparison records are equal. The strict check reports no parity issues. Both pitch warnings remain, −0.196716 N·m at cruise and −0.102029 N·m in climb. Their axial residuals are +0.005892 and −0.004974 N. Keep both flow5 results diagnostic.
- **W5 remains open.** Twelve direct settings cover both signs. Both schedules retain the 8 m/s low-pitch and 10 m/s nominal-pitch governors. The estimate at 10 m/s preferred low pitch. Neither of these reduced runs measured the other 36 settings directly. Preserve the [earlier direct controls](../../m5/diagnostics.md).

## Reproduce without launching a solver

Use the project Python environment, with `src` and the repository root on `PYTHONPATH`. Keep the existing M3 expanded-cold reference in the checkout. Use a Linux temporary directory with disk space. Verification expands the evidence in a temporary location and runs the archived replay. Materialization requires a new output directory.

~~~sh
release=docs/studies/fw-integration/m6/performance/release
python -B -m tools.fw_m6_pressure verify "$release"
python -B -m tools.fw_m6_pressure materialize "$release" "$STUDY/flying-wing-1/runs/pressure-cold"
~~~

The operator also ran the following checks on the two original local samples. These use original hashes and require the private source directories. A sanitized copy has different bytes. The published [cross-revision assessment](stock-comparison.json) retains both original identities, coverage, timings, gates, warnings and changed-work inventory for review.

~~~sh
python -B -m tools.fw_m6_pressure verify "$release" --original "$PRESSURE_COLD"
python -B -m tools.fw_m6_pressure compare "$release" "$COLD_PROMOTED_STOCK"
~~~

The original and portable checks returned byte-identical JSON reports. The release index SHA-256 is `bb16c1aae77b9297762b07f3d0910dd45e4a9517b10544671ad0f1ebaccb2872`. To repeat the original publication, run `python -B -m tools.fw_m6_pressure publish "$PRESSURE_COLD" "$NEW_RELEASE"` with a fresh destination.
