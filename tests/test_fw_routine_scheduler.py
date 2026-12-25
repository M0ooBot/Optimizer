"""Solver-free boundary tests for the operator-owned routine scheduler."""

import asyncio
from contextlib import nullcontext
from hashlib import sha256
import sys
from types import SimpleNamespace

import pytest

from planeopt import fw_m5_schedule, fw_successor_routine_plan as planner, fw_successor_routine_service as service
from planeopt import fw_successor_routine_worker as worker, fw_successor_runtime as runtime, mvp_evaluate, mvp_screen_service
from planeopt import mvp_server
from planeopt.fw_successor_mission import fingerprint
from planeopt.fw_successor_routine_bindings import (
    CONFIGURATION, ENGINE, KNOWN_NONSTOCK_AVL, POLICY, PROMOTED_CG_SCHEDULER, STATIC_SCHEDULER, RoutineServerSettings,
)
from planeopt.fw_successor_worker import read_message


def test_standard_cli_documents_scheduler_and_rejects_optional_combination(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["planeopt.mvp_server", "--help"])
    with pytest.raises(SystemExit) as help_exit:
        mvp_server.main()
    assert help_exit.value.code == 0
    assert "--routine-scheduler {static-v1,promoted-cg-v1}" in capsys.readouterr().out

    monkeypatch.setattr(sys, "argv", ["planeopt.mvp_server", "--routine-scheduler", PROMOTED_CG_SCHEDULER,
                                     "--routine-experiment", "stock-roll-v1"])
    with pytest.raises(SystemExit) as refused:
        mvp_server.main()
    assert refused.value.code == 2
    assert "cannot be combined with routine experiments" in capsys.readouterr().err
    with pytest.raises(ValueError, match="Unknown routine scheduler"):
        RoutineServerSettings(scheduler="unreviewed")


@pytest.mark.parametrize("pin", [KNOWN_NONSTOCK_AVL["avl-velsum64-v1"],
                                 "d447a86d1cfeda671a76523477fd2034b241d58393d36061deacf54ff455ebba"])
def test_promoted_scheduler_rejects_velocity_build_from_stock_route(tmp_path, pin):
    with pytest.raises(ValueError, match="known nonstock"):
        RoutineServerSettings(avl_path=tmp_path / "private-avl", avl_sha256=pin, scheduler=PROMOTED_CG_SCHEDULER)


def test_public_clients_cannot_override_the_server_scheduler(tmp_path, monkeypatch):
    from mcp.shared.memory import create_connected_server_and_client_session

    designs, catalog = tmp_path / "designs", tmp_path / "catalog"
    designs.mkdir()
    catalog.mkdir()
    (designs / "wing").mkdir()

    async def record_operator(*args, **kwargs):
        return {"selected": kwargs["routine_settings"].scheduler}

    monkeypatch.setattr(mvp_screen_service, "screen_design_request", record_operator)
    server = mvp_server.server(designs, catalog, routine_settings=RoutineServerSettings(scheduler=PROMOTED_CG_SCHEDULER))

    async def requests():
        async with create_connected_server_and_client_session(server) as client:
            tools = {tool.name: tool.inputSchema for tool in (await client.list_tools()).tools}
            arguments = dict(design_folder="wing", candidate_revision="r1", engine=ENGINE,
                             configuration=CONFIGURATION, preview=True)
            normal = await client.call_tool("screen_design", arguments)
            override = await client.call_tool("screen_design", {**arguments, "scheduler": STATIC_SCHEDULER})
            return tools, normal, override

    tools, normal, override = asyncio.run(requests())
    for name in ("screen_design", "investigate"):
        assert {"scheduler", "routine_scheduler"}.isdisjoint(tools[name]["properties"])
    assert not normal.isError and normal.structuredContent == {"selected": PROMOTED_CG_SCHEDULER}
    assert override.isError or override.structuredContent == normal.structuredContent


