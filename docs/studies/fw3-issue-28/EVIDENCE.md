# Evidence index and replay

[General solver decision](companion/README.md) · [Report](REPORT.html) · [Findings and verdicts](RESULTS.md) · [Probe outcomes](probe-queue.csv) · [Original plan](README.md)

Run from the repository root with Python 3.11 or newer.

```sh
python -m tools.aero29.verify_evidence
```

This offline check uses the standard library. It checks the [SHA-256 inventory](evidence.sha256), original input manifests, published B19 strip totals and central shares, the same-grid FX CFD comparison, true-size FX matched-lift errors and coverage, the swept TN 2284 loading and corrected pitch scores, the archived MH45 SA force windows, the two-grid B19 neutral pitch results, selected solve and refusal records, and local links and anchors. It also checks that the HTML matches the report builder. Review numerical changes against their source evidence before updating the inventory or regression targets. The command verifies the saved evidence without launching a solver or fetching data. The B19 strip references are numerical LL, AVL and OpenFOAM results. The MH45, FX and TN 2284 observations are physical measurements.

## Numerical replay by probe

| Probe | Saved evidence and full commands |
|---|---|
| P00, P03 · Exact B19 input and original force comparison | [Input manifest](baseline/manifest.json) · [Issue strip table](b19-4deg-strips.csv) · [Baseline commands](baseline/README.md#replay) |
| P01 · Physical MH45 contours and polar sweeps | [Source provenance](sections/mh45-provenance.json) · [Section commands](sections/README.md#replay) |
| P02, P05 · Physical FX and TN 2284 comparisons | [Reference observations, calibration and commands](tunnel/README.md#replay-and-sources) · [Blind NACA predictions](tunnel/naca-predictions.csv) |
| P05, P11 · Choosing an AVL companion on measured wings | [General verdict and scoring commands](companion/README.md#inputs-and-replay) · [Frozen protocol](companion/protocol.md) · [Matched-lift drag coverage](companion/fx-drag-paired-with-ll.csv) · [Additional solver commands and raw evidence](adapters/sweeps/README.md) · [AVL + NeuralFoil profile replay](cruise/ananda-avl-nf.md) |
| P04, P06 · Alternative solvers, centre geometry and matched lift | [Case scorecard](adapters/scorecard.csv) · [Adapter commands](adapters/README.md#replay) · [True-scale FX and common-grid flow5 commands](adapters/followup/README.md#replay) · [LL and AVL geometry commands](baseline/geometry.md) |
| P07 · OpenFOAM SA loading and sensitivity | [Reintegration and pitch comparisons](cfd/comparison.json) · [OpenFOAM wing commands](cfd/README.md#replay) · [FX 80k/100k same-grid score](cfd/fx63137-re80-holdout-score.json) · [Clean MH45 section commands](cfd_section/README.md#replay) · [3,600-step archive](cfd_section/mh45-cases.tar.gz) · [4,500-step fine extension](cfd_section/mh45-fine-4500.tar.gz) |
| P08 · Wing first-section limit and launch sensitivity | [Original fit check](baseline/w7-native-fit-check.json) · [Thresholds and W7 commands](baseline/W7.md) |
| P09 · Cruise drag, power, neutral pitch and screen timing | [Cruise result and power budget](cruise/b19-cruise.json) · [Cruise and screen timing commands](cruise/README.md#replay) |
| H01, P10 · C4 and C5 decisions and paired sweep | [Decision log](decision-log.csv) · [Historical replay commands](history/README.md#repeat) |
| P11 · Report | [HTML builder](../../../tools/aero29/report/build.py). Run `python -m tools.aero29.report.build --check` to check the committed HTML by itself. |

The full runs use the pinned solver versions and geometry in their chapter. Keep each run's attempts and refusals and write outputs to a fresh work directory. Use one worker for regression runs and set `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1` and `MKL_NUM_THREADS=1` to avoid oversubscribing that worker. CFD numerical replay also requires the OpenFOAM environment and the isolated case directories documented in P07.

## Cache and screen identity for future solver changes

Use a versioned key such as `aero-screen-v1/<sha256(manifest)>`, hashing a canonical serialization with sorted keys, explicit units and reproducible numeric values. Include these inputs.

- The task, solver name, exact binary or package version, source and patch identifiers, adapter version, force conversion and strip-integration schema. Include mesh or panel generation parameters, wake and core settings, tolerance, continuation direction and seed.
- Exact input hashes for sections, control/hinge geometry, airfoil and polar lookup tables, and a case label for bare or finned geometry, installation or cutout state. Include atmospheric inputs, speed, angles, control signs and commands, area and moment datum. Include mass, CG and the propulsion and trim model when the screen uses them.
- The profile and local section conventions, transition and coverage policy, requested quantities and any stall or drag screen thresholds. Bump the key schema when inputs or result semantics change. Cache supported and failed results with their original validity and provenance.

Display the task and method with their version or case identity. Examples include **W7 · LL16 + NeuralFoil 0.3.3 · production**, **W7 · AVL 3.52 `cl` · experimental** and **W7 · AVL 3.52 `cl_norm` · experimental**. For cruise identify **Trefftz + streamwise NeuralFoil** and the profile assumptions. Distinguish fixed state, matched lift and retrim in the result label. Carry the geometry, reference, controls and propulsion state through the result. Keep diagnostic or refused states and their reason visible. A failed or out-of-coverage attempt has no screen pass to reuse. B19 OpenFOAM comparisons carry mesh, transition and convergence scope.

## Fast regression cases for a solver or adapter change

| Check | Conditions and comparison |
|---|---|
| Geometry, symmetry and force closure | Replay the symmetric rectangular AR 4 wing at neutral 0° and 4°. Check mirrored stations and strip forces, near-zero lift at 0° for symmetric NACA 0012, and wind-axis strip-to-total closure. Then replay frozen B19 at 4°, integrate fractional end bands and keep the finned total separate from published main-wing bands. The original AVL FS closure target is 0.001 N. |
| Control and section conventions | Start neutral and +1° trailing-edge-down runs from the same seed and continuation. Check the sense of `ΔCL` and nose-up `ΔCm` in common axes. Preserve native AVL `cl` and `cl_norm`; compare the two near 85 mm on B19 using their own chord and speed conventions. |
| Coverage and refusals | Keep the VSM crossed-leg refusal, MachUpX nonlinear and finned refusals, and the missing flow5 XFOIL operating point as explicit fixtures. Exercise a converged point outside the polar table, an unavailable drag value and a missing bracket. |
| Measured references and mesh sensitivity | Retain the withheld TN 2284 +45° loading and pitch series and the measured FX trial in both directions. Replay a coarse and refined B19 case with common geometry, and compare both total lift and central force. Keep CFD comparison ranges with their mesh, convergence and turbulence assumptions. |
| Cache invalidation | Change one input at a time, including binary, adapter, geometry, reference, control, polar and discretization. Check for a miss across changes, a stable hit for identical inputs, and separate experimental and production screen identities. |

A numerical difference is a prompt to investigate when it exceeds the original run's tolerance or affects a decision. B19 needs installation geometry and clearance verified in CAD before W9 closes. W7 promotion needs evidence at relevant lift and controls. Cruise drag and pitch need matched geometry and physical evidence in the applicable regime.
