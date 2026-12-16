"""M6 checks for explicit engine selection, scoped investigations and rollback."""

import asyncio
from hashlib import sha256
import json
from pathlib import Path
import shutil
from threading import Event
from time import perf_counter
from types import SimpleNamespace

import pytest

from planeopt import fw_successor_service as successor, mvp_screen_service as screening
from planeopt.fw_successor_client import submit_successor_investigation
from planeopt.fw_successor_store import read_successor_run, save_successor_run
from planeopt.mvp_server import server
from test_fw_successor_service import case
from test_mvp_screen_service import CATALOG, _call, _development, design, service


SELECTION = dict(id=successor.DIRECT_CRUISE, cases=[successor.CASE_ID])


def test_mcp_switch_and_rollback_keep_saved_engines_isolated(design, service, monkeypatch):
    legacy_dispatches = []
    successor_dispatches = []
    legacy_selection = dict(id="stall", cases=["warm/expected"])

    def develop(prepared, *, requests):
        legacy_dispatches.append(requests)
        return _development(12., selected=requests)

    async def run_single(design, revision, catalog_dir, evaluating, **options):
        successor_dispatches.append(options)
        assert revision == "sampled" and not options.get("requests")
        run_id = "fw_successor-m6-compatibility"
        record = dict(
            kind=successor.KIND, schema_version=successor.SCHEMA_VERSION, run_id=run_id,
            engine=successor.ENGINE, design_folder=design.name, revision=revision,
            policy_version=successor.POLICY, cg_policy_version=successor.CG_POLICY,
            bindings={"fins": True},
            geometry={"condition": dict(fins=True, day="warm", mass_level="expected", phase="cruise",
                                        power_mode="off", speed_ms=12., workbook_case="B19 forward")},
            cases=[dict(case_id=successor.CASE_ID, status="unstarted", loads=None, omission="stop_and_save")],
        )
        saved = save_successor_run(design, record, inputs=None, artifacts={}, check=lambda: None, run_id=run_id)
        return dict(saved, result=saved["result_path"])

    monkeypatch.setattr(screening, "run_development", develop)
    monkeypatch.setattr(successor, "run_successor_request", run_single)

    async def exercise():
        async def call(tool, **kwargs):
            return await _call(service, design, tool, **kwargs)

        legacy = await call("screen_design", candidate_revision="sampled")
        legacy_before = Path(legacy["result"]).read_bytes()
        trial = await call("screen_design", candidate_revision="sampled", engine=successor.ENGINE)
        trial_before = Path(trial["result"]).read_bytes()
        assert legacy["engine"] == "legacy" and trial["engine"] == successor.ENGINE
        assert [row["id"] for row in trial["investigations"]] == [successor.DIRECT_CRUISE]
        for parent, engine, selection in ((legacy, successor.ENGINE, legacy_selection), (trial, "legacy", SELECTION)):
            with pytest.raises(Exception, match="incompatible engine"):
                await call("investigate", run_id=parent["run_id"], requests=[selection], engine=engine)
            with pytest.raises(Exception, match="incompatible engine"):
                await call("screen_design", candidate_revision="sampled", compare_to=parent["run_id"], engine=engine)
        with pytest.raises(Exception, match="incompatible engine"):
            await call("investigate", run_id=trial["run_id"], requests=[SELECTION])
        with pytest.raises(Exception, match="get_spanwise_data"):
            await call("screen_design", candidate_revision="sampled", compare_to=trial["run_id"],
                       engine=successor.ENGINE)

        rolled_back = await call("screen_design", candidate_revision="sampled", engine="legacy")
        child = await call("investigate", run_id=rolled_back["run_id"], requests=[legacy_selection])
        assert child["engine"] == "legacy" and child["parent_id"] == rolled_back["run_id"]
        for record in (legacy, trial):
            assert (await call("get_evaluation", run_id=record["run_id"]))["engine"] == record["engine"]
            assert (await call("list_results", run_id=record["run_id"]))["run"]["engine"] == record["engine"]
        assert Path(legacy["result"]).read_bytes() == legacy_before
        assert Path(trial["result"]).read_bytes() == trial_before

    asyncio.run(exercise())
    assert legacy_dispatches == [None, None, [legacy_selection]]
    assert len(successor_dispatches) == 1


