"""Check native study accounting and unmodified comparison criteria without starting AVL."""

import csv
from copy import deepcopy

import numpy as np
import pytest

from test_fw_successor_derivatives import CASE, DELTA, FIXTURE, Model, RAW, run
from tools.fw_profile_drag_comparison import _compare, _steps, _trim
from tools.fw_profile_drag_report import write_report
from tools.fw_successor_fixtures import read_json


def test_native_report_compares_all_nine_differences_at_same_trim():
    model = Model()
    batch = run(read_json(FIXTURE), model)
    record = batch["records"][CASE]
    record["condition"]["inertia_kg_m2"] = np.diag([.04, .02, .05]).tolist()
    report = _steps(model, batch, record, model.quantities, third=True)
    assert model.calls == 1 + 3 * 6
    assert report["corrected_raw"]["W6"]["nominal"] == "fail"
    assert report["raw_ST"] == RAW
    for step in report["steps"].values():
        assert step["increment"] == pytest.approx(DELTA)
        assert step["avl_fd"] == pytest.approx(RAW)
        assert step["counts"]["profile_signed_points"] == 6
        assert step["metrics"]["Cnr"] == pytest.approx(RAW["Cnr"] + DELTA["Cnr"])
        assert step["metrics"]["W6"]["nominal"] == "pass"
        assert step["metrics"]["W6"]["worst"] == "fail"


@pytest.mark.parametrize("field", ["limits", "fixture_inputs", "roster_sha256", "dimensions", "solver", "chords"])
def test_report_refuses_changed_fixture_or_criteria(field):
    original = dict(limits={}, fixture_inputs={}, roster_sha256="roster", dimensions={}, solver={}, chords=12)
    with pytest.raises(ValueError, match=field):
        _compare(original, original | {field: "changed"})


def test_saved_report_distinguishes_model_and_step_changes(tmp_path):
    model = Model()
    batch = run(read_json(FIXTURE), model)
    record = batch["records"][CASE]
    record["condition"]["inertia_kg_m2"] = np.diag([.04, .02, .05]).tolist()
    report = _steps(model, batch, record, model.quantities, third=False)
    report["baseline"] = dict(metrics=report["corrected_raw"], trim=_trim(record))
    report["trim"] = _trim(record)
    large = report["steps"]["large"]
    large["increment"]["Cnr"] *= -1
    large["unsupported"]["r+"] = dict(reason="test gap", coverage=dict(missing_strip_ids=[5]))
    large["metrics"]["W12"] = dict(assessment="unresolved", reason="Missing yaw observation")
    counts = dict(native_invocations=7, process_starts=7, native_s=1.)
    metadata = dict(limits=model.quantities, fixture_inputs={}, roster_sha256="abc", dimensions={}, chords=12,
                    solver=dict(version="3.52", executable_sha256="def"), revision="rev", dirty=False,
                    derivative_policy=model.mission_bindings["profile_derivatives"],
                    workers=1, native_counts=counts, counts_including_step_study=counts,
                    summed_worker_elapsed_s=1., summed_worker_elapsed_including_step_study_s=2., wall_s=2.)
    data = dict(cases={CASE: report}, baseline=metadata, corrected=deepcopy(metadata),
                fixture="fixture", fixture_revision="rev", limit=None)
    write_report(data, tmp_path)
    with (tmp_path / "cases.csv").open(encoding="utf8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [row["model"] for row in rows] == ["baseline", "corrected_raw", "combined"]
    assert [row["W6_nominal"] for row in rows] == ["fail", "fail", "pass"]
    assert [row["native_calls"] for row in rows] == ["7", "0", "7"]
    summary = (tmp_path / "convergence.md").read_text(encoding="utf8")
    assert "W12 changes with step size" in summary
    assert "combined pass/fail" in summary
    assert "test gap (strips 5)" in summary
    assert "| Cnr | -0.006 to 0.006 | 1 | 0.012 | 1 |" in summary
    report["trim"].update(status="unresolved", missing=None)
    large["metrics"]["W6"]["conditional"] = True
    write_report(data, tmp_path)
    summary = (tmp_path / "convergence.md").read_text(encoding="utf8")
    assert "coverage unknown" in summary and "conditional pass/fail" in summary
    data["corrected"]["limits"] = {}
    with pytest.raises(ValueError, match="limits"):
        write_report(data, tmp_path)
