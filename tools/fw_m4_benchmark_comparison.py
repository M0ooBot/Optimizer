"""Solver-free, per-case comparison of two bound M4 results."""

from math import isfinite


HELD_OUT = {
    f"{context}.cruise.{placement}.{mode}"
    for context, placement in (("cold-low", "pack_forward"), ("warm-high", "pack_aft"),
                               ("cold-expected", "pack_aft"))
    for mode in ("off", "level")
} | {"warm-expected.grid.grid-4.off"}
DECLARATION = ("phase", "mode", "condition", "context", "dispatch_gap", "parent", "sign", "edge")
STATE_DECISION = ("status", "assessment", "aero_status", "gap", "authority_basis", "parent_supported")
CHECK_DECISION = ("assessment", "conditional", "evidence_resolved", "expected_status", "worst_status")
CHECK_MARGINS = ("margin", "expected_margin", "worst_margin", "best_margin", "model_band", "model_band_deg")
METRICS = {
    "lift_n": .1, "moment_body_nm": .02, "thrust_moment_body_nm": .02,
    "alpha_deg": .25, "elevator_deg": .25, "aileron_deg": .25, "gamma_deg": .25,
    "pitch_deg": .25, "required_roll_deg": .25, "climb_rate_m_s": .1,
    "climb_margin_m_s": .1, "Cn_beta_per_rad": .005, "Cl_beta_per_rad": .005,
    "dutch_roll_damping_ratio": .005, "electrical_power_w": None,
}


def project(value, keys):
    return {key: value[key] for key in keys if key in value}


def measure(row):
    state, checks = row["state"], row["checks"]
    metrics = project(state, METRICS)
    if "reduction_estimate" in state and row["execution"] == "estimate-only":
        metrics.update(project(state["reduction_estimate"], METRICS))
    climb = state.get("climb_rate_m_s")
    target = row["condition"].get("climb_target_m_s")
    if climb is not None and target is not None:
        metrics["climb_margin_m_s"] = climb-target
    metrics.update(project(checks.get("W6", {}).get("evidence", {}), METRICS))
    metrics.update(project(checks.get("W12", {}).get("evidence", {}).get("expected", {}), METRICS))
    return {key: value for key, value in metrics.items() if value is not None}


def finite_number(value):
    return type(value) in (float, int) and isfinite(value)


def delta(name, direct, candidate):
    if direct is None or candidate is None:
        return dict(direct=direct, candidate=candidate, status="missing" if candidate is None else "added")
    allowance = METRICS[name]
    if allowance is None and finite_number(direct):
        allowance = .05*abs(direct)
    if finite_number(direct) and finite_number(candidate):
        difference = abs(candidate-direct)
    elif (isinstance(direct, list) and isinstance(candidate, list) and direct
          and len(direct) == len(candidate) and all(map(finite_number, [*direct, *candidate]))):
        difference = max(abs(c-d) for d, c in zip(direct, candidate))
    else:
        return dict(direct=direct, candidate=candidate, status="incompatible")
    return dict(direct=direct, candidate=candidate, max_abs_difference=difference,
                allowance=allowance, status="within" if difference <= allowance else "outside")


def decisions(row):
    return dict(state=project(row["state"], STATE_DECISION), stall=row["stall_eligibility"],
                checks={key: project(check, CHECK_DECISION) | project(check.get("evidence", {}), CHECK_DECISION)
                        for key, check in row["checks"].items()})


def margins(row):
    return {key: project(check, CHECK_MARGINS) for key, check in row["checks"].items()}


def coverage(row):
    state = row["state"]
    return state.get("profile", {}).get("coverage"), state.get("loads", {}).get("drag_budget_gaps")


def attempt_link(row, index):
    evidence = index.get(row["id"], {})
    return dict(case_id=row["id"], execution=row["execution"], shared_from=row.get("shared_from"),
                observation_sha256=row["observation_hashes"]["full"], dense_blob=evidence.get("case"),
                state_id=row["state"].get("state_id"), native_state_ids=sorted(evidence.get("attempts", {})),
                counts=row["counts"])


def compare_case(direct, candidate, left, right):
    d_metrics, c_metrics = measure(direct), measure(candidate)
    numerical = {key: delta(key, d_metrics.get(key), c_metrics.get(key)) for key in sorted(d_metrics.keys() | c_metrics.keys())}
    d_decision, c_decision = decisions(direct), decisions(candidate)
    d_coverage, c_coverage = coverage(direct), coverage(candidate)
    d_state, c_state = direct["state"], candidate["state"]
    agreement = dict(applicability=project(direct, DECLARATION) == project(candidate, DECLARATION),
                     decision=d_decision == c_decision, coverage=d_coverage == c_coverage,
                     numerical=all(value["status"] == "within" for value in numerical.values()))
    return dict(direct=attempt_link(direct, left), candidate=attempt_link(candidate, right),
                held_out=direct["id"] in HELD_OUT, agreement=agreement, metrics=numerical,
                decisions=[d_decision, c_decision], coverage=[d_coverage, c_coverage],
                margins=[margins(direct), margins(candidate)],
                roll_margin_deg=[d_state.get("travel_margin_deg"), c_state.get("travel_margin_deg")],
                estimate=c_state.get("reduction_estimate", candidate.get("reduction_estimate")))


