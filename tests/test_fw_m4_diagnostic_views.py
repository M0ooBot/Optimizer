from copy import deepcopy
import gzip
import json
from pathlib import Path

import pytest

from planeopt.fw_successor_flow_view import flow5_overview, read_flow5_evidence
from planeopt.mvp_server import mission_stability_summary


FLOW5 = Path(__file__).resolve().parents[1] / "docs/studies/fw-integration/m4/flow5"

STABILITY = {check: dict(assessment="unresolved", counts=dict.fromkeys((
    "applicable", "pass", "marginal", "fail", "unresolved", "conditional",
), 0), governing=None, by_day={}, evidence_level="model") for check in ("W6", "W12")}


@pytest.fixture(scope="module")
def qt():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize(("outcome", "status", "message"), [
    ("disabled", "disabled", "flow5 comparison disabled"),
    ("unresolved", "unresolved", "Direct flow5 match missed AVL lift"),
    ("failed", "failed", "The flow5 worker exited"),
    ("missing", "unresolved", "No comparison outcome was saved"),
    ("material-gap", "compared", "axial residual crosses the tolerance"),
    ("compared", "compared", "pitch residual exceeds the pitch tolerance"),
])
def test_same_saved_flow5_status_and_warnings_in_plane_ui_and_mcp(qt, tmp_path, outcome, status, message):
    from PySide6.QtWidgets import QLabel
    from planeopt.gui.views import DetailView

    source = "timing/cold-disabled" if outcome == "disabled" else "correctness"
    flow5 = json.loads((FLOW5 / source / "result.json").read_bytes())
    selection = flow5["selection"]["cruise"]
    case = selection["selected"]["case_id"]
    binding = flow5["comparisons"].get("cruise", {}).get("binding", {})
    if outcome == "unresolved":
        flow5["comparisons"]["cruise"] = dict(case_id=case, status="unresolved", binding=binding,
                                             reason="Direct flow5 match missed AVL lift")
    if outcome == "failed":
        flow5["comparisons"]["cruise"] = dict(case_id=case, status="failed", binding=binding,
                                             reason="The flow5 worker exited")
    if outcome == "missing":
        del flow5["comparisons"]["cruise"]
    if outcome == "material-gap":
        comparison = flow5["comparisons"]["cruise"]
        comparison.update(axial_tolerance_crossed=True, induced_drag_delta_n=.05,
                          axial_residual_with_flow5_n=binding["axial_residual_n"] - .05)
    saved = {
        "schema": "fw-m4-expanded-benchmark-v1",
        "mission_result": {
            "records": {case: {"id": case, "phase": "cruise", "condition": binding.get("condition", {})}},
            "report": {"cruise_stability": STABILITY},
        },
        "flow5": flow5,
    }
    original = deepcopy(saved)
    run = tmp_path / "runs" / outcome
    run.mkdir(parents=True)
    path = run / "result.json.gz"
    path.write_bytes(gzip.compress(json.dumps(saved).encode()))
    before = path.read_bytes()

    agent_report = mission_stability_summary(tmp_path, outcome)
    assert agent_report["cruise_stability"] == STABILITY
    agent = agent_report["flow5"]
    row = agent["phases"]["cruise"]
    assert agent == flow5_overview(saved)
    assert agent["diagnostic_only"] is True
    assert row["status"] == status
    assert any(message in warning for warning in row["warnings"])
    assert row["selected"] == selection["selected"]
    assert read_flow5_evidence(saved, row["evidence_links"]["Selection evidence"]) == selection
    assert read_flow5_evidence(saved, row["evidence_links"]["Primary mission case"]) == saved["mission_result"]["records"][case]
    if status == "compared":
        comparison = flow5["comparisons"]["cruise"]
        values = row["discrepancies"]
        assert values["avl_alpha_deg"] == binding["alpha_deg"]
        assert values["flow5_alpha_deg"] == comparison["point"]["alpha_deg"]
        assert values["max_half_lift_difference_pp"] == comparison["loading"]["max_half_lift_difference_pp"]
        assert read_flow5_evidence(saved, row["evidence_links"]["Span loads and wake"]) == comparison["distribution"]
        assert values["axial_residual_change_n"] == pytest.approx(-comparison["induced_drag_delta_n"])
    else:
        assert "discrepancies" not in row

    detail = DetailView()
    detail.show_mission_result(path)
    labels = [label.text() for label in detail.findChildren(QLabel)]
    assert f"Cruise · {row['status']}" in labels
    assert "CRUISE STABILITY MODEL RESULTS" in labels
    assert agent["note"] in labels
    assert all(warning in labels for warning in row["warnings"])
    assert all(any(pointer in label for label in labels) for pointer in row["evidence_links"].values())
    assert saved == original
    assert path.read_bytes() == before


def test_standalone_and_historical_receipts(qt, tmp_path):
    from PySide6.QtWidgets import QLabel
    from planeopt.gui.views import DetailView

    archived = tmp_path / "runs" / "archived"
    archived.mkdir(parents=True)
    result = archived / "result.json"
    result.write_bytes((FLOW5 / "correctness" / "result.json").read_bytes())
    view = DetailView()
    view.show_mission_result(result)
    agent = mission_stability_summary(tmp_path, "archived")
    assert "cruise_stability" not in agent
    cruise = agent["flow5"]["phases"]["cruise"]
    assert cruise["evidence_links"]["Comparison evidence"] == "/comparisons/cruise"
    assert "Cruise · compared" in [label.text() for label in view.findChildren(QLabel)]

    historical = {"mission_result": {"report": {"cruise_stability": STABILITY}}}
    result.write_text(json.dumps(historical), encoding="utf-8")
    view.show_mission_result(result)
    agent = mission_stability_summary(tmp_path, "archived")
    assert agent["cruise_stability"] == STABILITY
    assert "flow5" not in agent
    labels = [label.text() for label in view.findChildren(QLabel)]
    assert "CRUISE STABILITY MODEL RESULTS" in labels
    assert all("flow5" not in label for label in labels)


def test_selection_support_without_a_comparison():
    saved = json.loads((FLOW5 / "timing/cold-disabled" / "result.json").read_bytes())
    saved["enabled"] = True
    climb = saved["selection"]["climb"]
    climb.update(selected=None, eligible=[], ties=[], coverage="partial", status="unresolved")
    view = flow5_overview(saved)["phases"]["climb"]
    assert view["status"] == "unresolved"
    assert view["coverage_gaps"] == climb["considered_cases"]
    assert "No supported point was selected." in view["warnings"]

    climb.update(coverage="absent", status="absent", considered_cases=[])
    view = flow5_overview(saved)["phases"]["climb"]
    assert view["status"] == "absent"
    assert not view["warnings"]
