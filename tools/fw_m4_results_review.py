"""Decision gates and descriptive breakdowns for M4 case audits."""
from collections import Counter

from tools.fw_m4_benchmark_comparison import HELD_OUT, METRICS, delta, finite_number


def state_rank(summary, case_id):
    severity = {"fail": 0, "marginal": 1, "pass": 2}

    def ordering(row):
        metric = row["limiting"]
        margin = metric["normalized_worst_margin"]
        return (severity.get(metric["assessment"], 3),
                margin if margin is not None else float("-inf"), row["case_id"])

    supported = sorted((row for row in summary["cases"].values()
                        if row["supported"] and not row["conditional"]), key=ordering)
    return next((index for index, row in enumerate(supported, 1) if row["case_id"] == case_id), None)


def stability_governors(paired, direct, candidate):
    from planeopt.fw_successor_stability import summarize_cruise_stability

    def summary(result):
        mission = result["mission_result"]
        return mission["report"].get("cruise_stability") or summarize_cruise_stability(mission["records"].values())

    d_stability, c_stability = summary(direct), summary(candidate)
    output = {}
    for req, comparison in paired["cruise_stability"].items():
        governors = comparison["governing"]
        d_id = (governors["direct"] or {}).get("case_id")
        c_id = (governors["candidate"] or {}).get("case_id")
        rankings = {}
        for case_id in sorted({d_id, c_id} - {None}):
            rankings[case_id] = {
                side: dict(rank=state_rank(stability[req], case_id),
                           limiting=stability[req]["cases"].get(case_id, {}).get("limiting"))
                for side, stability in (("direct", d_stability), ("candidate", c_stability))
            }
        output[req] = dict(governors=governors, changed=d_id != c_id, rankings=rankings,
                           direct_counts=d_stability[req]["counts"], candidate_counts=c_stability[req]["counts"])
    return output


def profile_lost(direct, candidate):
    if not isinstance(direct, dict) or not direct.get("supported_strips"):
        return False
    if not isinstance(candidate, dict):
        return True
    if candidate.get("supported_strips", 0) < direct["supported_strips"]:
        return True
    if candidate.get("area_fraction", 0) + 1e-12 < direct.get("area_fraction", 0):
        return True
    return bool(set(candidate.get("missing_strip_ids", ())) - set(direct.get("missing_strip_ids", ())))


def variation_summary(direct, candidate):
    grouped = {}
    for key, trial in candidate.items():
        estimate = trial.get("reduction_estimate") or trial["state"].get("reduction_estimate")
        if trial["primary"] or trial["phase"] in ("grid", "roll") or not estimate:
            continue
        group = grouped.setdefault(trial["context"], dict(rows=0, estimate_status=Counter(), seed_roles=Counter(),
                                                         operating_points=Counter(), seeded_cases={}))
        group["rows"] += 1
        role = estimate.get("seed_role", "none")
        group["estimate_status"][estimate.get("status", "unknown")] += 1
        group["seed_roles"][role] += 1
        counts = [row["counts"].get("operating_points", 0) for row in (direct[key], trial)]
        group["operating_points"].update(dict(direct=counts[0], candidate=counts[1], delta=counts[1] - counts[0]))
        if role == "direct initial angles":
            group["seeded_cases"][key] = dict(direct_points=counts[0], candidate_points=counts[1],
                                              direct_state=direct[key]["state"]["status"],
                                              candidate_state=trial["state"]["status"])
    return grouped


def powered_summary(direct, candidate):
    output = {}
    for key, row in candidate.items():
        power = row["state"].get("powered_prediction")
        if power is None:
            continue
        mode = output.setdefault(row["mode"], dict(outcomes=Counter(), calls=Counter(), cases={}))
        mode["outcomes"][power["outcome"]] += 1
        points = row["counts"].get("operating_points", 0)
        mode["calls"].update(dict(direct_operating_points=direct[key]["counts"].get("operating_points", 0),
                                  candidate_operating_points=points, local_iterations=power["local_iterations"],
                                  power_lookups=power["power_lookups"]))
        mode["cases"][key] = dict(outcome=power["outcome"], status=row["state"]["status"],
                                  gap=row["state"].get("gap"), new_direct_points=points,
                                  initialization=power["initialization"],
                                  checks=[item["purpose"] for item in power["predictions"]])
    return output


def requirement_rankings(requirement, report, records):
    if requirement == "W4":
        margins = report.get("local_travel_deg", {})
        # Once the day guard is resolved, the governing set is the nominal roster.
        if report.get("common_roll_deg") is not None:
            margins = {key: value for key, value in margins.items() if records[key]["w4_nominal"]}
    else:
        margins = {key: records[key]["checks"].get(requirement, {}).get("worst_margin")
                   for key in report.get("cases", {}) if key in records}
    return {key: dict(rank=rank, worst_margin=value) for rank, (value, key) in enumerate(
        sorted((value, key) for key, value in margins.items() if finite_number(value)), 1)}


