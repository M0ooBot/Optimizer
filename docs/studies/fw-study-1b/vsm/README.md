# Method C · nonlinear rib-aligned VSM

On controlled bare B19, VSM matched CL 0.05 on both meshes for all nine geometries. The primary paths directly matched CL 0.10 on five of 18 geometry–mesh pairs. A separately diagnosed lower subinterval increased numerical match coverage to 17 of 18. All 108 weight-demand comparisons lacked a connected supported load bracket. No first section peak passage or conditional speed qualified. Use Method C's low-incidence loading only for comparison here. Neither the centre-section warning nor variation in integrated lift measures physical stall resistance.

## Native reference and actual lookup queries

Fresh native runs reproduced all 221 archived states, crossing values and common numerical fields. This includes the original ascending 8 m/s path on 32 and 64 panels per half. Separately repeating 6–7° in 0.05° steps yielded the old diagnostic cutoff at 6.2115° and 2.5813 N, and at 6.3292° and 2.5563 N, respectively. Both carried about 28% of the 9.014 N reference weight. The denominator in the −2° to 24° diagnostic search is still climbing at 24°. In the −22° to 32° lookup it is still climbing at 32°. Neither gives a bounded physical or numerical interior maximum at the warning strip. The low-angle numerator uses the local crossflow speed and effective chord, and the three-quarter-chord α drives circulation. The quarter-chord angle sets the force direction. [Native archive parity](native/exact-comparison.json) · [Refined states and strips](native/refined-raw.json.gz) · [Prior diagnosis](../../fw-study-1/replay/)

The separate native observer preserved exact outputs on 41 states. The two 8 m/s meshes made 467,392 and 1,737,600 Picard angle interpolation calls and none exceeded the −22° to 32° lookup. At 9 m/s the 32-panel mesh registered 77,032 above-table calls on the original higher-angle path. Its first affected 9° state had 1,372 above-table trial queries and two final above-table strips. The Reynolds-refresh row-clipping counter remained zero. The controlled path stops when final operating support breaks. It recorded no angle or Reynolds-refresh clips in 117,532,096 trial angle queries. This distinction prevents conclusions from a zero refresh counter alone. [Direct observed queries](native/native-angle-queries.json) · [Controlled output inventory](continuity-and-demand-audit.json)

## Controlled comparison

The synthetic geometry uses the exported strip frames and the frozen warm forward CG for moment. The pinned rib-aligned nonlinear solver runs single-threaded, supplying circulation and local crossflow Reynolds number. This implementation uses the archived span/Re interpolation with a 0.05° section table from −22° to 32° for both the aerodynamic solve and peak evaluation. Searching every fifth table point reproduces the required 0.25° initial grid, then actual intermediate samples refine the winning ±0.25° bracket. A unique positive interior maximum must have lower adjacent values and sufficient confidence at the peak, flanks and throughout the segment to the queried local angle. At 108 independently checked critical, outer and elevon strip conditions, the largest difference between directly querying NeuralFoil on the exact exported strip contour and the interpolant was 0.01032 section CL. The method's local basis and section interpolation remain visible in the evidence. [Exact local contour checks](exact-local-contour-audit.csv)

The peak passage criterion is a change from positive to nonpositive section peak angle minus local three-quarter-chord angle on the same strip. It requires a connected initial positive state and no missing margin or numerical discontinuity before the passage. An earlier unresolved rival prevents whole-wing attribution. The continuity screen compares each adjacent pair's total CL and same-strip effective angle changes and reports suspect jumps. The primary continuation stops at the first final operating confidence/domain failure. Each candidate's lifted load is retained independently of whether all local peaks are supported. [Controlled runner](../../../../tools/fw_study_1b/vsm/run.py) · [Peak, rival and continuity rules](../../../../tools/fw_study_1b/vsm/peak.py)

