"""Normalize saved FW result formats without importing any solver."""

from collections import Counter
from hashlib import sha256
from math import isclose, isfinite
import json
from pathlib import Path
import re
from zlib import error as ZlibError

from .fw_results_observation import observation_summary
from .fw_successor_store import EvidenceError

RUN_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
SHA256 = re.compile(r"[a-f0-9]{64}")
STALL_LABEL = "Historical lifting-line section-limit estimate"
FULL_STALL_CASE = "warm/expected"


def run_directory(design, run_id):
    if not isinstance(run_id, str) or not RUN_NAME.fullmatch(run_id) or run_id.endswith("."):
        raise EvidenceError("Invalid saved run ID")
    design = Path(design).resolve()
    route = design / "runs" / run_id
    if route.resolve() != route:
        raise EvidenceError("Saved run leaves its owning design")
    return route


def owned_path(path):
    if path.resolve() != path:
        raise EvidenceError("Saved evidence file leaves its owning run")
    return path


def fields(item, names):
    return {name: item[name] for name in names if name in item}


def mappings(value):
    return value if isinstance(value, dict) else {}


def mission_data(record):
    if record.get("schema") == "fw-direct-mission-m3-v1":
        return record
    return mappings(record.get("mission_result"))


def mission_evidence(record):
    return mappings(record.get("evidence_index", record.get("evidence")))


def strip_arrays(value):
    """Leave large rows to their explicitly addressable datasets."""
    if isinstance(value, dict):
        return {key: strip_arrays(item) for key, item in value.items()
                if not key.startswith("stations_") and key not in ("strips", "samples", "curves", "raw_outputs",
                                                                  "raw_artifacts", "argv", "command",
                                                                  "avl_command", "executable", "result", "result_path")}
    if isinstance(value, (list, tuple)):
        return [strip_arrays(item) for item in value]
    return value


def series(case_id, name, quantity, units, rows, *, plot=None, **metadata):
    return dict(evidence_id=f"{case_id}:{name}", case_id=case_id, quantity=quantity, units=units,
                rows=rows, plot=plot, support="available", precision="saved row precision", **metadata)


def _finite(value):
    return type(value) in (float, int) and isfinite(value)


def _stall(case_id, entry, catalog):
    detail = mappings(entry.get("detail"))
    suffixes = dict(y_m="y", cl="cl_at_stall", cl_max="cl_max", reynolds="re",
                    cl_basic="cl_basic", cl_additional="cl_additional")
    arrays = {key: detail["stations_" + suffix] for key, suffix in suffixes.items()
              if isinstance(detail.get("stations_" + suffix), list)}
    ids = []
    axis_caption = "The saved values are local section coefficients at the modeled crossing."
    ys = arrays.get("y_m")
    if ys:
        columns = {key: values for key, values in arrays.items() if len(values) == len(ys)}
        rows = []
        for index, y in enumerate(ys):
            row = {key: values[index] for key, values in columns.items()}
            cl, cl_max = row.get("cl"), row.get("cl_max")
            row.update(source_index=index, side="right" if y > 0 else "left" if y < 0 else "centre",
                       utilization=cl/cl_max if _finite(cl) and _finite(cl_max) and cl_max > 0 else None)
            rows.append(row)
        rows.sort(key=lambda row: (row["y_m"], row["source_index"]))
        dataset = series(case_id, "stall.section_utilization", "section utilization",
                         {"y_m": "m", "cl": "1", "cl_max": "1", "utilization": "1", "reynolds": "1",
                          "cl_basic": "1", "cl_additional": "1"},
                         rows, plot=dict(x="y_m", y="utilization", title=STALL_LABEL, caption=axis_caption),
                         historical=True, method=detail.get("method"), state=entry.get("state"))
        ids.append(dataset["evidence_id"])
        catalog["series"].append(dataset)
    alpha = detail.get("linear_load_sample_alpha_deg")
    cl = detail.get("linear_load_sample_cl")
    required = detail.get("cl_at_first_section_stall")
    speed = detail.get("linear_load_sample_speed_ms")
    if (isinstance(alpha, list) and isinstance(cl, list) and alpha and len(alpha) == len(cl)
            and all(_finite(value) for value in (*alpha, *cl))):
        fit = series(case_id, "stall.fit_inputs", "aircraft lift coefficient fit inputs",
                     {"alpha_deg": "deg", "cl": "1", "speed_ms": "m/s"},
                     [dict(alpha_deg=a, cl=c, speed_ms=speed, source_index=i) for i, (a, c) in enumerate(zip(alpha, cl))],
                     plot=dict(x="alpha_deg", y="cl", title="Historical lifting-line fit inputs", points_only=True),
                     historical=True, method=detail.get("method"), derivation="direct solver samples")
        ids.append(fit["evidence_id"])
        catalog["series"].append(fit)
        if _finite(required) and not min(cl) <= required <= max(cl):
            catalog["warnings"].append(dict(
                warning="outside_fit_range", severity="critical", criterion=entry.get("requirement_id") or "W7",
                case_id=case_id, sample_alpha_deg=alpha, aircraft_cl_samples=cl, aircraft_cl_required=required,
                aircraft_cl_support=[min(cl), max(cl)], sample_speed_ms=speed,
                reported_speed_ms=detail.get("v_stall_ms"), derivation="extrapolated",
                first_section_validated=detail.get("first_section_validated"), state=entry.get("state"),
                historical=True, inspect=ids.copy(),
                interpretation="The historical section-limit estimate extends beyond the directly sampled lift coefficients.",
            ))
    if ids:
        catalog["gaps"].append(dict(case_id=case_id, status="unavailable_legacy",
                                    quantity="strip boundaries and forces",
                                    reason="Saved section coefficients do not carry projected strip widths or forces."))
    return ids


def _assessment(entry, dataset_ids):
    assessment = fields(entry, ("criterion", "requirement_id", "category", "state", "coverage", "outcome",
                                "evidence_role", "units", "margin", "task_ids", "method", "source_run_id",
                                "superseded_by", "evidence_resolved"))
    assessment.update(row=strip_arrays(entry.get("row", {})),
                      detail=strip_arrays(entry.get("detail")), evidence_ids=dataset_ids,
                      condition=strip_arrays(entry.get("condition", {})))
    if entry.get("criterion") in ("stall_speed", "stall_location", "stall_speed_measure"):
        assessment["historical"] = True
    return assessment


def development(record, catalog):
    cases = {}
    geometry = catalog["geometry"]
    for category in record.get("categories", []):
        for entry in category.get("evidence", []):
            case_id = entry["case_id"]
            case = cases.setdefault(case_id, dict(case_id=case_id, condition=entry.get("condition", {}),
                                                   observations=[], support="available"))
            criterion = entry.get("criterion")
            if criterion == "installed_geometry_mass" and entry.get("detail"):
                geometry["installation_cases"] = entry["detail"]
            ids = []
            if criterion == "stall_speed":
                ids = _stall(case_id, entry, catalog)
            case["observations"].append(_assessment(entry, ids))
            if entry.get("state") in ("unavailable", "unstarted", "interrupted", "unrequested"):
                catalog["gaps"].append(dict(case_id=case_id, quantity=criterion,
                                            status=entry["state"], reason=entry.get("row", {}).get("reason"),
                                            task_ids=entry.get("task_ids", [])))
            if entry.get("outcome") == "fail" and entry.get("evidence_role") != "observation":
                row = entry.get("row", {})
                requirement = entry.get("requirement_id") or criterion
                catalog["warnings"].append(dict(warning="requirement_failure", severity="high", case_id=case_id,
                                                criterion=requirement, historical=criterion.startswith("stall_"),
                                                inspect=ids, **fields(row, ("reason", "value", "limit", "margin", "units"))))
    for case in cases.values():
        states = {row.get("state") for row in case["observations"]}
        if states <= {"unavailable", "unstarted", "interrupted", "unrequested"}:
            case["support"] = "unavailable"
        elif states & {"unavailable", "unstarted", "interrupted", "unrequested"}:
            case["support"] = "partial"
    catalog["cases"].extend(cases.values())
    catalog["summary"]["categories"] = [{key: value for key, value in item.items() if key != "evidence"}
                                         for item in record.get("categories", [])]
    catalog["summary"].update(fields(record, ("coverage_complete", "unsupported_criteria", "stall_day_outcomes")))
    catalog["diagnostics"]["attempts"] = strip_arrays(record.get("tasks", []))
    catalog["diagnostics"]["supersession"] = [
        fields(item, ("category", "criterion", "case_id", "source_run_id", "superseded_by"))
        for item in mappings(record.get("cumulative")).get("evidence", []) if item.get("superseded_by")
    ]


