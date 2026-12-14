"""M2 mission and independent reference coverage with solver-free replay."""

from copy import deepcopy
import gzip
import json
from pathlib import Path
from threading import Event

import pytest

from planeopt import fw_successor_avl, fw_successor_profile, fw_successor_vsm
from planeopt import fw_successor_m2 as m2
from planeopt.fw_successor_store import read_successor_curve, read_successor_run, save_successor_run


PLAN = Path(__file__).parents[1] / "docs/studies/fw-integration/m0/plan-b19.json"
CRUISE = "warm-forward-expected-cruise-off"


def test_mission_uses_caller_speeds_and_checks_actual_binding():
    source = json.loads(PLAN.read_bytes())
    source["cruise"]["speed_m_s"] = 14.5
    source["low_speed"]["speed_m_s"] = 9.3
    mission = m2.read_mission(json.dumps(source).encode(), "b19")
    assert mission["cruise"]["speed_ms"] == 14.5
    assert mission["low_speed"]["speed_ms"] == 9.3
    geometry = {
        "mass": {key: mission[key] for key in ("mass_kg", "cg_xyz_m")},
        "condition": dict(mission["atmosphere"], workbook_case=mission["forward"],
                          mass_level="expected", speed_ms=14.5),
    }
    workbook = source["source_hashes"]["workbook"]
    bindings = {"input_hashes": {"workbook.xlsx": workbook, "candidate.json": "candidate"}}
    m2.check_mission_bindings(mission, bindings, geometry)
    wrong = deepcopy(bindings)
    wrong["input_hashes"]["workbook.xlsx"] = "other"
    with pytest.raises(ValueError, match="bound candidate"):
        m2.check_mission_bindings(mission, wrong, geometry)
    with pytest.raises(ValueError, match="matching the candidate revision"):
        m2.read_mission(PLAN.read_bytes(), "a29")
    source.pop("low_speed")
    assert m2.read_mission(json.dumps(source).encode(), "b19")["low_speed"] is None


@pytest.mark.parametrize("fault", ["profile", "vsm", "missing VSM", "missing speed", "unexpected"])
def test_independent_references_preserve_cruise_on_scoped_failure(monkeypatch, fault):
    mission = m2.read_mission(PLAN.read_bytes(), "b19")
    prepared, native = object(), object()
    completed = {}
    started = Event()
    monkeypatch.setattr(m2.os, "sched_getaffinity", lambda pid: {0, 1})

    def avl(model, result):
        assert (model, result) == (prepared, native)
        return {"loads_preserved": True}

    def profile(model, result, *, cutoff):
        assert (model, result, cutoff) == (prepared, native, None)
        if fault == "profile":
            return {"status": "unsupported", "coverage": {"missing_strips": 1}, "drag_budget": {"total_n": None}}
        return {"status": "complete"}

    def vsm(model, speed, *, cutoff, on_progress):
        assert (model, speed, cutoff) == (prepared, mission["low_speed"]["speed_ms"], None)
        started.set()
        if fault == "vsm":
            raise ArithmeticError("Nonfinite NeuralFoil table")
        if fault == "unexpected":
            raise RuntimeError("VSM adapter crashed")
        if fault == "missing VSM":
            pytest.fail("Unavailable VSM must be excluded before dispatch")
        return {"status": "complete"}

    def cruise():
        if mission["low_speed"] is not None and fault != "missing VSM":
            assert started.wait(5), "VSM should start independently from native cruise"
        completed["loads"] = native
        return native

    if fault == "missing speed":
        mission["low_speed"] = None
    monkeypatch.setattr(fw_successor_avl, "enrich_avl", avl)
    monkeypatch.setattr(fw_successor_profile, "run_profile", profile)
    monkeypatch.setattr(fw_successor_vsm, "run_vsm", vsm)
    if fault == "unexpected":
        with pytest.raises(RuntimeError, match="adapter crashed"):
            m2.run_references(prepared, mission, True, None, cruise, completed.__setitem__)
        return
    identity = {"status": "unavailable", "reason": "vsm_dependency_missing"} if fault == "missing VSM" else None
    m2.run_references(prepared, mission, True, None, cruise, completed.__setitem__, vsm_identity=identity)
    assert completed["loads"] is native
    assert completed["avl"]["loads_preserved"] and completed["avl"]["status"] == "complete"
    assert completed["profile"]["status"] == ("unsupported" if fault == "profile" else "complete")
    assert completed["vsm"].get("reason") == {
        "vsm": "numerical_failure", "missing VSM": "vsm_dependency_missing",
        "missing speed": "missing_low_speed_declaration",
    }.get(fault)
    if fault == "profile":
        assert completed["profile"]["drag_budget"]["total_n"] is None


