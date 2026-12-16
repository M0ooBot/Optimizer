"""Index the saved 8 m/s B19 VSM branches and qualify modeled events."""

from .fw_successor_vsm_events import qualify_events


def saved_sweep_events(samples):
    """Use the same branch and flank rules as the routine diagnostic."""
    return qualify_events(samples)


def _stations(case_id, sample_id, values, operating_supported):
    rows = []
    for i, y in enumerate(values["y"]):
        lo, hi = sorted((values["edge_lo"][i], values["edge_hi"][i]))
        lift = values["lift_n"][i]
        supported = operating_supported and not any(
            values[field][i] for field in ("final_re_below_table", "final_re_above_table",
                                           "final_alpha_below_table", "final_alpha_above_table",
                                           "final_low_confidence")
        )
        rows.append({
            "case_id": case_id, "sample_id": sample_id, "source_index": i,
            "strip_id": f"{case_id}.strip-{i}", "surface": "wing",
            "side": "starboard" if y > 0 else "port",
            "support": "available" if supported else "unsupported",
            "y_m": y, "y_left_m": lo, "y_right_m": hi, "lift_n": lift,
            "lift_density_n_m": lift / (hi - lo),
            "section_cl": values["cl_section"][i], "alpha_section_deg": values["alpha_section_deg"][i],
            "alpha_quarter_chord_deg": values["alpha_quarter_chord_deg"][i],
            "re": values["re"][i], "confidence": values["polar_confidence"][i],
            "lookup_utilization": values["model_utilization"][i],
            "lookup_peak_alpha_deg": values["model_peak_alpha_deg"][i],
            "angle_margin_deg": None,
        })
    return rows


def _sample_rows(branch, case_id, catalog, make_series):
    rows = []
    for i, sample in enumerate(branch["samples"]):
        sample_id = f"{case_id}.sample-{i}"
        converged = sample["solver_converged"]
        supported = converged and sample["final_polar_screen_passes"]
        alpha = sample["alpha_deg"]
        span_id = f"{sample_id}.span"
        fields = {key: value for key, value in sample.items() if key != "strips"}
        fields.update({
            "id": sample_id, "span_evidence_id": span_id, "speed_ms": branch["speed_ms"],
            "operating_supported": supported, "history": case_id,
            "support": "available" if supported else "unsupported" if converged else "failed",
            "continuation_parent": rows[-1]["id"] if i and sample["initialization"] == "previous_gamma" else None,
            "lift_to_weight": sample["lift_n"] / sample["weight_n"],
        })
        fields["strips"] = _stations(case_id, sample_id, sample["strips"], supported)
        rows.append(fields)
        catalog["series"].append(make_series(
            case_id, span_id, "wind_axis_lift", "N",
            sorted(fields["strips"], key=lambda row: row["y_m"]),
            x="y_m", y="lift_density_n_m", title=f"{alpha:g}° wing incidence – wind-axis loading (N/m)",
            sample_id=sample_id, alpha_deg=alpha, support_status=fields["support"],
        ))
    return rows


def index_sweep(study, catalog, make_series, make_gap):
    meta = study["metadata"]
    catalog["run"]["solver_versions"] = meta["dependencies"]
    catalog["run"]["timing"] = study["timing"]
    catalog["diagnostics"]["branches"] = []
    for branch in study["data"]:
        panels = branch["half_panels"]
        case_id = f"b19-vsm-8ms-{panels}"
        case = {
            "case_id": case_id, "solver": "VSM", "status": "available",
            "projected_semispan_m": meta["semispan_mm"] / 1000, "geometry": meta["geometry"],
            "speed_ms": branch["speed_ms"], "panels_per_half": panels,
            "mass_kg": meta["mass_kg"], "weight_n": meta["weight_n"],
            "branch": "ascending incidence", "power": "off", "controls_deg": {"elevon": 0.0},
            "alpha_basis": "commanded wing incidence", "w7_eligible": False,
        }
        catalog["cases"].append(case)
        rows = _sample_rows(branch, case_id, catalog, make_series)
        curve_id = f"{case_id}.lift"
        catalog["series"].append(make_series(
            case_id, curve_id, "wind_axis_lift", "N",
            [{k: v for k, v in row.items() if k != "strips"} for row in rows],
            x="alpha_deg", y="lift_n", title=f"8 m/s VSM saved lift – {panels} panels per half (N)",
        ))
        crossing = dict(branch["diagnostic_crossing"])
        brackets = [row for row in rows if row["alpha_deg"] in crossing["alpha_bracket_deg"]]
        crossing["sample_ids"] = [row["id"] for row in brackets]
        crossing["local_effective_angle_deg_at_endpoints"] = [
            row["strips"][row["limiting_panel"]]["alpha_section_deg"] for row in brackets
        ]
        crossing["lift_to_weight"] = crossing["lift_n"] / meta["weight_n"]
        crossing["classification"] = "lookup_window_diagnostic"
        crossing["diagnostic_lookup_window_deg"] = [-2.0, 24.0]
        crossing["wider_crossing"] = branch["wider_crossing"]
        diagnostics = saved_sweep_events(rows)
        catalog["diagnostics"]["branches"].append({
            "case_id": case_id, "panels_per_half": panels, "lookup_window_crossing": crossing,
            "events": diagnostics, "lookup_alpha_range_deg": meta["lookup_alpha_deg"],
            "confidence_floor": meta["confidence_floor"], "physical_stall": "unresolved",
        })
        for row in rows:
            if not row["operating_supported"]:
                catalog["gaps"].append(make_gap(
                    "The saved branch contains insufficient solver or polar support.",
                    "sweep_operating_point", case_id, state=row["support"],
                    sample_id=row["id"], alpha_deg=row["alpha_deg"],
                ))
        catalog["warnings"].append({
            "criterion": "W7", "case_id": case_id, "warning": "lookup_window_limit",
            "severity": "diagnostic", "lookup_window_crossing": crossing,
            "interpretation": (
                f"The {crossing['alpha_deg']:.2f}° wing-incidence crossing uses the historical "
                f"lookup window for the {panels}-panel-per-half branch. Physical stall remains unresolved."
            ),
            "inspect": [curve_id, *(row["span_evidence_id"] for row in brackets)],
        })

