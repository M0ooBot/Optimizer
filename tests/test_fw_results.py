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


def test_mission_adapter_keeps_execution_support_and_flow5_provenance(tmp_path):
    design = tmp_path / "design"
    source = {
        "cruise": dict(id="cruise", execution="dispatched", phase="cruise", mode="off", state=dict(status="supported"),
                       condition=dict(day="warm", mass_case="expected", placement="forward")),
        "gap": dict(execution="declared-gap", dispatch_gap="Not requested", state=dict(status="unresolved")),
        "unresolved": dict(execution="dispatched", state=dict(status="unresolved", aero_status="supported",
                                                               gap="Profile support")),
        "alias": dict(execution="reused", state=dict(status="supported"), shared_from="cruise"),
        "estimate": dict(execution="estimate-only", state=dict(status="estimate-only")),
    }
    selection = dict(selected=dict(case_id="cruise", state_id=7), status="selected",
                     metric="power_w", ties=[], coverage="complete", considered_cases=["cruise"],
                     eligible=[dict(case_id="cruise")])
    distribution = dict(columns=["left_m", "right_m", "lift_n", "induced_drag_n"],
                        projected_strips=[[-.5, .5, 1., .1]])
    flow = dict(schema="fw-successor-flow5-v1", enabled=True, selection={"cruise": selection},
                comparisons=dict(cruise=dict(status="compared", pitch_discrepancy=True,
                                             pitch_difference_nm=-.19, hypothetical_pitch_residual_nm=-.2,
                                             distribution=distribution)))
    _write_result(design, "b19", "mission", kind="mission", mission={}, counts={"native_invocations": 8},
                  mission_result=dict(records=source, report=dict(grid=dict(status="inconclusive"))), flow5=flow,
                  jobs=[dict(submitted=10., started=11.5)])
    index = inspect_saved(design, "mission", "list_results")
    assert index["summary"]["mission"]["state_counts"] == dict(supported=1, **{
        "declared-gap": 1, "unresolved": 1, "reused": 1, "estimate-only": 1,
    })
    assert index["summary"]["mission"]["grid"]["status"] == "inconclusive"
    assert index["summary"]["mission"]["counts"]["native_invocations"] == 8
    assert {c["case_id"]: c["support"] for c in index["cases"]} == {
        "cruise": "available", "gap": "unavailable", "unresolved": "partial",
        "alias": "available", "estimate": "partial",
    }
    assert len(index["gaps"]) == 3
    assert next(c for c in index["cases"] if c["case_id"] == "alias")["shared_from"] == "cruise"
    warning, = index["warnings"]
    assert warning["case_id"] == "cruise" and warning["state_id"] == 7 and warning["diagnostic_only"]
    assert warning["warning"] == "flow5_pitch_discrepancy"
    assert warning["pitch_difference_nm"] == -.19
    assert warning["value"] == -.2 and warning["units"] == "N m"
    assert warning["evidence_links"]["Span loads and wake"] == "/flow5/comparisons/cruise/distribution"
    assert warning["plot_ids"] == warning["inspect"] == ["cruise:flow5.cruise.projected_strips"]
    row = inspect_saved(design, "mission", "get_spanwise_data", evidence_id=index["warnings"][0]["inspect"][0])
    assert row["rows"][0]["lift_per_span_n_m"] == 1.
    diag = inspect_saved(design, "mission", "get_solver_diagnostics")
    assert diag["diagnostics"]["mission"]["worker_queue_wait_s"]["maximum"] == 1.5


@pytest.mark.parametrize("gap", [None, "operating", "coverage"])
def test_saved_m2_vsm_plot_and_peak_keep_unsupported_rows(tmp_path, gap):
    from planeopt.fw_successor_store import save_successor_run

    design = tmp_path / "design"
    design.mkdir()
    rows = []
    for index, cl in enumerate((.1, .2, .18)):
        rows.append(dict(
            id=f"primary:{index}", continuation_parent=f"primary:{index-1}" if index else None,
            alpha_deg=2. * index, speed_ms=8., lift_n=10*cl, cl=cl, lift_to_weight=cl, history="primary",
            numerical_status="converged", operating_supported=not (gap == "operating" and index == 2),
            coverage={"panels": 1}, strips=[] if gap == "coverage" and index == 2 else [
                dict(strip_id=0, y_m=.25, edge_xyz_m=[[0, 0, 0], [0, .5, 0]], lift_n=10*cl,
                     alpha_section_deg=2. + index, angle_margin_deg=None,
                     operating_supported=not (gap == "operating" and index == 2)),
            ],
        ))
    ref = dict(status="operating_support_gap" if gap else "complete", condition={"speed_ms": 8.},
               counts=dict(requested_states=3, attempted_states=3, supported_states=2 if gap else 3),
               samples=rows, events={"wing": {"status": "bracketed", "angle_bracket_deg": [0., 4.]}})
    case_id = "bare-neutral-low-speed"
    record = dict(kind="fw_successor", run_id="run", revision="b19", evidence_capture=True,
                  references=dict(vsm=ref, avl={}, profile={}),
                  cases=[dict(case_id="cruise"), dict(case_id=case_id, status=ref["status"])])
    save_successor_run(design, record, inputs=None, artifacts=None, check=lambda: None, run_id="run")
    data = inspect_saved(design, "run", "get_spanwise_data", evidence_id=f"{case_id}:vsm-lift-curve",
                         fields=["lift_n", "support"])
    assert data["rows"][2]["lift_n"] == pytest.approx(1.8)
    assert data["rows"][2]["support"] == ("unsupported" if gap == "operating" else "available")
    plot = inspect_saved(design, "run", "get_plot", plot_id=f"{case_id}:vsm-lift-curve")
    assert plot["excluded_rows"] == (1 if gap == "operating" else 0)
    low_speed = inspect_saved(design, "run", "get_solver_diagnostics", case_id=case_id)["diagnostics"]["low_speed"]
    wing = low_speed["events"]["wing"]
    if gap:
        assert wing["status"] == "unresolved" and wing["reason"] == "missing_or_incompatible_flank"
        assert "angle_bracket_deg" not in wing
    else:
        assert wing["angle_bracket_deg"] == [0., 4.]
    assert low_speed["physical_stall"] == "unresolved"
