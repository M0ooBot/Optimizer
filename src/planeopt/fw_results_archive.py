"""Read-only adapters for the frozen B19 evidence used in M6 diagnostics."""

import csv
import gzip
import io
import json

from .fw_archive_comparison import compare_distributions
from .fw_archive_sources import (
    ARCHIVE_DIR, B19_DESIGN, ISSUE_COMMIT, ISSUE_PATH, LOW_SPEED_COMMIT, LOW_SPEED_PATH,
    SOURCES, load_source,
)


LEGACY_ID = "development_screen-a2f7ff2f38ca418da9bb273e6b6df495"
MATCHED_ID = "b19-matched-replay"
LOW_SPEED_ID = "b19-low-speed-study"
LL_CASE = "b19-bare-ll16-alpha4"
AVL_CASE = "b19-bare-avl-alpha4"

_NATIVE_ARTIFACTS = {
    LL_CASE: ("b19-bare-ll16-alpha4-strips.csv", 2120004),
    AVL_CASE: ("b19-bare-avl-alpha4-strips.csv", 112562),
}
_MAX_RAW_READ = 64 * 1024

_RUNS = {
    LEGACY_ID: ("development_screen", "result.json", ISSUE_COMMIT, ISSUE_PATH),
    MATCHED_ID: ("matched_replay", "p03-scorecard.json", ISSUE_COMMIT, ISSUE_PATH),
    LOW_SPEED_ID: ("low_speed_study", "refined-raw.json.gz", LOW_SPEED_COMMIT, LOW_SPEED_PATH),
}


def _folder(design):
    if design.name != B19_DESIGN:
        return None
    root = design.resolve()
    folder = root / ARCHIVE_DIR
    if folder.is_dir() and folder.resolve().is_relative_to(root):
        return folder
    return None


def _record(run_id):
    kind, _, commit, source_path = _RUNS[run_id]
    return {
        "schema_version": 1, "run_id": run_id, "kind": kind, "design": B19_DESIGN,
        "design_folder": B19_DESIGN, "revision": "b19", "historical": True, "archive": True,
        "source_commit": commit, "source_path": source_path,
    }


def list_archive_runs(design):
    folder = _folder(design)
    if folder is None:
        return []
    return [_record(run_id) for run_id, (_, name, _, _) in _RUNS.items()
            if (folder / SOURCES[name][0]).is_file()]


def _raw_descriptor(case_id):
    name, size = _NATIVE_ARTIFACTS[case_id]
    return {
        "artifact_id": f"{case_id}.native_csv", "case_id": case_id, "name": name,
        "sha256": SOURCES[name][1], "size_bytes": size, "format": "csv",
        "content_type": "text/csv", "support": "available",
    }


def read_archive_raw(design, run_id, case_id, artifact_id, *, offset=0, length=_MAX_RAW_READ):
    """Return a bounded byte range from a retained case-scoped source artifact."""
    folder = _folder(design)
    if folder is None or run_id != MATCHED_ID or case_id not in _NATIVE_ARTIFACTS:
        raise ValueError("Unknown archived raw artifact for the selected run and case.")
    descriptor = _raw_descriptor(case_id)
    size = descriptor["size_bytes"]
    if artifact_id != descriptor["artifact_id"]:
        raise ValueError("Unknown archived raw artifact for the selected case.")
    if type(offset) is not int or not 0 <= offset <= size or type(length) is not int or not 1 <= length <= _MAX_RAW_READ:
        raise ValueError("Invalid archived raw artifact range.")
    data = load_source(folder, descriptor["name"])
    if len(data) != size:
        raise ValueError("Archived raw artifact size check failed.")
    return dict(descriptor, offset=offset, data=data[offset:offset + length],
                next_offset=offset + length if offset + length < size else None)


def _json(folder, name):
    data = load_source(folder, name)
    return json.loads(gzip.decompress(data) if name.endswith(".gz") else data)


