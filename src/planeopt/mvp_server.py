"""Local MCP access to immutable candidate evaluations and matched comparisons."""

import argparse
import base64
import io
import json
import os
import re
import shutil
import sys
from concurrent.futures import Future
from contextlib import contextmanager
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path
from threading import Event
from time import perf_counter, time
from typing import Any, Literal
from tempfile import TemporaryDirectory, gettempdir
from uuid import uuid4

from jinja2 import Environment, PackageLoader, select_autoescape

from . import fingerprint
from .mvp_runtime import ComputeSettings, EvaluationCancelled, EvaluationRuntime, active_runtime, stage as runtime_stage
from .propulsion import PROPS_DIR_ENV


SUMMARY_FIELDS = ("run_id", "revision", "export_mode", "finalist_match", "not_checked", "prediction_lb",
                  "prediction_disagrees_by_factor_of_two",
                  "geometry_fidelity", "catalog_mass_differences", "departure", "primary_measure")
ROW_FIELDS = ("status", "reason", "units", "margin", "expected_margin", "case", "variation", "speed_basis", "type",
              "criteria")
SCREEN_FIELDS = ("status", "value", "limit", "units", "reason")
PAYLOAD_FIELDS = ("status", "reason", "expected_lb", "low_lb", "high_lb", "non_monotonic_scan", "failing_interval",
                  "failing_must", "unassessed_sample")
LIGHT_EXPORT = ("Light export. The recommended CG, masses and inertia use the spar length that WingBuilder estimated from "
                "sampled sections, and W8, W9 and skin fidelity await a full CAD export")
# A server holds a lock on this file in its input snapshot, so that another server can tell an abandoned one.
SNAPSHOT_PREFIX = "planeopt-inputs-"
SNAPSHOT_LOCK = "owner.lock"
# A younger snapshot is kept even without a lock. Its server may not have locked it yet.
SNAPSHOT_MINIMUM_AGE_SECONDS = 3600


def child(directory: Path, name: str) -> Path:
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}", name):
        raise ValueError(f"Expected a single revision, design or run name, got {name!r}")
    path = directory / name
    if path.resolve().parent != directory.resolve():
        raise ValueError(f"Path leaves its directory: {name!r}")
    return path


def _try_lock(file):
    """Lock an open file until it is closed or its process ends. Return False if another holder has the lock."""
    try:
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


@contextmanager
def input_snapshot():
    """Give the folder for one evaluation's frozen inputs, locked against other servers while it is in use."""
    with (TemporaryDirectory(prefix=SNAPSHOT_PREFIX, ignore_cleanup_errors=True) as tmp,
          open(Path(tmp, SNAPSHOT_LOCK), "xb") as lock):
        # Where the temporary folder has no locks, no server can take this one either, and the snapshot is kept.
        _try_lock(lock)
        # The lock stays outside the inputs, which the run record copies.
        yield Path(tmp, "inputs")


def remove_abandoned_snapshots():
    """Remove the input snapshots of servers that were killed before they could.

    The owner's lock ends with its process and is visible from every container
    that shares the temporary folder. Process IDs are not. A snapshot is kept
    while its lock is held, or if it has none or is recent.
    """
    for folder in Path(gettempdir()).glob(f"{SNAPSHOT_PREFIX}*"):
        try:
            if time() - folder.stat().st_mtime < SNAPSHOT_MINIMUM_AGE_SECONDS:
                continue
            with open(folder / SNAPSHOT_LOCK, "rb") as lock:
                abandoned = _try_lock(lock)
        except OSError:
            continue
        # Windows cannot delete an open file. An owner locks its snapshot only once, so nobody takes it up again.
        if abandoned:
            shutil.rmtree(folder, ignore_errors=True)


def save_run(design, record, prefix, html=None, inputs=None, check=lambda: None, *, run_id=None):
    """Save a complete run folder at once. `check` raises if the run must not be published."""
    runs = design / "runs"
    if runs.resolve().parent != design.resolve():
        raise ValueError("Run directory leaves the design folder")
    runs.mkdir(exist_ok=True)
    run_id = run_id or prefix + "-" + uuid4().hex
    record = {**record, "run_id": run_id, "created_at": datetime.now(timezone.utc).isoformat()}
    if html is not None:
        record["html"] = str(runs / run_id / "comparison.html")
    with TemporaryDirectory(dir=runs) as tmp:
        stage = Path(tmp) / "run"
        stage.mkdir()
        with runtime_stage("report_preparation"):
            if html is not None:
                (stage / "comparison.html").write_text(html, encoding="utf-8")
            if inputs is not None:
                shutil.copytree(inputs, stage / "inputs")
            payload = json.dumps(record, indent=2, allow_nan=False)
        runtime = active_runtime()
        if runtime:
            record["runtime"] = runtime.report()
            metrics = json.dumps(record["runtime"], indent=2, allow_nan=False).replace("\n", "\n  ")
            payload = payload.removesuffix("\n}") + ',\n  "runtime": ' + metrics + "\n}"
        (stage / "result.json").write_text(payload + "\n", encoding="utf-8")
        # The rename publishes the complete run. Nothing of a cancelled or failed run stays.
        if runtime:
            runtime.check()
        check()
        stage.rename(runs / run_id)
    return record


