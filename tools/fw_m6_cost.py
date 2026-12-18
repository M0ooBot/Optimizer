"""Audit M6 capture measurements and profile solver-free saved reads."""

import argparse
import base64
import builtins
from collections import Counter
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from importlib.metadata import version
import io
import json
from math import fsum, isfinite
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc
from unittest.mock import patch

import psutil

from planeopt import fw_results, fw_results_adapters, fw_successor_store as store
from tools.fw_successor_benchmark import ORDER, SAMPLE_S, SOURCE_AVL_SHA256, THREADS
from tools.fw_successor_benchmark_replay import check_run


REQUIRED_COUNTS = dict(requested_cases=1, scheduled_tasks=1, native_invocations=1,
                       operating_points=1, retries=0, lifting_line_attempts=0)
SOLVER_ENTRYPOINTS = {
    ("planeopt.fw_successor_service", "run_successor_request"),
    ("planeopt.fw_successor_avl", "run_fixed_avl"),
    ("planeopt.fw_successor_vsm", "run_vsm"),
    ("planeopt.fw_successor_mission", "run_mission"),
    ("planeopt.fw_successor_worker", "_solve"),
    ("planeopt.mvp_evaluate", "evaluate"),
    ("planeopt.mvp_evaluate", "_evaluate"),
}
LAUNCH_EVENTS = {"subprocess.Popen", "os.fork", "os.forkpty", "os.posix_spawn", "os.exec", "os.system"}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _sha(data):
    return sha256(data).hexdigest()


