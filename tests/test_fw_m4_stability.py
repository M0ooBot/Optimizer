import copy
import gzip
import json

import pytest

from planeopt.fw_successor_mission import _cruise_stability, build_roster
from planeopt.fw_successor_stability import compare_cruise_stability, summarize_cruise_stability
from planeopt.fw_successor_stability_view import cruise_stability_overview, read_cruise_stability_evidence
from planeopt.mvp_server import mission_stability_summary
from tools import fw_m4_stability_replay as replay


GOVERNING = "warm-high.cruise.pack_aft.off"


@pytest.fixture(scope="module")
def receipt():
    path = replay.FROZEN / "requests/expanded-cold/result.json.gz"
    with gzip.open(path, "rt", encoding="utf-8") as source:
        return json.load(source)


def test_frozen_replay_is_current_and_preserves_governing_cases():
    computed = replay.generate()
    assert computed == json.loads(replay.EVIDENCE.read_text(encoding="utf-8"))
    summary = computed["direct"]["summary"]
    for key in ("W6", "W12"):
        row = summary[key]
        assert row["assessment"] == "fail"
        assert row["counts"] == {"applicable": 24, "fail": 24, "pass": 0, "marginal": 0, "unresolved": 0, "conditional": 0}
        assert row["governing"]["case_id"] == GOVERNING
        assert row["by_day"]["cold"]["counts"]["fail"] == 12
        assert row["by_day"]["warm"]["counts"]["fail"] == 12
        assert row["by_day"]["cold"]["governing"]["case_id"] == "cold-high.cruise.pack_aft.off"
        assert len(computed["comparison"][key]["cases"]) == 24
    for key, low, high in (("W6", .022334, .025556), ("W12", .01811938777, .07076)):
        values = [row["metrics"][0]["value"] for row in summary[key]["cases"].values()]
        assert min(values) == pytest.approx(low, abs=1e-10)
        assert max(values) == pytest.approx(high, abs=5e-6)
        assert summary[key]["governing"]["margin"] == pytest.approx(low - summary[key]["governing"]["limit"])


def test_missing_derivatives_and_inertia_are_independent(receipt):
    mission = receipt["mission_result"]
    source = mission["records"][GOVERNING]
    quantities = mission["identity_data"]["quantities"]
    no_inertia = _cruise_stability(source, source["state"], quantities, None, None)
    summary = summarize_cruise_stability([dict(source, checks=no_inertia)])
    assert summary["W6"]["assessment"] == "fail"
    assert summary["W12"]["assessment"] == "unresolved"
    assert "inertia" in summary["W12"]["cases"][GOVERNING]["reason"].lower()
    tensor = source["checks"]["W12"]["evidence"]["inertia_kg_m2"]
    missing_derivative = copy.deepcopy(source["state"])
    del missing_derivative["avl"]["stability"]["coefficients"]["Cnb"]
    no_derivative = _cruise_stability(source, missing_derivative, quantities, None, lambda _: tensor)
    summary = summarize_cruise_stability([dict(source, checks=no_derivative)])
    for key in ("W6", "W12"):
        assert summary[key]["assessment"] == "unresolved"
        assert summary[key]["counts"]["pass"] == 0
    assert "derivative" in summary["W12"]["cases"][GOVERNING]["reason"].lower()


def test_omissions_and_conditional_cases_remain_visible(receipt):
    mission = receipt["mission_result"]
    roster = build_roster(receipt["mission"])
    raw = mission["records"]
    conditional_id = "cold-low.cruise.pack_forward.level"
    conditional = {key: dict(value, conditional=True) for key, value in raw[conditional_id]["checks"].items()}
    actual = summarize_cruise_stability([
        dict(row, checks=conditional if row["id"] == conditional_id else
             raw[row["id"]].get("checks", {}) if row["id"] == GOVERNING else {})
        for row in roster
    ])
    reference = summarize_cruise_stability(raw.values())
    compared = compare_cruise_stability(reference, actual)
    for key in ("W6", "W12"):
        assert actual[key]["assessment"] == "fail"
        assert actual[key]["counts"]["unresolved"] == 23
        assert actual[key]["counts"]["conditional"] == 1
        assert actual[key]["cases"][conditional_id]["observed_assessment"] == "fail"
        assert actual[key]["by_day"]["cold"]["governing"] is None
        assert compared[key]["governing"]["direct"] == compared[key]["governing"]["candidate"]
        assert len(compared[key]["disqualifiers"]) == 23


def test_unsupported_candidate_pass_disqualifies(receipt):
    source = receipt["mission_result"]["records"][GOVERNING]
    check = copy.deepcopy(source["checks"]["W6"])
    check["assessment"] = "pass"
    check["evidence"].update(Cn_beta_per_rad=.07, Cn_beta_band_per_rad=[.05, .09])
    candidate = summarize_cruise_stability([dict(source, checks={"W6": check})])
    direct = summarize_cruise_stability([dict(source, checks={})])
    compared = compare_cruise_stability(direct, candidate)
    assert compared["W6"]["disqualifiers"] == [{"case_id": GOVERNING, "reason": "pass without direct support"}]


