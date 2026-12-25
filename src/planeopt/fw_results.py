"""Versioned, solver-free access to an immutable flying-wing run."""

from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import gzip
import json
from math import isfinite
from pathlib import Path
from threading import Lock
from zlib import error as ZlibError

from . import fw_results_adapters as adapters
from . import fw_successor_store as store
from .fw_successor_store import EvidenceError
from .fw_successor_routine_store import SCHEMA as ROUTINE_SCHEMA

SCHEMA = "fw-saved-results-v1"
DEFAULT_PAGE = 64
MAX_PAGE = 256
MAX_PLOT_ROWS = 100_000
PLOT_LOCK = Lock()
_KINDS = {"evaluation", "development_screen", "development_investigation", "cg_screen", store.KIND}
_SECTIONS = ("cases", "series", "warnings", "gaps", "plots", "raw_artifacts", "comparisons")
_SEVERITY = {"critical": 0, "high": 1, "warning": 2, "info": 3}


def _read_index(route, *, expected_sha256=None):
    for name in ("result.json", "result.json.gz"):
        path = adapters.owned_path(route / name)
        if path.is_file():
            opener = gzip.open if name.endswith(".gz") else open
            try:
                if expected_sha256 is None:
                    with opener(path, "rt", encoding="utf-8") as source:
                        record = json.load(source, parse_constant=_invalid_number)
                else:
                    payload = path.read_bytes()
                    if sha256(payload).hexdigest() != expected_sha256:
                        raise EvidenceError(f"Invalid saved parent content binding for {route.name}")
                    decoded = gzip.decompress(payload) if name.endswith(".gz") else payload
                    record = json.loads(decoded.decode("utf-8"), parse_constant=_invalid_number)
            except (OSError, EOFError, ValueError, ZlibError) as error:
                raise EvidenceError(f"Saved index unavailable for {route.name}") from error
            if not isinstance(record, dict):
                raise EvidenceError(f"Invalid saved index for {route.name}")
            return path, record
    return None, None


def _invalid_number(value):
    raise EvidenceError(f"Invalid JSON number in saved evidence: {value}")


def _run(route, record):
    design = route.parent.parent.name
    owners = [record[key] for key in ("design_owner", "design_folder") if record.get(key) is not None]
    run_id = record.get("run_id")
    mission_data = adapters.mission_data(record)
    # Numerical identity can be anchored to the routine parent.
    mission_run_id = (None if record.get("schema") == ROUTINE_SCHEMA else
                      adapters.mappings(mission_data.get("identity_data")).get("run_id"))
    legacy_mission = bool(mission_data) or isinstance(record.get("mission_result"), dict)
    standalone_flow5 = record.get("schema") == "fw-successor-flow5-v1"
    kind = record.get("kind", "mission" if legacy_mission else "flow5" if standalone_flow5 else None)
    if ((kind not in _KINDS and not (legacy_mission and kind == "mission")
            and not (standalone_flow5 and kind == "flow5"))
            or any(owner != design for owner in owners)
            or any(value is not None and value != route.name for value in (run_id, mission_run_id))
            or (run_id is None and not legacy_mission and not standalone_flow5)):
        raise EvidenceError(f"Saved result identity or owner does not match {route.name}")
    if (kind == store.KIND or record.get("schema") in (SCHEMA, ROUTINE_SCHEMA)) and not owners:
        raise EvidenceError(f"Saved run is missing its design owner: {route.name}")
    provenance = adapters.mappings(record.get("provenance"))
    bindings = adapters.mappings(record.get("bindings"))
    mission_spec = adapters.mappings(record.get("mission"))
    input_hashes = record.get("input_hashes") or bindings.get("input_hashes") or mission_spec.get("source_hashes")
    return dict(
        run_id=route.name, design_folder=design, kind=kind, owner_verified=bool(owners),
        run_id_verified=bool(run_id or mission_run_id),
        revision=record.get("revision") or adapters.mappings(record.get("mission")).get("revision"),
        status=record.get("status"), parent_run_id=record.get("parent_run_id", record.get("parent_id")),
        completeness=record.get("coverage_complete", record.get("reason_code")),
        input_hashes=input_hashes,
        model_sha256=provenance.get("model_sha256") or bindings.get("model_sha256"),
        solver=adapters.fields(adapters.mappings(bindings.get("solver")),
                               ("method", "versions", "executable_sha256", "claf")),
        solver_versions=provenance.get("solver_versions"),
        engine=record.get("engine") or ("legacy" if kind in ("development_screen", "development_investigation",
                                                             "cg_screen") else None),
        **adapters.fields(record, ("created_at", "schema", "schema_version", "policy_version", "configuration")),
    )


