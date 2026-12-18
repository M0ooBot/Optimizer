"""Public status, coverage and scoped investigation views for a routine run."""

from pathlib import Path

from .fw_successor_routine_bindings import ENGINE

INVESTIGATION_TYPES = (
    ("direct_roll", "Direct check of estimated signed roll", {"roll"}),
    ("direct_powered", "Direct powered recheck", {"level", "full", "steady"}),
)
READ_TOOLS = (
    "get_evaluation", "list_results", "get_design_geometry", "get_operating_point",
    "get_spanwise_data", "get_plot", "get_solver_diagnostics", "get_raw_solver_output",
    "get_mission_stability", "compare_distributions",
)


_CRITERIA = {
    "W2": "static_margin_window", "W3": "pitch_trim_throw", "W4": "control_mixing_travel",
    "W5": "helix_angle", "W6": "lateral_directional", "W7": "stall_speed",
    "W9": "envelope_fit", "W10": "hand_launch_screen", "W11": "cruise_endurance",
    "W12": "lateral_modes", "P1": "stall_speed_measure", "static": "hand_launch_screen",
    "climb": "hand_launch_screen",
}


def declared_requirement(mission, check):
    """Translate historical check keys through this revision's declared criteria."""
    return mission["requirement_ids"].get(_CRITERIA.get(check, check))


def derivative_gap(row):
    if missing := (row.get("profile_derivatives") or {}).get("missing"):
        return "Incomplete cruise profile derivatives: " + ", ".join(missing)
    return None


def _case_result(planned, observed, diagnostics, omissions, partial):
    case_id = planned["case_id"]
    if case_id == "geometry":
        return "direct", None
    if planned.get("gap"):
        return "excluded", planned["gap"]
    if case_id in omissions:
        return "missing", omissions[case_id]
    if case_id in diagnostics:
        item = diagnostics[case_id]
        if item.get("status") in ("supported", "complete", "compared"):
            return "direct", None
        return "unresolved", item.get("reason")
    if observed is None:
        return ("missing", "The request ended before this case was accounted for" if partial
                else "The planned case has no available result")
    state = observed["state"]
    if observed.get("execution") == "estimate-only":
        return "estimated", state.get("gap")
    if observed.get("execution") == "declared-gap":
        return "excluded", observed.get("dispatch_gap")
    if state.get("status") != "supported":
        return "unresolved", state.get("gap") or observed.get("dispatch_gap")
    if gap := derivative_gap(observed):
        return "unresolved", gap
    checks = observed.get("checks", {})
    if any(row.get("assessment") == "marginal" for row in checks.values()):
        return "marginal", None
    return "direct", None


def routine_cases(planned, runtime, *, partial):
    records = runtime["mission"]["records"]
    flow = runtime.get("flow5") or {}
    diagnostics = {}
    for phase, selection in (flow.get("selection") or {}).items():
        comparison = (flow.get("comparisons") or {}).get(phase, {})
        diagnostics[f"flow5.{phase}"] = {
            **selection, **comparison,
            "reason": comparison.get("reason") or selection.get("reason") or flow.get("reason"),
        }
    if runtime.get("vsm"):
        diagnostics["low-speed.vsm"] = runtime["vsm"]
    result = []
    for row in planned:
        case_id = row["case_id"]
        observed = records.get(case_id)
        omitted = {**(runtime.get("omissions") or {}), **(runtime.get("invalidated") or {})}
        support, reason = _case_result(row, observed, diagnostics, omitted, partial)
        source = (observed or {}).get("shared_from") or case_id
        producer = ((observed or {}).get("profile_derivatives") or {}).get("producer")
        sources = [source] if observed else []
        if producer and producer != source:
            sources.append(producer)
        result.append({
            **row, "support": support, "reason": reason, "source_ids": sources,
            **({"trim_source_id": source, "profile_derivative_source_id": producer} if producer else {}),
        })
    return result


def _direct_dependencies(case):
    return case.get("direct_recheck_depends_on", case["depends_on"])


