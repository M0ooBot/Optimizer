# Candidate A's 1.898 mm discrepancy

The original flying-wing reader sampled 3,157 points from its analysis wing against the nearest curved face of the source STEP. The maximum was on the upper trailing edge at guide station 62.5 mm. The source was the `fw1-003-centre-long-nose-widest-tail15` bundle from Wing-Builder `6d367ce3`. Its sections SHA-256 is `7d7ec54ec6207945d97b6a1c07bc4e0583eb804e2691eb60f9ad6c3988b75629`. The wing STEP digest is `9cf4b911b27b2f44d0dfd8d6b7d5799267e3319dcea1321b4ea6cfe2366beb10`.

| Measurement on A | Distance |
|---|---:|
| Largest adapter-to-exported-rib placement difference over all 39 main-wing stations | 0.000240 mm |
| Largest nearest-skin distance across the 50 mm bounding rib | 0.000047 mm |
| Largest nearest-skin distance across the 75 mm bounding rib | 0.000052 mm |
| Original straight-panel midpoint to STEP at the upper trailing edge | 1.898466 mm |
| Same station and upper trailing edge after refining the exported sections | 0.0000024 mm |
| Maximum across the corrected 41-point ring at 62.5 mm | 0.000057 mm |

In native CAD xyz millimetres the old midpoint was approximately (−62.5000, 0.5988, −317.6254). Wing-Builder's centre law puts that node at (−62.5, 0.5864, −315.2655). The 25 mm station spacing made the Optimizer join two points on a curved trailing edge with a straight span. The nearest STEP point lay at a different station, giving a smaller distance than the 2.36 mm displacement between corresponding nodes. The bounding-rib measurements rule out a millimetre-scale twist, units or frame error at this location. The original Wing-Builder export report independently measured centre and outer-wing/open-fin CAD-to-law maxima of 0.000039 and 0.000373 mm respectively.

Wing-Builder now subdivides a delivered centre interval if a law node differs from straight interpolation by more than 0.012 mm at the quarter, half or three-quarter span points. Candidate A needs 84 centre stations including both ends, up from seven. An independent check at 15 interior fractions per resulting interval found a maximum corresponding-node error of 0.011791 mm, compared with 2.897076 mm on the original grid. These are sampled maxima. The change adds actual design-law sections to future exports. Frozen older sections retain their original geometry on replay. [Wing-Builder change](https://github.com/M0ooBot/Wing-Builder/commit/38122ca7)

For an independent check, use the bound `definition.json` and geometry, evaluate `CentreSurface.points` at the stated fractions, and compare with linear interpolation of the same outline nodes. To reproduce the STEP witness, build the AeroSandbox main wing from those sections, call `mesh_body` with 20 chordwise intervals per side and no symmetry, tip or trailing-edge closure, and interpolate the ring at guide station 62.5 mm. Transform the upper trailing-edge vertex to native CAD millimetres and query the curved faces of `wing.step` with OpenCascade's `BRepExtrema_DistShapeShape`. The production evaluator verifies the bound files and reads the upstream export measurements.

## End-to-end export check

Wing-Builder `38122ca7` exported the same centre law and the SG90 installation workbook as a new `fw3-a-benchmark` revision. The Optimizer read all 116 main-wing stations and 24 open-fin stations, verified the bound bytes and recovered the export's measured centre maximum of 0.00003880 mm. The combined outer-wing/open-fin measurement was 0.00000643 mm. Reading this fresh geometry took 0.37 seconds on the solve device. This is the input-reading stage alone.

W1 passed with two outer print segments per half and both capped fins fitting. The full centre measured 300.00 × 73.23 × 400.00 mm in Wing-Builder CAD xyz and was reported for the designer's split. W8 passed on both installed spar halves. W9 returned provisional because this producer revision predates the per-part geometry evidence. Its benchmark catalog also includes test-only power approvals. The manifest, sections and export-check SHA-256 digests are `4e0a4c7c23c46949ba661bb8d1510e3fd650380bb452f6b71239fda99cfb0ed4`, `906dd03375878d13055f6b3bcf1c6e105daf0ffa8e4cf81fcd40e62fcdeb0129` and `f94850235d8e859b934835b8cbf1b5901d54fc38427f9bdcb2b0fb52ab1af1d6`.

Wing-Builder `a481cf39` then independently remeasured W9 on the same delivered STEP files and workbook, using the production catalog. All seven envelope measurements cleared their configured floors. The least clearance was 1.497 mm at each tube socket, and the provisional propeller disc cleared by 36.191 mm. The Optimizer matched the CAD, workbook and catalog and left W9 open. The receiver is unselected in this workbook, and the other installation roles still lack an approved source or placement. The checker took 130.4 seconds on one CPU at export time. [Measured installation result](../tools/data/fw3-runtime/A-envelope-result.json)