def _json(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


class SolverGuard:
    """Track compute entry points and block other process launches during reads."""

    def __init__(self):
        self.active = False
        self.solver_calls = []
        self.auxiliary_processes = []
        sys.addaudithook(self._audit)

    def _audit(self, event, args):
        if not self.active or event not in LAUNCH_EVENTS:
            return
        executable = Path(os.fsdecode(args[0])).name if event == "subprocess.Popen" else None
        if executable in ("fc-list", "fc-match"):
            self.auxiliary_processes.append(executable)
            return
        self.solver_calls.append(executable or event)
        raise RuntimeError("Unexpected process launch during an offline read")

    def _profile(self, frame, event, _):
        if event == "call":
            name = (frame.f_globals.get("__name__"), frame.f_code.co_name)
            if name in SOLVER_ENTRYPOINTS:
                self.solver_calls.append(".".join(name))
                raise RuntimeError("Unexpected solver entry point during an offline read")

    @contextmanager
    def track(self, *, profile=False):
        previous = sys.getprofile()
        self.active = True
        try:
            if profile:
                sys.setprofile(self._profile)
            yield
        finally:
            if profile:
                sys.setprofile(previous)
            self.active = False


class _CountedFile:
    def __init__(self, stream, counter, name):
        self.stream = stream
        self.counter = counter
        self.name = name

    def __enter__(self):
        self.stream.__enter__()
        return self

    def __exit__(self, *args):
        return self.stream.__exit__(*args)

    def read(self, *args):
        # Text indices use UTF-8. Keep the exact bytes returned by binary objects.
        data = self.stream.read(*args)
        self.counter[self.name] += len(data if isinstance(data, bytes) else data.encode("utf8"))
        return data

    def __getattr__(self, attr):
        return getattr(self.stream, attr)


@contextmanager
def _access(root):
    """Count opens and content bytes at the selected run's file boundaries."""
    accesses, byte_counts = Counter(), Counter()

    def wrap(original):
        def opened(file, *args, **kwargs):
            stream = original(file, *args, **kwargs)
            if isinstance(file, (str, bytes, os.PathLike)):
                path = Path(os.fsdecode(file))
                if path.is_absolute() and path.is_relative_to(root):
                    name = path.relative_to(root).as_posix()
                    accesses[name] += 1
                    return _CountedFile(stream, byte_counts, name)
            return stream
        return opened

    with patch.object(builtins, "open", wrap(builtins.open)), patch.object(io, "open", wrap(io.open)):
        yield accesses, byte_counts


def _read_probe(action, root, guard):
    # Keep allocation tracking and file accounting outside the latency samples.
    tracemalloc.start()
    try:
        with _access(root) as (opened, byte_counts), guard.track(profile=True):
            result = action()
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return result, dict(peak_python_allocated_bytes=peak, files_opened=dict(opened),
                        bytes_by_file=dict(byte_counts), content_bytes_read=sum(byte_counts.values()))


def _timed(action, guard):
    rss_before = psutil.Process().memory_info().rss
    with guard.track():
        started = perf_counter()
        result = action()
        duration = perf_counter() - started
    rss_after = psutil.Process().memory_info().rss
    return result, dict(elapsed_s=duration, rss_before_bytes=rss_before, rss_after_bytes=rss_after)


def _bytes(root, run):
    index = root / "result.json"
    refs = [page for case in run["cases"] for curve in case.get("curves", []) for page in curve["pages"]]
    refs.extend(run["raw_artifacts"])
    expected = {entry["sha256"]: entry["stored_bytes"] for entry in refs}
    actual = {entry.name: entry.stat().st_size for entry in (root / "objects").iterdir() if entry.is_file()}
    _require(actual == expected, f"Object inventory differs from its index in {run['run_id']}")
    inputs = [item for item in (root / "inputs").rglob("*") if item.is_file()]
    return dict(index_bytes=index.stat().st_size, unique_object_bytes=sum(actual.values()),
                unique_objects=len(actual), object_references=len(refs),
                evidence_bytes=index.stat().st_size + sum(actual.values()),
                input_snapshot_bytes=sum(item.stat().st_size for item in inputs), input_snapshot_files=len(inputs))


def _page(design, run_id, case_id, *, guard, samples):
    root = design.resolve() / "runs" / run_id
    evidence = f"{case_id}:{store.STRIP_CURVE}"
    index = store.read_successor_run(design, run_id)
    case = next(case for case in index["cases"] if case["case_id"] == case_id)
    curve = next(c for c in case["curves"] if c["curve_id"] == store.STRIP_CURVE)

    def action():
        return fw_results.inspect_saved(design, run_id, "get_spanwise_data", case_id=case_id,
                                        evidence_id=evidence, limit=store.PAGE_ROWS)

    repeated, last = [], None
    for _ in range(samples):
        last, timing = _timed(action, guard)
        repeated.append(timing)
    page, access = _read_probe(action, root, guard)
    native = store.read_successor_curve(design, run_id, case_id)
    _require(page == last and len(page["rows"]) == len(native["rows"]), "Repeated page changed")
    for read, expected in zip(page["rows"], native["rows"], strict=True):
        _require(all(read[key] == value for key, value in expected.items()), "Read changed saved native values")
    descriptor = curve["pages"][0]
    expected_bytes = {"result.json": (root / "result.json").stat().st_size,
                      "objects/" + descriptor["sha256"]: descriptor["stored_bytes"]}
    _require(access["files_opened"] == dict.fromkeys(expected_bytes, 1)
             and access["bytes_by_file"] == expected_bytes, "One page accessed bytes beyond its index and page")
    return page, dict(repeated=repeated, median_elapsed_s=median(row["elapsed_s"] for row in repeated),
                      rows=len(page["rows"]), total_rows=page["total_rows"], response_sha256=_sha(_json(page)),
                      page_sha256=descriptor["sha256"], decoded_values_equal=True, **access)


def inspect_capture(design, run_id, guard, *, samples=5):
    root = design.resolve() / "runs" / run_id
    fixed = check_run(design, run_id)
    index = store.read_successor_run(design, run_id)
    case, = index["cases"]
    case_id = case["case_id"]
    curve, = case["curves"]
    _require([page["rows"] for page in curve["pages"]] == [64] * 5 + [60], "Unexpected B19 page layout")
    _require({"totals.txt", "body.txt", "stability.txt", "strips.txt", "cpoml.dat"} <=
             {artifact["artifact_id"] for artifact in index["raw_artifacts"]}, "Missing native reference")

    def render():
        return fw_results.inspect_saved(design, run_id, "get_plot", case_id=case_id,
                                       plot_id=f"{case_id}:{store.STRIP_CURVE}")

    cold_import = "matplotlib.backends.backend_agg" not in sys.modules
    render_calls = []
    renderer = fw_results._render

    def measure_renderer(*args):
        started = perf_counter()
        response = renderer(*args)
        render_calls.append(perf_counter() - started)
        return response

    with patch.object(fw_results, "_render", measure_renderer):
        plot, timing = _timed(render, guard)
    renderer_s, = render_calls
    timing.update(renderer_s=renderer_s, read_and_response_s=timing["elapsed_s"] - renderer_s)
    replay, access = _read_probe(render, root, guard)
    png = base64.b64decode(plot["image_base64"], validate=True)
    _require(plot == replay and png.startswith(b"\x89PNG\r\n\x1a\n") and plot["rows_plotted"] == 380,
             "Plot did not reproduce the full saved native curve")
    expected = {"result.json": (root / "result.json").stat().st_size}
    expected.update({"objects/" + page["sha256"]: page["stored_bytes"] for page in curve["pages"]})
    _require(access["bytes_by_file"] == expected, "Plot accessed bytes beyond its selected series")
    _, pages = _page(design, run_id, case_id, guard=guard, samples=samples)
    return dict(run_id=run_id, case_id=case_id, bytes=_bytes(root, index), page_rows=[64] * 5 + [60],
                verified_raw_references=fixed["raw_objects"], verified_bound_inputs=fixed["bound_inputs"],
                plot=dict(**timing, **access, includes_matplotlib_renderer_import=cold_import,
                          rows=plot["rows_plotted"], png_bytes=len(png), png_sha256=_sha(png)),
                page=pages)


def _bound_trace_telemetry(saved, result):
    counts = saved["solver_counts"]
    _require(_json(result.get("solver_counts")) == _json(counts), "Solver counts differ from saved index")
    _require(all(type(counts.get(key)) is int and counts[key] == expected
                 for key, expected in REQUIRED_COUNTS.items()), "Unexpected solver counts in saved index")
    calls = counts["native_invocations"]
    _require(type(saved.get("solver_call_count")) is int and saved["solver_call_count"] == calls
             and type(result.get("solver_call_count")) is int and result["solver_call_count"] == calls,
             "Solver call total differs from saved native invocation count")
    _require(_json(result.get("runtime")) == _json(saved["runtime"]),
             "Worker resource telemetry differs from saved index")

    index, reply = saved["timing"], result["timing"]
    _require(index["basis"] == "before_evidence_staging" and index["elapsed_s"] is None
             and reply["basis"] == "committed_reply" and set(reply) == set(index) | {"publication_s"},
             "Invalid saved or committed timing fields")
    shared = set(index) - {"basis", "elapsed_s"}
    for key in sorted(shared):
        _require(_json(index[key]) == _json(reply[key]), f"Service timing {key} differs from saved index")

    geometry, loads, precommit, staging = (index[key] for key in (
        "geometry_ready_s", "loads_ready_s", "precommit_elapsed_s", "evidence_staging_s"
    ))
    publication, elapsed = reply["publication_s"], reply["elapsed_s"]
    _require(all(type(value) in (int, float) and isfinite(value)
                 for value in (geometry, loads, precommit, staging, publication, elapsed))
             and 0 < geometry <= loads <= precommit <= elapsed
             and 0 <= staging <= publication <= elapsed, "Invalid service timing order")
    return counts, index, {
        "saved_index_verified": sorted(shared),
        "service_reply_only": ["basis", "elapsed_s", "publication_s"],
        "client_trace_only": ["receipt_s", "events", "resources", "submitted_utc", "replied_utc",
                              "system_before", "system_after"],
    }


def _trace_sample(trace_entry, campaign, guard, page_repeats):
    arm, label, result = (trace_entry[key] for key in ("capture", "label", "result"))
    run_id = result["run_id"]
    design = campaign / arm / "flying-wing-1"
    saved = store.read_successor_run(design, run_id)
    counts, indexed_timing, timing_sources = _bound_trace_telemetry(saved, result)
    status = "completed" if arm == "on" else "inconclusive"
    _require(saved["status"] == result["status"] == status, "Unexpected arm status")
    saved_case, = saved["cases"]
    trace_case, = result["cases"]
    _require(saved_case["status"] == trace_case["status"] == "completed", "Unexpected case status")
    fields = ("state", "totals", "closure", "condition")
    values = {field: saved_case["loads"][field] for field in fields}
    _require(values == {field: trace_case["loads"][field] for field in fields}, "Trace and saved values differ")
    if arm == "on":
        inspection = inspect_capture(design, run_id, guard, samples=page_repeats)
    else:
        _require(not saved_case.get("curves") and not saved["raw_artifacts"]
                 and result["reason_code"] == "capture_disabled", "Control retained capture artifacts")
        inspection = dict(run_id=run_id, case_id=saved_case["case_id"],
                          bytes=_bytes(design / "runs" / run_id, saved), plot=None, page=None)
    service = result["timing"]
    receipt = trace_entry["receipt_s"]
    resources = trace_entry["resources"]
    metrics = dict(
        client_geometry_s=receipt.get("geometry"), client_first_aerodynamic_s=receipt.get("loads"),
        committed_reply_s=receipt["result"], service_geometry_ready_s=indexed_timing["geometry_ready_s"],
        service_loads_ready_s=indexed_timing["loads_ready_s"], staging_s=indexed_timing["evidence_staging_s"],
        publication_s=service.get("publication_s"), native_s=counts.get("native_s"),
        peak_tree_rss_bytes=resources["peak_sampled_tree_rss_bytes"], tree_cpu_s=resources["tree_cpu_s"],
        evidence_bytes=inspection["bytes"]["evidence_bytes"],
    )
    _require(service["elapsed_s"] <= receipt["result"], "Result receipt precedes the service reply")
    events = trace_entry["events"]
    if arm == "on":
        _require([row["event"] for row in events] == ["geometry", "loads"]
                 and events[1]["strip_count"] == 380, "Unexpected provisional evidence")
        _require(set(receipt) == {"geometry", "loads", "result"}
                 and 0 < receipt["geometry"] <= receipt["loads"] <= receipt["result"]
                 and all(indexed_timing[row["event"] + "_ready_s"] <= row["elapsed_s"] <= row["received_s"]
                         == receipt[row["event"]] and row["case_id"] == saved_case["case_id"] for row in events),
                 "Invalid client progress receipts")
        loads = events[1]["loads"]
        _require(values == {field: loads[field] for field in fields}, "Provisional and saved values differ")
        _require(_json(events[1].get("solver_counts")) == _json(counts),
                 "Provisional solver counts differ from saved index")
    else:
        _require(set(receipt) == {"result"} and not events, "Capture-off unexpectedly emitted live evidence")
    snapshot = saved["bindings"]["snapshot_hashes"]
    input_root = design / "runs" / run_id / "inputs"
    if arm == "off":
        _require(all(_sha((input_root / name).read_bytes()) == expected for name, expected in snapshot.items()),
                 "Capture-off input snapshot differs from its bindings")
    return dict(label=label, capture=arm, status=status, metrics=metrics, aircraft=values, counts=counts,
                input_manifest_sha256=_sha(_json(snapshot)),
                submitted_utc=trace_entry["submitted_utc"], replied_utc=trace_entry["replied_utc"],
                timing=service, timing_sources=timing_sources, resources=resources,
                worker_resources=saved["runtime"], inspection=inspection,
                host_before=trace_entry["system_before"], host_after=trace_entry["system_after"])


def _stats(values):
    emitted = [value for value in values if value is not None]
    if not emitted:
        return None
    return dict(count=len(emitted), median=median(emitted), minimum=min(emitted), maximum=max(emitted))


def summarize(samples):
    by_key = {(row["label"], row["capture"]): row for row in samples}
    pairs, warm = [], {}
    for label in ("cold", "warm-1", "warm-2", "warm-3"):
        a, b = (by_key[label, arm] for arm in ("on", "off"))
        _require(a["aircraft"] == b["aircraft"], f"Capture changed force or trim in {label}")
        _require(a["input_manifest_sha256"] == b["input_manifest_sha256"]
                 and a["inspection"]["bytes"]["input_snapshot_bytes"] == b["inspection"]["bytes"]["input_snapshot_bytes"],
                 f"Capture changed the bound input snapshot in {label}")
        delta = {}
        for key, x in a["metrics"].items():
            y = b["metrics"][key]
            delta[key] = x - y if x is not None and y is not None else None
        pairs.append(dict(label=label, aircraft_equal=True, on_minus_off=delta))
    for arm in ("on", "off"):
        selected = [row["metrics"] for row in samples if row["capture"] == arm and row["label"] != "cold"]
        warm[arm] = {key: _stats([row[key] for row in selected]) for key in selected[0]}
    warm["on_minus_off"] = {key: _stats([row["on_minus_off"][key] for row in pairs[1:]])
                           for key in pairs[0]["on_minus_off"]}
    return pairs, warm


def analyze_campaign(campaign, *, page_repeats=5):
    campaign = campaign.resolve()
    source = (campaign / "measurements.jsonl").read_bytes()
    records = [json.loads(line) for line in source.splitlines()]
    manifest = records[0]
    _require(manifest["event"] == "manifest" and manifest["affinity"] == list(range(18, 23))
             and manifest["independent_sample_interval_s"] == SAMPLE_S
             and manifest["avl_sha256"] == SOURCE_AVL_SHA256
             and all(manifest["math_threads"].get(var) == "1" for var in THREADS),
             "Trace does not match the frozen M6 capture protocol")
    startup = [row for row in records if row.get("event") == "startup"]
    _require([row["arm"] for row in startup] == ["on", "off"], "Expected a new cold host per arm")
    trace = [row for row in records if "result" in row]
    _require(tuple((row["label"], row["capture"]) for row in trace) == ORDER, "Trace is incomplete or out of order")
    guard = SolverGuard()
    samples = [_trace_sample(row, campaign, guard, page_repeats) for row in trace]
    pairs, warm = summarize(samples)
    return dict(trace_sha256=_sha(source), campaign=manifest, startup=startup, samples=samples,
                paired=pairs, warm=warm, inspection_environment=_environment(guard))


def _strip(i, count, *, retry=False):
    lo, hi = i / count - .5, (i + 1) / count - .5
    lift = (3. + (i % 5) / 7) / count
    if retry:
        lift *= 1.1
    if i == 37:
        lift = 1.2 if retry else .9
    return dict(strip_id=i + 1, surface="wing", leading_edge_xyz_m=[0, lo, 0],
                edge_start_xyz_m=[0, lo, 0], edge_end_xyz_m=[0, hi, 0], area_m2=hi - lo, chord_m=1.,
                span_width_m=hi - lo, cl_local=lift, cl_normal=lift, cd_local=.02,
                force_body_n=[0, 0, -lift], force_wind_n=[0, 0, -lift])


def _synthetic_record(count):
    _require(count >= 2 * store.PAGE_ROWS + 1, "Synthetic capture needs at least three pages")
    first = [_strip(i, count) for i in range(count)]
    second = [_strip(i, count, retry=True) for i in range(count)]
    cases = [
        dict(case_id="initial-observation", status="failed", attempt_id="attempt-1", loads={"strips": first}),
        dict(case_id="verified-retry", status="completed", attempt_id="attempt-2", loads={"strips": second}),
        dict(case_id="shared-consumer", status="completed", attempt_id="attempt-2", shared_from="verified-retry",
             loads={"strips": second}),
    ]
    return dict(kind=store.KIND, run_id="shared-retry", revision="synthetic", status="completed",
                  evidence_capture=True, cases=cases,
                  attempts=[dict(attempt_id="attempt-1", status="failed"),
                            dict(attempt_id="attempt-2", status="verified", retry_of="attempt-1")],
                  solver_counts=dict(native_invocations=2, retries=1))


def synthetic(root, *, count=8193, page_repeats=5):
    design = root / "synthetic-wing"
    design.mkdir()
    record = _synthetic_record(count)
    second = record["cases"][1]["loads"]["strips"]
    guard = SolverGuard()
    captured, capture_timing = _timed(
        lambda: store.save_successor_run(design, record, inputs=None, artifacts={}, check=lambda: None,
                                         run_id=record["run_id"]), guard)
    _require(captured["attempts"] == record["attempts"], "Attempt identity changed on publication")
    run_id = captured["run_id"]
    root = design / "runs" / run_id
    initial, verified, shared = [
        [p["sha256"] for p in case["curves"][0]["pages"]] for case in captured["cases"]
    ]
    _require(verified == shared and set(initial).isdisjoint(verified), "Retry and shared storage identity is wrong")
    stored = _bytes(root, captured)
    _require(stored["unique_objects"] == len(initial) + len(verified), "Shared consumer copied evidence objects")
    rows, page = _page(design, run_id, "shared-consumer", guard=guard, samples=page_repeats)
    extreme = max(rows["rows"], key=lambda row: row["lift_n"])
    _require(extreme["strip_id"] == 38 and extreme["lift_n"] == 1.2
             and extreme["strip_id"] not in {strip["strip_id"] for strip in second[::2]},
             "Lossless page did not retain the point omitted by naïve decimation")
    return dict(run_id=run_id, fixture="synthetic store-level capture", rows_per_attempt=count,
                attempts=captured["attempts"], distinct_attempt_outputs=True, shared_consumer_output_reused=True,
                recorded_solver_counts=captured["solver_counts"], capture_timing=capture_timing,
                staging_s=captured["timing"]["evidence_staging_s"], bytes=stored, page=page,
                outlier=dict(strip_id=extreme["strip_id"], lift_n=extreme["lift_n"]),
                inspection_environment=_environment(guard))


def _synthetic_read_pages(design, run_id, case, strips, guard, *, page_repeats):
    case_id = case["case_id"]
    root = design / "runs" / run_id
    curve, = case["curves"]
    _, first_page = _page(design, run_id, case_id, guard=guard, samples=page_repeats)

    def read(cursor):
        return fw_results.inspect_saved(
            design, run_id, "get_spanwise_data", case_id=case_id, evidence_id=f"{case_id}:{store.STRIP_CURVE}",
            limit=store.PAGE_ROWS, cursor=cursor,
        )

    start, cursor, page_lengths = 0, None, []
    peak = None
    with guard.track():
        before = perf_counter()
        for descriptor in curve["pages"]:
            last_cursor = cursor
            page = read(cursor)
            cursor = page["next_cursor"]
            rows = page["rows"]
            _require(page["first_row"] == start and len(rows) == descriptor["rows"], "Synthetic page range differs")
            for row, expected in zip(rows, strips[start:start + len(rows)], strict=True):
                _require(all(row[key] == value for key, value in expected.items()), "Synthetic replay changed a value")
                if peak is None or row["lift_n"] > peak["lift_n"]:
                    peak = dict(strip_id=row["strip_id"], lift_n=row["lift_n"])
            page_lengths.append(len(rows))
            start += len(rows)
        series_elapsed = perf_counter() - before
    _require(cursor is None and start == len(strips), "Synthetic series lost or repeated rows")
    _require(peak == {"strip_id": 38, "lift_n": 1.2} and peak["strip_id"] not in range(1, start + 1, 2),
             "Synthetic replay lost the decimation outlier")

    tail, accessed = _read_probe(lambda: read(last_cursor), root, guard)
    tail_digest = curve["pages"][-1]["sha256"]
    expected_bytes = {"result.json": (root / "result.json").stat().st_size,
                      f"objects/{tail_digest}": curve["pages"][-1]["stored_bytes"]}
    _require(tail == page and accessed["bytes_by_file"] == expected_bytes
             and accessed["files_opened"] == dict.fromkeys(expected_bytes, 1),
             "Synthetic last page read accessed the wrong objects")
    return dict(first_page=first_page, tail_page=dict(page_sha256=tail_digest, rows=len(tail["rows"]), **accessed),
                pages=len(page_lengths), page_lengths=page_lengths, total_rows=start, lossless=True,
                full_series_elapsed_s=series_elapsed, outlier=peak)


def _synthetic_publication(design, inputs, record, label, arm, guard, *, page_repeats):
    capture = arm == "on"
    run_id = f"{label}-{arm}"
    submitted = record | dict(run_id=run_id, evidence_capture=capture,
                              status="completed" if capture else "inconclusive",
                              reason_code=None if capture else "capture_disabled")
    tracemalloc.start()
    try:
        captured, time = _timed(
            lambda: store.save_successor_run(design, submitted, inputs=inputs, artifacts={}, check=lambda: None,
                                             run_id=run_id), guard,
        )
        _, peak_alloc = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    saved = store.read_successor_run(design, run_id)
    root = design / "runs" / run_id
    _require(saved["attempts"] == record["attempts"] and saved["solver_counts"] == record["solver_counts"],
             "Synthetic attempt identity changed during publication")
    summary = []
    for actual, expected in zip(saved["cases"], record["cases"], strict=True):
        filtered = {key: value for key, value in expected.items() if key != "loads"}
        filtered["loads"] = {key: value for key, value in expected["loads"].items() if key != "strips"}
        _require({key: value for key, value in actual.items() if key != "curves"} == filtered,
                 "Synthetic capture changed the numerical summary")
        summary.append(filtered)
    file_sizes = _bytes(root, saved)
    _require((root / "inputs" / "conditions.json").read_bytes() == (inputs / "conditions.json").read_bytes(),
             "Synthetic publication changed the input snapshot")
    if capture:
        initial, verified, shared = ([row["sha256"] for row in case["curves"][0]["pages"]]
                                     for case in saved["cases"])
        _require(shared == verified and set(initial).isdisjoint(verified)
                 and file_sizes["unique_objects"] == len(initial) + len(verified),
                 "Synthetic publication duplicated a shared output or merged retries")
        _require(file_sizes["object_references"] == len(initial) + len(verified) + len(shared),
                 "Synthetic shared reference count differs")
        paged = _synthetic_read_pages(design, run_id, saved["cases"][-1],
                                      record["cases"][-1]["loads"]["strips"], guard, page_repeats=page_repeats)
    else:
        with guard.track(profile=True):
            listing = fw_results.inspect_saved(design, run_id, "list_results")
        _require(not listing["series"] and file_sizes["unique_objects"] == 0
                 and all(gap["status"] == "unrequested" for gap in listing["gaps"]),
                 "Synthetic control retained capture objects or misclassified a gap")
        paged = None
    metrics = dict(publication_s=time["elapsed_s"], staging_s=captured["timing"]["evidence_staging_s"],
                   evidence_bytes=file_sizes["evidence_bytes"], publication_peak_python_bytes=peak_alloc)
    return dict(label=label, capture=arm, run_id=run_id, status=saved["status"], metrics=metrics,
                capture_timing=time, bytes=file_sizes, source_summary_sha256=_sha(_json(summary)),
                attempts=saved["attempts"], recorded_solver_counts=saved["solver_counts"], pages=paged)


def _serve_synthetic_arm(root, arm, count, page_repeats):
    design, inputs = root / "synthetic-wing", root / "inputs"
    design.mkdir()
    inputs.mkdir()
    record = _synthetic_record(count)
    for case in record["cases"]:
        loads = case["loads"]
        loads["totals"] = dict(lift_n=fsum(-row["force_wind_n"][2] for row in loads["strips"]),
                               drag_n=.2, pitch_nm=0.)
        loads["state"] = dict(speed_ms=12., alpha_deg=5.8, pitch_deg=4.9)
    payload = _sha(_json(record))
    (inputs / "conditions.json").write_bytes(_json(dict(synthetic=True, payload_sha256=payload)))
    guard = SolverGuard()
    print(json.dumps(dict(event="ready", payload_sha256=payload)), flush=True)
    for line in sys.stdin:
        label = json.loads(line)
        sample = _synthetic_publication(design, inputs, record, label, arm, guard, page_repeats=page_repeats)
        sample["inspection_environment"] = _environment(guard)
        print(json.dumps(sample, allow_nan=False), flush=True)


def _synthetic_reply(child):
    line = child.stdout.readline()
    _require(bool(line), "Synthetic publication host stopped before sending its result")
    return json.loads(line)


@contextmanager
def _synthetic_host(root, arm, count, page_repeats):
    root.mkdir()
    command = [sys.executable, "-m", "tools.fw_m6_cost", "_synthetic-arm", str(root), arm,
               "--rows", str(count), "--page-repeats", str(page_repeats)]
    before = perf_counter()
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as child:
        try:
            ready = _synthetic_reply(child)
            _require(ready["event"] == "ready", "Synthetic publication host failed startup")
            yield child, dict(capture=arm, startup_s=perf_counter() - before,
                              payload_sha256=ready["payload_sha256"])
            child.stdin.close()
            _require(child.wait(timeout=30) == 0, "Synthetic publication host failed shutdown")
        finally:
            if child.poll() is None:
                child.kill()


def synthetic_paired(root, *, count=8193, page_repeats=5):
    """Compare publication in fresh per-arm hosts and three subsequent warm pairs."""
    _require(2 * store.PAGE_ROWS + 1 <= count <= 16385, "Synthetic paired fixture needs 129–16385 rows per attempt")
    samples, startup = [], {}
    with ExitStack() as stack:
        hosts = {}
        for label, arm in ORDER:
            if arm not in hosts:
                hosts[arm], startup[arm] = stack.enter_context(_synthetic_host(root / arm, arm, count, page_repeats))
            child = hosts[arm]
            print(json.dumps(label), file=child.stdin, flush=True)
            result = _synthetic_reply(child)
            _require((result["label"], result["capture"]) == (label, arm), "Synthetic reply order differs")
            samples.append(result)
    _require(startup["on"]["payload_sha256"] == startup["off"]["payload_sha256"], "Synthetic input payload differs")
    _require(len({row["source_summary_sha256"] for row in samples}) == 1, "Synthetic published values differ")
    _require(all(row["inspection_environment"]["solver_calls"] == 0 for row in samples), "Synthetic solver call detected")
    by_key = {(row["label"], row["capture"]): row["metrics"] for row in samples}
    pairs = []
    for label in ("cold", "warm-1", "warm-2", "warm-3"):
        a, b = (by_key[label, arm] for arm in ("on", "off"))
        pairs.append(dict(label=label, on_minus_off={key: a[key] - b[key] for key in a}))
    warm = {key: _stats([row["on_minus_off"][key] for row in pairs[1:]]) for key in pairs[0]["on_minus_off"]}
    return dict(
        schema="fw-m6-synthetic-capture-pair-v1", synthetic=True, rows_per_attempt=count, samples=samples,
        startup=list(startup.values()), paired=pairs, warm_on_minus_off=warm, solver_calls=0,
        timing_basis="Store publication only, including Python allocation tracking in both arms. "
                     "The first publication per fresh process is cold. File caches were not flushed.",
    )


def _environment(guard):
    peak = getattr(psutil.Process().memory_info(), "peak_wset", None)
    if sys.platform == "linux":
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    return dict(
        python=platform.python_version(), kernel=platform.release(),
        affinity=sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
        math_threads={key: os.environ.get(key) for key in THREADS},
        versions={name: version(name) for name in ("matplotlib", "psutil")},
        implementation_sha256={Path(module.__file__).name: _sha(Path(module.__file__).read_bytes())
                               for module in (fw_results, fw_results_adapters, store)},
        process_peak_rss_bytes=peak, harness_sha256=_sha(Path(__file__).read_bytes()), solver_calls=len(guard.solver_calls),
        auxiliary_processes=guard.auxiliary_processes,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    real = sub.add_parser("campaign")
    real.add_argument("campaign", type=Path)
    fixture = sub.add_parser("synthetic")
    paired = sub.add_parser("synthetic-paired", help="Compare synthetic capture on and off with two fresh hosts")
    worker = sub.add_parser("_synthetic-arm")
    worker.add_argument("root", type=Path)
    worker.add_argument("arm", choices=("on", "off"))
    for command in (fixture, paired, worker):
        command.add_argument("--rows", type=int, default=8193)
    for command in (real, fixture, paired, worker):
        command.add_argument("--page-repeats", type=int, default=5, choices=range(1, 21))
    args = parser.parse_args()
    if args.mode == "_synthetic-arm":
        _serve_synthetic_arm(args.root, args.arm, args.rows, args.page_repeats)
        return
    if args.mode == "campaign":
        report = analyze_campaign(args.campaign, page_repeats=args.page_repeats)
    else:
        measure = synthetic_paired if args.mode == "synthetic-paired" else synthetic
        with TemporaryDirectory(prefix="fw-m6-cost-") as tmp:
            report = measure(Path(tmp), count=args.rows, page_repeats=args.page_repeats)
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
