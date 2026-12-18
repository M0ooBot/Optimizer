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


@pytest.mark.parametrize("stale", [
    None, "identity", "selected_state", "compared_case", "state_hash",
    "missing_partition", "corrupt_partition", "swapped_case",
    "missing_case_entry", "missing_evidence_book", "missing_capture_indexes",
    "reused", "missing_reuse_source",
])
def test_mission_adapter_keeps_execution_support_and_flow5_provenance(tmp_path, stale):
    import gzip
    from hashlib import sha256
    from zipfile import ZipFile

    from planeopt.fw_results_adapters import saved_fingerprint
    from planeopt.fw_results_observation import observation_summary
    from planeopt.mvp_server import mission_stability_summary
    from test_fw_successor_store import _strip

    design = tmp_path / "design"
    source = {
        "cruise": dict(id="cruise", execution="dispatched", phase="cruise", mode="off",
                       state=dict(status="supported", state_id=7, loads=dict(support="direct", strips=[_strip(1)])),
                       condition=dict(day="warm", mass_case="expected", placement="forward"),
                       checks=dict(W12=dict(assessment="fail"))),
        "gap": dict(execution="declared-gap", dispatch_gap="Not requested", state=dict(status="unresolved")),
        "unresolved": dict(execution="dispatched", state=dict(status="unresolved", aero_status="supported",
                                                               gap="Profile support")),
        "alias": dict(execution="reused", state=dict(status="supported"), shared_from="cruise"),
        "estimate": dict(execution="estimate-only", state=dict(status="estimate-only")),
    }
    selected_id = "alias" if stale in ("reused", "missing_reuse_source") else "cruise"
    selection = dict(selected=dict(case_id=selected_id, state_id=7), status="selected",
                     metric="power_w", ties=[], coverage="complete", considered_cases=[selected_id],
                     eligible=[dict(case_id=selected_id)])
    distribution = dict(columns=["left_m", "right_m", "lift_n", "induced_drag_n"],
                        projected_strips=[[-.5, .5, 1., .1]])
    identity_data = {"run_id": "mission"}
    identity = saved_fingerprint(identity_data)
    dense = source["cruise"]
    state_hash = saved_fingerprint(dense["state"])
    dense["observation_hashes"] = {"full": state_hash, "summary": saved_fingerprint(observation_summary(dense["state"]))}
    source["cruise"] = observation_summary(dense)
    if selected_id == "alias":
        source[selected_id] = dict(source["cruise"], id="alias", phase="grid", execution="reused", shared_from="cruise")
    binding = dict(case_id=selected_id, state_id=7, state_sha256=state_hash)
    flow = dict(schema="fw-successor-flow5-v1", mission_identity=identity, enabled=True,
                selection={"cruise": selection},
                comparisons=dict(cruise=dict(case_id=selected_id, binding=binding, status="compared",
                                             pitch_discrepancy=True, pitch_difference_nm=-.19,
                                             hypothetical_pitch_residual_nm=-.2, distribution=distribution)))
    if stale == "identity":
        flow["mission_identity"] = "foreign"
    elif stale == "selected_state":
        selection["selected"]["state_id"] = 999999
    elif stale == "compared_case":
        flow["comparisons"]["cruise"]["case_id"] = "gap"
    elif stale == "state_hash":
        binding["state_sha256"] = "0"*64
    payload = json.dumps(dict(dense, id="foreign" if stale == "swapped_case" else "cruise")).encode()
    digest = sha256(payload).hexdigest()
    archive = dict(evidence={"cruise": {"case": digest}}, blob_index={digest: "evidence-000.zip"})
    if stale in ("missing_case_entry", "missing_reuse_source"):
        archive["evidence"] = {"gap": {"case": None}}
    elif stale == "missing_evidence_book":
        archive.pop("evidence")
    elif stale == "missing_capture_indexes":
        archive.clear()

    published = _write_result(design, "b19", "mission", kind="mission", mission={}, counts={"native_invocations": 8},
                              mission_result=dict(records=source, identity=identity, identity_data=identity_data,
                                                  report=dict(grid=dict(status="inconclusive"))), flow5=flow,
                              jobs=[dict(submitted=10., started=11.5)], **archive)
    if stale == "corrupt_partition":
        published.with_name("evidence-000.zip").write_bytes(b"invalid zip")
    elif stale != "missing_partition":
        with ZipFile(published.with_name("evidence-000.zip"), "w") as part:
            part.writestr(digest, gzip.compress(payload))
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
    assert next(c for c in index["cases"] if c["case_id"] == "alias")["shared_from"] == "cruise"
    flow_phase = mission_stability_summary(design, "mission")["flow5"]["phases"]["cruise"]
    if stale in ("missing_partition", "missing_case_entry", "missing_evidence_book",
                 "missing_capture_indexes", "missing_reuse_source"):
        point = inspect_saved(design, "mission", "get_operating_point", case_id=selected_id)
        assert point["case"]["observation_verified"] and point["case"]["dense_binding"] == "incomplete"
        assert point["case"]["point"]["checks"]["W12"]["assessment"] == "fail"
        assert point["case"]["condition"]["day"] == "warm" and point["case"]["support"] == "available"
        assert not point["evidence_ids"] and len(point["gaps"]) == 1
        assert flow_phase["status"] == "compared" and flow_phase["dense_binding"] == "incomplete"
        assert flow_phase["index_binding_verified"] and not flow_phase["binding_verified"]
        warning, = index["warnings"]
        assert warning["value"] == -.2 and warning["dense_binding"] == "incomplete"
        assert not warning["plot_ids"] and not index["plots"]
        assert len(index["gaps"]) == (5 if stale == "missing_reuse_source" else 4)
        assert all(gap["quantity"] != "flow5 cruise binding" for gap in index["gaps"])
        return
    if stale and stale != "reused":
        assert not any("flow5" in plot["quantity"] for plot in index["plots"]) and not index["warnings"]
        assert len(index["gaps"]) == 4
        assert flow_phase["status"] == "unavailable" and "discrepancies" not in flow_phase
        if stale in ("corrupt_partition", "swapped_case"):
            point = inspect_saved(design, "mission", "get_operating_point", case_id="cruise")
            assert point["case"]["dense_binding"] == "mismatch"
            assert not point["case"]["point"] and not point["evidence_ids"]
        return
    assert len(index["gaps"]) == 3
    warning, = index["warnings"]
    assert warning["case_id"] == selected_id and warning["state_id"] == 7 and warning["diagnostic_only"]
    assert warning["warning"] == "flow5_pitch_discrepancy"
    assert warning["pitch_difference_nm"] == -.19
    assert warning["value"] == -.2 and warning["units"] == "N m"
    assert warning["evidence_links"]["Span loads and wake"] == "/flow5/comparisons/cruise/distribution"
    assert flow_phase["binding_verified"] and flow_phase["dense_binding"] == "verified"
    projected = f"{selected_id}:flow5.cruise.projected_strips"
    native = f"{selected_id}:native-strips"
    assert warning["plot_ids"] == warning["inspect"] == [native, projected]
    row = inspect_saved(design, "mission", "get_spanwise_data", evidence_id=projected)
    assert row["rows"][0]["lift_per_span_n_m"] == 1.
    if stale == "reused":
        series = next(item for item in index["series"] if item["evidence_id"] == native)
        assert series["source_case_id"] == "cruise"
        point = inspect_saved(design, "mission", "get_operating_point", case_id="alias")
        assert point["case"]["observation_verified"] and not point["gaps"]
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