def _full_w7(identifier, requirement, catalog):
    checks = mappings(requirement.get("checks"))
    if "stall_speed" not in (requirement.get("criteria") or []) and not (
            "stall_speed" in checks or identifier == "W7"):
        return None, []
    criterion = mappings(checks.get("stall_speed")) or requirement
    saved = mappings(criterion.get("conditional_evidence")) or criterion
    candidates = [saved, *(saved.get("cases") or [])]
    fit = next((row for row in candidates
                if isinstance(row, dict) and isinstance(row.get("linear_load_sample_alpha_deg"), list)), None)
    if fit is None:
        return None, []
    case_id = FULL_STALL_CASE
    case = next((row for row in catalog["cases"] if row["case_id"] == case_id), None)
    if case is None:
        case = dict(case_id=case_id, support="available", condition=dict(historical=True))
        catalog["cases"].append(case)
    row = dict(fields(criterion, ("status", "reason", "margin", "expected_margin", "units", "limit")),
               value=fit.get("v_stall_ms"))
    entry = dict(criterion="stall_speed", requirement_id=identifier, detail=fit,
                 row=row, state=fit.get("state"), outcome=criterion.get("status"), condition=case["condition"])
    ids = _stall(case_id, entry, catalog)
    case.setdefault("observations", []).append(_assessment(entry, ids))
    return case_id, ids


def full(record, catalog):
    for day, flight in mappings(record.get("flight_evidence")).items():
        if not isinstance(flight, dict):
            continue
        for name, modes in mappings(flight.get("cases")).items():
            for mode, sample in mappings(modes).items():
                if not isinstance(sample, dict):
                    continue
                case_id = f"{day}/{name}/{mode}"
                support = "unavailable" if {"reason"} == sample.keys() else "available"
                catalog["cases"].append(dict(case_id=case_id, condition=dict(day=day, name=name, power_mode=mode,
                                                                             density_kg_m3=flight.get("density_kg_m3"),
                                                                             speed_basis=flight.get("speed_basis")),
                                              point=strip_arrays(sample), support=support))
                if support == "unavailable":
                    catalog["gaps"].append(dict(case_id=case_id, quantity="operating point", status=support,
                                                reason=sample["reason"]))
    plots = mappings(record.get("plots"))
    if outlines := plots.get("planform"):
        catalog["geometry"]["planform"] = outlines
    section_rows = plots.get("section_lift")
    if section_rows:
        case_id = FULL_STALL_CASE if record.get("departure") == "hand_launch" else "section-lift"
        catalog["cases"].append(dict(case_id=case_id, support="available",
                                     condition=dict(basis=plots.get("section_lift_basis"), historical=True)))
        ordered = sorted((dict(row, source_index=i) for i, row in enumerate(section_rows)),
                         key=lambda row: (row["y_m"], row["source_index"]))
        catalog["series"].append(series(
            case_id, "section_lift", "local section lift coefficient", {"y_m": "m", "cl": "1", "cl_max": "1"},
            ordered, plot=dict(x="y_m", y="cl", title="Historical section lift coefficient"),
            historical=True, method=plots.get("section_lift_basis")))
        catalog["gaps"].append(dict(case_id=case_id, status="unavailable_legacy",
                                    quantity="strip boundaries and forces", reason="Only section coefficients were retained."))
    for identifier, row in mappings(record.get("requirements")).items():
        if not isinstance(row, dict):
            continue
        catalog["summary"].setdefault("requirements", {})[identifier] = fields(
            row, ("status", "margin", "expected_margin", "units", "reason", "value", "limit", "case"))
        stall_case, ids = _full_w7(identifier, row, catalog) if record.get("departure") == "hand_launch" else (None, [])
        if row.get("status") in ("fail", "fails"):
            catalog["warnings"].append(dict(warning="requirement_failure", severity="high", criterion=identifier,
                                            case_id=stall_case, inspect=ids,
                                            **fields(row, ("reason", "value", "limit", "margin", "units"))))
    for name in ("mass_cases", "catalog_mass_differences"):
        if name in record:
            catalog["geometry"][name] = record[name]


def successor(record, catalog):
    for source in record["cases"]:
        if not source.get("loads") and source["case_id"] == "bare-neutral-low-speed":
            reference = mappings(mappings(record.get("references")).get("vsm"))
        else:
            reference = {}
        case = strip_arrays(source)
        case["condition"] = (mappings(source.get("loads")).get("condition") or reference.get("condition")
                             or mappings(record.get("geometry")).get("condition") or {})
        case["point"] = strip_arrays(source.get("loads") or {key: value for key, value in reference.items()
                                                               if key != "events"})
        case["support"] = "available" if source.get("loads") or source.get("curves") else "unavailable"
        catalog["cases"].append(case)
        if reference:
            _index_vsm_case(reference, catalog, case["case_id"], case=case)
        for curve in source.get("curves", []):
            name = curve["curve_id"]
            catalog["series"].append(dict(
                evidence_id=f"{source['case_id']}:{name}", case_id=source["case_id"], quantity=name,
                units={**curve["columns"], **_derived_columns(name)},
                row_count=curve["rows"], support=case["support"] if name.startswith("vsm-") else
                curve.get("support") or case["support"],
                axes=curve.get("axes"), method=curve.get("method"), precision=curve["precision"], _curve=curve))
        if not source.get("curves"):
            catalog["gaps"].append(dict(case_id=source["case_id"], quantity="case curves",
                                        status="unrequested" if record.get("evidence_capture") is False else "unavailable",
                                        reason=source.get("omission") or "No case curve was retained."))
    catalog["diagnostics"]["references"] = strip_arrays(
        {name: {key: value for key, value in reference.items() if key != "events"}
         for name, reference in record.get("references", {}).items()})
    catalog["raw_artifacts"] = record.get("raw_artifacts", [])
    comparison = mappings(record.get("comparison"))
    if not comparison:
        return
    before, after = (mappings(comparison.get(key)) for key in ("before", "after"))
    if (before.get("run_id") != record.get("parent_run_id") or after.get("run_id") != record.get("run_id")
            or after.get("case_id") not in {case["case_id"] for case in catalog["cases"]}):
        catalog["gaps"].append(dict(quantity="parent comparison", status="unavailable",
                                    reason="The saved comparison does not match its parent and child references."))
        return
    evidence_id, other_evidence_id = after.get("evidence_id"), before.get("evidence_id")
    current_ids = {row["evidence_id"] for row in catalog["series"] if row["case_id"] == after["case_id"]}
    description = comparison.get("basis")
    basis = description if description in ("fixed_angle", "matched_lift") else None
    # This is the direct-case repeat published by successor investigations. The read still
    # checks each saved condition and its outcome before allowing an overlay.
    if basis is None and before.get("case_id") == after["case_id"]:
        basis = "fixed_angle"
    available = bool(evidence_id in current_ids and other_evidence_id and basis)
    reason = None if available else before.get("omission") or after.get("omission") or (
        "The saved comparison needs both retained strip series and a declared matching basis.")
    catalog["comparisons"].append(dict(
        comparison, status="available" if available else "unavailable", reason=reason,
        basis=basis, description=description, case_id=after["case_id"],
        evidence_id=evidence_id if evidence_id in current_ids else None,
        other_run_id=before["run_id"], other_case_id=before.get("case_id"),
        other_evidence_id=other_evidence_id if available else None,
    ))


def _mission_case(case_id, source):
    state = mappings(source.get("state"))
    execution, status = source.get("execution"), state.get("status")
    has_aero = state.get("aero_status") == "supported"
    if execution == "declared-gap":
        support, state_class = "unavailable", execution
    elif execution == "estimate-only" or status == "estimate-only":
        support, state_class = "partial", "estimate-only"
    elif status == "supported":
        support, state_class = "available", "reused" if execution == "reused" else "supported"
    else:
        support = "partial" if has_aero else "unavailable"
        state_class = "unresolved" if execution == "dispatched" else status or "unresolved"
    observation_verified = sparse_observation_status(source)
    reason = source.get("dispatch_gap") or state.get("gap")
    if observation_verified is False:
        support, status, state_class = "unavailable", "unavailable", "evidence-mismatch"
        reason = "The saved case state does not match its observation checksum."
    if not reason and support != "available":
        reason = ("Reduced-model estimate only. Direct verification was not performed." if state_class == "estimate-only"
                  else "The saved operating point lacks support for its declared condition.")
    return dict(case_id=case_id, support=support, status=status, state=state_class, execution=execution,
                reason=reason, observation_verified=observation_verified,
                aero_status=state.get("aero_status") if observation_verified is not False else None,
                shared_from=source.get("shared_from"),
                phase=source.get("phase"), mode=source.get("mode"), point=strip_arrays(source),
                condition=source.get("condition", {}))


