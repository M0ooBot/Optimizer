# Study 2 profile drag comparison

Keep the current production drag path. Neither tested replacement satisfies the measured accuracy and paired-coverage rules. The hybrid runs much faster on the tested section workload. Both profiles leave incomplete drag budgets on the uncut installed B19. The available tunnel data measures the clean C. Fox MH45 section, so B19 drag, electrical power, endurance and W9 remain outside its validation. [Frozen protocol](PROTOCOL.md) · [Geometry and tunnel evidence](../TUNNEL.md)

## Measured MH45 drag

The replay attempted all 40 observations across nine original Reynolds blocks, including ten predeclared cruise points with positive measured Cd and 0.20 ≤ Cl ≤ 0.60. Fitted XFOIL A and hybrid C matched 28 and 39 observations respectively. The common subset contains 28 observations. Five of nine blocks met the 80% common coverage rule, including three of the four blocks with primary cruise points. Six of ten cruise points met the target with A and five with C. The raw closed-edge XFOIL control matched all ten primary points and met the numeric target at seven. Its support differs from the fitted XFOIL at 12 of the 40 observations, and three jointly supported observations outside the primary subset cross the 15% line between the two representations. [Point-by-point scores and wake readings](mh45.json)

![Signed relative Cd errors at the ten measured MH45 cruise points](mh45-cruise-errors.png)

At Re 302,600 and Cl 0.488, the fitted XFOIL path lacks a contiguous bracket in both strategies. The raw closed-edge prediction has Cd 0.009586 versus measured 0.0094, an absolute difference of 0.000186. The four wakes span 0.0006. Geometry alone changes support at that point. At Re 101,100 and Cl 0.220, fitted and raw XFOIL are within 15%. The hybrid chooses NeuralFoil, which returns 0.013943 versus a measured 0.0165, giving −15.50%. The published wakes span 0.0041. This point shows a solver-source contrast on the common fit. It also straddles the target in the combined comparison with raw XFOIL. At Re 60,900 and Cl 0.534, fitted XFOIL misses the target by 0.000129 Cd beyond the allowed band, and the wake range of 0.0095 spans more than twice that entire 0.00444 half-band. These differences never change the reference wake-average target. [Native contour, polar and attempt archive](mh45-native.tar.gz)

| Curve production | Cold wall (s) | Warm median (s) | Warm range (s) | XFOIL paths per trial |
|---|---:|---:|---:|---:|
| A, clean MH45 | 25.80 | 25.25 | 24.90–26.10 | 18 |
| C, clean MH45 | 1.16 | 1.17 | 1.08–1.20 | 4 |
| A, installed B19 | 119.74 | 118.82 | 111.50–123.15 | 380 |
| C, installed B19 | 22.50 | 23.06 | 22.78–23.65 | 78 |

The timers include contour preparation, paths, extraction and report writing. The raw closed-edge control runs separately. Clean MH45 timing includes one persistent 15 s timeout on a fitted XFOIL path in A. C avoids that path and uses NeuralFoil for broad coverage, including points where XFOIL A lacks support. The installed timing excludes the already measured independent trim and full characterization. The warm medians correspond to about 95% shorter clean-curve and 81% shorter installed profile workload for C. The missing physical accuracy and coverage govern adoption. [Clean timing evidence](mh45.json) · [Installed timing evidence](b19-installed.json)

## Installed 12 m/s B19 profile budget

Use the bound full-finned and deflected state, computed by stock AVL on the original uncut geometry. The two arms carry identical lift targets and the frozen exported geometry throughout. Every total requires all 190 starboard strips with a mirrored counterpart. Both methods cover all ten deflected strips. A covers 33 of 48 tip-blend/fin strips and C covers all 48. In the original-frame replay, A covers 158/190 strips and C covers 184/190. This is 90.06% and 98.43% of strip area. The common 158 strips give profile drag 0.299421 N from A and 0.302916 N from C. The remaining areas leave both whole-aircraft totals and power estimates unresolved. [Trim state and installation](../trim/cruise-level-installation.json) · [Per-trial coverage and results](b19-installed.json) · [Per-strip native audit tables](b19-native-audit.tar.gz)

