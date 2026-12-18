# Full B19 private-pivot numerical pair

Run one cold request with pinned stock AVL 3.52 and one cold request with the pinned private thickness-pivot build. Start a separate service for each request. Both use the frozen 8205c989 promoted-CG queue, B19, 12 chordwise panels, fresh AVL at every attempt, local powered prediction and selective roll, the request-scoped available-power cache, and both diagnostics. Use five workers on CPUs 0–7, one math thread per numerical library and the 12,288 MiB request budget. The production stock pin and frozen campaign sources stay in place. The private arm is an isolated diagnostic. One pair supplies numerical confirmation only.

Each arm must independently pass the frozen evidence replay and bind its expected executable and source revision. Compare all 147 case identities and decisions, every case-specific attempt's lattice, contours, command deck, totals, derivatives, body-strip forces, STRP and CPOML, dense and sparse physical evidence, VSM outcomes and full flow5 selections, comparisons and raw numerical artifacts. Require the existing B19 gates, including the two flow5 pitch warnings, all heldouts, signed governors and declared gaps. Each arm must account for 106 distinct starts and identical aggregate numerical work. Native elapsed times, process-local state IDs, content links derived from solver identity, and per-case ownership of the shared power lookup are checked within each arm or excluded from the physical comparison. Aggregate electrical counts remain a gate. Preserve both originals even if the pair fails.

Run the diagnostic wrapper from a clean 8205c989 checkout, with that checkout first in Python's module search path. Invoke the wrapper by its path outside the checkout.

```sh
PYTHONPATH=src:. python "$wrapper" run --git-root "$PWD" \
  --stock "$stock" --private "$private" --inputs "$fixture" \
  --flow5-worker "$flow5" --output "$pair"
```

The wrapper writes a complete request directory per arm and `pair.json`. Use its `pack` command to publish path-redacted evidence in ZIP chunks under 48 MiB and bind the original receipt hashes. Use `verify-archive` to reconstruct both request directories in temporary storage, verify the raw receipts and hashes, and replay the exact numerical acceptance checks without starting either solver.

```sh
python -m tools.fw_m5_pivot_pair pack "$pair" "$portable" --driver-source "$wrapper"
python -m tools.fw_m5_pivot_pair verify-archive "$portable"
```


The release retains the executed diagnostic wrapper and both original receipt digests. The publication rewrites local filesystem paths and their dependent evidence hashes. Session process identities, host resource observations, interpreter and kernel versions, and component versions remain as provenance. The raw request directories retain their original local paths and hashes in the run workspace.
## Observed result

Both requests completed on 15 December 2026 and independently replayed all 147 cases and 1,224 evidence blobs. Each arm charged 106 AVL starts and operating points, 48 electrical solves, 300 trim iterations, two flow5 cases and zero retries. The 106 paired attempts matched in lattice, contours, exact command decks and raw numerical outputs. Dense and sparse physical states, VSM and flow5 numerical evidence, and all case and mission decisions matched. The frozen diagnostic, coverage and held-out gates passed. No native process was reused. The result supports numerical parity for this B19 fixture and policy. [Portable release and both original result digests](private-pivot-pair/release/release.json)

The diagnostic ran stock first, followed by a separate private service after stock cleanup. The wider study ran lightweight solver-free fixture tests and an offline evidence replay on CPUs 12–13 during parts of the diagnostic. The pair establishes no timing result. Counters and receipt timestamps are retained for replay.