def mission(record, catalog):
    data = mission_data(record)
    assessments = mappings(data.get("report"))
    summary = fields(assessments, ("status", "coverage", "eligibility", "warnings", "grid", "evidence_level",
                                   "launch_speed_criterion", "day_guards", "model_limits"))
    summary["counts"] = record.get("counts", assessments.get("counts", {}))
    records = mappings(data.get("records"))
    for case_id, source in records.items():
        case = _mission_case(case_id, source)
        if not _is_routine(record):
            state = mappings(source.get("state"))
            native = mappings(mappings(state.get("loads")).get("condition"))
            if native.get("power_mode") == "off" and native.get("thrust_n") == 0 and (
                _finite(state.get("thrust_n")) and state["thrust_n"] > 0
            ):
                case["legacy_propulsion_metadata"] = {
                    "status": "native_label_disagrees_with_integrated_state",
                    "native_input": fields(native, ("power_mode", "thrust_n")),
                    "installed_state": fields(state, ("mode", "thrust_n", "thrust_body_n", "electrical_power_w")),
                }
        catalog["cases"].append(case)
    for case_id in dict.fromkeys(data.get("omitted", [])):
        if case_id not in records:
            catalog["cases"].append(dict(case_id=case_id, support="unavailable", status="omitted", state="omitted",
                                         reason="Operating point omitted in the saved mission.", condition={}))
    for name in ("state", "support", "execution"):
        summary[name + "_counts"] = dict(Counter(row[name] for row in catalog["cases"] if row.get(name)))
    summary["recorded_case_count"] = len(records)
    summary["complete_support"] = all(row["support"] == "available" for row in catalog["cases"])
    catalog["summary"]["mission"] = summary
    catalog["gaps"].extend(dict(case_id=row["case_id"], quantity="mission point", status=row["support"],
                                state=row.get("state"), execution=row.get("execution"), reason=row["reason"])
                           for row in catalog["cases"] if row["support"] != "available")

    diagnostics = fields(record, ("counts", "scheduler", "critical_path", "phase_intervals", "scope_intervals",
                                  "cleanup_s", "partition_s", "verification_s", "flow5_s"))
    waits = [job["started"] - job["submitted"] for job in record.get("jobs", [])
             if _finite(job.get("started")) and _finite(job.get("submitted")) and job["started"] >= job["submitted"]]
    if waits:
        diagnostics["worker_queue_wait_s"] = dict(jobs=len(waits), total=sum(waits), maximum=max(waits),
                                                   basis="Saved worker start minus job submission")
    catalog["diagnostics"]["mission"] = diagnostics

    vsm = mappings(record.get("vsm"))
    if vsm and not vsm.get("blob"):
        samples = vsm.get("samples")
        _index_vsm_case(vsm, catalog, "low-speed.vsm")
        if isinstance(samples, list) and samples:
            _index_inline_vsm(samples, catalog, "low-speed.vsm")


_NATIVE_DERIVED = dict(y_m="m", y_left_m="m", y_right_m="m", lift_n="N", lift_per_span_n_m="N/m",
                       source_index="index", side="name", span_region="name")
_PROFILE_COLS = dict(strip_id="index", y_m="m", leading_edge_xyz_m="m", surface=None, side=None, source_index="index",
                     local_alpha_deg="deg", reynolds="1", matched_cl="1", section_cd="1", profile_drag_n="N",
                     confidence="1", area_m2="m^2", chord_m="m", support=None)


def native_rows(rows):
    for row in rows:
        left, right = sorted((row["edge_start_xyz_m"][1], row["edge_end_xyz_m"][1]))
        y = (left + right) / 2
        lift = -row["force_wind_n"][2]
        row.update(y_m=y, y_left_m=left, y_right_m=right, lift_n=lift,
                   lift_per_span_n_m=lift / (right - left) if right > left else None,
                   source_index=row["strip_id"],
                   side="right" if y > 0 else "left" if y < 0 else "centre")
    return rows


def profile_rows(rows):
    results = []
    for row in rows:
        edge = row.get("leading_edge_xyz_m")
        results.append(dict(row, y_m=edge[1] if edge else None, source_index=row.get("strip_id"),
                            support="available" if _finite(row.get("profile_drag_n")) else "unsupported"))
    return results


def _snapshot_geometry(geometry, route, record, revision, gaps):
    if not isinstance(revision, str) or not RUN_NAME.fullmatch(revision) or revision.endswith("."):
        return
    frozen = route / "inputs" / "designs" / route.parent.parent.name / "geometry" / revision
    manifest_path = owned_path(frozen / "candidate.json")
    if not manifest_path.is_file():
        return
    bindings = mappings(record.get("bindings"))
    hashes = record.get("input_hashes") or bindings.get("input_hashes") or {}
    snapshots = record.get("snapshot_hashes") or {}

    def read(name, expected=None):
        path = owned_path(frozen / name)
        data = path.read_bytes()
        archived = snapshots.get(path.relative_to(route / "inputs").as_posix())
        expected = [digest for digest in (expected, hashes.get(name), archived) if digest is not None]
        if not expected or any(sha256(data).hexdigest() != digest for digest in expected):
            raise EvidenceError(f"Unbound or corrupt saved {name}")
        decoded = json.loads(data)
        if not isinstance(decoded, dict):
            raise EvidenceError(f"Invalid saved {name}")
        return decoded

    try:
        manifest = read("candidate.json")
        if manifest.get("revision") != revision:
            raise EvidenceError("Saved candidate revision does not match the run")
    except (EvidenceError, ValueError, OSError) as error:
        gaps.append(dict(quantity="candidate manifest", status="unavailable", reason=str(error)))
        return
    geometry["candidate"] = fields(manifest, ("source_revision", "revision", "export_mode", "wingbuilder_commit",
                                                "tail_type", "wing_key", "study", "mass_geometry", "centre_section", "tip_fin",
                                               "datum_offset_xyz_m", "sections_sha256", "definition_sha256"))
    geometry.setdefault("controls", manifest.get("elevons"))
    for name, key in (("sections", "sections"), ("definition", "design_definition"), ("controls", "controls")):
        digest = manifest.get(f"{name}_sha256")
        if digest is None:
            continue
        try:
            geometry[key] = read(name + ".json", digest)
        except (EvidenceError, ValueError, OSError) as error:
            gaps.append(dict(quantity=key, status="unavailable", reason=str(error)))
    sections = geometry.get("sections")
    if sections and manifest.get("tail_type") == "none":
        geometry.setdefault("stations", _section_stations(sections, manifest.get("datum_offset_xyz_m", [0, 0, 0])))


def _section_stations(sections, offset):
    def project(mm):
        x, y, z = mm
        return [-z/1000 + offset[0], -x/1000 + offset[1], y/1000 + offset[2]]

    stations = []
    for surface, rows in sections.items():
        for index, (guide, row) in enumerate(rows):
            le = project(row["le_mm"])
            te = project([origin + unit * row["chord_mm"] for origin, unit in zip(row["le_mm"], row["chord_axis"])])
            for mirror, side in ((1, "right"), (-1, "left")):
                if mirror < 0 and le[1] == 0 and te[1] == 0:
                    continue
                stations.append(dict(surface=surface, side=side, guide_mm=guide,
                                     x_le_m=le[0], y_m=mirror*le[1], z_le_m=le[2],
                                     x_te_m=te[0], y_te_m=mirror*te[1], z_te_m=te[2],
                                     chord_m=row["chord_mm"]/1000, hinge_fraction=row.get("hinge_fraction"),
                                     source_index=index))
    return sorted(stations, key=lambda row: (row["surface"], row["side"], row["y_m"]))


def geometry_view(catalog, route, record):
    geometry = dict(catalog.get("geometry", {}))
    run = catalog["run"]
    gaps = []
    _snapshot_geometry(geometry, route, record, run.get("revision"), gaps)
    if not geometry.get("edit_parameters"):
        gaps.append(dict(quantity="editable parameters", status="unavailable",
                         reason="No saved mapping with editable parameter IDs and bounds."))
    if not any(geometry.get(key) for key in ("sections", "stations", "planform", "surfaces")):
        gaps.append(dict(quantity="modeled planform and sections", status="unavailable",
                         reason="No saved geometry snapshot or outline."))
    geometry.setdefault("coordinates", "x aft, y right, z up, metres")
    geometry["spanwise_evidence"] = [fields(row, ("evidence_id", "case_id", "quantity"))
                                     for row in catalog.get("series", [])]
    installation = geometry.get("installation", {})
    if installation.get("W9") == "open":
        gaps.append(dict(quantity="W9", status="unavailable", reason="Final CAD installation check remains open.",
                         required_post_cut_disc_clearance_mm=15.0))
    return dict(run=run, geometry=geometry, gaps=gaps)


_MISSION_PART = re.compile(r"evidence-\d+\.zip")
_MAX_MISSION_BLOB = 32 * 1024 * 1024


class EvidenceUnavailable(EvidenceError):
    """A saved evidence reference could not be read because the artifact is absent."""


def _index_blob(index, key):
    if not isinstance(key, str) or not SHA256.fullmatch(key):
        raise EvidenceError("Invalid legacy evidence hash")
    if key not in index:
        raise EvidenceUnavailable("The saved evidence member has no partition mapping")
    name = index[key]
    if not isinstance(name, str) or not (_MISSION_PART.fullmatch(name) or name == f"objects/{key}"):
        raise EvidenceError("Invalid mission evidence location")
    return dict(sha256=key, part=name)


