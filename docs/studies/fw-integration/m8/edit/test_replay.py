"""Disposable faults and positive controls for the public edit replay."""

from copy import deepcopy
from pathlib import Path
import runpy

import pytest


REPLAY = runpy.run_path(str(Path(__file__).with_name("replay.py")))


@pytest.fixture(scope="module")
def public():
    return REPLAY["load"]()


def test_pinned_public_comparison_withdraws_but_does_not_rank_physical_aircraft(public):
    result = REPLAY["audit"](*public)
    assert result["disposition"] == "withdraw_proposal_preference"
    assert result["independent_physical_preference"] == "unassessed"
    assert result["matched_fixed_roles"] == 138 and len(result["unpaired_moving_grid_roles"]) == 17
    assert [value for _, value in result["installed_pitch_governors"]] == [18.28510, 18.84085]
    assert len(result["crossings_into_failure"]) == 5
    assert len(result["material_matched_roll_losses"]) == 2
    assert len(result["native_pitch_edge_governor_changes"]) == 2
    assert len(result["roll_failure_basis_changes"]) == 2
    assert [row["qualified_common_roll_deg"] for row in result["common_roll"]] == [None, None]
    assert not result["outer_strip_integration_reproduced"]
    assert result["solver_dispatches"] == 0


@pytest.mark.parametrize(("fault", "message"), [
    ("lost region", "missing regional loading"),
    ("wrong integrated fraction", "outer fraction arithmetic"),
    ("outboard cap included", "common main-wing region"),
    ("stale edited section hash", "parent/edit comparison basis"),
    ("false W3 assessment", "threshold class"),
    ("false signed helix", "signed roll evidence"),
    ("false signed interval", "signed roll range"),
    ("false native margin", "extrapolated travel margin"),
    ("false common travel", "common W4 travel"),
    ("shared stale atmosphere", "rebuilt atmosphere density"),
    ("fake comparable grid", "rebuilt case battery"),
])
def test_disposable_edit_faults_are_rejected(public, fault, message):
    results, regional = deepcopy(public)
    edited = results[1][2]
    records = edited["mission_result"]["records"]
    if fault == "lost region":
        regional["regional_loading"].pop()
    elif fault == "wrong integrated fraction":
        regional["regional_loading"][0]["region"][1]["outer_fraction"] += 0.005
    elif fault == "outboard cap included":
        regional["common_wing_half_span_m"] = 0.602
    elif fault == "stale edited section hash":
        edited["input_hashes"]["sections.json"] = results[0][2]["input_hashes"]["sections.json"]
    elif fault == "false W3 assessment":
        records["warm-expected.launch.initial.off"]["checks"]["W3"]["assessment"] = "pass"
    elif fault == "false signed helix":
        records["warm-expected.launch.initial.off.roll.minus.high"]["state"]["helix"] = 0.07
    elif fault == "false signed interval":
        records["warm-expected.launch.initial.off.roll.minus.low"]["state"]["available_roll_range_deg"] = [-2, 2]
    elif fault == "false native margin":
        records["warm-expected.launch.initial.off.roll.minus.low"]["state"]["travel_margin_deg"] += 0.01
    elif fault == "false common travel":
        edited["mission_result"]["report"]["requirements"]["W4"].update(assessment="pass", common_roll_deg=10)
    elif fault == "shared stale atmosphere":
        key = "warm-expected.cruise.pack_forward.off"
        for _, _, arm in results:
            arm["mission_result"]["records"][key]["condition"]["atmosphere"]["density_kg_m3"] = 1.05
            case = next(case for case in arm["cases"] if case["case_id"] == key)
            case["condition"]["atmosphere"]["density_kg_m3"] = 1.05
    else:
        key = "warm-expected.grid.grid-0.off"
        value = results[0][2]["mission_result"]["records"][key]["condition"]["battery_xyz_m"]
        records[key]["condition"]["battery_xyz_m"] = value
        next(case for case in edited["cases"] if case["case_id"] == key)["condition"]["battery_xyz_m"] = value
    with pytest.raises(ValueError, match=message):
        REPLAY["audit"](results, regional)


def test_missing_or_unresolved_evidence_does_not_imply_a_rejection():
    compare = REPLAY["independent_withdraw"]
    assert compare(-0.5, [], [], False, True) == "withhold_preference_inconclusive"
    assert compare(-0.25, [], [], True, True) == "withhold_preference_inconclusive"
    assert compare(0.5, [], [], False, False) == "withdraw_proposal_preference"
    assert compare(-0.5, [], [], True, True) == "retain_for_investigation"