def test_hand_launch_w7_fit_is_read_from_saved_requirement_without_changing_verdict(tmp_path):
    design = tmp_path / "design"
    fit = dict(v_stall_ms=9.054, linear_load_sample_alpha_deg=[0., 4.],
               linear_load_sample_cl=[-.0381, .1111], linear_load_sample_speed_ms=9.649435,
               cl_at_first_section_stall=.7269, first_section_validated=True,
               stations_y=[-.1, .1], stations_cl_at_stall=[.7, .9], stations_cl_max=[1., 1.])
    check = dict(status="fails", margin=-.054, expected_margin=-.054, units="m/s", reason="Exceeded limit")
    row = dict(check, checks={"stall_speed": dict(check, cases=[fit]), "pitch_trim_throw": {"status": "passes"}},
               criteria=["stall_speed", "pitch_trim_throw"])
    index = _write_result(design, "revision", "evaluation", kind="evaluation", departure="hand_launch",
                          requirements={"custom-W7": row})
    before = index.read_bytes()
    result = inspect_saved(design, "evaluation", "list_results")
    warning = result["warnings"][0]
    assert warning["warning"] == "outside_fit_range" and warning["historical"]
    assert warning["criterion"] == "custom-W7" and warning["reported_speed_ms"] == 9.054
    case = inspect_saved(design, "evaluation", "get_operating_point", case_id="warm/expected")
    assert case["case"]["observations"][0]["outcome"] == "fails"
    assert result["summary"]["requirements"]["custom-W7"]["margin"] == -.054
    fit_id = "warm/expected:stall.fit_inputs"
    assert fit_id in warning["plot_ids"]
    assert inspect_saved(design, "evaluation", "get_spanwise_data", evidence_id=fit_id)["rows"][1]["cl"] == .1111
    assert index.read_bytes() == before


