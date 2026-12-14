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

## 14 December 2026 · Solver limits and sequencing

- After assigning at least one strip to each exported interval, AVL's second target of 192 produced 257 strips per half and 6,168 vortices. The pinned executable has a 5,000-vortex limit and failed in setup on the attempt and the permitted retry. Preserve those failures. Before inspecting replacement predictions, choose target 123 from a geometry-only check, yielding 206 strips per half and 4,944 vortices, retaining all vertices and 12 chordwise panels. Compare against the 192 strips per half realized by the primary target of 96. This is a small resolution change and supplies weak evidence about mesh convergence.
- LL16 direct evaluations took tens of seconds each and several GiB per worker. Use two single-threaded workers where memory permits. Prioritize the full 8 m/s baseline, both lower-load controls on each geometry, historical root probes and the repeated candidate timing. For the remaining baseline speeds begin with 0°, 4° and 6°, extending a supported branch to a bracket or the first loss of support. Keep unrun high-angle extensions separate from numerical failures. The finite state budgets, coverage rules and treatment of unsupported loads are unchanged.

## 14 December 2026 · Continuation and comparison checks

- The C event check now requires a connected earlier path and coverage of possible earlier competitors. The comparison grid also merges two numerical representations of the same 60% boundary that differed by less than 10⁻¹⁶ m. This changes serialized grid metadata. The exported aerodynamic geometry and numerical solver states are unchanged.
- At 8 m/s, the first C interpolation towards CL 0.10 found a steep local-angle change on the way to the original upper sample. Retain the failed match. As a diagnostic, check repeatability of the proposed state with a different seed and, where the lower portion is connected and brackets the target, re-solve on that smaller interval within the original refinement allowance. Apply the same test to variants. Do not use a later branch to fill a gap or count these checks as independent cases.
