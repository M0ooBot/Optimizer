"""Review frozen B19 outcomes and preserve M5 pair disqualifiers."""

from tools.fw_m4_benchmark_comparison import finite_number
from tools.fw_m4_results_review import review as review_m4


UNRESOLVED = {
    "cold-high.launch.initial.level", "warm-expected.launch.initial.full",
    "warm-expected.launch.initial.level", "warm-high.launch.initial.level",
}
FLOW5 = {"cruise": "warm-expected.cruise.pack_aft.level",
         "climb": "warm-expected.launch.initial.steady"}
SIGNED_GOVERNORS = {
    (speed, sign): f"warm-expected.launch.{point}.off.roll.{direction}.{pitch}"
    for speed, point, pitch in ((8, "initial", "low"), (10, "established", "nominal"))
    for sign, direction in ((-1, "minus"), (1, "plus"))
}


def frozen_outcomes(result, vsm):
    mission = result["mission_result"]
    rows, report = mission["records"], mission["report"]
    failures = []
    for req in ("W6", "W12"):
        stability = report["cruise_stability"][req]
        failed = [key for key, row in stability["cases"].items() if row["assessment"] == "fail"]
        if len(failed) != 24 or (stability["governing"] or {}).get("case_id") != "warm-high.cruise.pack_aft.off":
            failures.append(f"{req} cruise failures or overall governor changed")
    grid = report["grid"]
    if grid["status"] != "inconclusive" or grid["counts"] != {"marginal": 9} or grid["proposed_station_m"] is not None:
        failures.append("Nine marginal direct grid outcomes and the inconclusive proposal must be preserved")
    unresolved = {key: row["state"].get("gap") for key, row in rows.items()
                  if row["execution"] == "dispatched" and row["state"]["status"] != "supported"}
    if set(unresolved) != UNRESOLVED or set(unresolved.values()) != {"Incomplete matched strip profile drag"}:
        failures.append("Dispatched primary profile gaps changed")
    flow = result["flow5"]["comparisons"]
    if {phase: row["case_id"] for phase, row in flow.items()} != FLOW5 or not all(
        row["pitch_discrepancy"] for row in flow.values()
    ):
        failures.append("Eligible flow5 case identity or pitch warning changed")
    samples = vsm["samples"]
    if len(samples) != 9 or sum(bool(row["operating_supported"]) for row in samples) != 4:
        failures.append("Four supported VSM states out of nine must be preserved")
    if vsm["events"]["wing"]["status"] != "unresolved":
        failures.append("VSM peak was promoted without supported flanks")
    for req in ("W5", "W7", "P1", "W9", "W10"):
        if report["requirements"][req]["assessment"] != "unresolved":
            failures.append(f"{req} must remain open")
    roll = {key: row for key, row in rows.items() if row["phase"] == "roll"}
    combined = "roll" in result["switches"]
    estimates = [key for key, row in roll.items()
                 if row.get("reduction_estimate") or row["state"].get("reduction_estimate")]
    estimate_only = [key for key, row in roll.items() if row["execution"] == "estimate-only"]
    if len(roll) != 48 or (combined and (len(estimates) != 48 or len(estimate_only) != 36)):
        failures.append("Roll estimate or direct-matrix coverage changed")
    signed = {}
    for (speed, sign), expected in SIGNED_GOVERNORS.items():
        ranked = sorted((row["state"]["travel_margin_deg"], key) for key, row in roll.items()
                        if row["condition"]["speed_m_s"] == speed and row["sign"] == sign
                        and row["execution"] == "dispatched"
                        and finite_number(row["state"].get("travel_margin_deg")))
        signed[expected] = dict(governing=ranked[0] if ranked else None,
                                observed=roll.get(expected, {}).get("execution") == "dispatched",
                                rank=next((i for i, (_, key) in enumerate(ranked, 1) if key == expected), None))
        if signed[expected]["rank"] != 1:
            failures.append(f"Direct signed roll governor changed or missed for {expected}")
    return dict(failures=failures, unresolved_dispatched=unresolved,
                signed_roll_governors=signed, estimate_only=estimate_only)


