"""Check native study accounting and unmodified comparison criteria without starting AVL."""

import numpy as np
import pytest

from test_fw_successor_derivatives import CASE, DELTA, FIXTURE, Model, RAW, run
from tools.fw_profile_drag_comparison import _compare, _steps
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