def test_mission_identity_and_truncated_result_are_scoped_to_the_selected_run(tmp_path):
    import gzip
    from planeopt.mvp_server import mission_stability_summary

    design = tmp_path / "design"
    run = design / "runs" / "native"
    run.mkdir(parents=True)
    saved = dict(mission_result=dict(identity_data=dict(run_id="native"), records={}))
    archive = gzip.compress(json.dumps(saved).encode())
    native = run / "result.json.gz"
    native.write_bytes(archive)
    result = inspect_saved(design, "native", "list_results")
    assert result["run"]["run_id_verified"] and not result["run"]["owner_verified"]
    copied = run.with_name("copied")
    copied.mkdir()
    (copied / native.name).write_bytes(archive)
    with pytest.raises(EvidenceError, match="identity or owner"):
        inspect_saved(design, "copied", "list_results")
    with pytest.raises(EvidenceError, match="identity or owner"):
        mission_stability_summary(design, "copied")
    native.write_bytes(archive[:-6])
    with pytest.raises(EvidenceError, match="Saved index unavailable"):
        inspect_saved(design, "native", "list_results")
    assert {row["run_id"] for row in list_saved_runs(design)["unavailable"]} == {"native", "copied"}


@pytest.mark.parametrize("corruption", [
    None, "swapped", "full_hash", "missing_partition", "reuse", "sparse_state", "sparse_condition",
])
def test_mission_dense_evidence_binding_is_scoped_and_independently_available(tmp_path, corruption):
    import gzip
    from hashlib import sha256
    from zipfile import ZipFile

    from planeopt.fw_results_adapters import saved_fingerprint
    from planeopt.fw_results_observation import observation_summary
    from test_fw_successor_store import _strip

    design = tmp_path / "design"
    run_id = "mission"
    route = design / "runs" / run_id
    route.mkdir(parents=True)
    records, evidence, blob_index = {}, {}, {}
    with ZipFile(route / "evidence-000.zip", "w") as archive:
        for case_id in ("a", "b"):
            state = dict(status="supported", loads=dict(support="direct", state={"alpha_deg": 5.22475},
                                                        strips=[_strip(1)]))
            full = saved_fingerprint(state)
            summary = saved_fingerprint(observation_summary(state))
            dense = dict(id=case_id, execution="dispatched", state=state, condition={"speed_m_s": 8.},
                         observation_hashes={"full": full, "summary": summary})
            raw = json.dumps(dense, sort_keys=True).encode()
            key = sha256(raw).hexdigest()
            archive.writestr(key, gzip.compress(raw))
            records[case_id] = observation_summary(dense)
            evidence[case_id] = dict(case=key)
            blob_index[key] = "evidence-000.zip"
    records["alias"] = dict(records["a"], id="alias", execution="reused", shared_from="a")
    if corruption == "swapped":
        evidence["a"]["case"] = evidence["b"]["case"]
    elif corruption == "full_hash":
        records["a"]["observation_hashes"] = {"full": "0"*64}
    elif corruption == "missing_partition":
        blob_index.pop(evidence["a"]["case"])
    elif corruption == "reuse":
        records["alias"]["observation_hashes"] = {"full": "9"*64}
    elif corruption == "sparse_state":
        records["a"]["state"]["loads"]["state"]["alpha_deg"] = 5.254
    elif corruption == "sparse_condition":
        records["a"]["condition"]["speed_m_s"] = 9.
    saved = dict(run_id=run_id, mission={}, mission_result={"records": records}, evidence=evidence,
                 blob_index=blob_index)
    (route / "result.json").write_text(json.dumps(saved), "utf-8")
    action = lambda command, **kwargs: inspect_saved(design, run_id, command, **kwargs)
    native = lambda case: action("get_spanwise_data", evidence_id=f"{case}:native-strips")
    assert native("b")["total_rows"] == 1
    if corruption in ("swapped", "full_hash"):
        with pytest.raises(EvidenceError, match="source case or observation hash"):
            native("a")
    elif corruption == "missing_partition":
        scoped = action("list_results", case_id="a")
        assert not scoped["series"] and scoped["gaps"][0]["status"] == "unavailable"
    elif corruption == "reuse":
        assert native("a")["total_rows"] == 1
        assert "declared direct source" in action("list_results", case_id="alias")["gaps"][0]["reason"]
    elif corruption in ("sparse_state", "sparse_condition"):
        with pytest.raises(EvidenceError, match="indexed case, conditions or state"):
            native("a")
        point = action("get_operating_point", case_id="a")
        assert point["case"]["observation_verified"] is False and not point["evidence_ids"]
        assert point["case"]["support"] == "unavailable"
    else:
        assert native("alias")["source_case_id"] == "a"


