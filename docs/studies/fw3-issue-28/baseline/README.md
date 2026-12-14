# B19 geometry and baseline replay

The exact B19 geometry replays the 4° loading discrepancy. LL16 places 23.86% of its total lift inside ±150 mm, AVL places 52.80% there, and the two bare-wing CFD runs in issue 28 give 49.54% and 49.70%. The CFD runs used fully turbulent Spalart–Allmaras with wall functions and no prism layers. Treat them as numerical comparators. The 4° point supports a loading comparison and leaves the physical stall and drag questions open. [Issue 28](../b19-4deg-strips.csv) · [Baseline scorecard](p03-scorecard.json) · [Integrated strips](b19-overlay-summary.csv)

![B19 strip loads](b19-span-load.png)

| 4° source | Total lift (N) | Within ±50 mm (N) | Within ±150 mm (N) | Shares inside ±50 / ±150 mm |
|---|---:|---:|---:|---:|
| LL16 replay | 1.56438 | 0.09025 | 0.37324 | 5.77% / 23.86% |
| AVL replay | 1.87759 | 0.34234 | 0.99141 | 18.23% / 52.80% |
| OpenFOAM 438,042 cells, issue table | 2.13515 | 0.35033 | 1.05780 | 16.41% / 49.54% |
| OpenFOAM 719,232 cells, issue table | 2.33546 | 0.39406 | 1.16077 | 16.87% / 49.70% |
| OpenFOAM 729,729 cells, fins included, issue table | 2.36700 | 0.39870 | 1.15208 | 16.84% / 48.67% |

The reported finned CFD main-wing bands sum to 2.30667 N. The published whole-aircraft total leaves 0.06033 N outside those reported bands. The two end bins span only 23.708 mm each on the bare wing, and all series retain the original force integrated over their displayed bands. Replayed forces are binned by physical interval overlap.

## Frozen inputs and geometry

The archive bundles the saved screen’s inputs, original optimizer evidence and B19 export. The manifest records SHA-256 for every file, the solver pins, contract for withheld cases, atmosphere and reference values. The run reference area is 0.2557684742 m² and the MAC is 0.2911011777 m. The bare main-wing semispan is 473.707815 mm. Both solver geometries use the same reference span of 1.2940000001 m. The measured 1.2832065731 m in the full geometry parity table is twice the maximum sampled leading-edge lateral station, while the aircraft reference reaches the projected fin cap. The right elevon runs from 239.46 to 453.17 mm, with the last controlled interval ending at a supplied straight hinge point. Positive command drives the trailing edge down. The saved run had nine unresolved CG stations. The saved forward power-off trim was 5.89444° angle and +4.86756° elevon at 12 m/s, with CG at [0.3064936194, 0, 0.0074930102] m in AeroSandbox axes. [Manifest](manifest.json) · [Frozen inputs](b19-frozen.tar.gz)

The bare LL quarter-chord points match the export within 0.000003 mm. On the full surface, the maximum quarter-chord difference is 0.0042 mm and the maximum sampled skin-coordinate difference is 0.0186 mm. The LL aerodynamic lattice uses a thin surface. Section thickness and camber enter through the exact exported airfoil coordinates passed to NeuralFoil. AVL's thin deck places its quarter chord in the x direction and applies an incidence correction for section camber, so the greatest three-dimensional displacement of that quarter-chord point is 5.45 mm on the bare wing even though the leading edges agree within 0.000007 mm. AVL section camber and thickness corrections enter through the airfoil files and CLAF cards. Geometry plots show the right half around the centre and fin joints. The AVL deck has both mirrored halves, and the force results validate symmetry. Physical resampling against a closed CAD exporter remains outside this light-export comparison. [Geometry parity](b19-geometry-parity.json) · [Section-by-section geometry](b19-geometry-parity.csv)

![B19 geometry parity](b19-geometry-parity.png)

## What creates the LL centre trough

At 4°, the inner 0–50 mm of the starboard wing has a width-weighted circulation of 0.0813 m²/s and mean induced-angle contribution of −4.45°. At 275–300 mm the corresponding values are 0.2034 m²/s and −0.63°. NeuralFoil at the input geometric incidence gives a larger section lift inboard, 0.574 versus 0.265, and the trough is already apparent in the solved circulation and its lift in uniform freestream. For the inner band, using the solved velocities and profile forces changes its projected force from 0.04642 to 0.04512 N. Section normalization and the W7 fit act on an already depleted inboard flow. These measurements localize the effect to the coupled circulation solve, where sweep enters the chord-normal speed, diagonal force normalization and the induced-velocity system. They do not isolate a particular term as the sole cause. [Trace bands](b19-ll-trace-bands.csv) · [Raw panel trace](p03-raw.tar.gz)

