# OpenFOAM 14 against clean MH45 tunnel data

At Re 201,900 and 4.68°, fine-grid fully turbulent SA estimated 22% more profile drag and 0.024 less section lift than the clean C. Fox MH45 measurement. The fine pressure residual remained above its limit in both the 3,600-step comparison and the separate 4,500-step extension, where the drag excess was 25%. SST-LM reduced the coarse-grid drag error relative to SST, with unsettled force histories and persistent model warnings.

## Measurement and geometry

The attached-region reference is clean C. Fox MH45 run `JG00116.DAT` in the UIUC Low-Speed Airfoil Test programme. The drag sweep used a mean Reynolds number of 201,900. Its lift and drag come from the same row at each incidence. The four drag values in the last column are measurements at different span stations, so their range describes observed spatial variation. [Frozen test data](../sections/sources/MH45.DRG) · [Source and facility provenance](../sections/mh45-provenance.json)

| Drag-run α | Measured Cl | Published Cd | Four individual wakes, min–max |
|---:|---:|---:|---:|
| 3.22° | 0.492 | 0.0115 | 0.0111–0.0121 |
| **4.68°** | **0.650** | **0.0130** | **0.0120–0.0136** |
| 6.14° | 0.803 | 0.0151 | 0.0141–0.0156 |

