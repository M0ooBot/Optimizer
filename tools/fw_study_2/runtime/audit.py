"""Reduce timed runtime trials with coverage, numerical and telemetry checks."""

import argparse
from collections import Counter
from math import isclose
from pathlib import Path
from statistics import median
import json

from .development import digest
from .replay import ALPHAS, POLAR_ANGLES, POLAR_REYNOLDS, SECTION_FILES

RTOL = 1e-8
ATOL = 1e-12


def records(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def compare(a, b, path, changes):
    if isinstance(a, dict) and isinstance(b, dict):
        if a.keys() != b.keys():
            changes.append(dict(path=path, only_a=sorted(a.keys() - b.keys()), only_b=sorted(b.keys() - a.keys())))
        for key in sorted(a.keys() & b.keys()):
            compare(a[key], b[key], f"{path}.{key}", changes)
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for index, (left, right) in enumerate(zip(a, b, strict=True)):
            compare(left, right, f"{path}[{index}]", changes)
    elif (type(a) is float or type(b) is float) and type(a) in (int, float) and type(b) in (int, float):
        if not isclose(a, b, rel_tol=RTOL, abs_tol=ATOL):
            changes.append(dict(path=path, a=a, b=b))
    elif type(a) is not type(b) or a != b:
        changes.append(dict(path=path, a=a, b=b))


def summarize_samples(samples, start, finish):
    selected = [site for site in samples if start <= site["monotonic_s"] <= finish]
    readings = [site["gpu_mib_and_percent"][0] for site in selected if site["gpu_mib_and_percent"]]
    return dict(sample_count=len(selected),
                peak_summed_rss_mib=max((row["summed_rss_bytes"] / 2**20 for row in selected), default=None),
                lowest_available_ram_mib=min((row["available_ram_bytes"] / 2**20 for row in selected), default=None),
                peak_system_gpu_used_mib=max((row[0] for row in readings), default=None),
                peak_system_gpu_utilization_percent=max((row[1] for row in readings), default=None))


def perf_range(values):
    return dict(count=len(values), median_s=median(values), min_s=min(values), max_s=max(values)) if values else None


def polar_evidence(result):
    return [
        {key: value for key, value in row.items() if key not in {"start_s", "end_s"}}
        for row in result["cases"]
    ]


def duration_overlap(start, finish, intervals):
    return sum(max(0., min(finish, end) - max(start, begin)) for begin, end in intervals)


def replay_suite(folder):
    rows = records(folder / "trials.jsonl")
    memory = records(folder / "memory.jsonl")
    tests = [row for row in rows if row["event"] == "trial"]
    baseline = tests[0]
    trial_reports = []
    for row in tests:
        avl = row["avl"]
        polars = row["polars"]
        start, end = row["submit_s"], row["publish_s"]
        gpu = row["backend"] == "gpu"
        intervals = [(case["start_s"], case["end_s"]) for case in polars["cases"]]
        changes = []
        compare(baseline["avl"]["avl_states"], avl["avl_states"], "avl_states", changes)
        compare(baseline["avl"]["native_iteration_rows"], avl["native_iteration_rows"], "avl_iteration_rows", changes)
        compare(polar_evidence(baseline["polars"]), polar_evidence(polars), "polars", changes)
        issues = []
        native = avl["avl_states"]
        if [(state["alpha_deg"], state["status"]) for state in native] != [(angle, "ok") for angle in ALPHAS]:
            issues.append("Incomplete AVL roster")
        if avl["process_status"] or avl["factorization_count"] != 1 or len(avl["matrix_preparations"]) != 1:
            issues.append("Incorrect return status or matrix setup count")
        if [(case["foil"], case["reynolds"]) for case in polars["cases"]] != [
            (section, reynolds) for section in SECTION_FILES for reynolds in POLAR_REYNOLDS
        ] or any([angle["alpha_deg"] for angle in case["rows"]] != list(POLAR_ANGLES) for case in polars["cases"]):
            issues.append("Incomplete XFOIL roster")
        operations = avl["products"]
        if not operations or any(op["gpu"] != gpu or (op["uploaded_bytes"] > 0) != gpu
                                 or (op["downloaded_bytes"] > 0) != gpu for op in operations):
            issues.append("Missing product telemetry, incorrect device or fallback")
        if bool(avl["device_init"]) != gpu or any((op["uploaded_bytes"] > 0) != gpu for op in avl["matrix_preparations"]):
            issues.append("Missing or incorrect device initialization or matrix transfer")
        if len(operations) - len(ALPHAS) != avl["native_iteration_rows"]:
            issues.append("Product count differs from initial products plus Newton iterations")
        first_lift = avl["native_lift_receipts"][0] if avl["native_lift_receipts"] else None
        trial_reports.append(dict(
            name=row["name"], backend=row["backend"], process_state=row["process_state"], issues=issues,
            parity_changes=changes, round_trip_s=row["wall_s"], avl_s=avl["end_s"] - avl["start_s"],
            xfoil_s=polars["end_s"] - polars["start_s"],
            first_native_lift_s=first_lift["at_s"] - start if first_lift else None,
            first_native_cl=first_lift["cl"] if first_lift else None,
            critical_worker="AVL" if avl["end_s"] > polars["end_s"] else "XFOIL",
            avl_attempts=len(native), avl_newton_iterations=avl["native_iteration_rows"],
            avl_factorizations=avl["factorization_count"], velocity_products=len(operations) * 2,
            xfoil_processes=len(polars["cases"]) * 2, xfoil_alpha_attempts=63,
            polar_convergence=Counter(angle["status"] for case in polars["cases"] for angle in case["rows"]),
            device_matrix_upload_bytes=sum(op["uploaded_bytes"] for op in avl["matrix_preparations"]),
            device_rhs_upload_bytes=sum(op["uploaded_bytes"] for op in operations),
            device_result_download_bytes=sum(op["downloaded_bytes"] for op in operations),
            backup_matrices_s=sum(op["end_s"] - op["start_s"] for op in avl["matrix_preparations"]),
            device_initialization_s=sum(op["end_s"] - op["start_s"] for op in avl["device_init"]),
            avl_velocity_products_and_sync_s=sum(op["synchronized_s"] - op["uploaded_s"] for op in operations),
            synchronized_device_window_overlapping_xfoil_case_s=(
                sum(duration_overlap(op["uploaded_s"], op["synchronized_s"], intervals) for op in operations)
                if gpu else 0.),
            **summarize_samples(memory, start, end),
        ))
    used = {backend: [row["round_trip_s"] for row in trial_reports
                      if row["backend"] == backend and row["process_state"] == "warm"
                      and not row["parity_changes"] and not row["issues"]] for backend in ("cpu", "gpu")}
    return dict(suite=rows[0], trials=trial_reports, warm={backend: perf_range(used[backend]) for backend in used},
                valid_request_count=sum(len(group) for group in used.values()),
                trials_sha256=digest(folder / "trials.jsonl"), memory_sha256=digest(folder / "memory.jsonl"))


def same_state(a, b):
    return {key: value for key, value in a.items() if key != "key"}, {
        key: value for key, value in b.items() if key != "key"
    }


def recovery(folder):
    rows = {row["name"]: row for row in records(folder / "replays.jsonl")}
    result = {}
    for name, row in rows.items():
        changes = []
        mode = row["backend"]
        generation = [item["generation"] for item in row.get("matrix_preparations", ())]
        if name.endswith("-aba"):
            compare([2, 4, 6], generation, "matrix_generations", changes)
            dimensions = [item["vortices"] for item in row["matrix_preparations"]]
            if len(set(dimensions)) != 1:
                changes.append(dict(path="same_size_required", observed=dimensions))
        if name.endswith("-failed"):
            compare(1, row["refused_states"], "native_refusals", changes)
        for index, state in enumerate(row["avl_states"]):
            if state["alpha_deg"] is None:
                compare({"forces": None, "derivatives": None, "status": "unavailable"},
                        {key: state[key] for key in ("forces", "derivatives", "status")}, "failed_state", changes)
                continue
            reference = rows[f"stock-{state['geometry'].lower()}"]["avl_states"][0]
            compare(*same_state(reference, state), f"state_{index}", changes)
        if mode == "gpu":
            if not row["device_init"] or any(not item["gpu"] for item in row["products"]):
                changes.append(dict(path="gpu_operation_missing"))
            if not all(prepared["uploaded_bytes"] > 0 for prepared in row["matrix_preparations"]):
                changes.append(dict(path="matrix_upload_missing"))
        result[name] = dict(changes=changes, matrix_generations=generation,
                            states=[row["status"] for row in row["avl_states"]],
                            process_status=row["process_status"],
                            elapsed_s=row["completed_s"] - row["started_s"])
    a = rows["stock-a"]["avl_states"][0]["forces"]["CLtot"][0]
    b = rows["stock-b"]["avl_states"][0]["forces"]["CLtot"][0]
    return dict(replays=result, real_geometry_change=not isclose(a, b, abs_tol=ATOL, rel_tol=RTOL),
                stock_a_cl=a, stock_b_cl=b)


def comparable_development(record):
    category = [{key: value for key, value in category.items() if key != "first_evidence_elapsed_s"}
                for category in record["categories"]]
    grid = dict(record["cg_screen"])
    grid.pop("source_run_id")
    grid["stall_guard"] = {key: value for key, value in grid["stall_guard"].items()
                           if key not in {"source_run_id", "request_binding"}}
    tasks = {task["id"]: {key: task[key] for key in ("state", "reason")}
             for task in record["tasks"] if not task["id"].startswith("fixed_speed/")}
    return dict(categories=category, cg_screen=grid, tasks=tasks,
                **{key: record[key] for key in ("revision", "status", "stall_day_outcomes", "coverage_complete",
                                               "input_hashes", "snapshot_hashes", "provenance", "investigations")})


def critical_chain(tasks):
    """Follow observed last-finishing dependencies, with actual finish timestamps."""
    by_id = {task["id"]: task for task in tasks}
    next_task = max(tasks, key=lambda task: task["evidence_elapsed_s"])
    chain = []
    while next_task is not None:
        chain.append(next_task)
        dependencies = [by_id[dep["id"]] for dep in next_task["dependencies"]]
        next_task = max(dependencies, key=lambda task: task["evidence_elapsed_s"], default=None)
    return [
        {key: task[key] for key in ("id", "state", "elapsed_s", "evidence_elapsed_s")}
        for task in reversed(chain)
    ]


def development_run(folder, baseline=None):
    rows = records(folder / "events.jsonl")
    memory = records(folder / "memory.jsonl")
    submissions = {row["trial"]: row for row in rows if row["event"] == "client_submit"}
    trial_reports = []
    for final in (row for row in rows if row["event"] == "client_final"):
        number = final["trial"]
        start = submissions[number]["monotonic_s"]
        end = final["monotonic_s"]
        raw = folder / f"trial-{number}.json"
        evidence = json.loads(raw.read_text())
        if baseline is None:
            baseline = evidence
        differences = []
        compare(comparable_development(baseline), comparable_development(evidence), "development", differences)
        observations = []
        for row in rows:
            if row["event"] == "client_progress" and row["trial"] == number:
                elapsed = row["monotonic_s"] - start
                observations.append(dict(client_elapsed_s=elapsed, payload=json.loads(row["message"])))
        useful = [item for item in observations if item["payload"]["status"] in {"observed", "provisional", "guarded"}
                  and "value" in item["payload"] and not item["payload"]["task_id"].startswith("geometry/")]
        first = useful[0] if useful else None
        guard = evidence["cg_screen"]["stall_guard"]
        additional = [task for task in evidence["tasks"] if task["id"].startswith("fixed_speed/")]
        trial_reports.append(dict(
            trial=number, process_state=final["process_state"], round_trip_s=final["wall_s"],
            server_timing=final["reply"]["timing"], progress_event_count=len(observations),
            first_aerodynamic_progress=first, first_public_useful_s=first["client_elapsed_s"] if first else final["wall_s"],
            parity_changes=differences, raw_sha256=digest(raw), grid=evidence["cg_screen"]["grid_counts"],
            final_guard={key: guard[key] for key in ("state", "reason_code", "stall_speed_ms", "cruise_speed_ms")},
            task_plan_size=len(evidence["tasks"]), unique_progressive_trim_tasks=len(additional),
            task_state_counts=Counter(task["state"] for task in evidence["tasks"]),
            task_refusal_reasons={task["id"]: task["reason"] for task in evidence["tasks"] if task["reason"]},
            solver_attempts=evidence["runtime"]["solver_calls"], cache_hits=evidence["runtime"]["cache_hits"],
            numerical_elapsed_s=evidence["numerical_elapsed_s"], critical_chain=critical_chain(evidence["tasks"]),
            worker_memory=evidence["runtime"]["worker_memory"], native_threads=evidence["runtime"]["child_solver_threads"],
            **summarize_samples(memory, start, end),
        ))
    complete = [trial for trial in trial_reports if trial["process_state"] == "warm" and not trial["parity_changes"]]
    return dict(suite=rows[0], startup_s=rows[1]["startup_s"], trials=trial_reports,
                warm_matched_wall=perf_range([trial["round_trip_s"] for trial in complete]),
                events_sha256=digest(folder / "events.jsonl"), memory_sha256=digest(folder / "memory.jsonl"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("replay", "recovery", "development"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    if args.kind == "development":
        data = development_run(args.folder, json.loads(args.baseline.read_text()) if args.baseline else None)
    elif args.kind == "replay":
        data = replay_suite(args.folder)
    else:
        data = recovery(args.folder)
    with args.output.open("x", encoding="utf-8") as stream:
        print(json.dumps(data, indent=2, allow_nan=False), file=stream)


if __name__ == "__main__":
    main()

