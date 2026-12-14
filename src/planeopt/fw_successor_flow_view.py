"""Compact read-only presentation of a saved flow5 diagnostic."""

SCHEMA = "fw-successor-flow5-v1"
SELECTION_RULES = {
    "cruise": ("Highest electrical power demand", "W"),
    "climb": ("Smallest signed climb-rate margin", "m/s"),
}
DIAGNOSTIC_NOTE = "Diagnostic only. AVL and NeuralFoil supply the reported drag, trim and verdicts."


def _fields(source, names):
    return {name: source[name] for name in names if name in source}


def _discrepancies(comparison, binding):
    point = comparison.get("point", {})
    results = _fields(comparison, (
        "incidence_delta_deg", "lift_error_n", "induced_drag_delta_n",
        "axial_residual_with_flow5_n", "axial_tolerance_crossed",
        "hypothetical_pitch_residual_nm", "pitch_difference_nm", "pitch_discrepancy",
    ))
    results.update(_fields(binding, ("avl_induced_drag_n", "axial_residual_n", "avl_pitch_nm",
                                     "avl_pitch_residual_nm")))
    for name, key, source in (
        ("avl_alpha_deg", "alpha_deg", binding),
        ("flow5_alpha_deg", "alpha_deg", point),
        ("flow5_induced_drag_n", "induced_drag_n", point),
        ("flow5_pressure_pitch_nm", "pressure_pitch_nm", point),
    ):
        if key in source:
            results[name] = source[key]
    if "axial_residual_n" in results and "axial_residual_with_flow5_n" in results:
        results["axial_residual_change_n"] = (
            results["axial_residual_with_flow5_n"] - results["axial_residual_n"]
        )
    results.update(_fields(comparison.get("loading", {}),
                           ("max_half_lift_difference_pp", "projected_y_m")))
    results.update(_fields(comparison.get("distribution", {}), ("drag_closure_n", "lift_closure_n")))
    return results


def flow5_overview(saved):
    """Summarize standalone or benchmark evidence using pointers into the saved document."""
    if not isinstance(saved, dict):
        return {}
    prefix, diagnostic = ("", saved) if saved.get("schema") == SCHEMA else ("/flow5", saved.get("flow5"))
    if not isinstance(diagnostic, dict) or diagnostic.get("schema") != SCHEMA:
        return {}
    overview = _fields(diagnostic, ("enabled", "method", "mesh", "mission_identity", "primary_sha256",
                                    "input_result_sha256", "worker_sha256", "native_archive_sha256"))
    overview.update(diagnostic_only=True, note=DIAGNOSTIC_NOTE, phases={})
    records = saved.get("mission_result", {}).get("records", {})
    for phase, (rule, units) in SELECTION_RULES.items():
        selection = diagnostic.get("selection", {}).get(phase)
        if selection is None:
            continue
        comparison = diagnostic.get("comparisons", {}).get(phase)
        selected = selection["selected"]
        status = selection["status"]
        if selected:
            status = ("disabled" if not diagnostic["enabled"] else
                      (comparison or {}).get("status", "unresolved"))
        eligible = {row["case_id"] for row in selection["eligible"]}
        gaps = [case for case in selection["considered_cases"] if case not in eligible]
        warnings = []
        if gaps and selected:
            warnings.append("Selection coverage is limited to supported cases.")
        if status == "disabled":
            warnings.append("flow5 comparison disabled for this run.")
        if status == "unresolved" and not selected:
            warnings.append("No supported point was selected.")
        elif status in ("unresolved", "failed"):
            fallback = "The saved comparison did not complete." if comparison else "No comparison outcome was saved."
            warnings.append((comparison or {}).get("reason", fallback))
        elif status == "pending":
            warnings.append("The saved comparison is still pending.")
        links = {"Selection evidence": f"{prefix}/selection/{phase}"}
        binding = (comparison or {}).get("binding", {})
        condition = binding.get("condition", {})
        if selected and selected["case_id"] in records:
            condition = condition or records[selected["case_id"]].get("condition", {})
            case = selected["case_id"].replace("~", "~0").replace("/", "~1")
            links["Primary mission case"] = f"/mission_result/records/{case}"
        row = dict(status=status, selection_status=selection["status"], rule=rule, units=units,
                   metric=selection["metric"], selected=selected, ties=selection["ties"],
                   coverage=selection["coverage"], eligible_count=len(eligible),
                   considered_count=len(selection["considered_cases"]), coverage_gaps=gaps,
                   condition=_fields(condition, ("day", "mass_case", "placement", "speed_m_s",
                                                 "cg_xyz_m", "climb_target_m_s")), warnings=warnings,
                   evidence_links=links)
        if comparison is not None:
            pointer = f"{prefix}/comparisons/{phase}"
            links["Comparison evidence"] = pointer
            for key, label in (("binding", "AVL and geometry binding"), ("distribution", "Span loads and wake"),
                               ("artifacts", "Native artifact hashes")):
                if key in comparison:
                    links[label] = f"{pointer}/{key}"
        if status == "compared":
            row["discrepancies"] = _discrepancies(comparison, binding)
            if comparison.get("axial_tolerance_crossed"):
                warnings.append("The axial residual crosses the tolerance after substituting flow5 induced drag.")
            if comparison.get("pitch_discrepancy"):
                warnings.append("The hypothetical flow5 pitch residual exceeds the pitch tolerance.")
        overview["phases"][phase] = row
    return overview


def read_flow5_evidence(saved, pointer):
    for key in pointer.split("/")[1:]:
        saved = saved[key.replace("~1", "/").replace("~0", "~")]
    return saved
