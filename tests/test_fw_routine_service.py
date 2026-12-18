"""Solver-free fault checks at the routine service and reader boundary."""

import asyncio
from copy import deepcopy

import pytest

from planeopt import fw_successor_routine_service as service
from planeopt.fw_results_adapters import _routine_propulsion_consistent, _same_reuse_condition
from planeopt.fw_successor_routine_bindings import RoutineUnavailable


def test_queue_timeout_never_reaches_binding(tmp_path, monkeypatch):
    def forbidden(*_args):
        pytest.fail("Queue deadline must prevent binding")
    monkeypatch.setattr(service, "_run_bound", forbidden)

    async def request():
        lock = asyncio.Lock()
        async with lock:
            return await service.run_routine_request(tmp_path, "r1", tmp_path, lock,
                                                     configuration="stock-direct-v1", time_limit_s=.02)

    result = asyncio.run(request())
    assert result["status"] == "not_started"
    assert result["reason_code"] == "deadline_before_snapshot"
    assert result["run_id"] is None


def test_post_dispatch_stale_binary_is_a_failed_terminal_event(tmp_path, monkeypatch):
    def stale(*args):
        args[11].work_started = True
        raise RoutineUnavailable("stale_solver_binding", "The bound executable was replaced")
    monkeypatch.setattr(service, "_run_bound", stale)
    events = []

    async def request():
        await service.run_routine_request(tmp_path, "r1", tmp_path, asyncio.Lock(),
                                          configuration="stock-direct-v1", event=events.append)

    with pytest.raises(RoutineUnavailable, match="replaced"):
        asyncio.run(request())
    assert [row["event"] for row in events] == ["submitted", "failed"]
    assert events[-1]["reason_code"] == "stale_solver_binding"
    assert "run_id" not in events[-1]


def test_investigation_expands_only_missing_prerequisites():
    def case(key, deps, cap, **detail):
        return dict(case_id=key, depends_on=deps, max_native_invocations=cap, **detail)

    plan = {
        "cases": [case("off", [], 2), case("alias", ["off"], 0, alias_of="off"),
                  case("powered", ["alias"], 4), case("unrelated", [], 5)],
        "work_bounds": {"trim_states_per_case": 2},
    }
    previous = {"off": {"state": {"status": "supported"}}}
    scope, bounds = service._investigation_scope(plan, ["powered", "powered"], previous)
    assert scope == ["powered", "alias"]
    assert bounds["native_processes_started"] == 6
    assert bounds["logical_cases"] == 2
    plan["cases"][1]["gap"] = "Unavailable prerequisite"
    scope, bounds = service._investigation_scope(plan, ["powered"], previous)
    assert scope == ["powered", "alias"]
    assert bounds["native_processes_started"] == 4 and bounds["task_dispatches"] == 1
    previous["alias"] = {"execution": "declared-gap", "dispatch_gap": "Unavailable prerequisite"}
    assert service._investigation_scope(plan, ["powered"], previous)[0] == ["powered"]
    with pytest.raises(ValueError, match="Unavailable prerequisite"):
        service._investigation_scope(plan, ["alias"], previous)


def test_tied_atmosphere_labels_use_exact_routine_state_key():
    origin = {"mode": "off", "condition": {
        "atmosphere": {"day": "day_a", "pressure_pa": 100000, "temperature_k": 293.15, "density_kg_m3": 1.2},
        "mass_kg": 1., "mass_case": "expected", "speed_m_s": 12., "cg_xyz_m": [.2, 0., 0.],
    }}
    alias = deepcopy(origin)
    alias["condition"]["atmosphere"]["day"] = "day_b"
    assert not _same_reuse_condition(alias, origin, routine=False)
    assert _same_reuse_condition(alias, origin, routine=True)
    alias["condition"]["native_reference_xyz_m"] = [0., 0., 0.]
    assert not _same_reuse_condition(alias, origin, routine=True)


@pytest.mark.parametrize("fault", [None, "off_nonzero", "magnitude", "native_metadata", "top_level_vector"])
def test_routine_requires_consistent_separate_propulsion_and_avl_basis(fault):
    mode = "off" if fault == "off_nonzero" else "level"
    native = {"speed_ms": 12.}
    vector = [2., 0., 0.]
    state = dict(mode=mode, thrust_n=2., thrust_body_n=vector,
                 aerodynamic_input=native, installed_propulsion=dict(mode=mode, thrust_n=2., thrust_body_n=vector))
    if fault == "magnitude":
        state["thrust_n"] = state["installed_propulsion"]["thrust_n"] = 1.
    elif fault == "native_metadata":
        native["power_mode"] = "off"
    elif fault == "top_level_vector":
        state["thrust_body_n"] = [0., 2., 0.]
    assert _routine_propulsion_consistent(state, {"power_mode": mode}, native) is (fault is None)



def test_event_ledger_preserves_real_attempt_identity_and_grouped_flow_points():
    from time import perf_counter

    from planeopt.fw_successor_routine_events import RoutineEvents

    recorded = []
    started = perf_counter()
    events = RoutineEvents(started, recorded.append)
    attempt = dict(case_id="flow5.cruise", method="flow5", attempt_id="flow5:1", work_id="flow5.bracket",
                   operating_points=5)
    events.runtime(dict(event="native_started", at=perf_counter(), **attempt))
    events.runtime(dict(event="native_finished", at=perf_counter(), status="returned",
                        operating_points_completed=5, **attempt))
    events.runtime(dict(event="case_accounted", case_id="flow5.cruise", status="compared"))
    events.observe(observation_id="cg-old", milestone="provisional_cg", source_ids=["grid-a"], provisional=True)
    events.observe(observation_id="cg-final", milestone="complete_cg", source_ids=["grid-a"], provisional=False)

    assert recorded[0]["counters"]["native_processes_started"] == 1
    assert recorded[0]["counters"]["native_operating_points_attempted"] == 5
    assert recorded[1]["counters"]["native_operating_points_completed"] == 5
    assert recorded[2]["source_ids"] == ["flow5:1"]
    assert recorded[4]["event"] == "retraction"
    assert recorded[4]["observation_id"] == "cg-old"
    assert recorded[4]["replacement_id"] == "cg-final"
    assert [row["sequence"] for row in recorded] == list(range(1, 7))
    assert all(row["elapsed_s"] >= row.get("occurred_elapsed_s", 0) for row in recorded)


def test_successful_case_reason_is_optional_in_new_and_old_readback():
    from time import perf_counter

    from planeopt.fw_successor_routine_events import RoutineEvents
    from planeopt.fw_successor_routine_report import public_record

    seen = []
    events = RoutineEvents(perf_counter(), seen.append)
    events.account("geometry", "direct")
    events.account("unsupported", "unresolved")
    assert "reason_code" not in seen[0]
    assert seen[1]["reason_code"] == "case_unresolved"
    old = {"cases": [{"case_id": "geometry", "reason_code": None},
                     {"case_id": "unsupported", "reason_code": "case_unresolved"}]}
    assert public_record(old)["cases"] == [{"case_id": "geometry"},
                                          {"case_id": "unsupported", "reason_code": "case_unresolved"}]
    assert old["cases"][0]["reason_code"] is None
