# MH45 geometry audit

The measurement is one midspan section from Charles Fox's smooth model. The Appendix A table was independently extracted by the bounding boxes of its two pairs of columns, checked against the rendered page and matched the archived 86 points exactly. The upper and lower endpoints share the same ordinate at x/c = 1. The first recorded nose point is at x/c = 0.00004, followed by a much larger lower-surface step than the corresponding upper-surface step. The spanwise section geometry, mount alignment and specimen-specific zero offset are unavailable. [Measured coordinates and apparatus](https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf#page=287)

## G01–G04 results

The model was mounted horizontally between endplates with nominal 0.05 in (1.27 mm) end gaps and brass-tube supports. The standard nominal chord and span were 304.8 and 854.075 mm. Their rectangular product is 0.26032206 m². The quoted ±1/64 in applies to those dimensions. The facility measured a midspan section with a coordinate measuring machine, whose local measurement uncertainty is unspecified. The six-significant-figure geometry of the model elsewhere, including the ends near the mounts, is unavailable. The published correction used a computed quarter-chord moment and supplies no measured pitching moment. [Facility, coordinate measurement and data reduction, Chapter 2](https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf#page=26) · [Measured section chapter](https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf#page=158)

| Profile | Vertical TE gap (mm) | Max thickness (mm) | Max camber (mm) | Fitted leading-edge radius range (mm) |
|---|---:|---:|---:|---:|
| Measured CMM section | 0.000 | 31.648 | 5.847 | 2.686–5.326 |
| Nominal MH45 | 0.000 | 30.008 | 5.202 | 3.055–4.730 |
| Common analytic Kulfan fit | 0.679 | 31.665 | 5.853 | 3.110–5.424 |
| XFOIL raw, 160 saved nodes | 0.000 | 31.702 | 5.844 | 2.562–5.425 |
| XFOIL raw, 240 saved nodes | 0.000 | 31.702 | 5.844 | 2.953–5.197 |
| XFOIL common fit, 160 saved nodes | 0.679 | 31.664 | 5.854 | 3.126–5.276 |

The nose estimates use three fixed fitting windows and their range is an estimator sensitivity. The 0.75%-chord window has four measured samples, a 2.686 mm radius and a 0.093 mm radial fit RMS. The first lower-side nose increment is 1.911 mm in x, compared with 0.250 mm on the upper side. The printed coordinate increment corresponds to 3.05 μm at nominal chord. These values limit the interpretation of the leading-edge radius independently of the as-built shape difference. The inferred gap in the analytic fit reflects the input curvature model. Section offsets are evaluated only at common support. XFOIL uses the saved repaneled points and NeuralFoil uses the analytic Kulfan representation. Neither section model explicitly contains the endplates or mounts. [Geometry and source hashes](geometry.json) · [Station-wise contour coordinates](contour-points.csv) · [Signed surface and shape offsets](contour-differences.csv) · [Archived XFOIL input and panels](../../fw3-issue-28/sections/mh45-contour-xfoil-raw.tar.gz)

![MH45 CMM and nominal contours with XFOIL and NeuralFoil representations](contour-overlays.png)

## G05–G06 · Attached-lift sensitivity

The archived raw, CADD, common-fit and NeuralFoil cases reproduce all five measured-angle predictions to their saved precision at both Reynolds numbers. The nose-only XFOIL variant loses one of those samples at Re 102,100. The table scores on the four or five points common to every variant. The coefficients below are signed biases against the measured ascending branch.

| XFOIL contour and paneling | Re 102,100 (4/5) | Re 203,700 (5/5) |
|---|---:|---:|
| Raw, 160 nodes | +0.21848 | +0.19550 |
| Raw, 240 nodes | +0.31505 | +0.23778 |
| Local CADD, 160 nodes | +0.20400 | +0.18580 |
| Fitted nose only | +0.19410 | +0.18036 |
| Fitted trailing edge only | +0.04108 | +0.01026 |
| Fitted nose and trailing edge | +0.04100 | +0.01008 |
| Full fitted contour, 160 nodes | +0.04100 | +0.00996 |
| Full fitted contour, 240 nodes | +0.04125 | +0.01008 |

The aft-region replacement reduces the raw bias by 0.17740 and 0.18524 Cl, nearly the entire full-fit effect in this experiment. Its residuals span +0.03210 to +0.04890 Cl at the lower Re and −0.02450 to +0.02200 Cl at the higher Re. The latter range spans zero across different angles. Each point's change and the nominal 1.5% lift and 0.08° measurement estimates are saved separately. On the same shared measurements, NeuralFoil's full-fit MAE is 0.04407 and 0.01964, compared with the aft-region XFOIL MAE of 0.04108 and 0.02006. The raw solver ranking is sensitive to contour choice. The imposed aft shape and open fitted TE gap differ from the measured endpoints, so these runs cannot isolate a physical discrepancy from XFOIL's reaction to its input. The targeted comparison gives no separate drag or peak result. [Signed residuals and uncertainty per point](geometry-residuals.csv) · [Paired scores, replay deltas and timings](geometry-sensitivity.json) · [Native files](geometry-sensitivity-raw.tar.gz)

## Replay

Use Python 3.12 with AeroSandbox 4.2.10, NumPy 2.4.6, SciPy 1.18.0, Matplotlib 3.11.1 and Poppler 26.01.0. The SHA-verified source PDF is the official [UIUC Volume 1 report](https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf). Run from the checkout root with the project's dependencies importable. No flow solution is started.

```bash
PYTHONPATH=src:. MPLBACKEND=Agg OPENBLAS_NUM_THREADS=1 \
  python -m tools.fw_study_1.mh45.audit --pdf "$lsat_pdf" --out "$geometry_dir"
```

The [locked protocol](PROTOCOL.md) specifies the local shape and panel-density variants separately from physical tolerance.

With the pinned XFOIL executable, replay the G05–G06 cases and regenerate the residuals and native archive in a fresh destination.

```bash
PYTHONPATH=src:. OPENBLAS_NUM_THREADS=1 \
  python -m tools.fw_study_1.mh45.sensitivity --xfoil "$xfoil" --out "$sensitivity_dir"
```
