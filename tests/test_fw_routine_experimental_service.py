"""Solver-free checks for the isolated experimental MCP service extension."""

import asyncio
import json
from pathlib import Path
from time import perf_counter

import pytest

from planeopt import fw_successor_routine_service as service
from planeopt.fw_successor_mission import fingerprint
from planeopt.fw_successor_routine_bindings import (
    CONFIGURATION, ENGINE, KNOWN_NONSTOCK_AVL, POLICY, STOCK_AVL_METHOD,
    RoutineServerSettings, require_configuration,
)
from planeopt.fw_successor_routine_events import RoutineEvents
from planeopt.fw_successor_routine_report import investigations


ROLL, POWER, REDUCED = "stock-roll-v1", "stock-powered-v1", "stock-reduced-v1"
HEX = "a" * 64
CONTRACT = Path(__file__).resolve().parents[1] / "docs/studies/fw-integration/m7/contract"


def validator():
    jsonschema = pytest.importorskip("jsonschema")
    from referencing import Registry, Resource

    stock = json.loads((CONTRACT / "schema-v1.json").read_bytes())
    experiment = json.loads((CONTRACT / "experimental-v1.json").read_bytes())
    registry = Registry().with_resource(
        "https://schemas.planeopt.invalid/fw-routine/schema-v1.json", Resource.from_contents(stock),
    )
    jsonschema.Draft202012Validator.check_schema(experiment)
    return jsonschema.Draft202012Validator(experiment, registry=registry)


def test_stock_configuration_identity_and_default_gate_are_unchanged():
    operator = RoutineServerSettings(experiments=(ROLL, POWER))
    assert require_configuration(CONFIGURATION, operator) is None
    assert require_configuration(ROLL, operator).configuration == ROLL
    for choice in (ROLL, POWER, REDUCED):
        with pytest.raises(ValueError, match="reserved"):
            require_configuration(choice)
    with pytest.raises(ValueError, match="reserved"):
        require_configuration(REDUCED, operator)
    with pytest.raises(ValueError, match="requires explicit"):
        require_configuration(None, operator)
    with pytest.raises(ValueError, match="Unknown optional"):
        RoutineServerSettings(experiments=(CONFIGURATION,))
    for pin in (KNOWN_NONSTOCK_AVL["avl-velsum64-v1"],
                "d447a86d1cfeda671a76523477fd2034b241d58393d36061deacf54ff455ebba"):
        with pytest.raises(ValueError, match="nonstock"):
            RoutineServerSettings(avl_path=Path("untrusted"), avl_sha256=pin)
    models = {"profile": {"source": "fixture"}}
    native = {"flow5": None}
    old = {"policy": {**POLICY, "avl_claf": "1"}, "stock_avl_sha256": operator.avl_sha256, "profile": models["profile"], "flow5": None}
    assert service._configuration(CONFIGURATION, operator, native, models) == {
        "id": CONFIGURATION, "fingerprint": fingerprint(old),
    }
    experiment = require_configuration(ROLL, operator)
    result = service._configuration(ROLL, operator, native, models, experiment)
    assert result == {"id": ROLL, "fingerprint": fingerprint({
        **old, "policy": {**POLICY, "avl_claf": "1", **experiment.binding(), "native_method": STOCK_AVL_METHOD},
    })}


def test_service_passes_only_explicitly_enabled_policy_to_the_bound_request(tmp_path, monkeypatch):
    calls = []

    def capture(*args):
        calls.append((args[6], args[-1]))
        return {"draft": True}

    monkeypatch.setattr(service, "_run_bound", capture)

    async def request(config, operator):
        return await service.run_routine_request(
            tmp_path, "r1", tmp_path, asyncio.Lock(), preview=True, configuration=config,
            server_settings=operator,
        )

    with pytest.raises(ValueError, match="reserved"):
        asyncio.run(request(ROLL, RoutineServerSettings()))
    with pytest.raises(ValueError, match="requires explicit"):
        asyncio.run(request(None, RoutineServerSettings(experiments=(ROLL,))))
    assert not calls
    assert asyncio.run(request(CONFIGURATION, RoutineServerSettings(experiments=(ROLL,)))) == {"draft": True}
    assert asyncio.run(request(ROLL, RoutineServerSettings(experiments=(ROLL,)))) == {"draft": True}
    assert calls[0] == (CONFIGURATION, None)
    assert calls[1][0] == calls[1][1].configuration == ROLL