def evidence_plot(record, kind):
    from matplotlib.figure import Figure

    rows = record.get("plots", {}).get(kind, [])
    if kind == "density_altitude" and not any(
        p.get(k) is not None for p in rows for k in ("payload_lb", "takeoff_mass_lb")
    ):
        return None
    if not rows:
        return None
    fig = Figure(figsize=(4.8, 2.6), layout="constrained")
    ax = fig.subplots()
    if kind == "planform":
        for surface in rows:
            ax.plot(surface["y_m"], surface["x_m"], label=surface["surface"])
        ax.set_aspect("equal")
        ax.invert_yaxis()
        ax.set(xlabel="Span station (m)", ylabel="Aft of datum (m)")
    elif kind == "density_altitude":
        runway, all_musts = [], []
        for row in rows:
            payload = row.get("payload", {})
            runway_only = payload.get("runway_only")
            if runway_only is None:
                checks = payload.get("flight_checks")
                runway_only = checks == ["R3"] if checks is not None else "design day" not in row.get("markers", [])
            if runway_only:
                runway.append(row)
            else:
                all_musts.append(row)
                runway.append({"da_ft": row["da_ft"], "payload_lb": None})
        for points, field, style, label in (
            (runway, "payload_lb", ".-", "Runway and weight-cap payload"),
            (all_musts, "payload_lb", "D", "Design-day P1 (all musts)"),
            (rows, "takeoff_mass_lb", ".-", "Runway-limited all-up mass"),
        ):
            if any(point.get(field) is not None for point in points):
                ax.plot([point["da_ft"] for point in points], [point.get(field) for point in points], style, label=label)
        ax.set(xlabel="Density altitude (ft)", ylabel="Payload / all-up mass (lb)")
    else:
        for field, label in [("cl", "Section lift"), ("cl_max", "Section maximum")]:
            ax.plot([p["y_m"] for p in rows], [p[field] for p in rows], label=label)
        ax.set(xlabel="Span station (m)", ylabel="Section lift coefficient")
    ax.legend(fontsize=8)
    ax.grid(alpha=.2)
    data = io.BytesIO()
    fig.savefig(data, format="png", dpi=110)
    return base64.b64encode(data.getvalue()).decode("ascii")


def payload_pair(first, second):
    """Compare reported ranges and identify order changes at shared input settings."""
    names = [first["revision"], second["revision"]]
    a, b = first["payload"], second["payload"]
    result = dict(revisions=names, winner=None, reversals=[])
    if any(p.get("status") != "bounded" or any(p.get(k) is None for k in
           ("low_lb", "expected_lb", "high_lb")) for p in (a, b)):
        return dict(result, status="cannot assess", reason="A complete feasible payload range is missing")
    if a["low_lb"] > b["high_lb"] or b["low_lb"] > a["high_lb"]:
        winner = names[0] if a["low_lb"] > b["high_lb"] else names[1]
        return dict(result, status="ordered", winner=winner, reason=f"{winner} carries more throughout the reported ranges")
    def edges(payload):
        return {(v["variation"]["input"], v["variation"]["level"]): v
                for v in payload.get("extremes", []) if v.get("payload_lb") is not None}
    left, right = edges(a), edges(b)
    for key in sorted(left.keys() & right.keys()):
        x, y = left[key], right[key]
        if (a["expected_lb"] - b["expected_lb"]) * (x["payload_lb"] - y["payload_lb"]) < 0:
            result["reversals"].append(dict(input=key[0], level=key[1],
                values=[x["variation"]["value"], y["variation"]["value"]],
                payloads_lb=[x["payload_lb"], y["payload_lb"]]))
    return dict(result, status="overlap", reason="The reported payload ranges overlap")



def stall_speed_pair(first, second):
    """Compare complete stall-speed ranges for two candidates with confirmed musts."""
    revisions = [first["revision"], second["revision"]]
    a, b = first["primary_measure"], second["primary_measure"]
    result = dict(revisions=revisions, winner=None, reversals=[])
    if any(p["eligibility"] != "eligible" for p in (a, b)):
        return dict(result, status="cannot assess", reason="Both candidates need confirmed eligibility")
    if any(p.get(k) is None for p in (a, b) for k in ("low", "expected", "high")):
        return dict(result, status="cannot assess", reason="A complete stall-speed range is missing")
    result["expected_order"] = None
    if a["expected"] != b["expected"]:
        result["expected_order"] = revisions if a["expected"] < b["expected"] else revisions[::-1]
    if a["high"] < b["low"] or b["high"] < a["low"]:
        winner = revisions[0] if a["high"] < b["low"] else revisions[1]
        return dict(result, status="ordered", winner=winner,
                    reason=f"{winner} stalls at a lower speed throughout its reported range")
    return dict(result, status="overlap", reason="The reported stall-speed ranges overlap")


def condition_differences(first, second, prefix=""):
    """Name the settings that differ between two records' comparison conditions."""
    missing = object()
    names = []
    for key in dict.fromkeys((*first, *second)):
        a, b = first.get(key, missing), second.get(key, missing)
        if isinstance(a, dict) and isinstance(b, dict):
            names += condition_differences(a, b, f"{prefix}{key}.")
        elif a != b:
            names.append(f"{prefix}{key}")
    return names


def held_summary(hold):
    """Count each check's operating points past the propeller data, with the largest distances."""
    return dict(policy=hold["policy"], checks={key: dict(
        points=len(points), statuses=sorted({point["status"] for point in points}),
        **{f"{name}_max": max((point[name] for point in points if point.get(name) is not None), default=None)
           for name in ("rpm_beyond_data", "re_beyond_data", "j_beyond_data")},
    ) for key, points in hold["checks"].items()})


