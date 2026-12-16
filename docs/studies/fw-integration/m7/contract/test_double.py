from __future__ import annotations

import argparse
import hashlib
import json
import sys


ENGINE = "fw-successor-routine-v1"
CONFIGURATION = {
    "id": "stock-direct-v1",
    "fingerprint": hashlib.sha256(b"example stock direct policy").hexdigest(),
}
REVISION = "example-wing-r1"
DECLARATION = {
    "schema": "fw-routine-declaration-v1",
    "revision": REVISION,
    "launch": [{
        "id": "initial",
        "speed_m_s": 8,
        "source": "contract example",
        "rationale": "initial climb",
    }],
    "low_speed": {
        "speed_m_s": 8,
        "source": "contract example",
        "rationale": "bare neutral VSM diagnostic",
    },
}
REQUEST = {
    "name": "screen_design",
    "arguments": {
        "design_folder": "example-wing",
        "candidate_revision": REVISION,
        "engine": ENGINE,
        "configuration": CONFIGURATION["id"],
        "compute": {"mode": "custom", "cpu_limit": 2, "use_accelerators": False},
        "time_limit_s": 300,
        "mission_declaration": DECLARATION,
    },
}
COUNTERS = dict.fromkeys((
    "logical_cases_planned",
    "logical_cases_dispatched",
    "logical_cases_accounted",
    "native_processes_started",
    "native_processes_reaped",
    "native_operating_points_attempted",
    "native_operating_points_completed",
    "native_retries_started",
    "native_reuses",
    "estimates_published",
), 0)


def fingerprint(value):
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def case(case_id, category, operation, condition, depends_on=(), **detail):
    return {
        "case_id": case_id, "category": category, "operation": operation,
        "condition": condition, "depends_on": list(depends_on), **detail,
    }


def example_preview():
    forward = {"speed_m_s": 12, "placement": "forward", "power_mode": "off"}
    aft = {**forward, "placement": "aft"}
    cases = [
        case("geometry", "geometry", "geometry", {}),
        case("cruise.forward.off", "cruise", "off", forward, ("geometry",)),
        case("grid.forward.off", "cg", "off", forward, ("cruise.forward.off",)),
        case("grid.aft.off", "cg", "off", aft, ("geometry",)),
        case("cruise.forward.level", "cruise", "powered", {**forward, "power_mode": "level"},
             ("cruise.forward.off",), support="missing", reason_code="example_power_model_unavailable"),
        case("launch.initial.full", "launch", "powered", {"speed_m_s": 8, "power_mode": "full"},
             ("geometry",), support="missing", reason_code="example_power_model_unavailable"),
        case("low-speed.vsm", "low-speed", "vsm", {"speed_m_s": 8, "power_mode": "off"},
             ("geometry",), support="missing", reason_code="example_vsm_model_unavailable"),
        case("cruise.flow5", "diagnostics", "flow5", {**forward, "power_mode": "level"},
             ("cruise.forward.level",), support="excluded", reason_code="flow5_geometry_unqualified"),
    ]
    resources = {"workers": 2, "cpu_slots": 2, "math_threads_per_worker": 1, "memory_mib": 2048}
    coverage = [
        {"requirement": "W2", "source_ids": ["cruise.forward.off", "grid.forward.off", "grid.aft.off"]},
        {"requirement": "W9", "source_ids": ["geometry"], "support": "unresolved",
         "reason_code": "final_cad_clearance_pending"},
    ]
    work_bounds = {"logical_cases": len(cases), "native_processes_started": 3, "native_retries_started": 1}
    plan = {
        "revision": REVISION, "configuration": CONFIGURATION,
        "resources": resources, "cases": cases, "work_bounds": work_bounds,
        "coverage": coverage, "gaps": [{key: row[key] for key in ("case_id", "reason_code")}
                                      for row in cases if "reason_code" in row],
    }
    return {
        "schema": "fw-routine-preview-v1", "engine": ENGINE,
        "plan_fingerprint": fingerprint({**plan, "mission_declaration": DECLARATION}),
        **plan,
    }