def test_experimental_recheck_uses_explicit_direct_cap_and_removes_screen_only_seed():
    row = dict(case_id="full", mode="full", condition={"speed_m_s": 8}, support="direct",
               depends_on=["off"], direct_recheck_depends_on=[], max_native_invocations=3,
               direct_recheck_native_limit=12)
    plan = {"cases": [row], "work_bounds": {"trim_states_per_case": 12}}
    selected, bounds = service._investigation_scope(plan, ["full"], {})
    assert selected == ["full"]
    assert bounds["native_processes_started"] == 12
    menu = investigations(plan, [row], {"full": {"execution": "dispatched"}})
    selection = menu[0]["cases"][0]
    assert selection["prerequisites"] == []
    assert selection["work_bounds"]["native_processes_started"] == 12


def test_public_estimate_retraction_preserves_sources_and_counts_each_generation_once():
    seen = []
    events = RoutineEvents(perf_counter(), seen.append, experiment_configuration=ROLL, estimate_stream=True)
    declared = {"role": "launch", "pitch_setting": "low", "speed_m_s": 8., "signed_helix_target": -.07}
    events.planned = {"roll": {"category": "roll", "condition": declared, "depends_on": ["climb"]},
                      "climb": {"category": "launch"}}
    events.emit("submitted", engine=ENGINE, configuration=ROLL)
    events.runtime(dict(event="case_accounted", case_id="climb", support="direct", observation_sha256=HEX))
    assert "observation_sha256" not in seen[-1]
    estimate = dict(event="observation", observation_kind="signed-roll-estimate", support="estimated",
                    provisional=True, case_id="roll", source_ids=["climb"], source_sha256=HEX,
                    sign=-1, authority_basis="direct aerodynamic diagnostic", diagnostic_common_roll_deg=8.,
                    estimate={"status": "estimated"}, **declared)
    with pytest.raises(RuntimeError, match="unbound provisional signed roll estimate"):
        events.runtime(dict(estimate, observation_id="wrong-sign", sign=1))
    for invalid in (None, 0., float("nan"), float("inf"), -float("inf")):
        declared["signed_helix_target"] = invalid
        with pytest.raises(RuntimeError, match="unbound provisional signed roll estimate"):
            events.runtime(dict(estimate, observation_id="bad-target"))
    declared["signed_helix_target"] = -.07
    for bad_hash in (None, "f" * 64):
        with pytest.raises(RuntimeError, match="unbound provisional signed roll estimate"):
            events.runtime(dict(estimate, observation_id="bad-digest", source_sha256=bad_hash))
    events.estimate_source_digests.clear()
    with pytest.raises(RuntimeError, match="unbound provisional signed roll estimate"):
        events.runtime(dict(estimate, observation_id="missing-accounted-digest"))
    events.estimate_source_digests["climb"] = HEX
    events.runtime(dict(estimate, observation_id="roll:1"))
    events.runtime(dict(event="retraction", observation_id="roll:1", reason="Common travel tightened", case_id="roll"))
    events.runtime(dict(estimate, observation_id="roll:2"))
    events.runtime(dict(event="case_accounted", case_id="roll", execution="estimate-only",
                        estimate_observation_id="roll:2"))
    assert seen[-1]["counters"]["estimates_published"] == 2
    assert seen[-1]["source_ids"] == ["climb"]
    assert seen[-1]["estimate_observation_id"] == "roll:2"
    assert "milestone" not in seen[2] and not events.milestones and not events.active_estimates
    check = validator()
    for row in seen:
        check.validate(row)
    assert not check.is_valid({**seen[0], "configuration": CONFIGURATION})


def test_experimental_request_schema_keeps_unreviewed_and_implicit_ids_out():
    check = validator()
    request = dict(name="screen_design", arguments=dict(
        engine=ENGINE, configuration=POWER, candidate_revision="b06", design_folder="flying-wing-1",
    ))
    check.validate(request)
    request["arguments"]["configuration"] = "avl-velsum64-v1"
    assert not check.is_valid(request)
    del request["arguments"]["configuration"]
    assert not check.is_valid(request)