def mission_blob(route, descriptor):
    """Read just the selected member of the saved benchmark store."""
    import gzip
    from io import BytesIO
    from zipfile import BadZipFile, ZipFile

    key = descriptor["sha256"]
    if descriptor["part"] == f"objects/{key}":
        from .fw_successor_routine_store import read_object

        try:
            return read_object(route, key)
        except FileNotFoundError as error:
            raise EvidenceUnavailable("Saved routine evidence object is unavailable") from error
    try:
        part = owned_path(route / descriptor["part"])
        with ZipFile(part) as archive, archive.open(key) as entry:
            compressed = entry.read(_MAX_MISSION_BLOB + 1)
        if len(compressed) > _MAX_MISSION_BLOB:
            raise EvidenceError("Legacy evidence member exceeds the read limit")
        with gzip.GzipFile(fileobj=BytesIO(compressed)) as stream:
            raw = stream.read(_MAX_MISSION_BLOB + 1)
    except (FileNotFoundError, KeyError) as error:
        raise EvidenceUnavailable("Saved benchmark evidence member is unavailable") from error
    except (BadZipFile, EOFError, OSError, ZlibError) as error:
        raise EvidenceError("Saved benchmark evidence member is corrupt or unreadable") from error
    if len(raw) > _MAX_MISSION_BLOB or sha256(raw).hexdigest() != key:
        raise EvidenceError("Benchmark evidence integrity check failed")
    return raw


def saved_fingerprint(value):
    """Use the mission publisher's canonical observation digest."""
    return sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def sparse_observation_status(row):
    """Return True for a checked state, False for a mismatch and None for an older unbound index."""
    state = row.get("state")
    hashes = mappings(row.get("observation_hashes"))
    if not hashes or not isinstance(state, dict):
        return None
    full = hashes.get("full")
    summary = hashes.get("summary")
    if not isinstance(full, str) or not SHA256.fullmatch(full):
        return False
    digest = saved_fingerprint(state)
    if digest == full:
        return summary is None or saved_fingerprint(observation_summary(state)) == summary
    if summary is None:
        return None
    return digest == summary


def _reuse_condition(row):
    condition = mappings(row.get("condition"))
    return dict(mode=row.get("mode"), **fields(condition, ("speed_m_s", "mass_kg", "cg_xyz_m", "atmosphere")))


def _checked_mission_case(record, route, case_id, descriptor=None):
    """Resolve reuse to a verified dense source, then bind its complete sparse case."""
    rows = mappings(mission_data(record).get("records"))
    evidence = mission_evidence(record)
    source_id, key, full = _check_source_case(rows, evidence, case_id, routine=_is_routine(record))
    descriptor = descriptor or _index_blob(mappings(record.get("blob_index")), key)
    return _case_blob(route, descriptor, source_case_id=source_id, observation_sha256=full,
                      indexed_case=rows[source_id])


def _has_dense_case_claim(indexed):
    state = mappings(indexed.get("state"))
    return bool(mappings(state.get("loads")).get("support") or mappings(state.get("profile")).get("coverage"))


def _has_verified_inline_strips(indexed):
    state = mappings(indexed.get("state"))
    strips = mappings(state.get("loads")).get("strips")
    full = mappings(indexed.get("observation_hashes")).get("full")
    return (isinstance(strips, list) and bool(strips)
            and sparse_observation_status(indexed) is True and saved_fingerprint(state) == full)


def _verify_mission_case(record, route, indexed, case_id):
    evidence = mission_evidence(record)
    if (case_id not in evidence and indexed.get("execution") != "reused"
            and _has_verified_inline_strips(indexed)):
        return
    _checked_mission_case(record, route, case_id)


def mission_point(record, route, case):
    """Hide numeric claims when a requested case cannot be bound to retained evidence."""
    case_id = case["case_id"]
    indexed = mappings(mission_data(record).get("records")).get(case_id)
    if not isinstance(indexed, dict):
        return case, []
    evidence = mission_evidence(record)
    try:
        if case["observation_verified"] is False:
            raise EvidenceError("The saved case state does not match its observation checksum.")
        if case_id in evidence or indexed.get("execution") == "reused" or _has_dense_case_claim(indexed):
            _verify_mission_case(record, route, indexed, case_id)
    except EvidenceUnavailable as error:
        reason = str(error)
        retained = {"point": {}, "condition": {}} if case["observation_verified"] is not True else {}
        return (dict(case, **retained) | {"dense_binding": "incomplete", "dense_binding_reason": reason},
                [dict(case_id=case_id, quantity="dense operating point", status="unavailable", reason=reason)])
    except EvidenceError as error:
        reason = str(error)
        return (dict(case, support="unavailable", status="unavailable", state="evidence-mismatch",
                     observation_verified=False, dense_binding="mismatch", reason=reason, point={}, condition={}),
                [dict(case_id=case_id, quantity="saved case binding", status="unavailable", reason=reason)])
    return case, []


def _routine_unparsed_attempt(route, record, case_id, native):
    trace = mappings(record.get("scheduler_evidence"))
    if trace.get("file") != "scheduler.json" or not SHA256.fullmatch(trace.get("sha256") or ""):
        return False
    path = owned_path(route / "scheduler.json")
    if not path.is_file() or path.stat().st_size > _MAX_MISSION_BLOB:
        return False
    payload = path.read_bytes()
    if sha256(payload).hexdigest() != trace["sha256"]:
        return False
    events = mappings(mappings(json.loads(payload)).get("events")).get("native_and_observations", [])
    reaped = {row.get("attempt_id") for row in events if row.get("event") == "native_finished"}
    return any(row.get("attempt_id") in reaped and row.get("event") == "native_started"
               and row.get("case_id") == case_id and row.get("method") == "avl"
               and row.get("command_sha256") == native.get("commands.txt")
               and row.get("lattice_sha256") == native.get("airplane.avl") for row in events)


def _derivative_attempt(mission, owner, state_id):
    """Locate a separately charged CG baseline or signed case, never the shared trim."""
    evidence = mappings(owner.get("profile_derivatives"))
    if not evidence or evidence.get("producer") != owner.get("id"):
        return None
    samples = [evidence.get("baseline"), *mappings(evidence.get("signs")).values()]
    matches = [row for row in samples if mappings(row).get("native_calls") == 1
               and row.get("state_id") == state_id]
    if not matches:
        return None
    binding = mappings(evidence.get("binding"))
    digest = saved_fingerprint(evidence)
    checks = mappings(owner.get("checks"))
    identity = mission.get("identity")
    if (len(matches) != 1 or not isinstance(identity, str) or not SHA256.fullmatch(identity)
            or binding.get("mission_identity") != identity
            or binding.get("trim_sha256") != mappings(owner.get("observation_hashes")).get("full")
            or any(mappings(checks.get(key)).get("profile_derivatives_sha256") != digest
                   for key in ("W6", "W12"))):
        raise EvidenceError("Saved lateral observation does not match its cruise trim and checks")
    return matches[0]


def mission_raw(route, record, descriptor):
    """Check the requested artifact against its captured state and owning case."""
    case_id = descriptor["case_id"]
    attempt_id, _, artifact = descriptor["artifact_id"].partition(":")
    if not attempt_id.isascii() or not attempt_id.isdecimal() or len(attempt_id) > 10:
        raise EvidenceError("Invalid saved attempt ID")
    state_id = int(attempt_id)
    case = _checked_mission_case(record, route, case_id)
    mission = mission_data(record)
    owner = mission["records"][case_id]
    attempt_book = mappings(mappings(mission_evidence(record).get(case_id)).get("attempts"))
    declared_count = mappings(owner.get("counts")).get("operating_points")
    if declared_count is not None and len(attempt_book) != declared_count:
        raise EvidenceError("Saved attempts do not match the owning case")
    capture = mappings(attempt_book.get(attempt_id))
    native = mappings(capture.get("native"))
    raw_key = descriptor["sha256"]
    if native.get(artifact) != raw_key:
        raise EvidenceError("Saved raw artifact does not match its indexed attempt")

    final = case["state"]
    # A reused grid point can have the same worker-local number as a cruise sign.
    derivative = _derivative_attempt(mission, owner, state_id)
    expected = derivative
    if expected is None and case["id"] == case_id:
        expected = final if final.get("state_id") == state_id else next(
            (row for row in final.get("attempts", []) if row.get("state_id") == state_id), None)
    if expected is None:
        if (_is_routine(record) and not capture.get("state") and not capture.get("intermediate_states")
                and _routine_unparsed_attempt(route, record, case_id, native)):
            return mission_blob(route, descriptor)
        raise EvidenceError("Saved attempt is unbound to its owning case")
    keys = [capture["state"]] if capture.get("state") else []
    keys.extend(capture.get("intermediate_states") or [])
    index = mappings(record.get("blob_index"))
    missing = None
    found = False
    for key in keys:
        try:
            payload = mission_blob(route, _index_blob(index, key))
            found = True
            saved = json.loads(payload)
        except EvidenceUnavailable as error:
            missing = error
            continue
        except (UnicodeError, ValueError):
            found = True
            continue
        if not isinstance(saved, dict) or type(saved.get("state_id")) is not int or saved["state_id"] != state_id:
            continue
        hashes = mappings(mappings(saved.get("avl")).get("source_sha256"))
        if hashes.get(artifact) != raw_key or any(native.get(name) != digest for name, digest in hashes.items()):
            continue
        if derivative is not None:
            if hashes != derivative.get("source_sha256"):
                continue
        elif expected is final:
            final_hashes = mappings(mappings(final.get("avl")).get("source_sha256"))
            if final_hashes.get(artifact) != raw_key:
                continue
        else:
            compared = fields(expected, ("alpha_deg", "elevator_deg", "gamma_deg", "thrust_n",
                                         "normal_residual_n", "pitch_residual_nm", "axial_excess_n"))
            expected_condition = (expected.get("condition", final.get("condition"))
                                  if _is_routine(record) else final.get("condition"))
            if not compared or fields(saved, compared) != compared or saved.get("condition") != expected_condition:
                continue
        return mission_blob(route, descriptor)
    if missing and not found:
        raise missing
    raise EvidenceError("Saved raw artifact does not match the captured AVL state and owning case")