The supported streamwise NeuralFoil reference gives total drag 0.518071 N, including 0.189057 N of Trefftz induced drag. A post hoc fixed-attitude sensitivity applies only the +0.003495 N common-strip C-minus-A profile difference to that total and holds nominal drag outside those strips. The fixed-attitude power calculation first rebalances axial thrust to 0.520825 N and 17.40204 W at the nominal drag. The direct trim record accepted 0.518766 N and 17.36616 W within its frozen residual tolerance. Using the exactly rebalanced reference, the common-strip delta changes demand by +0.003513 N, electrical draw by +0.06125 W, and endurance by −0.1731 min. This sensitivity leaves the two partial A/C budgets and their tested trim attitude intact. [Common-subset sensitivity](b19-installed.json)

## Shared fit and frame sensitivity

Actual native NeuralFoil calls used the same eight-per-side analytic weights, nose term and trailing-edge thickness as the contours emitted to XFOIL. The weight differences are zero and sampled XFOIL input coordinates differ from the analytic reconstruction by at most 5.1 × 10⁻¹³ chord before XFOIL's independent 160-panel redistribution. The original normalization rotates the section by 0.03724° for measured MH45 and by as much as 1.734° in installed B19. Nominal-to-normalized coefficient scale differs by 0.004% for MH45 and by at most 0.146% on the installation. The common-frame variant preserves the original-frame zero-incidence seed in both sweep directions and makes the nominal coefficient basis explicit. [Frame protocol](COMMON-FRAME.md) · [Native parameter and input audit](geometry-identity.json)

The separate clean MH45 common-frame pair changes available support on one fitted XFOIL observation and two raw XFOIL observations. Hybrid support and the ten-point cruise result remain the same. These coverage changes occur outside the ten cruise points. [Common-frame MH45 scores](mh45-common-frame.json)

In the separate common-frame replay, support changes at two A strips and one C strip. A covers 158/190 strips and 87.31% of area. C covers 183/190 and 95.07%. Both cover 9/10 deflected strips. The physical inputs, strip lookup weights and propulsion binding are shared with the original run. The missing strip solutions still leave both drag and power totals unresolved. The post hoc C−A drag delta for each run's common strip set shifts by 0.000071 N, a net change that also reflects which strips the two runs jointly support. On the identical 157/190 strips supported by both A and C in both frames, the original C−A delta is +0.0034945484 N and the common-frame delta is +0.0034951226 N. A loses strip 136 and gains strip 151. C loses strip 136. This leaves the identical-strip delta unchanged to 0.000001 N. The single common-frame replay serves as a formulation sensitivity. [Installed common-frame scores](b19-common-frame.json) · [Common-frame attempt tables](common-frame-native-audit.tar.gz)

## Reproduce

Run the verified pinned upstream XFOIL 6.99 executable. Start both Python stages from the repository root and use distinct private output directories.

```bash
export PYTHONPATH=src:.
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m tools.fw_study_2.drag.run --profile mh45 \
  --xfoil /path/to/pinned/xfoil --out /tmp/mh45-study
python -m tools.fw_study_2.drag.run --profile installed \
  --xfoil /path/to/pinned/xfoil --out /tmp/b19-drag-study --frozen /tmp/trim-study/frozen \
  --strips docs/studies/fw-study-2/trim/cruise-level-strips.csv \
  --installation docs/studies/fw-study-2/trim/cruise-level-installation.json
python -m tools.fw_study_2.drag.plot /tmp/mh45-study/study.json /tmp/mh45-study/cruise-errors.png
python -m pytest -q tools/fw_study_2/drag
```

Repeat either command with `--normalized-check` for the separate common-frame pair. The geometry audit requires the two original output paths, the exact B19 strips and trim context, and the verified frozen archive. Use `python -m tools.fw_study_2.drag.audit_geometry --help` for its arguments.