def cross_check_note(record):
    """State what came of the lifting-line pitch cross-check. None outside a flying-wing study.

    The outcome is read from the record's trims, so it also describes a record saved before the setting existed.
    """
    from .mvp_fw_study import pitch_cross_check_outcome

    if record.get("departure") != "hand_launch":
        return None
    setting = record.get("pitch_cross_check") or dict(
        requested=None, effective=None, reason="Saved before this setting existed")
    return {**setting, **pitch_cross_check_outcome(record.get("flight_evidence") or {}, setting["effective"])}


def candidate_notes(records):
    """Describe each candidate's export and the gaps that qualify its numbers.

    Gaps that every candidate shares are returned once, apart from the candidates.
    """
    gaps = [record.get("not_checked") or [] for record in records]
    shared = [gap for gap in dict.fromkeys(gaps[0]) if all(gap in others for others in gaps[1:])]
    notes = []
    for record, own in zip(records, gaps, strict=True):
        note = dict(revision=record["revision"], evaluation_id=record["run_id"], export_mode=record.get("export_mode"))
        if note["export_mode"] == "light":
            note["export_note"] = LIGHT_EXPORT
        if match := record.get("finalist_match"):
            note["finalist_match"] = {key: match[key] for key in ("status", "reason", "light_revision") if key in match}
        if cross_check := cross_check_note(record):
            note["pitch_cross_check"] = cross_check
        note["not_checked"] = [gap for gap in own if gap not in shared]
        if hold := (record.get("tracked") or {}).get("propeller_table_hold"):
            note["propeller_table_hold"] = held_summary(hold)
        notes.append(note)
    return notes, shared


def launch_screens(row):
    """Return a hand-launch row's screens by flight day, or an empty dict for any other row."""
    return {case["case"]: {name: {key: screen.get(key) for key in SCREEN_FIELDS}
                           for name, screen in case["screens"].items()}
            # A bundled requirement nests its verdicts under checks, where W8 keeps plain booleans.
            for verdict in (row, *(row.get("checks") or {}).values()) if isinstance(verdict, dict)
            for case in verdict.get("cases") or () if "screens" in case}


def compare(design, run_ids, check=lambda: None):
    """Compare saved runs at matched conditions. `check` raises to stop a cancelled comparison."""
    from .mvp_study import KG_PER_LB

    if len(set(run_ids)) != len(run_ids) or len(run_ids) < 2:
        raise ValueError("Select at least two distinct evaluation runs")
    runs = design / "runs"
    if runs.resolve().parent != design.resolve():
        raise ValueError("Run directory leaves the design folder")
    records = []
    for run_id in run_ids:
        check()
        run = child(runs, run_id)
        path = run / "result.json"
        if not path.is_file() or path.resolve().parent != run.resolve():
            raise ValueError(f"Missing evaluation {run_id}")
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["kind"] != "evaluation" or data["run_id"] != run_id:
            raise ValueError(f"Expected an evaluation at {run_id}")
        records.append(data)
    if len({r["revision"] for r in records}) != len(records):
        raise ValueError("Select at least two candidate revisions")
    def conditions(record):
        # Older SAE runs did not record hand-launch-only study options.
        settings = record["comparison_conditions"]
        if record.get("departure") == "hand_launch" or "study_speeds" not in settings:
            return settings
        speeds = {k: v for k, v in settings["study_speeds"].items()
                  if k not in {"avl_command", "full_roll_deg"}}
        return {**settings, "study_speeds": speeds}

    differing = dict.fromkeys(name for r in records[1:]
                              for name in condition_differences(conditions(records[0]), conditions(r)))
    if differing:
        raise ValueError("Flight cases, model settings or requirements differ between evaluations: "
                         + ", ".join(differing))
    rows = {
        key: [r["requirements"][key] for r in records]
        for key in records[0]["requirements"]
    }
    result = dict(kind="comparison", evaluation_ids=run_ids,
                  revisions=[r["revision"] for r in records],
                  comparison_conditions=records[0]["comparison_conditions"], requirements=rows)
    result["candidates"], result["not_checked"] = candidate_notes(records)
    pairs = list(combinations(records, 2))
    if records[0].get("departure") == "hand_launch":
        measures = [r.get("primary_measure") for r in records]
        result["primary_measures"] = measures
        result["primary_comparisons"] = [stall_speed_pair(a, b) for a, b in pairs] if all(measures) else []
    else:
        result["payload_comparisons"] = [payload_pair(a, b) for a, b in pairs]
        result["payloads"] = [r["payload"] for r in records]
    library_blockers = {
        key: [(r.get("library_checks") or {}).get(key, {"status": "Unavailable"}) for r in records]
        for key in dict.fromkeys(key for r in records for key in r.get("library_checks") or {}
                                 if key in (r.get("recommended_cg") or {}).get("flight_release_blockers", [])
                                 and key != "finalist_match")  # The export row shows it.
    }
    env = Environment(loader=PackageLoader("planeopt", "report/templates"),
                      autoescape=select_autoescape(["html"]))
    plots = {}
    for kind in ("planform", "density_altitude", "section_lift"):
        plots[kind] = []
        for record in records:
            check()
            plots[kind].append(evidence_plot(record, kind))
    html = env.get_template("mvp_comparison.html").render(
        result=result, records=records, plots=plots, kg_per_lb=KG_PER_LB, library_blockers=library_blockers,
        launch_screens=launch_screens,
    )
    return save_run(design, result, "comparison", html, check=check)


