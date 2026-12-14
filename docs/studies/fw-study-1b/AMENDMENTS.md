# Study 1B change log

The pre-run [freeze at abb437c8](https://github.com/M0ooBot/Optimizer/tree/abb437c8/docs/studies/fw-study-1b) remains available. All observations in the [register](VALIDATION.md) that enter a comparison were previously exposed. There was no new holdout extraction.

## 14 December 2026 · Input and documentation corrections

- The initial case file carried the archived replay origin as moment reference. Before controlled comparisons the fixture metadata was aligned with the warm forward CG specified in the protocol, approximately (306.494, 0, 7.493) mm. The native C regression retains the historical origin. All nine geometry hashes are unchanged. The serialized derivative hashes changed with the reference metadata. A translated moment cannot change the aerodynamic loads or the shape.
- The joint record description had damaged characters in the measured comparison text. Its encoding was repaired. The frozen numeric rules, coverage targets and case list are unchanged.
- The first native AVL attempt used the controlled span target of 96, producing 192 strips per half. The historical allocation used a target of 40 and produced 154. We keep the first run as a resolution check and use the stock allocation for the historical replay. The controlled mesh targets remain 96 and 192. Report the actual strip counts alongside those targets.

## 14 December 2026 · Exploratory inversion

After seeing the S8036 fixed-incidence replay, we added a separate equal-lift check to ask whether the chord interpretation affects required angle. Before that inversion we selected CL 0.25, 0.50 and 0.75, adjacent increasing supported points from 0–8°, and the existing 0.5° band. Unbracketed cases stay missing. These results carry no independent score and do not change the 40 frozen fixed-angle comparisons.

## 14 December 2026 · Exploratory drawing sensitivity

The aspect-ratio ambiguity moves the mean chord by only 0.180 mm. To address the geometry question over a larger documented range, use the five [Study 1 readings from Figure 2](../fw-study-1/taper/figure2-planform-comparison.csv) as drawn, including root and tip chord and tip quarter-chord offset. Keep span, speeds, contours, reference dimensions and scoring grid fixed. Before these new runs, select the same 50 attached points and 40 paired taper comparisons per method, reporting shifts in signed residuals and fixed-angle direction under the original bands. The measured and nominal results were already visible. This checks the consequence of interpreting the drawing literally. It supplies no tolerance on the as-built specimen and cannot alter the frozen scores.