def _routine_flow5_cases(catalog, overview):
    """Attach diagnostic-only datasets to logical selectors while retaining their primary owners."""
    for case in catalog["cases"]:
        phase = case["case_id"].removeprefix("flow5.")
        if case["case_id"] == phase or phase not in overview["phases"]:
            continue
        saved = overview["phases"][phase]
        if saved.get("binding_verified") is True and saved["status"] == "compared":
            primary = saved["selected"]["case_id"]
            evidence = [dict(case_id=primary, evidence_id=row["evidence_id"], plot_id=row["evidence_id"])
                        for row in catalog["series"] if row["case_id"] == primary
                        and row["evidence_id"] in saved["evidence_ids"]
                        and row.get("method") == "flow5" and row.get("diagnostic_only")]
            case.update(status="compared", support="available", state="verified_diagnostic", method="flow5",
                        phase=phase, selected_case_id=primary, evidence_refs=evidence,
                        diagnostic={**saved, "evidence_ids": [ref["evidence_id"] for ref in evidence]})
        elif case["status"] == "direct":
            reason = " ".join(saved["warnings"]) or "The saved flow5 diagnostic evidence is unavailable."
            case.update(status="unavailable", state="unverified_diagnostic", reason=reason)
            catalog["gaps"].append(dict(case_id=case["case_id"], quantity="flow5 diagnostic binding",
                                        status="unavailable", reason=reason))


def _catalog(route, path, record):
    run = _run(route, record)
    geometry = dict(adapters.mappings(record.get("geometry")))
    catalog = {**{section: [] for section in _SECTIONS}, "run": run, "geometry": geometry,
               "summary": adapters.fields(record, ("eligibility", "primary_measure", "remaining_checks",
                                                    "reason_code", "status")),
               "diagnostics": adapters.strip_arrays(adapters.fields(record, ("runtime", "timing", "solver_counts",
                                                                               "solver_call_count", "provenance")))}
    if record.get("schema") == SCHEMA:
        for section in _SECTIONS:
            if section != "plots":
                catalog[section] = record.get(section, [])
        for section in ("summary", "diagnostics"):
            catalog[section].update(record.get(section, {}))
    elif run["kind"] == store.KIND:
        if record.get("schema") != store.SCHEMA:
            raise EvidenceError(f"Unsupported successor index {route.name}")
        record["result_path"] = str(path)
        adapters.successor(record, catalog)
    elif run["kind"] == "mission":
        adapters.mission(record, catalog)
        adapters.mission_inventory(record, catalog, route)
        if record.get("schema") == ROUTINE_SCHEMA:
            observed = {row["case_id"]: row for row in catalog["cases"]}
            cases = []
            for planned in record.get("cases", []):
                case_id = planned["case_id"]
                prior = observed.pop(case_id, None)
                if prior is not None:
                    case = dict(prior)
                    if planned.get("support") in ("missing", "excluded") and planned.get("reason"):
                        case.update(adapters.fields(planned, ("reason", "reason_code", "condition")))
                else:
                    geometry = case_id == "geometry"
                    support = planned.get("support", "missing")
                    case = dict(case_id=case_id, support="available" if geometry else "unavailable",
                                status="supported" if geometry else support, state=support,
                                **adapters.fields(planned, ("reason", "reason_code", "condition")))
                cases.append(case)
            catalog["cases"] = [*cases, *observed.values()]
            catalog["summary"].update(adapters.fields(record, ("coverage", "margins", "investigation", "comparison")))
            identifiers = {case["case_id"] for case in catalog["cases"]}
            for warning in record.get("warnings", []):
                source = next((key for key in warning.get("source_ids", []) if key in identifiers), None)
                catalog["warnings"].append({**warning, "warning": warning["id"],
                                            "criterion": warning.get("requirement"), "case_id": source})
            catalog["gaps"].extend(dict(row, quantity="routine coverage", status="unavailable")
                                   for row in [*record.get("gaps", []), *record.get("requirement_gaps", [])])
            catalog["diagnostics"]["mission"].update(adapters.fields(record, ("work", "scheduler_evidence")))
    elif run["kind"] == "evaluation":
        adapters.full(record, catalog)
    elif run["kind"].startswith("development_"):
        adapters.development(record, catalog)
    if run["kind"] != "evaluation" or record.get("departure") == "hand_launch":
        from .fw_successor_flow_view import flow5_overview
        from .fw_successor_stability_view import cruise_stability_overview

        if stability := cruise_stability_overview(record):
            catalog["summary"]["cruise_stability"] = stability
            for criterion, assessment in stability.items():
                governing = assessment.get("governing")
                if assessment["assessment"] in ("fail", "marginal") and governing:
                    case_id = governing["case_id"]
                    catalog["warnings"].append(dict(
                        governing, warning="cruise_stability_" + assessment["assessment"],
                        criterion=criterion, severity="high",
                        inspect=[row["evidence_id"] for row in catalog["series"] if row["case_id"] == case_id],
                    ))
        if flow := adapters.bound_flow5_overview(record, route, flow5_overview):
            adapters.flow5(record, catalog, flow)
            if record.get("schema") == ROUTINE_SCHEMA:
                _routine_flow5_cases(catalog, flow)
    if record.get("not_checked"):
        catalog["gaps"].extend(dict(quantity="evaluation evidence", status="unavailable", reason=reason)
                               for reason in record["not_checked"])
    return catalog