def _is_routine(record):
    from .fw_successor_routine_store import SCHEMA

    return record.get("schema") == SCHEMA


def _same_reuse_condition(row, source, routine):
    if not routine:
        return _reuse_condition(row) == _reuse_condition(source)
    from .fw_successor_roster import ready_off_signature

    try:
        return row["mode"] == source["mode"] == "off" and ready_off_signature(row) == ready_off_signature(source)
    except (KeyError, TypeError):
        return False


def _check_source_case(records, evidence, case_id, *, routine=False):
    row = mappings(records.get(case_id))
    observation = mappings(row.get("observation_hashes"))
    if row.get("id") != case_id:
        raise EvidenceError("Dense operating point does not match its saved case identity")
    source_id = case_id
    if row.get("execution") == "reused":
        source_id = row.get("shared_from")
        source = mappings(records.get(source_id))
        if (not source_id or source_id == case_id or mappings(evidence.get(case_id)).get("case")
                or not source or source.get("id") != source_id or source.get("execution") != "dispatched"
                or source.get("observation_hashes") != observation
                or not _same_reuse_condition(row, source, routine)
                or observation_summary(row.get("state")) != observation_summary(source.get("state"))):
            raise EvidenceError("Saved reuse does not match its declared direct source and observation hashes")
    source_blob = mappings(evidence.get(source_id)).get("case")
    if source_blob is None:
        raise EvidenceUnavailable("Dense operating point is absent from the saved case evidence index")
    full = observation.get("full")
    if not isinstance(full, str) or not SHA256.fullmatch(full):
        raise EvidenceError("Dense operating point lacks its saved full observation hash")
    return source_id, source_blob, full


def _case_blob(route, descriptor, *, source_case_id, observation_sha256, indexed_case):
    try:
        decoded = json.loads(mission_blob(route, descriptor))
        state = decoded.get("state") if isinstance(decoded, dict) else None
        if (not isinstance(state, dict) or decoded.get("id") != source_case_id
                or mappings(decoded.get("observation_hashes")).get("full") != observation_sha256
                or saved_fingerprint(state) != observation_sha256):
            raise EvidenceError("Dense operating point does not match its saved source case or observation hash")
        if observation_summary(decoded) != observation_summary(indexed_case):
            raise EvidenceError("Dense operating point does not match its indexed case, conditions or state")
        if sparse_observation_status(decoded) is not True:
            raise EvidenceError("Dense operating point does not match its saved summary observation hash")
    except (TypeError, ValueError) as error:
        if isinstance(error, EvidenceError):
            raise
        raise EvidenceError("Invalid dense operating point in saved evidence") from error
    return decoded


def mission_rows(dataset, route, record):
    descriptor = dataset["_mission_blob"]
    kind = dataset["quantity"]
    if kind.startswith("vsm-"):
        data = json.loads(mission_blob(route, descriptor))
        saved = mappings(record.get("vsm"))
        if (not isinstance(data, dict) or not isinstance(data.get("samples"), list)
                or data.get("counts") != saved.get("counts") or data.get("status") != saved.get("status")):
            raise EvidenceError("The saved low-speed arrays do not match the indexed sweep")
    else:
        data = _checked_mission_case(record, route, dataset["case_id"], descriptor)
    if kind == "vsm-lift-curve":
        return vsm_sample_rows(data["samples"])
    if kind == "vsm-strips":
        return vsm_strip_rows(_flatten_vsm_strips(data["samples"]), data["samples"])
    state = data.get("state") or {}
    section = "profile" if kind == "profile-strips" else "loads"
    rows = mappings(state.get(section)).get("strips")
    if not isinstance(rows, list):
        raise EvidenceError("Full benchmark operating point did not retain the requested strip rows")
    if kind == "native-strips":
        regions = _profile_span_regions(state, rows)
        return [dict(row, span_region=regions[row["strip_id"]]) if regions else row for row in native_rows(rows)]
    return profile_rows(rows)


def mission_inventory(record, catalog, route):
    from .fw_successor_store import _STRIP_UNITS

    index = mappings(record.get("blob_index"))
    evidence = mission_evidence(record)
    mission_spec = mappings(record.get("mission"))
    data = mission_data(record)
    records = mappings(data.get("records"))
    installation = mappings(mission_spec.get("installation"))
    parts = {}

    def indexed_blob(key):
        descriptor = _index_blob(index, key)
        name = descriptor["part"]
        if name not in parts:
            try:
                part = owned_path(route / name)
            except EvidenceError as error:
                parts[name] = error
            else:
                parts[name] = None if part.is_file() else EvidenceUnavailable(
                    "Indexed evidence partition is unavailable in this run")
        if parts[name] is not None:
            raise parts[name]
        return descriptor

    def gap(case_id, quantity, error):
        catalog["gaps"].append(dict(case_id=case_id, quantity=quantity, status="unavailable", reason=str(error)))

    if installation.get("motor") and installation.get("propeller_disc"):
        catalog["geometry"]["installation"] = installation
    elif installation:
        catalog["geometry"]["installation"] = {
            **installation,
            "motor": {"station_xyz_m": installation.get("motor_xyz_m"),
                      "thrust_point_xyz_m": installation.get("thrust_point_xyz_m"),
                      "thrust_axis_xyz": installation.get("thrust_axis")},
            "propeller_disc": {"station_xyz_m": installation.get("disc_center_xyz_m"),
                               "diameter_mm": installation["disc_diameter_m"] * 1000
                               if _finite(installation.get("disc_diameter_m")) else None},
            "cutout": installation.get("required_cutout"),
        }
    catalog["summary"]["requirements"] = catalog["summary"].get("requirements") or mappings(
        mappings(data.get("report")).get("requirements"))
    for case in catalog["cases"]:
        case_id = case["case_id"]
        point = case.get("point", {})
        attempt_record = mappings(evidence.get(case_id))
        state = mappings(point.get("state"))
        loads, profile = mappings(state.get("loads")), mappings(state.get("profile"))
        indexed = mappings(records.get(case_id))
        inline_only = (case_id not in evidence and indexed.get("execution") != "reused"
                       and _has_verified_inline_strips(indexed))
        if _has_dense_case_claim(indexed) and not inline_only:
            try:
                source_case_id, digest, observation = _check_source_case(
                    records, evidence, case_id, routine=_is_routine(record),
                )
                descriptor = indexed_blob(digest)
            except EvidenceError as error:
                gap(case_id, "dense operating point", error)
            else:
                prefix = dict(case_id=case_id, precision="saved model precision", case_support=case["support"],
                              source_case_id=source_case_id, observation_sha256=observation, _mission_blob=descriptor)
                if loads.get("support"):
                    catalog["series"].append(dict(
                        prefix, evidence_id=f"{case_id}:native-strips", quantity="native-strips", method="AVL",
                        units={**_STRIP_UNITS, **_NATIVE_DERIVED}, axes=loads.get("axes"), support="available"))
                if profile.get("coverage"):
                    catalog["series"].append(dict(
                        prefix, evidence_id=f"{case_id}:profile-strips", quantity="profile-strips",
                        method="NeuralFoil", units=_PROFILE_COLS,
                        support="available" if profile.get("status") == "complete" else "partial",
                        plot=dict(x="y_m", y="profile_drag_n", title="NeuralFoil matched strip profile drag"),
                    ))
        for attempt_id, attempt in mappings(attempt_record.get("attempts")).items():
            native = mappings(attempt.get("native"))
            for artifact_id in ("body.txt", "cpoml.dat", "stability.txt", "strips.txt", "totals.txt", "commands.txt"):
                if native.get(artifact_id):
                    try:
                        descriptor = indexed_blob(native[artifact_id])
                    except EvidenceError as error:
                        gap(case_id, f"solver artifact {attempt_id}:{artifact_id}", error)
                    else:
                        catalog["raw_artifacts"].append(dict(case_id=case_id, artifact_id=f"{attempt_id}:{artifact_id}",
                                                            content_type="text/plain",
                                                            verification=("deck_trace_only" if _is_routine(record)
                                                                          and not attempt.get("state") else "on_read"),
                                                            **descriptor))
            catalog["diagnostics"].setdefault("attempts", []).append(
                dict(case_id=case_id, task_id=str(attempt_id), state_sha256=attempt.get("state"),
                     native_output_count=len(native)))
    vsm = mappings(record.get("vsm"))
    if vsm.get("blob"):
        case_id = "low-speed.vsm"
        info = dict(vsm, condition=mappings(mission_spec.get("low_speed")))
        support = _index_vsm_case(info, catalog, case_id)
        try:
            descriptor = indexed_blob(vsm["blob"])
        except EvidenceError as error:
            gap(case_id, "low-speed arrays", error)
        else:
            for name, units in (("vsm-lift-curve", _VSM_COLS), ("vsm-strips", _VSM_STRIP_COLS)):
                catalog["series"].append(dict(
                    case_id=case_id, evidence_id=f"{case_id}:{name}", quantity=name, method="VSM",
                    units=units, support=support, _mission_blob=descriptor))