@pytest.mark.parametrize(("change", "error"), [
    ({"engine": successor.M2_ENGINE}, "incompatible engine"),
    ({"bindings": {"fins": False}}, "unknown investigation"),
    ({"policy_version": "old-policy"}, "unknown investigation"),
])
def test_python_child_rejects_unsupported_saved_scopes_before_start(tmp_path, change, error, monkeypatch):
    def dispatched(*args, **options):
        pytest.fail("an incompatible investigation launched a worker")

    monkeypatch.setattr(successor, "_Worker", dispatched)
    design = tmp_path / "design"
    design.mkdir()
    run_id = "fw_successor-unsupported"
    record = dict(
        kind=successor.KIND, run_id=run_id, design_folder=design.name, revision="b19",
        engine=successor.ENGINE, schema_version=successor.SCHEMA_VERSION, policy_version=successor.POLICY,
        cg_policy_version=successor.CG_POLICY, bindings={"fins": True}, cases=[],
    )
    record.update(change)
    save_successor_run(design, record, inputs=None, artifacts={}, check=lambda: None, run_id=run_id)

    async def exercise():
        with pytest.raises(ValueError, match=error):
            await submit_successor_investigation(design, run_id, [SELECTION], tmp_path, asyncio.Lock())

    asyncio.run(exercise())


def test_native_mcp_child_rebinds_and_compares_exact_saved_loads(case, monkeypatch):
    pytest.importorskip("mcp")
    design, catalog = case
    mcp = server(design.parent, catalog)
    dispatches = []
    dispatch = successor._Worker.dispatch

    def count(worker):
        dispatches.append(worker)
        dispatch(worker)

    monkeypatch.setattr(successor._Worker, "dispatch", count)

    async def exercise():
        async def call(tool, **options):
            return await _call(mcp, design, tool, **options)

        parent = await call("screen_design", candidate_revision="b19", engine=successor.ENGINE)
        parent_path = Path(parent["result"])
        before = parent_path.read_bytes()
        listed = await call("list_investigations", run_id=parent["run_id"])
        entry, = listed["investigations"]
        assert entry["id"] == SELECTION["id"] and [c["id"] for c in entry["cases"]] == SELECTION["cases"]
        assert entry["cases"][0]["fins"] and entry["cases"][0]["speed_ms"] > 0.

        request = dict(run_id=parent["run_id"], engine=successor.ENGINE)
        with pytest.raises(Exception, match="unknown investigation.*out-of-scope"):
            await call("investigate", requests=[
                SELECTION, dict(id="cg_grid", cases=["all"]),
                dict(id=successor.DIRECT_CRUISE, cases=["stale"]), ], **request)
        assert len(dispatches) == 1

        child = await call("investigate", requests=[SELECTION, SELECTION], **request)
        assert child["parent_run_id"] == parent["run_id"] and child["selections"] == [SELECTION]
        assert child["requested"] == [SELECTION, SELECTION]
        counts = child["solver_counts"]
        required = dict(requested_cases=1, scheduled_tasks=1, native_invocations=1,
                        operating_points=1, retries=0, lifting_line_attempts=0)
        assert {key: counts[key] for key in required} == required
        assert counts["native_s"] > 0
        assert counts["trim_iterations"] > 0
        assert child["verification"] == "open"
        assert [row["id"] for row in child["dependencies"]] == ["input_bindings"]
        saved = read_successor_run(design, child["run_id"])
        assert saved["comparison"] == child["comparison"]
        assert saved["cumulative"]["lineage"] == [parent["run_id"], child["run_id"]]
        pairs = []
        for ref in (child["comparison"]["before"], child["comparison"]["after"]):
            assert ref["status"] == "completed" and ref["state"]["alpha_deg"] is not None
            rows = []
            cursor = None
            while True:
                page = await call("get_spanwise_data", run_id=ref["run_id"], case_id=ref["case_id"],
                                  evidence_id=ref["evidence_id"], cursor=cursor)
                rows.extend(page["rows"])
                cursor = page["next_cursor"]
                if cursor is None:
                    break
            pairs.append(rows)
        assert pairs[0] and pairs[0] == pairs[1]

        foreign = design.parent / "foreign"
        destination = foreign / "runs" / parent["run_id"]
        destination.mkdir(parents=True)
        shutil.copyfile(parent_path, destination / "result.json")
        with pytest.raises(Exception, match="mismatched record owner"):
            await _call(mcp, foreign, "investigate", requests=[SELECTION], **request)

        with (design / "intent.yaml").open("ab") as intent:
            intent.write(b"\n# Change the inputs after publishing the M1 parent\n")
        with pytest.raises(Exception, match="incompatible .*input_hashes"):
            await call("investigate", requests=[SELECTION], **request)
        assert len(dispatches) == 2 and parent_path.read_bytes() == before
        assert len(list((design / "runs").iterdir())) == 2

    asyncio.run(exercise())


