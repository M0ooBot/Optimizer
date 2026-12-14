# S8036 raster outline stress test

The previously digitized Figure 2 corners are a drawing, with no demonstrated manufacturing bound. Use their root and tip chords and tip quarter-chord offsets as a separate numerical sensitivity. Hold the mirrored halfspan, nominal coefficient area and MAC, UIUC section shape, Reynolds speed basis and incidence fixed. This models the illustrated outline rather than the earlier aspect-ratio-rounding choice. [Frozen drawing corners](../../../fw-study-1/taper/figure2-planform-comparison.csv) · [Verified drawing geometry](../drawing-native/drawing-geometry-check.csv)

| Method | Paired lift states | Largest absolute CL change | Residuals spanning the central observation | Residuals partly reduced | Changed taper calls |
|---|---:|---:|---:|---:|---:|
| LL | 50/50 | 0.01868 | 0 | 11 | 15/40 |
| AVL | 50/50 | 0.01382 | 2 | 5 | 14/40 |
| VSM | 49/50 | 0.02181 | 0 | 9 | 5/39 |

The printed aspect-ratio change moves CL by at most 0.00194 across the three methods and changes no taper direction from its nominal classification. The raster outline shift changes some classifications one step, either from tie to increase or from decrease to tie. None reverses increase to decrease or the converse. When nominal and drawing outcomes define a tested range, every changed classification becomes inconclusive against the frozen ±0.02 CL band. The revised outline has only two pairwise residual ranges spanning a central tunnel observation, both AVL. It cannot explain the measured geometry trends or their experimental uncertainty. One VSM attached point fails its polar screen and leaves one of the 40 taper opportunities unpaired. [Residuals and paired coverage](drawing-residuals.csv) · [Direction changes and the combined range](drawing-directions.csv)

![Nominal, printed-AR and raster-outline S8036 lift changes by taper and method. Diamonds mark changed tie classifications.](drawing-directions.png)

The three native workers completed the LL and AVL attachment-only batches in 26.8 s. VSM reuses the nominal acquisition plan, starts at −4° and keeps the −2° warmup, then advances every 2° through 8°. Only 0–8° are compared. Each actual zero-Mach AVL state is reused as a normalized coefficient at the other Reynolds label. [Native evidence and timing](../drawing-native/drawing-native-timing.json) · [VSM scores](../../vsm/s8036-drawing/drawing-C-scores.csv) · [VSM raw](../../vsm/s8036-drawing/drawing-C-raw.json.gz)

```powershell
& $py -m tools.fw_study_1b.measurements.drawing_native --output $env:TEMP/study1b-drawing --wsl C:/Windows/System32/wsl.exe --avl /home/m0obot/.local/bin/avl --workers 3
& $py -m tools.fw_study_1b.measurements.drawing_reduce --nominal $env:TEMP/study1b-taper-summary/s8036-points.csv --native $env:TEMP/study1b-drawing/drawing-native.csv --vsm $drawing_vsm --output $env:TEMP/study1b-drawing-summary --rounding-directions $env:TEMP/study1b-taper-summary/s8036-pair-directions.csv
```