def bound_flow5_overview(record, route, read_overview):
    """Check phases against the mission index before exposing comparisons or their numeric claims."""
    overview = read_overview(record)
    if not overview:
        return {}
    mission = mission_data(record)
    identity = mission.get("identity")
    # Legacy standalone receipts remain inspectable with their original summary.
    # They cannot advertise bound series without the associated mission.
    if identity is None:
        return overview
    diagnostic = mappings(record.get("flow5"))
    identity_data = mappings(mission.get("identity_data"))
    records = mappings(mission.get("records"))
    identity_matches = diagnostic.get("mission_identity") == identity
    if identity_data:
        identity_matches = identity_matches and saved_fingerprint(identity_data) == identity
    for phase, saved in overview["phases"].items():
        selection = mappings(saved.get("selected"))
        compare = mappings(mappings(diagnostic.get("comparisons")).get(phase))
        binding = mappings(compare.get("binding"))
        case_id, state_id = selection.get("case_id"), selection.get("state_id")
        case = mappings(records.get(case_id))
        full = mappings(case.get("observation_hashes")).get("full")
        mismatch = not identity_matches
        checked_state = sparse_observation_status(case) if selection else None
        dense_binding = "verified"
        if selection:
            mismatch |= (case.get("id") != case_id or type(state_id) is not int
                         or mappings(case.get("state")).get("state_id") != state_id
                         or checked_state is False)
        if compare:
            mismatch |= compare.get("case_id") != case_id
        if binding or saved["status"] == "compared":
            mismatch |= (binding.get("case_id") != case_id or binding.get("state_id") != state_id
                         or not isinstance(full, str) or not SHA256.fullmatch(full)
                         or binding.get("state_sha256") != full)
            if not mismatch:
                try:
                    _verify_mission_case(record, route, case, case_id)
                except EvidenceUnavailable:
                    dense_binding = "incomplete"
                    mismatch = checked_state is not True
                except EvidenceError:
                    mismatch = True
        if mismatch:
            saved["status"] = "unavailable"
            saved["reported_selection"] = saved["selected"]
            saved["selected"] = None
            saved["binding_verified"] = False
            saved["warnings"] = ["The saved flow5 diagnostic does not match its mission, selected case or AVL state."]
            saved["evidence_links"] = fields(saved["evidence_links"], ("Selection evidence",))
            saved.pop("discrepancies", None)
        elif binding and saved["status"] == "compared":
            saved["binding_verified"] = dense_binding == "verified"
            saved["index_binding_verified"] = True
            saved["dense_binding"] = dense_binding
            if dense_binding == "incomplete":
                saved["warnings"].append("The saved scalar warning is indexed. Dense AVL evidence is unavailable.")
                saved["evidence_links"].pop("Span loads and wake", None)
    return overview


def flow5_warnings(phase, saved, evidence_ids):
    """Describe supported discrepancies using the selected mission case and its provenance."""
    details = saved.get("discrepancies", {})
    selected = saved.get("selected") or {}
    reference = dict(criterion="flow5", phase=phase, case_id=selected.get("case_id"),
                     state_id=selected.get("state_id"),
                     evidence_links=saved["evidence_links"], diagnostic_only=True, inspect=evidence_ids,
                     dense_binding=saved.get("dense_binding"))
    for key, value, label in (
        ("pitch_discrepancy", "hypothetical_pitch_residual_nm",
         "The hypothetical flow5 pitch residual exceeds the pitch tolerance."),
        ("axial_tolerance_crossed", "axial_residual_with_flow5_n",
         "The axial residual crosses the tolerance after substituting flow5 induced drag."),
    ):
        if details.get(key):
            yield dict(
                reference, warning=f"flow5_{key}", severity="high", interpretation=label,
                value=details.get(value), units="N m" if key == "pitch_discrepancy" else "N", **details,
            )


def flow5(record, catalog, overview):
    """Keep the diagnostic point and its retained distribution linked to the primary case."""
    diagnostic = record.get("flow5", record)
    for phase, saved in overview["phases"].items():
        selected = saved.get("selected") or {}
        case_id = selected.get("case_id")
        incomplete = saved.get("dense_binding") == "incomplete"
        if saved.get("binding_verified") is False and not incomplete:
            catalog["gaps"].append(dict(case_id=mappings(saved.get("reported_selection")).get("case_id"),
                                        quantity=f"flow5 {phase} binding", status="unavailable",
                                        reason=saved["warnings"][0]))
            continue
        if saved.get("binding_verified") is not True and not incomplete and saved["status"] == "compared":
            catalog["gaps"].append(dict(case_id=case_id, quantity=f"flow5 {phase} binding", status="unavailable",
                                        reason="The legacy diagnostic has no verifiable mission binding."))
            continue
        comparison = mappings(mappings(diagnostic.get("comparisons")).get(phase))
        distribution = mappings(comparison.get("distribution"))
        columns = distribution.get("columns")
        ids = [row["evidence_id"] for row in catalog["series"]
               if not incomplete and row["case_id"] == case_id and row["quantity"] == "native-strips"]
        if (not incomplete and case_id and any(row["case_id"] == case_id for row in catalog["cases"])
                and columns and distribution.get("projected_strips")):
            rows = [dict(zip(columns, row, strict=True)) for row in distribution["projected_strips"]]
            for i, row in enumerate(rows):
                left, right = row["left_m"], row["right_m"]
                row.update(y_m=(left + right) / 2, y_left_m=left, y_right_m=right, source_index=i,
                           lift_per_span_n_m=row["lift_n"] / (right - left) if right > left else None)
            result = series(
                case_id, f"flow5.{phase}.projected_strips", "flow5 projected strip loads",
                {"left_m": "m", "right_m": "m", "y_m": "m", "y_left_m": "m", "y_right_m": "m",
                 "lift_n": "N", "lift_per_span_n_m": "N/m", "induced_drag_n": "N", "source_index": "index"},
                rows, method="flow5", diagnostic_only=True, plot_style="strip_step",
                source_id=saved["evidence_links"].get("Span loads and wake"),
                plot=dict(x="y_m", y="lift_per_span_n_m", title=f"flow5 {phase} diagnostic span loading"),
            )
            ids.append(result["evidence_id"])
            catalog["series"].append(result)
        saved["evidence_ids"] = ids
        catalog["warnings"].extend(flow5_warnings(phase, saved, ids))
        if saved.get("coverage_gaps") or saved["status"] in ("unresolved", "failed", "pending", "disabled"):
            catalog["gaps"].append(dict(
                case_id=case_id, quantity=f"flow5 {phase} comparison", status=saved["status"],
                reason=" ".join(saved["warnings"]) or "Some considered operating points lack selection support.",
                missing_case_ids=saved["coverage_gaps"], evidence_links=saved["evidence_links"],
            ))
    catalog["summary"]["flow5"] = overview

def _derived_columns(name):
    return {"native-strips": _NATIVE_DERIVED, "profile-strips": _PROFILE_COLS, "vsm-lift-curve": _VSM_COLS,
            "vsm-strips": _VSM_STRIP_COLS}.get(name, {})


_VSM_COLS = dict(id="identifier", alpha_deg="deg", speed_ms="m/s", cl="1", cd="1", cm="1", lift_n="N", drag_n="N",
                 pitch_nm="N m", lift_to_weight="1", support=None, operating_supported=None, numerical_status=None,
                 history=None, continuation_parent=None, initialization=None, coverage=None, failure_reason=None)
_VSM_STRIP_COLS = dict(sample_id="identifier", alpha_deg="deg", y_m="m", y_left_m="m", y_right_m="m",
                       lift_n="N", lift_per_span_n_m="N/m", drag_n="N", alpha_section_deg="deg",
                       alpha_quarter_chord_deg="deg", re="1", confidence="1", cl_section="1", gamma_m2_s="m^2/s",
                       angle_margin_deg="deg", support=None, operating_supported=None, sample_operating_supported=None,
                       sample_numerical_status=None, strip_id="index", peak=None, surface=None, source_index="index")