def roll_governors(direct, candidate):
    def ranking(report):
        return sorted((row["state"]["travel_margin_deg"], row["id"]) for row in report["records"].values()
                      if row["phase"] == "roll" and finite_number(row["state"].get("travel_margin_deg")))
    direct_ranks, candidate_ranks = ranking(direct), ranking(candidate)
    rank_by_id = {key: (rank, margin) for rank, (margin, key) in enumerate(direct_ranks, 1)}
    dc, cc = direct_ranks[:1], candidate_ranks[:1]
    candidate_by_id = {key: (rank, margin) for rank, (margin, key) in enumerate(candidate_ranks, 1)}
    changed = bool(dc and cc and dc[0][1] != cc[0][1])
    governing_review = {key: dict(direct=rank_by_id.get(key), candidate=candidate_by_id.get(key))
                        for _, key in dc+cc}
    return dict(direct=dc, candidate=cc, governing_changed=changed, governing_review=governing_review,
                candidate_governor_baseline_rank=rank_by_id.get(cc[0][1]) if cc else None,
                direct_governing_case_measured=bool(dc and any(key == dc[0][1] for _, key in candidate_ranks)),
                direct_settings=len(direct_ranks), candidate_direct_settings=len(candidate_ranks))


def vsm_audit(reports):
    if reports is None:
        return None
    summary = []
    for report in reports:
        fields = ("id", "alpha_deg", "operating_supported", "numerical_status", "failure_reason",
                  "coverage", "lift_n", "drag_n", "pitch_nm", "cl", "cd", "cm")
        summary.append(project(report, ("status", "solver", "condition", "counts", "events")) |
                       {"samples": [project(row, fields) for row in report["samples"]]})
    return dict(direct=summary[0], candidate=summary[1], outcomes_agree=summary[0] == summary[1])


def flow5_audit(direct, candidate):
    summaries = []
    for run in (direct, candidate):
        result = run.get("flow5", {})
        fields = ("case_id", "status", "reason", "counts", "lift_error_n", "incidence_delta_deg",
                  "induced_drag_delta_n", "axial_residual_with_flow5_n", "axial_tolerance_crossed",
                  "hypothetical_pitch_residual_nm", "pitch_difference_nm", "pitch_discrepancy")
        summaries.append(project(result, ("enabled", "selection", "counts", "worker_sha256")) |
                         {"comparisons": {key: project(item, fields) for key, item in result.get("comparisons", {}).items()}})
    applicable = all(summary.get("enabled") for summary in summaries)
    return dict(direct=summaries[0], candidate=summaries[1],
                outcomes_agree=summaries[0] == summaries[1] if applicable else None)


def audit(direct, candidate, *, native_vsm=None):
    from planeopt.fw_successor_stability import compare_cruise_stability, summarize_cruise_stability

    d, c = direct["mission_result"], candidate["mission_result"]
    identity_keys = ("mission", "solver", "quantities", "day_stall")
    if project(d["identity_data"], identity_keys) != project(c["identity_data"], identity_keys):
        raise ValueError("Comparison arms carry incompatible mission, solver or policy bindings")
    if d["omitted"] or c["omitted"] or d["records"].keys() != c["records"].keys() or len(d["records"]) != 147:
        raise ValueError("Comparison arms require both complete 147-row ledgers")
    cases = {key: compare_case(row, c["records"][key], direct["evidence"], candidate["evidence"])
             for key, row in d["records"].items()}
    if not HELD_OUT <= cases.keys():
        raise ValueError("Missing held-out cases")
    summary = {field: [key for key, row in cases.items() if not row["agreement"][field]]
               for field in ("applicability", "decision", "coverage", "numerical")}
    d_report, c_report = d["report"], c["report"]
    requirement_keys = ("assessment", "governing_case", "governing_direct_setting", "reason")
    requirements = {key: [project(d_report["requirements"].get(key, {}), requirement_keys),
                          project(c_report["requirements"].get(key, {}), requirement_keys)]
                    for key in sorted(d_report["requirements"].keys() | c_report["requirements"].keys())}
    stability = [item["report"].get("cruise_stability") or summarize_cruise_stability(item["records"].values())
                 for item in (d, c)]
    return dict(schema="fw-m4-paired-correctness-v2", direct_identity=d["identity"], candidate_identity=c["identity"],
                switches=candidate.get("switches", []), cases=cases, disagreements=summary,
                roll=roll_governors(d, c), requirements=requirements,
                day_guards=[d_report["day_guards"], c_report["day_guards"]],
                grid=[project(report["grid"], ("status", "proposed_station_m", "conditional_station_m", "guard"))
                      for report in (d_report, c_report)],
                cruise_stability=compare_cruise_stability(*stability),
                vsm=vsm_audit(native_vsm), flow5=flow5_audit(direct, candidate))
