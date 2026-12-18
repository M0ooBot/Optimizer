# B06 setup and installation · public historical control

The preserved B06 and b06m7 stock-direct-v1 receipts bind separate completed runs to the 2.5° parent and the 3.5° edit. This check reads the compact public Git records and exported inputs in memory. The receipts report the same mission declaration apart from its bound revision, with the same workbook, catalog, intent and configuration. The candidate manifest, sections and saved SHA-256 plan fingerprint differ. Both top-level and nested binding digests match the workbook, catalog, intent and five light geometry files (`candidate.json`, `definition.json`, `sections.json`, `controls.json` and `analysis.json`). Curve and profile artifacts outside these five files are outside the independent hash check. Both arms have complete independently rebuilt mass, CG and inertia for 57 combinations of mass level and battery placement, including the 17 declared CG grid stations per mass level.

| Observation | B06 | b06m7 |
| --- | ---: | ---: |
| Expected installed mass (kg) | 0.814641511 | 0.813560922 |
| Forward and aft battery x (mm) | 105, 150 | 105, 150 |
| Forward and aft CG x (mm) | 238.245796, 246.504030 | 238.005233, 246.274436 |
| Expected CG z at the fixed battery endpoints (mm) | 3.509832 | 3.679502 |
| Forward pitch inertia (kg·m²) | 0.009361167 | 0.009321626 |
| Sampled panel root and fin-joint incidence (°) | 0, −1.748294 | 0, −2.440624 |
| Sampled fin-joint semispan (mm) | 466.091556 | 465.189207 |

The exported definitions agree with the editable historical B06 source on all independent inputs apart from `wing.washout_deg`. The normalized definitions add profile hashes and realized controls. The pinned export receipt records Wing Builder `06946dcab3d137175d2a87506b2701c41cf45dd1` and Airfoil Converter `d77bbdf45a8c0aa92efbc2a3d3007cfe4f904105`. It records an unchanged nominal 452 mm outer-panel half-span and a nominal tip-incidence change of −1° on each side. The archived light geometry supports the sampled root and fin-joint changes above. The nominal tip evidence comes from M7's reconstruction receipt. The exact staged edit parameter file and original exporter run inputs are absent from the compact archive. [Editable source](https://github.com/M0ooBot/Optimizer/blob/0cc24c4a122885c07a5ffc4e9c1c4145e2b3c5ae/designs/fw1-b/b06.parameters.json), [reconstruction receipt](https://github.com/M0ooBot/Optimizer/blob/2c30a3386c0da3609745c14ddb6ab31a73325de7/docs/studies/fw-integration/m7/workflow/b06-reconstruction.json), [rebind](https://github.com/M0ooBot/Optimizer/blob/2c30a3386c0da3609745c14ddb6ab31a73325de7/docs/studies/fw-integration/m7/workflow/rebind-b06.json)

## Installation

Both arms use geometry axes x aft, y right, z up. From the bound workbook, catalog and wing geometry, the independent screen verifies the following values.

| Item | Verified modeled value |
| --- | --- |
| Centreline motor station | (368.7, 0, 16) mm |
| Thrust point | (401.0, 0, 16) mm |
| Nominal propeller disc station | (401.0, 0, 16) mm |
| Thrust and disc axis | (−1, 0, 0) |
| Nominal disc diameter | 254 mm |
| Root chord x interval | 0–364.000009 mm |
| Transformed motor x interval | 352.9–378.9 mm |
| Nominal zero-thickness disc x projection | 401.0 mm |

The axial screen reports possible motor overlap and disc separation at the root chord. Both geometry and installed mass records remain uncut. Keep the candidate eligible despite the modeled overlap. Actual CAD still needs to locate motor relief against wing skin and internal structure and check the full swept disc against the wing for any required relief. **W9 stays open** until the final installation establishes 15 mm post-cut disc clearance. The axial screen establishes no three-dimensional clearance.

The historical Plane UI observation is the B06 parent `fw_routine-d6b177fec7bf4d29ae81308391a91271`, selected at `warm-expected.cruise.pack_forward.level`. Its recorded assertions checked all three displayed coordinate values against saved inputs, with the W9 and final CAD warnings present. The rendered station strings were outside the captured viewport and the receipt did not retain them. The two child views are the parent's targeted recheck `fw_routine-c41178d87a274ccea07f7061393c1ff7`. The separate b06m7 edit is `fw_routine-97904e23974c4a659b8ec654941d6b83`. No historical browser installation readback for that saved edit appears in this record. [Plane UI record](https://github.com/M0ooBot/Optimizer/blob/2c30a3386c0da3609745c14ddb6ab31a73325de7/docs/studies/fw-integration/m7/workflow/b06/ui/readback.json)

## Apply to the installed trial when evidence arrives

- Pin the actual parent and edit parameter files, exported geometry and independent dependencies. Compare the entire editable pair and bind each exported file to its own declared revision. Preserve the original parent. Verify the changed fin result, mass state, inertia and grid using the actual artifacts if the edit is re-exported.
- Obtain both completed v2 result identities, the exact request and saved result digests, and a separate targeted recheck identity. Check the selected revision, run and case after reopening in a fresh session without another solve. Use the evidence schema shipped by A.
- Capture the rendered motor, thrust point and disc coordinate strings including their frame and units for both v2 saved revisions. Compare with the saved reader and independent workbook/catalog reconstruction. Retain the uncut state, axial interference, both open relief checks, W9 warnings and the final 15 mm post-cut requirement. An ordinal label or overlap warning alone does not identify a station.
- Link those captures to the actual installed package and Plane UI versions. Installed-v2 evidence, and any resulting engineering judgment, remain open.

## Reproduce

Run from the Optimizer worktree with Python and PyYAML. The commands were run with one thread per math library and the native lock absent. The nine unit tests passed. Fault controls rejected mismatched motor, thrust and disc stations even when copied consistently into the summaries, a wrong disc interference class, a common coordinate-frame relabeling, a lost clearance requirement, W9 closed or warning lost, mismatched input bindings, an invalid plan digest, stale section or grid inertia evidence, an extra source edit and a targeted recheck substituted for a completed design.

```powershell
$env:OMP_NUM_THREADS = '1'
$env:OPENBLAS_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
python -B docs/studies/fw-integration/m8/recovery/trial/setup_check.py
python -B -m unittest discover -s docs/studies/fw-integration/m8/recovery/trial -p test_setup_check.py -v
```