def requirement_review(paired, missions):
    output = {}
    for req, (baseline, trial) in paired["requirements"].items():
        d_id, c_id = baseline.get("governing_case"), trial.get("governing_case")
        if baseline == trial:
            continue
        cases = {case_id: paired["cases"][case_id]["margins"] for case_id in (d_id, c_id)
                 if isinstance(case_id, str) and case_id in paired["cases"]}
        ranks = [requirement_rankings(req, mission["report"]["requirements"].get(req, {}), mission["records"])
                 for mission in missions]
        rankings = {case_id: dict(direct=ranks[0].get(case_id), candidate=ranks[1].get(case_id))
                    for case_id in cases}
        output[req] = dict(direct=baseline, candidate=trial, governing_changed=d_id != c_id,
                           margins=cases, rankings=rankings)
    return output


def changed_fields(left, right, fields):
    return {field: [left.get(field), right.get(field)] for field in fields if left.get(field) != right.get(field)}


def generic_check_failures(previous, check):
    before, after = previous.get("assessment"), check.get("assessment")
    if before == "fail" and after != "fail":
        yield "Missed direct requirement failure"
    if before == "pass" and after == "fail":
        yield "Direct pass became a candidate exclusion"
    if before in ("pass", "marginal") and after in (None, "unresolved", "inapplicable"):
        yield "Lost supported requirement assessment"
    if previous.get("evidence_resolved") is True and check.get("evidence_resolved") is not True:
        yield "Lost resolved requirement evidence"
    if not previous.get("conditional") and check.get("conditional") and before in ("fail", "pass", "marginal"):
        yield "Direct requirement assessment became conditional"
    if after == "pass" and previous != check and (
        before in (None, "unresolved", "inapplicable") or check.get("conditional") or
        check.get("evidence_resolved") is False
    ):
        yield "Reported pass without corresponding direct support"


def balanced_probe(state):
    command = state.get("required_roll_deg")
    if state.get("status") != "supported" or not finite_number(command):
        return None
    # AVL reports its actual command to five decimal places.
    probes = [(abs(row["aileron_deg"] - command), index, row)
              for index, row in enumerate(state.get("attempts", ()))
              if row.get("status") == "supported" and finite_number(row.get("aileron_deg"))
              and finite_number(row.get("alpha_deg")) and abs(row["aileron_deg"] - command) <= 1e-5]
    return min(probes, default=(0, 0, None))[2]


def roll_estimator(direct, candidate):
    cases, speeds = {}, {}
    for key, row in candidate.items():
        if row["phase"] != "roll":
            continue
        baseline = direct[key]["state"]
        state = row["state"]
        estimate = row.get("reduction_estimate") or state.get("reduction_estimate")
        if estimate is None:
            continue
        speed = row["condition"]["speed_m_s"]
        group = speeds.setdefault(speed, dict(schedule={}, direct_matrix={}, estimates={}, candidate_direct={}))
        selected = row["execution"] == "dispatched"
        group["schedule"][key] = selected
        probe = balanced_probe(baseline)
        metrics = {field: delta(field, observed, estimate.get(field)) for field, observed in (
            ("alpha_deg", probe["alpha_deg"] if probe else None),
            ("required_roll_deg", baseline.get("required_roll_deg")), ("pitch_deg", baseline.get("pitch_deg")),
        ) if observed is not None or estimate.get(field) is not None}
        exam = dict(selected=selected, speed_m_s=speed, estimate_status=estimate.get("status", "unknown"), metrics=metrics,
                    direct_alpha_probe=probe.get("state_id") if probe else None,
                    margins_deg=[baseline.get("travel_margin_deg"), estimate.get("travel_margin_deg"),
                                 state.get("travel_margin_deg")])
        cases[key] = exam
        for field, margin in zip(("direct_matrix", "estimates", "candidate_direct"), exam["margins_deg"], strict=True):
            if finite_number(margin):
                group[field][key] = margin
    groups = {}
    for speed, group in sorted(speeds.items()):
        governors = {}
        for field in ("direct_matrix", "estimates", "candidate_direct"):
            margin, key = min(((margin, key) for key, margin in group[field].items()), default=(None, None))
            governors[field] = dict(case_id=key, margin_deg=margin)
        direct_case = governors["direct_matrix"]["case_id"]
        groups[str(speed)] = dict(speed_m_s=speed, governors=governors, cases=len(group["schedule"]),
                                  selected=sum(group["schedule"].values()),
                                  governor_measured=bool(direct_case and direct_case in group["candidate_direct"]))
    metrics = {}
    for field in ("required_roll_deg", "alpha_deg", "pitch_deg"):
        checks = [(key, row["metrics"][field]) for key, row in cases.items() if field in row["metrics"]]
        values = [(row["max_abs_difference"], key) for key, row in checks if "max_abs_difference" in row]
        maximum, key = max(values, default=(None, None))
        metrics[field] = dict(max_abs_difference=maximum, case_id=key, allowance_deg=METRICS[field],
                              statuses=Counter(row["status"] for _, row in checks),
                              selected_statuses=Counter(row["status"] for key, row in checks if cases[key]["selected"]))
    margin_errors = [(abs(row["margins_deg"][0] - row["margins_deg"][1]), key)
                     for key, row in cases.items() if all(map(finite_number, row["margins_deg"][:2]))]
    max_margin_error, margin_case = max(margin_errors, default=(None, None))
    checked = [item for row in cases.values() for item in row["metrics"].values()]
    if any(item["status"] == "outside" for item in checked):
        status = "outside tolerance"
    elif cases and all(
        row["estimate_status"] == "estimated" and len(row["metrics"]) == len(metrics)
        and all(item["status"] == "within" for item in row["metrics"].values())
        for row in cases.values()
    ):
        status = "all reported estimates within tolerance"
    else:
        status = "incomplete estimator evidence" if cases else "unmeasured"
    return dict(cases=cases, by_speed=groups, metrics=metrics, status=status,
                travel_margin_error=dict(max_abs_difference=max_margin_error, case_id=margin_case))


