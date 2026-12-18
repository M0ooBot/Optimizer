# M3 direct kernel smoke results

The stock 12-chord session reproduced the M2 power-off cruise trim at 5.89444° alpha and 4.86756° symmetric elevon. The complete profile used 380 strips. B19 static thrust was 8.70577 N at 128.937 W, equivalent to 0.96578 times weight on the tested warm day at expected mass. Both used the uncut airframe. W9 and W10 stay open.

| Airspeed and condition | Alpha (°) | Pitch (°) | Matched strip coverage | Axial excess (N) | Climb rate (m/s) |
|---|---:|---:|---:|---:|---:|
| 8 m/s off | 13.14349 | −1.74654 | 376 / 380 | — | — |
| 8 m/s full at 15° | 11.73588 | −4.03858 | 378 / 380 | Open | — |
| 8 m/s steady at 15° | 12.25692 | −2.37889 | 380 / 380 | −0.00364 | 2.07055 |
| 8 m/s level attempt | 13.01122 | −2.03057 | 376 / 380 | Open | — |
| 10 m/s off | 8.39814 | 2.68858 | 380 / 380 | −0.49940 | — |
| 10 m/s full at 15° | 7.96790 | 0.94626 | 380 / 380 | +3.67102 | — |
| 10 m/s steady at 15° | 8.05041 | 2.07147 | 380 / 380 | −0.00202 | 2.58819 |
| 10 m/s level | 8.38500 | 2.53354 | 380 / 380 | −0.00221 | 0 |
| 12 m/s cruise off | 5.89444 | 4.86756 | 380 / 380 | −0.52636 | — |
| 12 m/s cruise level | 5.90012 | 4.73820 | 380 / 380 | −0.00191 | 0 |

The powered results used the M2 straight-hinge policy and original angle window. The independent 8 m/s inboard-rib hinge smoke run retained the same missing-strip counts and agreed to 0.00001 N in steady axial balance. The archived 8 m/s trial used its own polar grid and seed, and its even loading was reported on 190 half-aircraft strips. The M3 off and level matched counts differ from that trial. No missing contribution supports the full-thrust axial check or the level electrical demand. The two steady cap states required 2.917 and 2.823 N at 50.020 and 55.398 W, respectively. Both meet the archived numerical residual limits. This direct attached-flow calculation inherits the M2 limitations on stall support, clean MH45 drag and installation.

The separate six-chord 8 m/s smoke arm held the spanwise mesh and physical inputs fixed. It retained 358/380 power-off strips against 376/380 at 12 chords. Full and level remained open, and the supported steady balance changed from −2.379° to −2.342° pitch and 50.020 W to 49.999 W. It fails the frozen support-parity requirement for replacing the 12-chord reference. These smoke runs overlapped other cores under WSL. This comparison does not constitute the paired benchmark in the protocol.

| Smoke arm | AVL states | Process starts | Native time (s) | Elapsed (s) |
|---|---:|---:|---:|---:|
| 12 chords, 8 m/s | 10 | 1 | 182.33 | 186.28 |
| 12 chords, 10 m/s | 11 | 1 | 194.90 | 199.56 |
| 12 chords, 8 m/s inboard-rib hinge | 10 | 1 | 190.26 | 195.89 |
| 6 chords, 8 m/s | 10 | 1 | 30.42 | 35.43 |
| 12 chords, 12 m/s cruise | 5 | 1 | 102.04 | 104.65 |

The initial multi-CG parity experiment exposed a stock AVL 3.52 inline OPER RE Y-coordinate defect. The upstream inline branch assigns ZREF before saving the uninitialized YREF. It produced an invalid reference in the captured result. The separate Y-value prompt writes YREF correctly. The implementation uses that prompt for each of the three coordinates and checks the recorded reference against the case.

After fixing the Y input, a repeated unchanged control command differed from a fresh state by 0.00019 N m in pitch moment. That difference persisted after resetting every operating variable with OPER I. The protocol allows 0.0001 N m. The difference is present in the native strip data. Integrating FSB forces and quarter-chord moments using STRP areas and chords, and transferring each to the same displaced reference, gives 0.34748877 N m in both independent fresh cases and 0.34729409 N m in both reused cases. A pitch-rate lift derivative also changed from 4.875686 to 4.874886. The [raw parity extracts](direct-cpoml-parity.tar.gz) have SHA-256 `5770dc34dcc43b92f38bcbac73886c5c18121fe31483568ae133b6eda29ef2cc`. They retain the original commands, strip data, total forces and stability for those cases.