| Requested comparison | Covered |
|---|---:|
| Actual controlled attempts, including fresh branch checks and direct refinements | 973 |
| Numerically converged attempts | 973 |
| Final operating polar screen | 801 |
| Final operating screen and all strip peaks | 21 |
| Direct primary CL 0.05 matches at 8 m/s | 18 / 18 geometry–mesh pairs |
| Direct primary CL 0.10 matches at 8 m/s | 5 / 18 geometry–mesh pairs |
| Direct supported weight matches | 0 / 108 geometry–mesh–speed groups |
| Local and whole-wing peak passages | 0 / 108 groups |

At 8 m/s, the last original supported base state was 6° on both meshes. It retained 56/64 and 112/128 supported section peaks at 32 and 64 panels per half. The missing rivals leave whole-wing attribution unresolved. None of the high-speed tracks anchored a connected event, so the conditional speed refinement was not triggered. The offline stricter continuity audit changed zero original event classifications. [Case-by-case demand and branch audit](continuity-and-demand-audit.json) · [Baseline strips](controlled-base.jsonl.gz)

![Method C folded lift and peak-angle margin with unresolved strips marked](b19-supported-span-margin.png)

## CL 0.10 lower-subinterval diagnostics

The original base proposal around 2.6° was within the low side's connected path on both meshes. Its direct force residuals were +0.0232/+0.0165 N before a steep change toward the original 3° upper state, whose local section angles differed by as much as 4.12°/5.54° across 0.37°/0.38° intervals. Fresh and reverse seeds reproduced the same original proposal within 1.75 × 10⁻⁷ CL. A separate refinement discarding that original upper state found CL 0.100008/0.100013 on the established lower subinterval, at 2.5950°/2.5893° and within 0.00013 N of the shared target. The original primary refusal remains in the data. The analogous checks give 17/18 numerical matches across all fixtures, including five primary states and twelve additional diagnostics. The 64-panel increased-washout case remains unresolved despite close force closure and reverse-seed agreement at the original proposed angle, because the lower subinterval cannot bracket the target with continuous support. [Seed results](base-cl010-seed-check.json) · [Base lower-subinterval results](base-cl010-lower-subinterval.json) · [All variant matches and signed differences](alternative-cl010-paired.csv)

Compared with the diagnostic base at the same CL, less washout lowers incidence by 0.51–0.53° and shifts about 0.072–0.075 of total lift into the outer 40%. Elevon-region share rises by about 0.070. More washout shows the opposite change on the 32-panel case, with the 64-panel pair absent. MH45 shifts incidence lower by 0.39–0.40°, outer share higher by 0.034–0.035 and elevon-region share higher by about 0.040. The sweep and taper shifts in these diagnostics stay below 0.019° in incidence and 0.004 in either regional share. These comparisons inherit the diagnostic base correspondence, unresolved section denominators and the twist fixture's small true-chord coupling. AoA and loading are the quantities compared. No measured B19 onset ranking follows. [Geometry isolation audit](../geometry/) · [Paired numerical signs](alternative-cl010-paired.csv)

## Physical case and polar-source scope

The directly compatible section-source sensitivity already exists for bare B19 at 8 m/s, 32 panels/half, common fitted strip contours and matched local Reynolds numbers and angle conventions. At the archived critical strip 82.5 mm, Re 44,643 and three-quarter-chord α 24.188°, NeuralFoil and XFOIL show the same short-window warning. Their short/full utilization pairs are 1.004/0.868 and 1.005/0.828 respectively, with endpoint maxima. Coupling XFOIL moved the diagnostic to 7–8° with only 56/60 of 64 final strips covered. The archived comparison uses a different strip-centred interpolation grid and remains a retrospective source sensitivity. It supplies no direct denominator for the new controlled runs and no ranking credit. [Study 1 matched XFOIL protocol, strip records and commands](../../fw-study-1/sections/)

The [RPI geometry and event comparison](../rpi/) qualifies no modeled onset event. For the [S8036 drawing stress test](s8036-drawing/drawing-C-scores.csv), reconstruction from the raster drawing chords and tip quarter-chord offsets shares the original section, references, flow speed and −4°, −2°, 0–8° upward path. It has 49 of 50 paired candidate states at the five attached comparison incidences. The taper 0.2/Re 100k state at 8° is outside the final lookup. This stress test changes the numerical representation of an illustration. The prior nominal and small rounded-aspect-ratio results provide the physical-case context. [Raw drawing comparison](s8036-drawing/drawing-C-raw.json.gz) · [Prior S8036 model geometry and tunnel results](../../fw-study-1/taper/)

