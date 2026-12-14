"""The screen service shares the evaluation queue and publishes immutable attributed evidence."""

import asyncio
from contextlib import contextmanager
import json
from pathlib import Path
import shutil
from threading import Event
from types import SimpleNamespace

import pytest

from planeopt import mvp_evaluate, mvp_runtime, mvp_screen_service as screening, mvp_server
from planeopt.mvp_candidate import content_hash
from planeopt.mvp_fw_avl import avl_execution
from planeopt.mvp_fw_screen import WARM_STALL_ID, finish_cg_screen, make_stall_guard
from planeopt.mvp_power import catalog_parts
from planeopt.mvp_runtime import ComputeSettings, EvaluationRuntime, InfrastructureFailure, TaskResult, active_runtime
from planeopt.mvp_server import compare, server
from test_fw_bundle_contract import EXAMPLE
from test_mvp_fw_candidate import _light_evidence
from test_mvp_fw_development import flight_doubles
from test_mvp_fw_screen import _outcomes, _plan, _trim
from test_mvp_service import CATALOG, REPO, _candidate, design


CATALOG_ROWS = [dict(id="stall", cases=[{"id": "warm/expected"}], missing_dependencies=[], time_estimate_s=None,
                     time_estimate_basis="unknown")]


def _row(category, criterion, case, condition, value, margin):
    return dict(category=category, criterion=criterion, case_id=case, state="direct", coverage="screened",
                outcome="pass" if margin >= 0 else "fail", method="direct", evidence_resolved=True, units="m/s",
                condition=condition, margin=margin, task_ids=[case], declaration="declared",
                thresholds={"max": 12.}, row=dict(reason="Test evidence", value=value, margin=margin))


def _development(speed, *, selected):
    stall = _row("stall", "stall_speed", "warm/expected", {"day": "warm"}, speed, 12. - speed)
    cg = _row("cg", "cg_grid", "all", {"day": "warm", "phase": "cruise", "speed_ms": 12.}, 1., 1.)
    cg["row"]["grid_status"] = "candidate"
    categories = [dict(id=identifier, evidence=rows, coverage="screened", outcome="pass", criteria=[],
                       missing_prerequisites=[], coverage_counts={})
                  for identifier, rows in (("stall", [stall]), ("cg", [] if selected else [cg]))]
    selected_outcomes = [dict(id="stall", cases=[dict(case_id="warm/expected", state="completed",
                                                       evidence=[dict(category="stall", criterion="stall_speed",
                                                                      case_id="warm/expected")], task_ids=["stall"])])]
    return dict(status="completed", categories=categories, investigations=CATALOG_ROWS, tasks=[{"id": "stall"}],
                selections=selected or [], selected_outcomes=selected_outcomes if selected else [],
                remaining_selections=[], remaining_checks=[], coverage_complete=True, cg_screen=None,
                stall_day_outcomes={"warm": {"state": "scoped", "full_day": False}}, unsupported_criteria=[])


@pytest.fixture
def service(design, monkeypatch):
    pytest.importorskip("mcp")
    _candidate(design)
    provenance = dict(model_sha256="model", avl_executable_sha256="avl", solver_versions={"avl": "3.52"},
                      avl_execution=avl_execution(), model_settings={"stall": {"mesh": (10, 20)}})
    prepared = SimpleNamespace(avl_command="avl", input_hashes={"manifest": "digest"}, provenance=provenance)
    monkeypatch.setattr(screening, "prepare_flying_wing_screen", lambda *args: prepared)
    monkeypatch.setattr(screening, "investigation_catalog", lambda _: CATALOG_ROWS)
    monkeypatch.setattr(screening, "_bound_avl", lambda: ("avl", "avl"))
    monkeypatch.setattr(screening.fingerprint, "require_unchanged_package", lambda: None)
    return server(design.parent, CATALOG)


