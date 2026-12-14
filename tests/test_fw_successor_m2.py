"""M2 mission and independent reference coverage with solver-free replay."""

from copy import deepcopy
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

    def vsm(model, speed, *, cutoff):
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