def test_real_mcp_solver_free_previews_remain_method_bound(monkeypatch):
    import os

    root = os.environ.get("PLANEOPT_M7_B06_INPUTS")
    if not root:
        pytest.skip("Set PLANEOPT_M7_B06_INPUTS to the staged public B06 inputs")
    pytest.importorskip("mcp")
    from jsonschema import Draft202012Validator
    from mcp.shared.memory import create_connected_server_and_client_session
    from planeopt.mvp_runtime import ComputeSettings
    from planeopt.mvp_server import server

    def forbidden(*args):
        pytest.fail("A preview attempted native execution")

    monkeypatch.setattr(service, "_execute", forbidden)
    root = Path(root)
    mcp = server(root / "designs", root / "catalog", ComputeSettings("custom", 2, False),
                 routine_settings=RoutineServerSettings(experiments=(POWER,)))
    argument = dict(
        design_folder="flying-wing-1", candidate_revision="b06", engine=ENGINE, preview=True,
    )
    stock = Draft202012Validator(json.loads((CONTRACT / "schema-v1.json").read_bytes()))
    experimental = validator()

    async def run():
        async with create_connected_server_and_client_session(mcp) as client:
            default = await client.call_tool("screen_design", {**argument, "configuration": CONFIGURATION})
            selected = await client.call_tool("screen_design", {**argument, "configuration": POWER})
            blocked = await client.call_tool("screen_design", {**argument, "configuration": ROLL})
            assert not default.isError and not selected.isError and blocked.isError
            direct, powered = default.structuredContent, selected.structuredContent
            stock.validate(direct)
            experimental.validate(powered)
            assert direct["configuration"]["id"] == CONFIGURATION and powered["configuration"]["id"] == POWER
            assert {row["case_id"] for row in direct["cases"]} == {row["case_id"] for row in powered["cases"]}
            assert powered["work_bounds"]["native_processes_started"] < direct["work_bounds"]["native_processes_started"]
            assert powered["plan_fingerprint"] != direct["plan_fingerprint"]

    asyncio.run(run())


def test_menu_and_admission_share_transitive_direct_prerequisites():
    def case(key, dependencies, cap, **fields):
        return {**dict(case_id=key, condition={}, mode="off", support="unresolved", depends_on=dependencies,
                       max_native_invocations=cap), **fields}

    roll = case("roll", ["estimate-parent", "declared"], 9, mode="roll", support="estimated")
    plan = dict(cases=[roll, case("estimate-parent", ["missing", "inherited"], 3, direct_recheck_native_limit=12),
                       case("declared", [], 0, gap="No declared speed"), case("missing", [], 2),
                       case("inherited", [], 3)], work_bounds=dict(trim_states_per_case=12))
    previous = {
        "roll": dict(execution="estimate-only"),
        "estimate-parent": dict(execution="estimate-only", state={"status": "supported"}),
        "declared": dict(execution="declared-gap", dispatch_gap="No declared speed"),
        "inherited": dict(execution="dispatched", state={"status": "supported"}),
    }
    for absent, dependencies in ((False, ["estimate-parent", "missing"]),
                                 (True, ["estimate-parent", "declared", "missing"])):
        if absent:
            del previous["declared"]
        menu = investigations(plan, [roll], previous)[0]["cases"][0]
        scoped, bounds = service._investigation_scope(plan, ["roll"], previous)
        assert menu["missing_dependencies"] == scoped[1:] == dependencies
        assert menu["work_bounds"] == {key: bounds[key] for key in menu["work_bounds"]}
        assert bounds["native_processes_started"] == 23 and bounds["task_dispatches"] == 3
        assert bounds["logical_cases"] == 1 + len(dependencies)


