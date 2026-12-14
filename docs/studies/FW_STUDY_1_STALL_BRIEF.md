# Study 1 | Can we trust the low-speed calculations?

Experimental benchmark brief · 14 December 2026 · Ready for a separate run

This is the first validation study for the [flying-wing solver architecture](../FW_SOLVER_ARCHITECTURE.md). Keep integration work in [Study 2](FW_STUDY_2_INTEGRATION.md).

## Decision to make

Determine which quantities the optimizer can predict reliably as a flying wing slows down. Give separate recommendations for attached lift, first local section limit, global maximum lift, stall progression, trim and remaining pitch and roll authority. VSM is a candidate for each relevant task. A useful result may be that it works for only some of them.

The proposed design goal is controllable flight at or below 8 m/s at warm-day takeoff mass. Localized inboard stall above that speed may be acceptable if the aircraft can still support its weight, remain trimmed and retain adequate control. Preserve the current W7 and launch calculations as references. This study does not change pass criteria or establish a safe flight speed.

## Starting point

Use an isolated experimental checkout based on `codex/aero29` at `7ee65fea58c91c74c5b9592afe211769bf32a6ea`. The original study is in `docs/studies/fw3-issue-28/` in that revision. Start with `RESULTS.md`, `EVIDENCE.md`, `baseline/W7.md` and `adapters/README.md`. Run `python -m tools.aero29.verify_evidence` there before comparisons. Preserve the original archive, published results and production code. Save new probes and results separately.

The B19 reference is `baseline/b19-frozen.tar.gz`. The previous VSM scan is `adapters/vsm-w7.json.gz`, generated with `tools/aero29/adapters/run_w7.py`. The archived scan omitted the final local angle bounds. Its first local limit at 8 m/s occurred near 6.2–6.3° incidence with only 2.55–2.58 N lift against 9.014 N weight. Treat this as a discrepancy to explain. It is insufficient to infer the aircraft stall speed.

The original `tools/aero29/adapters/review_metrics.py` deliberately keeps `w7_eligible=False` even when the polar screen passes. Preserve that behavior. Compute any new experimental brackets separately. Record solver convergence, local input coverage, the original 0.50 section confidence screen and physical validation as distinct fields. Compare the diagnostic −2° to 24° peak window against the wider −22° to 32° lookup range. Check the lift normalization, station and local angle used in the numerator and denominator before interpreting a ratio above one.

## Experiments in order

1. **Reproduce and diagnose B19.** Replay the original bare neutral scan first. At each speed from the archived 7–11.5 m/s set and at 32 and 64 panels per half-wing, start fresh at 0°, carry the converged circulation forward in 1° steps and preserve the original threshold stopping rule. Compare the archived states before changing the path. Then refine 6–7° in a separate 8 m/s run. Save strip position, section and quarter-chord angles, Reynolds number, section lift, peak lift and its angle, force and confidence. Distinguish trial clipping from final angle and Reynolds violations. Identify whether the lowest-confidence strip and first limiting strip coincide. Check units, local velocity and chord conventions, symmetry and integrated forces.
2. **Isolate the section data.** Hold wing geometry and solver settings fixed. Compare NeuralFoil and XFOIL with matched contours, transition assumptions and operating ranges. Use measured section polars where geometry and conditions match. Keep missing or unsupported data visible. Test whether the predicted limiting region changes when the polar source changes.
3. **Test numerical stability.** Vary panel density, angle step, initialization and continuation direction independently. Compare upward, downward and fresh-start solutions at shared states. Separate convergence failures from inadequate polar coverage. Report sensitivity of total lift, local peaks, their locations and control response. Numerical branch differences alone cannot establish physical hysteresis.
4. **Compare with physical measurements.** Replay the measured FX 63-137 wing at Re 80k and 100k. Seek independent low-Re finite-wing cases with sweep, taper and control deflections representative of the project. Reserve independent cases for validation before tuning. Score lift curves and peaks against measured forces. Require spatial observations to validate separation location and progression, and measured control responses to validate effectiveness. State which observations are unavailable.
5. **Test B19 near trim.** Progress from bare neutral to finned neutral and then deflected geometry. Use the frozen mass, CG and atmosphere. Keep the uncut geometry and W9 open. Check the following prerequisites before interpreting control results.