def _csv(folder, name):
    return list(csv.DictReader(io.StringIO(load_source(folder, name).decode("utf8"))))


def _gap(reason, quantity, case_id=None, state="unavailable_in_legacy_record", **extra):
    return {"reason": reason, "quantity": quantity, "case_id": case_id, "state": state, **extra}


def _try_read(record, reader, folder, name):
    try:
        return reader(folder, name)
    except FileNotFoundError:
        message = "The archived source artifact is missing."
        state = "unavailable"
    except (OSError, EOFError, ValueError):
        message = "The archived source artifact failed its integrity or format check."
        state = "failed"
    record["gaps"].append(_gap(message, name, state=state))
    return None


def _span_side(y):
    return "starboard" if y > 0 else "port" if y < 0 else "centre"


_COLUMN_UNITS = {
    "y_m": "m", "y_left_m": "m", "y_right_m": "m", "lift_n": "N",
    "lift_density_n_m": "N/m", "alpha_deg": "deg", "alpha_section_deg": "deg",
    "alpha_quarter_chord_deg": "deg", "lookup_peak_alpha_deg": "deg",
    "speed_ms": "m/s", "re": "1", "cl": "1", "aircraft_cl": "1", "section_cl": "1",
    "cl_max": "1", "cl_basic": "1", "cl_additional": "1", "utilization": "1",
    "lookup_utilization": "1", "confidence": "1", "lift_to_weight": "1",
}


def _series(case_id, evidence_id, quantity, units, rows, *, x=None, y=None, title=None, **extra):
    column_units = {key: _COLUMN_UNITS[key] for key in rows[0] if key in _COLUMN_UNITS}
    series = dict(case_id=case_id, evidence_id=evidence_id, quantity=quantity, units=column_units,
                  quantity_units=units, support="available", rows=rows, historical=True, **extra)
    if x is not None:
        series["plot"] = dict(x=x, y=y, title=title)
        if "plot_style" in extra:
            series["plot"]["style"] = extra["plot_style"]
    return series


def _geometry(sections, manifest):
    meta = manifest["geometry"]
    stations = []
    for source_surface, rows in sections.items():
        for index, (guide_mm, row) in enumerate(rows):
            x, y, z = row["le_mm"]
            dx, dy, dz = (length * row["chord_mm"] for length in row["chord_axis"])
            for mirror in (1, -1):
                if mirror == -1 and x == 0:
                    continue
                surface = ("wing" if source_surface == "wing"
                           else ("fin_right" if mirror == 1 else "fin_left"))
                edge = {
                    "x_le_m": -z / 1000, "x_te_m": -(z + dz) / 1000,
                    "y_m": -mirror * x / 1000, "y_te_m": -mirror * (x + dx) / 1000,
                    "z_le_m": y / 1000, "z_te_m": (y + dy) / 1000,
                    "source_index": index, "source_surface": source_surface,
                    "surface": surface, "chord_m": row["chord_mm"] / 1000,
                    "guide_mm": guide_mm, "mirrored": mirror == -1,
                }
                stations.append(dict(edge, side=_span_side(edge["y_m"])))
    return {
        "revision": "b19", "geometry_hash": meta["sections_sha256"],
        "scope": meta["scope"], "coordinates": "x aft, y starboard, z up, metres",
        "bare_semispan_m": meta["bare_semispan_m"],
        "full_projected_semispan_m": meta["full_projected_semispan_m"],
        "reference_area_m2": meta["main_wing_reference_area_m2"],
        "centre_end_guide_mm": meta["centre_end_guide_mm"],
        "controls": meta["elevons_cad_mm"], "control_coordinate_system": "CAD mm",
        "stations": sorted(stations, key=lambda r: (r["surface"], r["y_m"])),
        "installation": {"geometry_state": "uncut", "W9": "open",
                         "support": "unavailable_in_legacy_record"},
    }


