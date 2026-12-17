# B19 two-worker control

The constrained campaign contains one cold B19 D then R pair. Both exact saved indexes authenticate against the authorized manifest and sealed audit. The four portable request and preview files match their compressed and decoded bindings. Both constrained plans reproduce the nominal physical mission, case roster and work bounds. The resource setting is two CPU slots and two workers with affinity on logical CPUs 14–17, one math thread per worker, and a 12,288 MiB service limit. The control keeps the nominated stock candidate wheel, model, AVL and diagnostic bindings. [Sealed control artifacts](https://github.com/M0ooBot/Optimizer/tree/573eafe59e53dbf5791d25041a4daf32829bdb72/docs/studies/fw-integration/m9/timing/constrained)

| Measure | D | R |
| --- | ---: | ---: |
| Complete CG receipt, s | 4,201.131 | 2,832.205 |
| Structured response, s | 6,545.772 | 4,453.269 |
| Recorded evidence staging, s | 2,182.360 | 1,530.342 |
| External AVL processes | 275 | 178 |

Each attempt accounts for 151 cases and binds all 147 mission record hashes, original artifact locators and the plan-authorized grid reuse. The scheduler and saved result digests match the sealed file inventory. The scheduler event body, dense observations and native files are outside the saved-index bundle. The decision and physics callbacks use authenticated index content and the pinned public projections.

All 369 disk scans reconcile to the raw sample ledger, including one incomplete scan. Peak simultaneous reported allocation was 2,322,886,656 bytes. Peak sampled tree RSS was 4,981.70 MiB, leaving 7,306.30 MiB against the service budget. The observer confirmed cleanup. Whole-tree claim-adjusted headroom remains unmeasured. Both arms missed both client timing targets. This one cold pair remains separate from all nominal measurements and qualifies no timing claim.

Run in WSL from the M8 checkout. Set `M8_B19_CONTROL_BUNDLE` in the local shell to the authorized bundle directory.

```sh
taskset -c 20 nice -n 19 env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  python3 -B docs/studies/fw-integration/m8/timed/control.py "$M8_B19_CONTROL_BUNDLE"
```

Add `--identity-only` for identity, receipt and resource checks alone. The Python API `iter_saved(bundle_dir)` yields the public attempt ID and authenticated saved index in order. The CLI reads the owner-only local bundle one gzip member at a time and emits path-free summaries after the selected checks complete.

The unit tests exercise nominal resource substitution, changed cold-pair eligibility, overlapping receipt windows, changed startup timing, a borrowed scheduler locator, inconsistent RSS and altered sampled storage.

```sh
taskset -c 20 nice -n 19 env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  python3 -B -m unittest discover -s docs/studies/fw-integration/m8/timed -p test_control.py
```