def review(paired, reports, vsm, *, scheduling):
    report = review_m4(paired, *reports)
    report["frozen_outcomes"] = [frozen_outcomes(result, sweep) for result, sweep in zip(reports, vsm, strict=True)]
    report["qualifies"] = (not report["disqualifiers"]
                           and not any(item["failures"] for item in report["frozen_outcomes"]))
    if scheduling:
        fields = ("applicability", "coverage", "decision")
        report["scheduler_disagreements"] = {field: paired["disagreements"][field] for field in fields}
        counters = ("direct_evaluations", "electrical_solves", "lifting_line_attempts",
                    "native_invocations", "operating_points", "process_starts", "retries",
                    "requested_cases", "scheduled_tasks", "trim_iterations")
        counts = [{key: result["counts"].get(key, 0) for key in counters} |
                  {"vsm": result["vsm"]["counts"], "flow5": result["flow5"]["counts"]}
                  for result in reports]
        report["native_work_changes"] = {key: [counts[0][key], counts[1][key]]
                                         for key in counts[0] if counts[0][key] != counts[1][key]}
        if any(report["scheduler_disagreements"].values()) or report["native_work_changes"]:
            report["qualifies"] = False
    return report


def diagnostic_changes(pair):
    from tools.fw_m4_benchmark_comparison import project

    changes = {}
    flow_fields = ("case_id", "status", "reason", "counts", "pitch_discrepancy", "axial_tolerance_crossed")
    left, right = (pair["flow5"][name]["comparisons"] for name in ("direct", "candidate"))
    for phase in sorted(left.keys() | right.keys()):
        snapshots = [project(side[phase], flow_fields) if phase in side else None for side in (left, right)]
        if snapshots[0] != snapshots[1]:
            changes[f"flow5.{phase}"] = snapshots
    vsm_fields = ("id", "operating_supported", "numerical_status", "failure_reason", "coverage")
    sweeps = [pair["vsm"][name] for name in ("direct", "candidate")]
    outcomes = [project(sweep, ("status", "condition", "counts", "events")) |
                {"samples": [project(sample, vsm_fields) for sample in sweep["samples"]]} for sweep in sweeps]
    if outcomes[0] != outcomes[1]:
        changes["vsm"] = outcomes
    return changes


def diagnostic_numerical_changes(paired):
    """Compare repeated measurements from the same method and physical case."""
    flow_fields = ("lift_error_n", "incidence_delta_deg", "induced_drag_delta_n",
                   "axial_residual_with_flow5_n", "hypothetical_pitch_residual_nm", "pitch_difference_nm")
    vsm_fields = ("alpha_deg", "lift_n", "drag_n", "pitch_nm", "cl", "cd", "cm")
    changes = {}
    for kind, fields in (("flow5", flow_fields), ("vsm", vsm_fields)):
        observed = [
            paired[kind][side]["comparisons"] if kind == "flow5"
            else {sample["id"]: sample for sample in paired[kind][side]["samples"]}
            for side in ("direct", "candidate")
        ]
        for key in sorted(observed[0].keys() & observed[1].keys()):
            left, right = (sample[key] for sample in observed)
            delta = {field: [left.get(field), right.get(field)]
                     for field in fields if left.get(field) != right.get(field)}
            if delta:
                changes[f"{kind}.{key}"] = delta
    return changes


def review_followup(paired, reports, vsm):
    """Require the frozen reduction gates and parity of diagnostic outcomes."""
    checked = []
    missing = []
    for side, result in zip(("control", "candidate"), reports, strict=True):
        flow5 = result["flow5"]
        comparisons = flow5["comparisons"]
        missing.extend(dict(side=side, diagnostic=phase, case_id=row["case_id"],
                            reason="Required flow5 pitch warning field is missing")
                       for phase, row in comparisons.items() if "pitch_discrepancy" not in row)
        checked.append(result | {"flow5": flow5 | {
            "comparisons": {phase: {"pitch_discrepancy": False} | row
                            for phase, row in comparisons.items()}
        }})
    report = review(paired, checked, vsm, scheduling=True)
    changes = diagnostic_changes(paired)
    numerical = diagnostic_numerical_changes(paired)
    report["diagnostic_changes"] = changes
    report["diagnostic_numerical_changes"] = numerical
    report["disqualifiers"].extend(missing)
    report["disqualifiers"].extend(dict(diagnostic=key, reason="Scheduling changed diagnostic outcomes")
                                   for key in changes)
    report["disqualifiers"].extend(dict(diagnostic=key, reason="Scheduling changed diagnostic measurements")
                                   for key in numerical)
    report["qualifies"] &= not (changes or numerical or missing)
    return report