def investigation_scope(plan, selected, previous):
    """Price a direct child and its unsettled prerequisites from the bound plan."""
    by_id = {row["case_id"]: row for row in plan["cases"]}
    scope = dict.fromkeys(selected)
    for key in scope:
        if key not in by_id:
            raise ValueError(f"Routine case {key!r} is outside the rebound mission")
        if gap := by_id[key].get("gap"):
            raise ValueError(f"Routine case {key!r} cannot run: {gap}")
    pending = list(scope)
    for key in pending:
        for dependency in _direct_dependencies(by_id[key]):
            if dependency in scope:
                continue
            if dependency not in by_id:
                raise ValueError(f"Routine case {key!r} has an unbound prerequisite {dependency!r}")
            prior = previous.get(dependency, {})
            if by_id[dependency].get("gap"):
                settled = (prior.get("execution") == "declared-gap"
                           and prior.get("dispatch_gap") == by_id[dependency]["gap"])
            else:
                settled = (prior.get("execution") not in ("declared-gap", "estimate-only")
                           and prior.get("state", {}).get("status") == "supported")
            if not settled:
                scope[dependency] = None
                pending.append(dependency)
    limits = plan["work_bounds"]
    attempts = dispatches = 0
    avl_limits = {}
    producers = set()
    # Like the ready queue, price a shared trim under cruise when that scope needs signs.
    for key in sorted(scope, key=lambda key: by_id[key].get("category") != "cruise"):
        row = by_id[key]
        if not row.get("gap"):
            if "direct_recheck_avl_limits" in row:
                source = row.get("alias_of") or key
                if source in producers:
                    continue
                producers.add(source)
            dispatches += 1
            if "direct_recheck_avl_limits" in row:
                for name, points in row["direct_recheck_avl_limits"].items():
                    avl_limits[name] = avl_limits.get(name, 0) + points
                    attempts += points
            else:
                attempts += row.get("direct_recheck_native_limit", row["max_native_invocations"] or
                                         (limits["trim_states_per_case"] if row.get("alias_of") else 0))
    return list(scope), {
        "logical_cases": len(scope), "task_dispatches": dispatches,
        "native_processes_started": attempts, "max_native_operating_points": attempts,
        "native_retries_started": 0, "trim_states_per_case": limits["trim_states_per_case"],
        **({"avl_limits": avl_limits} if avl_limits else {}),
    }


def investigations(plan, cases, observed):
    """Derive eligible direct follow-ups from settled parent evidence."""
    entries = []
    for identifier, title, modes in INVESTIGATION_TYPES:
        allowed = []
        for case in cases:
            key = case["case_id"]
            row = observed.get(key, {})
            if (not row or case.get("mode") not in modes or case["support"] in ("missing", "excluded")
                    or (identifier == "direct_roll" and row.get("execution") != "estimate-only")):
                continue
            scope, bounds = investigation_scope(plan, [key], observed)
            allowed.append({
                "id": key, "case_id": key, "condition": case["condition"],
                "prerequisites": _direct_dependencies(case), "missing_dependencies": scope[1:],
                "work_bounds": {field: bounds[field] for field in ("native_processes_started", "logical_cases",
                                                                   "avl_limits") if field in bounds},
            })
        if allowed:
            entries.append(dict(id=identifier, title=title, cases=allowed))
    return entries