def review(paired, direct, candidate):
    missions = [result["mission_result"] for result in (direct, candidate)]
    d_rows, c_rows = (mission["records"] for mission in missions)
    d_report, c_report = (mission["report"] for mission in missions)
    roll = paired["roll"]
    nominal = {key for key, row in c_rows.items()
               if row["phase"] == "roll" and row["execution"] == "estimate-only"}
    disqualifiers, review_items = [], []
    stability = stability_governors(paired, direct, candidate)
    for req, stats in paired["cruise_stability"].items():
        disqualifiers.extend(dict(requirement=req, **item) for item in stats["disqualifiers"])
        if stability[req]["changed"]:
            review_items.append(dict(requirement=req, reason="Cruise governing case changed"))
    if roll["direct"] and not roll["direct_governing_case_measured"]:
        disqualifiers.append(dict(case_id=roll["direct"][0][1], requirement="W5",
                                  reason="Direct signed-roll governor missed"))
    elif roll["governing_changed"]:
        review_items.append(dict(requirement="W5", reason="Direct signed-roll governor changed"))
    if paired["day_guards"][0] != paired["day_guards"][1]:
        review_items.append(dict(reason="Whole-day guard changed"))
    if paired["vsm"] and not paired["vsm"]["outcomes_agree"]:
        review_items.append(dict(reason="VSM observations changed"))
    if paired["flow5"]["outcomes_agree"] is False:
        review_items.append(dict(reason="Eligible flow5 diagnostic outcomes changed"))
    requirements = requirement_review(paired, missions)
    for req, change in requirements.items():
        disqualifiers.extend(dict(requirement=req, reason=reason)
                             for reason in generic_check_failures(change["direct"], change["candidate"]))
        if change["direct"].get("assessment") != change["candidate"].get("assessment"):
            review_items.append(dict(requirement=req, reason="Overall requirement assessment changed"))
        if change["governing_changed"]:
            review_items.append(dict(requirement=req, reason="Requirement governing case changed"))
            direct_case = change["direct"].get("governing_case")
            if direct_case and change["rankings"].get(direct_case, {}).get("candidate") is None:
                disqualifiers.append(dict(case_id=direct_case, requirement=req, reason="Direct governing margin lost"))
    grid_decision = changed_fields(*paired["grid"], ("status", "guard", "proposed_station_m", "conditional_station_m"))
    if grid_decision:
        disqualifiers.append(dict(requirement="CG grid", reason="CG grid status, guard, or recommendation changed"))
    d_launch, c_launch = (report.get("launch_speed_criterion", {}) for report in (d_report, c_report))
    launch = {}
    for context in sorted(d_launch.keys() | c_launch.keys()):
        previous, current = d_launch.get(context, {}), c_launch.get(context, {})
        if previous == current:
            continue
        decision = changed_fields(previous, current, ("assessment", "conditional", "evidence_resolved",
                                                     "conditional_assessment", "maximum_m_s"))
        launch[context] = dict(direct=previous, candidate=current, decision=decision)
        if decision:
            disqualifiers.append(dict(case_id=context, requirement="Launch speed",
                                      reason="Launch criterion decision or prerequisite changed"))
        else:
            review_items.append(dict(case_id=context, requirement="Launch speed",
                                     reason="Launch criterion evidence changed"))
    metric_summary = {}
    for key, row in paired["cases"].items():
        agreement = row["agreement"]
        if key in HELD_OUT and c_rows[key]["execution"] == "estimate-only":
            disqualifiers.append(dict(case_id=key, reason="Held-out row lacks a direct candidate check"))
        if not agreement["applicability"]:
            disqualifiers.append(dict(case_id=key, reason="Case applicability changed"))
        if key in nominal:
            continue
        codes = {name for name in ("decision", "coverage", "numerical") if not agreement[name]}
        if codes:
            review_items.append(dict(case_id=key, reasons=sorted(codes)))
        left, right = row["decisions"]
        if left["state"].get("status") == "supported" and right["state"].get("status") != "supported":
            disqualifiers.append(dict(case_id=key, reason="Lost supported direct state"))
        if profile_lost(row["coverage"][0][0], row["coverage"][1][0]):
            disqualifiers.append(dict(case_id=key, reason="Lost supported strip or area coverage"))
        for requirement in sorted(left["checks"].keys() | right["checks"].keys()):
            previous = left["checks"].get(requirement, {})
            check = right["checks"].get(requirement, {})
            disqualifiers.extend(dict(case_id=key, requirement=requirement, reason=reason)
                                 for reason in generic_check_failures(previous, check))
        for metric, values in row["metrics"].items():
            item = metric_summary.setdefault(metric, dict(status=Counter(), maximum=None))
            item["status"][values["status"]] += 1
            difference = values.get("max_abs_difference")
            if finite_number(difference) and (item["maximum"] is None or
                                              difference > item["maximum"]["difference"]):
                item["maximum"] = dict(case_id=key, difference=difference, allowance=values["allowance"])
            if values["status"] == "outside":
                disqualifiers.append(dict(case_id=key, metric=metric, reason="Numerical tolerance exceeded"))
    grid = {key: dict(execution=row["execution"],
                      estimate=row.get("reduction_estimate") or row["state"].get("reduction_estimate"),
                      comparison=paired["cases"][key]["margins"])
            for key, row in c_rows.items() if row["phase"] == "grid"}
    estimator = roll_estimator(d_rows, c_rows)
    for speed, group in estimator["by_speed"].items():
        case = group["governors"]["direct_matrix"]["case_id"]
        if case and not group["governor_measured"] and case not in {item.get("case_id") for item in disqualifiers
                                                                  if item.get("requirement") == "W5"}:
            disqualifiers.append(dict(case_id=case, requirement="W5",
                                      reason=f"Direct signed-roll governor missed at {speed} m/s"))
    if estimator["status"] == "incomplete estimator evidence":
        review_items.append(dict(requirement="W5", reason="Incomplete roll estimator evidence"))
    for key, trial in estimator["cases"].items():
        for field, metric in trial["metrics"].items():
            if metric["status"] == "outside":
                disqualifiers.append(dict(case_id=key, requirement="W5", metric=field,
                                          reason="Roll estimator numerical tolerance exceeded"))
    roll = dict(roll, nominal_estimate_only_cases=sorted(nominal), estimator=estimator,
                direct_operating_points=[sum(row["counts"].get("operating_points", 0)
                                             for row in records.values() if row["phase"] == "roll")
                                         for records in (d_rows, c_rows)])
    return dict(disqualifiers=disqualifiers, review_items=review_items,
                disagreement_counts={key: len(values) for key, values in paired["disagreements"].items()},
                nominal_roll_decision_rows=len(nominal.intersection(paired["disagreements"]["decision"])),
                numerical_outside_rows=sum(any(item["status"] == "outside" for item in row["metrics"].values())
                                           for row in paired["cases"].values()),
                numerical_availability_rows=sum(any(item["status"] in ("missing", "added")
                                                     for item in row["metrics"].values())
                                                for row in paired["cases"].values()),
                numerical_incompatible_rows=sum(any(item["status"] == "incompatible"
                                                     for item in row["metrics"].values())
                                                for row in paired["cases"].values()),
                compatible_case_metrics=metric_summary,
                held_out={key: paired["cases"][key]["agreement"] for key in sorted(HELD_OUT)},
                requirements=requirements, stability=stability, roll=roll, grid=grid,
                grid_decision_changes=grid_decision, launch_criterion_changes=launch,
                variations=variation_summary(d_rows, c_rows) if "variations" in candidate.get("switches", []) else {},
                powered=powered_summary(d_rows, c_rows))