def _load(design, run_id):
    route = adapters.run_directory(design, run_id)
    path, record = _read_index(route)
    if path is None:
        from .fw_results_archive import load_archive

        if archive := load_archive(Path(design), run_id):
            return archive, route, {}
        raise EvidenceError(f"No saved result for {run_id}")
    return _catalog(route, path, record), route, record


def saved_mission_overview(design, run_id):
    """Use the same run scope and flow5 binding checks for the existing MCP summary."""
    from .fw_successor_flow_view import flow5_overview
    from .fw_successor_stability_view import cruise_stability_overview

    route = adapters.run_directory(design, run_id)
    path, record = _read_index(route)
    if path is None:
        raise EvidenceError(f"No readable cruise stability summary for {run_id}")
    run = _run(route, record)
    summary = dict(run_id=run_id, result=str(path), owner_verified=run["owner_verified"],
                   run_id_verified=run["run_id_verified"])
    if stability := cruise_stability_overview(record):
        summary["cruise_stability"] = stability
    if flow := adapters.bound_flow5_overview(record, route, flow5_overview):
        summary["flow5"] = flow
        compared = [phase for phase in flow["phases"].values() if phase["status"] == "compared"]
        if compared:
            summary["flow5_binding_verified"] = all(phase.get("binding_verified") is True for phase in compared)
    if "cruise_stability" not in summary and "flow5" not in summary:
        raise EvidenceError(f"No readable cruise stability summary for {run_id}")
    return summary


def list_saved_runs(design):
    """List available saved result references under the owning local design."""
    from .fw_results_archive import list_archive_runs

    design = Path(design).resolve()
    runs = adapters.owned_path(design / "runs")
    results = []
    unreadable = []
    if runs.is_dir():
        for route in sorted(runs.iterdir(), key=lambda path: path.name):
            if not route.is_dir() or route.name.startswith("."):
                continue
            try:
                scoped = adapters.run_directory(design, route.name)
                path, record = _read_index(scoped)
                if path is not None and record.get("kind") != "comparison":
                    results.append(_run(scoped, record))
            except EvidenceError as error:
                unreadable.append(dict(run_id=route.name, status="unavailable", reason=str(error)))
    known = {run["run_id"] for run in results}
    results.extend(row for row in list_archive_runs(design) if row["run_id"] not in known)
    return dict(schema_version=SCHEMA, runs=results, unavailable=unreadable)


def _get(rows, field, value):
    matches = [row for row in rows if row.get(field) == value]
    if not isinstance(value, str) or not value or len(matches) != 1:
        raise EvidenceError(f"Unknown or ambiguous {field}: {value!r}")
    return matches[0]


def _token(scope, offset):
    return f"{scope}.{offset}"


def _offset(cursor, scope, total):
    if cursor is None:
        return 0
    prefix = scope + "."
    if not isinstance(cursor, str) or not cursor.startswith(prefix):
        raise EvidenceError("Evidence continuation belongs to a different selection")
    value = cursor[len(prefix):]
    if not value.isascii() or not value.isdecimal() or len(value) > 10 or not 0 < int(value) < total:
        raise EvidenceError("Invalid evidence continuation")
    return int(value)


def _limit(limit):
    if type(limit) is not int or not 1 <= limit <= MAX_PAGE:
        raise EvidenceError(f"Evidence page limit must be between 1 and {MAX_PAGE}")
    return limit


def _scope(catalog, *keys):
    run = catalog["run"]
    identity = (run.get("design_folder"), run["run_id"], run.get("revision"))
    key = json.dumps((*identity, *keys), separators=(",", ":"), ensure_ascii=False)
    return sha256(key.encode()).hexdigest()[:24]


def _page(rows, limit, cursor, scope):
    total = len(rows)
    first = _offset(cursor, scope, total)
    stop = min(first + _limit(limit), total)
    return rows[first:stop], total, _token(scope, stop) if stop < total else None


