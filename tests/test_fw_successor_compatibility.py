"""M6 checks for explicit engine selection, scoped investigations and rollback."""

import asyncio
from pathlib import Path
import shutil

import pytest

from planeopt import fw_successor_service as successor, mvp_screen_service as screening
from planeopt.fw_successor_client import submit_successor_investigation
from planeopt.fw_successor_store import read_successor_run, save_successor_run
from planeopt.mvp_server import server
from test_fw_successor_service import case
from test_mvp_screen_service import _call, _development, design, service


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