@pytest.mark.parametrize("layout, parent_capture", [
    ("bare", True), ("joined", True), ("unknown_joint", True), ("bare", False),
])
def test_native_m1_and_successor_child_comparison_surfaces_matching_plots(tmp_path, layout, parent_capture):
    from hashlib import sha256

    from planeopt.fw_successor_store import save_successor_run
    from test_fw_successor_store import _strip

    design = tmp_path / "design"
    design.mkdir()
    case_id = "cruise"
    evidence_id = "cruise:native-strips"
    intervals = [(-.5, 0., "wing left", .5), (0., .5, "wing right", .5)]
    if layout != "bare":
        intervals.extend([(-.6, -.5, "wing left", .1), (.5, .6, "wing right", .1)])
    rows = [dict(_strip(index + 1), surface=name, force_wind_n=[0, 0, -lift],
                 edge_start_xyz_m=[0, lo, 0], edge_end_xyz_m=[0, hi, 0])
            for index, (lo, hi, name, lift) in enumerate(intervals)]
    hashes = {"sections.json": "0"*64}
    snapshot = None
    if layout == "joined":
        snapshot = tmp_path / "snapshot"
        geometry = snapshot / "designs" / design.name / "geometry" / "b19"
        geometry.mkdir(parents=True)
        sections = {"main": [(i, dict(le_mm=[-i, 0, 0], chord_mm=100, chord_axis=[0, 0, -1]))
                             for i in (0, 500)]}
        sections_bytes = json.dumps(sections).encode()
        hashes["sections.json"] = sha256(sections_bytes).hexdigest()
        manifest = dict(revision="b19", tail_type="none", wing_key="main", datum_offset_xyz_m=[0, 0, 0],
                        sections_sha256=hashes["sections.json"],
                        tip_fin=dict(joint_plane_right={"point_mm": [-500, 0, 0]}))
        manifest_bytes = json.dumps(manifest).encode()
        hashes["candidate.json"] = sha256(manifest_bytes).hexdigest()
        (geometry / "candidate.json").write_bytes(manifest_bytes)
        (geometry / "sections.json").write_bytes(sections_bytes)
    loads = dict(
        support="available",
        condition=dict(power_mode="off", speed_ms=8., pressure_pa=100000., temperature_k=295.,
                       density_kg_m3=1.2, thrust_n=0., fins=layout != "bare"),
        axes=dict(wind=["along velocity", "right at zero sideslip", "down normal to velocity"],
                  geometry=["aft", "right", "up"]),
        state=dict(alpha_deg=3., pitch_deg=1., roll_deg=0., cg_xyz_m=[.2, 0, 0]),
        totals=dict(lift_n=sum(row[3] for row in intervals), coefficients=dict(CLtot=.3, Beta=0.)),
        closure=dict(wind_strip_residual_n=[0., 0., 0.], tolerance_n=.0001),
        solver=dict(method="stock AVL direct trim"),
        strips=rows,
    )
    fixture = dict(kind="fw_successor", revision="b19",
                   geometry=dict(reference_dimensions=dict(area_m2=.2, span_m=1., chord_m=.2),
                                 surfaces=[dict(name="wing left"), dict(name="wing right")]),
                   bindings=dict(input_hashes=hashes),
                   cases=[dict(case_id=case_id, status="completed", loads=loads)])
    fields = dict(case_id=case_id, evidence_id=evidence_id)
    note = "Same direct finned cruise case with matching input, model, policy and solver bindings"
    state = loads["state"]
    comparison = dict(
        before=dict(run_id="parent", case_id=case_id, status="completed", state=state,
                    evidence_id=evidence_id if parent_capture else None,
                    omission=None if parent_capture else "capture_disabled"),
        after=dict(run_id="child", status="completed", omission=None, state=state, **fields),
        basis=note, load_read_tool="get_spanwise_data", point_read_tool="get_operating_point",
    )
    for run_id, extra in [("parent", dict(evidence_capture=parent_capture)),
                          ("child", dict(parent_run_id="parent", comparison=comparison))]:
        save_successor_run(design, dict(fixture, run_id=run_id, **extra), inputs=snapshot, artifacts=None,
                           check=lambda: None, run_id=run_id)
    filtered = inspect_saved(design, "child", "list_results", quantity="native-strips", support="available")
    assert [item["plot_id"] for item in filtered["plots"]] == [evidence_id]
    item, = inspect_saved(design, "child", "list_results", section="comparisons")["comparisons"]
    assert item["other_run_id"] == "parent" and item["basis"] == "fixed_angle" and item["description"] == note
    if not parent_capture:
        assert item["status"] == "unavailable" and item["reason"] == item["before"]["omission"] == "capture_disabled"
        assert item["other_evidence_id"] is None
        return
    assert item["status"] == "available"
    result = inspect_saved(design, "child", "compare_distributions", **fields, other_run_id="parent",
                           other_case_id=case_id, other_evidence_id=evidence_id)
    if layout == "unknown_joint":
        assert not result["overlay_allowed"]
        assert any(gap.get("reason") == "unverified_main_wing_fin_boundary" for gap in result["gaps"])
    else:
        assert result["overlay_allowed"] and result["center_share_delta_pp"] == 0.
        assert result["a"]["native_wing_total_n"] == 1.
        assert result["a"]["fin_loads_n"] == ({} if layout == "bare" else {
            "tip_blend_or_fin left": .1, "tip_blend_or_fin right": .1,
        })