def _legacy(folder, catalog, manifest):
    result = _try_read(catalog, _json, folder, "result.json")
    if result is None:
        return
    catalog["run"].update({
        key: result[key] for key in ("run_id", "status", "coverage_complete", "created_at",
                                    "parent_id", "input_hashes", "timing")
    })
    catalog["run"]["provenance"] = {
        key: value for key, value in result["provenance"].items() if key != "avl_execution"
    }
    case_id = "warm/expected"
    evidence = next(
        evidence for category in result["categories"] if category["id"] == "stall"
        for evidence in category["evidence"]
        if evidence["criterion"] == "stall_speed" and evidence["case_id"] == case_id
    )
    detail = evidence["detail"]
    case = {k: v for k, v in evidence.items() if k != "detail"}
    case.update({
        "historical": True, "solver": "LL16", "derived_status": "extrapolated",
        "first_section_validated": detail["first_section_validated"],
        "reported_speed_ms": detail["v_stall_ms"],
        "status": "available", "speed_ms": detail["linear_load_sample_speed_ms"],
        "reference_geometry": detail["geometry"],
    })
    catalog["cases"].append(case)
    rows = []
    fields = {
        "y_m": "stations_y", "utilization": "ratios_at_stall",
        "cl": "stations_cl_at_stall", "cl_max": "stations_cl_max",
        "cl_basic": "stations_cl_basic", "cl_additional": "stations_cl_additional", "re": "stations_re",
    }
    for idx, values in enumerate(zip(*(detail[k] for k in fields.values()), strict=True)):
        row = dict(zip(fields, values, strict=True))
        rows.append(dict(row, source_index=idx, surface="wing", side=_span_side(row["y_m"]),
                         support="available", derived_status="extrapolated"))
    rows.sort(key=lambda row: row["y_m"])
    alpha = detail["linear_load_sample_alpha_deg"]
    speed = detail["linear_load_sample_speed_ms"]
    aircraft_cl = detail["linear_load_sample_cl"]
    required_cl = detail["cl_at_first_section_stall"]
    critical = next(row for row in rows if row["source_index"] == detail["critical_station"]["index"])
    outer = None
    outer_start = None
    if manifest:
        outer_start = .60 * manifest["geometry"]["bare_semispan_m"]
        outer = max((r for r in rows if abs(r["y_m"]) >= outer_start), key=lambda r: r["utilization"])
    catalog["series"].extend([
        _series(case_id, "stall.section_utilization", "section_utilization", "1", rows,
                x="y_m", y="utilization", title="Historical extrapolated section utilization",
                critical_station=critical, competing_outer_station=outer, outer_start_y_m=outer_start,
                derivation="Historical first-section estimate extrapolated beyond modeled CL samples."),
        _series(case_id, "stall.fit_inputs", "aircraft_cl", "1",
                [dict(alpha_deg=a, aircraft_cl=c, speed_ms=speed, support="available")
                 for a, c in zip(alpha, aircraft_cl, strict=True)],
                x="alpha_deg", y="aircraft_cl", title="Historical LL16 fit input samples",
                aircraft_cl_required=required_cl, reported_speed_ms=detail["v_stall_ms"]),
    ])
    catalog["warnings"].append({
        "criterion": "W7", "case_id": case_id, "warning": "outside_fit_range", "severity": "high",
        "historical_outcome": evidence["outcome"], "state": evidence["state"],
        "first_section_validated": detail["first_section_validated"],
        "sample_alpha_deg": alpha, "sample_speed_ms": speed, "aircraft_cl_samples": aircraft_cl,
        "aircraft_cl_required": required_cl, "reported_speed_ms": detail["v_stall_ms"],
        "inner_peak": critical, "outer_peak": outer, "outer_start_y_m": outer_start,
        "interpretation": "The historical W7 crossing extrapolates beyond the 0° and 4° model samples at 9.649435 m/s.",
        "inspect": ["stall.fit_inputs", "stall.section_utilization"],
    })
    for quantity in ("strip_boundaries", "wind_axis_lift", "paired_avl"):
        catalog["gaps"].append(_gap("This development screen saved station coefficients only.", quantity, case_id))
    catalog["summary"].update(
        historical_W7=evidence["outcome"], W7_derivation="extrapolated",
        coverage="warm/expected only", source_case_id=case_id,
    )
    catalog["diagnostics"]["stall"] = {
        "critical_station": detail["critical_station"],
        "method": detail["method"], "neuralfoil_model_size": detail["neuralfoil_model_size"],
        "historical_outcome": evidence["outcome"], "derived_status": "extrapolated",
    }