## Reproduce and verify

Use the isolated [frozen geometry fixtures](../geometry/) and [Study 1 environment](../../fw-study-1/replay/#reproduce). Run the three native commands in order before the controlled evaluation. The geometry files and raw tables remain separable by case. Numerical scripts create their own output directory. Set `$native`, `$out` and `$drawing` to fresh output directories. The seed diagnostics accept `--case` and the matching primary compressed JSONL file for each of the nine geometry IDs.

```powershell
$env:PYTHONPATH = 'src;tools/aero29/adapters'
& $py -m tools.fw_study_1.replay.run exact --bundle $bundle --output $native
& $py -m tools.fw_study_1.replay.run refined --bundle $bundle --output $native
& $py -m tools.fw_study_1.replay.trials --bundle $bundle --baseline "$native/exact-raw.json.gz" --output $native
& $py -m tools.fw_study_1b.vsm.run controlled --fixtures $fixtures --output $out
& $py -m tools.fw_study_1b.vsm.run timing --fixtures $fixtures --output $out
& $py -m tools.fw_study_1b.vsm.branch_check --fixtures $fixtures --source "$out/controlled-base.jsonl.gz" --output $out
& $py -m tools.fw_study_1b.vsm.branch_check --fixtures $fixtures --source "$out/controlled-base.jsonl.gz" --output $out --lower-subinterval
& $py -m tools.fw_study_1b.vsm.inspect_contours --fixtures $fixtures --results $out
& $py -m tools.fw_study_1b.vsm.analysis --results $out --geometry "docs/studies/fw-study-1b/geometry/cases.json"
& $py -m tools.fw_study_1b.vsm.s8036 --output $drawing
& $py -m pytest -q tools/fw_study_1b/vsm/test_peak.py
```

VSM 2.3.0 at a2a91cb02c05cef4c0201dfe2a666eba8e941f0f ran on Windows under Python 3.13.14. Package versions, one-worker/one-math-thread provenance, corner cases and timings are saved. The 973 controlled research attempts took 606 s including preparation and writes, with a 567 MiB process high-water RSS. The equal candidate workload used seven scheduled angles and two direct demand refinements per pass. Its cold time was 17.04 s; the three warm passes were 9.48, 9.52 and 10.11 s, with 9.52 s median. The timing preserves a fresh table and probe each pass while the warm process retains imports and the native JIT state. The geometry/peak code was independently reviewed. Regression cases cover below-unity passage, endpoint, missing flank, ties, confidence, leading-strip changes, early discontinuity, earlier unresolved rivals and bin edge registration. [Candidate timing](timing.json) · [Study batch timing](controlled-timing.json)

## Attempt accounting

| Method C workload | Actual aerodynamic state attempts | Frozen allowance per method |
|---|---:|---:|
| Controlled primary paths and direct demand refinements | 865 (824 scheduled + 41 refinements) | 2,592 |
| Path challenges and separately diagnosed lower subintervals | 135 (108 fresh checks + 15 supplemental seed checks + 12 lower refinements) | 2,592 |
| Native, refined, observer and benchmark replays | 352 (221 exact + 54 refined + 41 observed + 36 timed) | 1,500 |
| New physical-family geometry replays | 300 (230 RPI + 70 S8036 drawing) | 2,000 |
| **Total Method C** | **1,652** | Part of the 27,000-attempt study-wide cap |

The largest controlled geometry–speed–mesh group used 12 primary and lower-subinterval attempts combined, with at most two refinements per demand target. The frozen limits were 24 and four respectively. No event or speed refinements were triggered. The supplemental base diagnostics used both fresh and reverse seeds, and all supplemental seed and lower-subinterval results keep the primary eligibility unchanged. The counts exclude polar queries, refusal rows that made no solver call and internal Picard retries or Reynolds refreshes within a single state. [Frozen work limits](../PROTOCOL.md#sequencing-budgets-and-matching)
