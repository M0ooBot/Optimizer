"""Offline MCP, publication and saved-reader integration on an authenticated public export."""

import asyncio
import json
from hashlib import sha256
from pathlib import Path
import os
from shutil import copytree

import pytest

from planeopt.fw_results_observation import observation_summary
from planeopt.fw_successor_mission import fingerprint
from planeopt.fw_successor_routine_bindings import STOCK_AVL_SHA256
from planeopt.fw_successor_runtime_evidence import put_evidence
from planeopt.fw_successor_worker import read_message
from test_fw_successor_routine_plan import declaration, inputs as planner_inputs, point
from test_fw_successor_store import _strip


def _synthetic_record(row, mission, *, thrust):
    condition = row["condition"]
    physical = dict(model="inviscid AVL without propulsion", speed_ms=condition["speed_m_s"],
                    **condition["atmosphere"])
    coordinates = dict(thrust_axis_geometry=mission["installation"]["motor"]["thrust_axis_xyz"],
                       thrust_point_geometry_m=mission["installation"]["motor"]["thrust_point_xyz_m"])
    strips = [
        dict(_strip(index), surface=surface, force_wind_n=[0., 0., -.5],
             edge_start_xyz_m=[0., lo, 0.], edge_end_xyz_m=[0., hi, 0.])
        for index, (lo, hi, surface) in enumerate([(-.3, 0., "wing left"), (0., .3, "wing right")], start=1)
    ]
    commands = b"synthetic native commands; no executable was launched\n"
    installed = dict(mode=row["mode"], thrust_n=thrust, thrust_body_n=[thrust, 0., 0.],
                     thrust_moment_body_nm=[0., 0., 0.], **coordinates)
    state = dict(
        state_id=1, status="supported", aero_status="supported", mode=row["mode"],
        condition=physical, aerodynamic_input=physical, installed_propulsion=installed,
        thrust_n=thrust, thrust_body_n=[thrust, 0., 0.], thrust_moment_body_nm=[0., 0., 0.],
        loads=dict(condition=physical, support="available", strips=strips),
        avl=dict(source_sha256={"commands.txt": sha256(commands).hexdigest()}),
    )
    checks = {"W3": {"assessment": "marginal", "worst_margin": -.03, "units": "deg"}}
    return _save_row(row, state, checks, execution="dispatched", counts={"operating_points": 1}), commands


def _save_row(row, state, checks, *, execution, counts=None):
    return dict(row, state=state, checks=checks, execution=execution, shared_from=None, counts=counts or {},
                observation_hashes=dict(full=fingerprint(state), summary=fingerprint(observation_summary(state))))


