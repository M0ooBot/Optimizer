# B06 parent and child in Plane UI

The pinned Plane UI imported the completed B06 parent and its separate direct powered investigation into a temporary local study. Chromium opened each saved selection in a fresh document. All 75 imported Plane UI package files matched commit `ab64350cd9e9277579e2417f2d2068f5659f8c9e`. The reader came from the installed Optimizer `8d70dcd1dae579ee0488bf99043e5a02e33ca01b` wheel. The test read saved evidence without starting a solver. [Verification record and screenshot hashes](readback.json)

| Selection | Saved run | Screenshots |
| --- | --- | --- |
| Parent powered forward cruise | `fw_routine-d6b177fec7bf4d29ae81308391a91271` | [Overview](parent-powered-overview.png), [wing loading](parent-powered-wing-loading.png), [propulsion](parent-powered-propulsion.png) |
| Child selected powered forward cruise | `fw_routine-c41178d87a274ccea07f7061393c1ff7` | [Overview](child-powered-overview.png), [wing loading](child-powered-wing-loading.png), [propulsion](child-powered-propulsion.png) |
| Child inherited forward cruise power-off | `fw_routine-c41178d87a274ccea07f7061393c1ff7` | [Overview](child-off-overview.png), [wing loading](child-off-wing-loading.png), [propulsion](child-off-propulsion.png) |

The powered selection is `warm-expected.cruise.pack_forward.level`. The UI reported 0.5599094931 N installed thrust in both runs, and the saved propulsion state records 18.0855206890 W electrical power. The inherited `warm-expected.cruise.pack_forward.off` view displayed 0 N, and its saved operating point matches the parent's. Both operating cases use the same saved 0.8146415113 kg expected installed mass at 12 m/s. The child's rendered provenance identifies its parent, and its saved hash binding matches the unchanged parent result.

Each browser export identified the selected run and case and returned all 284 numeric strip rows, matching the paged saved reader. The station probe showed the powered extrema at 596.384 mm with 0.700803 N/m and −277.652 mm with 9.59685 N/m. For power-off the same stations showed 0.697073 N/m and 9.67687 N/m. The saved quantity is lift per projected span; the station display converts saved metres to millimetres.

The live checks asserted all three displayed installation coordinate fields against the saved geometry. The motor coordinates are [0.3687, 0, 0.016] m and both thrust point and nominal disc are [0.401, 0, 0.016] m, in the frame with x aft, y right and z up. The UI showed an uncut model, possible motor overlap, disc separation in the root-chord screen, unresolved cutouts and W9 open with the 15 mm post-cut disc clearance requirement. The exact coordinate values were verified in the live page; the station text was outside the captured viewport and was not recorded as a separate DOM string.

The warning checks included W2, W3, W4, W5, W7, W9, W10 and P1, plus the final CAD and flow5 warnings. The stability panel displayed W6 at 0.011268 rad⁻¹ against 0.040 and W12 at −0.0243359 against 0.08, with case-linked warning cards. The overview recorded 55 indexed evidence gaps. That total includes multiple kinds of indexed evidence and differs from the public case count. Both flow5 diagnostic gaps preserve the geometry-exclusion reason. [Parent engineering assessment](../parent.md)

Reproduce with the [readback harness](../../../../../../../tools/fw_m7_ui_readback.py), the pinned Plane UI source and its Playwright environment, and the installed Optimizer reader. Use a fresh `OUT` directory on the Linux filesystem. Set `DESIGN` to the directory named `flying-wing-1` containing both saved runs. `WHEEL_SITE` is the installed wheel's site-packages and `PLANE_UI` is the pinned source directory.

```sh
PYTHONPATH="$WHEEL_SITE:$PLANE_UI:." "$PLAYWRIGHT_PYTHON" -B tools/fw_m7_ui_readback.py \
  "$DESIGN" fw_routine-d6b177fec7bf4d29ae81308391a91271 \
  fw_routine-c41178d87a274ccea07f7061393c1ff7 "$OUT"
```