def example_exchange():
    plan = example_preview()
    counters = COUNTERS.copy()
    events = []
    states = {}

    def emit(elapsed_s, event, increments=None, **value):
        for name, amount in (increments or {}).items():
            counters[name] += amount
        events.append({
            "schema": "fw-routine-event-v1", "sequence": len(events) + 1,
            "event": event, "elapsed_s": elapsed_s, "counters": counters.copy(), **value,
        })

    def account(elapsed_s, case_id, support, **details):
        states[case_id] = {"support": support, **details}
        emit(elapsed_s, "case_accounted", {"logical_cases_accounted": 1},
             case_id=case_id, **states[case_id])

    emit(0.0, "submitted", engine=ENGINE, configuration=CONFIGURATION["id"])
    emit(0.02, "plan_ready", {"logical_cases_planned": len(plan["cases"])},
         plan_fingerprint=plan["plan_fingerprint"])
    emit(0.03, "case_dispatched", {"logical_cases_dispatched": 1}, case_id="geometry")
    account(0.04, "geometry", "direct")
    emit(0.04, "observation", observation_id="geometry.1", milestone="geometry",
         source_ids=["geometry"], provisional=False)
    emit(0.05, "case_dispatched", {"logical_cases_dispatched": 1}, case_id="cruise.forward.off")
    attempts = {"native_processes_started": 1, "native_operating_points_attempted": 1}
    returned = {"native_processes_reaped": 1, "native_operating_points_completed": 1}
    emit(0.06, "native_started", attempts, method="AVL", attempt_id="attempt-1",
         work_id="work-forward", case_id="cruise.forward.off")
    emit(0.06, "native_reused", {"native_reuses": 1}, case_id="grid.forward.off",
         work_id="work-forward", source_id="attempt-1")
    emit(0.07, "case_dispatched", {"logical_cases_dispatched": 1}, case_id="grid.aft.off")
    emit(0.08, "native_started", attempts, method="AVL", attempt_id="attempt-2",
         work_id="work-aft", case_id="grid.aft.off")
    emit(0.14, "native_finished", returned, method="AVL", attempt_id="attempt-1",
         work_id="work-forward", status="returned")
    account(0.15, "cruise.forward.off", "direct", source_ids=["attempt-1"])
    account(0.15, "grid.forward.off", "direct", source_ids=["attempt-1"])
    for row in plan["gaps"]:
        case_id = row["case_id"]
        planned = next(item for item in plan["cases"] if item["case_id"] == case_id)
        account(0.15, case_id, planned["support"], reason_code=row["reason_code"])
    emit(0.16, "observation", observation_id="cruise.1", milestone="aerodynamic",
         source_ids=["cruise.forward.off"], provisional=False)
    emit(0.17, "native_finished", {"native_processes_reaped": 1}, method="AVL", attempt_id="attempt-2",
         work_id="work-aft", status="retryable_failure")
    emit(0.18, "native_started", {**attempts, "native_retries_started": 1}, method="AVL", attempt_id="attempt-3",
         work_id="work-aft", case_id="grid.aft.off", retry_of="attempt-2")
    emit(0.24, "native_finished", returned, method="AVL", attempt_id="attempt-3",
         work_id="work-aft", status="returned")
    account(0.25, "grid.aft.off", "direct", source_ids=["attempt-3"])
    grid = ["grid.forward.off", "grid.aft.off"]
    emit(0.25, "observation", observation_id="cg.1", milestone="provisional_cg",
         source_ids=grid, provisional=True)
    emit(0.26, "retraction", observation_id="cg.1",
         reason="All CG and applicable cruise stability coverage is now accounted for",
         replacement_id="cg.2")
    emit(0.26, "observation", observation_id="cg.2", milestone="complete_cg",
         source_ids=grid + ["cruise.forward.off"], provisional=False)
    run_id = "fw_successor-contract-example"
    result_link = f"runs/{run_id}/result.json"
    emit(0.30, "committed", run_id=run_id, status="completed", result=result_link)
    result = {
        "schema": "fw-routine-result-v1", "engine": ENGINE,
        "configuration": CONFIGURATION, "revision": REVISION,
        "plan_fingerprint": plan["plan_fingerprint"], "run_id": run_id,
        "parent_run_id": None, "status": "completed", "result": result_link,
        "cases": [{**entry, **states[entry["case_id"]]} for entry in plan["cases"]],
        "coverage": plan["coverage"], "gaps": plan["gaps"],
        "margins": [{"requirement": "W2", "value": 2.4, "units": "% MAC", "support": "direct",
                     "source_ids": ["cruise.forward.off"]}],
        "warnings": [{"id": "final_cad_clearance_pending", "source_ids": ["geometry"]}],
        "investigations": [],
        "evidence": {"result": result_link, "read_tools": ["list_results", "get_operating_point"]},
        "work": {"bounds": plan["work_bounds"], "actual": counters},
        "timing": {"queue_s": 0.0, "complete_cg_s": 0.26, "committed_receipt_s": 0.30},
    }
    return result, events


def main():
    parser = argparse.ArgumentParser(description="Run the synthetic M7 routine protocol example.")
    parser.add_argument("--mode", choices=("preview", "result", "events"), default="events")
    args = parser.parse_args()
    request = json.load(sys.stdin)
    preview_request = {**REQUEST, "arguments": {**REQUEST["arguments"], "preview": True}}
    expected = preview_request if args.mode == "preview" else REQUEST
    if request != expected:
        parser.error("Expected the exact versioned contract example request")
    if args.mode == "preview":
        print(json.dumps(example_preview(), indent=2, allow_nan=False))
        return
    result, events = example_exchange()
    if args.mode == "result":
        print(json.dumps(result, indent=2, allow_nan=False))
        return
    for event in events:
        print(json.dumps(event, separators=(",", ":"), allow_nan=False))


if __name__ == "__main__":
    main()
