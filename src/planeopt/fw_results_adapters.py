"""Normalize saved FW result formats without importing any solver."""

from collections import Counter
from hashlib import sha256
from math import isfinite
import json
from pathlib import Path
import re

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
        if row.get("status") in ("fail", "fails"):
            catalog["warnings"].append(dict(warning="requirement_failure", severity="high", criterion=identifier,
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
    reason = source.get("dispatch_gap") or state.get("gap")
    if not reason and support != "available":
        reason = ("Reduced-model estimate only. Direct verification was not performed." if state_class == "estimate-only"
                  else "The saved operating point lacks support for its declared condition.")
    return dict(case_id=case_id, support=support, status=status, state=state_class, execution=execution,
                reason=reason, aero_status=state.get("aero_status"), shared_from=source.get("shared_from"),
                phase=source.get("phase"), mode=source.get("mode"), point=strip_arrays(source),
                condition=source.get("condition", {}))


def mission(record, catalog):
    data = record["mission_result"]
    assessments = mappings(data.get("report"))
    summary = fields(assessments, ("status", "coverage", "eligibility", "warnings", "grid", "evidence_level",
                                   "launch_speed_criterion", "day_guards", "model_limits"))
    summary["counts"] = record.get("counts", assessments.get("counts", {}))
    records = mappings(data.get("records"))
    for case_id, source in records.items():
        catalog["cases"].append(_mission_case(case_id, source))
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
                       source_index="index", side="name")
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
                                               "tail_type", "study", "mass_geometry", "centre_section", "tip_fin",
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


def _index_blob(index, key):
    if not isinstance(key, str) or not SHA256.fullmatch(key):
        raise EvidenceError("Invalid legacy evidence hash")
    name = index.get(key)
    if not isinstance(name, str) or not _MISSION_PART.fullmatch(name):
        raise EvidenceError("Invalid legacy evidence partition")
    return dict(sha256=key, part=name)


def mission_blob(route, descriptor):
    """Read just the selected member of the saved benchmark store."""
    import gzip
    from io import BytesIO
    from zipfile import BadZipFile, ZipFile

    key = descriptor["sha256"]
    try:
        part = owned_path(route / descriptor["part"])
        with ZipFile(part) as archive, archive.open(key) as entry:
            compressed = entry.read(_MAX_MISSION_BLOB + 1)
        if len(compressed) > _MAX_MISSION_BLOB:
            raise EvidenceError("Legacy evidence member exceeds the read limit")
        with gzip.GzipFile(fileobj=BytesIO(compressed)) as stream:
            raw = stream.read(_MAX_MISSION_BLOB + 1)
    except (BadZipFile, EOFError, KeyError, OSError) as error:
        raise EvidenceError("Saved benchmark evidence member is unavailable") from error
    if len(raw) > _MAX_MISSION_BLOB or sha256(raw).hexdigest() != key:
        raise EvidenceError("Benchmark evidence integrity check failed")
    return raw


def mission_rows(dataset, route):
    descriptor = dataset["_mission_blob"]
    data = json.loads(mission_blob(route, descriptor))
    kind = dataset["quantity"]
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
        return native_rows(rows)
    return profile_rows(rows)


def mission_inventory(record, catalog):
    from .fw_successor_store import _STRIP_UNITS

    index = mappings(record.get("blob_index"))
    evidence = mappings(record.get("evidence"))
    installation = mappings(record["mission"].get("installation"))
    if installation:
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
        mappings(record["mission_result"].get("report")).get("requirements"))
    for case in catalog["cases"]:
        case_id = case["case_id"]
        point = case.get("point", {})
        attempt_record = mappings(evidence.get(case_id))
        source_case_id = point.get("shared_from")
        case_source = attempt_record if attempt_record.get("case") else mappings(evidence.get(source_case_id))
        case_blob = case_source.get("case")
        if case_blob and index:
            prefix = dict(case_id=case_id, precision="saved model precision", case_support=case["support"],
                          source_case_id=source_case_id or case_id, _mission_blob=_index_blob(index, case_blob))
            state = mappings(point.get("state"))
            if state.get("loads") and state["loads"].get("support"):
                catalog["series"].append(dict(prefix, evidence_id=f"{case_id}:native-strips", quantity="native-strips",
                                              method="AVL", units={**_STRIP_UNITS, **_NATIVE_DERIVED},
                                              axes=state["loads"].get("axes"), support="available"))
            profile = mappings(state.get("profile"))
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
                if native.get(artifact_id) and index:
                    descriptor = _index_blob(index, native[artifact_id])
                    catalog["raw_artifacts"].append(dict(case_id=case_id, artifact_id=f"{attempt_id}:{artifact_id}",
                                                          content_type="text/plain", **descriptor))
            catalog["diagnostics"].setdefault("attempts", []).append(
                dict(case_id=case_id, task_id=str(attempt_id), state_sha256=attempt.get("state"),
                     native_output_count=len(native)))
    vsm = mappings(record.get("vsm"))
    if vsm.get("blob") and index:
        case_id = "low-speed.vsm"
        info = dict(vsm, condition=mappings(record["mission"].get("low_speed")))
        support = _index_vsm_case(info, catalog, case_id)
        for name, units in (("vsm-lift-curve", _VSM_COLS), ("vsm-strips", _VSM_STRIP_COLS)):
            catalog["series"].append(dict(
                case_id=case_id, evidence_id=f"{case_id}:{name}", quantity=name, method="VSM",
                units=units, support=support, _mission_blob=_index_blob(index, vsm["blob"])))



def flow5(record, catalog, overview):
    """Keep the diagnostic point and its retained distribution linked to the primary case."""
    diagnostic = record.get("flow5", record)
    for phase, saved in overview["phases"].items():
        selected = saved.get("selected") or {}
        case_id = selected.get("case_id")
        comparison = mappings(mappings(diagnostic.get("comparisons")).get(phase))
        distribution = mappings(comparison.get("distribution"))
        columns = distribution.get("columns")
        ids = [row["evidence_id"] for row in catalog["series"]
               if row["case_id"] == case_id and row["quantity"] == "native-strips"]
        if (case_id and any(row["case_id"] == case_id for row in catalog["cases"])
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
        details = saved.get("discrepancies", {})
        reference = dict(criterion="flow5", phase=phase, case_id=case_id, state_id=selected.get("state_id"),
                         evidence_links=saved["evidence_links"], diagnostic_only=True, inspect=ids)
        for key, value, label in (
            ("pitch_discrepancy", "hypothetical_pitch_residual_nm",
             "The hypothetical flow5 pitch residual exceeds the pitch tolerance."),
            ("axial_tolerance_crossed", "axial_residual_with_flow5_n",
             "The axial residual crosses the tolerance after substituting flow5 induced drag."),
        ):
            if details.get(key):
                catalog["warnings"].append(dict(
                    reference, warning=f"flow5_{key}", severity="high", interpretation=label,
                    value=details.get(value), units="N m" if key == "pitch_discrepancy" else "N", **details,
                ))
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