In stock AVL 3.52, CPOML calls CPTHK in `src/aoml.f`. CPTHK factors each sectional thickness system into its own matrix with the shared `IAPIV` array from `src/AVL.INC`. Subsequent operating points call GUCALC using the cached aerodynamic factorization and the overwritten pivots. The reference now starts a fresh stock process for each operating point and writes the actual XYZ CG to its input lattice. Each state captures its own CPOML. The smoke figures above retain the original reuse configuration and its measured time. They do not time the fresh reference. The unsafe mode remains an explicit parity diagnostic. The capture tool compares zero-rate transfer using integrated strip moments to avoid summing quantified errors from separately rounded total coefficients.

The [smoke evidence archive](direct-smoke-evidence.tar.gz) has SHA-256 `52b9ede12773c6b4c397ab0fc848fdd0deede88a8010ed5a7339e4a436b38c07`. Its `files.json` maps original relative filenames to corresponding `blobs/<SHA-256>` members. Each source snapshot and machine-readable result is included. The two stopped parity attempts are separate indexed directories with a description in `parity-failures.json`. The first attempt saved the matched initial state but failed before copying the second state's invalid native output. The second attempt includes both disputed raw captures. The archive substitutes a portable label for the private executable path in manifest and result JSON. The SHA-256 of each original and portable payload is recorded in `redactions.json`. The executable hash and raw native output are unchanged. The original smoke source snapshots were made from the M3 checkout based on the protocol freeze `16df4237` with local code captured in each arm.

The direct capture tool writes every native input and output, its SHA-256, solver and model identity, CPU affinity, math-thread settings, copied source and numerical record. It checks the extracted M2 stock `trim-repeat`, `roll-positive` and `roll-negative` inputs before starting a solver. Run it from the project root with a new output path, the verified B19 M0 input directory and the activated Linux solver environment. The M2 archive and extraction instructions are in the [direct reference report](../m2/avl.md#reproduce-the-evidence).

```sh
export PYTHONPATH=src:.:/tmp/fw-m2-vsm-deps
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
taskset -c 8 python docs/studies/fw-integration/m3/direct_capture.py \
  /tmp/fw-m0-b19/inputs /tmp/m3-direct-parity parity \
  --m2-stock /tmp/fw-m2-avl-stock
```

The final fresh-process capture passed the independent fixed-control, signed-roll, CG-reference and M2 trim parity checks. Its seven same-reference pairs had identical printed moments. The [fresh parity archive](direct-fresh-parity.tar.gz) has SHA-256 `e0e5515f8a130aef23ffedbb62394af3fe85a8fdb73a40cad243982e6b8e7b53`.

For solver-free release replay, extract the fresh parity capture and the full M2 reference archive. The M2 stock files include hard links to shared members elsewhere in the archive. Use Python with assertions enabled. Point `--m2-stock` to the extracted M2 `stock` subdirectory and use the extracted parity folder as the output argument. The first positional input path is unused in replay. Replay checks every recorded source and native artifact hash and compares the published CG moment from all seven same-reference pairs at the frozen 0.0001 N m per-component tolerance. The changed-reference transfer test uses the integrated strip moments in the native capture.

```sh
PYTHONPATH=src:. python docs/studies/fw-integration/m3/direct_capture.py \
  . "$parity_capture" parity --m2-stock "$m2_reference/stock" --replay-only
```

Add `--pack-replay /path/to/direct-fresh-parity.tar.gz` after the fresh parity run completes to create a compact archive only after replay succeeds. The archive uses relative paths and deduplicates identical evidence by hard linking. It records original and distributed JSON hashes for the executable path substitution. Retain the printed archive checksum and re-run the same solver-free command on the extracted release.

The unit and parser tests passed 21 cases, with two native fixture-gated tests skipped. The native smoke work used explicit independent sessions instead of enabling those two fixture tests. The held-out mesh cases, complete roll matrix, full mission and warm pairs are separate runs.