def short_row(row):
    short = {key: row[key] for key in ROW_FIELDS if key in row}
    if screens := launch_screens(row):
        short["screens"] = screens
    return short


def short_rows(rows):
    return {key: short_row(row) for key, row in rows.items()}


def payload_summary(payload):
    return {**{k: payload.get(k) for k in PAYLOAD_FIELDS}, "scan_issues": payload.get("scan_issues", [])}


def timing_summary(runtime):
    """Total the recorded stages by name and keep the largest by their own time."""
    totals = {}
    for row in runtime["stages"]:
        total = totals.setdefault(row["stage"], dict(stage=row["stage"], calls=0, exclusive_seconds=0.))
        total["calls"] += row["calls"]
        total["exclusive_seconds"] += row["exclusive_seconds"]
    largest = sorted(totals.values(), key=lambda total: -total["exclusive_seconds"])[:10]
    return {**{k: runtime[k] for k in ("setting", "effective_cpu_limit", "peak_concurrent_workers", "wall_seconds")},
            "largest_stages": [{**total, "exclusive_seconds": round(total["exclusive_seconds"], 3)}
                               for total in largest]}


def evaluation_summary(record, result_path):
    """Return the verdicts an agent acts on. Per-state evidence stays in result.json."""
    summary = {k: record[k] for k in SUMMARY_FIELDS if k in record}
    summary["result"] = str(result_path)
    from .fw_successor_flow_view import flow5_overview
    from .fw_successor_stability_view import cruise_stability_overview
    if stability := cruise_stability_overview(record):
        summary["cruise_stability"] = stability
    if flow5 := flow5_overview(record):
        summary["flow5"] = flow5
    if cross_check := cross_check_note(record):
        summary["pitch_cross_check"] = cross_check
    if "runtime" in record:
        summary["runtime"] = timing_summary(record["runtime"])
    if "recommended_cg" in record:
        summary["recommended_cg"] = {k: v for k, v in record["recommended_cg"].items()
                                     if k not in {"cruise_trim_cases_deg", "pack_cg_domain"}}
    if "tracked" in record:
        summary["tracked"] = {k: v for k, v in record["tracked"].items() if k != "ll_elevon_roll"}
    if "library_checks" in record:
        summary["library_checks"] = short_rows(record["library_checks"])
    if "payload" in record:
        summary["payload"] = payload_summary(record["payload"])
    summary["requirements"] = short_rows(record["requirements"])
    for key, row in record["requirements"].items():
        if screen := row.get("section_spar_screen"):
            summary["requirements"][key]["section_spar_screen"] = {
                **screen["screening"],
                "halves": {side: half["screening"] for side, half in screen["halves"].items()},
            }
        if "section_piece_screen" in row:
            summary["requirements"][key].update({field: row[field] for field in (
                "section_piece_screen", "segments_per_half", "projected_span_m", "projected_span_basis",
            )})
    return summary


def mission_stability_summary(design, run_id):
    """Read saved stability and flow5 evidence under the owning design."""
    from .fw_results import saved_mission_overview

    return saved_mission_overview(design, run_id)


def comparison_summary(record, result_path):
    """Return short requirement rows in revision order, the measures and the saved files' paths."""
    summary = {k: record[k] for k in ("run_id", "evaluation_ids", "revisions", "candidates", "not_checked",
                                      "primary_measures", "primary_comparisons", "payload_comparisons", "html")
               if k in record}
    summary["result"] = str(result_path)
    if "payloads" in record:
        summary["payloads"] = [payload_summary(payload) for payload in record["payloads"]]
    summary["requirements"] = {key: [short_row(row) for row in rows] for key, rows in record["requirements"].items()}
    return summary


def snapshot_inputs(design, revision, catalog, destination, light_revision=None, *, recheck=None):
    """Freeze the bytes before evaluation so reported inputs can be replayed.

    A full flying-wing export also needs the light revision it finalises, and the
    other light revisions' manifests, which decide whether its match is verified.
    """
    from .mvp_candidate import candidate_input_names, has_candidate, local_bytes
    from .mvp_fw_finalist import NO_LIGHT_REVISION, light_manifests

    def stamp(path):
        try:
            info = path.stat()
        except FileNotFoundError:
            return None
        return (path.resolve(), info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)

    def read(folder, name):
        path = folder / name
        observed[path] = stamp(path)
        return local_bytes(folder, name)

    def freeze(name, extra=()):
        """Copy a revision's manifest and the files it names. Return the manifest, or None for the pending revision."""
        source = child(geometry, name)
        observed[source] = stamp(source)
        frozen = local / "geometry" / name
        frozen.mkdir(parents=True)
        if not has_candidate(source):
            return None
        manifest_bytes = read(source, "candidate.json")
        manifest = json.loads(manifest_bytes)
        if not isinstance(manifest, dict):
            raise ValueError("Candidate manifest must be an object")
        (frozen / "candidate.json").write_bytes(manifest_bytes)
        names = candidate_input_names(manifest) - {"candidate.json"}
        names.update(name for name in extra if (source / name).is_file())
        if manifest.get("tail_type") != "none":
            names.update(name for name in ("wing.step", "tail.step", "spar.json", "spar-result.json")
                         if (source / name).is_file())
        for name in sorted(names):
            try:
                data = read(source, name)
            except FileNotFoundError as error:
                raise ValueError(f"Candidate advertises missing artifact {name}") from error
            (frozen / name).write_bytes(data)
        return manifest

    local = destination / "designs" / design.name
    geometry = design / "geometry"
    if geometry.resolve().parent != design.resolve():
        raise ValueError("Geometry directory leaves the design")
    observed = {catalog: stamp(catalog)}
    finalises = light_revision not in (None, NO_LIGHT_REVISION, revision)
    local.mkdir(parents=True)
    for name in ("intent.yaml", "workbook.xlsx"):
        (local / name).write_bytes(read(design, name))
    # A full manifest does not list its separate controls file, which the match compares.
    manifest = freeze(revision, ("controls.json",) if finalises else ())
    if manifest and manifest.get("tail_type") == "none" and manifest.get("export_mode") != "light":
        if finalises:
            freeze(light_revision)
        for name in light_manifests(geometry):
            if not finalises or name != light_revision:
                folder = local / "geometry" / name
                folder.mkdir()
                (folder / "candidate.json").write_bytes(read(geometry / name, "candidate.json"))
    parts = destination / "catalog"
    parts.mkdir()
    for path in catalog.glob("*.json"):
        (parts / path.name).write_bytes(read(catalog, path.name))
    def verify(phase):
        for path, original in observed.items():
            if stamp(path) != original:
                raise ValueError(f"Evaluation input changed {phase}: {path.name}")

    verify("during snapshot")
    if recheck is not None:
        recheck(lambda: verify("after snapshot"))
    return local, parts


