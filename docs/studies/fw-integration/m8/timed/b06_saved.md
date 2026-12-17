# Exact saved B06 index and receipt replay

All eight saved B06 result bodies match the authorized manifest and sealed public report. The replay verifies compressed and decoded bytes, the scheduler and client-result digest linkage, the realized stock configuration and work, and all 96 input-file hashes. It binds both plan fingerprints to the independently rebuilt 155 mission roles and 159 total entries. The D preview matches the original M7 nomination byte-for-byte. The R preview comes from the sealed B06 handoff and preserves the same physical conditions with the paired power and roll policy. [B06 sealed report and portable handoff](https://github.com/M0ooBot/Optimizer/tree/dd628e3fe6d484cd355da383cf98261c363f0d97/docs/studies/fw-integration/m9/timing/b06)

Each attempt retains two unresolved launch-off native invocations with file locators and no selected state. The replay keeps those invocations in the measured work count and verifies their unresolved disposition. Every R attempt retains six terminal estimate-only signed settings with no native attempt. Their source IDs and observation hashes must belong to the exact launch parent. Both Flow5 diagnostics stay excluded for the original geometry. The local indexes supply content addresses for native, dense and scheduler artifacts. Independent byte verification of those artifacts requires their original bodies.

All eight attempts received complete CG after 90 seconds and a structured response after 300 seconds. Complete CG binds all 41 cruise and grid observations. The low-speed milestone lacks qualified VSM support. Across the three warm pairs the observed final response medians were 2,093.27 s for D and 1,343.41 s for R. Recorded evidence staging accounted for 64.61–65.04% of the individual response times. Whole-tree claim-adjusted headroom remains unresolved, leaving zero qualifying warm pairs.

The 462 disk scans give a peak simultaneous reported allocation of 5,356,441,600 bytes. The replay checks each sampled retained-public increase against the corresponding commit boundary and cumulative original file count. Exact original public file counts are 2,279 per D attempt and 1,581 per R attempt. Storage quantities from the sampler remain observations of the captured runs. The tracked process tree was absent at the reported end. Its peak sampled RSS of 7,651.76 MiB leaves 4,636.24 MiB of observed RSS headroom against the 12,288 MiB service budget.

Run on WSL from the M8 checkout. Set `M8_B06_BUNDLE` in the local shell to the authorized bundle directory. The CLI reads the original gzip bodies one at a time, runs the independent [decision](b06_decisions.md) and [physics](b06_physics.md) callbacks, and emits path-free summaries after all eight checks complete.

```sh
taskset -c 20 nice -n 19 env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  python3 -B docs/studies/fw-integration/m8/timed/b06_saved.py "$M8_B06_BUNDLE"
```

Add `--identity-only` for identity, receipt and storage checks. The local API `iter_saved(bundle_dir)` yields the public attempt ID and authenticated index dictionary in sealed order. [B19 loader and output rules](saved.md)

The in-memory controls cover a wrong estimate parent, direct credit without a state, an empty milestone ID, a shortened CG source set, shifted commit evidence, an altered public allocation sample and a changed receipt file length.

```sh
taskset -c 20 nice -n 19 env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  python3 -B -m unittest discover -s docs/studies/fw-integration/m8/timed -p test_b06_saved.py
```