def _row_count(dataset):
    if dataset.get("_mission_blob"):
        return None
    return dataset["row_count"] if "row_count" in dataset else len(dataset.get("rows", []))


def _columns(dataset):
    if dataset.get("_curve") or dataset.get("_mission_blob"):
        return dataset["units"]
    units = dataset.get("columns") or dataset.get("column_units") or dataset.get("units")
    names = dict.fromkeys(key for row in dataset.get("rows", []) for key in row)
    return {key: units.get(key) if isinstance(units, dict) else None for key in names}


def _plot(dataset):
    if dataset.get("plot"):
        return dataset["plot"]
    names = _columns(dataset)
    x = next((key for key in ("y_m", "alpha_deg", "speed_ms") if key in names), None)
    y = next((key for key in ("lift_per_span_n_m", "lift_n", "utilization", "cl", "cl_local",
                               "cl_section", "wing_cl", "CL", "cd", "cm") if key in names), None)
    if x and y:
        return dict(x=x, y=y, title=dataset["quantity"])
    return None


def _plot_descriptor(dataset):
    meta = _plot(dataset)
    if meta is None:
        return None
    evidence_id = dataset["evidence_id"]
    return dict(meta, plot_id=evidence_id, case_id=dataset["case_id"], series_ids=[evidence_id],
                quantity=dataset["quantity"], support=dataset.get("support", dataset.get("support_status")),
                historical=dataset.get("historical", False), plot_style=dataset.get("plot_style"))


def _public_series(dataset, *, columns=False):
    result = {key: value for key, value in dataset.items()
              if not key.startswith("_") and key not in ("rows", "plot")}
    result["row_count"] = _row_count(dataset)
    result.setdefault("precision", "saved row precision")
    if columns:
        result["columns"] = _columns(dataset)
    if plot := _plot(dataset):
        result["plot_id"] = dataset["evidence_id"]
        result["plot"] = plot
    return result


def _cases(catalog):
    return [adapters.fields(case, ("case_id", "condition", "support", "state", "status", "method",
                                   "historical", "comparison_conditions", "solver", "phase", "speed_ms",
                                   "alpha_deg", "mass_kg", "controls_deg", "power", "panels_per_half",
                                    "execution", "reason", "aero_status", "shared_from", "mode", "observation_verified",
                                    "selected_case_id", "evidence_refs"))
            for case in catalog.get("cases", [])]


def _linked_evidence(case):
    return {row["evidence_id"] for row in (case or {}).get("evidence_refs", ())}


def _dataset_matches_case(catalog, dataset, case_id):
    if case_id is None or case_id == dataset["case_id"]:
        return True
    case = next((row for row in catalog.get("cases", ()) if row["case_id"] == case_id), None)
    return dataset["evidence_id"] in _linked_evidence(case)


def _inventory(catalog, *, case_id=None, quantity=None, support=None, section=None, limit=DEFAULT_PAGE, cursor=None):
    _limit(limit)
    selected = _get(catalog.get("cases", []), "case_id", case_id) if case_id is not None else None
    linked = _linked_evidence(selected)
    if section is not None and section not in _SECTIONS:
        raise EvidenceError("Unknown evidence inventory section")
    if cursor is not None and section is None:
        raise EvidenceError("Select a section when using an inventory continuation")
    datasets = catalog.get("series", [])
    def matches(row):
        return ((case_id is None or row.get("case_id") == case_id
                 or row.get("evidence_id", row.get("plot_id")) in linked
                 or (linked and row.get("diagnostic_only") and row.get("phase") == selected["phase"]
                     and row.get("case_id") == selected["selected_case_id"]))
                and (quantity is None or row.get("quantity") == quantity)
                and (support is None or (row.get("support") or row.get("support_status") or row.get("status")) == support))
    sets = {key: list(catalog.get(key, [])) for key in _SECTIONS}
    sets.update(cases=_cases(catalog),
                series=[_public_series(dataset) for dataset in datasets],
                plots=[plot for dataset in datasets if (plot := _plot_descriptor(dataset))])
    plot_ids = {row["plot_id"] for row in sets["plots"]}
    if linked:
        plot_ids &= linked
    sets["warnings"] = [dict(row, plot_ids=[key for key in row.get("inspect", []) if key in plot_ids])
                        for row in sets["warnings"]]
    sets["warnings"].sort(key=lambda row: _SEVERITY.get(row.get("severity"), 2))
    result = dict(schema_version=SCHEMA, run=catalog["run"], summary=catalog.get("summary", {}),
                  counts={}, next_cursor={})
    matching_case_ids = None
    if quantity is not None:
        matching_case_ids = {case_id or row["case_id"] for row in datasets if matches(row)}
    for key in (section,) if section else _SECTIONS:
        if key == "cases" and matching_case_ids is not None:
            rows = [row for row in sets[key] if row["case_id"] in matching_case_ids]
        else:
            rows = [row for row in sets[key] if matches(row)]
        page, total, next_cursor = _page(rows, limit, cursor, _scope(catalog, key, case_id, quantity, support))
        result[key] = page
        result["counts"][key] = total
        result["next_cursor"][key] = next_cursor
    return result