async def run_in_thread(work, stop=lambda: None, *, mark_cancelled=lambda: None):
    """Run a tool's work in a thread, so that the server keeps answering its client.

    On cancellation, `mark_cancelled` signals the work before the stop thread
    starts. It must be nonblocking and safe to call more than once. The stop
    thread calls `stop` until the work ends. Cancellation waits for that cleanup,
    and work that was cancelled before it could start never runs.
    """
    import anyio

    await anyio.lowlevel.checkpoint_if_cancelled()

    started, outcome, ended = Future(), Future(), Event()

    def run():
        if not started.set_running_or_notify_cancel():
            return
        try:
            outcome.set_result(work())
        except EvaluationCancelled:
            outcome.cancel()
        except BaseException as error:
            outcome.set_exception(error)
        finally:
            ended.set()

    def stop_until_ended():
        try:
            while not ended.is_set():
                stop()
                ended.wait(.1)
        finally:
            ended.wait()

    async def stop_when_cancelled():
        try:
            await anyio.sleep_forever()
        finally:
            if not started.cancel() and not ended.is_set():
                mark_cancelled()
                with anyio.CancelScope(shield=True):
                    # Stopping must work even if the work thread holds the last default token.
                    await anyio.to_thread.run_sync(stop_until_ended, limiter=anyio.CapacityLimiter(1))

    async with anyio.create_task_group() as tasks:
        tasks.start_soon(stop_when_cancelled)
        try:
            await anyio.to_thread.run_sync(run, abandon_on_cancel=True)
        except anyio.get_cancelled_exc_class():
            mark_cancelled()
            raise
        finally:
            # Cancel work that has yet to start. Otherwise the stop task waits for
            # the actual thread to finish before the task group can exit.
            started.cancel()
            tasks.cancel_scope.cancel()
    await anyio.lowlevel.checkpoint_if_cancelled()
    return outcome.result()