def test_direct_mission_stability_read_preserves_nested_id_binding(tmp_path):
    from planeopt.mvp_server import mission_stability_summary

    design = tmp_path / "design"
    route = design / "runs" / "direct"
    route.mkdir(parents=True)
    fixture = dict(schema="fw-direct-mission-m3-v1", identity_data={"run_id": "direct"}, records={},
                   omitted=["warm-expected.cruise.forward.off"])
    index = route / "result.json"
    index.write_text(json.dumps(fixture), "utf-8")
    summary = mission_stability_summary(design, "direct")
    assert summary["run_id_verified"] and not summary["owner_verified"]
    assert summary["cruise_stability"]["W6"]["counts"]["unresolved"] == 1
    assert inspect_saved(design, "direct", "list_results")["run"]["kind"] == "mission"
    fixture["identity_data"]["run_id"] = "stale"
    index.write_text(json.dumps(fixture), "utf-8")
    with pytest.raises(EvidenceError, match="identity or owner"):
        mission_stability_summary(design, "direct")


@pytest.mark.parametrize("swap", [None, "raw_only", "captured_state"])
def test_raw_mission_artifact_rejects_bytes_or_captured_state_from_another_case(tmp_path, swap):
    import gzip
    from hashlib import sha256
    from zipfile import ZipFile

    from planeopt.fw_results_adapters import saved_fingerprint

    design = tmp_path / "design"
    route = design / "runs" / "mission"
    route.mkdir(parents=True)
    records, evidence, blob_index = {}, {}, {}
    with ZipFile(route / "evidence-000.zip", "w") as archive:
        def put(raw):
            content = json.dumps(raw).encode() if isinstance(raw, dict) else raw
            key = sha256(content).hexdigest()
            archive.writestr(key, gzip.compress(content))
            blob_index[key] = "evidence-000.zip"
            return key

        for case_id in ("aft", "forward"):
            raw = put(f"AVL totals for {case_id}".encode())
            state = dict(status="supported", state_id=15, avl=dict(source_sha256={"totals.txt": raw}))
            case = dict(id=case_id, execution="dispatched", counts=dict(operating_points=1), state=state,
                        observation_hashes={"full": saved_fingerprint(state)})
            records[case_id] = case
            evidence[case_id] = dict(case=put(case), attempts={"15": dict(state=put(state), native={"totals.txt": raw})})
    aft, forward = (evidence[key]["attempts"]["15"] for key in ("aft", "forward"))
    if swap is not None:
        aft["native"]["totals.txt"] = forward["native"]["totals.txt"]
    if swap == "captured_state":
        aft["state"] = forward["state"]
    saved = dict(mission_result={"records": records}, evidence=evidence, blob_index=blob_index)
    (route / "result.json").write_text(json.dumps(saved), "utf-8")
    def read(case_id):
        return inspect_saved(design, "mission", "get_raw_solver_output", case_id=case_id, artifact_id="15:totals.txt")

    assert b64decode(read("forward")["data"]) == b"AVL totals for forward"
    if swap:
        with pytest.raises(EvidenceError, match="captured AVL state and owning case"):
            read("aft")
    else:
        assert b64decode(read("aft")["data"]) == b"AVL totals for aft"