def warnings_for(mission, report, cases):
    warnings = []
    for check, view in report.get("requirements", {}).items():
        requirement = declared_requirement(mission, check)
        if requirement is None:
            continue
        decision = view.get("assessment")
        if decision not in ("fail", "marginal", "unresolved"):
            continue
        source = view.get("governing_case") or view.get("governing_direct_setting")
        if isinstance(source, (list, tuple)):
            source = source[0]
        if not isinstance(source, str):
            source = None
        warnings.append({"id": f"{requirement}-{decision}", "requirement": requirement,
                         "severity": "high" if decision == "fail" else "warning",
                         "reason": view.get("reason"), "source_ids": [source] if source else []})
    installation = mission.get("installation") or {}
    if installation.get("W9") == "open":
        warnings.append({"id": "final_cad_clearance_pending", "requirement": declared_requirement(mission, "W9"),
                         "severity": "warning",
                         "reason": "Check the actual motor and propeller clearance against the final cut CAD",
                         "source_ids": ["geometry"]})
    for case in cases:
        if case["support"] in ("missing", "excluded") and case["category"] in ("vsm", "flow5"):
            warnings.append({"id": f"{case['case_id']}-coverage", "severity": "warning",
                             "reason": case["reason"], "source_ids": [case["case_id"]]})
    return warnings


def margins_for(records, mission):
    result = []
    for case_id, row in records.items():
        for check_id, check in row.get("checks", {}).items():
            requirement = declared_requirement(mission, check_id)
            if requirement is None or check.get("conditional"):
                continue
            value = check.get("worst_margin", check.get("margin"))
            if type(value) not in (int, float):
                continue
            result.append({"requirement": requirement, "check": _CRITERIA.get(check_id, check_id),
                           "value": value, "units": check.get("units"),
                           "source_ids": [case_id], "assessment": check.get("assessment"),
                           "support": "marginal" if check.get("assessment") == "marginal" else "direct"})
    return result


def _diagnostic_warnings(record):
    """Surface the saved model assessments and bound flow5 discrepancies."""
    from . import fw_results_adapters as adapters
    from .fw_successor_flow_view import flow5_overview
    from .fw_successor_stability_view import cruise_stability_overview

    mission = record.get("mission") or {}
    if mission.get("requirement_ids"):
        for criterion, assessment in cruise_stability_overview(record).items():
            decision, governing = assessment["assessment"], assessment.get("governing")
            requirement = declared_requirement(mission, criterion)
            if requirement and decision in ("fail", "marginal") and governing:
                yield dict(governing, id=f"{requirement}-{decision}", criterion=criterion,
                           requirement=requirement, severity="high", source_ids=[governing["case_id"]],
                           evidence_level=assessment["evidence_level"],
                           reason=("The cruise stability model fails the declared requirement." if decision == "fail"
                                   else "The cruise stability model is marginal against the declared requirement."))
    if record.get("flow5") and (result := record.get("result_path") or record.get("result")):
        overview = adapters.bound_flow5_overview(record, Path(result).parent, flow5_overview)
        for phase, saved in overview.get("phases", {}).items():
            if saved.get("binding_verified") is True and saved["status"] == "compared":
                for warning in adapters.flow5_warnings(phase, saved, []):
                    warning.pop("inspect")
                    yield dict(warning, id=f"{warning['warning']}.{phase}", reason=warning["interpretation"],
                               source_ids=[warning["case_id"]], diagnostic_case_id=f"flow5.{phase}")


def public_record(record):
    """Keep worker-local indexing behind the saved reader API."""
    result = {key: value for key, value in record.items()
              if key not in {"blob_index", "evidence_index", "solver_deployment"}}
    # Older routine results wrote null for optional success reasons.
    result["cases"] = [
        {key: value for key, value in row.items() if not (key == "reason_code" and value is None)}
        for row in record["cases"]
    ]
    if diagnostic := {row["id"]: row for row in _diagnostic_warnings(record)}:
        result["warnings"] = [*diagnostic.values(), *(row for row in record.get("warnings", ())
                                                      if row["id"] not in diagnostic)]
    return result


def comparison_view(other, configuration, preview):
    if other is None:
        return None
    if other.get("engine") != ENGINE or other.get("configuration") != configuration:
        return dict(run_id=other["run_id"], status="incompatible",
                    reason_code="comparison_method_mismatch")
    if other.get("revision") == preview["revision"]:
        return dict(run_id=other["run_id"], status="available", reason_code="same_revision")
    return dict(run_id=other["run_id"], status="review_required",
                reason_code="verify_common_conditions", evidence_read="get_operating_point")