class ObservableLock(asyncio.Lock):
    def __init__(self):
        super().__init__()
        self.waiting = asyncio.Event()

    async def acquire(self):
        if self.locked():
            self.waiting.set()
        return await super().acquire()


@pytest.fixture
def bound_successor(tmp_path, monkeypatch):
    """Publish a bound timing-control parent and stand in for its undispatched worker."""
    design = tmp_path / "wing"
    design.mkdir()
    intent = design / "intent.yaml"
    intent.write_bytes(b"bound intent")
    executable = tmp_path / "avl"
    executable.write_bytes(b"test executable")
    hashes = {"intent.yaml": sha256(intent.read_bytes()).hexdigest()}
    bindings = dict(
        engine=successor.ENGINE, policy=successor.POLICY, cg_policy=successor.CG_POLICY,
        design_folder=design.name, revision="b19", input_hashes=hashes, snapshot_hashes=hashes,
        model_sha256="bound-model", fins=True,
        solver=dict(executable=str(executable), executable_sha256=sha256(executable.read_bytes()).hexdigest()),
    )
    geometry = {"condition": dict(fins=True, day="warm", mass_level="expected", phase="cruise",
                                  power_mode="off", speed_ms=12., workbook_case="Forward")}
    run_id = "fw_successor-bound-parent"
    parent = dict(
        kind=successor.KIND, schema_version=successor.SCHEMA_VERSION, engine=successor.ENGINE,
        run_id=run_id, design_folder=design.name, revision="b19", bindings=bindings, geometry=geometry,
        policy_version=successor.POLICY, cg_policy_version=successor.CG_POLICY,
        status="inconclusive", reason_code="capture_disabled", evidence_capture=False,
        cases=[dict(case_id=successor.CASE_ID, status="completed", omission=None, loads={"state": {"alpha_deg": 1.}})],
    )
    save_successor_run(design, parent, inputs=None, artifacts={}, check=lambda: None, run_id=run_id)
    completions = []

    class UndispatchedWorker:
        def __init__(self, directory):
            self.process = self

        def sample(self):
            pass

        def read(self, name):
            if name == "geometry":
                return dict(geometry=geometry, bindings=bindings, finished_at=perf_counter())
            return None

        def poll(self):
            return None

        def dispatch(self):
            pytest.fail("an unstarted or stale successor request opened the dispatch gate")

        def finish(self, interrupt):
            completions.append(interrupt)
            return 0

        def report(self):
            return {}

    def capture(original, revision, catalog, snapshot):
        original_bytes = intent.read_bytes()
        snapshot.mkdir()
        (snapshot / intent.name).write_bytes(original_bytes)

        def check_source():
            if intent.read_bytes() != original_bytes:
                raise ValueError("Original input changed after snapshot")

        return original, catalog, successor._snapshot_hashes(snapshot), check_source

    monkeypatch.setattr(successor, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(successor, "has_candidate", lambda _: True)
    monkeypatch.setattr(successor, "_capture_snapshot", capture)
    monkeypatch.setattr(successor, "_validate_bindings", lambda frozen, *args: frozen)
    monkeypatch.setattr(successor, "_Worker", UndispatchedWorker)
    return design, run_id, intent, completions


@pytest.mark.parametrize(("mutated", "error"), [
    ("parent", "saved successor parent changed"),
    ("source", "Original input changed"),
])
def test_geometry_callback_cannot_invalidate_successor_before_dispatch(bound_successor, mutated, error):
    design, run_id, intent, completions = bound_successor
    parent = design / "runs" / run_id / "result.json"

    def mutate(message):
        assert message["event"] == "geometry"
        if mutated == "parent":
            record = json.loads(parent.read_bytes())
            record["reason_code"] = "replaced"
            parent.write_text(json.dumps(record), encoding="utf-8")
        else:
            intent.write_bytes(b"different source")

    async def exercise():
        with pytest.raises(ValueError, match=error):
            await successor.run_successor_request(
                design, "b19", design, asyncio.Lock(), parent_run_id=run_id, requests=[SELECTION], event=mutate,
            )

    asyncio.run(exercise())
    assert completions == [True]
    assert list((design / "runs").iterdir()) == [parent.parent]


def test_queued_successor_captures_requested_selection_and_previous_omission(bound_successor):
    design, run_id, _, completions = bound_successor
    requests = [dict(id=SELECTION["id"], cases=list(SELECTION["cases"]))]

    async def exercise():
        evaluating = ObservableLock()
        stop = Event()
        stop.set()
        async with evaluating:
            queued = asyncio.create_task(successor.run_successor_request(
                design, "b19", design, evaluating, parent_run_id=run_id, requests=requests, stop_and_save=stop,
            ))
            await evaluating.waiting.wait()
            requests[0]["cases"][0] = "unadvertised"
        return await queued

    result = asyncio.run(exercise())
    assert completions == [True]
    assert result["requested"] == result["selections"] == [SELECTION]
    assert result["solver_call_count"] == 0
    assert result["comparison"]["before"]["omission"] == "capture_disabled"
    assert result["comparison"]["before"]["evidence_id"] is None


@pytest.mark.parametrize("when", ["queued", "computing"])
def test_legacy_refuses_missing_or_replaced_parent(design, service, monkeypatch, when):
    dispatched = []
    parent_path = None
    selection = dict(id="stall", cases=["warm/expected"])

    def develop(prepared, *, requests):
        if requests is not None:
            dispatched.append(requests)
            if when == "computing":
                record = json.loads(parent_path.read_bytes())
                record["status"] = "replaced"
                parent_path.write_text(json.dumps(record), encoding="utf-8")
        return _development(12., selected=requests)

    monkeypatch.setattr(screening, "run_development", develop)

    async def exercise():
        nonlocal parent_path
        evaluating = ObservableLock()
        parent = await screening.screen_design_request(design, "sampled", CATALOG, evaluating)
        parent_path = Path(parent["result"])
        async with evaluating:
            queued = asyncio.create_task(screening.investigate_request(
                design, parent["run_id"], [selection], CATALOG, evaluating,
            ))
            await evaluating.waiting.wait()
            if when == "queued":
                parent_path.unlink()
        error = "Missing development run" if when == "queued" else "changed during the request"
        with pytest.raises(ValueError, match=error):
            await queued

    asyncio.run(exercise())
    assert dispatched == ([] if when == "queued" else [[selection]])
    assert list((design / "runs").iterdir()) == [parent_path.parent]


def test_queued_legacy_captures_requested_selection(design, service, monkeypatch):
    selection = dict(id="stall", cases=["warm/expected"])
    requests = [dict(id=selection["id"], cases=list(selection["cases"]))]
    monkeypatch.setattr(screening, "run_development",
                        lambda prepared, *, requests: _development(12., selected=requests))

    async def exercise():
        evaluating = ObservableLock()
        parent = await screening.screen_design_request(design, "sampled", CATALOG, evaluating)
        async with evaluating:
            queued = asyncio.create_task(screening.investigate_request(
                design, parent["run_id"], requests, CATALOG, evaluating,
            ))
            await evaluating.waiting.wait()
            requests[0]["cases"][0] = "unadvertised"
        return await queued

    result = asyncio.run(exercise())
    saved = screening.screen_record(design, result["run_id"])
    assert saved["requested"] == saved["selections"] == [selection]