def test_agent_and_plane_ui_use_saved_summary_without_solving(receipt, tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QLabel
    from planeopt.gui.views import DetailView
    import planeopt.fw_successor_stability_view as reader

    def solver_unavailable(*args, **kwargs):
        pytest.fail("The client recomputed a saved stability summary")

    saved = copy.deepcopy(receipt)
    mission = saved["mission_result"]
    mission["report"]["cruise_stability"] = summarize_cruise_stability(mission["records"].values())
    expected = cruise_stability_overview(receipt)
    monkeypatch.setattr(reader, "summarize_cruise_stability", solver_unavailable)
    run = tmp_path / "runs" / mission["identity_data"]["run_id"]
    run.mkdir(parents=True)
    result = run / "result.json.gz"
    with gzip.open(result, "wt", encoding="utf-8") as stream:
        json.dump(saved, stream)
    assert mission_stability_summary(tmp_path, run.name)["cruise_stability"] == expected
    assert cruise_stability_overview({"requirements": {"W6": "historical"}}) == {}

    app = QApplication.instance() or QApplication([])
    overview = DetailView()
    overview.show_mission_result(result)
    labels = [label.text() for label in overview.findChildren(QLabel)]
    assert any("W6" in label and "fail" in label for label in labels)
    assert any("W12" in label and "fail" in label for label in labels)
    assert sum("24 applicable" in label and "24 fail" in label for label in labels) == 2
    assert sum("Cold" in label or "cold · 12 applicable" in label for label in labels) >= 2
    assert sum(GOVERNING in label and "<a href" in label for label in labels) == 4
    for requirement, summary in expected.items():
        links = summary["governing"]["evidence_links"]
        assert read_cruise_stability_evidence(saved, links["case"])["id"] == GOVERNING
        assert read_cruise_stability_evidence(saved, links["derivatives"])
        if requirement == "W12":
            assert read_cruise_stability_evidence(saved, links["inertia"])
            assert read_cruise_stability_evidence(saved, links["modes"])
    overview.close()
    app.processEvents()


def test_partial_legacy_archive_retains_omitted_cruise_cases(receipt):
    source = receipt["mission_result"]
    partial = {
        "mission": receipt["mission"],
        "mission_result": {
            **source,
            "records": {GOVERNING: source["records"][GOVERNING]},
            "omitted": [case_id for case_id in source["records"] if case_id != GOVERNING],
        },
    }
    view = cruise_stability_overview(partial)
    for requirement in ("W6", "W12"):
        assert view[requirement]["counts"]["applicable"] == 24
        assert view[requirement]["counts"]["fail"] == 1
        assert view[requirement]["counts"]["unresolved"] == 23
        assert view[requirement]["by_day"]["cold"]["counts"]["unresolved"] == 12
        assert view[requirement]["governing"]["case_id"] == GOVERNING
    bare = cruise_stability_overview(partial["mission_result"])
    for requirement in ("W6", "W12"):
        assert bare[requirement]["counts"]["applicable"] == 24
        assert bare[requirement]["counts"]["unresolved"] == 23
        assert bare[requirement]["by_day"]["unknown"]["counts"]["unresolved"] == 23
        assert bare[requirement]["by_day"]["warm"]["counts"]["fail"] == 1


def test_bare_legacy_archive_with_only_omitted_cruise_is_unresolved():
    saved = {
        "schema": "fw-direct-mission-m3-v1",
        "records": {},
        "omitted": ["custom.cruise.pack_aft.off", "custom.static"],
    }
    overview = cruise_stability_overview(saved)
    for requirement in ("W6", "W12"):
        assert overview[requirement]["assessment"] == "unresolved"
        assert overview[requirement]["counts"]["applicable"] == 1
        assert overview[requirement]["counts"]["unresolved"] == 1


@pytest.mark.parametrize("direct_label, band", [("pass", [.05, .09]), ("marginal", [.03, .09])])
@pytest.mark.parametrize("candidate_case", ["missing", "unresolved", "conditional"])
def test_stability_comparison_disqualifies_lost_support(receipt, direct_label, band, candidate_case):
    row = receipt["mission_result"]["records"][GOVERNING]
    check = copy.deepcopy(row["checks"]["W6"])
    check["assessment"] = direct_label
    check["evidence"].update(Cn_beta_per_rad=.07, Cn_beta_band_per_rad=band)
    direct = summarize_cruise_stability([dict(row, checks={"W6": check})])
    conditional = {"W6": dict(check, conditional=True)}
    candidate = summarize_cruise_stability([] if candidate_case == "missing" else [
        dict(row, checks=conditional if candidate_case == "conditional" else {}),
    ])
    comparison = compare_cruise_stability(direct, candidate)
    assert comparison["W6"]["disqualifiers"] == [{"case_id": GOVERNING, "reason": "lost direct support"}]