def server(designs_root: Path, catalog_dir: Path, compute: ComputeSettings | None = None, *, routine_settings=None):
    import anyio
    from mcp.server.fastmcp import Context, FastMCP
    from mcp.types import ImageContent, TextContent, ToolAnnotations
    from pydantic import BaseModel, ConfigDict, StrictBool, StrictFloat, StrictInt
    from .mvp_evaluate import evaluate
    from .mvp_screen_service import investigate_request, run_screen_request, screen_design_request, screen_record

    if os.environ.get(PROPS_DIR_ENV):
        # The model digest in each record covers the shipped tables only.
        raise ValueError(f"The study server does not accept {PROPS_DIR_ENV}, because its records could not show which "
                         "propeller tables they used. Unset it, or add the table to planeopt/data/props.")
    # Every evaluation must run the files this process started with.
    fingerprint._package_digest()
    root = designs_root.resolve(strict=True)
    remove_abandoned_snapshots()
    mcp = FastMCP("Aircraft design studies")
    settings = compute or ComputeSettings()
    evaluating, comparing = anyio.Lock(), anyio.Lock()

    class ScreenCompute(BaseModel):
        model_config = ConfigDict(extra="forbid")
        mode: Literal["all", "custom"] = "all"
        cpu_limit: StrictInt | None = None
        use_accelerators: StrictBool = True

        def to_settings(self):
            return ComputeSettings(**self.model_dump())

    def design_path(name):
        design = child(root, name)
        if not design.is_dir():
            raise ValueError(f"Unknown design folder {name!r} under {root}")
        return design

    @mcp.tool()
    async def evaluate_candidate(design_folder: str, candidate_revision: str,
                                 cases: list[str] | None = None, predicted_payload_lb: float | None = None,
                                 include_detail: bool = False,
                                 compute: ComputeSettings | None = None,
                                 light_revision: str | None = None,
                                 pitch_cross_check: Literal["auto", "on", "off"] = "auto") -> dict[str, Any]:
        """Save a revision evaluation. Omit cases for a complete run.

        For a full flying-wing export of a finalist, set light_revision to the
        light revision it finalises. The shared files and inputs are compared
        before any solver runs, and a mismatch refuses the evaluation. Without
        it the reply's finalist_match is 'not verified' while the design has
        light revisions, and the candidate cannot be eligible. Set it to 'none'
        only for a full export that was never searched light.

        pitch_cross_check sets whether the lifting line repeats a flying
        wing's AVL pitch trims as a comparison. No verdict reads it and it
        takes most of the solver time. 'auto' skips it for a light export and
        runs it for a full one. 'on' and 'off' override that. A wing without
        tip fins needs the lifting line for its verdicts, so it always runs.

        Omit compute for the server default. Mode 'all' allows all process
        CPUs. Use mode 'custom' with a positive cpu_limit to cap concurrency
        or use_accelerators=false to request CPU-only backends.

        Evaluations run one at a time. A second call waits for the first. A
        cancelled evaluation saves nothing, and neither does one whose case
        worker or AVL process was killed, crashed or hung.
        """
        design = design_path(design_folder)

        def work():
            fingerprint.require_unchanged_package()
            with runtime.scope(), input_snapshot() as snapshot:
                with runtime_stage("input_snapshot"):
                    local, parts = snapshot_inputs(design, candidate_revision, catalog_dir, snapshot,
                                                   light_revision)
                result = evaluate(local, candidate_revision, cases, predicted_payload_lb, parts, light_revision,
                                  pitch_cross_check)
                # The files can also change while the workers start.
                fingerprint.require_unchanged_package()
                return save_run(design, result, "evaluation", inputs=snapshot)

        # Each evaluation may use the whole CPU budget.
        async with evaluating:
            runtime = EvaluationRuntime(compute or settings)
            saved = await run_in_thread(work, runtime.cancel)
        response = saved if include_detail else evaluation_summary(
            saved, design / "runs" / saved["run_id"] / "result.json")
        if saved.get("departure") == "hand_launch":
            from .fw_results import compact_evidence

            response = dict(response, evidence=compact_evidence(design, saved["run_id"], saved=saved))
        return response

    @mcp.tool()
    async def verify_finalist_export(design_folder: str, light_revision: str, full_revision: str) -> dict[str, Any]:
        """Check whether a full export matches its light revision, without evaluating it.

        evaluate_candidate makes the same comparison when it is given light_revision.
        """
        from .mvp_candidate import content_hash, local_bytes
        from .mvp_fw_finalist import verify_finalist
        from .mvp_power import catalog_parts

        design = design_path(design_folder)
        geometry = child(design, "geometry")

        def work():
            workbook_sha256 = content_hash(local_bytes(design, "workbook.xlsx"))
            catalog_sha256 = content_hash(json.dumps(catalog_parts(catalog_dir), sort_keys=True).encode())
            return verify_finalist(child(geometry, light_revision), child(geometry, full_revision),
                                   workbook_sha256=workbook_sha256, catalog_sha256=catalog_sha256)

        return await run_in_thread(work)

    @mcp.tool()
    async def compare_candidates(design_folder: str, evaluation_ids: list[str]) -> dict[str, Any]:
        """Compare two or more evaluation run IDs at matched conditions and write static HTML."""
        design = design_path(design_folder)
        cancelled = Event()

        def check():
            if cancelled.is_set():
                raise EvaluationCancelled
        # Matplotlib draws the evidence plots and is not thread-safe.
        async with comparing:
            saved = await run_in_thread(lambda: compare(design, evaluation_ids, check), cancelled.set)
        return comparison_summary(saved, design / "runs" / saved["run_id"] / "result.json")

    @mcp.tool()
    async def screen_candidate_cg(design_folder: str, candidate_revision: str,
                                  compute: ScreenCompute | None = None,
                                  time_limit_s: StrictInt | StrictFloat | None = None,
                                  check_stall: StrictBool = False) -> dict[str, Any]:
        """Sample every installed CG at warm expected power-off cruise on a finned hand-launch light export.

        Set check_stall=true to calculate the matching prerequisite before interpreting the grid.
        The default leaves all station evidence conditional. time_limit_s is an optional total request
        budget, including the wait for the shared evaluation lock. The reply links to the saved evidence.
        """
        started = perf_counter()
        return await run_screen_request(design_path(design_folder), candidate_revision, catalog_dir, evaluating,
                                        compute.to_settings() if compute is not None else settings,
                                        kind="cg_screen", time_limit_s=time_limit_s,
                                        started=started, check_stall=check_stall)

    async def with_events(ctx, call):
        try:
            request = ctx.request_context
        except ValueError:
            # Direct FastMCP calls have no request context.
            return await call(None)
        meta = request.meta
        if meta is None or meta.progressToken is None:
            return await call(None)

        from collections import deque

        pending = deque()
        done = anyio.Event()

        async def deliver():
            while pending or not done.is_set():
                while pending:
                    row = pending.popleft()
                    await ctx.report_progress(row["sequence"], message=json.dumps(row, allow_nan=False))
                with anyio.move_on_after(.02):
                    await done.wait()

        failure = None
        async with anyio.create_task_group() as tasks:
            tasks.start_soon(deliver)
            try:
                result = await call(pending.append)
            except Exception as error:
                failure = error
            finally:
                done.set()
        if failure is not None:
            raise failure
        return result

    @mcp.tool()
    async def screen_design(design_folder: str, candidate_revision: str, ctx: Context,
                            compute: ScreenCompute | None = None,
                            time_limit_s: StrictInt | StrictFloat | None = None, compare_to: str | None = None,
                            engine: Literal["legacy", "fw-successor-m1", "fw-successor-routine-v1"] = "legacy",
                            configuration: str | None = None, preview: StrictBool = False,
                            mission_declaration: dict[str, Any] | None = None) -> dict[str, Any]:
        """Screen the initial development cases for a finned hand-launch light export.

        The default legacy engine supports its existing development roster and compare_to. Opt into
        fw-successor-m1 on Linux or WSL for one direct finned warm forward expected power-off AVL cruise trim.
        Use fw-successor-routine-v1 with stock-direct-v1 for the complete opt-in development routine.
        Operators can explicitly enable the experimental recovery configurations stock-direct-v2,
        stock-powered-v2, stock-roll-v2 and stock-reduced-v2. These are unqualified development methods.
        Set preview=true to validate the revision and see the same plan without solver work.
        The optional versioned mission declaration must identify the requested revision.
        time_limit_s includes the wait for the evaluation lock.
        """
        started = perf_counter()
        async def run(event):
            return await screen_design_request(
                design_path(design_folder), candidate_revision, catalog_dir, evaluating,
                compute.to_settings() if compute is not None else settings,
                engine=engine, time_limit_s=time_limit_s, started=started, compare_to=compare_to,
                configuration=configuration, preview=preview, mission_declaration=mission_declaration,
                routine_settings=routine_settings, server_compute=settings, event=event,
            )

        return await with_events(ctx, run)

    async def saved_read(design_folder, run_id, action, **kwargs):
        from .fw_results import inspect_saved

        design = design_path(design_folder)
        return await run_in_thread(lambda: inspect_saved(design, run_id, action, **kwargs))

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    async def list_results(design_folder: str, run_id: str, case_id: str | None = None,
                           quantity: str | None = None, support: str | None = None,
                           section: str | None = None, limit: int = 64,
                           cursor: str | None = None) -> dict[str, Any]:
        """List cases, warnings, datasets and plots from an immutable saved run. Page each section separately."""
        return await saved_read(design_folder, run_id, "list_results", case_id=case_id, quantity=quantity,
                                support=support, section=section, limit=limit, cursor=cursor)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    async def get_design_geometry(design_folder: str, run_id: str) -> dict[str, Any]:
        """Read the saved model, installation, controls and known edit mapping for this run's revision."""
        return await saved_read(design_folder, run_id, "get_design_geometry")

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False), structured_output=False)
    async def get_plot(design_folder: str, run_id: str, plot_id: str,
                       case_id: str | None = None, x: str | None = None,
                       y: str | None = None) -> list[TextContent | ImageContent]:
        """Render a saved series as a PNG with its conditions, warnings and underlying evidence IDs."""
        result = await saved_read(design_folder, run_id, "get_plot", plot_id=plot_id, case_id=case_id, x=x, y=y)
        data = result.pop("image_base64")
        return [TextContent(type="text", text=json.dumps(result, ensure_ascii=False)),
                ImageContent(type="image", mimeType=result["format"], data=data)]

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    async def get_spanwise_data(design_folder: str, run_id: str, evidence_id: str,
                                case_id: str | None = None, fields: list[str] | None = None,
                                limit: int = 64, cursor: str | None = None) -> dict[str, Any]:
        """Read exact rows from a saved series, optionally selecting fields and following a continuation."""
        return await saved_read(design_folder, run_id, "get_spanwise_data", evidence_id=evidence_id, case_id=case_id,
                                fields=fields, limit=limit, cursor=cursor)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    async def get_operating_point(design_folder: str, run_id: str, case_id: str,
                                  other_run_id: str | None = None,
                                  other_case_id: str | None = None) -> dict[str, Any]:
        """Read one saved case, optionally with supported point deltas from its verified parent run."""
        return await saved_read(design_folder, run_id, "get_operating_point", case_id=case_id,
                                other_run_id=other_run_id, other_case_id=other_case_id)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    async def get_solver_diagnostics(design_folder: str, run_id: str, case_id: str | None = None,
                                     limit: int = 64, cursor: str | None = None) -> dict[str, Any]:
        """Read saved attempts, coverage evidence, support gaps and numerical diagnostics."""
        return await saved_read(design_folder, run_id, "get_solver_diagnostics", case_id=case_id, limit=limit,
                                cursor=cursor)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    async def compare_distributions(design_folder: str, run_id: str, case_id: str, evidence_id: str,
                                    other_case_id: str, other_evidence_id: str, other_run_id: str | None = None,
                                    basis: Literal["fixed_angle", "matched_lift"] = "fixed_angle",
                                    center_half_width_m: float | None = None,
                                    bin_edges_m: list[float] | None = None) -> dict[str, Any]:
        """Compare saved force distributions on matched conditions, with coverage and closure."""
        return await saved_read(design_folder, run_id, "compare_distributions", case_id=case_id,
                                evidence_id=evidence_id, other_case_id=other_case_id,
                                other_evidence_id=other_evidence_id, other_run_id=other_run_id, basis=basis,
                                center_half_width_m=center_half_width_m, bin_edges_m=bin_edges_m)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    async def get_raw_solver_output(design_folder: str, run_id: str, case_id: str, artifact_id: str,
                                    offset: int = 0, length: int = 65536) -> dict[str, Any]:
        """Read a bounded base64 excerpt of a retained, checksum-verified solver artifact."""
        return await saved_read(design_folder, run_id, "get_raw_solver_output", case_id=case_id,
                                artifact_id=artifact_id, offset=offset, length=length)



    @mcp.tool()
    async def get_evaluation(design_folder: str, run_id: str) -> dict[str, Any]:
        """Read a saved legacy development or experimental successor record and its parent links."""
        return await run_in_thread(lambda: screen_record(design_path(design_folder), run_id))

    @mcp.tool()
    async def get_mission_stability(design_folder: str, run_id: str) -> dict[str, Any]:
        """Read saved W6 and W12 mission outcomes, flow5 diagnostics, and links where available."""
        return await run_in_thread(lambda: mission_stability_summary(design_path(design_folder), run_id))

    @mcp.tool()
    async def list_investigations(design_folder: str, run_id: str) -> dict[str, Any]:
        """Read the concrete follow-up IDs, case selections, dependencies and estimated work from a saved run."""
        record = await run_in_thread(lambda: screen_record(design_path(design_folder), run_id))
        return {key: record[key] for key in ("run_id", "revision", "engine", "investigations", "result")}

    @mcp.tool()
    async def investigate(design_folder: str, run_id: str, requests: list[Any], ctx: Context,
                          compute: ScreenCompute | None = None,
                          time_limit_s: StrictInt | StrictFloat | None = None,
                          engine: Literal["legacy", "fw-successor-m1", "fw-successor-routine-v1"] = "legacy",
                          configuration: str | None = None) -> dict[str, Any]:
        """Run the selected follow-ups under the same engine as the saved parent.

        Each request supplies an id and a nonempty cases list from list_investigations. Choose fw-successor-m1
        explicitly for its direct_cruise case. A child rebinds its prerequisites and cites its parent's evidence.
        time_limit_s covers queue time.
        """
        started = perf_counter()
        async def run(event):
            return await investigate_request(
                design_path(design_folder), run_id, requests, catalog_dir, evaluating,
                compute.to_settings() if compute is not None else settings,
                engine=engine, time_limit_s=time_limit_s, started=started, configuration=configuration,
                routine_settings=routine_settings, server_compute=settings, event=event,
            )

        return await with_events(ctx, run)

    return mcp


