import asyncio
from base64 import b64decode
from pathlib import Path
import json

import pytest

from planeopt.fw_results import EvidenceError, inspect_saved, list_saved_runs
from planeopt.mvp_server import server
from test_fw_successor_store import _save


def test_m1_saved_pages_are_exact_scoped_and_independently_verified(tmp_path):
    design, saved = _save(tmp_path)
    action = lambda command, **kwargs: inspect_saved(design, "run-1", command, **kwargs)
    inventory = action("list_results")
    evidence_id = inventory["series"][0]["evidence_id"]
    assert inventory["plots"][0]["series_ids"] == [evidence_id]
    assert inventory["gaps"][0]["case_id"] == "omission"
    args = dict(evidence_id=evidence_id, case_id="cruise", fields=["strip_id", "y_m", "lift_n"], limit=63)
    first = action("get_spanwise_data", **args)
    second = action("get_spanwise_data", **args, cursor=first["next_cursor"])
    assert first["total_rows"] == 65
    assert [row["strip_id"] for row in first["rows"] + second["rows"]] == list(range(1, 66))
    assert first["rows"][0] == dict(strip_id=1, y_m=.5, lift_n=0)
    assert second["first_row"] == 63 and second["next_cursor"] is None
    with pytest.raises(EvidenceError, match="continuation"):
        action("get_spanwise_data", **{**args, "fields": ["lift_n"]}, cursor=first["next_cursor"])
    with pytest.raises(EvidenceError, match="selected case"):
        action("get_spanwise_data", **{**args, "case_id": "omission"})
    with pytest.raises(EvidenceError, match="Invalid saved run ID"):
        inspect_saved(design, "../run-1", "list_results")
    with pytest.raises(EvidenceError, match="Unknown"):
        action("get_raw_solver_output", case_id="cruise", artifact_id="../../some-file")
    excerpt = action("get_raw_solver_output", case_id="cruise", artifact_id="native.txt", length=3)
    assert b64decode(excerpt["data"]) == b"who"
    assert excerpt["next_offset"] == 3
    plot = action("get_plot", plot_id=evidence_id, case_id="cruise", y="cl_local")
    assert plot["rows_plotted"] == 65 and plot["y"] == "cl_local"
    assert b64decode(plot["image_base64"]).startswith(b"\x89PNG\r\n\x1a\n")
    boundary = action("get_spanwise_data", **{**args, "limit": 64})["next_cursor"]
    object_hash = saved["cases"][1]["curves"][0]["pages"][0]["sha256"]
    (Path(saved["result_path"]).parent / "objects" / object_hash).unlink()
    with pytest.raises(EvidenceError, match="unavailable"):
        action("get_spanwise_data", **args)
    # The saved cursor for a page boundary still accesses the remaining chunk.
    assert action("get_spanwise_data", **args, cursor=boundary)["rows"] == [{"strip_id": 65, "y_m": .5, "lift_n": 0}]


def _write_result(design, revision, run_id, **record):
    run = design / "runs" / run_id
    run.mkdir(parents=True)
    index = run / "result.json"
    index.write_text(json.dumps(dict(run_id=run_id, revision=revision, design_folder=design.name, **record)), "utf-8")
    return index


def test_legacy_development_and_investigation_keep_source_state_and_supersession(tmp_path):
    design = tmp_path / "design"
    detail = dict(stations_y=[1., -.5], stations_cl_at_stall=[.8, 1.], stations_cl_max=[1., 1.],
                  linear_load_sample_alpha_deg=[0., 4.], linear_load_sample_cl=[.1, .2],
                  linear_load_sample_speed_ms=9., cl_at_first_section_stall=.6, v_stall_ms=9.1,
                  first_section_validated=True, method="lifting_line_critical_section")
    evidence = dict(case_id="warm/expected", criterion="stall_speed", outcome="fail", state="direct",
                    condition=dict(speed_ms=9.), requirement_id="W7", detail=detail,
                    row=dict(reason="Exceeded limit", margin=-1., units="m/s"))
    categories = [dict(category="stall", evidence=[evidence])]
    parent = _write_result(design, "revision", "parent", kind="development_screen", categories=categories)
    _write_result(design, "revision", "child", kind="development_investigation", parent_id="parent",
                  cumulative=dict(evidence=[dict(evidence, source_run_id="parent", superseded_by="child")]),
                  categories=categories)
    old = parent.read_bytes()
    inventory = inspect_saved(design, "child", "list_results", limit=1)
    warning = inventory["warnings"][0]
    assert warning["warning"] == "outside_fit_range"
    assert warning["state"] == "direct" and warning["derivation"] == "extrapolated"
    assert warning["historical"] and warning["first_section_validated"]
    assert warning["plot_ids"] and inventory["run"]["parent_run_id"] == "parent"
    tail = inspect_saved(design, "child", "list_results", section="warnings", cursor=inventory["next_cursor"]["warnings"])
    assert tail["warnings"][0]["warning"] == "requirement_failure"
    exact = inspect_saved(design, "child", "get_spanwise_data", evidence_id=warning["inspect"][0])
    assert [row["source_index"] for row in exact["rows"]] == [1, 0]
    diagnostics = inspect_saved(design, "child", "get_solver_diagnostics")
    assert diagnostics["diagnostics"]["supersession"][0]["source_run_id"] == "parent"
    assert parent.read_bytes() == old


def test_compact_full_mcp_reader_returns_same_data_with_native_plot(tmp_path, monkeypatch):
    from planeopt import mvp_evaluate

    def unexpected(*args, **kwargs):
        pytest.fail("Saved read called the evaluator")

    monkeypatch.setattr(mvp_evaluate, "evaluate", unexpected)
    design = tmp_path / "design"
    index = _write_result(design, "revision", "evaluation", kind="evaluation", departure="hand_launch",
                          plots=dict(section_lift=[{"y_m": 0., "cl": .8, "cl_max": 1.}],
                                     planform=[dict(surface="wing", x_m=[0, 1, 0], y_m=[0, 1, 0])]))
    original = index.read_bytes()
    saved = inspect_saved(design, "evaluation", "list_results")
    assert list_saved_runs(design)["runs"][0]["run_id"] == "evaluation"
    evidence_id = saved["series"][0]["evidence_id"]
    service = server(tmp_path, tmp_path)
    base = dict(design_folder=design.name, run_id="evaluation")

    async def exercise():
        _, result = await service.call_tool("list_results", base)
        assert result == saved
        _, data = await service.call_tool("get_spanwise_data", dict(base, evidence_id=evidence_id))
        assert data["rows"] == [{"y_m": 0., "cl": .8, "cl_max": 1., "source_index": 0}]
        blocks = await service.call_tool("get_plot", dict(base, plot_id=evidence_id))
        assert [block.type for block in blocks] == ["text", "image"]
        assert json.loads(blocks[0].text)["series_ids"] == [evidence_id]
        assert blocks[1].mimeType == "image/png"

    asyncio.run(exercise())
    assert index.read_bytes() == original
