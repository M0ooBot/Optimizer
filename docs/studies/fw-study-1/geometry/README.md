# B19 geometry validation and sensitivity

B19 is a frozen light export, with no built specimen or finished skin measurement. Its coordinates are the reference here. The audit reconstructs 143 specified bare half-wing sections and the 48 added fin sections in the same aft/right/up coordinate frame. The mirrored centreline roots the continuous wing. The centre junction is at 150 mm. The bare tip starts the cant transition at 473.708 mm and the fin leading edge reaches 641.603 mm. The exported fin cap sets a 647.000 mm geometric reference extent. Keep the uncut wing and W9 open. [Verified frozen package](../../fw3-issue-28/baseline/b19-frozen.tar.gz) · [Geometry protocol](PROTOCOL.md)

## Geometry before the solve

The independent raw conversion and AeroSandbox reconstruction agree on the bare chord and quarter-chord anchors to numerical precision. On the fin, the largest quarter-chord height difference at the input stations is 0.00053 mm. LL subdivides those stations and solves on a thin zero-camber mesh. Its section blend supplies the polar shape. Its panel-centre quarter-chord z differs by at most 0.00174 mm on the bare 16-subdivision lattice and 0.0422 mm on the finned lattice. The finite-difference sweep metric is sensitive to the cap turning over very short span intervals. The 0.50 mm centred secant at a fixed leading-edge span station and the local native bound-leg direction are recorded independently. The bound leg can lie on either side of a sharp change in the cap projection. [Matched station differences](b19-station-geometry.csv) · [Geometry arrays and actual LL/VSM mesh vertices](b19-geometry-raw.json.gz)

| Solver representation | Chord difference and station | Quarter-chord x or z difference and station |
|---|---|---|
| VSM bare 32/half, interpolated station lines | −1.662 mm at 7.81 mm | x +1.176 mm at 7.81 mm |
| VSM bare 64/half, interpolated station lines | −0.423 mm at 3.91 mm | x +0.299 mm at 3.91 mm |
| VSM finned 32/half, interpolated station lines | −3.663 mm at 630.91 mm | x +11.503 mm, z +6.009 mm at 630.91 mm |
| VSM finned 64/half, interpolated station lines | −0.854 mm at 627.68 mm | x +2.732 mm, z +1.575 mm at 627.68 mm |
| MachUpX bare 32/half, saved native strip centres | −1.661 mm at 7.50 mm | x within 0.000004 mm |
| flow5 coarse centre, archived XML reconstruction | −15.419 mm at 23.44 mm | x +11.002 mm at 23.44 mm |
| flow5 dense centre, archived XML reconstruction | −0.0140 mm at 324.30 mm | max x +0.00484 mm at 423.91 mm, z −5.439 mm at tip |

VSM's local effective chord is a crossflow projection. Its minimum bare-wing ratio to geometric chord is 0.4702/0.4689 on the 32/64 meshes, around 67/71 mm. That intentional projection is separate from discretizing the curved centre or fin cap. At the native VSM bare 32/half strip centres the largest quarter-chord x departure is 1.100 mm at 7.50 mm, where the geometric chord drops 1.661 mm. The flow5 coarse centre result persists when the panel mesh is refined on the same shape rows, and when coarse geometry is sampled on a dense row set. Providing the original dense centre shape rows corrects the centre chord and x-anchor discrepancy. The z difference at the tip remains because the archived XML transfers the quarter-chord x anchors and constructs z from leading-edge dihedral. There is no native STL in the archive. Treat these positions as derived from the submitted XML and documented quarter-chord rotation. [Archived geometry comparison](../../fw3-issue-28/adapters/geometry-parity.csv) · [flow5 common-grid evidence](../../fw3-issue-28/adapters/followup/README.md)

![B19 planform and quarter-chord discrepancies](b19-planform.png)

The archived AVL SECTION card uses a flat chord baseline and a separate incidence field. At the bare tip its flat quarter chord is 5.439 mm below the geometric quarter chord, while the submitted incidence matches the frozen projected twist within (1.1\times10^{-7})° across the bare wing. The finned incidence convention differs by up to 1.275° in the fin. The deck gives the actual submitted AFIL data and the archived native strip output supplies LE/chord/area. Internally splined mean camber and control-rotated normal vectors remain uninspected. Neutral and deflected AVL runs share the SECTION coordinates. CONTROL cards and the run command supply deflection. Archived MachUpX geometry covers the bare strip chord, quarter chord and reported sweep. The original adapter declined the finned case.

The published coefficient references are 0.255768 m², MAC 0.291101 m and reference span 1.294000 m for both configurations. The frozen XY outline areas are 0.255420 and 0.317740 m² for bare and finned, with leading-edge spans of 0.947416 and 1.283207 m. The chord-times-projected-span and chord-times-arc rules are listed separately. The original W7 replay uses the [0, 0, 0] moment datum. Archived finned AVL and the new control comparison use the warm forward CG at approximately [0.306494, 0, 0.007493] m. A difference between those moment origins is separate from any aerodynamic or geometry effect. [Reference dimensions, extrema and provenance](b19-summary.json)