def main():
    import anyio
    from mcp.server.stdio import stdio_server
    from .fw_successor_routine_bindings import (
        ROUTINE_SCHEDULERS, STATIC_SCHEDULER, STOCK_AVL_SHA256, RoutineServerSettings,
    )

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--designs-root", type=Path, default=Path("designs"))
    parser.add_argument("--catalog", type=Path, default=Path("data/catalog"))
    parser.add_argument("--compute-mode", choices=("all", "custom"), default="all")
    parser.add_argument("--cpu-limit", type=int)
    parser.add_argument("--no-accelerators", action="store_true")
    parser.add_argument("--routine-avl", type=Path, help="Operator-reviewed stock AVL executable")
    parser.add_argument("--routine-avl-sha256", help="Expected SHA-256 for an operator-reviewed stock AVL")
    parser.add_argument("--routine-flow5", type=Path, help="Qualified flow5 worker")
    parser.add_argument("--routine-flow5-lib", type=Path, action="append", default=[],
                        help="One exact qualified flow5 library path (repeat for each library)")
    parser.add_argument("--routine-experiment", action="append", default=[], metavar="ID",
                        help="Enable an approved named experimental routine configuration (repeatable)")
    parser.add_argument("--routine-scheduler", choices=ROUTINE_SCHEDULERS, default=STATIC_SCHEDULER,
                        help="Operator-selected priority for the stock direct routine")
    args = parser.parse_args()
    try:
        compute = ComputeSettings(args.compute_mode, args.cpu_limit, not args.no_accelerators)
        routine_settings = RoutineServerSettings(args.routine_avl, args.routine_avl_sha256 or STOCK_AVL_SHA256,
                                                 args.routine_flow5, tuple(args.routine_flow5_lib),
                                                 experiments=tuple(args.routine_experiment),
                                                 scheduler=args.routine_scheduler)
    except ValueError as error:
        parser.error(str(error))

    # CAD readers can write native diagnostics to descriptor 1. Give MCP the
    # original pipe directly and route incidental stdout to diagnostics.
    # Child processes inherit descriptor 0, so read requests from a duplicate and
    # give descriptor 0 the null device. On Windows a spawned case worker that
    # inherits the request pipe blocks at start-up behind the server's pending read.
    sys.stdout.flush()
    with (os.fdopen(os.dup(sys.stdin.fileno()), "r", encoding="utf-8", errors="replace") as requests,
          os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8") as protocol):
        null = os.open(os.devnull, os.O_RDONLY)
        try:
            os.dup2(null, sys.stdin.fileno())
        finally:
            os.close(null)
        os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
        try:
            mcp = server(args.designs_root, args.catalog, compute, routine_settings=routine_settings)
        except (OSError, ValueError) as error:
            parser.error(str(error))

        async def serve():
            async with stdio_server(stdin=anyio.wrap_file(requests),
                                    stdout=anyio.wrap_file(protocol)) as (reader, writer):
                low_level = mcp._mcp_server
                await low_level.run(reader, writer, low_level.create_initialization_options())

        anyio.run(serve)


if __name__ == "__main__":
    main()