def _wind_axis_row(index, lo, hi, y, value, **extra):
    return dict(source_index=index, surface="wing", side=_span_side(y), y_m=y,
                y_left_m=lo, y_right_m=hi, lift_n=value, lift_density_n_m=value / (hi - lo),
                support="available", **extra)


def _matched_case(case_id, source, manifest):
    condition = manifest["issue_baseline"]
    geometry = manifest["geometry"]
    comparison = {
        "geometry_hash": geometry["sections_sha256"], "surface_inclusion": "bare wing; no blends or fins",
        "reference_frame": "wind axes", "normalization": "absolute lift in N",
        "reference_dimensions": {field: source[field] for field in ("s_ref_m2", "c_ref_m", "b_ref_m")},
        "axes_reference": source["xyz_ref_m"], "speed_ms": source["speed_m_s"],
        "atmosphere": condition["atmosphere"], "sideslip_deg": condition["sideslip_deg"],
        "power": "off", "controls_deg": condition["controls_deg"], "trim_basis": "fixed incidence",
        "initialization": "direct prescribed operating point", "alpha_deg": source["alpha_deg"],
        "lift_n": source["lift_N"], "projected_semispan_m": geometry["bare_semispan_m"],
        "symmetric_state": True,
    }
    return {
        "case_id": case_id, "status": source["status"], "historical": True,
        "solver": "LL16" if source["solver"] == "LL" else source["solver"],
        "method": "direct archived replay", "speed_ms": source["speed_m_s"],
        "alpha_deg": source["alpha_deg"], "controls_deg": condition["controls_deg"],
        "atmosphere": condition["atmosphere"], "aircraft_cl": source["CL"], "lift_n": source["lift_N"],
        "source_strip_total_n": source["strip_lift_N"], "source_closure_n": source["closure_N"],
        "pitch_nm": source["pitch_Nm"], "drag_n": source["drag_N"], "pitch_coefficient": source["Cm"],
        "comparison_conditions": comparison, "scorecard_case": source,
    }