def _stored_rows(record, case_id, curve, start, stop):
    rows = []
    for index in range(start // store.PAGE_ROWS, (stop + store.PAGE_ROWS - 1) // store.PAGE_ROWS):
        page = store._read_curve_page(record, case_id, curve["curve_id"], page=index)
        first = page["first_row"]
        rows.extend(page["rows"][max(0, start - first):stop - first])
    return rows


def _native_rows(dataset, record, start, stop):
    curve, case_id = dataset["_curve"], dataset["case_id"]
    rows = _stored_rows(record, case_id, curve, start, stop)
    name = curve["curve_id"]
    if name == store.STRIP_CURVE:
        return adapters.native_rows(rows)
    if name == "profile-strips":
        return adapters.profile_rows(rows)
    if name == "vsm-lift-curve":
        return adapters.vsm_sample_rows(rows)
    if name == "vsm-strips":
        case = _get(record["cases"], "case_id", case_id)
        lift = next((row for row in case.get("curves", []) if row["curve_id"] == "vsm-lift-curve"), None)
        samples = _stored_rows(record, case_id, lift, 0, lift["rows"]) if lift else []
        return adapters.vsm_strip_rows(rows, samples)
    return rows

def _rows(dataset, route, record, start, stop):
    if "_curve" in dataset:
        return _native_rows(dataset, record, start, stop)
    if "_mission_blob" in dataset:
        return adapters.mission_rows(dataset, route, record)[start:stop]
    return dataset.get("rows", [])[start:stop]


def _data(catalog, route, record, *, evidence_id, case_id=None, cursor=None, limit=DEFAULT_PAGE, fields=None):
    dataset = _get(catalog.get("series", []), "evidence_id", evidence_id)
    _get(catalog.get("cases", []), "case_id", dataset["case_id"])
    if not _dataset_matches_case(catalog, dataset, case_id):
        raise EvidenceError("Evidence does not belong to the selected case")
    batch = adapters.mission_rows(dataset, route, record) if dataset.get("_mission_blob") else None
    columns = _columns(dataset)
    if batch is not None:
        columns = {**dict.fromkeys(key for row in batch for key in row), **columns}
    if fields is not None and (not isinstance(fields, (list, tuple))
                               or any(not isinstance(key, str) or key not in columns for key in fields)):
        raise EvidenceError("Unknown evidence fields")
    scope = _scope(catalog, "rows", evidence_id, fields)
    total = len(batch) if batch is not None else _row_count(dataset)
    start = _offset(cursor, scope, total)
    stop = min(start + _limit(limit), total)
    rows = batch[start:stop] if batch is not None else _rows(dataset, route, record, start, stop)
    if fields is not None:
        rows = [adapters.fields(row, fields) for row in rows]
        columns = adapters.fields(columns, fields)
    return dict(_public_series(dataset), run_id=catalog["run"]["run_id"], first_row=start,
                total_rows=total, next_cursor=_token(scope, stop) if stop < total else None,
                rows=rows, columns=columns, reduced_display=False)


def _all_rows(dataset, route, record):
    if dataset.get("_mission_blob"):
        rows = adapters.mission_rows(dataset, route, record)
        if len(rows) <= MAX_PLOT_ROWS:
            return rows
    count = _row_count(dataset)
    if count is None or count > MAX_PLOT_ROWS:
        raise EvidenceError("Series exceeds the single plot or comparison limit. Read its exact rows in pages.")
    return _rows(dataset, route, record, 0, count)


def _number(value):
    return type(value) in (float, int) and isfinite(value)


def _plottable(row, x, y):
    return (_number(row.get(x)) and _number(row.get(y))
            and row.get("operating_supported") is not False
            and row.get("support", row.get("status")) not in ("unsupported", "unavailable", "failed", "unrequested"))


def _render(rows, plot, units):
    # Matplotlib shares process-level state even when no pyplot window exists.
    with PLOT_LOCK:
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure

        fig = Figure(figsize=(8, 4), layout="constrained")
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        x, y = plot["x"], plot["y"]
        groups = {}
        for row in rows:
            if _number(row.get(x)):
                key = (row.get("surface"), row.get("side"), row.get("history") or row.get("branch"),
                       row.get("mesh"), row.get("sample_id"))
                groups.setdefault(key, []).append(row)
        for index, (group, points) in enumerate(groups.items()):
            points.sort(key=lambda row: row[x])
            label = " ".join(map(str, (value for value in group if value is not None))) or None
            ys = [row[y] if _plottable(row, x, y) else float("nan") for row in points]
            style = ("-", "--", "-.", ":")[index % 4]
            if plot.get("points_only") or (len(points) == 1 and plot.get("plot_style") != "strip_step"):
                style = "None"
            if plot.get("plot_style") == "strip_step":
                # Draw each native interval, with a break after uncovered span.
                ax.stairs(ys, [row["y_left_m"] for row in points] + [points[-1]["y_right_m"]],
                          baseline=None, linestyle=style, label=label) if all(
                    left["y_right_m"] == right["y_left_m"] for left, right in zip(points, points[1:])
                ) else ax.hlines(ys, [row["y_left_m"] for row in points], [row["y_right_m"] for row in points],
                                 linestyles="-" if style == "None" else style, label=label)
            else:
                ax.plot([row[x] for row in points], ys, linestyle=style, marker="o" if style == "None" else None,
                        label=label)
        ax.set(title=plot["title"], xlabel=f"{x} ({units[x]})" if units.get(x) else x,
               ylabel=f"{y} ({units[y]})" if units.get(y) else y)
        ax.grid(alpha=.2)
        if any(any(part is not None for part in group) for group in groups):
            ax.legend(fontsize=8)
        if not any(_plottable(row, x, y) for row in rows):
            ax.text(.5, .5, "No supported points", transform=ax.transAxes, ha="center")
        output = BytesIO()
        fig.savefig(output, format="png", dpi=100)
    return b64encode(output.getvalue()).decode("ascii")


def _get_plot(catalog, route, record, *, plot_id, case_id=None, x=None, y=None):
    dataset = _get(catalog.get("series", []), "evidence_id", plot_id)
    plot = _plot_descriptor(dataset)
    if plot is None or not _dataset_matches_case(catalog, dataset, case_id):
        raise EvidenceError("Plot is unavailable for the selected series or case")
    units = _columns(dataset)
    axes = (x or plot["x"], y or plot["y"])
    if any(key not in units for key in axes):
        raise EvidenceError("Unknown plot column")
    if axes != (plot["x"], plot["y"]):
        plot = dict(plot, x=axes[0], y=axes[1], title=f"{dataset['quantity']} · {axes[1]} by {axes[0]}",
                    caption=None, plot_style=None)
    rows = _all_rows(dataset, route, record)
    case = _get(catalog.get("cases", []), "case_id", plot["case_id"])
    condition = case.get("condition") or case.get("comparison_conditions") or _cases({"cases": [case]})[0]
    supported_rows = sum(_plottable(row, plot["x"], plot["y"]) for row in rows)
    warnings = [row for row in catalog.get("warnings", [])
                if plot_id in row.get("inspect", []) or row.get("case_id") == plot["case_id"]]
    return dict(plot, run_id=catalog["run"]["run_id"], units=units, condition=condition, warnings=warnings,
                support=dataset.get("support"), format="image/png", rows_plotted=supported_rows,
                source_rows=len(rows), excluded_rows=len(rows) - supported_rows, reduced_display=False,
                caption=plot.get("caption") or f"{plot['title']} for {plot['case_id']}.",
                image_base64=_render(rows, plot, units))


def _low_speed_detail(catalog, route, record, case_id):
    datasets = [dataset for dataset in catalog.get("series", []) if dataset["quantity"] == "vsm-lift-curve"
                and (case_id is None or dataset["case_id"] == case_id)]
    if not datasets:
        stub = catalog.get("summary", {}).get("low_speed")
        if stub and (case_id is None or stub["case_id"] == case_id):
            gap = dict(status="unresolved", reason="no_saved_samples")
            return dict(stub, events=dict(local=gap, wing=gap))
        return None
    if len(datasets) != 1:
        return None
    curve = datasets[0]
    case_id = curve["case_id"]
    strips = next((dataset for dataset in catalog["series"] if dataset["case_id"] == case_id
                   and dataset["quantity"] == "vsm-strips"), None)
    details = dict(catalog.get("diagnostics", {}).get("low_speed", {}), case_id=case_id,
                   physical_stall="unresolved", evidence_ids=[curve["evidence_id"]],
                   qualification="Saved continuation, samples and section coverage; modeled diagnostics only.")
    if strips:
        details["evidence_ids"].append(strips["evidence_id"])
    try:
        samples = adapters.vsm_sample_rows(_all_rows(curve, route, record))
        section_rows = _all_rows(strips, route, record) if strips else []
        details["events"] = adapters.vsm_events(samples, section_rows)
        details["sample_gaps"] = [adapters.fields(row, ("id", "alpha_deg", "support", "failure_reason", "coverage"))
                                  for row in samples if row["support"] != "available"]
    except EvidenceError as error:
        gap = dict(status="unresolved", reason="saved_sweep_evidence_unavailable")
        details.update(events=dict(local=gap, wing=gap), artifact_error=str(error))
    return details


def _diagnostics(catalog, route, record, *, case_id=None, limit=DEFAULT_PAGE, cursor=None):
    if case_id is not None:
        selected = _get(catalog.get("cases", []), "case_id", case_id)
    else:
        selected = {}
    diagnostics = dict(catalog.get("diagnostics", {}))
    if low_speed := _low_speed_detail(catalog, route, record, case_id):
        diagnostics["low_speed"] = low_speed
    attempts = diagnostics.get("attempts", [])
    if isinstance(attempts, dict):
        attempts = [dict(value, task_id=key) for key, value in attempts.items()]
    if case_id is not None:
        task_ids = {task for row in selected.get("observations", []) for task in row.get("task_ids", [])}
        attempts = [attempt for attempt in attempts if attempt.get("case_id") == case_id
                    or attempt.get("id", attempt.get("task_id")) in task_ids]
    attempts, total, next_cursor = _page(attempts, limit, cursor, _scope(catalog, "attempts", case_id))
    inventory = _inventory(catalog, case_id=case_id, limit=limit)
    return dict(run=catalog["run"], case_id=case_id, attempts=attempts, total_attempts=total, next_cursor=next_cursor,
                diagnostics={key: value for key, value in diagnostics.items() if key != "attempts"},
                warnings=inventory["warnings"], gaps=inventory["gaps"],
                catalog_counts=inventory["counts"])


def _raw(design, catalog, route, record, *, case_id, artifact_id, offset=0, length=store.MAX_RAW_READ):
    if type(offset) is not int or offset < 0 or type(length) is not int or not 1 <= length <= store.MAX_RAW_READ:
        raise EvidenceError("Invalid raw artifact range")
    _get(catalog.get("cases", []), "case_id", case_id)
    descriptor = _get([item for item in catalog.get("raw_artifacts", []) if item["case_id"] == case_id],
                      "artifact_id", artifact_id)
    if record.get("schema") == store.SCHEMA:
        result = store._read_raw_excerpt(record, case_id, artifact_id, offset=offset, length=length)
    elif "part" in descriptor:
        raw = adapters.mission_raw(route, record, descriptor)
        if offset > len(raw):
            raise EvidenceError("Invalid raw artifact offset")
        stop = min(offset + length, len(raw))
        result = dict(descriptor, stored_bytes=len(raw), offset=offset,
                      next_offset=stop if stop < len(raw) else None, data=raw[offset:stop])
    elif catalog["run"].get("archive"):
        from .fw_results_archive import read_archive_raw

        try:
            result = read_archive_raw(Path(design), catalog["run"]["run_id"], case_id, artifact_id,
                                      offset=offset, length=length)
        except (OSError, ValueError) as error:
            raise EvidenceError(str(error)) from error
    else:
        raise EvidenceError("Raw reads are unavailable for this saved format")
    return {**result, "data": b64encode(result["data"]).decode("ascii"),
            "encoding": "base64", "content_type": result.get("content_type", "application/octet-stream"),
            "run_id": catalog["run"]["run_id"]}


def _compare(design, catalog, route, record, *, case_id, evidence_id, other_case_id, other_evidence_id,
             other_run_id=None, center_half_width_m=None, basis="fixed_angle", bin_edges_m=None):
    from .fw_results_archive import compare_distributions

    if other_run_id is None or other_run_id == catalog["run"]["run_id"]:
        other, other_route, other_record = catalog, route, record
    else:
        other, other_route, other_record = _load(design, other_run_id)
    first = _get(catalog["series"], "evidence_id", evidence_id)
    second = _get(other["series"], "evidence_id", other_evidence_id)
    if first["case_id"] != case_id or second["case_id"] != other_case_id:
        raise EvidenceError("Comparison evidence does not belong to the specified case")
    case_a = _get(catalog["cases"], "case_id", case_id)
    case_b = _get(other["cases"], "case_id", other_case_id)
    options = dict(basis=basis, bin_edges_m=bin_edges_m)
    if center_half_width_m is not None:
        options["center_half_width_m"] = center_half_width_m
    case_a, rows_a, meta_a = adapters.native_comparison(case_a, first, _all_rows(first, route, record), record)
    case_b, rows_b, meta_b = adapters.native_comparison(
        case_b, second, _all_rows(second, other_route, other_record), other_record)
    result = compare_distributions(
        case_a, {**_public_series(first), **meta_a, "rows": rows_a},
        case_b, {**_public_series(second), **meta_b, "rows": rows_b}, **options)
    for meta in (meta_a, meta_b):
        if gap := meta.get("comparison_gap"):
            if gap not in result["gaps"]:
                result["gaps"].append(gap)
    return dict(result, run_id=catalog["run"]["run_id"], other_run_id=other["run"]["run_id"],
                case_id=case_id, other_case_id=other_case_id, evidence_id=evidence_id,
                other_evidence_id=other_evidence_id)


def _operating_point(catalog, route, record, case_id):
    case = _get(catalog.get("cases", []), "case_id", case_id)
    bindings_gaps = []
    if catalog["run"]["kind"] == "mission":
        case, bindings_gaps = adapters.mission_point(record, route, case)
    gaps = [row for row in catalog.get("gaps", []) if row.get("case_id") == case_id]
    known = {row.get("quantity") for row in gaps}
    gaps.extend(row for row in bindings_gaps if row["quantity"] not in known)
    linked = _linked_evidence(case)
    return dict(run=catalog["run"], case=case, gaps=gaps,
                evidence_ids=[row["evidence_id"] for row in catalog.get("series", [])
                              if not bindings_gaps and (row["case_id"] == case_id or row["evidence_id"] in linked)])


def _operating_point_read(design, catalog, route, record, *, case_id, other_run_id=None, other_case_id=None):
    view = _operating_point(catalog, route, record, case_id)
    if other_run_id is None:
        if other_case_id is not None:
            raise EvidenceError("Supply the saved parent run with its case ID")
        return view

    from .fw_variant_comparison import compare_variant_point, parent_result_sha256

    other_case = case_id if other_case_id is None else other_case_id
    parent_catalog, parent_record, parent_view = None, {}, {}
    digest = parent_result_sha256(record)
    gap = None
    if catalog["run"].get("parent_run_id") != other_run_id or other_run_id == route.name:
        gap = "requested_run_is_not_the_saved_parent"
    elif digest is None:
        gap = "missing_parent_result_binding"
    else:
        try:
            parent_route = adapters.run_directory(design, other_run_id)
            path, parent_record = _read_index(parent_route, expected_sha256=digest)
            if path is None:
                raise EvidenceError("The bound parent index is unavailable")
            parent_catalog = _catalog(parent_route, path, parent_record)
        except EvidenceError:
            gap = "parent_result_unverified"
        else:
            if any(row.get("case_id") == other_case for row in parent_catalog["cases"]):
                try:
                    parent_view = _operating_point(parent_catalog, parent_route, parent_record, other_case)
                except EvidenceError:
                    gap = "parent_case_unverified"
    view["comparison"] = compare_variant_point(
        view, catalog, record, parent_view, parent_catalog, parent_record,
        baseline_run_id=other_run_id, baseline_case_id=other_case, binding_gap=gap,
    )
    return view


def inspect_saved(design: Path, run_id: str, action: str, **kwargs) -> dict:
    """Dispatch a bounded read scoped to one saved design, without invoking any solver."""
    catalog, route, record = _load(design, run_id)
    if action == "list_results":
        return _inventory(catalog, **kwargs)
    if action == "get_design_geometry":
        return adapters.geometry_view(catalog, route, record, **kwargs)
    if action == "get_spanwise_data":
        return _data(catalog, route, record, **kwargs)
    if action == "get_operating_point":
        return _operating_point_read(design, catalog, route, record, **kwargs)
    if action == "get_solver_diagnostics":
        return _diagnostics(catalog, route, record, **kwargs)
    if action == "get_plot":
        return _get_plot(catalog, route, record, **kwargs)
    if action == "get_raw_solver_output":
        return _raw(design, catalog, route, record, **kwargs)
    if action == "compare_distributions":
        return _compare(design, catalog, route, record, **kwargs)
    raise EvidenceError(f"Unknown saved result action: {action!r}")


def compact_evidence(design, run_id, *, saved=None):
    """Return evidence references alongside the existing compact compute summaries."""
    if saved is None:
        catalog, _, _ = _load(design, run_id)
    else:
        route = adapters.run_directory(design, run_id)
        catalog = _catalog(route, route / "result.json", saved)
    inventory = _inventory(catalog, limit=12)
    inventory["cases"] = [adapters.fields(row, ("case_id", "support", "state", "status", "execution", "reason", "shared_from"))
                          for row in inventory["cases"]]
    summary = inventory.pop("summary")
    inventory["summary"] = adapters.fields(summary, ("mission", "cruise_stability", "low_speed", "flow5"))
    inventory["next_read"] = "list_results"
    return inventory