def test_mcp_full_public_record_then_deduplicated_child(tmp_path, monkeypatch):
    if not (pinned := os.environ.get("PLANEOPT_M7_B19_INPUTS")):
        pytest.skip("Set PLANEOPT_M7_B19_INPUTS to the verified public aircraft input snapshot")
    pytest.importorskip("mcp")
    from jsonschema import Draft202012Validator
    from mcp.shared.memory import create_connected_server_and_client_session
    from planeopt import fw_successor_routine_service as service
    from planeopt.mvp_server import server

    schema_path = Path(__file__).resolve().parents[1] / "docs/studies/fw-integration/m7/contract/schema-v1.json"
    validator = Draft202012Validator(json.loads(schema_path.read_bytes()))
    fixture = Path(pinned)
    design = tmp_path / "designs/flying-wing-1"
    catalog = tmp_path / "catalog"
    copytree(fixture / "designs/flying-wing-1", design)
    copytree(fixture / "catalog", catalog)
    monkeypatch.setattr(service, "native_bindings", lambda *_args, **_kwargs: {
        "host": "linux", "avl": {"path": "synthetic", "sha256": STOCK_AVL_SHA256}, "flow5": None, "gaps": [],
    })
    monkeypatch.setattr(service, "check_binaries", lambda *_args: None)
    monkeypatch.setattr(service, "resource_limits", lambda *_args: dict(
        workers=5, cpu_slots=8, memory_mib=8192, worker_memory_mib=7808,
        coordinator_memory_mib=384, math_threads_per_worker=1,
    ))
    invocations = []
    off = "warm-expected.cruise.pack_forward.off"
    on = "warm-expected.cruise.pack_forward.level"

    def executor(directory, events, *_args):
        request = read_message(directory, "request.json")["routine"]
        prior = read_message(directory, "prior.json")
        selected = request["selected"]
        invocations.append(selected)
        records = dict(prior["mission"]["records"]) if prior else {}
        components = {}
        for row in request["roster"]:
            key = row["id"]
            if selected is not None and key not in selected:
                continue
            if key in (off, on):
                observation, commands = _synthetic_record(row, request["mission"], thrust=0. if key == off else .3)
                raw = put_evidence(directory / "scratch", commands)
                state = put_evidence(directory / "scratch", observation["state"])
                components[key] = {
                    "case": put_evidence(directory / "scratch", observation),
                    "attempts": {"1": {"native": {"commands.txt": raw}, "states": [state]}},
                }
                records[key] = observation
                events.runtime(dict(event="case_dispatched", case_id=key))
                events.runtime(dict(event="case_accounted", case_id=key, status="supported", support="marginal"))
            else:
                records[key] = _save_row(row, {"status": "unresolved", "gap": "Synthetic uncovered case"}, {},
                                         execution="declared-gap")
        return dict(
            status="completed", evidence=components, mission={"records": records, "report": {}, "omitted": []},
            counts={"synthetic": True, "actual_native_invocations": 0}, trace={}, omissions={},
        ), {"synthetic": True}

    monkeypatch.setattr(service, "_execute", executor)
    mcp = server(design.parent, catalog)
    arguments = dict(design_folder=design.name, candidate_revision="b19", engine="fw-successor-routine-v1",
                     configuration="stock-direct-v1")

    async def exercise():
        async with create_connected_server_and_client_session(mcp) as client:
            async def call(name, **options):
                reply = await client.call_tool(name, options)
                assert not reply.isError, reply.content
                return reply.structuredContent

            preview = await call("screen_design", **arguments, preview=True)
            full = await call("screen_design", **arguments)
            validator.validate(preview)
            validator.validate(full)
            assert invocations == [None]
            assert full["plan_fingerprint_input"] == preview["plan_fingerprint_input"]
            assert full["plan_fingerprint"] == preview["plan_fingerprint"]
            assert full["work"]["method_counts"]["actual_native_invocations"] == 0
            assert full["work"]["actual"]["logical_cases_accounted"] == len(preview["cases"])
            run = dict(design_folder=design.name, run_id=full["run_id"])
            parent_path = Path(full["evidence"]["result"])
            parent_bytes = parent_path.read_bytes()
            index = await call("list_results", **run, case_id=off)
            assert index["run"]["engine"] == arguments["engine"]
            point = await call("get_operating_point", **run, case_id=off)
            assert point["case"]["point"]["state"]["installed_propulsion"]["thrust_n"] == 0
            assert "power_mode" not in point["case"]["point"]["state"]["aerodynamic_input"]
            span = await call("get_spanwise_data", **run, case_id=off, evidence_id=f"{off}:native-strips")
            assert span["columns"]["force_wind_n"] == "N" and len(span["rows"]) == 2
            raw = await call("get_raw_solver_output", **run, case_id=off, artifact_id="1:commands.txt")
            assert raw["verification"] == "on_read"
            assert any(case["case_id"] == on for group in (await call("list_investigations", **run))["investigations"]
                       for case in group["cases"])
            investigation = {**run, "engine": arguments["engine"], "configuration": arguments["configuration"]}
            mixed = await client.call_tool("investigate", dict(investigation, requests=[
                {"id": "direct_powered", "cases": [on, "nonexistent"]},
            ]))
            assert mixed.isError and invocations == [None]
            child = await call("investigate", **investigation,
                               requests=[{"id": "direct_powered", "cases": [on, on]}])
            validator.validate(child)
            assert invocations == [None, [on]]
            assert child["parent_run_id"] == full["run_id"]
            assert child["input_hashes"]["parent_result_sha256"] == sha256(parent_bytes).hexdigest()
            assert parent_path.read_bytes() == parent_bytes
            recovered = await call("get_evaluation", design_folder=design.name, run_id=child["run_id"])
            assert recovered["investigation"]["selected"] == [on]
            inherited = await call("get_operating_point", design_folder=design.name, run_id=child["run_id"], case_id=off)
            assert inherited["case"]["point"] == point["case"]["point"]

    asyncio.run(exercise())