@pytest.mark.parametrize("mutation", ["old_schema", "missing_audit", "zero_calls"])
def test_live_vsm_refuses_missing_dispatch_evidence(mutation):
    archive = PLAN.parent.parent / "m3/vsm-native.json.gz"
    evidence = json.loads(gzip.decompress(archive.read_bytes()))["runs"][0]
    mission = m2.read_mission(PLAN.read_bytes(), "b19")
    identities = {"vsm": {"status": "available", "solver": evidence["solver"]}}
    m2.validate_reference("vsm", evidence, mission, identities, None)
    if mutation == "old_schema":
        evidence["schema"] = "fw-successor-vsm-v1"
    else:
        row = evidence["samples"][0]
        audit = row["native_work"]
        evidence["dispatch"]["native_invocations"] -= audit["native_calls"]
        for name in ("native_calls", "retries", "reynolds_updates"):
            evidence["counts"][name] -= audit[name]
            audit[name] = 0
        if mutation == "missing_audit":
            del row["native_work"]
    with pytest.raises(ValueError, match="Inconsistent M2 vsm reference evidence"):
        m2.validate_reference("vsm", evidence, mission, identities, None)


@pytest.mark.parametrize("capture", [True, False])
def test_reference_pages_recover_optional_fields_and_vsm_strip_links(tmp_path, capture):
    design = tmp_path / "wing"
    design.mkdir()
    record = dict(
        kind="fw_successor", run_id="sample", evidence_capture=capture,
        cases=[dict(case_id=CRUISE, loads={"solver": "AVL"}), dict(case_id=m2.VSM_CASE, loads=None)],
        references={
            "avl": {"moment": {"strips": [{"strip_id": 1, "moment_nm": [0, 1, 0]}]}},
            "profile": {"strips": [{"strip_id": 1, "reason": "unsupported"}, {"strip_id": 2, "section_cd": .02}]},
            "vsm": {"condition": {}, "samples": [
                {"id": "s:0", "cl": .5, "strips": [{"strip_id": 0, "cl_section": .6}]},
                {"id": "s:1", "failure_reason": "solver_numerical_error", "strips": []},
            ]},
        },
    )
    save_successor_run(design, record, inputs=None, artifacts={"totals.txt": b"native"},
                       check=lambda: None, run_id="sample")
    index = read_successor_run(design, "sample")
    assert "samples" not in index["references"]["vsm"]
    assert index["raw_artifacts"][0]["case_id"] == CRUISE
    if capture:
        profile = read_successor_curve(design, "sample", CRUISE, "profile-strips", fields=["section_cd"])
        assert profile["rows"] == [{}, {"section_cd": .02}]
        samples = read_successor_curve(design, "sample", m2.VSM_CASE, "vsm-lift-curve")
        strips = read_successor_curve(design, "sample", m2.VSM_CASE, "vsm-strips")
        assert strips["rows"][0]["sample_id"] == samples["rows"][0]["id"]
        assert samples["rows"][1]["failure_reason"] == "solver_numerical_error"
    else:
        assert all("curves" not in case for case in index["cases"])

