# CFD workbench cross-check · 2026-12-16 UTC

The lift-validation branch reproduces the archived neutral bare B19 result at 4° and 9.649435 m/s on both grids. It strengthens the historical comparison by recovering the CFD side with its original mesh and procedure. The finned B19, installed trim and dynamic-validation findings remain open. [Archived optimizer comparison](../../m4/cfd/span-results.json) · [Shared M5 follow-up and M6 register](../../m6/cfd/LEDGER.md)

| Workbench evidence inspected | Relevant records |
|---|---|
| `main` at `55ca239dff4021a1fed10fd60872da301c9c7e37` | The versioned result changes since the M5 checkpoint at `ac096957368c1ebcfb6f4d2325e74c6019cc1897` cover RC v1 wake profiles and documentation. The RC v1 geometry and conditions differ from B19. No additional compatible case was identified on this branch. [Result inventory](https://github.com/M0ooBot/CFD/tree/55ca239dff4021a1fed10fd60872da301c9c7e37/results) |
| `origin/lift-validation` at `a8c1fee2ee0430ac1f8c794dabc5613e3c69c929` | Phase 1 §E1.7 registers both recovered bare B19 runs. Mesh points matched the archive bit for bit, cell counts matched, and the runtime wall integration passed closure. The per-iteration comparisons agreed within 1.6 × 10⁻¹⁰ in lift coefficient and differed at the bit level. [Phase 1 report](https://github.com/M0ooBot/CFD/blob/a8c1fee2ee0430ac1f8c794dabc5613e3c69c929/benchmarks/lift_bias/reports/phase1-report.md#e17-recover-the-b19-case) · [Machine-readable comparison](https://github.com/M0ooBot/CFD/blob/a8c1fee2ee0430ac1f8c794dabc5613e3c69c929/benchmarks/lift_bias/evidence/P1-B19SA-COARSE-001/replay/compare-b19.json) |

| Recovered run | Cells | Terminal iteration | Lift (N) | Lift share within ±150 mm |
|---|---:|---:|---:|---:|
| P1-B19SA-COARSE-001 | 438,042 | 400 | 2.13515 | 49.5435% |
| P1-B19SA-FINE-001 | 719,232 | 500 | 2.33546 | 49.7022% |

The fine-grid lift is 9.38154% higher. The fixed 400/500-iteration reruns pass the historical reproduction gate. Both remain unqualified under the separate protocol 8 iterative-bound criterion. Use the result for archive recovery and historical load-shape comparison. The absolute lift discrepancy, mesh sensitivity and transition assumptions in FW-CFD-01 remain open. [Coarse qualification](https://github.com/M0ooBot/CFD/blob/a8c1fee2ee0430ac1f8c794dabc5613e3c69c929/benchmarks/lift_bias/evidence/P1-B19SA-COARSE-001/qualification.json) · [Fine qualification](https://github.com/M0ooBot/CFD/blob/a8c1fee2ee0430ac1f8c794dabc5613e3c69c929/benchmarks/lift_bias/evidence/P1-B19SA-FINE-001/qualification.json)

Neither inspected branch supplied a compatible finned B19 result for the prepared sideslip, deflected trim, signed roll or launch comparisons. Keep the matched-case requests and geometry bounds in the shared register. The W12 reconstruction still checks the equations on the saved derivatives and assumed inertia. Physical validation of both remains open. Keep the two flow5 pitch warnings as separate installed thick-panel diagnostics. No OpenFOAM solve was started for this review. [Prepared finned comparisons](../../m4/cfd/PREPARATION.md) · [Dynamics reconstruction](../../m4/cfd/dynamics-results.json) · [Previous CFD and flow5 checkpoint](../../m5/cfd/CHECKPOINT.md)