def test_preview_and_dispatched_request_share_scheduler_selection(tmp_path, monkeypatch):
    native = {"host": "solver-free-test", "flow5": None, "avl": {"sha256": "a" * 64}}
    models = {"profile": {"source": "fixture"}, "versions": {}, "vsm": {"status": "unavailable"}}
    resources = {"workers": 5, "cpu_slots": 8, "worker_memory_mib": 11904}
    mission = {"reference": {}, "installation": {}}
    draft = {"plan_fingerprint": "original-planner-fingerprint", "gaps": [], "resources": {}, "opening": ["cg"],
             "cases": [{"case_id": "cg", "category": "grid", "depends_on": []}],
             "work_bounds": {"task_dispatches": 1, "native_processes_started": 1}}
    monkeypatch.setattr(service, "native_bindings", lambda *args, **kwargs: native)
    monkeypatch.setattr(service, "resource_limits", lambda *args: resources)
    monkeypatch.setattr(service, "input_snapshot", lambda: nullcontext(tmp_path))
    monkeypatch.setattr(service.fingerprint, "require_unchanged_package", lambda: None)
    monkeypatch.setattr(service, "_capture_snapshot", lambda *args: (tmp_path, tmp_path, {}, lambda: None))
    monkeypatch.setattr(mvp_evaluate, "_read_bound_inputs", lambda *args: SimpleNamespace(hashes={}))
    monkeypatch.setattr(planner, "plan_routine", lambda *args, **kwargs: SimpleNamespace(mission=mission, preview=draft, roster=[]))
    monkeypatch.setattr(service, "model_bindings", lambda: models)
    monkeypatch.setattr(service, "_snapshot_hashes", lambda snapshot: {})
    monkeypatch.setattr(service, "check_binaries", lambda binding: None)

    class Dispatched(Exception):
        pass

    requests = []

    def capture(directory, *args):
        requests.append(read_message(directory, "request.json")["routine"])
        raise Dispatched

    monkeypatch.setattr(service, "_execute", capture)

    async def request(operator, *, preview, event=None):
        return await service.run_routine_request(tmp_path, "test", tmp_path, asyncio.Lock(),
                                                 configuration=CONFIGURATION, preview=preview,
                                                 server_settings=operator, event=event)

    ordinary = RoutineServerSettings()
    explicit = RoutineServerSettings(scheduler=STATIC_SCHEDULER)
    promoted = RoutineServerSettings(scheduler=PROMOTED_CG_SCHEDULER)
    unchanged, static, alternate = [asyncio.run(request(operator, preview=True)) for operator in (ordinary, explicit, promoted)]
    expected = {"policy": {**POLICY, "avl_claf": "1"}, "stock_avl_sha256": ordinary.avl_sha256, "profile": models["profile"], "flow5": None}
    assert unchanged == static
    assert static["configuration"] == {"id": CONFIGURATION, "fingerprint": fingerprint(expected)}
    assert set(static["plan_fingerprint_input"]) == {"planner_sha256", "mission_sha256", "configuration",
                                                   "resource_policy", "cases", "work_bounds"}
    assert static["plan_fingerprint"] == fingerprint(static["plan_fingerprint_input"])
    assert alternate["configuration"] == {"id": CONFIGURATION, "fingerprint": fingerprint({
        **expected, "policy": {**POLICY, "avl_claf": "1", "scheduler": PROMOTED_CG_SCHEDULER},
    })}
    assert alternate["plan_fingerprint_input"]["scheduler"] == PROMOTED_CG_SCHEDULER
    assert alternate["plan_fingerprint"] != static["plan_fingerprint"]
    assert all(alternate[key] == static[key] for key in ("cases", "work_bounds", "resources", "opening"))
    assert not requests

    for operator, expected_plan in ((explicit, static), (promoted, alternate)):
        events = []
        with pytest.raises(Dispatched):
            asyncio.run(request(operator, preview=False, event=events.append))
        bound = next(event for event in events if event["event"] == "plan_ready")
        assert bound["plan_fingerprint"] == expected_plan["plan_fingerprint"]
        assert bound["work_bounds"] == expected_plan["work_bounds"]
    assert "scheduler" not in requests[0]
    assert requests[1]["scheduler"] == PROMOTED_CG_SCHEDULER
    assert all(requests[0][key] == requests[1][key] for key in ("native", "mission", "roster", "opening", "resources"))


def test_worker_preserves_default_options_and_forwards_only_promoted_switch(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(worker, "check_binaries", lambda binding: None)
    monkeypatch.setattr(runtime, "run_routine", lambda *args, **kwargs: calls.append(kwargs["options"]) or {})
    for flag in (None, PROMOTED_CG_SCHEDULER):
        directory = tmp_path / (flag or "default")
        directory.mkdir()
        (directory / "dispatch.json").touch()
        request = {"native": {"avl": {"path": "must-not-execute", "sha256": "a" * 64}},
                   "mission": {}, "roster": [], "opening": [], "design": str(tmp_path), "catalog": str(tmp_path),
                   "run_id": "test", "resources": {"workers": 5, "cpu_slots": 8, "worker_memory_mib": 11904},
                   "cutoff": None, "selected": None}
        if flag is not None:
            request["scheduler"] = flag
        worker.compute(directory, request)
    base = {"configuration": CONFIGURATION, "avl_sha256": "a" * 64}
    assert calls == [base, {**base, "scheduler": PROMOTED_CG_SCHEDULER}]


@pytest.mark.skipif(sys.platform != "linux", reason="The production routine coordinator requires Linux")
def test_runtime_changes_priority_only_with_solver_free_pool(tmp_path, monkeypatch):
    from test_fw_successor_optional import direct_plan
    from test_fw_successor_optional_runtime import fixture as simulate_pool

    work = simulate_pool(monkeypatch)
    route = direct_plan()
    route.mission["signed_control_stops_deg"] = dict(left=[-18., 18.], right=[-18., 18.])
    binary = tmp_path / "must-not-execute"
    binary.write_bytes(b"test fixture, not a real executable")
    binary.chmod(0o700)
    controls = []
    original = fw_m5_schedule.run_ready_queue

    def capture(*args, **kwargs):
        controls.append({key: kwargs[key] for key in ("prioritize_cg", "earlier_cruise_parents", "workers", "switches")})
        return original(*args, **kwargs)

    monkeypatch.setattr(fw_m5_schedule, "run_ready_queue", capture)
    options = {"avl_sha256": sha256(binary.read_bytes()).hexdigest()}
    shared = dict(opening=route.preview["opening"], design=tmp_path, catalog_dir=tmp_path, avl_command=binary,
                  run_id="synthetic", workers=1, cpu_slots=1, memory_mib=9000)
    direct = runtime.run_routine(route.mission, route.roster, output=tmp_path / "static", options=options, **shared)
    first_work = sorted(work)
    work.clear()
    promoted = runtime.run_routine(route.mission, route.roster, output=tmp_path / "promoted",
                                   options={**options, "scheduler": PROMOTED_CG_SCHEDULER}, **shared)
    base = dict(earlier_cruise_parents=False, workers=1, switches=())
    assert controls == [{**base, "prioritize_cg": False}, {**base, "prioritize_cg": True}]
    assert first_work == sorted(work)
    assert direct["mission"]["identity"] == promoted["mission"]["identity"]
    assert direct["counts"] == promoted["counts"]
    assert direct["status"] == promoted["status"] == "completed"
    assert direct["counts"]["avl"]["native_attempts_started"] == 0