@pytest.mark.parametrize("damage", ["panel_count", "ordered_panel_ids", "lift", "events", "gap"])
def test_vsm_guard_rejects_incomplete_physical_evidence(damage):
    from planeopt.fw_successor_vsm_events import qualify_events
    from planeopt.fw_successor_vsm_polar import HALF_PANELS
    from planeopt.fw_successor_vsm_work import ACTIVE_VSM_WORK, VSMDispatch

    mission = m2.read_mission(PLAN.read_bytes(), "b19")
    condition = dict(
        mission["atmosphere"], speed_ms=mission["low_speed"]["speed_ms"], fins=False, elevon_deg=0.,
        thrust_n=0., workbook_case=mission["forward"], mass_level="expected", mass_kg=mission["mass_kg"],
        moment_reference_xyz_m=mission["cg_xyz_m"],
    )
    samples = []
    dispatch = VSMDispatch(ACTIVE_VSM_WORK)
    panel_count = 2 * HALF_PANELS
    for index, angle in enumerate(fw_successor_vsm.ANGLES_DEG):
        dispatch.begin_angle(angle)
        dispatch.invoke()
        strips = [dict(
            strip_id=i, y_m=i / 100, edge_xyz_m=[[0., 0., 0.], [0., .01, 0.]], quarter_chord_xyz_m=[0., 0., 0.],
            area_m2=.01, effective_chord_m=.2, alpha_section_deg=angle, alpha_quarter_chord_deg=angle,
            re=9e4, table_re=9e4, cl_section=angle / 10, gamma_m2_s=.1, confidence=.9,
            final_lookup_supported=True, operating_supported=True, trial_alpha_clipped=False, refresh_re_clipped=False,
            peak=None, peak_status="lookup_endpoint", angle_margin_deg=None, lift_n=.1, drag_n=.01,
            force_geometry_n=[.01, 0., .1], moment_about_cg_geometry_nm=[0., 0., 0.],
        ) for i in range(panel_count)]
        state = dict(
            id=f"ascending:{index}", history="ascending",
            continuation_parent=f"ascending:{index - 1}" if index else None, alpha_deg=angle,
            speed_ms=condition["speed_ms"], numerical_status="converged", wall_seconds=.001,
            operating_supported=True, failure_reason=None, strips=strips,
            native_work=dict(native_calls=1, retries=0, reynolds_updates=0),
            coverage=dict(panels=panel_count, supported_panels=panel_count, supported_area_fraction=1.,
                          interior_peak_panels=0),
            lift_n=angle / 5, drag_n=.2, trefftz_induced_drag_n=.1, pitch_nm=0., cl=angle / 10,
            cd=.03, cm=0., lift_to_weight=angle / 10, lift_minus_weight_n=-5., native_area_m2=.64,
            force_geometry_n=[.2, 0., angle / 5], moment_about_cg_geometry_nm=[0., 0., 0.],
            force_residual_n=[0.] * 5, moment_residual_nm=[0.] * 3,
        )
        samples.append(state)
    identities = {"vsm": {"status": "available", "solver": {"method": "test"}}}
    counts = dict(
        lifting_line_calls=0, xfoil_calls=0, requested_states=len(samples), attempted_states=len(samples),
        supported_states=len(samples), refinement_allowance=fw_successor_vsm.REFINEMENT_LIMIT, refinements=0,
        native_calls=dispatch.native, retries=0, reynolds_updates=0,
    )
    evidence = dict(
        schema="fw-successor-vsm-v2", status="complete", solver=identities["vsm"]["solver"],
        condition=condition, counts=counts, samples=samples, polar={"method": "test"}, dispatch=dispatch.record(),
        events=qualify_events(samples), timing_s={"total": .01},
    )
    m2.validate_reference("vsm", evidence, mission, identities, None)
    first = samples[0]
    if damage == "panel_count":
        first["strips"] = first["strips"][:1]
        first["coverage"].update(panels=1, supported_panels=1)
    elif damage == "ordered_panel_ids":
        first["strips"][1]["strip_id"] = 0
    elif damage == "lift":
        first.pop("lift_n")
    elif damage == "events":
        evidence["events"].update(local=None, wing=None)
    else:
        samples[0] = {key: first[key] for key in ("alpha_deg", "id", "history", "speed_ms", "wall_seconds",
                                                  "native_work")}
        samples[0].update(strips=[], operating_supported=False, numerical_status="solver_numerical_error",
                          failure_reason="solver_numerical_error", detail="nonfinite circulation")
        counts["supported_states"] -= 1
        evidence["status"] = "operating_support_gap"
        evidence["events"] = qualify_events(samples)
        m2.validate_reference("vsm", evidence, mission, identities, None)
        return
    with pytest.raises(ValueError, match="M2 vsm reference evidence"):
        m2.validate_reference("vsm", evidence, mission, identities, None)