def _index_vsm_case(saved, catalog, case_id, *, case=None):
    counts = mappings(saved.get("counts"))
    status = saved.get("status")
    requested, attempted, supported = (counts.get(name) for name in
                                       ("requested_states", "attempted_states", "supported_states"))
    if status in ("disabled", "unrequested"):
        support = "unrequested"
    elif status == "complete" and (attempted is None or supported == attempted):
        support = "available"
    elif supported:
        support = "partial"
    elif attempted and status == "failed":
        support = "failed"
    else:
        support = "unavailable"
    if case is None:
        case = dict(case_id=case_id, condition=saved.get("condition", {}), solver="VSM")
        catalog["cases"].append(case)
    case.update(support=support, status=status, state=status, solver="VSM")
    summary = dict(case_id=case_id, support=support, status=status, requested_states=requested,
                   attempted_states=attempted, supported_states=supported, physical_stall="unresolved")
    if support != "available":
        reason = saved.get("reason") or (
            f"{supported} of {attempted} attempted saved sweep angles have full operating support."
            if supported is not None and attempted is not None else "The saved sweep lacks full operating support.")
        case["reason"] = reason
        catalog["gaps"].append(dict(case_id=case_id, quantity="low-speed operating support", status=support,
                                    reason=reason, requested_states=requested, attempted_states=attempted,
                                    supported_states=supported))
    catalog["summary"]["low_speed"] = summary
    catalog["diagnostics"]["low_speed"] = strip_arrays({key: value for key, value in saved.items() if key != "events"})
    return support


def vsm_sample_rows(rows):
    result = []
    for row in rows:
        numerical = row.get("numerical_status")
        support = ("available" if row.get("operating_supported") is True and numerical in (None, "converged")
                   else "failed" if numerical not in (None, "converged") else "unsupported")
        result.append(dict(strip_arrays(row), support=support))
    return result


def vsm_strip_rows(rows, samples):
    parents = {row["id"]: row for row in samples if "id" in row}
    result = []
    for row in rows:
        parent = parents.get(row["sample_id"], {})
        numerical = parent.get("numerical_status")
        support = ("available" if row.get("operating_supported") is True and parent
                   and numerical in (None, "converged")
                   else "failed" if numerical not in (None, "converged") else "unsupported")
        edges = row.get("edge_xyz_m")
        geometry = {}
        if edges:
            left, right = sorted(point[1] for point in edges)
            lift = row.get("lift_n")
            geometry = dict(y_left_m=left, y_right_m=right, lift_per_span_n_m=lift / (right - left)
                            if right > left and _finite(lift) else None)
        result.append(dict(row, **geometry, surface=row.get("surface", "wing"), source_index=row.get("strip_id"),
                           support=support, alpha_deg=parent.get("alpha_deg"),
                           sample_operating_supported=parent.get("operating_supported"),
                           sample_numerical_status=numerical))
    return result


def _flatten_vsm_strips(samples):
    return [dict(strip, sample_id=sample["id"]) for sample in samples for strip in sample.get("strips", [])]


def _index_inline_vsm(samples, catalog, case_id):
    support = catalog["summary"]["low_speed"]["support"]
    for name, units, rows in (
        ("vsm-lift-curve", _VSM_COLS, vsm_sample_rows(samples)),
        ("vsm-strips", _VSM_STRIP_COLS, vsm_strip_rows(_flatten_vsm_strips(samples), samples)),
    ):
        if rows:
            dataset = series(case_id, name, name, units, rows, method="VSM")
            catalog["series"].append(dict(dataset, support=support))


def vsm_events(samples, strips):
    """Requalify branches from retained rows. Missing values break support or continuity."""
    from .fw_successor_vsm_events import qualify_events

    by_sample = {}
    for strip in strips:
        by_sample.setdefault(strip["sample_id"], []).append(strip)
    branches = {}
    for sample in samples:
        sample_strips = by_sample.get(sample.get("id"), [])
        coverage = mappings(sample.get("coverage"))
        want, supported = coverage.get("panels"), coverage.get("supported_panels")
        usable = (sample.get("operating_supported") is True and sample.get("support") == "available"
                  and all(_finite(sample.get(key)) for key in ("alpha_deg", "speed_ms", "cl", "lift_n", "lift_to_weight"))
                  and all(sample.get(key) is not None for key in ("id", "history"))
                  and bool(sample_strips) and (want is None or want == len(sample_strips))
                  and (supported is None or supported == len(sample_strips))
                  and all("strip_id" in row and _finite(row.get("alpha_section_deg"))
                          and row.get("operating_supported") is not False for row in sample_strips))
        qualified_strips = []
        for row in sample_strips:
            margin = row.get("angle_margin_deg")
            valid = _finite(margin) and _finite(mappings(row.get("peak")).get("alpha_deg"))
            qualified_strips.append(dict(row, angle_margin_deg=margin if valid else None))
        normalized = dict(sample, operating_supported=usable, strips=qualified_strips,
                          continuation_parent=sample.get("continuation_parent"))
        if not _finite(normalized.get("cl")):
            normalized["cl"] = None
        branches.setdefault(sample.get("history"), []).append(normalized)
    results = [dict(history=history, **qualify_events(rows)) for history, rows in branches.items()]
    if len(results) == 1:
        return {key: value for key, value in results[0].items() if key != "history"}
    if results:
        gap = dict(status="unresolved", reason="multiple_continuation_branches")
        return dict(local=gap, wing=gap, branches=results)
    gap = dict(status="unresolved", reason="no_saved_samples")
    return dict(local=gap, wing=gap)

def _native_surface(name):
    if name in ("wing", "wing left", "wing right"):
        return "wing"
    if isinstance(name, str) and name.startswith(("fin ", "tip fin ", "tip_fin_")):
        return name
    return None


def _profile_span_regions(state, native):
    profile = mappings(state.get("profile"))
    avi = mappings(state.get("avl"))
    source = mappings(profile.get("source_sha256")).get("strips.txt")
    profile_rows = profile.get("strips")
    if (not isinstance(source, str) or not SHA256.fullmatch(source)
            or source != mappings(avi.get("source_sha256")).get("strips.txt")
            or not isinstance(profile_rows, list) or len(profile_rows) != len(native)):
        return {}
    indexed = {row.get("strip_id"): row for row in profile_rows}
    regions = {}
    for row in native:
        match = mappings(indexed.get(row["strip_id"]))
        if (match.get("surface") != row["surface"] or match.get("leading_edge_xyz_m") != row["leading_edge_xyz_m"]
                or match.get("region") not in ("wing", "tip_blend_or_fin")):
            return {}
        regions[row["strip_id"]] = match["region"]
    return regions


def _frozen_main_semispan(record):
    result_path = record.get("result_path")
    if not result_path:
        return None
    geometry, gaps = {}, []
    try:
        _snapshot_geometry(geometry, Path(result_path).parent, record, record.get("revision"), gaps)
        manifest = geometry["candidate"]
        main = geometry["sections"][manifest["wing_key"]]
        # The WingBuilder starboard half uses -X for outboard. Validate the saved joint's x coordinate.
        tip = main[-1][1]["le_mm"][0]
        joint = manifest["tip_fin"]["joint_plane_right"]["point_mm"][0]
        offset = manifest["datum_offset_xyz_m"][1]
        if not all(map(_finite, (tip, joint, offset))) or abs(tip - joint) > .01 or abs(offset) > 1e-9:
            return None
        return -tip / 1000 if tip < 0 else None
    except (AttributeError, EvidenceError, IndexError, KeyError, OSError, TypeError, ValueError):
        return None


def _split_joined_fin(rows, mission, record):
    """Classify joined AVL surfaces against the saved main-wing boundary."""
    tip = None if mission else _frozen_main_semispan(record)
    classified = []
    for row in rows:
        if row["surface"] is None:
            return None
        if row["surface"] != "wing":
            classified.append(row)
            continue
        left, right = row["y_left_m"], row["y_right_m"]
        inner = 0.0 if left < 0 < right else min(abs(left), abs(right))
        outer = max(abs(left), abs(right))
        if mission:
            region = row.get("span_region")
        elif tip is not None and outer <= tip + 1e-8:
            region = "wing"
        elif tip is not None and inner >= tip - 1e-8:
            region = "tip_blend_or_fin"
        else:
            region = None
        if region == "tip_blend_or_fin":
            side = "left" if right <= 0 else "right" if left >= 0 else None
            if side is None:
                return None
            classified.append(dict(row, surface=f"tip_blend_or_fin {side}"))
        elif region == "wing":
            classified.append(row)
        else:
            return None
    main = [(row["y_left_m"], row["y_right_m"]) for row in classified if row["surface"] == "wing"]
    tail = [row for row in classified if row["surface"].startswith("tip_blend_or_fin ")]
    if not main or {row["surface"] for row in tail} != {"tip_blend_or_fin left", "tip_blend_or_fin right"}:
        return None
    lo, hi = min(row[0] for row in main), max(row[1] for row in main)
    if not (lo < 0 < hi and isclose(hi, -lo, rel_tol=0, abs_tol=1e-8)):
        return None
    # A saved fin may begin at a numerically rounded copy of the wing endpoint.
    nearest = {"tip_blend_or_fin left": max(row["y_right_m"] for row in tail if row["y_right_m"] <= 0),
               "tip_blend_or_fin right": min(row["y_left_m"] for row in tail if row["y_left_m"] >= 0)}
    if abs(nearest["tip_blend_or_fin left"] - lo) > 1e-8 or abs(nearest["tip_blend_or_fin right"] - hi) > 1e-8:
        return None
    if any(row["y_left_m"] < hi - 1e-8 and row["y_right_m"] > lo + 1e-8 for row in tail):
        return None
    return classified