## Section shape and controls

The saved section metrics compare normalized shapes in their own aligned chord frames and use the frozen local chord for dimensional values. The matched overlays and TE endpoint offsets use the original profile frame, restoring the inverse normalization to the Kulfan fit. Radius is a circle fit over x/c ≤0.005 with at least five nodes. Report its sample count and residual with the result. At the root, the common eight-weight fit versus the frozen contour changes fitted radius by +0.651 mm, maximum thickness by −0.144 mm, maximum absolute camber by −0.007 mm, and the gap by −0.099 mm. XFOIL/flow5 repaneling and AVL AFIL tabulation also change the fitted nose radius. These changes depend on point support and registration. The frozen main section intervals reach 0.78125 mm in the centre encoding and widen outboard. No precision claim about the as-built geometry follows. [Profile metrics](b19-section-metrics.csv)

![Section overlays and surface offsets at matched stations](b19-contours.png)

The physical elevon spans 239.46–453.17 mm on each side and uses the frozen straight hinge. The pinned VSM polar path applies one symmetric command with a 0.64 mean hinge fraction and leaves the lattice geometry unchanged. Transferring that fraction onto each section chord gives an equivalent nominal hinge up to 2.466 mm from the specified line. The table records the signed x and z components. LL passes control metadata to the sectional model with an unchanged lattice. AVL uses the distinct boundary-condition control cards. The signed-control geometry audit rotates the frozen aft contour about the actual hinge and compares that operation with the study-only 2D deformed-contour approximation. [Production and pinned hinge comparisons](b19-hinges.csv) · [Signed ±5° contour audit](../controls/b19-elevon-geometry.json)

## Geometry sensitivities after the audit

Each one-at-a-time change and the combination retained the original 32/64-panel, six-speed, fresh 0°, 1°-step upward continuation and stop rule. All four variants retained 78 common polar-screen-passing states with the exact baseline. The raw chord anchors and fit/resample/refit each contribute negligible changes to integrated lift. The centre-node redistribution changes support and local loading at the same panel count. For 32/half at 9.649 m/s it removes the nominal archived diagnostic bracket within the tested path. At 10.5 and 11.5 m/s, no variant establishes a nominal diagnostic crossing at either density. [Pointwise paired differences](variant-paired-states.csv) · [Crossing details, support and timings](variant-crossings-and-timing.json)

| Change | Max common-state ΔCL | 8 m/s Δ crossing ° at 32/64 | 8 m/s Δ lift N at 32/64 | 8 m/s residual to weight N at 32/64 |
|---|---:|---|---|---|
| Frozen export chord anchors | <0.00000001 | <0.000001 both | <0.000001 both | −6.434 / −6.463 |
| Curvature-weighted centre stations | 0.0104 | +0.275 / +0.149 | +0.101 / +0.057 | −6.333 / −6.406 |
| Fit, sample and refit the common section representation | <0.00000001 | <0.000001 both | <0.000001 both | −6.434 / −6.463 |
| Combined | 0.0104 | +0.275 / +0.149 | +0.101 / +0.057 | −6.333 / −6.406 |

The centre-node variant's nominal limit is at 75.51/85.33 mm at 8 m/s. It changes local utilization by as much as 0.143 at common screen-passing states. This layout study moves local threshold timing and station but explains only about 0.06–0.10 N of the roughly 6.4 N residual at the original diagnostic crossing. A common fit generated from the same original NeuralFoil representation does little here. Section-source sensitivity is addressed separately by the [NeuralFoil/XFOIL comparison](../sections/). The geometry changes supply no prediction-minus-measurement residual for B19. Physical local separation, global stall and installation clearance remain open. [Exact baseline](../replay/exact-raw.json.gz) · [Variant A](A-export-chord-anchors.json.gz) · [Variant B](B-centre-panel-stations.json.gz) · [Variant C](C-common-fitted-section.json.gz) · [Combined](ABC-combined.json.gz)

## Reproduce

Use the [pinned environment and frozen bundle setup](../replay/#reproduce). The first command extracts/audits geometry only. Use the second command after the exact baseline has been generated and checked. The four sensitivity replays used one worker and math thread, 260 s including preparation, comparison and compressed variant writes, and 407 MiB sampled process high-water RSS. The version and commit are in each raw archive.

```powershell
$env:PYTHONPATH = 'src;tools/aero29/adapters'
& $py -m tools.fw_study_1.geometry.b19 --bundle $bundle --output $out
& $py -m tools.fw_study_1.geometry.variants --bundle $bundle --baseline $exact --output $out
```