@pytest.fixture
def flying_wing_service(tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    design = tmp_path / "flying-wing-1"
    (design / "geometry").mkdir(parents=True)
    for name in ("intent.yaml", "workbook.xlsx"):
        shutil.copyfile(REPO / "designs" / design.name / name, design / name)
    revision = design / "geometry" / EXAMPLE.name
    shutil.copytree(EXAMPLE, revision)
    _light_evidence(revision, content_hash((design / "workbook.xlsx").read_bytes()),
                    content_hash(json.dumps(catalog_parts(CATALOG), sort_keys=True).encode()))

    def bound_avl():
        return "available-for-fixture", "solver-digest"

    monkeypatch.setattr(mvp_evaluate, "_bound_avl", bound_avl)
    monkeypatch.setattr(screening, "_bound_avl", bound_avl)
    monkeypatch.setattr(screening.fingerprint, "solver_versions", lambda *_: {"avl": "3.52-fixture"})
    monkeypatch.setattr(EvaluationRuntime, "_process_scheduler",
                        lambda self: pytest.fail("A process scheduler started for an expired screen"))
    return design, server(design.parent, CATALOG, ComputeSettings("custom", 1, False))


@pytest.fixture
def clock(monkeypatch):
    clock = SimpleNamespace(now=0.)
    for module in (mvp_server, screening, mvp_runtime):
        monkeypatch.setattr(module, "perf_counter", lambda: clock.now)
    return clock


async def _call(service, design, tool, **kwargs):
    _, structured = await service.call_tool(tool, {"design_folder": design.name, **kwargs})
    return structured


def test_parent_child_uses_new_evidence_and_keeps_the_parent_immutable(design, service, monkeypatch):
    runs = []

    def develop(prepared, *, requests):
        runs.append(requests)
        return _development(13. if requests else 10., selected=requests)

    monkeypatch.setattr(screening, "run_development", develop)

    async def exercise():
        parent = await _call(service, design, "screen_design", candidate_revision="sampled")
        parent_path = Path(parent["result"])
        parent_before = parent_path.read_bytes()
        listed = await _call(service, design, "list_investigations", run_id=parent["run_id"])
        assert listed["investigations"][0]["id"] == "stall"
        with pytest.raises(Exception, match="unknown investigation.*out-of-scope"):
            await _call(service, design, "investigate", run_id=parent["run_id"], requests=[
                dict(id="typo", cases=["a"]), dict(id="stall", cases=["cold/expected"]),
            ])
        selection = {"id": "stall", "cases": ["warm/expected"]}
        child = await _call(service, design, "investigate", run_id=parent["run_id"], requests=[selection, selection])
        record = await _call(service, design, "get_evaluation", run_id=child["run_id"])
        assert child["parent_id"] == parent["run_id"]
        assert record["requested"] == [selection, selection] and runs == [None, [selection]]
        assert record["cumulative"]["lineage"] == [parent["run_id"], child["run_id"]]
        stall, cg = record["cumulative"]["evidence"]
        assert stall["source_run_id"] == child["run_id"] and stall["outcome"] == "fail"
        assert stall["previous"][0]["source_run_id"] == parent["run_id"]
        assert cg["state"] == "superseded" and cg["value"] is None
        assert cg["superseded_by"] == child["run_id"] and cg["source_run_id"] == parent["run_id"]
        assert parent_path.read_bytes() == parent_before
        with pytest.raises(ValueError, match="Expected an evaluation"):
            compare(design, [parent["run_id"], child["run_id"]])

        comparison = await _call(service, design, "screen_design", candidate_revision="sampled",
                                 compare_to=child["run_id"])
        rows = json.loads(Path(comparison["result"]).read_bytes())["comparison"]["rows"]
        matched = next(row for row in rows if row["criterion"] == "stall_speed")
        assert matched["signed_margin_change"] == 3. and matched["comparable"]

        with (design / "intent.yaml").open("a", encoding="utf-8") as intent:
            intent.write("\n# Edit the captured input after publishing a parent\n")
        with pytest.raises(Exception, match="stale.*Run screen_design again"):
            await _call(service, design, "investigate", run_id=parent["run_id"], requests=[selection])
        assert runs == [None, [selection], None]

    asyncio.run(exercise())


@pytest.mark.parametrize("failure", ["input", "cleanup"])
def test_checks_fail_before_atomic_publication(design, service, monkeypatch, failure):
    def develop(prepared, *, requests):
        if failure == "input":
            (design / "intent.yaml").write_text("concurrent input change", encoding="utf-8")
        return _development(10., selected=requests)

    monkeypatch.setattr(screening, "run_development", develop)
    if failure == "cleanup":
        def broken_shutdown(self):
            raise InfrastructureFailure("Test worker cleanup failed")

        monkeypatch.setattr(EvaluationRuntime, "_shutdown", broken_shutdown)
    with pytest.raises(Exception, match="changed after snapshot|worker cleanup failed"):
        asyncio.run(_call(service, design, "screen_design", candidate_revision="sampled"))
    assert not list((design / "runs").glob("*"))


def test_queued_deadline_is_removed_and_reports_zero_calls(design, service, monkeypatch):
    entered, release = Event(), Event()
    real_solver = []

    def evaluate(*args):
        entered.set()
        assert release.wait(10.)
        return {"kind": "evaluation"}

    def screen(prepared, *, check_stall):
        real_solver.append(check_stall)
        assert active_runtime().screening
        plan = _plan()
        return finish_cg_screen(plan, make_stall_guard(plan, prepared, None, requested=False),
                                _outcomes(plan, _trim(), _trim(), _trim()))

    monkeypatch.setattr(mvp_evaluate, "evaluate", evaluate)
    monkeypatch.setattr(screening, "run_cg_screen", screen)
    # Register after patching evaluate(), since server() closes over that entry point.
    service = server(design.parent, CATALOG)

    async def exercise():
        first = asyncio.create_task(_call(service, design, "evaluate_candidate", candidate_revision="sampled",
                                          include_detail=True))
        try:
            assert await asyncio.to_thread(entered.wait, 10.)
            for invalid in (True, "2", float("inf"), 0, -2):
                with pytest.raises(Exception, match="time_limit_s"):
                    await _call(service, design, "screen_candidate_cg", candidate_revision="sampled", time_limit_s=invalid)
            for invalid in (True, "2", 0):
                with pytest.raises(Exception, match="cpu_limit|CPU limit"):
                    await _call(service, design, "screen_candidate_cg", candidate_revision="sampled",
                                compute={"mode": "custom", "cpu_limit": invalid})
            expired = await _call(service, design, "screen_candidate_cg", candidate_revision="sampled", time_limit_s=.1)
            assert expired["reason_code"] == "deadline_before_snapshot"
            assert expired["phase"] == "queue" and expired["solver_call_count"] == 0
            assert expired["run_id"] is expired["result"] is None
            assert not real_solver and not (design / "runs").exists()
        finally:
            release.set()
            await first
        await _call(service, design, "screen_candidate_cg", candidate_revision="sampled")
        assert real_solver == [False]

    asyncio.run(exercise())


def test_cutoff_before_input_bindings_discards_inputs(design, service, clock, monkeypatch):
    captured = []
    snapshot_inputs = screening.snapshot_inputs

    def slow_capture(*args, **kwargs):
        local, parts = snapshot_inputs(*args, **kwargs)
        captured.append(local)
        clock.now = .85
        return local, parts

    monkeypatch.setattr(screening, "snapshot_inputs", slow_capture)
    monkeypatch.setattr(screening, "prepare_flying_wing_screen",
                        lambda *args: pytest.fail("Input binding validation began after the cutoff"))
    result = asyncio.run(_call(service, design, "screen_candidate_cg", candidate_revision="sampled", time_limit_s=1.))
    assert result["reason_code"] == "deadline_before_snapshot"
    assert result["phase"] == "snapshot" and result["solver_call_count"] == 0
    assert result["run_id"] is result["result"] is None
    assert result["timing"]["elapsed_s"] == .85 and result["timing"]["work_cutoff_s"] == .8
    assert not captured[0].exists() and not (design / "runs").exists()


def test_late_input_binding_errors_are_propagated(design, service, clock, monkeypatch):
    def invalid_bindings(*args):
        clock.now = .95
        raise ValueError("Invalid fixture bindings")

    monkeypatch.setattr(screening, "prepare_flying_wing_screen", invalid_bindings)
    with pytest.raises(Exception, match="Invalid fixture bindings"):
        asyncio.run(_call(service, design, "screen_candidate_cg", candidate_revision="sampled", time_limit_s=1.))
    assert not (design / "runs").exists()


def _assert_clean_cutoff(result, calls):
    assert result["run_id"], result
    assert result["status"] == "inconclusive" and result["timing"]["soft_goal_met"] is False
    assert result["timing"]["work_cutoff_s"] == pytest.approx(.8)
    assert result["timing"]["elapsed_s"] == pytest.approx(.95)
    assert result["runtime"]["solver_calls"] == {}
    assert not calls
    record_path = Path(result["result"])
    record = json.loads(record_path.read_bytes())
    assert record["run_id"] == result["run_id"] and (record_path.parent / "inputs").is_dir()
    assert record["remaining_checks"] == result["remaining_checks"]
    return record


@pytest.mark.parametrize("tool", ["screen_candidate_cg", "screen_design"])
def test_cutoff_during_input_bindings_publishes_unstarted_checks(
        flying_wing_service, clock, flight_doubles, monkeypatch, tool):
    design, service = flying_wing_service
    calls, _ = flight_doubles
    prepare = screening.prepare_flying_wing_screen

    def slow_bindings(*args):
        prepared = prepare(*args)
        clock.now = .95
        return prepared

    monkeypatch.setattr(screening, "prepare_flying_wing_screen", slow_bindings)
    options = {"check_stall": True} if tool == "screen_candidate_cg" else {}
    result = asyncio.run(_call(service, design, tool, candidate_revision=EXAMPLE.name, time_limit_s=1., **options))
    record = _assert_clean_cutoff(result, calls)
    if tool == "screen_candidate_cg":
        assert result["reason_code"] == "grid_incomplete"
        station_ids = [f"cg.station.{index}" for index in range(result["grid_counts"]["planned"])]
        assert station_ids and result["grid_counts"]["unstarted"] == len(station_ids)
        assert [(row["task_id"], row["work"]) for row in record["grid"]] == [
            (task_id, "unstarted") for task_id in station_ids
        ]
        assert result["remaining_checks"] == [
            *[dict(task_id=task_id, work="unstarted", omission="deadline") for task_id in station_ids],
            dict(task_id=WARM_STALL_ID, work="unstarted", omission="stall_unstarted"),
        ]
        assert result["stall_guard"]["state"] == "unavailable"
    else:
        assert not result["coverage_complete"]
        assert [task["id"] for task in record["tasks"]] == result["remaining_checks"]
        assert {WARM_STALL_ID, "cg.station.0", "geometry/installed"} <= set(result["remaining_checks"])
        assert all(task["state"] == "unstarted" for task in record["tasks"])


def test_cutoff_during_parent_validation_publishes_follow_up(flying_wing_service, clock, flight_doubles, monkeypatch):
    design, service = flying_wing_service
    calls, _ = flight_doubles
    check_parent = screening._check_parent

    def slow_parent_validation(*args):
        check_parent(*args)
        clock.now = .95

    monkeypatch.setattr(screening, "_check_parent", slow_parent_validation)

    async def exercise():
        parent = await _call(service, design, "screen_design", candidate_revision=EXAMPLE.name)
        calls.clear()
        selection = {"id": "stall", "cases": ["cold/expected"]}
        result = await _call(service, design, "investigate", run_id=parent["run_id"], requests=[selection],
                             time_limit_s=1.)
        record = _assert_clean_cutoff(result, calls)
        assert record["parent_id"] == parent["run_id"] and record["requested"] == [selection]
        assert result["remaining_selections"] == [{"id": "stall", "case_id": "cold/expected"}]
        assert result["remaining_checks"] == ["stall/cold/expected"]
        assert [task["state"] for task in record["tasks"]] == ["unstarted"]

    asyncio.run(exercise())


def test_cancelled_late_screen_keeps_queue_locked_until_cleanup(
        flying_wing_service, clock, flight_doubles, monkeypatch):
    design, service = flying_wing_service
    calls, _ = flight_doubles
    at_cutoff, release_bindings = Event(), Event()
    stopping, release_stop = Event(), Event()
    cleaning, release_cleanup, snapshot_closed = Event(), Event(), Event()
    prepare = screening.prepare_flying_wing_screen
    cancel, shutdown = EvaluationRuntime.cancel, EvaluationRuntime._shutdown
    input_snapshot = screening.input_snapshot

    def held_bindings(*args):
        prepared = prepare(*args)
        clock.now = .95
        at_cutoff.set()
        assert release_bindings.wait(5.)
        return prepared

    def held_stop(runtime):
        stopping.set()
        assert release_stop.wait(5.)
        cancel(runtime)

    def held_cleanup(runtime):
        cleaning.set()
        assert release_cleanup.wait(5.)
        shutdown(runtime)

    @contextmanager
    def observe_snapshot():
        try:
            with input_snapshot() as snapshot:
                yield snapshot
        finally:
            snapshot_closed.set()

    monkeypatch.setattr(screening, "prepare_flying_wing_screen", held_bindings)
    monkeypatch.setattr(screening, "input_snapshot", observe_snapshot)
    monkeypatch.setattr(EvaluationRuntime, "cancel", held_stop)
    monkeypatch.setattr(EvaluationRuntime, "_shutdown", held_cleanup)

    async def exercise():
        options = {"candidate_revision": EXAMPLE.name}
        running = asyncio.create_task(_call(service, design, "screen_design", time_limit_s=1., **options))
        try:
            assert await asyncio.to_thread(at_cutoff.wait, 5.)
            running.cancel()
            assert await asyncio.to_thread(stopping.wait, 2.)
            release_bindings.set()
            assert await asyncio.to_thread(cleaning.wait, 2.)
            running.cancel()
            assert not running.done()
            queued = await _call(service, design, "screen_candidate_cg", time_limit_s=.1, **options)
            assert queued["reason_code"] == "deadline_before_snapshot" and queued["phase"] == "queue"
            assert queued["run_id"] is None
            assert not running.done()
            release_cleanup.set()
            assert await asyncio.to_thread(snapshot_closed.wait, 2.)
            assert not (design / "runs").exists()
        finally:
            release_bindings.set()
            release_cleanup.set()
            release_stop.set()
            with pytest.raises(asyncio.CancelledError):
                await running

    asyncio.run(exercise())
    assert not calls and not (design / "runs").exists()


def test_partial_cg_is_published_after_cleanup_in_original_order(design, service, monkeypatch):
    scope_closed = []
    shutdown = EvaluationRuntime._shutdown
    save = screening.save_run

    def stop(runtime):
        shutdown(runtime)
        scope_closed.append(True)

    def save_after_cleanup(*args, **kwargs):
        assert scope_closed == [True] and active_runtime() is None
        return save(*args, **kwargs)

    def partial(prepared, *, check_stall):
        plan = _plan()
        guard = make_stall_guard(plan, prepared, None, requested=False)
        return finish_cg_screen(plan, guard, _outcomes(plan, TaskResult("interrupted", reason="deadline"), _trim(), _trim()))

    monkeypatch.setattr(EvaluationRuntime, "_shutdown", stop)
    monkeypatch.setattr(screening, "save_run", save_after_cleanup)
    monkeypatch.setattr(screening, "run_cg_screen", partial)
    result = asyncio.run(_call(service, design, "screen_candidate_cg", candidate_revision="sampled", time_limit_s=5.))
    assert result["status"] == "inconclusive" and result["timing"]["soft_goal_met"] is False
    assert result["remaining_checks"] == [{"task_id": "cg.station.0", "work": "interrupted", "omission": "deadline"}]
    record = json.loads(Path(result["result"]).read_bytes())
    assert [row["work"] for row in record["grid"]] == ["interrupted", "completed", "completed"]
    assert record["proposed_station_mm"] is result["proposed_station_mm"] is None
