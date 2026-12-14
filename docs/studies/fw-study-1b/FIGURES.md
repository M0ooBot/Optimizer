# Study 1B figures | Can the models pick the better wing?

14 December 2026. Nine figures with captions and data sources. For a short article, start with 06 on the old extrapolation, 03 on geometry uncertainty and 09 on washout. The tunnel comparison asks whether the predicted change agrees with measurement. The B19 figures ask whether changing one part of a model gives a repeatable numerical result.

[Study report](https://github.com/M0ooBot/Optimizer/tree/codex/fw-study-1b/docs/studies/fw-study-1b) · [Reproduction tools](https://github.com/M0ooBot/Optimizer/tree/codex/fw-study-1b/tools/fw_study_1b) · [Measurement sources](https://github.com/M0ooBot/Optimizer/blob/codex/fw-study-1b/docs/studies/fw-study-1b/VALIDATION.md)

## 01 · Does taper change lift in the predicted direction?

![Predicted versus measured lift change for four S8036 tapered wings relative to a rectangular wing, in lifting line, AVL and VSM](measurements/summary/s8036-paired-directions.png)

Each point compares a tapered wing with a rectangular wing at the same corrected angle. Right means the tapered wing produced more lift in the tunnel. Up means the model predicted more lift. The diagonal is exact agreement. Grey bands mark changes within 0.02 lift coefficient on either axis. Many measured changes produced little predicted response. Reconstructing chord from the printed aspect ratio left the directional conclusions unchanged. All points come from one experimental family.

[Tunnel study, Fig. 7](https://www.emiliobotero.com/publications/low_re_taper.pdf#page=8) · [Point data](https://github.com/M0ooBot/Optimizer/blob/codex/fw-study-1b/docs/studies/fw-study-1b/measurements/summary/s8036-pair-directions.csv) · [Geometry audit](https://github.com/M0ooBot/Optimizer/blob/codex/fw-study-1b/docs/studies/fw-study-1b/GEOMETRY.md)

## 02 · Can we reconstruct the tunnel wings two ways?

![Five RPI half-wing outlines reconstructed from two sets of published dimensions, with a NACA 0015 contour and its fitted section](rpi/rpi-geometry.png)

The wall is at the left of each planform. The continuous and dashed outlines use different published dimensions. They almost coincide. The dotted line joins the quarter-chord stations. The last panel compares the airfoil coordinates with the curve supplied to the section model. Agreement here checks our reading of the dimensions. The photographs cannot reveal the exact mounted twist or the wall boundary layer.

[Neal and colleagues, Fig. 2](https://arxiv.org/pdf/2308.12442#page=4) · [Reconstructed stations](https://github.com/M0ooBot/Optimizer/blob/codex/fw-study-1b/docs/studies/fw-study-1b/rpi/rpi-geometry-stations.csv)

## 03 · How much can a drawing change the answer?

![The effect of using dimensions read from the S8036 drawing on paired lift changes for lifting line, AVL and VSM](measurements/drawing-summary/drawing-directions.png)

The dark point uses the stated dimensions. The blue stroke uses the printed aspect ratio. The orange line shows how far the answer moves when we use the outlines traced from the paper. A diamond means that one outline gave a tie and the other cleared the grey band. None of the points moved all the way from a clear gain to a clear loss. The cross marks a missing comparison. The drawing test cannot tell us how precisely the physical wings were manufactured.

[Pointwise classifications](https://github.com/M0ooBot/Optimizer/blob/codex/fw-study-1b/docs/studies/fw-study-1b/measurements/drawing-summary/drawing-directions.csv) · [Drawing dimensions](https://github.com/M0ooBot/Optimizer/blob/codex/fw-study-1b/docs/studies/fw-study-1/taper/figure2-planform-comparison.csv)

## 04 · Where is the most important missing measurement?

![VSM spanwise lift and angular margin on two panel counts, with gaps inboard](vsm/b19-supported-span-margin.png)

The two meshes give similar lift distributions across the wing. The gaps beneath them matter. Each cross marks a place where the calculation could not establish a section peak. A cross at zero carries no numerical margin. The inboard gap includes the neighbourhood of the original warning around 83 mm. The shaded region covers the elevon and the dashed line marks the start of the outer 40% of the wing.

[VSM replay and input definitions](https://github.com/M0ooBot/Optimizer/tree/codex/fw-study-1b/docs/studies/fw-study-1b/vsm)

## 05 · What happens when we ask the fitted models to produce the load?

![LL16 and AVL direct lift at 8 metres per second, with their spanwise section margins at eight degrees](attached/b19-direct-and-margin.png)

The horizontal dotted line is weight. The highest sampled lifting-line point is well below it. AVL reaches it near 17.76° but lacks independent evidence that the flow remains attached. On the right the two models put the smallest local margins at different span stations at the same angle. Their local flow conventions differ. The two wings also carry different total lift at this angle.

[Lifting-line probes](https://github.com/M0ooBot/Optimizer/blob/codex/fw-study-1b/docs/studies/fw-study-1b/attached/A-attempts.csv) · [AVL probes](https://github.com/M0ooBot/Optimizer/blob/codex/fw-study-1b/docs/studies/fw-study-1b/attached/B-attempts.csv)

## 06 · How far did we extrapolate?

![The linear W7 lift trend compared with ten direct LL16 samples at the fitted speed](compare/historical-w7/ll16-w7-direct.png)

The old calculation used just two samples, 0° and 4° at 9.649 m/s. Its fitted speed of 9.054 m/s would require the horizontal line's lift coefficient. When we ran the same resolution directly at that speed, the largest sample carried only 4.79 N of the required 9.01 N. The dashed extension shows the scale of the extrapolation. The experiment gives no measured stall angle for this aircraft.

[Data behind the plot](https://github.com/M0ooBot/Optimizer/blob/codex/fw-study-1b/docs/studies/fw-study-1b/compare/historical-w7/ll16-w7-direct.csv) · [Full historical probe](https://github.com/M0ooBot/Optimizer/blob/codex/fw-study-1b/docs/studies/fw-study-1b/attached/historical/A/retrospective.json)

## 07 · Can any method establish the weight match?

![All three direct lift curves at 8 metres per second against the required lift coefficient](compare/results/b19-direct-lift.png)

Each column asks the same question of a different solver. Only AVL reaches the weight line. Its open circles mean that the calculation cannot establish whether the wing still has attached flow. The VSM series stops when further calculations lose support. The blank region is unknown.

[Direct states and exclusions](https://github.com/M0ooBot/Optimizer/blob/codex/fw-study-1b/docs/studies/fw-study-1b/compare/results/b19-cases.csv)

## 08 · What can we still learn below the required lift?

![Folded wind-axis lift and supported section reserve at lower loads with missing values left blank](compare/results/b19-span-margin.png)

From left to right the models are lifting line, AVL and VSM. The top panels show where the wing carries the load. The lower panels need another piece of information, a trustworthy maximum for the local section. Blank regions indicate missing support. A value above one can occur when the local section carries negative lift. The panels use different vertical scales.

[Folded lift data](https://github.com/M0ooBot/Optimizer/blob/codex/fw-study-1b/docs/studies/fw-study-1b/compare/results/b19-common-span-loads.csv) · [Section support](https://github.com/M0ooBot/Optimizer/blob/codex/fw-study-1b/docs/studies/fw-study-1b/compare/results/b19-native-span-margin.csv)

## 09 · What consistently moves lift inboard?

![Change in the outer and elevon share of lift under eight design variations, showing a consistent washout response at low lift](compare/results/b19-share-direction.png)

At the lower lift coefficient, adding washout moved lift inboard across all three models and both meshes. Removing it moved lift outboard. Each point compares a modified wing with its baseline at the same load. The grey band is two percentage points of total lift. The crosses mark missing pairs on the original paths. The plots describe how the load moved. The measured stall response of these wings remains unknown.

[Numerical signs by method](https://github.com/M0ooBot/Optimizer/blob/codex/fw-study-1b/docs/studies/fw-study-1b/compare/results/b19-cross-method-stability.csv) · [Separate VSM control checks](https://github.com/M0ooBot/Optimizer/blob/codex/fw-study-1b/docs/studies/fw-study-1b/vsm/alternative-cl010-paired.csv)