The separate ascending lift run `JG00115.DAT` at Re 203,700 recorded Cl 0.506 at 3.26°, 0.652 at 4.66° and 0.800 at 6.12°. These values provide nearby lift context without combining Reynolds blocks. Facility estimates include ±0.08° in angle and 1.5% in Cl. The stated drag instrument and repeatability contributions were below 1% and 1.5%, respectively. Its indicative span-sampling estimate near Re 200,000 was 1.5% on one E374 case. The observed MH45 anchor span range is 0.0016 in Cd. [Frozen lift data](../sections/sources/MH45.LFT) · [P01 uncertainty discussion](../sections/README.md#measured-mh45)

The P01 as-built coordinates came from the C. Fox model in Appendix A. The 86 raw points include coincident trailing-edge endpoints and the published leading-edge corner. Translating this contour vertically by 0.00012 chord placed the coincident trailing-edge endpoints on the benchmark's closed wake seam. The raw coarse C-grid then had 53 open cells, 26 non-orthogonality errors and 52 incorrectly oriented faces, and was rejected before a solve. [As-built coordinates](../sections/sources/mh45-as-built.dat) · [Raw checkMesh output](raw-contour-checkMesh.log)

The solver cases used the same eight-weight AeroSandbox Kulfan reconstruction archived in P01. The full fit differed vertically from the measurements by up to 0.160% chord on the upper side near the nose and 0.111% on the lower side at the trailing edge. The mesh generator used 85 of the 399 fit points, moved the two trailing-edge x coordinates to 1 by less than 0.0001% chord each, and connected the reconstructed 0.22265%-chord finite trailing-edge base. The trace between the retained points is the benchmark's cubic Hermite interpolation. Both mesh sizes share this geometry and therefore cannot measure the force sensitivity to the fit, the nose smoothing, or the base. The reconstruction supplies the shape between the archived measurements. [P01 geometry audit](../sections/README.md#as-built-contour-sensitivity) · [Scoring protocol](protocol.md)

## Spalart–Allmaras initial checks

The same full-turbulence SA setup was used on the 35,868-cell coarse grid and 58,745-cell fine grid. The computational chord is 0.3048 m and the modeled span is 0.003048 m. With ν = 1.5 × 10⁻⁵ m²/s, a speed of 9.9360 m/s gives Re 201,900. The one-cell span has empty side boundaries and the 25-chord C-grid is an unconfined two-dimensional representation of the corrected tunnel condition. The first grid-line spacings are 0.00008c and 0.00006c. SA used ν̃/ν = 3 in the freestream, `nutUSpaldingWallFunction` at the wall, and no transport equation for natural transition. Drag is the sum of wall pressure and viscous forces projected along freestream, including the fitted trailing-edge base. [Scoring protocol](protocol.md)

| Initial 1,800 steps | Cl | Cd | Max wall y⁺ | Max first p residual, last 100 |
|---|---:|---:|---:|---:|
| SA coarse | 0.62672 | 0.016294 | 1.408 | 2.36 × 10⁻⁴ |
| SA fine | 0.62726 | 0.016398 | 1.087 | 3.38 × 10⁻⁴ |
| Tunnel, sample 6 | 0.65000 | 0.013000 | — | — |

The initial drag means differed by 0.000104 between grids, compared with a fine-grid excess of 0.003398 at fixed incidence. Both meshes met the normalized mass imbalance limit at 10⁻⁵. Both exceeded the pressure residual limit of 10⁻⁴, and these 1,800-step estimates give an inconclusive formal accuracy screen. [Complete initial reduction](initial-result.json)

At 2,700 steps, stronger relaxation reduced the final Cd ranges to 0.000032 coarse and 0.000109 fine. The Cd means were 0.016240 and 0.016320. Their difference of 0.000080 was about 2.4% of the fine-grid measured error. Peak first pressure residuals fell to 1.09 × 10⁻⁴ and 1.50 × 10⁻⁴. Both still missed the fixed screen. The final extension preserved the relaxation, physical inputs, spatial schemes and mesh. [2,700-step reduction](sa-2700-result.json)
## Final Spalart–Allmaras comparison

At the 3,600-step checkpoint the fine grid estimated **Cd 0.01585 versus 0.01300 measured**, an excess of 0.00285 (+21.9%). Fine Cl was 0.6262 versus 0.650 measured (−0.0238). Interpolating the same-Re measured drag at CFD Cl gives Cd 0.01277, increasing the computed drag excess to 0.00307. The fixed-angle drag discrepancy exceeds the benchmark band of ±0.0025 and all four measured wake values. **The formal lift and drag comparisons remain inconclusive because the fine pressure residual missed its numerical gate.** [Final reduction](result.json)

| Final 3,600 steps | Cl | Cd | Pressure Cd | Viscous Cd | Max wall y⁺ | Max first p residual, last 100 |
|---|---:|---:|---:|---:|---:|---:|
| SA coarse | 0.62676 | 0.016263 | 0.005408 | 0.010855 | 1.410 | 5.62 × 10⁻⁵ |
| SA fine | 0.62620 | 0.015848 | 0.005001 | 0.010847 | 1.091 | 1.26 × 10⁻⁴ |

The two grids agreed within their coefficient-difference limits and passed the mass-balance and force-window checks. The final Cd ranges were 0.000022 coarse and 0.000018 fine over the last 100 iterations. At that checkpoint the grids differed by 0.000415 Cd, mainly in pressure drag. Fine Cd fell 0.000472 between the 2,700- and 3,600-step windows, also mainly through pressure drag. Despite the small final-window ranges, this sensitivity to iteration matters because the excess over the screening band was only 0.000348. The final pressure and viscous force components sum to total drag. The tunnel wakes supply total drag alone, leaving the physical component split unresolved. [Final reduction](result.json) · [2,700-step reduction](sa-2700-result.json)

Both SA grids show positive downstream upper-surface shear at the final checkpoint. The short lower-surface reversal within the first 0.4% chord is beside the nose and can include the stagnation region. This one incidence checks the reconstructed clean MH45 section. The fitted leading and trailing edges, single Reynolds number, steady closure and single-span-cell geometry limit what it can establish about B19's thicker sections, elevons, spanwise loading, and stall.
### Fine-grid sensitivity at 4,500 steps

An additional fine-only continuation retained the geometry, mesh, closure, spatial schemes and relaxation. It gave Cl 0.62816 and Cd 0.016273, with a fixed-incidence Cd excess of 0.003273 (+25.2%). Interpolating the tunnel drag at the CFD lift gives a Cd excess of 0.003481. Fine Cd rose by 0.000425 relative to the 3,600-step mean, including a 0.000421 increase in pressure Cd. The fine 4,500-step and coarse 3,600-step drag means differed by 0.0000105 at these separate checkpoints. [Fine extension reduction](sa-fine-4500-result.json)

The final 100 steps met the force settling limits, with a Cd range of 0.0000411 and normalized mass imbalance below 1.86 × 10⁻⁹. The first pressure residual reached 1.212 × 10⁻⁴ and still exceeded the 10⁻⁴ limit. Taken with the earlier fine windows, the drag excess persists while the pressure contribution and the amount of the excess are iteration-sensitive. The formal two-grid verdict at the common 3,600-step checkpoint remains inconclusive. [Native fine extension archive](mh45-fine-4500.tar.gz)
## Matched SST and SST-LM closure check

The two 2,400-step cases share byte-identical 35,868-cell meshes, physical settings, wall-function family and SST inlet fields. The assumed boundary turbulence intensity of 0.0800% is within the facility's reported bound of 0.1%. The inlet k/(ων) ratio is 1. Both solutions read approximately 0.069% turbulence intensity at one chord upstream. The test lacks a measured inlet turbulence length scale and local transition observations for this MH45 point. [Final reduction](result.json) · [Facility description](../sections/mh45-provenance.json)

| Model | Cl | Cd | Pressure Cd | Viscous Cd | Max wall y⁺ | Max first p residual, last 100 |
|---|---:|---:|---:|---:|---:|---:|
| SST | 0.62346 | 0.015872 | 0.005565 | 0.010306 | 0.107 | 6.61 × 10⁻⁵ |
| SST-LM | 0.64054 | 0.013651 | 0.007979 | 0.005672 | 0.530 | 1.53 × 10⁻² |
| Tunnel | 0.65000 | 0.013000 | — | — | — | — |

Turning on transition transport lowered mean Cd by 0.002221 on this grid. A 0.004634 reduction in viscous Cd was partly offset by a 0.002413 increase in pressure Cd. The resulting mean Cd is 0.000651 above the measured mean. The transition case exceeded the force-range limits in both Cl (0.006489 versus 0.006000) and Cd (0.000990 versus 0.000250). It also exceeded the pressure residual limit by a factor of 153 and reported `maxLambdaIter(10)` in all final 100 iterations. The steady iteration histories and one-grid comparison leave its experimental accuracy inconclusive. Wall y⁺ is from the active wall treatment, so the tabulated SST values describe the `nutkWallFunction` readback on the SA coarse-grid near-wall geometry. [Final reduction](result.json)

At the last SST-LM checkpoint, the upper surface showed reversed shear at approximately 0.296–0.367, 0.385–0.417 and 0.420–0.542 of chord. The SST upper surface showed positive downstream shear. The snapshot shows a modeled separation difference with transition enabled under the same SST inlet settings. Its topology and transition stations remain unresolved with the limited numerical convergence and the absence of a measured shear trace. At the separate P01 Re 203,700 lift block, XFOIL mean lift bias changed from +0.1955 on the raw contour to +0.0100 on the fitted contour at the same 160-node setting. This is measured-reference evidence for contour representation sensitivity. The failed raw-contour CFD mesh leaves that effect unresolved for OpenFOAM. For the identical coarse CFD mesh, enabling transition raised mean Cl by 0.0171, with the numerical limits above. [P01 contour sensitivity](../sections/README.md#as-built-contour-sensitivity) · [Final reduction](result.json)

The fully turbulent estimates all underpredicted section lift here. The separate three-dimensional FX 63-137 wing overpredicted measured lift at its low-incidence reference point. The two benchmarks use different articles, flow geometry and observations, so their lift errors do not define a transferable correction. [Final reduction](result.json) · [P07 wing evidence](../cfd/README.md)
## Published CFD reference points with other profiles

At nominal Re 200,000, the pinned CFD repository's steady SA tests at E387 (E) 2.01° and 5.02° predicted about 25% and 28% more profile drag than measured, respectively. At the nearby 5.04° E387 point at Re 100,029 the SA drag error instead was −27%. Continued Clark Y (B) SA near 4.7° predicted 1.2% excess drag at Re 100,000 and 45% excess at Re 200,000. The two SD7037 cases at Re 101,400 and 151,400 had +16% and +32% drag errors. These are different physical articles and operating points. Their numerical screens and measured drag differences show why a universal fully turbulent drag correction would be unreliable. [E387 anchor](https://github.com/M0ooBot/CFD/blob/ac096957368c1ebcfb6f4d2325e74c6019cc1897/benchmarks/e387/README.md) · [E387 holdout](https://github.com/M0ooBot/CFD/blob/ac096957368c1ebcfb6f4d2325e74c6019cc1897/benchmarks/e387/holdout/README.md) · [Clark Y continuation](https://github.com/M0ooBot/CFD/blob/ac096957368c1ebcfb6f4d2325e74c6019cc1897/benchmarks/sections/continuation/README.md) · [SD7037 and Clark Y](https://github.com/M0ooBot/CFD/blob/ac096957368c1ebcfb6f4d2325e74c6019cc1897/benchmarks/sections/README.md)

The controlled SST-LM comparison in the same repository decreased viscous Cd and increased pressure Cd on E387 and Clark Y. The net shift went in opposite directions at the two reported anchors. Their SST-LM steady cases missed numerical gates. A change toward the measured drag can support investigating transition modelling, with applicability limited by the specific article, turbulence inputs, and numerical stability. [E387 transition comparison](https://github.com/M0ooBot/CFD/blob/ac096957368c1ebcfb6f4d2325e74c6019cc1897/benchmarks/e387/transition/README.md) · [Clark Y transition comparison](https://github.com/M0ooBot/CFD/blob/ac096957368c1ebcfb6f4d2325e74c6019cc1897/benchmarks/sections/transition/README.md)

## Replay

The runs used OpenFOAM Foundation 14 in WSL2 with one local solver process per case. The pinned benchmark and all six source file hashes are checked before Python imports them. Store generated cases on the native Linux filesystem. Set `cfd_repo` to the local CFD checkout, and start with a fresh `scratch` directory. The two original SA runs used the source export prepared at the start of the run. Their original `run.json` predates the source-hash fields. The reducer verifies and records its own source hashes, and the continuation solves also recorded the checked hashes independently.

```bash
source /opt/openfoam14/etc/bashrc
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
cfd_repo=/path/to/CFD
scratch="$HOME/mh45-cfd-replay"
mkdir -p "$scratch/cfd"
git -C "$cfd_repo" archive ac096957368c1ebcfb6f4d2325e74c6019cc1897 | tar -xf - -C "$scratch/cfd"

# Run from the Optimizer checkout root.
for grid in coarse fine; do
    python -m tools.aero29.cfd_section.run "$scratch/cfd" "$scratch/sa-kulfan-$grid" --mesh "$grid"
    python -m tools.aero29.cfd_section.run "$scratch/cfd" "$scratch/sa-kulfan-$grid-2700" \
        --continue-sa "$scratch/sa-kulfan-$grid" --relaxation stronger --iterations 2700
    python -m tools.aero29.cfd_section.run "$scratch/cfd" "$scratch/sa-kulfan-$grid-3600" \
        --continue-sa "$scratch/sa-kulfan-$grid-2700" --iterations 3600
done
for model in SST SST-LM; do
    python -m tools.aero29.cfd_section.run "$scratch/cfd" \
        "$scratch/${model,,}-kulfan-coarse" --model "$model" --iterations 2400
done
python -m tools.aero29.cfd_section.reduce "$scratch/cfd" "$scratch/initial" \
    "$scratch"/sa-kulfan-{coarse,fine}
python -m tools.aero29.cfd_section.reduce "$scratch/cfd" "$scratch/sa-2700" \
    "$scratch"/sa-kulfan-{coarse,fine}-2700
python -m tools.aero29.cfd_section.reduce "$scratch/cfd" "$scratch/reduced" \
    "$scratch"/sa-kulfan-{coarse,fine}-3600 "$scratch"/{sst,sst-lm}-kulfan-coarse
python -m tools.aero29.cfd_section.run "$scratch/cfd" "$scratch/sa-kulfan-fine-4500" \
    --continue-sa "$scratch/sa-kulfan-fine-3600" --iterations 4500
python -m tools.aero29.cfd_section.reduce "$scratch/cfd" "$scratch/sa-fine-4500" \
    "$scratch/sa-kulfan-fine-4500"
python -m pytest -q tools/aero29/cfd_section/test_section.py
```

The expected raw-coordinate mesh rejection can be reproduced with `--geometry raw --mesh-only` in a separate new case directory. The [native evidence archive](mh45-cases.tar.gz) keeps the mesher input, dictionaries, `checkMesh` and solver logs, force and flux histories, and selected terminal fields. OpenFOAM mesh geometry is deterministic for a given archived contour and grid. To audit the packaged evidence, extract with `tar -xf` into a fresh directory and run the same `reduce` commands on the extracted cases with `--restore-mesh`. Compare the regenerated mesh SHA-256 values and complete `result.json` with the corresponding tracked JSON. Add `python -m tools.aero29.cfd_section.package` followed by an output archive path and the case paths to regenerate the native archive.
