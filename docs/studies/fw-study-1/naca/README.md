# NACA TN 2284 geometry audit

The report specifies three approximately AR 3.4 planforms for this check. The test used a half-model on a turntable flush with the Ames 7 × 10 ft tunnel floor. The floor provided the reflection plane. The original unswept section was NACA 64(1)-212, perpendicular to the unswept quarter-chord line. The rotated C and D wing sections lie at the sweep angle to the tunnel symmetry plane. No specimen surface scan or manufacturing tolerances are provided. Alpha uses the reported geometric and wall-corrected incidence. Individual alignment and twist calibration are unavailable. The pitching-moment reference is the lateral axis through 25% of the reported mean aerodynamic chord. The geometric estimate of its streamwise location depends on the reconstructed area weighting. No hinge or control surfaces are documented. [Hopkins TN 2284 pp. 2–4, Figs. 1–3 and Tables I–II](https://ntrs.nasa.gov/api/citations/19930082940/downloads/19930082940.pdf#page=14)

## G01–G04 results

Figure 2 gives a rotation at 38% of unswept root chord, a positive-sweep filler at the floor, and an equal-area definition for the tip chord and reference span. The planform reconstruction models the illustrated quadratic corners from the printed 0.2 and 0.4 tip-chord proportions, then rotates and clips to the floor. For unswept E, the independently constructed cut from D agrees with the E table reconstruction to 0.434 mm in maximum local chord. The drawing leaves actual fabrication, cap shape and filler section thickness unresolved. The inference has no measured thickness or camber under the filler or around the rounded tip. The slip in published versus reconstructed area is retained.

| Sweep/model | Reported / reconstructed area (m²) | Published reference / reconstructed tip-to-tip span (m) | Reported / reconstructed MAC (m) | Corrected minus blind AVL x datum (mm) |
|---|---:|---:|---:|---:|
| 0° / E | 0.50725 / 0.51709 | 1.32283 / 1.34022 | 0.39441 / 0.39173 | +0.016 |
| +35° / D | 0.62988 / 0.63809 | 1.46304 / 1.47212 | 0.48128 / 0.46719 | +6.931 |
| +45° / C | 0.73579 / 0.74139 | 1.57886 / 1.58440 | 0.52578 / 0.51335 | +14.196 |

The aft datum offsets in the last column come from integrating the archived planform's area-weighted quarter-chord with the same geometry. The reconstruction's corresponding quarter-chord location differs from the corrected legacy datum by about −0.044, +0.785, +0.929 mm. These coordinate changes are tracked separately from changing any geometry. The tabulated drawing precision gives half-step rounding of 1.524 mm for span and 0.1524 mm for chord. The assumed linear taper, corner construction, unknown tip and filler shapes, and unspecified experimental uncertainty are separate limitations. [Numeric geometry audit](geometry.json) · [Original pitch datum correction](../../fw3-issue-28/tunnel/naca-pitch-datum-correction.csv)

The maximum absolute chord discrepancy between archived deck and reconstruction is about 10–12 mm and occurs in the outer span where the deck straightens the tip. The archived AVL and both flow5 input planforms use the same ten nominal ribs to printed deck precision. LL uses 16 subdivisions per fitting interval, and VSM uses a 32-strip rib placement per half-wing. Their reproduced thin-surface vertex coordinates come from the archived adapter inputs. The VSM constructor reproduced the folded quarter-chord warning for +45°. Its largest geometric-to-effective chord change reaches 190 mm on that planform. The intentional crossflow chord and thin geometry are distinct from departures in the source planform. MachUpX starts with the same archived quarter-chord and streamwise contour inputs and a local swept-section correction. Its final internal geometry, the exact AVL thin-lattice camber slope and the final native flow5 meshes were not recovered, so the audit supports their emitted inputs. [Station geometry and differences](station-deltas.csv) · [LL and VSM lattice vertices](thin-lattice-vertices.csv) · [Native AVL evidence](../../fw3-issue-28/tunnel/naca-raw.tar.gz) · [Native flow5 files](../../fw3-issue-28/adapters/sweeps/native-logs-and-inputs.zip)

At 35% of the published semispan the nominal oblique slice raises +45° camber by about 0.17 mm over the cosine-ordinate input. Near the root and rounded tip the plotted and tabulated comparison omits the oblique slice wherever the straight-region reconstruction has no shape support. Profile metrics retain the sampled leading-edge circle radius, vertical TE gap, camber and thickness, at exactly matched stations where supported. The full section tables retain geometric, native AFIL and fitted NeuralFoil curves. [Section coordinates](section-coordinates.csv) · [Section measurements and signed model deltas](section-metrics.csv) · [Nominal NACA coordinate source](https://m-selig.ae.illinois.edu/ads/coord/n64212.dat)

![TN 2284 planform and quarter-chord overlays and nominal oblique section profiles](geometry-overlays.png)

## G05–G06 · Loading and pitch

The original AVL and LL lift and pitch slopes replayed to archived precision. All 190 states returned. The root-filler probe moves one collinear station to the drawn seam without increasing the count. First it runs a grid-only control, then removes the triangular filler on that same grid. This keeps the numerical effect of moving the station visible. Removing the documented filler is an exploratory representation change. All coefficient references stay fixed and the pitch translation is tracked as its own case.

| +45° case | AVL dCm/dCL residual | LL dCm/dCL residual | AVL / LL common span-load MAE |
|---|---:|---:|---:|
| Blind datum | −0.01217 | −0.18228 | 0.05123 / 0.17597 |
| Corrected datum | +0.01480 | −0.15523 | 0.05123 / 0.17597 |
| Tip and oblique geometry | +0.01526 | −0.15691 | 0.05128 / 0.17591 |
| Filler grid control | +0.01523 | −0.17875 | 0.05121 / 0.21521 |
| Filler omitted | −0.02021 | −0.18591 | 0.04792 / 0.24423 |

The +45° datum translation changes pitch slope by +0.02697 for AVL and +0.02705 for LL before any geometry change. The tip and oblique variants change the corrected slope by at most about 0.00054 for AVL and 0.00169 for LL, below the archived ±0.004 extraction estimate for slope. Their +45° lift-slope changes stay within 0.00006 per degree against the ±0.0005 per degree extraction estimate. Those variants leave the larger original errors unexplained. At +45°, removing the filler changes pitch slope −0.03544 for AVL and −0.00716 for LL on their matching root mesh. The mesh change before removal moves LL −0.02352. At +35° and +45° the AVL exploratory filler range crosses the measured pitch slope, but the source explicitly describes the installed filler. The overlap supplies no basis to prefer the absent filler as a reconstruction. The report supplies no experimental repeatability bound for these points. [Per-point measurement, changes and signed residuals](residuals.csv) · [Residual intervals by variant family](residual-ranges.csv) · [Matched span-load scores](loading-score.json) · [All states](states.csv) · [Native solver files](native-raw.tar.gz) · [Timings and failure coverage](metadata.json)

The 0°, +35° and +45° common span sets have five, six and seven stations. AVL has the smaller weighted load error on the original and tested geometry variants at each sweep. That ordering applies to these higher-Re cases. The original +45° predictions remain the sealed result. Replays after the original registration are retrospective.

## Replay

Use Python 3.12 with pinned AeroSandbox 4.2.10 and the VSM checkout at a2a91cb02c05cef4c0201dfe2a666eba8e941f0f on the Python path. The official PDF is the input for the transcribed [Figure 2 dimensions](https://ntrs.nasa.gov/api/citations/19930082940/downloads/19930082940.pdf#page=14). Run from the checkout root. No aerodynamic states are evaluated.

```bash
PYTHONPATH="src:.:${vsm_checkout}/src" MPLBACKEND=Agg OPENBLAS_NUM_THREADS=1 \
  python -m tools.fw_study_1.naca.audit --pdf "$tn2284_pdf" --out "$geometry_dir"
```

The [locked protocol](PROTOCOL.md) fixes the no-tuning comparison and preserves the original +45° blind predictions. Loading and pitching moment here describe the higher-Re case.

With the original AVL 3.52 binary (SHA-256 `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a`), replay the G05–G06 variants. The retained batch took 251.5 s at one worker, including all native output and archive preparation.

```bash
PYTHONPATH="src:.:${vsm_checkout}/src" OPENBLAS_NUM_THREADS=1 \
  python -m tools.fw_study_1.naca.sensitivity --avl "$avl" --out "$sensitivity_dir"
PYTHONPATH=src:. OPENBLAS_NUM_THREADS=1 \
  python -m tools.fw_study_1.naca.reduce "$sensitivity_dir"
```