def _routine_propulsion_consistent(state, condition, aero_condition):
    installed = mappings(state.get("installed_propulsion"))
    aero = mappings(state.get("aerodynamic_input"))
    vector = installed.get("thrust_body_n")
    mode = installed.get("mode")
    thrust = installed.get("thrust_n")
    return (
        mode in ("off", "level", "full", "steady") and mode == condition.get("power_mode")
        and ("mode" not in state or state["mode"] == mode)
        and _finite(thrust) and thrust >= 0 and thrust == state.get("thrust_n")
        and isinstance(vector, (list, tuple)) and len(vector) == 3 and all(map(_finite, vector))
        and vector == state.get("thrust_body_n")
        and (mode != "off" or thrust == 0 and list(vector) == [0., 0., 0.])
        and isclose(sum(value**2 for value in vector), thrust**2, rel_tol=1e-8, abs_tol=1e-12)
        and aero == aero_condition and "power_mode" not in aero and "thrust_n" not in aero
    )


def native_comparison(case, dataset, rows, record):
    """Adapt verified native strips and their declared AVL state to the force comparison."""
    if dataset["quantity"] != "native-strips" or not (dataset.get("_curve") or dataset.get("_mission_blob")):
        return case, rows, {}
    mission = bool(dataset.get("_mission_blob"))
    geometry = mappings(record.get("geometry"))
    mission_identity = mappings(mission_data(record).get("identity_data"))
    bindings = mappings(mission_identity.get("solver") if mission else record.get("bindings"))
    case_point = mappings(case.get("point"))
    state = mappings(case_point.get("state")) if mission else {}
    native_units = mappings(dataset.get("units"))
    columns = mappings(mappings(dataset.get("_curve")).get("columns"))
    required_units = {"force_wind_n": "N", "edge_start_xyz_m": "m", "edge_end_xyz_m": "m"}
    incompatible_units = any(table.get(key, unit) != unit for table in (native_units, columns)
                             for key, unit in required_units.items())
    loads = mappings(state.get("loads")) if mission else case_point
    declared = mappings(loads.get("condition"))
    load_state = mappings(loads.get("state"))
    totals = mappings(loads.get("totals"))
    coeffs = mappings(totals.get("coefficients"))
    source_condition = mappings(case.get("condition"))
    closure = mappings(loads.get("closure"))
    axes = mappings(loads.get("axes"))
    reference = mappings(mappings(state.get("avl")).get("reference"))
    dims = reference.get("dimensions") if mission else geometry.get("reference_dimensions")
    origin = reference.get("point_geometry_m") if mission else load_state.get("cg_xyz_m")
    propulsion = mappings(state.get("installed_propulsion"))
    mode = ((propulsion.get("mode") if _is_routine(record) else state.get("mode"))
            if mission else declared.get("power_mode"))
    propulsion_mismatch = _is_routine(record) and not _routine_propulsion_consistent(state, source_condition, declared)
    verified = (case.get("support") == "available" and bool(loads.get("support"))
                and not incompatible_units and not propulsion_mismatch)
    permitted_axes = (axes.get("wind") == ["along velocity", "right at zero sideslip", "down normal to velocity"]
                      and axes.get("geometry") == ["aft", "right", "up"])
    residual = closure.get("wind_strip_residual_n")
    tolerance = closure.get("tolerance_n")
    closed = (_finite(tolerance) and tolerance > 0 and isinstance(residual, (list, tuple)) and len(residual) == 3
              and all(_finite(value) and abs(value) <= tolerance for value in residual))
    inventory = (mappings(mappings(state.get("avl")).get("mesh")) if mission else geometry).get("surfaces", [])
    names = [_native_surface(row.get("name")) for row in inventory]
    surfaces = sorted(set(names)) if names and all(names) else None
    normalized_rows = []
    for row in rows:
        surface = _native_surface(row.get("surface"))
        supported = bool(surface and permitted_axes and closed and not incompatible_units and not propulsion_mismatch
                         and _finite(row.get("lift_n"))
                         and row.get("support") in (None, "available", "supported")
                         and row.get("operating_supported") is not False)
        normalized_rows.append(dict(row, surface=surface, native_surface=row.get("surface"),
                                    support="available" if supported else "unsupported"))
    observed_surfaces = {row["surface"] for row in normalized_rows}
    verified = verified and surfaces is not None and set(surfaces) == observed_surfaces
    fins = declared.get("fins", bindings.get("fins"))
    comparison_gap = (dict(case_id=case["case_id"], reason="incompatible_force_quantity",
                           detail="The declared native strip force or geometry units do not match the AVL schema.")
                      if incompatible_units else None)
    if propulsion_mismatch:
        comparison_gap = dict(case_id=case["case_id"], reason="incompatible_propulsion_binding",
                              detail="Saved installed thrust and aerodynamic inputs disagree.")
    if comparison_gap is None and fins is True and surfaces == ["wing"]:
        split = _split_joined_fin(normalized_rows, mission, record)
        if split is None:
            verified = False
            comparison_gap = dict(case_id=case["case_id"], reason="unverified_main_wing_fin_boundary",
                                  detail="The joined native surface lacks a verified main-wing and tip/fin boundary.")
        else:
            normalized_rows = split
            surfaces = sorted({row["surface"] for row in split})
    wing_edges = [y for row in normalized_rows if row["surface"] == "wing"
                  for y in (row["y_left_m"], row["y_right_m"])]
    lo, hi = (min(wing_edges), max(wing_edges)) if wing_edges else (0.0, 0.0)
    span = hi if hi > 0 and abs(hi + lo) <= 1e-8 else None
    geometry_hashes = mappings(bindings.get("input_hashes"))
    section_digest = geometry_hashes.get("sections.json")
    geometry_id = (saved_fingerprint(dict(sections=section_digest, controls=geometry_hashes.get("controls.json"),
                                          fins=fins))
                   if isinstance(section_digest, str) and SHA256.fullmatch(section_digest) and type(fins) is bool
                   else None)
    atmosphere_source = mappings(source_condition.get("atmosphere")) if mission else declared
    # These are inviscid AVL load comparisons. The matched profile model retains its viscosity separately.
    atmosphere = fields(atmosphere_source, ("pressure_pa", "temperature_k", "density_kg_m3"))
    thrust = ((propulsion.get("thrust_body_n") if _is_routine(record) else state.get("thrust_body_n"))
              if mission else declared.get("thrust_n"))
    if propulsion_mismatch:
        power = None
    elif mode == "off" and (thrust == 0. or isinstance(thrust, (tuple, list)) and list(thrust) == [0., 0., 0.]):
        power = "off"
    elif mode and isinstance(thrust, (tuple, list)) and len(thrust) == 3 and all(map(_finite, thrust)):
        power = dict(mode=mode, thrust_body_n=list(thrust))
    else:
        power = None
    commands = dict(elevator=load_state.get("pitch_deg"), aileron=load_state.get("roll_deg"))
    solver = mappings(loads.get("solver"))
    initialization = "stock AVL linear operating state" if solver.get("method") == "stock AVL direct trim" else None
    conditions = dict(
        geometry_hash=geometry_id, surface_inclusion=surfaces, reference_frame="wind axes" if permitted_axes else None,
        normalization="absolute lift in N" if permitted_axes else None, reference_dimensions=dims,
        axes_reference=origin, speed_ms=declared.get("speed_ms"), atmosphere=atmosphere,
        sideslip_deg=coeffs.get("Beta"), power=power, controls_deg=commands,
        trim_basis=f"AVL {mode} force and moment equilibrium" if mode else None,
        initialization=initialization, alpha_deg=load_state.get("alpha_deg"), lift_n=totals.get("lift_n"),
        projected_semispan_m=span if comparison_gap is None else None,
        span_basis="AVL CPOML projected main-wing strip domain",
    )
    comparison_case = dict(case, status="supported" if verified and closed else "unavailable",
                           comparison_conditions=conditions, lift_n=totals.get("lift_n"),
                           aircraft_cl=coeffs.get("CLtot"))
    series = dict(quantity="wind_axis_lift", quantity_units="N",
                  units=dict(lift_n="N", y_left_m="m", y_right_m="m"),
                  support="available" if verified and closed and permitted_axes else "unsupported",
                  closure_tolerance_n=tolerance)
    if comparison_gap:
        series["comparison_gap"] = comparison_gap
    return comparison_case, normalized_rows, series