![B19 lifting-line trace](b19-ll-load-trace.png)

At 4°, LL8 gives CL 0.1117907537 and LL16 gives 0.1110690568. Reducing the LL16 vortex core from 10⁻⁶ to 10⁻⁸ m reduces total lift from 1.5644 to 1.4740 N and force within ±50 mm from 0.09025 to 0.06209 N. These coarse changes preserve the disparity with AVL. AVL 12-chordwise and 154-strip halves close the historical rounded FS lift to the rounded FT total within 0.000034 N. At 85.15625 mm the original FS rounds the two section coefficients to `cl = 0.1870` and `cl_norm = 0.7642`. The latter divides local strip lift by the perpendicular-flow dynamic pressure with the same strip area. Use streamwise speed and chord for the first section comparison and their perpendicular projections for the second. On canted surfaces, collect global wind-axis force through the AVL FSB vectors and retain the local FS quantities for the section calculation. [Scorecard](p03-scorecard.json) · [Raw AVL FS, FT and deck](p03-raw.tar.gz)

The flat rectangular AR 4 control ran for both solvers with the same flow and a 0.25 m² reference area. Each closed integrated panel/strip lift against its total, and the reflected forces agreed to within roundoff. The control exercises the adapter and conventions. It does not establish B19's thick centre-section aerodynamics. [Rectangular and B19 cases](p03-scorecard.json)

## Same-export source provenance

The issue revision `d641fc2f` and PR #29 head `e78b661f` have the same Git `src` tree (`2cb669a5e95b2bd171f82d34206b3801ce41481c`). The reproduced 4° LL trough therefore uses the issue solver code. The first flying-wing W7 revision tested, `b618c06e`, accepts the exact B19 bundle and reproduces CL 0.11106905679214585, total lift 1.56437837547455 N and the 23.86% share inside ±150 mm at 4°, with the same AeroSandbox and NeuralFoil versions. The intermediate `db513e98` rejects the same bundle because its light-export schema classifies the manifest as containing full CAD artifacts. The trough is present by `b618c06e`, the earliest affected revision tested. Its onset before that revision remains unresolved. [Revision evidence](b19-revision-provenance.json)

To run the same-hash B19 4° numerical snapshot on `b618c06e`, first unpack the frozen inputs with the normal checkout active. Then stage that revision’s source and pass its source directory first in `PYTHONPATH`. Use the pinned solver packages and one BLAS thread. Run the Git commands from a shell where the checkout is accessible to Git.

```bash
export PYTHONPATH=src:.
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m tools.aero29.baseline.freeze unpack runs/b19-issue28-frozen
mkdir -p runs/b19-b618c06e
git archive b618c06e src | tar -x -C runs/b19-b618c06e
PYTHONPATH=runs/b19-b618c06e/src:. python -m tools.aero29.baseline.revision_replay \
  --source runs/b19-b618c06e/src --revision "$(git rev-parse b618c06e)" \
  --source-tree "$(git rev-parse b618c06e:src)" --solve-4deg \
  --bundle runs/b19-issue28-frozen/inputs/designs/flying-wing-1/geometry/b19 \
  --out runs/b19-b618c06e/b19-4deg.json
```

Omit `--solve-4deg` for the geometry-only check. The numerical command reports lift coefficient, total and central shares, and force closure. Compare it with the issue replay before varying solver-package versions.

## Follow-up probes

- [Geometry isolation and matched-lift sweeps](geometry.md)
- [B19 section limits and W7](W7.md)

## Replay

From the checkout root in WSL, use a Python environment with the versions in the manifest and the stock AVL binary verified there. Run each line with the same environment. The example uses `/home/m0obot/fw1-b/Optimizer/.venv/bin/python` on the study machine.

```bash
export PYTHONPATH=src:.
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m tools.aero29.baseline.replay --avl /path/to/avl --out /path/to/new-p03
python -m tools.aero29.baseline.diagnostics --p03 /path/to/new-p03 \
  --bundle /path/to/new-p03/frozen/inputs/designs/flying-wing-1/geometry/b19 \
  --out /path/to/diagnostics
python -m pytest -q tools/aero29/baseline/test_baseline.py
```

The original bare AVL snapshot in this handoff used precise local FS forces for band integration. The repeat command also writes the FSB geometry-axis force projection and precise MRF totals. The FSB recheck at 4° changes integrated bare-wing lift by about 0.0000025 N and closes to the precise total within 0.0000027 N.