def _matched(folder, catalog, manifest):
    if manifest is None:
        return
    sources = _try_read(catalog, _json, folder, "p03-scorecard.json")
    bins = _try_read(catalog, _csv, folder, "b19-4deg-binned.csv")
    if sources is None:
        return
    sources = {r["case"]: r for r in sources}
    cases, binned = [], []
    for case_id, column in ((LL_CASE, "Replay LL16"), (AVL_CASE, "Replay AVL")):
        case = _matched_case(case_id, sources[case_id], manifest)
        catalog["cases"].append(case)
        cases.append(case)
        if bins is not None:
            rows = []
            for index, row in enumerate(bins):
                lo, hi = (float(row[field]) / 1000 for field in ("left_mm", "right_mm"))
                rows.append(_wind_axis_row(index, lo, hi, (lo + hi) / 2, float(row[column])))
            series = _series(case_id, f"{case_id}.lift", "wind_axis_lift", "N", rows,
                             x="y_m", y="lift_density_n_m", title=f"{case['solver']} saved common-bin loading (N/m)",
                             source_file="b19-4deg-binned.csv", source_column=column,
                             role="saved_common_bins", plot_style="strip_step")
            catalog["series"].append(series)
            binned.append(series)
        name = sources[case_id]["strip_file"]
        native = _try_read(catalog, _csv, folder, name)
        if native is None:
            continue
        catalog["raw_artifacts"].append(_raw_descriptor(case_id))
        rows = []
        for index, row in enumerate(native):
            lo, hi = sorted(float(row[field]) for field in ("left_m", "right_m"))
            rows.append(_wind_axis_row(index, lo, hi, float(row["y_m"]), float(row["lift_N"]),
                                       native_columns={k: float(v) for k, v in row.items() if v}))
        rows.sort(key=lambda r: r["y_m"])
        catalog["series"].append(_series(
            case_id, f"{case_id}.native_lift", "wind_axis_lift", "N", rows,
            x="y_m", y="lift_density_n_m", title=f"{case['solver']} native strip loading (N/m)",
            source_file=name, role="native_strips", plot_style="strip_step",
        ))
    if len(binned) != 2:
        return
    matched = compare_distributions(cases[0], binned[0], cases[1], binned[1])
    if not matched["overlay_allowed"] or matched["center_share_delta_pp"] is None:
        return
    catalog["summary"].update(
        match_basis=matched["basis"], center_share_delta_pp=matched["center_share_delta_pp"],
        center_region_m=matched["center_region_m"],
    )
    catalog["comparisons"].append({
        "case_id": LL_CASE, "evidence_id": binned[0]["evidence_id"],
        "other_case_id": AVL_CASE, "other_evidence_id": binned[1]["evidence_id"],
        "other_run_id": MATCHED_ID, "basis": matched["basis"],
        "center_share_delta_pp": matched["center_share_delta_pp"],
    })
    catalog["warnings"].append({
        "warning": "archived_center_loading_disagreement", "severity": "high", "case_id": LL_CASE,
        "other_case_id": AVL_CASE, "basis": matched["basis"], "center_region_m": matched["center_region_m"],
        "ll16_center_share_pct": matched["a"]["center_share_pct"],
        "avl_center_share_pct": matched["b"]["center_share_pct"],
        "delta_pp": matched["center_share_delta_pp"], "alpha_deg": cases[0]["alpha_deg"],
        "speed_ms": cases[0]["speed_ms"], "controls_deg": cases[0]["controls_deg"],
        "interpretation": "The matched replay places substantially different shares of lift within ±150 mm. Physical validation remains open.",
        "inspect": [s["evidence_id"] for s in binned],
    })


def _low_speed(folder, catalog):
    study = _try_read(catalog, _json, folder, "refined-raw.json.gz")
    if study is None:
        return
    from .fw_archive_sweep import index_sweep

    index_sweep(study, catalog, _series, _gap)


def load_archive(design, run_id):
    """Index a retained B19 run without changing the design or calling a solver."""
    run_id = LEGACY_ID if run_id == "b19-legacy-development" else run_id
    if run_id not in _RUNS:
        return None
    folder = _folder(design)
    if folder is None or not (folder / SOURCES[_RUNS[run_id][1]][0]).is_file():
        return None
    catalog = {"run": _record(run_id), "cases": [], "series": [], "warnings": [],
               "gaps": [], "comparisons": [], "diagnostics": {}, "geometry": {}, "summary": {},
               "raw_artifacts": []}
    manifest = _try_read(catalog, _json, folder, "manifest.json")
    if manifest:
        catalog["run"].update(
            geometry_hash=manifest["geometry"]["sections_sha256"],
            optimizer_commit=manifest["optimizer_commit"], solver_versions=manifest["bindings"],
        )
        sections = _try_read(catalog, _json, folder, "sections.json")
        if sections:
            catalog["geometry"] = _geometry(sections, manifest)
    if run_id == LEGACY_ID:
        _legacy(folder, catalog, manifest)
    elif run_id == MATCHED_ID:
        _matched(folder, catalog, manifest)
    else:
        _low_speed(folder, catalog)
    return catalog