def test_mcp_publishes_runtime_roll_estimate_then_direct_child(tmp_path, monkeypatch):
    import os
    from hashlib import sha256
    from shutil import copytree

    source = os.environ.get("PLANEOPT_M7_B19_INPUTS")
    if not source:
        pytest.skip("Set PLANEOPT_M7_B19_INPUTS to the staged public B19 inputs")
    pytest.importorskip("mcp")
    from mcp.shared.memory import create_connected_server_and_client_session
    from planeopt.fw_successor_routine_worker import compute
    from planeopt.fw_successor_worker import read_message
    from planeopt.mvp_server import server
    from test_fw_successor_optional_runtime import fixture as simulate_runtime

    model_calls = simulate_runtime(monkeypatch)
    source = Path(source)
    design = tmp_path / "designs/flying-wing-1"
    catalog = tmp_path / "catalog"
    copytree(source / "designs/flying-wing-1", design)
    copytree(source / "catalog", catalog)
    binary = tmp_path / "never-launched"
    binary.write_bytes(b"subprocesses are prohibited by the runtime test double")
    binary.chmod(0o700)
    pin = sha256(binary.read_bytes()).hexdigest()
    operator = RoutineServerSettings(avl_path=binary, avl_sha256=pin, experiments=(ROLL,))
    original_models = service.model_bindings

    def models():
        return {**original_models(), "vsm": {"status": "unavailable"}}

    monkeypatch.setattr(service, "model_bindings", models)
    monkeypatch.setattr(service, "resource_limits", lambda *_: dict(
        workers=1, cpu_slots=1, memory_mib=8192, worker_memory_mib=7808,
        coordinator_memory_mib=384, math_threads_per_worker=1,
    ))
    invocations = []

    def execute(directory, events, *_):
        invocation = read_message(directory, "request.json")["routine"]
        invocations.append(invocation["selected"])
        (directory / "dispatch.json").touch()
        compute(directory, invocation)
        for line in (directory / "events.jsonl").read_text().splitlines():
            events.runtime(json.loads(line))
        return read_message(directory, "routine-result.json"), {"solver_free": True}

    monkeypatch.setattr(service, "_execute", execute)
    mcp = server(design.parent, catalog, routine_settings=operator)
    request = json.loads((CONTRACT.parent / "workflow/requests/b19-screen.json").read_bytes())["arguments"]
    request["configuration"] = ROLL
    request["mission_declaration"]["launch"].append({"id": "undeclared", "speed_m_s": None})
    check = validator()

    async def run():
        async with create_connected_server_and_client_session(mcp) as client:
            async def call(tool, progress=None, **args):
                reply = await client.call_tool(tool, args, progress_callback=progress)
                assert not reply.isError, reply.content
                return reply.structuredContent

            events = []

            async def collect(_progress, _total, message):
                events.append(json.loads(message))

            parent = await call("screen_design", collect, **request)
            check.validate(parent)
            assert parent["status"] == "completed"
            assert parent["work"]["actual"]["native_processes_started"] == 0
            estimates = {row["case_id"]: row for row in parent["cases"] if row["support"] == "estimated"}
            assert estimates
            candidates = next(group["cases"] for group in parent["investigations"] if group["id"] == "direct_roll")
            selected = next(entry for entry in candidates if entry["case_id"] in estimates and not entry["missing_dependencies"])
            case_id = selected["case_id"]
            assert any(".undeclared." in dependency for dependency in selected["prerequisites"])
            prior = estimates[case_id]
            assert any(row.get("observation_id") == prior["estimate_observation_id"] and row.get("provisional")
                       for row in events)
            assert any(row.get("estimate_observation_id") == prior["estimate_observation_id"]
                       and row.get("support") == "estimated" for row in events)
            path = Path(parent["result"])
            parent_bytes = path.read_bytes()
            model_calls.clear()
            child_events = []

            async def collect_child(_progress, _total, message):
                child_events.append(json.loads(message))

            child = await call("investigate", collect_child, design_folder=design.name, run_id=parent["run_id"],
                               engine=ENGINE, configuration=ROLL, requests=[{"id":"direct_roll", "cases":[case_id]}])
            check.validate(child)
            assert child["parent_run_id"] == parent["run_id"] and child["investigation"]["dependencies"] == []
            assert child["work"]["bounds"]["native_processes_started"] == selected["work_bounds"]["native_processes_started"] == 9
            assert invocations == [None, [case_id]] and model_calls == [(case_id, ("roll",), True)]
            directly_checked = next(row for row in child["cases"] if row["case_id"] == case_id)
            assert directly_checked["support"] == "direct" and "estimate_observation_id" not in directly_checked
            assert all(row.get("observation_kind") != "signed-roll-estimate" for row in child_events)
            assert parent_bytes == path.read_bytes()
            saved = await call("get_evaluation", design_folder=design.name, run_id=child["run_id"])
            assert saved["investigation"] == child["investigation"]

    asyncio.run(run())
