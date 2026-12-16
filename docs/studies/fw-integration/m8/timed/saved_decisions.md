# B19 decisions from the authenticated saved indexes

The eight exact saved B19 indexes reproduce the compact W3, W4 and W5 decision record. All four D/R pairs retain the same governors and authority gaps. These checks leave the separately observed [pitch sign failures](signs.md) and the [timing qualification gap](resources.md) in force.

| Check | Exact saved replay across all eight runs |
| --- | --- |
| W3 symmetric pitch | 77 evaluated rows and 20 nominal roles. Nominal W3 is unresolved. `design-expected.fast.off` governs at −3.05863° worst margin. |
| W4 common mixing travel | The same case limits the 10.27470° diagnostic cap. Qualified common travel remains absent. |
| W5 signed roll | All 48 settings received direct probes. Twelve settings lack supported launch-parent authority. The worst qualified direct setting is `warm-expected.launch.initial.off.roll.minus.low` at +2.63962°. Aggregate W5 remains unresolved. |
| Low-speed VSM | Bare neutral 8 m/s evidence supports four of nine settings. The local and wing peak remain unresolved, as do the design-day and warm-day stall guards. |
| Full-plane Flow5 | Warm expected aft-pack cruise LEVEL and initial STEADY launch are the actual governors. Both retain pitch-discrepancy warnings and neither crosses axial tolerance. |
| Final CG and installation | The grid is complete and inconclusive without a resolved day guard or a recommended station. W9 remains open for the actual uncut motor and disc, with the 15 mm CAD disc-clearance check still due. |

W3 is recalculated from signed commands, the original throw and the pitch uncertainty band. W4 uses signed stops, an overlapping shared pitch band for the best mixing margin and each actual eligible trim. W5 checks the returned compact native probes at their declared parent, sign and pitch edge. It resolves both diagnostic and authority-qualified governors for all twelve speed/sign/pitch groups and checks the recorded directional ties. It also verifies native control and lift closure from retained probe totals and joins the calculated values to the compact projection. It does not treat estimate forecasts or successful probes on an unresolved parent as qualified evidence.

The exact saved bodies contain nine top-level warnings per run. Those nine agree in decisions, source IDs and original reason payloads across all four D/R pairs. The complete client projection attributes thirteen warnings per run. Four are supported by separate exact-saved diagnostics.

- W6 and W12 each attach to `warm-high.cruise.pack_aft.off` in the saved cruise stability report and match failed compact case checks.
- The projected Flow5 cruise warning belongs to `warm-expected.cruise.pack_aft.level`.
- The projected Flow5 climb warning belongs to `warm-expected.launch.initial.steady`.

The exact Flow5 parents bind to their saved state IDs and hashes. The replay recomputes their induced-drag, pitch and hypothetical axial-residual comparisons and checks the packed projected strip intervals and force sums. It reconciles the nine original warnings plus four diagnostic warnings with the reported projection count and severity. The published attribution records two differing numeric warning signatures per arm and no changed warning decisions. The original client warning payloads are unavailable here, so this replay does not assign those signature differences to particular projected rows.

The authenticated exchange provides the complete saved index JSON bodies. It does not supply the scheduler JSON, dense native object bodies, raw VSM sampling object or original client read projections. The replay uses the recorded probes and projected Flow5 arrays embedded in the indexes. It cannot reconstruct omitted raw arrays or re-emit original read-projection payloads. No native work runs in this audit.

## Reproduce

Use the shared authenticated saved-index command documented for this exchange. Pass the authorized local bundle through the argument of `saved.py` and use its path-free downstream decision output. Run the independent in-memory fault tests with the same single-threaded CPU and priority controls.

```sh
taskset -c 20 nice -n 19 env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  python3 -B -m unittest discover -s docs/studies/fw-integration/m8/timed -p test_saved_decisions.py
```