def test_v2_mcp_preview_and_saved_reopen_on_small_fixture(tmp_path, monkeypatch, planner_inputs):
    pytest.importorskip("mcp")
    jsonschema = pytest.importorskip("jsonschema")
    from mcp.shared.memory import create_connected_server_and_client_session
    from referencing import Registry, Resource

    from planeopt import fw_successor_routine_service as service, mvp_evaluate
    from planeopt.fw_successor_routine_bindings import ENGINE, RoutineServerSettings
    from planeopt.mvp_server import server

    design = tmp_path / "designs/wing"
    catalog = tmp_path / "catalog"
    design.mkdir(parents=True)
    catalog.mkdir()
    fixture_bytes = b"solver-free routine-planner fixture"
    input_hash = sha256(fixture_bytes).hexdigest()
    planner_inputs.hashes = {name: input_hash for name in planner_inputs.hashes}

    def capture(_design, _revision, _catalog, snapshot):
        snapshot.mkdir()
        (snapshot / "fixture.txt").write_bytes(fixture_bytes)
        return snapshot, catalog, {"fixture.txt": input_hash}, lambda: None

    monkeypatch.setattr(service, "_capture_snapshot", capture)
    monkeypatch.setattr(mvp_evaluate, "_read_bound_inputs", lambda *_args: planner_inputs)
    monkeypatch.setattr(service.fingerprint, "_package_digest", lambda: bytes.fromhex(input_hash))
    monkeypatch.setattr(service.fingerprint, "_digest_package_files", lambda: bytes.fromhex(input_hash))
    monkeypatch.setattr(service, "native_bindings", lambda *_args, **_kwargs: {
        "host": "linux", "avl": {"path": "synthetic", "sha256": STOCK_AVL_SHA256}, "flow5": None, "gaps": [],
    })
    monkeypatch.setattr(service, "check_binaries", lambda *_args: None)
    monkeypatch.setattr(service, "resource_limits", lambda *_args: dict(
        workers=1, cpu_slots=1, memory_mib=8192, worker_memory_mib=7808,
        coordinator_memory_mib=384, math_threads_per_worker=1,
    ))
    monkeypatch.setattr(service, "model_bindings", lambda: {
        "profile": {"source": "fixture"}, "versions": {}, "vsm": {"status": "unavailable"},
    })

    methods = ("stock-direct-v2", "stock-powered-v2", "stock-roll-v2", "stock-reduced-v2")
    operator = RoutineServerSettings(experiments=methods)
    executed = []

    def executor(directory, events, *_args):
        request = read_message(directory, "request.json")["routine"]
        executed.append(request["experiment"]["configuration"])
        picked = next(row for row in request["roster"] if row["phase"] == "launch" and row["mode"] == "off")
        case_id = picked["id"]
        observation, _ = _synthetic_record(picked, request["mission"], thrust=0.)
        state = {key: value for key, value in observation["state"].items() if key != "avl"}
        observation = _save_row(picked, state, observation["checks"], execution="dispatched")
        records = {}
        for row in request["roster"]:
            records[row["id"]] = observation if row["id"] == case_id else _save_row(
                row, {"status": "unresolved", "gap": "Synthetic uncovered case"}, {}, execution="declared-gap",
            )
        events.runtime(dict(event="case_dispatched", case_id=case_id))
        events.runtime(dict(event="case_accounted", case_id=case_id, status="supported"))
        evidence = {case_id: {
            "case": put_evidence(directory / "scratch", observation), "attempts": {},
        }}
        return dict(status="completed", mission={"records": records, "report": {}, "omitted": []},
                    evidence=evidence, counts={}, trace={}, omissions={}), {"solver_free": True}

    monkeypatch.setattr(service, "_execute", executor)
    study = Path(__file__).resolve().parents[1] / "docs/studies/fw-integration/m7"
    stock_schema = json.loads((study / "contract/schema-v1.json").read_bytes())
    recovery_schema = json.loads((study / "recovery/experimental-v2.json").read_bytes())
    registry = Registry().with_resource(
        "https://schemas.planeopt.invalid/fw-routine/schema-v1.json", Resource.from_contents(stock_schema),
    )
    validator = jsonschema.Draft202012Validator(recovery_schema, registry=registry)
    arguments = dict(
        design_folder=design.name, candidate_revision="example", engine=ENGINE,
        mission_declaration=declaration("example", launch=[point(8., name="initial")]),
    )

    async def exercise():
        async def call(client, name, **options):
            reply = await client.call_tool(name, options)
            assert not reply.isError, reply.content
            return reply.structuredContent

        async with create_connected_server_and_client_session(server(design.parent, catalog)) as client:
            disabled = await client.call_tool("screen_design", {
                **arguments, "configuration": methods[0], "preview": True,
            })
            assert disabled.isError and "reserved" in str(disabled.content)

        async with create_connected_server_and_client_session(
            server(design.parent, catalog, routine_settings=operator),
        ) as client:
            configurations, plans = {}, {}
            roster = None
            for method in methods:
                preview = await call(client, "screen_design", **arguments, configuration=method, preview=True)
                validator.validate(preview)
                assert preview["configuration"]["id"] == method
                case_ids = {case["case_id"] for case in preview["cases"]}
                roster = case_ids if roster is None else roster
                assert roster == case_ids
                configurations[method] = preview["configuration"]["fingerprint"]
                plans[method] = preview["plan_fingerprint"]
            assert len(set(configurations.values())) == len(set(plans.values())) == len(methods)
            assert not executed

            full = await call(client, "screen_design", **arguments, configuration="stock-roll-v2")
            validator.validate(full)
            assert full["configuration"]["fingerprint"] == configurations["stock-roll-v2"]
            assert full["plan_fingerprint"] == plans["stock-roll-v2"]
            assert full["work"]["actual"]["native_processes_started"] == 0
            assert full["bindings"]["experiment"]["direct_powered_method"] == "stock-avl-direct-delivered-thrust-v2"
            result_path = Path(full["result"])
            assert result_path.is_file() and (result_path.parent / "inputs/fixture.txt").read_bytes() == fixture_bytes
            case_id = next(row["case_id"] for row in full["cases"] if row["category"] == "launch"
                           and row["support"] == "direct")
            wrong_method = await client.call_tool("investigate", dict(
                design_folder=design.name, run_id=full["run_id"], engine=ENGINE,
                configuration="stock-direct-v2", requests=[{"id": "direct_powered", "cases": [case_id]}],
            ))
            assert wrong_method.isError and "parent engine and configuration" in str(wrong_method.content)

        async with create_connected_server_and_client_session(server(design.parent, catalog)) as reader:
            address = dict(design_folder=design.name, run_id=full["run_id"])
            saved = await call(reader, "get_evaluation", **address)
            validator.validate(saved)
            assert saved["configuration"] == full["configuration"]
            assert saved["plan_fingerprint"] == full["plan_fingerprint"]
            listed = await call(reader, "list_results", **address, case_id=case_id)
            assert listed["run"]["run_id"] == full["run_id"]
            observed = await call(reader, "get_operating_point", **address, case_id=case_id)
            assert observed["case"]["point"]["state"]["installed_propulsion"]["thrust_n"] == 0.
        assert executed == ["stock-roll-v2"]

    asyncio.run(exercise())