### Control and equilibrium checks for experiment 5

- **Coverage.** Recheck the finned 12 m/s case. The earlier run reached local Re 21,644 against a 35,000 table floor and minimum confidence 0.012. Expanding a lookup table by itself does not validate those sections.
- **Control signs.** The pinned polar adapter uses one symmetric command and absolute span station. Its VSM summary records pitching moment only. Demonstrate independent signed left and right deflection and rolling moment about the declared CG before interpreting differential commands. Check force and moment closure, neutral symmetry and sign reversal under mirrored commands at identical initialization. Report unsupported controls as gaps.
- **Force balance.** At decreasing speeds, label fixed-speed power-off weight and pitch balance as diagnostic. For powered level flight require axial and vertical force balance, pitch equilibrium including the installed thrust moment, a credible drag estimate and available thrust. Record residuals and unsupported installation effects. Do not infer sustained flight from pitch and lift alone.
- **Authority.** Test finite positive and negative pitch and roll commands around trim, including combined travel limits. Report the connected interval supported from a valid higher speed, governing limits and uncertainty. A local slope alone cannot establish reserve. If a needed moment, control threshold or branch lacks support, leave minimum controllable speed unresolved.

If a probe fails, retain the failing case and continue independent work. Skip dependent conclusions when their inputs are unsupported. Use existing AVL and LL results for comparison. Escalation to new CFD, production integration and aircraft ranking are outside this study.

## How to judge the evidence

Use the frozen `companion/protocol.md` for the FX replay. Before evaluating new predictions, record holdouts, permitted tuning data, measurement uncertainty, minimum coverage by condition and scoring rules. Match ascending and descending branches separately. When either flank lacks a supported adjacent point, report the largest sampled lift and flag the peak as unbounded by the samples. An endpoint maximum cannot pass the peak or peak-angle test. Report moment slopes and sign errors. NeuralFoil and XFOIL share training lineage, so agreement alone cannot establish physical accuracy.

The following are **proposed study targets**, pending review of measurement uncertainty and coverage. They do not change aircraft requirements.

| Quantity | Initial comparison target |
|---|---|
| Attached lift coefficient | Mean absolute error ≤ 0.05 |
| Maximum lift coefficient | Absolute relative error ≤ 10% |
| Angle at maximum lift | Absolute error ≤ 2° |
| First separation location | Absolute error ≤ 10% of semispan where observed |
| Trimmed elevon deflection | Absolute error ≤ 2° where measured |

Report attempted and supported points, signed bias, average and worst errors, and failed cases by geometry and condition. Compare competing solvers at the same supported points. Keep measured first separation, a modeled section lift limit and peak aircraft lift distinct. A missing measured peak or unsupported comparison remains unresolved. Report the evidence needed to judge gentle progression and sufficient pitch and roll reserve without inventing pass thresholds.

## Open decision for Study 2 | Profile drag data for flow5

Retain matched section drag values and gaps from experiment 2. Similar attached lift alone cannot establish drag accuracy. Defer the [choice between XFOIL throughout and selective XFOIL](FW_STUDY_2_INTEGRATION.md#profile-drag-comparison) and the [CPU and GPU comparison](FW_STUDY_2_RUNTIME.md) to Study 2.

## Deliverables

- A report with a recommendation for each quantity. State where VSM is suitable for routine estimates, useful only for diagnostics, or unsupported. Explain how the original B19 discrepancy affects the recommendation.
- Plots of lift versus angle, spanwise utilization and confidence, and pitch and roll response versus speed. Mark unsupported ranges and separate measured data from predictions.
- Reproducible inputs, solver and dependency versions, build identifiers, commands, raw outputs and a regression case for each confirmed defect. Record cold and warm timings including preparation, worker count and memory. No five-minute termination rule applies.
- A short list of decisions for Study 2. After reviewing Study 1, select the models to test with the C++ flow5 integration, coupled trim, adaptive interpolation and progressive end-to-end timing. The routine solve goal remains 3–5 minutes. Persistent caching and candidate ranking changes are deferred.
