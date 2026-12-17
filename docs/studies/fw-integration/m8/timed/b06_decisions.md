# B06 decisions from the authenticated saved indexes

**The reduced arm does not preserve B06â€™s direct evidence or its governing signed roll settings.** All four pairs reproduce the same differences from the exact saved indexes. No reduced forecast passes the affected settings. Each forecast remains estimate-only, while its matched direct setting retains a measured failure.

| B06 result per run | Direct arm | Reduced arm |
| --- | ---: | ---: |
| Logical cases accounted | 159 | 159 |
| Direct cases | 136 | 130 |
| Estimated cases | 0 | 6 |
| Excluded / unresolved cases | 18 / 5 | 18 / 5 |
| Native-tested signed settings | 46 | 40 |
| Analytical empty-interval failures | 2 | 2 |
| Primary W5 matrix disposition | Fail | Fail |
| Aggregate W5 disposition | Unresolved | Unresolved |

## Which signed evidence changed

The six estimates are the high-pitch warm expected 8 m/s initial-launch LEVEL, FULL and STEADY settings, in both roll directions. Their parents are supported. Direct native brackets fail to balance at all six settings. The reduced run retains no native bracket or measured parent lift for those signed settings and does not supply a direct command. The 0° diagnostic cap collapses each feasible bracket to the neutral command. The direct deficit comes from the retained neutral coefficient and control slope. The numbers below compare that failed-bracket margin with the separate forecast margin.

| Initial launch role, at the high pitch edge | Direct deficit (both signs) | Reduced forecast deficit (both signs) |
| --- | ---: | ---: |
| LEVEL | âˆ’6.96721Â° | âˆ’6.96257Â° |
| FULL | âˆ’6.94347Â° | âˆ’6.94328Â° |
| STEADY | âˆ’6.95429Â° | âˆ’6.95129Â° |

Each 8 m/s high-pitch direction goes from four directly assessed margins to one. Direct LEVEL governs both high-pitch signs. With those brackets absent in R, the remaining direct outcome is OFFâ€™s analytical empty signed interval at âˆ’0.57020Â°. The direct and reduced governing numbers use different failure evidence. The surviving empty interval is a geometric failure with no solver calls.

For both signs, the overall 8 m/s direct governor changes from initial OFF low pitch to initial LEVEL low pitch. The margin moves from âˆ’6.9779007Â° to âˆ’6.9780204Â°, a 0.0001198Â° deterioration within the 0.25Â° numerical comparison ceiling. The governing case still changes. The 10 m/s and 8 m/s nominal-pitch governors stay the same. Qualified W4 common travel remains absent. The diagnostic cap is 0Â°.

## Pitch, missing comparisons and warnings

Both arms retain aggregate W3 failure, governed by `warm-expected.launch.initial.off`. The `design-high.launch.initial.level` case remains unsupported in both arms. D retains a conditional W3 failure from a +19.77053Â° pitch command and a âˆ’15.10386Â° worst margin. R withholds the command and four W3 margins and classifies the check unresolved. Neither arm supplies a qualified operating point at that condition.

Each projected pair retains 803 within-tolerance comparisons, 1,165 comparable values without a numeric tolerance and 94 missing comparisons. Of the 94, 54 are absent in both arms, 34 are absent only in R and six are absent only in D. The six D-only absences are required roll commands from failed brackets where R has a forecast command. The R-only absences include the six measured parent-lift values, four W3 margins and the affected longitudinal outputs. The replay checks the recorded absences against the exact saved rows and preserves that denominator.

All 11 original saved warning IDs and severities agree. The W5 warning keeps the unresolved disposition but its source moves from initial OFF minus low to initial LEVEL minus low. No other original warning changes. Both Flow5 entries stay excluded for unqualified B06 geometry. The bare low-speed diagnostic supports seven of nine settings and does not qualify physical stall. The completed CG grid provides no recommended station. W9 stays open on the uncut motor and propeller installation, with final CAD and 15 mm disc clearance checks outstanding. The unchanged aggregate outcomes do not establish parity of the reduced workflow.

## Replay scope

The verifier uses the common authenticated exact-index reader and the sealed public summary and details at `dd628e3fe6d484cd355da383cf98261c363f0d97`. It independently checks the retained compact roll probes, the signed stops, the estimate-only authority and the matches to published compact decision data. Scheduler, client and dense native-object bodies are outside the exchange. The verifier does no native work and emits only public IDs, counts and calculated measurements. No saved originals are copied.

Run the common B06 saved-index command with the locally authorized bundle. The isolated synthetic tests run under the same CPU and thread restrictions.

```sh
taskset -c 20 nice -n 19 env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  python3 -B -m unittest discover -s docs/studies/fw-integration/m8/timed -p test_b06_decisions.py
```
